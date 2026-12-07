"""Web 层异步数据库连接池（asyncpg，$1 占位符）。"""
import asyncpg

from .settings import settings

_pool: asyncpg.Pool | None = None


async def init_pool() -> None:
    """在应用启动时创建 Web 层连接池；不在导入期连库，避免测试受环境影响。"""
    global _pool
    _pool = await asyncpg.create_pool(settings.pg_dsn, min_size=1, max_size=10)


async def close_pool() -> None:
    """关闭连接池；重复调用安全。"""
    global _pool
    if _pool is not None:
        await _pool.close()
        _pool = None


def get_pool() -> asyncpg.Pool | None:
    """返回连接池；未初始化时为 None，由 /readyz 暴露而不是直接抛错。"""
    return _pool
