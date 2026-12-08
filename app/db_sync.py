"""Worker 层同步数据库连接（psycopg，%s 占位符）。"""
import psycopg

from .settings import settings


def get_sync_conn(row_factory=None) -> psycopg.Connection:
    """创建一个同步连接，供 Celery Worker 使用。

    调用方负责关闭（建议 with 语句）；Web 请求一律走 asyncpg，不要用这个。
    row_factory 传 psycopg.rows.dict_row 可按列名取值。
    """
    return psycopg.connect(settings.pg_dsn, row_factory=row_factory)
