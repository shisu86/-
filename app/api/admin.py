"""管理配置接口：读写运行时配置并写审计。

配置存 app_config(key='runtime')，GET 返回默认值 + 已保存值。
当前运行时模块仍从 settings 读取，修改后需重启进程生效；
动态热更新留到后续阶段，这里先把接口、校验与留痕做完整。
"""
import json
import time
from typing import Any

from fastapi import APIRouter, Depends, Request

from .. import audit, db
from ..errors import AppError
from ..logging import trace_id_ctx
from ..security import UserCtx, get_current_user
from ..settings import settings

router = APIRouter(prefix="/v1/admin", tags=["admin"])

# 允许修改的配置项白名单与默认值；不在其中的键一律拒绝
_DEFAULT_CONFIG: dict[str, Any] = {
    "llm_model": settings.llm_model,
    "embed_model": settings.embedding_model,
    "temperature": settings.llm_temperature,
    "max_tokens": settings.llm_max_tokens,
    "top_k_vec": settings.retrieval_top_k_vec,
    "top_k_es": settings.retrieval_top_k_kw,
    "rrf_k": settings.retrieval_rrf_k,
    "search_timeout": 2.0,
    "degrade_enabled": True,
    "audit_enabled": True,
    "watermark_enabled": True,
}


def _ensure_admin(user: UserCtx) -> None:
    if user.role.lower() != "admin":
        raise AppError(403, "ERR_FORBIDDEN", "仅管理员可修改配置")


def _pool():
    pool = db.get_pool()
    if pool is None:
        raise AppError(503, "ERR_DB_UNAVAILABLE", "数据库未就绪")
    return pool


async def _load_saved(pool) -> dict:
    """读取已保存的配置；jsonb 在 asyncpg 里以字符串返回。"""
    row = await pool.fetchrow("SELECT value FROM app_config WHERE key = 'runtime'")
    if row is None:
        return {}
    value = row["value"]
    return json.loads(value) if isinstance(value, str) else value


def _validate(payload: dict[str, Any]) -> None:
    """按默认值的类型校验，避免把字符串写进数值项。"""
    unknown = set(payload) - set(_DEFAULT_CONFIG)
    if unknown:
        raise AppError(
            422,
            "ERR_INVALID_ARGUMENT",
            f"不支持修改的配置项：{', '.join(sorted(unknown))}",
        )

    for key, value in payload.items():
        default = _DEFAULT_CONFIG[key]
        if isinstance(default, bool):
            ok = isinstance(value, bool)
        elif isinstance(default, int):
            ok = isinstance(value, int) and not isinstance(value, bool)
        elif isinstance(default, float):
            ok = isinstance(value, (int, float)) and not isinstance(value, bool)
        else:
            ok = isinstance(value, str)
        if not ok:
            raise AppError(
                422,
                "ERR_INVALID_ARGUMENT",
                f"配置项 {key} 类型不正确",
            )


@router.get("/config")
async def get_config(user: UserCtx = Depends(get_current_user)) -> dict:
    _ensure_admin(user)
    saved = await _load_saved(_pool())
    return {**_DEFAULT_CONFIG, **saved}


@router.put("/config")
async def put_config(
    payload: dict[str, Any],
    request: Request,
    user: UserCtx = Depends(get_current_user),
) -> dict:
    """整体或部分更新配置，返回更新后的完整配置。"""
    _ensure_admin(user)
    if not payload:
        raise AppError(422, "ERR_INVALID_ARGUMENT", "配置内容不能为空")
    _validate(payload)

    started = time.perf_counter()
    pool = _pool()
    updated = {**await _load_saved(pool), **payload}

    await pool.execute(
        """INSERT INTO app_config (key, value, updated_by)
           VALUES ('runtime', $1::jsonb, $2)
           ON CONFLICT (key) DO UPDATE
              SET value = EXCLUDED.value,
                  updated_by = EXCLUDED.updated_by,
                  updated_at = now()""",
        json.dumps(updated, ensure_ascii=False),
        user.user_id,
    )

    await audit.write_audit(
        user_id=user.user_id,
        action="admin_config",
        trace_id=trace_id_ctx.get(),
        role=user.role,
        dept_id=user.dept_id,
        resource_type="app_config",
        resource_id="runtime",
        latency_ms=int((time.perf_counter() - started) * 1000),
        ip=request.client.host if request.client else None,
    )

    return {**_DEFAULT_CONFIG, **updated}
