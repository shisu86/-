"""幂等：首次放行、重复幂等返回、失败可重试、Redis 缺失时数据库兜底。

用内存假对象模拟 Redis 与 asyncpg 连接池，只覆盖分支逻辑；
真实 SQL 的 ON CONFLICT / RETURNING 行为在集成验证里跑。
"""
import pytest

from app import redis_client
from app.services import idempotency


class FakeRedis:
    def __init__(self):
        self.keys: dict[str, str] = {}

    async def set(self, key: str, value: str, nx: bool = False, ex: int | None = None):
        if nx and key in self.keys:
            return None
        self.keys[key] = value
        return True

    async def delete(self, key: str) -> int:
        return 1 if self.keys.pop(key, None) is not None else 0


class FakePool:
    """模拟 idempotency 表，覆盖插入冲突与状态更新。"""

    def __init__(self):
        self.rows: dict[str, dict] = {}

    async def fetchrow(self, query: str, *args):
        q = " ".join(query.split())

        if q.startswith("INSERT INTO idempotency"):
            request_id, user_id, action, expires_at = args
            if request_id in self.rows:
                return None
            self.rows[request_id] = {
                "status": "processing",
                "response_ref": None,
                "user_id": user_id,
                "action": action,
                "expires_at": expires_at,
            }
            return {"request_id": request_id}

        if q.startswith("SELECT status"):
            row = self.rows.get(args[0])
            return dict(row) if row else None

        if "SET status = 'processing'" in q:
            row = self.rows.get(args[0])
            if row is not None and row["status"] == "failed":
                row["status"] = "processing"
                row["response_ref"] = None
                return {"request_id": args[0]}
            return None

        raise AssertionError(f"未预期的查询: {q[:80]}")

    async def execute(self, query: str, *args):
        q = " ".join(query.split())
        if "SET status = 'done'" in q:
            row = self.rows.get(args[0])
            if row is not None:
                row["status"] = "done"
                row["response_ref"] = args[1]
            return "UPDATE 1"
        if "SET status = 'failed'" in q:
            row = self.rows.get(args[0])
            if row is not None:
                row["status"] = "failed"
            return "UPDATE 1"
        raise AssertionError(f"未预期的语句: {q[:80]}")


@pytest.fixture
def fake_redis(monkeypatch):
    fake = FakeRedis()
    monkeypatch.setattr(redis_client, "get_redis", lambda: fake)
    return fake


@pytest.mark.asyncio
async def test_first_request_is_new(fake_redis):
    pool = FakePool()

    state = await idempotency.begin(
        pool, request_id="req-1", user_id="u-1", action="confirm"
    )

    assert state.state == idempotency.NEW
    assert pool.rows["req-1"]["status"] == "processing"


@pytest.mark.asyncio
async def test_duplicate_while_processing(fake_redis):
    pool = FakePool()
    await idempotency.begin(pool, request_id="req-1", user_id="u-1", action="confirm")

    state = await idempotency.begin(
        pool, request_id="req-1", user_id="u-1", action="confirm"
    )

    assert state.state == idempotency.PROCESSING


@pytest.mark.asyncio
async def test_done_returns_first_result(fake_redis):
    pool = FakePool()
    await idempotency.begin(pool, request_id="req-1", user_id="u-1", action="confirm")
    await idempotency.finish(pool, "req-1", "thread-9")

    # Redis 锁还在，重发应拿到首次结果
    state = await idempotency.begin(
        pool, request_id="req-1", user_id="u-1", action="confirm"
    )

    assert state.state == idempotency.DONE
    assert state.response_ref == "thread-9"


@pytest.mark.asyncio
async def test_done_after_redis_expired(fake_redis):
    """Redis 过期后仍靠数据库识别「已完成」。"""
    pool = FakePool()
    await idempotency.begin(pool, request_id="req-1", user_id="u-1", action="confirm")
    await idempotency.finish(pool, "req-1", "thread-9")
    fake_redis.keys.clear()

    state = await idempotency.begin(
        pool, request_id="req-1", user_id="u-1", action="confirm"
    )

    assert state.state == idempotency.DONE
    assert state.response_ref == "thread-9"


@pytest.mark.asyncio
async def test_failed_can_retry(fake_redis):
    pool = FakePool()
    await idempotency.begin(pool, request_id="req-1", user_id="u-1", action="confirm")
    await idempotency.fail(pool, "req-1")

    # 失败后 Redis 锁被释放，同一个 request_id 允许重新执行
    state = await idempotency.begin(
        pool, request_id="req-1", user_id="u-1", action="confirm"
    )

    assert state.state == idempotency.NEW


@pytest.mark.asyncio
async def test_without_redis_still_dedupes(monkeypatch):
    monkeypatch.setattr(redis_client, "get_redis", lambda: None)
    pool = FakePool()

    first = await idempotency.begin(
        pool, request_id="req-1", user_id="u-1", action="confirm"
    )
    second = await idempotency.begin(
        pool, request_id="req-1", user_id="u-1", action="confirm"
    )

    assert first.state == idempotency.NEW
    assert second.state == idempotency.PROCESSING
