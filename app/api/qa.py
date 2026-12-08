"""知识问答接口：SSE 流式返回，带引用与降级标记。"""
from fastapi import APIRouter, Depends, Request
from fastapi.responses import StreamingResponse

from .. import db
from ..errors import AppError
from ..schemas.qa import QaRequest
from ..security import UserCtx, get_current_user
from ..services import qa, rate_limit

router = APIRouter(prefix="/v1/qa", tags=["qa"])


def _ensure_dept(user: UserCtx, dept_id: str) -> None:
    """科室必须在可读范围内；'*' 表示全局（管理员）。"""
    if "*" in user.dept_scope or dept_id in user.dept_scope:
        return
    raise AppError(403, "ERR_FORBIDDEN", "目标科室超出可读范围")


@router.post("/stream")
async def qa_stream(
    payload: QaRequest,
    request: Request,
    user: UserCtx = Depends(get_current_user),
    _rl: None = Depends(rate_limit.rate_limited("qa")),
) -> StreamingResponse:
    """流式问答。事件格式见 app/services/qa.py 顶部说明。"""
    if payload.dept_id:
        _ensure_dept(user, payload.dept_id)

    pool = db.get_pool()
    if pool is None:
        raise AppError(503, "ERR_DB_UNAVAILABLE", "数据库未就绪")

    client_ip = request.client.host if request.client else None

    return StreamingResponse(
        qa.stream_answer(
            request=request,
            user=user,
            query=payload.query.strip(),
            request_id=payload.request_id,
            dept_id=payload.dept_id,
            security_level=payload.security_level,
            doc_type=payload.doc_type,
            top_k=payload.top_k,
            pool=pool,
            client_ip=client_ip,
        ),
        media_type="text/event-stream",
        headers={
            # 关闭各级缓存与 Nginx 缓冲，否则流式会被攒成一整块
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
