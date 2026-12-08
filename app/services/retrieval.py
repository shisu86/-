"""权限感知混合检索。

流程（docs/13 §6）：
1. query 向量化后进 Milvus 做语义召回；
2. query 原文进 ES 做 BM25 关键词召回；
3. 两路结果用 RRF 融合，再按 chunk_id 回填 PostgreSQL 原文；
4. 任一路不可用或超时：降级到 PostgreSQL 关键词检索，degraded=true，
   并在 Redis 记一段冷却标记，冷却期内直接走降级，避免每次请求都等超时。

术语说明：
- BM25：关键词相关性打分，擅长精确词命中；
- RRF：只看名次不看分数的融合算法，避免两种分数量纲不一致；
- 降级：检索能力受损时仍返回结果，但必须明确告知调用方。

红线：权限条件全部下推到 Milvus / ES；回填原文只按 chunk_id 取，
不在应用层做二次权限过滤。
"""
import asyncio
import logging

import asyncpg

from .. import redis_client
from ..clients import embeddings
from ..clients import es as es_client
from ..clients import milvus as milvus_client
from ..settings import settings
from . import rbac_filter
from .rrf import rrf_fuse

logger = logging.getLogger("app.services.retrieval")

# 返回给上层的片段最大长度，避免把整块正文塞进响应
SNIPPET_LIMIT = 200

# 降级冷却标记：混合检索失败后，短时间内不再尝试，直接走 PG
_COOLDOWN_KEY = "degrade:hybrid"


async def search_chunks(
    pool: asyncpg.Pool,
    *,
    query: str,
    dept_scope: tuple[str, ...],
    max_level: int,
    dept_id: str | None = None,
    doc_type: str | None = None,
    top_k: int = 20,
) -> tuple[list[dict], int, bool]:
    """权限感知检索，返回 (命中列表, 命中数, 是否降级)。"""
    if await _in_cooldown():
        hits = await _pg_search(
            pool,
            query=query,
            dept_scope=dept_scope,
            max_level=max_level,
            dept_id=dept_id,
            doc_type=doc_type,
            top_k=top_k,
        )
        return hits, len(hits), True

    try:
        hits = await _hybrid_search(
            pool,
            query=query,
            dept_scope=dept_scope,
            max_level=max_level,
            dept_id=dept_id,
            doc_type=doc_type,
            top_k=top_k,
        )
    except Exception:
        # Milvus、ES、向量化任一失败都走降级；降级结果必须标记 degraded
        logger.exception("混合检索失败，降级到 PostgreSQL 关键词检索")
        await _mark_cooldown()
        hits = await _pg_search(
            pool,
            query=query,
            dept_scope=dept_scope,
            max_level=max_level,
            dept_id=dept_id,
            doc_type=doc_type,
            top_k=top_k,
        )
        return hits, len(hits), True

    return hits, len(hits), False


# ---------------------------------------------------------------- 混合检索

async def _hybrid_search(
    pool: asyncpg.Pool,
    *,
    query: str,
    dept_scope: tuple[str, ...],
    max_level: int,
    dept_id: str | None,
    doc_type: str | None,
    top_k: int,
) -> list[dict]:
    # 本地模型与两种客户端都是同步调用，放线程里避免阻塞事件循环
    vectors = await asyncio.to_thread(embeddings.embed_texts, [query])
    query_vector = vectors[0]

    milvus_expr = rbac_filter.milvus_filter(
        dept_scope=dept_scope,
        max_level=max_level,
        dept_id=dept_id,
        doc_type=doc_type,
    )
    es_query = rbac_filter.es_filter(
        dept_scope=dept_scope,
        max_level=max_level,
        dept_id=dept_id,
        doc_type=doc_type,
    )

    vector_hits, keyword_hits = await asyncio.gather(
        asyncio.to_thread(
            milvus_client.search,
            query_vector,
            milvus_expr,
            settings.retrieval_top_k_vec,
        ),
        asyncio.to_thread(
            es_client.search,
            query,
            es_query,
            settings.retrieval_top_k_kw,
        ),
    )

    # 向量召回总会给满 top_k，加相似度下限过滤明显不相关的结果；
    # 过滤的是相关性，不是权限，权限已在 Milvus 内过滤
    vector_hits = [
        hit
        for hit in vector_hits
        if hit["score"] >= settings.retrieval_min_vector_score
    ]

    fused = rrf_fuse(
        vector_hits=vector_hits,
        keyword_hits=keyword_hits,
        rrf_k=settings.retrieval_rrf_k,
        top_k=top_k,
    )
    return await _backfill(pool, fused)


