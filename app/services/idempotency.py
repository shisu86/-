"""写操作幂等：Redis 抢占锁 + PostgreSQL 幂等表（docs/11 5.3）。

两层配合：
1. Redis ``SET NX EX`` 先抢：并发重复请求只有第一个能进门，开销小；
2. PostgreSQL ``idempotency`` 表兜底：Redis 重启/过期后仍能按主键去重，
   并记录首次结果（response_ref），让重发请求可以「返回首次结果」而不是报错。

三种结果：
- ``new``        首次请求，调用方继续执行业务；
- ``processing`` 同一 request_id 正在处理，调用方应返回 409；
- ``done``       已有首次结果，调用方直接返回 ``response_ref`` 指向的结果。

失败可重试：业务失败时调用 ``fail``，记录置 failed 并释放 Redis 锁，
用户可以用同一个 request_id 重新提交（幂等键记录不会永久占死）。
"""
import logging
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from .. import redis_client

logger = logging.getLogger("app.idempotency")

# 结果状态常量，避免调用方拼字符串时写错
NEW = "new"
PROCESSING = "processing"
DONE = "done"


@dataclass(frozen=True)
class IdempotencyState:
    """幂等检查结果：state 决定后续动作，response_ref 是首次结果标识。"""

    state: str
    response_ref: str | None = None


async def _get(pool, request_id: str):
    return await pool.fetchrow(
        "SELECT status, response_ref, user_id, action FROM idempotency WHERE request_id = $1",
        request_id,
    )


async def _claim_failed(pool, request_id: str, user_id: str, action: str, expires_at):
    """上次失败的同键请求：重置为 processing，允许重试。

    UPDATE 带 status='failed' 条件，并用 RETURNING 判断是否真的抢到，
    避免两个重试请求同时把失败记录改回 processing。
    """
    return await pool.fetchrow(
        """UPDATE idempotency
              SET status = 'processing', user_id = $2, action = $3,
                  expires_at = $4, response_ref = NULL
            WHERE request_id = $1 AND status = 'failed'
        RETURNING request_id""",
        request_id,
        user_id,
        action,
        expires_at,
    )


async def begin(
    pool,
    *,
    request_id: str,
    user_id: str,
    action: str,
    ttl_seconds: int = 300,
) -> IdempotencyState:
    """开始一次幂等写操作，返回 new / processing / done。"""
    expires_at = datetime.now(timezone.utc) + timedelta(seconds=ttl_seconds)
    key = f"idem:{request_id}"
    client = redis_client.get_redis()

    if client is not None:
        try:
            # NX：只在 key 不存在时写入；EX：与幂等窗口一致
            acquired = await client.set(key, "1", nx=True, ex=ttl_seconds)
        except Exception as exc:
            # Redis 故障时不阻断业务，退化为「只用 PG 主键去重」
            logger.warning("幂等 Redis 抢锁失败，降级为仅数据库去重: %s", exc)
            acquired = True

        if not acquired:
            # Redis 说已有人持有：区分「已完成」和「处理中」
            row = await _get(pool, request_id)
            if row is not None and row["status"] == DONE:
                return IdempotencyState(DONE, row["response_ref"])
            return IdempotencyState(PROCESSING)

    inserted = await pool.fetchrow(
        """INSERT INTO idempotency (request_id, user_id, action, status, expires_at)
           VALUES ($1, $2, $3, 'processing', $4)
           ON CONFLICT (request_id) DO NOTHING
           RETURNING request_id""",
        request_id,
        user_id,
        action,
        expires_at,
    )
    if inserted is not None:
        return IdempotencyState(NEW)

    # 主键冲突：Redis 过期后重放，或者并发请求绕过了 Redis
    row = await _get(pool, request_id)
    if row is None:
        # 极端竞态：记录刚被清理。按处理中处理，不重复执行业务
        return IdempotencyState(PROCESSING)
    if row["status"] == DONE:
        return IdempotencyState(DONE, row["response_ref"])
    if row["status"] == "failed":
        claimed = await _claim_failed(pool, request_id, user_id, action, expires_at)
        if claimed is not None:
            return IdempotencyState(NEW)
    return IdempotencyState(PROCESSING)


async def finish(pool, request_id: str, response_ref: str | None = None) -> None:
    """标记成功；response_ref 存首次结果的标识（如 thread_id）。"""
    await pool.execute(
        """UPDATE idempotency
              SET status = 'done', response_ref = $2
            WHERE request_id = $1""",
        request_id,
        response_ref,
    )


async def fail(pool, request_id: str) -> None:
    """标记失败并释放 Redis 锁，让同一个 request_id 可以重试。"""
    try:
        await pool.execute(
            "UPDATE idempotency SET status = 'failed' WHERE request_id = $1",
            request_id,
        )
    except Exception:
        logger.exception("幂等记录置失败时出错: %s", request_id)

    client = redis_client.get_redis()
    if client is not None:
        try:
            await client.delete(f"idem:{request_id}")
        except Exception:
            logger.warning("释放幂等 Redis 锁失败: %s", request_id)
