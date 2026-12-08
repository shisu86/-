"""知识库接口：上传入库、任务状态、权限感知检索、切片分页。

当前（B3）的边界：
- 上传只落盘并建任务，解析由 Celery Worker 异步完成；
- 支持 docx / pdf / xlsx，扫描页 OCR 在解析层处理（PaddleOCR 为可选依赖）；
- 双索引全部写入成功后才把 document.index_status 置为 'indexed'；
- 检索走 Milvus 向量召回 + ES 关键词召回，RRF 融合；
  任一路不可用时降级到 PG 关键词检索，响应 degraded=true。
"""
import asyncio
import hashlib
import time
import uuid
from pathlib import Path

from asyncpg.exceptions import UniqueViolationError
from fastapi import APIRouter, Depends, File, Form, Request, UploadFile

from .. import audit, db
from ..celery_app import QUEUE_PARSE
from ..errors import AppError
from ..logging import trace_id_ctx
from ..schemas.kb import (
    ChunkItem,
    ChunkPage,
    DocumentDetail,
    DocumentListPage,
    KbStats,
    SearchHit,
    SearchRequest,
    SearchResponse,
    TaskListPage,
    TaskStatus,
    UploadResponse,
)
from ..security import UserCtx, get_current_user
from ..services import parse, rate_limit, retrieval
from ..services.task_access import can_view_task
from ..settings import settings
from ..tasks.ingest import parse_document_task

router = APIRouter(prefix="/v1/kb", tags=["kb"])


# ---------------------------------------------------------------- 公共辅助

def _get_pool():
    """取连接池；未就绪时返回 503，而不是抛未捕获异常。"""
    pool = db.get_pool()
    if pool is None:
        raise AppError(503, "ERR_DB_UNAVAILABLE", "数据库未就绪")
    return pool


def _ensure_dept(user: UserCtx, dept_id: str) -> None:
    """科室必须在可读范围内；'*' 表示全局（管理员）。"""
    if "*" in user.dept_scope or dept_id in user.dept_scope:
        return
    raise AppError(403, "ERR_FORBIDDEN", "目标科室超出可读范围")


def _ensure_level(user: UserCtx, level: int) -> None:
    """密级不得超过本人上限；管理员同样受限。"""
    if level <= user.max_level:
        return
    raise AppError(403, "ERR_FORBIDDEN", "密级超过上限")


def _client_ip(request: Request) -> str | None:
    return request.client.host if request.client else None


def _task_visibility(
    user: UserCtx, params: list[object], prefix: str = ""
) -> list[str]:
    """任务可见性条件：普通用户本人、负责人本部门、管理员全局。

    参数按当前 params 的长度续接 $n 占位符，调用方负责其余参数顺序。
    任务列表与工作台统计共用，避免两处口径漂移。
    """
    role = user.role.lower()
    conditions: list[str] = []

    if role == "admin":
        return conditions
    if role == "manager":
        if "*" not in user.dept_scope:
            params.append(list(user.dept_scope))
            conditions.append(f"{prefix}dept_id = ANY(${len(params)}::text[])")
        return conditions

    params.append(user.user_id)
    conditions.append(f"{prefix}uploader_id = ${len(params)}")
    return conditions


async def _write_audit(
    request: Request,
    user: UserCtx,
    *,
    action: str,
    started: float,
    request_id: str | None = None,
    dept_id: str | None = None,
    resource_id: str | None = None,
    prompt: str | None = None,
    doc_ids: list[str] | None = None,
    result_status: str = "ok",
) -> None:
    """审计必须在本接口返回响应之前完成，失败即视为请求失败。"""
    await audit.write_audit(
        user_id=user.user_id,
        action=action,
        request_id=request_id,
        trace_id=trace_id_ctx.get(),
        role=user.role,
        dept_id=dept_id,
        resource_type="document" if action != "search" else None,
        resource_id=resource_id,
        prompt=prompt,
        retrieved_doc_ids=doc_ids,
        latency_ms=int((time.perf_counter() - started) * 1000),
        result_status=result_status,
        ip=_client_ip(request),
    )


