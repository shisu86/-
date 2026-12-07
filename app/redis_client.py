"""Redis 客户端：队列 broker、幂等锁、降级标记。"""
from redis.asyncio import Redis

from .settings import settings

_redis: Redis | None = None


async def init_redis() -> None:
    """启动时创建客户端；decode_responses=True，读写直接用字符串。"""
    global _redis
    _redis = Redis.from_url(settings.redis_url, decode_responses=True)


async def close_redis() -> None:
    """关闭客户端；重复调用安全。"""
    global _redis
    if _redis is not None:
        await _redis.aclose()
        _redis = None


def get_redis() -> Redis | None:
    """返回客户端；未初始化时为 None，由 /readyz 暴露。"""
    return _redis
