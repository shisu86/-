"""起草骨架：图的中断/恢复与差异记录。"""
import pytest
from langgraph.checkpoint.memory import MemorySaver
from langgraph.types import Command

from app.services.draft import build_diff
from app.services.draft_graph import build_graph


@pytest.mark.asyncio
async def test_graph_interrupts_then_resumes_to_saved():
    graph = build_graph(MemorySaver())
    config = {"configurable": {"thread_id": "thread-1"}}

    paused = await graph.ainvoke(
        {
            "thread_id": "thread-1",
            "request_id": "req-1",
            "user_id": "u-1",
            "title": "测试通知",
            "original_content": "AI 初稿",
            "status": "awaiting_confirm",
        },
        config,
    )
    # 图应停在人工确认处
    assert "__interrupt__" in paused

    resumed = await graph.ainvoke(Command(resume="人工定稿"), config)

    assert resumed["status"] == "saved"
    assert resumed["edited_content"] == "人工定稿"


def test_build_diff_marks_changes():
    diff = build_diff("第一行\n第二行", "第一行\n第二行（已修改）")

    assert diff["changed"] is True
    assert "ai_draft" in diff["unified"]
    assert "第二行（已修改）" in diff["unified"]


def test_build_diff_identical_content():
    diff = build_diff("完全相同", "完全相同")

    assert diff["changed"] is False