async def _save_upload(file: UploadFile) -> tuple[Path, str, int]:
    """流式落盘并计算 MD5，不把整个文件读进内存。返回 (路径, md5, 字节数)。"""
    suffix = Path(file.filename or "").suffix.lower()
    if suffix not in parse.SUPPORTED_SUFFIXES:
        raise AppError(400, "ERR_UNSUPPORTED_TYPE", "仅支持 docx / pdf / xlsx 文件")

    upload_dir = Path(settings.upload_dir)
    upload_dir.mkdir(parents=True, exist_ok=True)
    dest = upload_dir / f"{uuid.uuid4().hex}{suffix}"

    md5 = hashlib.md5()
    size = 0
    try:
        with dest.open("wb") as out:
            while True:
                block = await file.read(1024 * 1024)
                if not block:
                    break
                size += len(block)
                if size > settings.max_upload_size:
                    raise AppError(400, "ERR_FILE_TOO_LARGE", "文件超过大小上限")
                md5.update(block)
                out.write(block)
    except Exception:
        dest.unlink(missing_ok=True)
        raise

    if size == 0:
        dest.unlink(missing_ok=True)
        raise AppError(400, "ERR_EMPTY_FILE", "文件为空")

    return dest, md5.hexdigest(), size


# ---------------------------------------------------------------- 上传入库

@router.post("/upload", response_model=UploadResponse)
async def upload_document(
    request: Request,
    file: UploadFile = File(...),
    dept_id: str = Form(...),
    security_level: int = Form(...),
    request_id: str = Form(...),
    user: UserCtx = Depends(get_current_user),
    _rl: None = Depends(rate_limit.rate_limited("upload")),
) -> UploadResponse:
    """上传文件并建解析任务。

    接口只落盘与建任务，解析、OCR、切片由 Celery 在后台完成；
    前端用返回的 task_id 轮询任务状态。
    """
    started = time.perf_counter()

    # 参数与权限：先校验，避免无谓落盘
    if not request_id.strip():
        raise AppError(400, "ERR_INVALID_ARGUMENT", "request_id 不能为空")
    if not 1 <= security_level <= 4:
        raise AppError(400, "ERR_INVALID_ARGUMENT", "密级必须在 1-4 之间")
    _ensure_dept(user, dept_id)
    _ensure_level(user, security_level)

    # request_id 是幂等键：同一次请求因超时重发时，第二次直接 409，
    # 防止同一个文件建出两条任务
    pool = _get_pool()
    if await pool.fetchval("SELECT 1 FROM ingest_task WHERE request_id = $1", request_id):
        raise AppError(409, "ERR_DUPLICATE", "request_id 已使用")

    path, md5, size = await _save_upload(file)

    # MD5 是文件内容指纹：内容完全相同（哪怕文件名不同）就视为同一份文件。
    # 同部门已入库的直接返回已有文档，应答里 dedup=True 表示「去重命中」
    existing = await pool.fetchrow(
        """SELECT id, task_id FROM document
            WHERE md5 = $1 AND dept_id = $2 AND index_status = 'indexed'""",
        md5,
        dept_id,
    )
    if existing:
        path.unlink(missing_ok=True)
        doc_id = str(existing["id"])
        await _write_audit(
            request, user,
            action="upload", started=started, request_id=request_id,
            dept_id=dept_id, resource_id=doc_id,
        )
        return UploadResponse(
            task_id=str(existing["task_id"]) if existing["task_id"] else "",
            request_id=request_id,
            doc_id=doc_id,
            dedup=True,
        )

    # 相同内容正在处理中（在途，inflight）：复用已有任务，
    # 避免同一文件被重复解析、重复写库；此时 doc_id 还是空，等 Worker 完成
    inflight = await pool.fetchrow(
        """SELECT id FROM ingest_task
            WHERE file_md5 = $1 AND dept_id = $2
              AND status IN ('pending', 'parsing')
            ORDER BY created_at DESC
            LIMIT 1""",
        md5,
        dept_id,
    )
    if inflight:
        path.unlink(missing_ok=True)
        await _write_audit(
            request, user,
            action="upload", started=started, request_id=request_id,
            dept_id=dept_id,
        )
        return UploadResponse(
            task_id=str(inflight["id"]),
            request_id=request_id,
            doc_id=None,
            dedup=True,
        )

    try:
        task_id = await pool.fetchval(
            """INSERT INTO ingest_task
                   (request_id, file_md5, original_name, file_path, file_size, dept_id,
                    security_level, uploader_id, status)
               VALUES ($1, $2, $3, $4, $5, $6, $7, $8, 'pending')
               RETURNING id""",
            request_id,
            md5,
            file.filename or path.name,
            str(path),
            size,
            dept_id,
            security_level,
            user.user_id,
        )
    except UniqueViolationError as exc:
        # 上面的 SELECT 检查与 INSERT 之间存在 TOCTOU 窗口：
        # 两个并发请求可能同时通过检查，真正的去重由 request_id 唯一约束兜底。
        # 不兜住会变成 500，这里按业务冲突返回 409，并清掉本次落盘的文件。
        path.unlink(missing_ok=True)
        raise AppError(409, "ERR_DUPLICATE", "request_id 已使用") from exc

    try:
        # Celery 的投递是同步阻塞调用，放到线程里避免卡住事件循环
        await asyncio.to_thread(
            parse_document_task.apply_async,
            args=[str(task_id)],
            queue=QUEUE_PARSE,
            headers={"trace_id": trace_id_ctx.get() or ""},
        )
    except Exception as exc:
        # 队列不可用时不假装成功：任务标失败，文件保留以便后续重投
        await pool.execute(
            """UPDATE ingest_task
                  SET status = 'failed', error_msg = $2
                WHERE id = $1""",
            task_id,
            f"投递失败: {exc}",
        )
        await _write_audit(
            request, user,
            action="upload", started=started, request_id=request_id,
            dept_id=dept_id, result_status="error",
        )
        raise AppError(503, "ERR_QUEUE_UNAVAILABLE", "任务队列不可用，请稍后重试") from exc

    await _write_audit(
        request, user,
        action="upload", started=started, request_id=request_id,
        dept_id=dept_id,
    )

    return UploadResponse(
        task_id=str(task_id),
        request_id=request_id,
        doc_id=None,
        dedup=False,
    )


