"""Elasticsearch 关键词索引客户端。

术语说明：
- BM25：经典关键词相关性打分算法，适合精确词命中；
- 分词器（analyzer）：把中文句子切成词，默认 standard 按字切，
  装了 IK 插件后可用 ik_max_word 按词切，效果更好；
- _id：ES 文档主键，这里用 chunk_id，重复写入自然覆盖，天然幂等。

索引结构见 docs/13 §5.2。开发机未装 IK 插件时用 standard，
生产通过 ES_ANALYZER=ik_max_word 切换。
"""
import logging

from elasticsearch import Elasticsearch, helpers

from ..settings import settings

logger = logging.getLogger("app.clients.es")

_client: Elasticsearch | None = None


class ElasticsearchError(Exception):
    """ES 写入失败，由任务层决定重试或死信。"""


def get_client() -> Elasticsearch:
    global _client
    if _client is None:
        _client = Elasticsearch(settings.es_url)
    return _client


def ensure_index() -> None:
    client = get_client()
    if client.indices.exists(index=settings.es_index):
        return

    mappings = {
        "properties": {
            "chunk_id": {"type": "keyword"},
            "doc_id": {"type": "keyword"},
            "dept_id": {"type": "keyword"},
            "security_level": {"type": "integer"},
            "doc_type": {"type": "keyword"},
            "title": {"type": "text", "analyzer": settings.es_analyzer},
            "content": {"type": "text", "analyzer": settings.es_analyzer},
            "status": {"type": "keyword"},
        }
    }
    try:
        client.indices.create(index=settings.es_index, mappings=mappings)
    except Exception as exc:
        raise ElasticsearchError(f"创建 ES 索引失败：{exc}") from exc


def upsert_chunks(rows: list[dict]) -> int:
    """批量写入切片，_id 用 chunk_id，重复写入覆盖。返回成功条数。"""
    if not rows:
        return 0

    try:
        ensure_index()
        actions = [
            {
                "_index": settings.es_index,
                "_id": row["chunk_id"],
                "_source": row,
            }
            for row in rows
        ]
        success, errors = helpers.bulk(
            get_client(), actions, raise_on_error=False, stats_only=False
        )
    except ElasticsearchError:
        raise
    except Exception as exc:
        raise ElasticsearchError(f"写入 ES 失败：{exc}") from exc

    if errors:
        raise ElasticsearchError(f"ES 批量写入有 {len(errors)} 条失败")
    return int(success)


def search(query: str, filters: dict, top_k: int) -> list[dict]:
    """关键词召回（BM25）。权限条件放在 filters 的 bool.filter 里下推。

    title^2 表示标题命中权重是正文的两倍，公文标题通常最能代表主题。
    """
    body = {
        "bool": {
            **filters["bool"],
            "must": [
                {
                    "multi_match": {
                        "query": query,
                        "fields": ["title^2", "content"],
                        # 默认是 OR：standard 分词会把中文切成单字，
                        # 只要命中「验」「证」任一字就返回，噪声很大；
                        # 改成 AND 后要求所有词都出现，与 PG 降级的拆词逻辑一致
                        "operator": "and",
                    }
                }
            ],
        }
    }
    try:
        response = get_client().search(index=settings.es_index, query=body, size=top_k)
    except Exception as exc:
        raise ElasticsearchError(f"ES 检索失败：{exc}") from exc

    hits: list[dict] = []
    for hit in response["hits"]["hits"]:
        source = hit.get("_source") or {}
        hits.append(
            {
                "chunk_id": source.get("chunk_id"),
                "doc_id": source.get("doc_id"),
                "score": float(hit.get("_score") or 0.0),
            }
        )
    return hits


def delete_document(doc_id: str) -> None:
    """按文档删除全部切片，供下线、重建索引使用。"""
    try:
        client = get_client()
        if not client.indices.exists(index=settings.es_index):
            return
        client.delete_by_query(
            index=settings.es_index,
            query={"term": {"doc_id": doc_id}},
            refresh=True,
        )
    except Exception as exc:
        raise ElasticsearchError(f"删除 ES 文档失败：{exc}") from exc
