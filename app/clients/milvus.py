"""Milvus 向量库客户端。

术语说明：
- Milvus：开源向量数据库，按向量相似度做最近邻检索；
- HNSW（Hierarchical Navigable Small World）：分层图索引，查询快、召回高；
- COSINE：余弦距离，衡量两个向量方向是否接近，适合语义检索；
- 集合（collection）：相当于关系库里的表。

集合结构见 docs/13 §5.1。主键 id 由 Milvus 自增，业务 ID 是 chunk_id；
自增主键不能用 upsert 指定，所以写入采用「先按 chunk_id 删除、再插入」，
重复执行不会产生重复向量。
"""
import logging

from pymilvus import DataType, MilvusClient

from ..settings import settings

logger = logging.getLogger("app.clients.milvus")

_client: MilvusClient | None = None


class MilvusError(Exception):
    """Milvus 写入失败，由任务层决定重试或死信。"""


def get_client() -> MilvusClient:
    global _client
    if _client is None:
        _client = MilvusClient(uri=settings.milvus_uri)
    return _client


def ensure_collection() -> None:
    """集合不存在时按 docs/13 的定义创建，并建 HNSW + COSINE 索引。"""
    client = get_client()
    if client.has_collection(settings.milvus_collection):
        return

    schema = client.create_schema(auto_id=True, enable_dynamic_field=False)
    schema.add_field("id", DataType.INT64, is_primary=True, auto_id=True)
    schema.add_field("chunk_id", DataType.VARCHAR, max_length=64)
    schema.add_field("doc_id", DataType.VARCHAR, max_length=64)
    # dept_id 与 security_level 是权限过滤字段，检索时在 Milvus 内强制过滤
    schema.add_field("dept_id", DataType.VARCHAR, max_length=128)
    schema.add_field("security_level", DataType.INT8)
    # doc_type 供检索时按文件类型收窄，属于过滤字段
    schema.add_field("doc_type", DataType.VARCHAR, max_length=32)
    schema.add_field("title", DataType.VARCHAR, max_length=512)
    schema.add_field("status", DataType.VARCHAR, max_length=32)
    schema.add_field("embedding", DataType.FLOAT_VECTOR, dim=settings.embedding_dim)

    index_params = client.prepare_index_params()
    index_params.add_index(
        field_name="embedding",
        index_type="HNSW",
        metric_type="COSINE",
        params={"M": 16, "efConstruction": 200},
    )

    try:
        client.create_collection(
            collection_name=settings.milvus_collection,
            schema=schema,
            index_params=index_params,
        )
    except Exception as exc:
        raise MilvusError(f"创建 Milvus 集合失败：{exc}") from exc


def upsert_chunks(rows: list[dict]) -> list[int]:
    """写入切片向量，返回 Milvus 主键（用于回填 doc_chunk.milvus_id）。

    rows 每项字段与集合 schema 一致，embedding 为 1024 维浮点列表。
    """
    if not rows:
        return []

    try:
        ensure_collection()
        client = get_client()
        chunk_ids = [row["chunk_id"] for row in rows]
        # 先删后插：同一 chunk_id 重复写入时覆盖旧记录，保证幂等
        client.delete(
            collection_name=settings.milvus_collection,
            filter=_chunk_filter(chunk_ids),
        )
        result = client.insert(collection_name=settings.milvus_collection, data=rows)
    except MilvusError:
        raise
    except Exception as exc:
        raise MilvusError(f"写入 Milvus 失败：{exc}") from exc

    if isinstance(result, dict):
        return [int(item) for item in result.get("ids", [])]
    return [int(item) for item in getattr(result, "primary_keys", [])]


def search(query_vector: list[float], filter_expr: str, top_k: int) -> list[dict]:
    """向量召回。权限条件由调用方生成并传入，在 Milvus 内强制过滤。"""
    try:
        results = get_client().search(
            collection_name=settings.milvus_collection,
            data=[query_vector],
            filter=filter_expr,
            limit=top_k,
            output_fields=["chunk_id", "doc_id"],
            search_params={"metric_type": "COSINE", "params": {"ef": 64}},
        )
    except Exception as exc:
        raise MilvusError(f"Milvus 检索失败：{exc}") from exc

    hits: list[dict] = []
    for item in results[0] if results else []:
        entity = item.get("entity") or {}
        hits.append(
            {
                "chunk_id": entity.get("chunk_id"),
                "doc_id": entity.get("doc_id"),
                "score": float(item.get("distance", 0.0)),
            }
        )
    return hits


def delete_document(doc_id: str) -> None:
    """按文档删除全部向量，供下线、重建索引使用。"""
    try:
        client = get_client()
        if not client.has_collection(settings.milvus_collection):
            return
        client.delete(
            collection_name=settings.milvus_collection,
            filter=f'doc_id == "{doc_id}"',
        )
    except Exception as exc:
        raise MilvusError(f"删除 Milvus 向量失败：{exc}") from exc


def _chunk_filter(chunk_ids: list[str]) -> str:
    """拼 Milvus 过滤表达式；chunk_id 来自数据库 UUID，不含引号。"""
    quoted = ", ".join(f'"{chunk_id}"' for chunk_id in chunk_ids)
    return f"chunk_id in [{quoted}]"