# ---------------------------------------------------------------- 任务状态

@router.get("/tasks", response_model=TaskListPage)
async def list_tasks(
    status: str | None = None,
    page: int = 1,
    size: int = 20,
    user: UserCtx = Depends(get_current_user),
) -> TaskListPage:
    """任务列表：普通用户只看自己，Manager 看本部门范围，Admin 全局。"""
    if page < 1:
        raise AppError(400, "ERR_INVALID_ARGUMENT", "page 必须大于 0")
    if not 1 <= size <= 100:
        raise AppError(400, "ERR_INVALID_ARGUMENT", "size 必须在 1-100 之间")

    params: list[object] = []
    conditions: list[str] = _task_visibility(user, params, prefix="t.")

    if status:
        params.append(status)
        conditions.append(f"t.status = ${len(params)}")

    where = " AND ".join(conditions) if conditions else "TRUE"
    params.extend([size, (page - 1) * size])

    rows = await _get_pool().fetch(
        f"""SELECT t.id, t.status, t.parser_engine, t.retry_count,
                   t.error_msg, t.created_at, t.finished_at, t.original_name,
                   (SELECT d.id FROM document d WHERE d.task_id = t.id LIMIT 1) AS doc_id,
                   COUNT(*) OVER() AS total
              FROM ingest_task t
             WHERE {where}
             ORDER BY t.created_at DESC
             LIMIT ${len(params) - 1} OFFSET ${len(params)}""",
        *params,
    )

    total = int(rows[0]["total"]) if rows else 0
    return TaskListPage(
        total=total,
        page=page,
        size=size,
        items=[
            TaskStatus(
                task_id=str(row["id"]),
                status=row["status"],
                parser_engine=row["parser_engine"],
                retry_count=row["retry_count"],
                doc_id=str(row["doc_id"]) if row["doc_id"] else None,
                error=row["error_msg"],
                created_at=row["created_at"].isoformat(),
                finished_at=row["finished_at"].isoformat() if row["finished_at"] else None,
                file_name=row["original_name"],
            )
            for row in rows
        ],
    )


