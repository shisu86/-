"""定时对账：修复索引不一致、重投到期任务、记录死信。

术语说明：
- 对账：定期拿 PostgreSQL（唯一真相源）和各索引比对，发现缺失就补；
- outbox 重投：索引任务失败后，outbox 会停在 retrying，
  到达 next_retry_at 后由本任务重新投递；
- 死信：重试超限的记录只告警、不自动处理，等人工介入。

幂等：重复执行时，已修复的记录不再命中查询；投递前先条件更新状态。
"""
import logging

from psycopg.rows import dict_row

from ..celery_app import QUEUE_EMBED, QUEUE_INDEX, celery_app
from ..db_sync import get_sync_conn
from ..settings import settings

logger = logging.getLogger("app.tasks.reconcile")


def find_broken_documents() -> list[str]:
    """已标记 indexed、但存在切片缺索引 ID 的文档。"""
    with get_sync_conn(dict_row) as conn:
        rows = conn.execute(
            """SELECT DISTINCT d.task_id
                 FROM document d
                 JOIN doc_chunk c ON c.document_id = d.id
                WHERE d.index_status = 'indexed'
                  AND d.task_id IS NOT NULL
                  AND (c.milvus_id IS NULL OR c.es_doc_id IS NULL)"""
        ).fetchall()
    return [str(row["task_id"]) for row in rows]


def find_due_outbox() -> list[str]:
    """到期待重试的文档任务。"""
    with get_sync_conn(dict_row) as conn:
        rows = conn.execute(
            """SELECT DISTINCT d.task_id
                 FROM index_outbox o
                 JOIN doc_chunk c ON c.id = o.chunk_id
                 JOIN document d ON d.id = c.document_id
                WHERE o.status IN ('pending', 'retrying')
                  AND o.next_retry_at <= now()
                  AND d.task_id IS NOT NULL"""
        ).fetchall()
    return [str(row["task_id"]) for row in rows]


def count_dead() -> tuple[int, int]:
    """返回 (死信任务数, 死信 outbox 数)，用于告警日志。"""
    with get_sync_conn() as conn:
        dead_tasks = conn.execute(
            "SELECT count(*) FROM ingest_task WHERE status = 'dead'"
        ).fetchone()[0]
        dead_outbox = conn.execute(
            "SELECT count(*) FROM index_outbox WHERE status = 'dead'"
        ).fetchone()[0]
    return int(dead_tasks), int(dead_outbox)


def _reset_for_rebuild(task_id: str) -> bool:
    """把任务推进到 embedding；状态不允许时跳过，避免重复投递。"""
    with get_sync_conn() as conn:
        result = conn.execute(
            """UPDATE ingest_task
                  SET status = 'embedding', retry_count = 0,
                      error_msg = NULL, finished_at = NULL
                WHERE id = %s AND status NOT IN ('embedding', 'indexing', 'parsing')""",
            (task_id,),
        )
    return result.rowcount > 0


def _reset_for_index(task_id: str) -> bool:
    with get_sync_conn() as conn:
        result = conn.execute(
            """UPDATE ingest_task
                  SET status = 'indexing', finished_at = NULL
                WHERE id = %s AND status IN ('indexing', 'failed', 'success')""",
            (task_id,),
        )
    return result.rowcount > 0


@celery_app.task(name="app.tasks.reconcile.reconcile_index")
def reconcile_index_task() -> None:
    """定时对账入口。建议 5–10 分钟执行一次。"""
    # 延迟导入，避免模块加载时形成循环依赖
    from .embed import embed_document_task
    from .index import index_document_task

    rebuilt = 0
    for task_id in find_broken_documents():
        if _reset_for_rebuild(task_id):
            embed_document_task.apply_async(args=[task_id], queue=QUEUE_EMBED)
            rebuilt += 1

    retried = 0
    for task_id in find_due_outbox():
        if _reset_for_index(task_id):
            index_document_task.apply_async(args=[task_id], queue=QUEUE_INDEX)
            retried += 1

    dead_tasks, dead_outbox = count_dead()
    if dead_tasks or dead_outbox:
        # 生产环境应接告警通道；这里先落结构化日志
        logger.error(
            "存在死信待人工处理: ingest_task=%d index_outbox=%d",
            dead_tasks,
            dead_outbox,
        )

    logger.info("对账完成: 重建=%d 重投索引=%d", rebuilt, retried)
