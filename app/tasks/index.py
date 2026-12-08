"""双索引任务：消费 outbox，把切片分别写入 Milvus 与 Elasticsearch。

术语说明：
- 双索引：Milvus 存向量做语义召回，ES 存原文做关键词召回，两路互补；
- outbox：PostgreSQL 里的待写清单，先记账再搬运，索引失败可重投；
- 就绪（indexed）：该文档所有切片在两个索引里都写入成功才算完成，
  缺一不可（docs/13 §5.4）。

流程：
    embedding 完成 → status=indexing → 本任务 → 全部写成功 → success
写成功一批就把对应 outbox 置 done，重试时只处理未完成的部分。
"""
import logging
import uuid

from psycopg.rows import dict_row

from ..celery_app import QUEUE_INDEX, celery_app
from ..clients import es as es_client
from ..clients import milvus as milvus_client
from ..db_sync import get_sync_conn
from ..logging import trace_id_ctx
from ..settings import settings
from . import state

logger = logging.getLogger("app.tasks.index")

# Milvus / ES 的 varchar 上限，超长直接截断，避免整条写入被拒绝
MAX_TITLE_LEN = 500
MAX_DEPT_LEN = 128


class IndexSyncError(Exception):
    """索引写入失败，由任务层决定重试或死信。"""


def _load_document(task_id: str) -> dict | None:
    with get_sync_conn(dict_row) as conn:
        return conn.execute(
            """SELECT id, title, dept_id, security_level, doc_type
                 FROM document
                WHERE task_id = %s""",
            (task_id,),
        ).fetchone()


def _load_outbox(document_id) -> list[dict]:
    """取该文档尚未完成的 outbox 记录（pending / retrying）。"""
    with get_sync_conn(dict_row) as conn:
        return conn.execute(
            """SELECT o.id AS outbox_id, o.chunk_id, o.target, o.payload,
                      c.seq, c.content
                 FROM index_outbox o
                 JOIN doc_chunk c ON c.id = o.chunk_id
                WHERE c.document_id = %s
                  AND o.status IN ('pending', 'retrying')
                ORDER BY c.seq, o.target""",
            (document_id,),
        ).fetchall()


def _milvus_row(doc: dict, entry: dict) -> dict:
    """Milvus 行：向量来自 outbox payload，权限字段来自 document。"""
    payload = entry["payload"] or {}
    return {
        "chunk_id": str(entry["chunk_id"]),
        "doc_id": str(doc["id"]),
        "dept_id": doc["dept_id"][:MAX_DEPT_LEN],
        "security_level": int(doc["security_level"]),
        "doc_type": (doc.get("doc_type") or "")[:32],
        "title": (doc["title"] or "")[:MAX_TITLE_LEN],
        "status": "indexed",
        "embedding": payload["embedding"],
    }


def _es_row(doc: dict, entry: dict) -> dict:
    """ES 行：原文与元数据都从 PostgreSQL 取，payload 不需要存大文本。"""
    return {
        "chunk_id": str(entry["chunk_id"]),
        "doc_id": str(doc["id"]),
        "dept_id": doc["dept_id"],
        "security_level": int(doc["security_level"]),
        "doc_type": doc.get("doc_type") or "",
        "title": (doc["title"] or "")[:MAX_TITLE_LEN],
        "content": entry["content"],
        "status": "indexed",
    }


def _mark_outbox_done(outbox_ids: list[int]) -> None:
    with get_sync_conn() as conn:
        conn.execute(
            """UPDATE index_outbox
                  SET status = 'done', last_error = NULL
                WHERE id = ANY(%s)""",
            (outbox_ids,),
        )


def _mark_outbox_retry(document_id, error: str) -> None:
    """记录本批失败：交给任务层重试，outbox 保留待重写状态。"""
    with get_sync_conn() as conn:
        conn.execute(
            """UPDATE index_outbox o
                  SET status = 'retrying',
                      retry_count = o.retry_count + 1,
                      last_error = %s
                 FROM doc_chunk c
                WHERE o.chunk_id = c.id
                  AND c.document_id = %s
                  AND o.status IN ('pending', 'retrying')""",
            (error[:1000], document_id),
        )


def _save_milvus_ids(entries: list[dict], ids: list[int]) -> None:
    """回填 doc_chunk.milvus_id，便于对账与按主键删除。"""
    with get_sync_conn() as conn:
        with conn.cursor() as cur:
            cur.executemany(
                "UPDATE doc_chunk SET milvus_id = %s WHERE id = %s",
                [(milvus_id, entry["chunk_id"]) for entry, milvus_id in zip(entries, ids)],
            )