@router.get("/tasks/{task_id}", response_model=TaskStatus)
async def get_task_status(
    task_id: str,
    user: UserCtx = Depends(get_current_user),
) -> TaskStatus:
    """查询入库任务。非本人且非管理角色一律 404，不泄露任务是否存在。"""
    try:
        uid = uuid.UUID(task_id)
    except ValueError as exc:
        raise AppError(422, "ERR_INVALID_ARGUMENT", "task_id 格式不正确") from exc

    row = await _get_pool().fetchrow(
        """SELECT t.id, t.status, t.parser_engine, t.retry_count, t.uploader_id,
                  t.dept_id, t.error_msg, t.created_at, t.finished_at,
                  (SELECT d.id FROM document d WHERE d.task_id = t.id LIMIT 1) AS doc_id
             FROM ingest_task t
            WHERE t.id = $1""",
        uid,
    )
    if row is None or not can_view_task(
        user, uploader_id=row["uploader_id"], dept_id=row["dept_id"]
    ):
        raise AppError(404, "ERR_NOT_FOUND", "任务不存在")

    return TaskStatus(
        task_id=str(row["id"]),
        status=row["status"],
        parser_engine=row["parser_engine"],
        retry_count=row["retry_count"],
        doc_id=str(row["doc_id"]) if row["doc_id"] else None,
        error=row["error_msg"],
        created_at=row["created_at"].isoformat(),
        finished_at=row["finished_at"].isoformat() if row["finished_at"] else None,
        file_name=None,
    )


# ---------------------------------------------------------------- 权限感知检索

@router.post("/search", response_model=SearchResponse)
async def search_documents(
    payload: SearchRequest,
    request: Request,
    user: UserCtx = Depends(get_current_user),
    _rl: None = Depends(rate_limit.rate_limited("search")),
) -> SearchResponse:
    """检索片段。权限条件由服务端决定，请求参数只能在同一方向上收窄。"""
    started = time.perf_counter()

    if payload.dept_id:
        _ensure_dept(user, payload.dept_id)

    # 最终密级上限 = min(请求值, JWT 上限)，请求值不能放大
    max_level = user.max_level
    if payload.security_level is not None:
        max_level = min(payload.security_level, user.max_level)

    hits, total, degraded = await retrieval.search_chunks(
        _get_pool(),
        query=payload.query.strip(),
        dept_scope=user.dept_scope,
        max_level=max_level,
        dept_id=payload.dept_id,
        doc_type=payload.doc_type,
        top_k=payload.top_k,
    )

    doc_ids = sorted({hit["doc_id"] for hit in hits})
    await _write_audit(
        request, user,
        action="search", started=started, request_id=payload.request_id,
        dept_id=user.dept_id, prompt=payload.query, doc_ids=doc_ids,
    )

    return SearchResponse(
        request_id=payload.request_id,
        degraded=degraded,
        total=total,
        hits=[SearchHit(**hit) for hit in hits],
    )


# ---------------------------------------------------------------- 工作台统计

