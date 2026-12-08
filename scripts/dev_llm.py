"""开发用最小 LLM 服务：模拟 vLLM 的流式 /v1/chat/completions。

仅用于内网模型未就绪时联调问答/起草链路，返回固定文本，不是真实模型。
启动：.venv/Scripts/python -m uvicorn scripts.dev_llm:app --port 8001
然后在 .env 中设置 LLM_BASE_URL=http://127.0.0.1:8001/v1
"""
import json

from fastapi import FastAPI
from fastapi.responses import StreamingResponse

app = FastAPI(title="dev-llm-mock")

MOCK_REPLY = (
    "关于开展专项资金检查的通知\n\n"
    "各科室：\n\n"
    "为进一步规范专项资金管理，决定开展专项资金检查，现将有关事项通知如下。\n\n"
    "一、检查目的\n规范专项资金使用，确保专款专用、单独核算。\n\n"
    "二、检查范围\n本年度所有专项资金项目。\n\n"
    "三、时间安排\n自本通知印发之日起至本月底。\n\n"
    "四、工作要求\n各科室应当如实提供资料，不得隐瞒、拖延。\n\n"
    "特此通知。\n\n"
    "市财政局\n2026年12月8日"
)


@app.post("/v1/chat/completions")
async def chat_completions(payload: dict) -> StreamingResponse:
    """按字符流式返回固定文本，格式与 OpenAI 兼容。"""

    def events():
        for char in MOCK_REPLY:
            chunk = {"choices": [{"delta": {"content": char}}]}
            yield f"data: {json.dumps(chunk, ensure_ascii=False)}\n\n"
        yield "data: [DONE]\n\n"

    return StreamingResponse(events(), media_type="text/event-stream")
