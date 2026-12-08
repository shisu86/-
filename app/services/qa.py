"""知识问答：检索 → 拼 prompt → 流式生成 → 审计。

SSE 事件协议（前端按 event 名分发）：
    event: meta    {"request_id": ..., "degraded": bool, "sources": [...]}
    event: delta   {"text": "生成片段"}
    event: error   {"code": "...", "message": "..."}
    event: done    {"request_id": ..., "degraded": ...}
    : ping          注释行，15 秒无输出时保活

引用规则：
- 材料按检索顺序编号 [1]..[n]，模型回答必须用编号标注依据；
- 检索为空时不调用模型，直接返回「未检索到」，避免模型凭空作答。

断线与取消：
- 每次输出前检查客户端是否断开，断开即停止生成，避免继续消耗模型；
- 无论正常结束、报错还是断开，都在 finally 里写审计（只追加）。
"""
import asyncio
import json
import logging
import time

from .. import audit
from ..clients import llm
from ..logging import trace_id_ctx
from ..settings import settings
from . import retrieval

logger = logging.getLogger("app.services.qa")

# 材料不足时明确说不知道，禁止编造，是政务场景的硬要求
SYSTEM_PROMPT = (
    "你是政务公文问答助手。只能依据用户提供的材料回答，禁止编造或补充材料之外的信息。"
    "回答中的每条结论都要用材料编号标注依据，例如 [1]；"
    "材料不足以回答时，直接说明「现有材料无法回答该问题」。"
)

# 流式生成时，超过该时长没有新内容就发一次心跳，避免网关断开空闲连接
HEARTBEAT_SECONDS = 15


def build_messages(query: str, hits: list[dict]) -> list[dict]:
    """把检索结果拼成对话消息，材料带编号便于模型引用。"""
    context = "\n\n".join(
        f"[{index}] {hit['title']}\n{hit.get('content') or hit['snippet']}"
        for index, hit in enumerate(hits, start=1)
    )
    user_content = f"以下是可用的内部材料：\n\n{context}\n\n问题：{query}"
    return [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": user_content},
    ]


def _sse(event: str, data: dict) -> str:
    """SSE 事件：event 行 + data 行 + 空行。中文不转义，前端直接解析。"""
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


async def stream_answer(
    *,
    request,
    user,
    query: str,
    request_id: str | None,
    dept_id: str | None,
    security_level: int | None,
    doc_type: str | None,
    top_k: int,
    pool,
    client_ip: str | None = None,
):
    """异步事件生成器，由 API 层包成 StreamingResponse。"""
    started = time.perf_counter()

    # 最终密级上限 = min(请求值, JWT 上限)，请求只能向下收窄
    max_level = user.max_level
    if security_level is not None:
        max_level = min(security_level, user.max_level)

    hits, _, degraded = await retrieval.search_chunks(
        pool,
        query=query,
        dept_scope=user.dept_scope,
        max_level=max_level,
        dept_id=dept_id,
        doc_type=doc_type,
        top_k=top_k,
    )
    doc_ids = sorted({hit["doc_id"] for hit in hits})

    sources = [
        {"n": index, "doc_id": hit["doc_id"], "title": hit["title"]}
        for index, hit in enumerate(hits, start=1)
    ]
    yield _sse(
        "meta",
        {"request_id": request_id, "degraded": degraded, "sources": sources},
    )

    status = "ok"
    answer_parts: list[str] = []

    try:
        if not hits:
            text = "现有材料中未检索到与问题相关的内容。"
            answer_parts.append(text)
            yield _sse("delta", {"text": text})
        else:
            iterator = llm.stream_chat(build_messages(query, hits)).__aiter__()
            while True:
                try:
                    delta = await asyncio.wait_for(
                        iterator.__anext__(), timeout=HEARTBEAT_SECONDS
                    )
                except asyncio.TimeoutError:
                    # 模型还在思考：发心跳保活，然后继续等
                    yield ": ping\n\n"
                    continue
                except StopAsyncIteration:
                    break

                # 客户端断开就停止生成，别让模型继续空转
                if await request.is_disconnected():
                    status = "aborted"
                    break

                answer_parts.append(delta)
                yield _sse("delta", {"text": delta})

        yield _sse(
            "done",
            {"request_id": request_id, "degraded": degraded, "status": status},
        )
    except llm.LLMError as exc:
        status = "error"
        logger.warning("问答生成失败: %s", exc)
        yield _sse(
            "error",
            {"code": "ERR_LLM_UNAVAILABLE", "message": "回答生成失败，请稍后重试"},
        )
    except asyncio.CancelledError:
        status = "aborted"
        raise
    finally:
        # 审计必须在结束时落库：正常、报错、断线都要留痕
        try:
            await asyncio.shield(
                audit.write_audit(
                    user_id=user.user_id,
                    # 数据字典里问答与检索统一记为 search
                    action="search",
                    request_id=request_id,
                    trace_id=trace_id_ctx.get(),
                    role=user.role,
                    dept_id=user.dept_id,
                    prompt=query,
                    retrieved_doc_ids=doc_ids,
                    latency_ms=int((time.perf_counter() - started) * 1000),
                    degraded=degraded,
                    result_status=status,
                    ip=client_ip,
                )
            )
        except Exception:
            logger.exception("问答审计写入失败: request_id=%s", request_id)
