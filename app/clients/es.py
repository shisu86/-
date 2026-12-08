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


def delete_document(doc_id: str) -> None:
    """按文档删除全部切片，供下线、重建索引使用。"""
    try:
        get_client().delete_by_query(
            index=settings.es_index,
            query={"term": {"doc_id": doc_id}},
            refresh=True,
        )
    except Exception as exc:
        raise ElasticsearchError(f"删除 ES 文档失败：{exc}") from exc
