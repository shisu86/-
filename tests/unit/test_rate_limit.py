"""限流：固定窗口计数、超限 429、Redis 故障时放行。"""
import pytest

from app import redis_client
from app.errors import AppError
from app.security import UserCtx
from app.services import rate_limit
from app.settings import settings


class FakeRedis:
    """只实现限流用到的两条命令，够用即可。"""

    def __init__(self):
        self.values: dict[str, int] = {}

    async def incr(self, key: str) -> int:
        self.values[key] = self.values.get(key, 0) + 1
        return self.values[key]

    async def expire(self, key: str, seconds: int) -> bool:
        return True


class BrokenRedis:
    async def incr(self, key: str) -> int:
        raise ConnectionError("redis down")


@pytest.fixture
def user():
    return UserCtx(
        user_id="u-1",
        role="clerk",
        dept_id="d-1",
        dept_scope=("d-1",),
        max_level=2,
    )


@pytest.mark.asyncio
async def test_allows_within_limit(monkeypatch, user):
    fake = FakeRedis()
    monkeypatch.setattr(redis_client, "get_redis", lambda: fake)
    monkeypatch.setattr(settings, "rate_limit_per_minute", 2)

    # 前两次正常
    await rate_limit.check_rate_limit(user, "search")
    await rate_limit.check_rate_limit(user, "search")


@pytest.mark.asyncio
async def test_rejects_over_limit(monkeypatch, user):
    fake = FakeRedis()
    monkeypatch.setattr(redis_client, "get_redis", lambda: fake)
    monkeypatch.setattr(settings, "rate_limit_per_minute", 2)

    await rate_limit.check_rate_limit(user, "search")
    await rate_limit.check_rate_limit(user, "search")

    with pytest.raises(AppError) as exc:
        await rate_limit.check_rate_limit(user, "search")

    assert exc.value.status_code == 429
    assert exc.value.code == "ERR_RATE_LIMITED"


@pytest.mark.asyncio
async def test_actions_counted_separately(monkeypatch, user):
    """问答不应吃掉检索的额度。"""
    fake = FakeRedis()
    monkeypatch.setattr(redis_client, "get_redis", lambda: fake)
    monkeypatch.setattr(settings, "rate_limit_per_minute", 1)

    await rate_limit.check_rate_limit(user, "search")
    # 换一个动作，仍应放行
    await rate_limit.check_rate_limit(user, "qa")


@pytest.mark.asyncio
async def test_fails_open_when_redis_missing(monkeypatch, user):
    monkeypatch.setattr(redis_client, "get_redis", lambda: None)

    # 不抛异常即为放行
    await rate_limit.check_rate_limit(user, "search")


@pytest.mark.asyncio
async def test_fails_open_when_redis_errors(monkeypatch, user):
    monkeypatch.setattr(redis_client, "get_redis", lambda: BrokenRedis())
    monkeypatch.setattr(settings, "rate_limit_per_minute", 1)

    # Redis 报错时不能把业务拖死
    await rate_limit.check_rate_limit(user, "search")
