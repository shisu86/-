"""入库异步任务：解析、切片、写 PostgreSQL。

B2 边界：
- 只处理 docx，状态流为 pending → parsing → success/failed/dead；
- embedding / indexing 两个状态在 B4（向量化）、B6（双索引）接入时插入；
- document.index_status 暂置 indexed 是 B1 沿用下来的过渡约定，B6 改为
  「Milvus/ES 双索引就绪」后才置 indexed。

状态迁移一律条件更新（带旧状态校验），重复消息直接跳过，保证幂等。
"""
import logging
import uuid
from pathlib import Path

from psycopg.rows import dict_row

from ..celery_app import QUEUE_PARSE, celery_app
from ..db_sync import get_sync_conn
from ..logging import trace_id_ctx
from ..services import chunking, parse
from ..settings import settings

logger = logging.getLogger("app.tasks.ingest")


def _claim(task_id: str) -> dict | None:
    """领取任务：pending/failed → parsing。返回 None 表示已被领取或已终态。"""
    with get_sync_conn(dict_row) as conn:
        return conn.execute(
            """UPDATE ingest_task
                  SET status = 'parsing',
                      started_at = COALESCE(started_at, now())
                WHERE id = %s AND status IN ('pending', 'failed')
            RETURNING id, file_path, original_name, dept_id, security_level, uploader_id""",
            (task_id,),
        ).fetchone()


def _save_result(task_id: str, row: dict, chunks: list[str], title: str) -> str:
    """在同一个事务里写 document 与切片，并置任务成功。返回 doc_id。"""
    with get_sync_conn(dict_row) as conn:
        with conn.transaction():
            doc_id = conn.execute(
                """INSERT INTO document
                       (task_id, md5, title, dept_id, security_level, doc_type,
                        source_path, chunk_count, index_status, created_by)
                   SELECT id, file_md5, %s, dept_id, security_level,
                          lower(split_part(file_path, '.', -1)), file_path, %s,
                          'indexed', uploader_id
                     FROM ingest_task
                    WHERE id = %s
                RETURNING id""",
                (title, len(chunks), task_id),
            ).fetchone()["id"]

            with conn.cursor() as cur:
                cur.executemany(
                    """INSERT INTO doc_chunk (document_id, seq, content, token_count)
                       VALUES (%s, %s, %s, %s)""",
                    [
                        (doc_id, index, text, chunking.estimate_tokens(text))
                        for index, text in enumerate(chunks, start=1)
                    ],
                )

            conn.execute(
                """UPDATE ingest_task
                      SET status = 'success', parser_engine = %s,
                          error_msg = NULL, finished_at = now()
                    WHERE id = %s""",
                ("python-docx", task_id),
            )
    return str(doc_id)


def _mark_dead(task_id: str, error: str) -> None:
    with get_sync_conn() as conn:
        conn.execute(
            """UPDATE ingest_task
                  SET status = 'dead', error_msg = %s, finished_at = now()
                WHERE id = %s""",
            (error, task_id),
        )


def _mark_failure(task_id: str, error: str) -> int | None:
    """记录一次可重试失败。

    返回新的 retry_count 表示还应重试；返回 None 表示已超上限并置为 dead。
    """
    with get_sync_conn(dict_row) as conn:
        row = conn.execute(
            """UPDATE ingest_task
                  SET retry_count = retry_count + 1,
                      status = CASE
                                 WHEN retry_count + 1 >= %s THEN 'dead'
                                 ELSE 'failed'
                               END,
                      error_msg = %s,
                      finished_at = CASE
                                      WHEN retry_count + 1 >= %s THEN now()
                                      ELSE NULL
                                    END
                WHERE id = %s
            RETURNING retry_count, status""",
            (
                settings.ingest_max_retries,
                error[:1000],
                settings.ingest_max_retries,
                task_id,
            ),
        ).fetchone()

    if row is None or row["status"] == "dead":
        return None
    return int(row["retry_count"])


@celery_app.task(bind=True, name="app.tasks.ingest.parse_document")
def parse_document_task(self, task_id: str) -> None:
    """解析 docx 并入库。消息体只有 task_id。"""
    token = trace_id_ctx.set(
        (self.request.headers or {}).get("trace_id") or uuid.uuid4().hex
    )
    try:
        row = _claim(task_id)
        if row is None:
            logger.info("任务不存在或已领取，跳过: %s", task_id)
            return

        path = Path(row["file_path"])
        try:
            paragraphs = parse.parse_document(path)
            chunks = chunking.chunk_paragraphs(paragraphs)
            if not chunks:
                raise parse.ParseError("切片结果为空")
            title = parse.guess_title(paragraphs, Path(row["original_name"]).stem)
            doc_id = _save_result(task_id, row, chunks, title)
        except parse.ParseError as exc:
            # 格式不支持 / 内容为空属于不可恢复错误，重试没有意义
            logger.warning("解析失败，置为 dead: %s (%s)", task_id, exc)
            _mark_dead(task_id, str(exc))
            path.unlink(missing_ok=True)
            return
        except Exception as exc:
            # 临时错误：累计重试次数，指数退避后重新投递
            logger.exception("入库任务异常: %s", task_id)
            retry_count = _mark_failure(task_id, str(exc))
            if retry_count is None:
                raise
            countdown = settings.ingest_retry_backoff * (2 ** (retry_count - 1))
            # 重试次数由 PostgreSQL 记录，这里不让 Celery 自行截断
            raise self.retry(exc=exc, countdown=countdown, max_retries=None)

        logger.info("入库完成: task=%s doc=%s chunks=%d", task_id, doc_id, len(chunks))
    finally:
        trace_id_ctx.reset(token)