@router.get("/stats", response_model=KbStats)
async def get_stats(
    user: UserCtx = Depends(get_current_user),
) -> KbStats:
    """工作台统计：文档、切片、任务、草稿与本周使用量。

    全部按调用者可见范围计算：文档受部门范围 + 密级上限约束，
    任务按角色收窄（本人 / 本部门 / 全局），草稿只统计本人。
    """
    pool = _get_pool()

    # 文档与切片：与列表、检索保持同一套权限口径
    params: list[object] = []
    conditions: list[str] = []
    if "*" not in user.dept_scope:
        params.append(list(user.dept_scope))
        conditions.append(f"dept_id = ANY(${len(params)}::text[])")
    params.append(user.max_level)
    conditions.append(f"security_level <= ${len(params)}")

    doc_row = await pool.fetchrow(
        f"""SELECT count(*) AS total,
                   count(*) FILTER (WHERE index_status = 'indexed') AS indexed,
                   count(*) FILTER (WHERE index_status = 'failed') AS failed,
                   coalesce(sum(chunk_count), 0) AS chunks
              FROM document
             WHERE {' AND '.join(conditions)}""",
        *params,
    )

    # 任务可见性与任务列表共用同一套规则
    task_params: list[object] = []
    task_conditions = _task_visibility(user, task_params)

    task_row = await pool.fetchrow(
        f"""SELECT
                   count(*) FILTER (
                       WHERE status IN ('pending','parsing','embedding','indexing')
                   ) AS active,
                   count(*) FILTER (WHERE status = 'failed') AS failed,
                   count(*) FILTER (WHERE status = 'dead') AS dead
              FROM ingest_task
             WHERE {' AND '.join(task_conditions) if task_conditions else 'TRUE'}""",
        *task_params,
    )

    # 草稿挂在 conversation 下，本人维度取 conversation.user_id
    draft_row = await pool.fetchrow(
        """SELECT count(*) AS total,
                  count(*) FILTER (WHERE d.status = 'awaiting_confirm') AS awaiting
             FROM draft d
             JOIN conversation c ON c.id = d.conversation_id
            WHERE c.user_id = $1""",
        user.user_id,
    )

    # 本周使用量：问答与检索共用 search 审计，起草与确认各记一条
    week_usage = await pool.fetchval(
        """SELECT count(*) FROM audit_log
            WHERE user_id = $1
              AND action IN ('search', 'draft', 'confirm')
              AND created_at >= date_trunc('week', now())""",
        user.user_id,
    )

    return KbStats(
        documents_total=int(doc_row["total"]),
        documents_indexed=int(doc_row["indexed"]),
        documents_failed=int(doc_row["failed"]),
        chunks_total=int(doc_row["chunks"]),
        tasks_active=int(task_row["active"]),
        tasks_failed=int(task_row["failed"]),
        tasks_dead=int(task_row["dead"]),
        drafts_total=int(draft_row["total"]),
        drafts_awaiting_confirm=int(draft_row["awaiting"]),
        week_usage=int(week_usage or 0),
    )


# ---------------------------------------------------------------- 文档列表

@router.get("/documents", response_model=DocumentListPage)
async def list_documents(
    dept_id: str | None = None,
    security_level: int | None = None,
    status: str | None = None,
    q: str | None = None,
    page: int = 1,
    size: int = 20,
    user: UserCtx = Depends(get_current_user),
) -> DocumentListPage:
    """文档列表：自动按调用者可读范围过滤，管理端与知识库页共用。"""
    if page < 1:
        raise AppError(400, "ERR_INVALID_ARGUMENT", "page 必须大于 0")
    if not 1 <= size <= 100:
        raise AppError(400, "ERR_INVALID_ARGUMENT", "size 必须在 1-100 之间")
    if dept_id:
        _ensure_dept(user, dept_id)

    params: list[object] = []
    conditions: list[str] = []

    # 权限条件：与检索保持同一套规则
    if "*" not in user.dept_scope:
        params.append(list(user.dept_scope))
        conditions.append(f"dept_id = ANY(${len(params)}::text[])")
    params.append(user.max_level)
    conditions.append(f"security_level <= ${len(params)}")

    if dept_id:
        params.append(dept_id)
        conditions.append(f"dept_id = ${len(params)}")
    if security_level is not None:
        params.append(min(security_level, user.max_level))
        conditions.append(f"security_level <= ${len(params)}")
    if status:
        params.append(status)
        conditions.append(f"index_status = ${len(params)}")
    if q:
        params.append(f"%{q.strip()}%")
        conditions.append(f"title ILIKE ${len(params)}")

    where = " AND ".join(conditions) if conditions else "TRUE"
    params.extend([size, (page - 1) * size])

    rows = await _get_pool().fetch(
        f"""SELECT id, title, dept_id, security_level, doc_type, page_count,
                   chunk_count, index_status, version, created_at,
                   COUNT(*) OVER() AS total
              FROM document
             WHERE {where}
             ORDER BY created_at DESC
             LIMIT ${len(params) - 1} OFFSET ${len(params)}""",
        *params,
    )

    total = int(rows[0]["total"]) if rows else 0
    items = [
        DocumentDetail(
            doc_id=str(row["id"]),
            title=row["title"],
            dept_id=row["dept_id"],
            security_level=row["security_level"],
            doc_type=row["doc_type"],
            page_count=row["page_count"],
            chunk_count=row["chunk_count"],
            index_status=row["index_status"],
            version=row["version"],
            created_at=row["created_at"].isoformat(),
        )
        for row in rows
    ]
    return DocumentListPage(total=total, page=page, size=size, items=items)


