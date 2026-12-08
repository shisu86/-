"""公文档起草编排图（LangGraph 骨架）。

流程（docs/09 E1、E4）：
    召回 → 生成 → 人工确认（中断）→ 保存

当前骨架的分工：
- 召回与生成在 API 层完成：生成依赖 LLM 流式输出，未配置时不产生内容；
- 本图负责「等待人工确认」的中断与持久化，以及确认后的保存状态；
- 接入 LLM 后可以把 retrieve / generate 节点挪进图内，外部接口不变。

术语说明：
- LangGraph：用图描述多步骤编排，节点之间传递状态；
- interrupt（中断）：在节点里暂停执行，把状态持久化，等人工确认后用
  Command(resume=...) 从暂停点继续；
- checkpointer：状态的持久化后端，服务重启后仍能恢复暂停中的草稿。
"""
import logging
from typing import TypedDict

from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt

from ..settings import settings

logger = logging.getLogger("app.services.draft_graph")


class DraftState(TypedDict, total=False):
    thread_id: str
    request_id: str
    user_id: str
    title: str
    original_content: str
    edited_content: str | None
    status: str


def _await_confirm(state: DraftState) -> dict:
    """暂停等待人工确认；恢复时 interrupt() 返回前端提交的定稿全文。"""
    edited = interrupt(
        {"thread_id": state["thread_id"], "status": "awaiting_confirm"}
    )
    return {"edited_content": edited, "status": "confirmed"}


def _mark_saved(state: DraftState) -> dict:
    return {"status": "saved"}


def build_graph(checkpointer=None):
    """构建图；checkpointer 为空时仅用于单元测试（不持久化）。"""
    builder = StateGraph(DraftState)
    builder.add_node("await_confirm", _await_confirm)
    builder.add_node("save", _mark_saved)

    builder.add_edge(START, "await_confirm")
    builder.add_edge("await_confirm", "save")
    builder.add_edge("save", END)

    return builder.compile(checkpointer=checkpointer)


# 进程内单例；在 lifespan 中初始化，失败时降级为无持久化图
_saver_cm = None
_saver = None
_graph = None
_has_checkpointer = False


async def init_draft_graph() -> None:
    """初始化 PostgresSaver 并建表；失败只记日志，不影响服务启动。

    Windows 开发环境下 uvicorn 使用 ProactorEventLoop，psycopg 异步驱动
    无法工作，此时降级为无 checkpoint 图；草稿状态仍以 PostgreSQL 为准，
    人工确认不依赖图状态（见 api/draft.py）。
    """
    global _saver_cm, _saver, _graph, _has_checkpointer
    if _graph is not None:
        return

    try:
        _saver_cm = AsyncPostgresSaver.from_conn_string(settings.pg_dsn)
        _saver = await _saver_cm.__aenter__()
        await _saver.setup()
        _graph = build_graph(_saver)
        _has_checkpointer = True
        logger.info("起草图 checkpoint 初始化完成")
    except Exception:
        logger.warning(
            "起草图 checkpoint 初始化失败，使用无持久化图；"
            "草稿状态仍以 PostgreSQL 为准",
            exc_info=True,
        )
        _graph = build_graph(None)
        _has_checkpointer = False


async def close_draft_graph() -> None:
    global _saver_cm, _saver, _graph, _has_checkpointer
    if _saver_cm is not None:
        try:
            await _saver_cm.__aexit__(None, None, None)
        except Exception:
            logger.warning("关闭起草图 checkpoint 失败", exc_info=True)
    _saver_cm = None
    _saver = None
    _graph = None
    _has_checkpointer = False


def get_graph():
    """返回已编译的图；未初始化时用无持久化版本兜底。"""
    global _graph
    if _graph is None:
        _graph = build_graph(None)
    return _graph


def has_checkpointer() -> bool:
    """是否启用了持久化 checkpoint（决定能否用 Command(resume) 恢复）。"""
    return _has_checkpointer


def thread_config(thread_id: str) -> dict:
    return {"configurable": {"thread_id": thread_id}}
