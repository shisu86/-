"""统一错误结构与异常处理。"""
import logging

from fastapi import Request
from fastapi.responses import JSONResponse

from .logging import trace_id_ctx

logger = logging.getLogger("app.error")


class AppError(Exception):
    """业务异常：带 HTTP 状态码与稳定错误码，由全局处理器转成统一响应。

    错误码是给前端和日志用的稳定标识，message 只给人看，二者不要混用。
    """

    def __init__(self, status_code: int, code: str, message: str) -> None:
        self.status_code = status_code
        self.code = code
        self.message = message
        super().__init__(message)


def build_error_body(code: str, message: str, request_id: str | None = None) -> dict:
    """统一错误体：code/message 给前端，request_id/trace_id 给排障。"""
    return {
        "code": code,
        "message": message,
        "request_id": request_id,
        "trace_id": trace_id_ctx.get(),
    }


async def app_error_handler(request: Request, exc: AppError) -> JSONResponse:
    logger.warning(
        "app_error code=%s path=%s", exc.code, request.url.path
    )
    return JSONResponse(
        status_code=exc.status_code,
        content=build_error_body(exc.code, exc.message),
    )


async def unhandled_error_handler(request: Request, exc: Exception) -> JSONResponse:
    logger.exception("unhandled_error path=%s", request.url.path)
    return JSONResponse(
        status_code=500,
        content=build_error_body("ERR_INTERNAL", "服务内部错误"),
    )
