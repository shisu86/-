"""知识库接口：上传入库、权限感知检索、切片分页。

第一阶段（B1）的边界：
- 只支持 docx，解析在请求内同步完成，暂不引入 Celery；
- 切片写入 PG 后即标记 document.index_status='indexed'，
  这是过渡约定；B2 接入 Milvus/ES 后，只有双索引就绪才置 indexed；
- 检索只走 PG 关键词一路，degraded 恒为 false，B3 接入双路后才有真实降级。
"""
import hashlib
import time
import uuid
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, Request, UploadFile

from .. import audit, db
from ..errors import AppError
from ..logging import trace_id_ctx
from ..schemas.kb import (
    ChunkItem,
    ChunkPage,
    DocumentDetail,
    DocumentListPage,
    SearchHit,
    SearchRequest,
    SearchResponse,
    UploadResponse,
)
from ..security import UserCtx, get_current_user
from ..services import chunking, parse, retrieval
from ..settings import settings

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
        raise AppError(400, "ERR_UNSUPPORTED_TYPE", "当前仅支持 docx 文件")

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
) -> UploadResponse:
    """上传并同步解析入库。

    B1 阶段同步执行解析与切片，响应返回时数据已可检索；
    B2 改为建任务后立即返回，由 Celery 在后台处理。
    """
    started = time.perf_counter()

    # 参数与权限：先校验，避免无谓落盘
    if not request_id.strip():
        raise AppError(400, "ERR_INVALID_ARGUMENT", "request_id 不能为空")
    if not 1 <= security_level <= 4:
        raise AppError(400, "ERR_INVALID_ARGUMENT", "密级必须在 1-4 之间")
    _ensure_dept(user, dept_id)
    _ensure_level(user, security_level)

    pool = _get_pool()
    if await pool.fetchval("SELECT 1 FROM ingest_task WHERE request_id = $1", request_id):
        raise AppError(409, "ERR_DUPLICATE", "request_id 已使用")

    path, md5, size = await _save_upload(file)

    # 同部门同内容且已索引：直接返回已有文档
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

    task_id = await pool.fetchval(
        """INSERT INTO ingest_task
               (request_id, file_md5, original_name, file_path, file_size, dept_id,
                security_level, uploader_id, status, started_at)
           VALUES ($1, $2, $3, $4, $5, $6, $7, $8, 'parsing', now())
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

    try:
        paragraphs = parse.parse_document(path)
        chunks = chunking.chunk_paragraphs(paragraphs)
        if not chunks:
            raise parse.ParseError("切片结果为空")
        title = parse.guess_title(paragraphs, Path(file.filename or "未命名文档").stem)

        # document 与切片在同一事务里写入，避免出现「有文档没切片」的中间态
        async with pool.acquire() as conn:
            async with conn.transaction():
                doc_id = await conn.fetchval(
                    """INSERT INTO document
                           (task_id, md5, title, dept_id, security_level, doc_type,
                            source_path, chunk_count, index_status, created_by)
                       VALUES ($1, $2, $3, $4, $5, $6, $7, $8, 'indexed', $9)
                       RETURNING id""",
                    task_id,
                    md5,
                    title,
                    dept_id,
                    security_level,
                    path.suffix.lstrip("."),
                    str(path),
                    len(chunks),
                    user.user_id,
                )
                await conn.executemany(
                    """INSERT INTO doc_chunk (document_id, seq, content, token_count)
                       VALUES ($1, $2, $3, $4)""",
                    [
                        (doc_id, index, text, chunking.estimate_tokens(text))
                        for index, text in enumerate(chunks, start=1)
                    ],
                )
    except parse.ParseError as exc:
        await pool.execute(
            """UPDATE ingest_task
                  SET status = 'failed', error_msg = $2, finished_at = now()
                WHERE id = $1""",
            task_id,
            str(exc),
        )
        path.unlink(missing_ok=True)
        await _write_audit(
            request, user,
            action="upload", started=started, request_id=request_id,
            dept_id=dept_id, result_status="error",
        )
        raise AppError(400, "ERR_PARSE_FAILED", str(exc)) from exc

    await pool.execute(
        "UPDATE ingest_task SET status = 'success', finished_at = now() WHERE id = $1",
        task_id,
    )
    await _write_audit(
        request, user,
        action="upload", started=started, request_id=request_id,
        dept_id=dept_id, resource_id=str(doc_id),
    )

    return UploadResponse(
        task_id=str(task_id),
        request_id=request_id,
        doc_id=str(doc_id),
        dedup=False,
    )


# ---------------------------------------------------------------- 权限感知检索

@router.post("/search", response_model=SearchResponse)
async def search_documents(
    payload: SearchRequest,
    request: Request,
    user: UserCtx = Depends(get_current_user),
) -> SearchResponse:
    """检索片段。权限条件由服务端决定，请求参数只能在同一方向上收窄。"""
    started = time.perf_counter()

    if payload.dept_id:
        _ensure_dept(user, payload.dept_id)

    # 最终密级上限 = min(请求值, JWT 上限)，请求值不能放大
    max_level = user.max_level
    if payload.security_level is not None:
        max_level = min(payload.security_level, user.max_level)

    hits, total = await retrieval.search_chunks(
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
        degraded=False,
        total=total,
        hits=[SearchHit(**hit) for hit in hits],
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
