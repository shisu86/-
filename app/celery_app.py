"""Celery 应用：Broker/Backend 走 Redis，队列按职责隔离。

术语说明：
- Celery：Python 分布式任务队列，把耗时工作（解析、向量化）从接口里拆出去；
- Broker（消息中间件）：存放待处理任务消息的地方，这里是 Redis；
- Backend（结果后端）：存放任务执行结果的地方，这里用 Redis 的另一个 db；
- 队列（queue）：按职责把任务分流，OCR/解析是 CPU 密集、向量化是 GPU 密集，
  分开排队可以分别扩缩容，互不阻塞；
- acks_late（完成才确认）：任务执行完才向 Broker 确认；Worker 中途被杀，
  消息会自动回到队列重投，避免「消息已确认但任务没做完」的丢失。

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
    # 每个 Worker 只预取 1 条：解析是长任务，预取多了会让其他 Worker 空等，
    # 也会让「任务排队位置」失真
    worker_prefetch_multiplier=1,
    task_default_queue=QUEUE_PARSE,
    task_queues=tuple(Queue(name, routing_key=name) for name in ALL_QUEUES),
    # 解析、向量化、索引按资源分队列：解析吃 CPU，向量化可能吃 GPU，索引吃网络 IO
    task_routes={
        "app.tasks.ingest.*": {"queue": QUEUE_PARSE},
        "app.tasks.embed.*": {"queue": QUEUE_EMBED},
        "app.tasks.index.*": {"queue": QUEUE_INDEX},
        "app.tasks.reconcile.*": {"queue": QUEUE_MAINTENANCE},
    },
    # 软超时：先抛异常，任务还有机会做清理；硬超时：直接杀进程
    task_soft_time_limit=settings.ingest_task_soft_time_limit,
    task_time_limit=settings.ingest_task_time_limit,
    broker_connection_retry_on_startup=True,
    include=["app.tasks.ingest", "app.tasks.embed", "app.tasks.index", "app.tasks.reconcile"],
    # 定时对账：修复索引不一致、重投到期任务；需单独启动 beat 进程
    beat_schedule={
        "reconcile-index": {
            "task": "app.tasks.reconcile.reconcile_index",
            "schedule": settings.reconcile_interval_seconds,
            "options": {"queue": QUEUE_MAINTENANCE},
        }
    },
)
