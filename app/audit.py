"""审计写入：独立连接池，响应返回前落库，只追加。"""
import ipaddress
import logging
from uuid import UUID

import asyncpg

from .settings import settings

logger = logging.getLogger("app.audit")

_audit_pool: asyncpg.Pool | None = None


async def init_audit_pool() -> None:
    global _audit_pool
    _audit_pool = await asyncpg.create_pool(
        settings.pg_dsn,
        min_size=settings.audit_pool_min_size,
        max_size=settings.audit_pool_max_size,
    )


async def close_audit_pool() -> None:
    global _audit_pool
    if _audit_pool is not None:
        await _audit_pool.close()
        _audit_pool = None


def get_audit_pool() -> asyncpg.Pool | None:
    return _audit_pool


async def write_audit(
    *,
    user_id: str,
    action: str,
    request_id: str | None = None,
    trace_id: str | None = None,
    role: str | None = None,
    dept_id: str | None = None,
    resource_type: str | None = None,
    resource_id: str | None = None,
    prompt: str | None = None,
    retrieved_doc_ids: list[str] | None = None,
    latency_ms: int | None = None,
    degraded: bool = False,
    result_status: str = "ok",
    ip: str | None = None,
) -> None:
    """写入一条审计。调用方必须在向客户端返回响应之前 await 完成。"""
    pool = _audit_pool
    if pool is None:
        raise RuntimeError("审计连接池未初始化")

    doc_ids = [UUID(x) for x in retrieved_doc_ids] if retrieved_doc_ids else None
    ip_addr = ipaddress.ip_address(ip) if ip else None

    await pool.execute(
        """
        INSERT INTO audit_log
            (request_id, trace_id, user_id, role, dept_id, action,
             resource_type, resource_id, prompt, retrieved_doc_ids,
             latency_ms, degraded, result_status, ip)
        VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10::uuid[],
                $11, $12, $13, $14)
        """,
        request_id, trace_id, user_id, role, dept_id, action,
        resource_type, resource_id, prompt, doc_ids,
        latency_ms, degraded, result_status, ip_addr,
    )