def _save_es_ids(entries: list[dict]) -> None:
    """ES 的 _id 就是 chunk_id，直接回填 es_doc_id。"""
    with get_sync_conn() as conn:
        with conn.cursor() as cur:
            cur.executemany(
                "UPDATE doc_chunk SET es_doc_id = %s WHERE id = %s",
                [(str(entry["chunk_id"]), entry["chunk_id"]) for entry in entries],
            )


def _count_not_done(document_id) -> int:
    with get_sync_conn() as conn:
        return int(
            conn.execute(
                """SELECT count(*)
                     FROM index_outbox o
                     JOIN doc_chunk c ON c.id = o.chunk_id
                    WHERE c.document_id = %s AND o.status <> 'done'""",
                (document_id,),
            ).fetchone()[0]
        )


def _count_unindexed_chunks(document_id) -> int:
    """没有索引 ID 的切片数：用于识别「outbox 缺失」的旧数据。"""
    with get_sync_conn() as conn:
        return int(
            conn.execute(
                """SELECT count(*)
                     FROM doc_chunk
                    WHERE document_id = %s
                      AND (milvus_id IS NULL OR es_doc_id IS NULL)""",
                (document_id,),
            ).fetchone()[0]
        )


def _mark_document_ready(task_id: str, document_id) -> None:
    """全部切片双索引就绪：文档置 indexed，任务置 success。"""
    with get_sync_conn() as conn:
        with conn.transaction():
            conn.execute(
                "UPDATE document SET index_status = 'indexed' WHERE id = %s",
                (document_id,),
            )
            conn.execute(
                """UPDATE ingest_task
                      SET status = 'success', error_msg = NULL, finished_at = now()
                    WHERE id = %s""",
                (task_id,),
            )


def _index_document(task_id: str) -> int:
    """执行一次索引同步，返回本次处理的 outbox 条数。"""
    doc = _load_document(task_id)
    if doc is None:
        raise IndexSyncError("文档不存在，无法索引")

    entries = _load_outbox(doc["id"])
    if not entries:
        # outbox 为空有两种可能：
        # 1. 确实全部写完，只是状态没更新，直接做就绪判断；
        # 2. 数据来自 B6 之前，根本没有 outbox 记录，必须重新向量化，
        #    否则会把「没有索引」的文档误置为 indexed。
        if _count_unindexed_chunks(doc["id"]) > 0:
            raise IndexSyncError("缺少 outbox 记录，需要重新向量化后再索引")
        _mark_document_ready(task_id, doc["id"])
        return 0

    milvus_entries = [entry for entry in entries if entry["target"] == "milvus"]
    if milvus_entries:
        rows = [_milvus_row(doc, entry) for entry in milvus_entries]
        ids = milvus_client.upsert_chunks(rows)
        if len(ids) != len(rows):
            raise IndexSyncError(
                f"Milvus 返回主键数量不符：{len(ids)} / {len(rows)}"
            )
        _save_milvus_ids(milvus_entries, ids)
        _mark_outbox_done([entry["outbox_id"] for entry in milvus_entries])

    es_entries = [entry for entry in entries if entry["target"] == "es"]
    if es_entries:
        es_client.upsert_chunks([_es_row(doc, entry) for entry in es_entries])
        _save_es_ids(es_entries)
        _mark_outbox_done([entry["outbox_id"] for entry in es_entries])

    if _count_not_done(doc["id"]) == 0:
        _mark_document_ready(task_id, doc["id"])

    return len(entries)


@celery_app.task(bind=True, name="app.tasks.index.index_document")
def index_document_task(self, task_id: str) -> None:
    """把一个入库任务的全部切片写入双索引。消息体只有 task_id。"""
    token = trace_id_ctx.set(
        (self.request.headers or {}).get("trace_id") or uuid.uuid4().hex
    )
    try:
        row = state.claim(task_id, ("indexing", "failed"), "indexing", returning="id")
        if row is None:
            logger.info("任务不存在或状态不允许索引，跳过: %s", task_id)
            return

        try:
            count = _index_document(task_id)
        except Exception as exc:
            logger.exception("索引同步失败: %s", task_id)
            doc = _load_document(task_id)
            if doc is not None:
                _mark_outbox_retry(doc["id"], str(exc))
            retry_count = state.mark_failure(task_id, str(exc))
            if retry_count is None:
                raise
            countdown = settings.ingest_retry_backoff * (2 ** (retry_count - 1))
            raise self.retry(exc=exc, countdown=countdown, max_retries=None)

        logger.info("索引同步完成: task=%s entries=%d", task_id, count)
    finally:
        trace_id_ctx.reset(token)
