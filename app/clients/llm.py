"""OpenAI 兼容的流式对话客户端（内网 vLLM）。

术语说明：
- SSE（Server-Sent Events）：服务端向客户端单向推送文本的事件流协议，
  每行以 `data:` 开头；本项目问答接口用它把生成内容逐段推给前端；
- 流式（stream）：大模型一边生成一边返回，首字延迟低，前端可以逐字显示。

只实现问答需要的最小能力：发送 messages、按段返回文本。
调用失败统一抛 LLMError，由问答服务转成 SSE error 事件。
"""
import json
import logging
from collections.abc import AsyncIterator

import httpx

from ..settings import settings

logger = logging.getLogger("app.clients.llm")


class LLMError(Exception):
    """大模型不可用或返回格式异常。"""


async def stream_chat(messages: list[dict]) -> AsyncIterator[str]:
    """流式生成回答，逐段产出文本。

    messages 为 OpenAI 格式：[{"role": "system"/"user"/"assistant", "content": ...}]
    """
    base_url = (settings.llm_base_url or "").rstrip("/")
    if not base_url:
        raise LLMError("未配置 LLM_BASE_URL，无法生成回答")

    payload = {
        "model": settings.llm_model,
        "messages": messages,
        "temperature": settings.llm_temperature,
        "max_tokens": settings.llm_max_tokens,
        "stream": True,
    }
    headers = {}
    if settings.llm_api_key:
        headers["Authorization"] = f"Bearer {settings.llm_api_key}"

    try:
        async with httpx.AsyncClient(timeout=settings.llm_timeout) as client:
            async with client.stream(
                "POST",
                f"{base_url}/chat/completions",
                json=payload,
                headers=headers,
            ) as response:
                response.raise_for_status()
                async for line in response.aiter_lines():
                    # 只关心 data 行；空行、注释行直接跳过
                    if not line.startswith("data:"):
                        continue
                    data = line[len("data:") :].strip()
                    if data == "[DONE]":
                        break
                    try:
                        chunk = json.loads(data)
                    except json.JSONDecodeError:
                        logger.warning("忽略无法解析的流式分片: %s", data[:200])
                        continue
                    choices = chunk.get("choices") or []
                    if not choices:
                        continue
                    delta = (choices[0].get("delta") or {}).get("content")
                    if delta:
                        yield delta
    except httpx.HTTPError as exc:
        raise LLMError(f"LLM 调用失败：{exc}") from exc
