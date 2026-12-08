"""问答服务：事件顺序、引用材料、无命中与模型故障。"""
from dataclasses import dataclass

import pytest

from app.clients import llm
from app.services import qa


@dataclass
class FakeUser:
    user_id: str = "u-1"
    role: str = "clerk"
    dept_id: str = "dept_A"
    dept_scope: tuple = ("dept_A",)
    max_level: int = 2


class FakeRequest:
    def __init__(self, disconnected: bool = False) -> None:
        self._disconnected = disconnected

    async def is_disconnected(self) -> bool:
        return self._disconnected


def _hit(title: str = "专项资金管理办法", content: str = "专项资金专款专用。") -> dict:
    return {
        "doc_id": "doc-1",
        "title": title,
        "content": content,
        "snippet": content,
        "dept_id": "dept_A",
        "security_level": 2,
        "score": 0.1,
    }


async def _collect(monkeypatch, *, hits, deltas=None, disconnected=False):
    async def fake_search(*args, **kwargs):
        return hits, len(hits), False

    async def fake_audit(**kwargs):
        fake_audit.called = kwargs

    async def fake_stream(messages):
        for delta in deltas or []:
            yield delta

    monkeypatch.setattr(qa.retrieval, "search_chunks", fake_search)
    monkeypatch.setattr(qa.audit, "write_audit", fake_audit)
    if deltas is not None:
        monkeypatch.setattr(qa.llm, "stream_chat", fake_stream)

    events = [
        event
        async for event in qa.stream_answer(
            request=FakeRequest(disconnected=disconnected),
            user=FakeUser(),
            query="专项资金怎么用",
            request_id="req-1",
            dept_id=None,
            security_level=None,
            doc_type=None,
            top_k=5,
            pool=None,
        )
    ]
    return events, fake_audit


def _events_of(events: list[str], name: str) -> list[str]:
    return [event for event in events if event.startswith(f"event: {name}")]


@pytest.mark.asyncio
async def test_stream_emits_meta_delta_done(monkeypatch):
    events, fake_audit = await _collect(
        monkeypatch, hits=[_hit()], deltas=["答", "案"]
    )

    assert events[0].startswith("event: meta")
    assert '"n": 1' in events[0]
    assert len(_events_of(events, "delta")) == 2
    assert events[-1].startswith("event: done")
    # 审计在结束后写入，且记录检索到的文档
    assert fake_audit.called["action"] == "search"
    assert fake_audit.called["retrieved_doc_ids"] == ["doc-1"]


@pytest.mark.asyncio
async def test_empty_hits_do_not_call_llm(monkeypatch):
    events, _ = await _collect(monkeypatch, hits=[], deltas=None)

    deltas = _events_of(events, "delta")
    assert deltas and "未检索到" in deltas[0]
    assert events[-1].startswith("event: done")


@pytest.mark.asyncio
async def test_llm_error_becomes_error_event(monkeypatch):
    async def failing_stream(messages):
        raise llm.LLMError("模型不可用")
        yield  # pragma: no cover

    async def fake_search(*args, **kwargs):
        return [_hit()], 1, False

    async def fake_audit(**kwargs):
        pass

    monkeypatch.setattr(qa.retrieval, "search_chunks", fake_search)
    monkeypatch.setattr(qa.audit, "write_audit", fake_audit)
    monkeypatch.setattr(qa.llm, "stream_chat", failing_stream)

    events = [
        event
        async for event in qa.stream_answer(
            request=FakeRequest(),
            user=FakeUser(),
            query="问题",
            request_id="req-2",
            dept_id=None,
            security_level=None,
            doc_type=None,
            top_k=5,
            pool=None,
        )
    ]

    errors = _events_of(events, "error")
    assert errors and "ERR_LLM_UNAVAILABLE" in errors[0]


@pytest.mark.asyncio
async def test_disconnect_stops_streaming(monkeypatch):
    events, _ = await _collect(
        monkeypatch,
        hits=[_hit()],
        deltas=["第一段", "第二段"],
        disconnected=True,
    )

    # 断开后不应再有 delta 输出
    assert len(_events_of(events, "delta")) == 0
    assert events[-1].startswith("event: done")


def test_build_messages_numbers_materials():
    messages = qa.build_messages("资金怎么用", [_hit(), _hit("第二篇")])

    user_content = messages[1]["content"]
    assert "[1] 专项资金管理办法" in user_content
    assert "[2] 第二篇" in user_content
    assert "问题：资金怎么用" in user_content
    assert "禁止编造" in messages[0]["content"]


def test_sse_format_keeps_chinese():
    event = qa._sse("delta", {"text": "专项资金"})

    assert event == 'event: delta\ndata: {"text": "专项资金"}\n\n'
