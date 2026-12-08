"""草稿读写、差异记录与幂等。

草稿表状态（docs/04）：
    drafting（生成中）→ awaiting_confirm（等待人工确认）
    → confirmed（已确认）→ saved（已保存）
    取消/断线 → aborted
"""
import difflib
import logging

from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from ..db_sync import get_sync_conn

logger = logging.getLogger("app.services.draft")


def list_by_user(user_id: str, limit: int = 50) -> list[dict]:
    """当前用户的草稿列表，最近更新的在前。"""
    with get_sync_conn(dict_row) as conn:
        return conn.execute(
            """SELECT d.thread_id, d.title, d.status, d.updated_at
                 FROM draft d
                 JOIN conversation c ON c.id = d.conversation_id
                WHERE c.user_id = %s
                ORDER BY d.updated_at DESC
                LIMIT %s""",
            (user_id, limit),
        ).fetchall()


def find_by_request(request_id: str) -> dict | None:
    """幂等查询：同一 request_id 只允许一次起草。"""
    with get_sync_conn(dict_row) as conn:
        return conn.execute(
            """SELECT thread_id, status, content, original_content
                 FROM draft WHERE request_id = %s
                ORDER BY created_at DESC LIMIT 1""",
            (request_id,),
        ).fetchone()


def create_pending(
    *,
    thread_id: str,
    request_id: str,
    user_id: str,
    dept_id: str,
    title: str,
) -> None:
    """创建生成中草稿，同时登记会话；重复的 thread_id 直接忽略。

    draft 表没有 thread_id 唯一约束，因此用显式查询代替 ON CONFLICT；
    事务内先查后插，重复消息不会产生第二条草稿。
    """
    with get_sync_conn(dict_row) as conn:
        with conn.transaction():
            conversation = conn.execute(
                "SELECT id FROM conversation WHERE thread_id = %s", (thread_id,)
            ).fetchone()
            if conversation is None:
                conversation_id = conn.execute(
                    """INSERT INTO conversation
                           (user_id, dept_id, biz_type, thread_id, title)
                       VALUES (%s, %s, 'draft', %s, %s)
                       RETURNING id""",
                    (user_id, dept_id, thread_id, title),
                ).fetchone()["id"]
            else:
                conversation_id = conversation["id"]

            exists = conn.execute(
                "SELECT 1 FROM draft WHERE thread_id = %s", (thread_id,)
            ).fetchone()
            if exists is None:
                conn.execute(
                    """INSERT INTO draft
                           (conversation_id, thread_id, request_id, title, status)
                       VALUES (%s, %s, %s, %s, 'drafting')""",
                    (conversation_id, thread_id, request_id, title),
                )


def mark_awaiting(thread_id: str, original_content: str) -> None:
    """生成完成，写入 AI 初稿并进入等待确认。"""
    with get_sync_conn() as conn:
        conn.execute(
            """UPDATE draft
                  SET original_content = %s, status = 'awaiting_confirm'
                WHERE thread_id = %s AND status = 'drafting'""",
            (original_content, thread_id),
        )


def mark_aborted(thread_id: str) -> None:
    with get_sync_conn() as conn:
        conn.execute(
            """UPDATE draft SET status = 'aborted'
                WHERE thread_id = %s AND status IN ('drafting', 'awaiting_confirm')""",
            (thread_id,),
        )


def get_for_confirm(thread_id: str) -> dict | None:
    with get_sync_conn(dict_row) as conn:
        return conn.execute(
            """SELECT d.thread_id, d.request_id, d.original_content, d.content,
                      d.status, d.confirmed_by, c.user_id
                 FROM draft d
                 LEFT JOIN conversation c ON c.id = d.conversation_id
                WHERE d.thread_id = %s""",
            (thread_id,),
        ).fetchone()


def mark_confirmed(thread_id: str, edited_content: str, user_id: str) -> bool:
    """保存定稿：记录修改差异与确认人。返回 False 表示已被并发请求保存。"""
    with get_sync_conn(dict_row) as conn:
        row = conn.execute(
            "SELECT original_content FROM draft WHERE thread_id = %s", (thread_id,)
        ).fetchone()
        original = (row or {}).get("original_content") or ""

        diff = build_diff(original, edited_content)
        result = conn.execute(
            """UPDATE draft
                  SET content = %s, diff = %s, status = 'saved',
                      confirmed_by = %s, confirmed_at = now()
                WHERE thread_id = %s AND status = 'awaiting_confirm'""",
            (edited_content, Jsonb(diff), user_id, thread_id),
        )
    return result.rowcount > 0


def build_diff(original: str, edited: str) -> dict:
    """记录 AI 初稿与定稿的统一差异，便于审计追责。"""
    diff_lines = list(
        difflib.unified_diff(
            original.splitlines(),
            edited.splitlines(),
            fromfile="ai_draft",
            tofile="edited",
            lineterm="",
        )
    )
    return {
        "unified": "\n".join(diff_lines),
        "changed": original.strip() != edited.strip(),
    }
