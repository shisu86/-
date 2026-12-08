"""公文起草接口：SSE 流式生成 + 人工确认保存。

事件流（docs/05 3.5）：
    event: sources   检索到的素材（带编号）
    event: token     生成片段
    event: interrupt 生成结束，等待人工确认（thread_id 用于提交定稿）
    event: error     生成失败

确认接口（docs/05 3.6）：提交人工修改后的全文，保存定稿与差异。
"""
import asyncio
import json
import logging
import time
import uuid

from fastapi import APIRouter, Depends, Request
from fastapi.responses import StreamingResponse
from langgraph.types import Command

from .. import audit, db
from ..clients import llm
from ..errors import AppError
from ..logging import trace_id_ctx
from ..schemas.draft import (
    DraftConfirmRequest,
    DraftListItem,
    DraftListPage,
    DraftRequest,
)
from ..security import UserCtx, get_current_user
from ..services import draft, draft_graph, idempotency, rate_limit, retrieval
from ..settings import settings

router = APIRouter(prefix="/v1/draft", tags=["draft"])

logger = logging.getLogger("app.api.draft")

DRAFT_SYSTEM_PROMPT = (
    "你是政务公文起草助手。根据用户给出的要点起草公文，语言规范、结构完整。"
    "可以参考提供的材料，但不要编造文号、日期、人名等材料之外的事实。"
)

# 确认接口的幂等/竞态都靠状态条件更新兜底
_CONFIRMABLE = "awaiting_confirm"


