"""入库任务状态迁移的公共操作。

所有迁移统一用「条件更新 + 旧状态校验」：
- 把「当前状态是否允许」写进 UPDATE ... WHERE，由数据库原子判断；
- 两个 Worker 同时收到同一条消息时，只有一个能把状态改成新值并拿到行，
  另一个更新 0 行后直接跳过，从而实现幂等；
- 不要让 Worker 自己先查状态再更新，中间有竞态窗口。

状态含义见 docs/04：
pending（已建任务）→ parsing（解析/OCR）→ embedding（向量化）
→ indexing（写双索引）→ success；失败为 failed（可重试）/ dead（死信）。
"""
from psycopg.rows import dict_row

from ..db_sync import get_sync_conn
from ..settings import settings


def claim(
    task_id: str,
    from_statuses: tuple[str, ...],
    to_status: str,
    returning: str = "*",
) -> dict | None:
    """领取任务：仅当当前状态属于 from_statuses 时才迁移到 to_status。

    返回更新后的行；返回 None 表示任务不存在、已被其他 Worker 领取或已是终态。
    returning 只传本模块内写死的列名，不要拼接外部输入。
    """
    with get_sync_conn(dict_row) as conn:
        return conn.execute(
            f"""UPDATE ingest_task
                   SET status = %s,
                       started_at = COALESCE(started_at, now())
                 WHERE id = %s AND status = ANY(%s)
             RETURNING {returning}""",
            (to_status, task_id, list(from_statuses)),
        ).fetchone()


def set_status(task_id: str, status: str) -> None:
    """无条件改状态，仅用于「上一步刚成功、立即进入下一阶段」的场景。"""
    with get_sync_conn() as conn:
        conn.execute(
            "UPDATE ingest_task SET status = %s WHERE id = %s",
            (status, task_id),
        )


def mark_dead(task_id: str, error: str) -> None:
    """置为死信：不可恢复的错误（文件损坏、格式不支持、模型配置错误）。"""
    with get_sync_conn() as conn:
        conn.execute(
            """UPDATE ingest_task
                  SET status = 'dead', error_msg = %s, finished_at = now()
                WHERE id = %s""",
            (error[:1000], task_id),
        )


def mark_failure(task_id: str, error: str) -> int | None:
    """记录一次可重试失败，返回新的 retry_count；返回 None 表示已转死信。

    达到 ingest_max_retries 时状态直接置 dead，不再继续重试。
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
