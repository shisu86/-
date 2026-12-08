"""应用入口与生命周期。"""
import asyncio
import logging
import sys
import uuid
from contextlib import asynccontextmanager

# Windows 默认的 ProactorEventLoop 不被 psycopg 异步驱动支持
# （LangGraph 的 PostgresSaver 依赖它），必须在事件循环创建前切换。
if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware

from . import audit, db, redis_client
from .api.admin import router as admin_router
from .api.audit import router as audit_router
from .api.draft import router as draft_router
from .api.export import router as export_router
from .api.health import router as health_router
from .api.kb import router as kb_router
from .api.kb_admin import router as kb_admin_router
from .api.qa import router as qa_router
from .api.review import router as review_router
from .errors import AppError, app_error_handler, unhandled_error_handler
from .logging import setup_logging, trace_id_ctx
from .services import draft_graph
from .settings import settings

logger = logging.getLogger("app.main")


@asynccontextmanager
async def lifespan(app: FastAPI):
    setup_logging("DEBUG" if settings.debug else "INFO")
    for name, init in (
        ("postgres", db.init_pool),
        ("audit", audit.init_audit_pool),
        ("redis", redis_client.init_redis),
    ):
        try:
            await init()
            logger.info("依赖初始化成功: %s", name)
        except Exception as exc:  # 依赖故障不阻断启动，由 /readyz 暴露
            logger.warning("依赖初始化失败: %s (%s)", name, exc)

    # 起草图的 checkpoint 独立初始化；失败只降级为无持久化，不阻断启动
    await draft_graph.init_draft_graph()

    yield

    await draft_graph.close_draft_graph()
    await db.close_pool()
    await audit.close_audit_pool()
    await redis_client.close_redis()


app = FastAPI(title=settings.app_name, lifespan=lifespan)

app.add_exception_handler(AppError, app_error_handler)
app.add_exception_handler(Exception, unhandled_error_handler)

# 仅开发期需要：前端 5173 直连 8010。生产同源部署时 cors_origins 置空。
if settings.cors_origins:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_methods=["*"],
        allow_headers=["*"],
    )


@app.middleware("http")
async def trace_middleware(request: Request, call_next):
    trace_id = request.headers.get("X-Trace-Id") or uuid.uuid4().hex
    token = trace_id_ctx.set(trace_id)
    try:
        response = await call_next(request)
        response.headers["X-Trace-Id"] = trace_id
        return response
    finally:
        trace_id_ctx.reset(token)


app.include_router(health_router)
app.include_router(kb_router)
app.include_router(kb_admin_router)
app.include_router(export_router)
app.include_router(qa_router)
app.include_router(draft_router)
app.include_router(review_router)
app.include_router(admin_router)
app.include_router(audit_router)
