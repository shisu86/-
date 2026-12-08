"""Celery 应用：Broker/Backend 走 Redis，队列按职责隔离。

约定：
- 消息体只传 ID；大文本与向量放 PostgreSQL，不放进队列。
- 任务采用「完成才确认」语义（acks_late），Worker 被杀后消息回队列重投。
- 队列划分与 docs/08 技术设计 §7.1 保持一致。
"""
from urllib.parse import urlsplit, urlunsplit

from celery import Celery
from kombu import Queue

from .settings import settings

QUEUE_PARSE = "ingest.parse"
QUEUE_EMBED = "ingest.embed"
QUEUE_INDEX = "ingest.index"
QUEUE_MAINTENANCE = "maintenance"
QUEUE_RAG = "rag.query"

ALL_QUEUES = (QUEUE_PARSE, QUEUE_EMBED, QUEUE_INDEX, QUEUE_MAINTENANCE, QUEUE_RAG)


def _redis_db(url: str, db: int) -> str:
    """把 Redis URL 的库号换成指定值，避免结果与队列挤在同一个 db。"""
    parts = urlsplit(url)
    return urlunsplit((parts.scheme, parts.netloc, f"/{db}", parts.query, parts.fragment))


celery_app = Celery("govdoc")
celery_app.conf.update(
    broker_url=settings.celery_broker_url or settings.redis_url,
    result_backend=settings.celery_result_backend or _redis_db(settings.redis_url, 1),
    task_serializer="json",
    result_serializer="json",
    accept_content=["json"],
    timezone="Asia/Shanghai",
    enable_utc=True,
    # 完成才确认：Worker 异常退出时消息回到队列，避免任务丢失
    task_acks_late=True,
    task_reject_on_worker_lost=True,
    worker_prefetch_multiplier=1,
    task_default_queue=QUEUE_PARSE,
    task_queues=tuple(Queue(name, routing_key=name) for name in ALL_QUEUES),
    task_routes={"app.tasks.ingest.*": {"queue": QUEUE_PARSE}},
    task_soft_time_limit=settings.ingest_task_soft_time_limit,
    task_time_limit=settings.ingest_task_time_limit,
    broker_connection_retry_on_startup=True,
    include=["app.tasks.ingest"],
)
