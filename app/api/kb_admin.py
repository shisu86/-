"""知识库管理接口：下线、恢复、重建索引、任务重试。

权限（docs/03）：
- 下线 / 恢复 / 重建：仅 Admin；
- 任务重试：本人或 Manager（本部门）/ Admin，与任务查询一致。

下线是软标记：文档置 offline，同时删除索引里的向量。
先删索引再改状态——如果索引删不掉，宁可报错，也不能出现
「状态显示已下线、实际仍能被召回」的不一致。
"""
import asyncio
import time
import uuid

from fastapi import APIRouter, Depends, Request

from .. import audit, db
from ..celery_app import QUEUE_EMBED, QUEUE_PARSE
from ..clients import es as es_client
from ..clients import milvus as milvus_client
from ..errors import AppError
from ..logging import trace_id_ctx
from ..security import UserCtx, get_current_user
from ..services.task_access import can_view_task
from ..tasks.embed import embed_document_task
from ..tasks.ingest import parse_document_task

router = APIRouter(prefix="/v1/kb", tags=["kb-admin"])


def _ensure_admin(user: UserCtx) -> None:
    if user.role.lower() != "admin":
        raise AppError(403, "ERR_FORBIDDEN", "仅管理员可执行该操作")


def _uuid(raw: str, field: str) -> uuid.UUID:
    try:
        return uuid.UUID(raw)
    except ValueError as exc:
        raise AppError(422, "ERR_INVALID_ARGUMENT", f"{field} 格式不正确") from exc


def _pool():
    pool = db.get_pool()
    if pool is None:
        raise AppError(503, "ERR_DB_UNAVAILABLE", "数据库未就绪")
    return pool


async def _fetch_doc(pool, doc_id: str) -> dict:
    row = await pool.fetchrow(
        """SELECT id, task_id, title, dept_id, security_level, index_status
             FROM document WHERE id = $1""",
        _uuid(doc_id, "doc_id"),
    )
    if row is None:
        raise AppError(404, "ERR_NOT_FOUND", "文档不存在")
    return row


async def _write_audit(
    request: Request,
    user: UserCtx,
    action: str,
    *,
    resource_type: str,
    resource_id: str,
    dept_id: str | None,
    started: float,
) -> None:
    await audit.write_audit(
        user_id=user.user_id,
        action=action,
        trace_id=trace_id_ctx.get(),
        role=user.role,
        dept_id=dept_id,
        resource_type=resource_type,
        resource_id=resource_id,
        latency_ms=int((time.perf_counter() - started) * 1000),
        ip=request.client.host if request.client else None,
    )


# ---------------------------------------------------------------- 下线

@router.delete("/documents/{doc_id}")
async def offline_document(
    doc_id: str,
    request: Request,
    user: UserCtx = Depends(get_current_user),
) -> dict:
    """下线文档：删除索引、置 offline，之后不再被检索。"""
    _ensure_admin(user)
    started = time.perf_counter()
    pool = _pool()
    doc = await _fetch_doc(pool, doc_id)

    # 先删索引；任何一路失败都直接报错，保持状态与索引一致
    await asyncio.to_thread(milvus_client.delete_document, str(doc["id"]))
    await asyncio.to_thread(es_client.delete_document, str(doc["id"]))
    await pool.execute(
        "UPDATE document SET index_status = 'offline' WHERE id = $1", doc["id"]
    )

    await _write_audit(
        request,
        user,
        "document_offline",
        resource_type="document",
        resource_id=str(doc["id"]),
        dept_id=doc["dept_id"],
        started=started,
    )
    return {"code": 0, "status": "offline"}


# ---------------------------------------------------------------- 恢复 / 重建

