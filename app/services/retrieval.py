"""检索。

第一阶段只有 PostgreSQL 关键词一路（pg_trgm + ILIKE），作为后续
Milvus 向量召回不可用时的降级路径，也是 B1 阶段唯一可用的检索。

权限条件全部写进 SQL：科室范围 + 密级上限，不在应用层做二次过滤。
"""
import asyncpg

# 返回给上层的片段最大长度，避免把整块正文塞进响应
SNIPPET_LIMIT = 200


async def search_chunks(
    pool: asyncpg.Pool,
    *,
    query: str,
    dept_scope: tuple[str, ...],
    max_level: int,
    dept_id: str | None = None,
    doc_type: str | None = None,
    top_k: int = 20,
) -> tuple[list[dict], int]:
    """按关键词检索切片，返回 (命中列表, 总命中数)。

    dept_scope 含 '*' 表示全局（管理员），此时不限制科室但仍限制密级。
    """
    params: list[object] = [query]
    conditions = ["d.index_status = 'indexed'"]

    # 权限：科室范围下推
    if "*" not in dept_scope:
        params.append(list(dept_scope))
        conditions.append(f"d.dept_id = ANY(${len(params)}::text[])")

    # 权限：密级上限下推
    params.append(max_level)
    conditions.append(f"d.security_level <= ${len(params)}")

    # 用户可选收窄条件（接口层已校验不得扩大范围）
    if dept_id:
        params.append(dept_id)
        conditions.append(f"d.dept_id = ${len(params)}")
    if doc_type:
        params.append(doc_type)
        conditions.append(f"d.doc_type = ${len(params)}")

    params.append(top_k)
    limit_index = len(params)

    sql = f"""
        SELECT c.id AS chunk_id,
               c.seq,
               c.page_no,
               c.content,
               c.token_count,
               d.id AS doc_id,
               d.title,
               d.dept_id,
               d.security_level,
               GREATEST(similarity(c.content, $1), similarity(d.title, $1)) AS score,
               COUNT(*) OVER() AS total
          FROM doc_chunk c
          JOIN document d ON d.id = c.document_id
         WHERE {' AND '.join(conditions)}
           -- 查询按空格拆词，每个词都必须出现在正文或标题中
           AND NOT EXISTS (
               SELECT 1
                 FROM unnest(string_to_array($1, ' ')) AS kw
                WHERE btrim(kw) <> ''
                  AND c.content NOT ILIKE '%' || btrim(kw) || '%'
                  AND d.title NOT ILIKE '%' || btrim(kw) || '%'
           )
         ORDER BY score DESC, d.created_at DESC, c.seq
         LIMIT ${limit_index}
    """

    rows = await pool.fetch(sql, *params)
    total = int(rows[0]["total"]) if rows else 0
    hits = [
        {
            "doc_id": str(row["doc_id"]),
            "title": row["title"],
            "chunk_id": str(row["chunk_id"]),
            "seq": row["seq"],
            "page_no": row["page_no"],
            "snippet": _make_snippet(row["content"]),
            "dept_id": row["dept_id"],
            "security_level": row["security_level"],
            "score": round(float(row["score"]), 4),
        }
        for row in rows
    ]
    return hits, total


def _make_snippet(content: str) -> str:
    """截取片段摘要；B2 接入真实排序后再做命中位置高亮。"""
    text = content.strip().replace("\n", " ")
    if len(text) <= SNIPPET_LIMIT:
        return text
    return text[:SNIPPET_LIMIT] + "……"
