"""入库解析任务：解析、切片、写 PostgreSQL，然后投递向量化任务。

状态流转（docs/04）：
    pending（已建任务）→ parsing（解析中）→ embedding（向量化中）→ success
启用向量化时，本任务只负责到 embedding，后续由 app.tasks.embed 接手；
关闭向量化（EMBEDDING_ENABLED=false）时，解析完成直接置 success。

术语说明：
- 幂等：同一条消息重复投递时只处理一次，不产生重复文档或切片；
- 死信（dead）：重试超过上限仍失败的终态，不再自动重试，等人工排查；
- 指数退避：重试间隔按 5s、10s、20s……成倍拉长，避免故障时反复冲击依赖。

状态迁移一律走 app.tasks.state 的条件更新，保证幂等。
"""
import logging
import uuid
from pathlib import Path

from psycopg.rows import dict_row

from ..celery_app import QUEUE_EMBED, celery_app
from ..db_sync import get_sync_conn
from ..logging import trace_id_ctx
from ..services import chunking, parse
from ..settings import settings
from . import state
from .embed import embed_document_task

logger = logging.getLogger("app.tasks.ingest")


def _save_result(
    task_id: str,
    chunks: list[chunking.Chunk],
    title: str,
    engine: str,
    page_count: int | None,
    next_status: str,
) -> str:
    """在同一个事务里写 document 与切片，并把任务推进到下一状态。

    事务保证：文档元数据、切片、任务状态要么全部写入，要么全部回滚。
    幂等：投递向量化失败重试时会再次执行到这里，若文档已存在则直接复用，
    不重复插入切片（同一事务里写过就一定完整，不会只写一半）。
    """
    with get_sync_conn(dict_row) as conn:
        with conn.transaction():
            existing = conn.execute(
                """SELECT d.id
                     FROM document d
                     JOIN ingest_task t ON t.id = %s
                    WHERE d.md5 = t.file_md5 AND d.dept_id = t.dept_id""",
                (task_id,),
            ).fetchone()

            if existing:
                doc_id = existing["id"]
            else:
                # 还要走向量化/索引时置 indexing，全链路关闭时才直接 indexed
                doc_status = "indexed" if next_status == "success" else "indexing"
                doc_id = conn.execute(
                    """INSERT INTO document
                           (task_id, md5, title, dept_id, security_level, doc_type,
                            source_path, page_count, chunk_count, index_status, created_by)
                       SELECT id, file_md5, %s, dept_id, security_level,
                              lower(split_part(file_path, '.', -1)), file_path, %s, %s,
                              %s, uploader_id
                         FROM ingest_task
                        WHERE id = %s
                    RETURNING id""",
                    (title, page_count, len(chunks), doc_status, task_id),
                ).fetchone()["id"]

                with conn.cursor() as cur:
                    cur.executemany(
                        """INSERT INTO doc_chunk
                               (document_id, seq, content, token_count, page_no)
                           VALUES (%s, %s, %s, %s, %s)""",
                        [
                            (
                                doc_id,
                                index,
                                chunk.text,
                                chunking.estimate_tokens(chunk.text),
                                chunk.page_no,
                            )
                            for index, chunk in enumerate(chunks, start=1)
                        ],
                    )

            # 进入 embedding 时任务还没结束，finished_at 必须留空
            conn.execute(
                """UPDATE ingest_task
                      SET status = %s, parser_engine = %s, error_msg = NULL,
                          finished_at = CASE WHEN %s = 'success' THEN now() ELSE NULL END
                    WHERE id = %s""",
                (next_status, engine, next_status, task_id),
            )
    return str(doc_id)


def _dispatch_embed(task_id: str) -> None:
    """投递向量化任务；消息体只有 task_id，并透传 trace_id 便于串联日志。"""
    embed_document_task.apply_async(
        args=[task_id],
        queue=QUEUE_EMBED,
        headers={"trace_id": trace_id_ctx.get() or ""},
    )


@celery_app.task(bind=True, name="app.tasks.ingest.parse_document")
def parse_document_task(self, task_id: str) -> None:
    """解析文档并入库。

    bind=True 让任务能通过 self.retry 重新投递自己；
    消息体只传 task_id，文件路径、科室、密级都从数据库读取，
    避免消息体过大，也保证重试时拿到的是最新数据。
    """
    token = trace_id_ctx.set(
        (self.request.headers or {}).get("trace_id") or uuid.uuid4().hex
    )
    try:
        # 条件更新：只有 pending / failed 才能领取，重复消息会被跳过
        row = state.claim(
            task_id,
            ("pending", "failed"),
            "parsing",
            returning=(
                "id, file_path, original_name, dept_id, security_level, uploader_id"
            ),
        )
        if row is None:
            logger.info("任务不存在或已领取，跳过: %s", task_id)
            return

        path = Path(row["file_path"])
        try:
            parsed = parse.parse_document(path)
            chunks = chunking.chunk_segments(parsed.segments)
            if not chunks:
                raise parse.ParseError("切片结果为空")
            # 表格类文档用原始文件名作标题，其余取首段（公文标题通常在第一段）
            file_title = Path(row["original_name"]).stem
            title = (
                file_title
                if parsed.title_from_filename
                else parse.guess_title(parsed.segments, file_title)
            )
            next_status = "embedding" if settings.embedding_enabled else "success"
            doc_id = _save_result(
                task_id, chunks, title, parsed.engine, parsed.page_count, next_status
            )
        except parse.ParseError as exc:
            # 格式不支持 / 内容为空属于不可恢复错误，重试没有意义
            logger.warning("解析失败，置为 dead: %s (%s)", task_id, exc)
            state.mark_dead(task_id, str(exc))
            path.unlink(missing_ok=True)
            return
        except Exception as exc:
            # 临时错误：累计重试次数，指数退避后重新投递
            logger.exception("入库任务异常: %s", task_id)
            retry_count = state.mark_failure(task_id, str(exc))
            if retry_count is None:
                raise
            countdown = settings.ingest_retry_backoff * (2 ** (retry_count - 1))
            # 重试次数由 PostgreSQL 记录，这里不让 Celery 自行截断
            raise self.retry(exc=exc, countdown=countdown, max_retries=None)

        # 切片已落库，接着交给向量化队列；投递失败要重试，否则任务会卡在 embedding
        if settings.embedding_enabled:
            try:
                _dispatch_embed(task_id)
            except Exception as exc:
                logger.exception("投递向量化任务失败: %s", task_id)
                retry_count = state.mark_failure(task_id, f"投递向量化任务失败: {exc}")
                if retry_count is None:
                    raise
                countdown = settings.ingest_retry_backoff * (2 ** (retry_count - 1))
                raise self.retry(exc=exc, countdown=countdown, max_retries=None)

        logger.info(
            "解析完成: task=%s doc=%s chunks=%d next=%s",
            task_id,
            doc_id,
            len(chunks),
            next_status,
        )
    finally:
        trace_id_ctx.reset(token)