async def _rebuild(pool, doc: dict) -> uuid.UUID:
    """重置切片索引 ID 与 outbox，重新向量化并索引。"""
    if doc["task_id"] is None:
        raise AppError(422, "ERR_INVALID_ARGUMENT", "文档缺少入库任务，无法重建索引")

    async with pool.acquire() as conn:
        async with conn.transaction():
            await conn.execute(
                """UPDATE doc_chunk
                      SET milvus_id = NULL, es_doc_id = NULL
                    WHERE document_id = $1""",
                doc["id"],
            )
            await conn.execute(
                """DELETE FROM index_outbox o
                        USING doc_chunk c
                        WHERE o.chunk_id = c.id AND c.document_id = $1""",
                doc["id"],
            )
            await conn.execute(
                "UPDATE document SET index_status = 'indexing' WHERE id = $1",
                doc["id"],
            )
            await conn.execute(
                """UPDATE ingest_task
                      SET status = 'embedding', retry_count = 0,
                          error_msg = NULL, finished_at = NULL
                    WHERE id = $1""",
                doc["task_id"],
            )

    try:
        await asyncio.to_thread(
            embed_document_task.apply_async,
            args=[str(doc["task_id"])],
            queue=QUEUE_EMBED,
            headers={"trace_id": trace_id_ctx.get() or ""},
        )
    except Exception as exc:
        await pool.execute(
            """UPDATE ingest_task
                  SET status = 'failed', error_msg = $2 WHERE id = $1""",
            doc["task_id"],
            f"投递失败: {exc}",
        )
        raise AppError(503, "ERR_QUEUE_UNAVAILABLE", "任务队列不可用，请稍后重试") from exc

    return doc["task_id"]


@router.post("/documents/{doc_id}/restore")
async def restore_document(
    doc_id: str,
    request: Request,
    user: UserCtx = Depends(get_current_user),
) -> dict:
    """恢复离线文档：重新向量化并写回索引。"""
    _ensure_admin(user)
    started = time.perf_counter()
    pool = _pool()
    doc = await _fetch_doc(pool, doc_id)

    task_id = await _rebuild(pool, doc)
    await _write_audit(
        request,
        user,
        "document_restore",
        resource_type="document",
        resource_id=str(doc["id"]),
        dept_id=doc["dept_id"],
        started=started,
    )
    return {"code": 0, "status": "queued", "task_id": str(task_id)}


@router.post("/documents/{doc_id}/reindex")
async def reindex_document(
    doc_id: str,
    request: Request,
    user: UserCtx = Depends(get_current_user),
) -> dict:
    """重建索引：异步执行，用任务状态查询进度。"""
    _ensure_admin(user)
    started = time.perf_counter()
    pool = _pool()
    doc = await _fetch_doc(pool, doc_id)

    task_id = await _rebuild(pool, doc)
    await _write_audit(
        request,
        user,
        "reindex",
        resource_type="document",
        resource_id=str(doc["id"]),
        dept_id=doc["dept_id"],
        started=started,
    )
    return {"code": 0, "status": "queued", "task_id": str(task_id)}


# ---------------------------------------------------------------- 任务重试

@router.post("/tasks/{task_id}/retry")
async def retry_task(
    task_id: str,
    request: Request,
    user: UserCtx = Depends(get_current_user),
) -> dict:
    """重投 failed / dead 任务；其他状态返回 422。"""
    started = time.perf_counter()
    pool = _pool()
    task = await pool.fetchrow(
        """SELECT id, status, uploader_id, dept_id
             FROM ingest_task WHERE id = $1""",
        _uuid(task_id, "task_id"),
    )
    # 与任务查询同一套可见性规则：看不到的任务不暴露是否存在
    if task is None or not can_view_task(
        user, uploader_id=task["uploader_id"], dept_id=task["dept_id"]
    ):
        raise AppError(404, "ERR_NOT_FOUND", "任务不存在")

    if task["status"] not in ("failed", "dead"):
        raise AppError(422, "ERR_INVALID_ARGUMENT", "只有 failed / dead 的任务可以重试")

    await pool.execute(
        """UPDATE ingest_task
              SET status = 'pending', retry_count = 0,
                  error_msg = NULL, finished_at = NULL
            WHERE id = $1""",
        task["id"],
    )

    try:
        await asyncio.to_thread(
            parse_document_task.apply_async,
            args=[str(task["id"])],
            queue=QUEUE_PARSE,
            headers={"trace_id": trace_id_ctx.get() or ""},
        )
    except Exception as exc:
        await pool.execute(
            """UPDATE ingest_task
                  SET status = 'failed', error_msg = $2 WHERE id = $1""",
            task["id"],
            f"投递失败: {exc}",
        )
        raise AppError(503, "ERR_QUEUE_UNAVAILABLE", "任务队列不可用，请稍后重试") from exc

    await _write_audit(
        request,
        user,
        "task_retry",
        resource_type="ingest_task",
        resource_id=str(task["id"]),
        dept_id=task["dept_id"],
        started=started,
    )
    return {"code": 0, "status": "queued"}