# ---------------------------------------------------------------- 文档详情

@router.get("/documents/{doc_id}", response_model=DocumentDetail)
async def get_document(
    doc_id: str,
    user: UserCtx = Depends(get_current_user),
) -> DocumentDetail:
    """文档元数据；越权或不存在的文档统一按可读性校验处理。"""
    try:
        uid = uuid.UUID(doc_id)
    except ValueError as exc:
        raise AppError(422, "ERR_INVALID_ARGUMENT", "doc_id 格式不正确") from exc

    row = await _get_pool().fetchrow(
        """SELECT id, title, dept_id, security_level, doc_type, page_count,
                  chunk_count, index_status, version, created_at
             FROM document
            WHERE id = $1""",
        uid,
    )
    if row is None:
        raise AppError(404, "ERR_NOT_FOUND", "文档不存在")
    _ensure_dept(user, row["dept_id"])
    _ensure_level(user, row["security_level"])

    return DocumentDetail(
        doc_id=str(row["id"]),
        title=row["title"],
        dept_id=row["dept_id"],
        security_level=row["security_level"],
        doc_type=row["doc_type"],
        page_count=row["page_count"],
        chunk_count=row["chunk_count"],
        index_status=row["index_status"],
        version=row["version"],
        created_at=row["created_at"].isoformat(),
    )


# ---------------------------------------------------------------- 切片分页

@router.get("/documents/{doc_id}/chunks", response_model=ChunkPage)
async def list_chunks(
    doc_id: str,
    page: int = 1,
    size: int = 20,
    user: UserCtx = Depends(get_current_user),
) -> ChunkPage:
    """分页读取切片原文；文档必须在可读范围内。"""
    if page < 1:
        raise AppError(400, "ERR_INVALID_ARGUMENT", "page 必须大于 0")
    if not 1 <= size <= 100:
        raise AppError(400, "ERR_INVALID_ARGUMENT", "size 必须在 1-100 之间")

    try:
        uid = uuid.UUID(doc_id)
    except ValueError as exc:
        raise AppError(422, "ERR_INVALID_ARGUMENT", "doc_id 格式不正确") from exc

    pool = _get_pool()
    doc = await pool.fetchrow(
        "SELECT id, dept_id, security_level FROM document WHERE id = $1", uid
    )
    if doc is None:
        raise AppError(404, "ERR_NOT_FOUND", "文档不存在")
    _ensure_dept(user, doc["dept_id"])
    _ensure_level(user, doc["security_level"])

    total = await pool.fetchval(
        "SELECT count(*) FROM doc_chunk WHERE document_id = $1", uid
    )
    rows = await pool.fetch(
        """SELECT id, seq, page_no, content, token_count
             FROM doc_chunk
            WHERE document_id = $1
            ORDER BY seq
            LIMIT $2 OFFSET $3""",
        uid,
        size,
        (page - 1) * size,
    )

    return ChunkPage(
        total=int(total),
        page=page,
        size=size,
        items=[
            ChunkItem(
                chunk_id=str(row["id"]),
                seq=row["seq"],
                page_no=row["page_no"],
                content=row["content"],
                token_count=row["token_count"],
            )
            for row in rows
        ],
    )
