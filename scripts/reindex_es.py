"""按当前分词器全量重建 Elasticsearch 索引。

什么时候需要：
- 切换 ES_ANALYZER（standard → ik_max_word）后，已有索引的 mapping 改不了，
  必须删除后按新分词器重建；
- 索引损坏、结构升级。

不重建 Milvus：向量与分词器无关，向量索引保持不动。
重建期间关键词检索会缺数据（向量召回仍可用），建议在维护窗口执行。

用法：
    python scripts/reindex_es.py --recreate          # 删除并重建
    python scripts/reindex_es.py                     # 只补写缺失切片
    python scripts/reindex_es.py --dry-run           # 只统计，不写 ES

注意：--recreate 会删除整个索引，执行前确认 ES_INDEX 指向的是本项目的索引。
"""
import argparse
import sys

from psycopg.rows import dict_row

from app.clients import es
from app.db_sync import get_sync_conn
from app.settings import settings

# 与 tasks/index.py 的 MAX_TITLE_LEN 保持一致
MAX_TITLE_LEN = 512


def _fetch_chunks(batch_size: int):
    """分批读取已索引文档的切片；生成器避免一次把全部正文读进内存。"""
    with get_sync_conn(row_factory=dict_row) as conn:
        with conn.cursor(name="es_rebuild") as cur:  # 服务端游标，逐批拉取
            cur.itersize = batch_size
            cur.execute(
                """SELECT c.id, c.document_id, c.content,
                          d.title, d.dept_id, d.security_level, d.doc_type
                     FROM doc_chunk c
                     JOIN document d ON d.id = c.document_id
                    WHERE d.index_status = 'indexed'
                    ORDER BY c.document_id, c.seq"""
            )
            yield from cur


def _to_row(row: dict) -> dict:
    """字段与 tasks/index.py::_es_row 完全一致，保证两条写入路径同构。"""
    return {
        "chunk_id": str(row["id"]),
        "doc_id": str(row["document_id"]),
        "dept_id": row["dept_id"],
        "security_level": int(row["security_level"]),
        "doc_type": row["doc_type"] or "",
        "title": (row["title"] or "")[:MAX_TITLE_LEN],
        "content": row["content"],
        "status": "indexed",
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="全量重建 Elasticsearch 索引")
    parser.add_argument(
        "--recreate",
        action="store_true",
        help="先删除索引再创建（切换分词器时必须加）",
    )
    parser.add_argument("--batch-size", type=int, default=500)
    parser.add_argument("--dry-run", action="store_true", help="只统计，不写 ES")
    args = parser.parse_args()

    print(f"索引={settings.es_index} 分词器={settings.es_analyzer}")

    if args.dry_run:
        total = sum(1 for _ in _fetch_chunks(args.batch_size))
        print(f"待写入切片：{total}")
        return 0

    if args.recreate:
        client = es.get_client()
        # ignore_unavailable：索引本来不存在时不报错，方便首次执行
        client.indices.delete(index=settings.es_index, ignore_unavailable=True)
        print("已删除旧索引")
    es.ensure_index()

    written = 0
    batch: list[dict] = []
    for row in _fetch_chunks(args.batch_size):
        batch.append(_to_row(row))
        if len(batch) >= args.batch_size:
            written += es.upsert_chunks(batch)
            batch = []
    if batch:
        written += es.upsert_chunks(batch)

    # bulk 写入默认 1 秒后才可搜；强制刷新，让重建结果立即可见
    es.get_client().indices.refresh(index=settings.es_index)
    print(f"写入完成：{written} 条")
    return 0


if __name__ == "__main__":
    sys.exit(main())
