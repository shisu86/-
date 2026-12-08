"""双索引行构造：确保权限字段与原文进入正确的索引。"""
from app.clients.milvus import _chunk_filter
from app.tasks.index import MAX_TITLE_LEN, _es_row, _milvus_row


def _doc(title: str = "专项资金管理办法") -> dict:
    return {
        "id": "doc-1",
        "title": title,
        "dept_id": "dept_A",
        "security_level": 2,
        "doc_type": "docx",
    }


def _entry() -> dict:
    return {
        "chunk_id": "chunk-1",
        "payload": {"embedding": [0.1, 0.2, 0.3]},
        "content": "专项资金实行专款专用。",
        "seq": 1,
    }


def test_milvus_row_carries_permission_fields_and_vector():
    row = _milvus_row(_doc(), _entry())

    assert row["chunk_id"] == "chunk-1"
    assert row["doc_id"] == "doc-1"
    assert row["dept_id"] == "dept_A"
    assert row["security_level"] == 2
    assert row["doc_type"] == "docx"
    assert row["status"] == "indexed"
    assert row["embedding"] == [0.1, 0.2, 0.3]


def test_es_row_carries_content_and_permission_fields():
    row = _es_row(_doc(), _entry())

    assert row["content"] == "专项资金实行专款专用。"
    assert row["dept_id"] == "dept_A"
    assert row["security_level"] == 2
    assert row["status"] == "indexed"


def test_long_title_truncated_for_milvus_varchar():
    row = _milvus_row(_doc("标" * 800), _entry())
    assert len(row["title"]) == MAX_TITLE_LEN


def test_chunk_filter_quotes_ids():
    # Milvus 过滤表达式要求字符串带双引号
    assert _chunk_filter(["a-1", "b-2"]) == 'chunk_id in ["a-1", "b-2"]'