async def _backfill(pool: asyncpg.Pool, fused: list[dict]) -> list[dict]:
    """按融合顺序回填切片原文与文档元数据。

    只按 chunk_id 取数：权限已在 Milvus/ES 内过滤，
    这里不再做应用层过滤（CLAUDE.md 红线）。
    """
    if not fused:
        return []

    ids = [item["chunk_id"] for item in fused]
    rows = await pool.fetch(
        """SELECT c.id AS chunk_id, c.seq, c.page_no, c.content,
                  d.id AS doc_id, d.title, d.dept_id, d.security_level
             FROM doc_chunk c
             JOIN document d ON d.id = c.document_id
            WHERE c.id = ANY($1::uuid[])""",
        ids,
    )
    by_id = {str(row["chunk_id"]): row for row in rows}

    hits: list[dict] = []
    for item in fused:
        row = by_id.get(str(item["chunk_id"]))
        if row is None:
            continue
        hits.append(
            {
                "doc_id": str(row["doc_id"]),
                "title": row["title"],
                "chunk_id": str(row["chunk_id"]),
                "seq": row["seq"],
                "page_no": row["page_no"],
                "snippet": _make_snippet(row["content"]),
                # 完整原文供问答拼 prompt 使用；接口响应模型会忽略该字段
                "content": row["content"],
                "dept_id": row["dept_id"],
                "security_level": row["security_level"],
                "score": round(float(item["score"]), 4),
            }
        )
    return hits


# ---------------------------------------------------------------- 降级检索

async def _pg_search(
    pool: asyncpg.Pool,
    *,
    query: str,
    dept_scope: tuple[str, ...],
    max_level: int,
    dept_id: str | None,
    doc_type: str | None,
    top_k: int,
) -> list[dict]:
    """PostgreSQL 关键词检索（pg_trgm + ILIKE）。

    权限条件同样写进 SQL，与 Milvus/ES 保持同一套规则。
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
               d.id AS doc_id,
               d.title,
               d.dept_id,
               d.security_level,
               GREATEST(similarity(c.content, $1), similarity(d.title, $1)) AS score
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
    return [
        {
            "doc_id": str(row["doc_id"]),
            "title": row["title"],
            "chunk_id": str(row["chunk_id"]),
            "seq": row["seq"],
            "page_no": row["page_no"],
            "snippet": _make_snippet(row["content"]),
            "content": row["content"],
            "dept_id": row["dept_id"],
            "security_level": row["security_level"],
            "score": round(float(row["score"]), 4),
        }
        for row in rows
    ]


# ---------------------------------------------------------------- 冷却标记

async def _in_cooldown() -> bool:
    """Redis 不可用时不阻断检索，只是不启用冷却。"""
    redis = redis_client.get_redis()
    if redis is None:
        return False
    try:
        return bool(await redis.get(_COOLDOWN_KEY))
    except Exception:
        logger.warning("读取降级冷却标记失败", exc_info=True)
        return False


async def _mark_cooldown() -> None:
    redis = redis_client.get_redis()
    if redis is None:
        return
    try:
        await redis.set(
            _COOLDOWN_KEY, "1", ex=settings.retrieval_cooldown_seconds
        )
    except Exception:
        logger.warning("写入降级冷却标记失败", exc_info=True)


def _make_snippet(content: str) -> str:
    """截取片段摘要；命中位置高亮留到前端按关键词自行处理。"""
    text = content.strip().replace("\n", " ")
    if len(text) <= SNIPPET_LIMIT:
        return text
    return text[:SNIPPET_LIMIT] + "……"
