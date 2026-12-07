"""应用入口与生命周期。"""
import logging
import uuid
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request

from . import audit, db, redis_client
from .api.health import router as health_router
from .errors import AppError, app_error_handler, unhandled_error_handler
from .logging import setup_logging, trace_id_ctx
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

    yield

    await db.close_pool()
    await audit.close_audit_pool()
    await redis_client.close_redis()


app = FastAPI(title=settings.app_name, lifespan=lifespan)

app.add_exception_handler(AppError, app_error_handler)
app.add_exception_handler(Exception, unhandled_error_handler)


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