def _sse(event: str, data: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


def _draft_messages(points: str, hits: list[dict]) -> list[dict]:
    context = "\n\n".join(
        f"[{index}] {hit['title']}\n{hit.get('content') or hit['snippet']}"
        for index, hit in enumerate(hits, start=1)
    )
    return [
        {"role": "system", "content": DRAFT_SYSTEM_PROMPT},
        {
            "role": "user",
            "content": f"起草要点：{points}\n\n可参考资料：\n{context}\n\n请直接输出公文全文。",
        },
    ]


async def _write_audit(
    request: Request,
    user: UserCtx,
    *,
    action: str,
    request_id: str | None,
    prompt: str,
    doc_ids: list[str],
    started: float,
    result_status: str = "ok",
    degraded: bool = False,
) -> None:
    await audit.write_audit(
        user_id=user.user_id,
        action=action,
        request_id=request_id,
        trace_id=trace_id_ctx.get(),
        role=user.role,
        dept_id=user.dept_id,
        prompt=prompt,
        retrieved_doc_ids=doc_ids,
        latency_ms=int((time.perf_counter() - started) * 1000),
        degraded=degraded,
        result_status=result_status,
        ip=request.client.host if request.client else None,
    )


@router.get("", response_model=DraftListPage)
async def list_drafts(
    user: UserCtx = Depends(get_current_user),
) -> DraftListPage:
    """我的草稿：只返回本人创建的记录。"""
    rows = await asyncio.to_thread(draft.list_by_user, user.user_id)
    return DraftListPage(
        total=len(rows),
        items=[
            DraftListItem(
                thread_id=row["thread_id"],
                title=row["title"],
                status=row["status"],
                updated_at=row["updated_at"].isoformat(),
            )
            for row in rows
        ],
    )


@router.post("/stream")
async def draft_stream(
    payload: DraftRequest,
    request: Request,
    user: UserCtx = Depends(get_current_user),
    _rl: None = Depends(rate_limit.rate_limited("draft")),
) -> StreamingResponse:
    """流式起草。生成完成后进入人工确认，不返回最终定稿。"""
    pool = db.get_pool()
    if pool is None:
        raise AppError(503, "ERR_DB_UNAVAILABLE", "数据库未就绪")

    async def events():
        started = time.perf_counter()

        # 幂等：同一 request_id 只允许一次起草
        existing = await asyncio.to_thread(
            draft.find_by_request, payload.request_id
        )
        if existing:
            yield _sse(
                "error",
                {
                    "code": "ERR_DUPLICATE",
                    "message": "该请求已处理",
                    "thread_id": existing["thread_id"],
                    "status": existing["status"],
                },
            )
            return

        thread_id = payload.thread_id or f"draft-{uuid.uuid4().hex}"
        title = payload.points[:30]
        await asyncio.to_thread(
            draft.create_pending,
            thread_id=thread_id,
            request_id=payload.request_id,
            user_id=user.user_id,
            dept_id=user.dept_id,
            title=title,
        )

        hits, _, degraded = await retrieval.search_chunks(
            pool,
            query=payload.points,
            dept_scope=user.dept_scope,
            max_level=user.max_level,
            top_k=5,
        )
        doc_ids = sorted({hit["doc_id"] for hit in hits})
        sources = [
            {"n": index, "doc_id": hit["doc_id"], "title": hit["title"]}
            for index, hit in enumerate(hits, start=1)
        ]
        yield _sse("sources", {"sources": sources, "degraded": degraded})

        text = ""
        status = "ok"
        try:
            async for delta in llm.stream_chat(_draft_messages(payload.points, hits)):
                if await request.is_disconnected():
                    status = "aborted"
                    break
                text += delta
                yield _sse("token", {"text": delta})

            if status == "aborted":
                await asyncio.to_thread(draft.mark_aborted, thread_id)
                return

            # 初稿落库并进入等待确认；有 checkpoint 时由图在 interrupt 处暂停
            await asyncio.to_thread(draft.mark_awaiting, thread_id, text)
            if draft_graph.has_checkpointer():
                await draft_graph.get_graph().ainvoke(
                    {
                        "thread_id": thread_id,
                        "request_id": payload.request_id,
                        "user_id": user.user_id,
                        "title": title,
                        "original_content": text,
                        "status": _CONFIRMABLE,
                    },
                    draft_graph.thread_config(thread_id),
                )
            yield _sse(
                "interrupt",
                {"thread_id": thread_id, "status": _CONFIRMABLE},
            )
        except llm.LLMError as exc:
            status = "error"
            await asyncio.to_thread(draft.mark_aborted, thread_id)
            logger.warning("起草生成失败: %s", exc)
            yield _sse(
                "error",
                {"code": "ERR_LLM_UNAVAILABLE", "message": "生成失败，请稍后重试"},
            )
        finally:
            try:
                await asyncio.shield(
                    _write_audit(
                        request,
                        user,
                        action="draft",
                        request_id=payload.request_id,
                        prompt=payload.points,
                        doc_ids=doc_ids,
                        started=started,
                        result_status=status,
                        degraded=degraded,
                    )
                )
            except Exception:
                logger.exception("起草审计写入失败")

    return StreamingResponse(
        events(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.post("/{thread_id}/confirm")
async def confirm_draft(
    thread_id: str,
    payload: DraftConfirmRequest,
    request: Request,
    user: UserCtx = Depends(get_current_user),
    _rl: None = Depends(rate_limit.rate_limited("confirm")),
) -> dict:
    """提交人工定稿；记录 AI 初稿与修改差异。

    幂等（docs/11 5.3）：同一个 request_id 重发时返回首次结果，
    而不是因为草稿已 saved 报 409——前端超时重试不应该看到「已保存」错误。
    不同 request_id 重复确认同一草稿，仍然按状态返回 409。
    """
    started = time.perf_counter()
    pool = db.get_pool()
    if pool is None:
        raise AppError(503, "ERR_DB_UNAVAILABLE", "数据库未就绪")

    state = await idempotency.begin(
        pool,
        request_id=payload.request_id,
        user_id=user.user_id,
        action="draft_confirm",
        ttl_seconds=settings.idempotency_ttl_seconds,
    )
    if state.state == idempotency.DONE:
        logger.info("确认请求重放: request_id=%s", payload.request_id)
        return {
            "code": 0,
            "status": "saved",
            "thread_id": state.response_ref or thread_id,
            "idempotent": True,
        }
    if state.state == idempotency.PROCESSING:
        raise AppError(409, "ERR_DUPLICATE", "请求处理中，请勿重复提交")

    try:
        row = await asyncio.to_thread(draft.get_for_confirm, thread_id)
        if row is None:
            raise AppError(404, "ERR_NOT_FOUND", "草稿不存在")
        if row["user_id"] != user.user_id:
            raise AppError(403, "ERR_FORBIDDEN", "只能确认自己的草稿")
        if row["status"] == "saved":
            raise AppError(409, "ERR_DUPLICATE", "草稿已确认保存")
        if row["status"] != _CONFIRMABLE:
            raise AppError(422, "ERR_INVALID_STATE", "草稿当前状态不可确认")

        # 有 checkpoint 时恢复图；没有时直接保存（草稿状态以 PostgreSQL 为准）
        if draft_graph.has_checkpointer():
            await draft_graph.get_graph().ainvoke(
                Command(resume=payload.edited_content),
                draft_graph.thread_config(thread_id),
            )
        else:
            logger.info(
                "未启用 checkpoint，直接保存定稿: thread_id=%s", thread_id
            )

        saved = await asyncio.to_thread(
            draft.mark_confirmed, thread_id, payload.edited_content, user.user_id
        )
        if not saved:
            # 并发确认：另一个不同 request_id 的请求已先保存
            raise AppError(409, "ERR_DUPLICATE", "草稿已确认保存")

        await _write_audit(
            request,
            user,
            action="confirm",
            request_id=payload.request_id,
            prompt=payload.edited_content[:500],
            doc_ids=[],
            started=started,
        )
    except Exception:
        # 业务失败要释放幂等键，否则同一个 request_id 在窗口内永远 409
        await idempotency.fail(pool, payload.request_id)
        raise

    await idempotency.finish(pool, payload.request_id, thread_id)
    return {"code": 0, "status": "saved", "thread_id": thread_id}
