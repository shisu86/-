"""Worker 层同步数据库连接（psycopg，%s 占位符）。"""
import psycopg

from .settings import settings


def get_sync_conn() -> psycopg.Connection:
    """创建一个同步连接，供 Celery Worker 使用。

    调用方负责关闭（建议 with 语句）；Web 请求一律走 asyncpg，不要用这个。
    """
    return psycopg.connect(settings.pg_dsn)
