"""导出接口：Manager（仅本部门）/ Admin（全局），强制水印与审计。"""
import asyncio
import time
import uuid
from datetime import datetime
from urllib.parse import quote

from fastapi import APIRouter, Depends, Request
from fastapi.responses import Response

from .. import audit, db
from ..errors import AppError
from ..logging import trace_id_ctx
from ..schemas.export import ExportRequest
from ..security import UserCtx, get_current_user
from ..services import export, rate_limit

router = APIRouter(tags=["export"])

# 导入权限只给负责人和管理员（docs/03 权限矩阵）
_EXPORT_ROLES = {"manager", "admin"}


@router.post("/v1/export")
async def export_document(
    payload: ExportRequest,
    request: Request,
    user: UserCtx = Depends(get_current_user),
    _rl: None = Depends(rate_limit.rate_limited("export")),
) -> Response:
    """导出 PDF。文件带「用户名 + 导出时间」水印，操作留痕。"""
    started = time.perf_counter()
    role = user.role.lower()
    if role not in _EXPORT_ROLES:
        raise AppError(403, "ERR_FORBIDDEN", "当前角色无导出权限")

    try:
        doc_uuid = uuid.UUID(payload.doc_id)
    except ValueError as exc:
        raise AppError(422, "ERR_INVALID_ARGUMENT", "doc_id 格式不正确") from exc

    pool = db.get_pool()
    if pool is None:
        raise AppError(503, "ERR_DB_UNAVAILABLE", "数据库未就绪")

    doc = await pool.fetchrow(
        """SELECT id, title, dept_id, security_level
             FROM document WHERE id = $1""",
        doc_uuid,
    )
    if doc is None:
        raise AppError(404, "ERR_NOT_FOUND", "文档不存在")

    # 负责人只能导出本部门；管理员全局，但同样受密级上限约束
    if role == "manager" and doc["dept_id"] != user.dept_id:
        raise AppError(403, "ERR_FORBIDDEN", "只能导出本部门文档")
    if doc["security_level"] > user.max_level:
        raise AppError(403, "ERR_FORBIDDEN", "密级超过上限")

    rows = await pool.fetch(
        """SELECT content FROM doc_chunk
            WHERE document_id = $1 ORDER BY seq""",
        doc_uuid,
    )
    content = "\n".join(row["content"] for row in rows)

    # 水印：用户标识 + 导出时间，便于事后追溯
    watermark = f"{user.user_id} {datetime.now():%Y-%m-%d %H:%M}"
    pdf_bytes = await asyncio.to_thread(
        export.render_pdf,
        title=doc["title"],
        content=content,
        watermark=watermark,
    )

    # 审计必须在响应返回前落库
    await audit.write_audit(
        user_id=user.user_id,
        action="export",
        trace_id=trace_id_ctx.get(),
        role=user.role,
        dept_id=doc["dept_id"],
        resource_type="document",
        resource_id=str(doc_uuid),
        latency_ms=int((time.perf_counter() - started) * 1000),
        ip=request.client.host if request.client else None,
    )

    filename = quote(f"{doc['title']}.pdf")
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f"attachment; filename*=UTF-8''{filename}",
        },
    )
