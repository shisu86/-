"""向量化任务：切片原文 → 1024 维向量 → 写入索引 outbox。

流程（docs/04）：
    parsing 完成 → status=embedding → 本任务 → success
B6 接入 Milvus/ES 后，本任务成功时改为置 indexing 并投递索引任务，
由索引任务写库、全部切片就绪后才置 success。

术语说明：
- outbox（发件箱）：先把「待写入索引的内容」记在 PostgreSQL 里，
  再由独立的索引任务搬运到 Milvus/ES；写库与建索引解耦，
  索引失败可以按 outbox 重投，不会丢数据；
- payload：outbox 里要写入索引的载荷，这里放向量原文（JSONB）。
"""
import logging
import uuid

from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from ..celery_app import QUEUE_INDEX, celery_app
from ..clients import embeddings
from ..db_sync import get_sync_conn
from ..logging import trace_id_ctx
from ..settings import settings
from . import state
from .index import index_document_task

logger = logging.getLogger("app.tasks.embed")


def _load_chunks(task_id: str) -> list[dict]:
    """按 seq 顺序取该任务文档的全部切片。"""
    with get_sync_conn(dict_row) as conn:
        return conn.execute(
            """SELECT c.id, c.document_id, c.seq, c.page_no, c.content
                 FROM doc_chunk c
                 JOIN document d ON d.id = c.document_id
                WHERE d.task_id = %s
                ORDER BY c.seq""",
            (task_id,),
        ).fetchall()


def _build_payload(vector: list[float]) -> dict:
    """outbox 载荷：向量原文 + 模型信息，便于对账时确认来自哪个模型、多少维。"""
    return {
        "embedding": vector,
        "model": settings.embedding_model,
        "dim": len(vector),
    }


def _save_vectors(
    task_id: str, chunks: list[dict], vectors: list[list[float]]
) -> tuple[int, str]:
    """把向量写进 outbox，并把任务推进到索引阶段。

    每个切片登记两条 outbox：milvus 存向量，es 存关键词索引（原文从 PG 取）。
    同一个事务内完成，避免出现「outbox 只写了一半、任务却已前进」。
    ON CONFLICT 保证重复执行（重试、重投）不会产生重复行。
    """
    # 未启用双索引时向量化完成即终止，不投递索引任务
    next_status = "indexing" if settings.index_enabled else "success"

    with get_sync_conn() as conn:
        with conn.transaction():
            with conn.cursor() as cur:
                cur.executemany(
                    """INSERT INTO index_outbox
                           (chunk_id, document_id, target, payload, status)
                       VALUES (%s, %s, %s, %s, 'pending')
                       ON CONFLICT (chunk_id, target) DO UPDATE
                          SET payload = EXCLUDED.payload,
                              status = 'pending',
                              retry_count = 0,
                              last_error = NULL,
                              next_retry_at = now()""",
                    [
                        (
                            chunk["id"],
                            chunk["document_id"],
                            target,
                            # ES 不需要存大文本，payload 留空，索引任务从 PG 取原文
                            Jsonb(payload) if payload is not None else None,
                        )
                        for chunk, vector in zip(chunks, vectors)
                        for target, payload in (
                            ("milvus", _build_payload(vector)),
                            ("es", None),
                        )
                    ],
                )

            conn.execute(
                """UPDATE ingest_task
                      SET status = %s, error_msg = NULL,
                          finished_at = CASE WHEN %s = 'success' THEN now() ELSE NULL END
                    WHERE id = %s""",
                (next_status, next_status, task_id),
            )

            # 未启用双索引时，向量化完成即视为可检索（仅 PG 降级链路）
            if next_status == "success":
                conn.execute(
                    "UPDATE document SET index_status = 'indexed' WHERE task_id = %s",
                    (task_id,),
                )
    return len(chunks), next_status


def _embed_document(task_id: str) -> tuple[int, str]:
    """执行一次完整的向量化，返回切片数与下一状态。"""
    chunks = _load_chunks(task_id)
    if not chunks:
        # 正常情况下 parse 任务已经写完切片；拿不到说明数据不一致，值得重试
        raise embeddings.EmbeddingError("没有找到可向量化的切片")

    vectors = embeddings.embed_texts([chunk["content"] for chunk in chunks])
    return _save_vectors(task_id, chunks, vectors)


def _dispatch_index(task_id: str) -> None:
    """向量已进 outbox，投递索引任务；消息体只有 task_id。"""
    index_document_task.apply_async(
        args=[task_id],
        queue=QUEUE_INDEX,
        headers={"trace_id": trace_id_ctx.get() or ""},
    )


@celery_app.task(bind=True, name="app.tasks.embed.embed_document")
def embed_document_task(self, task_id: str) -> None:
    """向量化一个入库任务的全部切片。消息体只有 task_id。"""
    token = trace_id_ctx.set(
        (self.request.headers or {}).get("trace_id") or uuid.uuid4().hex
    )
    try:
        # 允许 failed → embedding：上一次因临时错误失败，重试时继续
        row = state.claim(task_id, ("embedding", "failed"), "embedding", returning="id")
        if row is None:
            logger.info("任务不存在或状态不允许向量化，跳过: %s", task_id)
            return

        try:
            chunk_count, next_status = _embed_document(task_id)
        except Exception as exc:
            # 模型加载、接口超时、维度不符都先重试；超过上限由 mark_failure 转死信
            logger.exception("向量化失败: %s", task_id)
            retry_count = state.mark_failure(task_id, str(exc))
            if retry_count is None:
                raise
            countdown = settings.ingest_retry_backoff * (2 ** (retry_count - 1))
            # 重试次数由 PostgreSQL 记录，这里不让 Celery 自行截断
            raise self.retry(exc=exc, countdown=countdown, max_retries=None)

        # 向量已落 outbox，接着交给索引队列；投递失败要重试，否则任务卡在 indexing
        if next_status == "indexing":
            try:
                _dispatch_index(task_id)
            except Exception as exc:
                logger.exception("投递索引任务失败: %s", task_id)
                retry_count = state.mark_failure(task_id, f"投递索引任务失败: {exc}")
                if retry_count is None:
                    raise
                countdown = settings.ingest_retry_backoff * (2 ** (retry_count - 1))
                raise self.retry(exc=exc, countdown=countdown, max_retries=None)

        logger.info(
            "向量化完成: task=%s chunks=%d dim=%d next=%s",
            task_id,
            chunk_count,
            settings.embedding_dim,
            next_status,
        )
    finally:
        trace_id_ctx.reset(token)
