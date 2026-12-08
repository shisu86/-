"""权限过滤表达式：两路检索必须使用同一套条件，管理员也不能突破密级。"""
from app.services import rbac_filter


def test_clerk_scope_and_level_pushed_down():
    expr = rbac_filter.milvus_filter(dept_scope=("dept_A",), max_level=2)

    assert expr == (
        'status == "indexed" and dept_id in ["dept_A"] '
        "and security_level <= 2"
    )


def test_admin_star_removes_dept_but_keeps_level():
    expr = rbac_filter.milvus_filter(dept_scope=("*",), max_level=2)

    assert "dept_id in" not in expr
    assert "security_level <= 2" in expr


def test_request_can_only_narrow():
    expr = rbac_filter.milvus_filter(
        dept_scope=("dept_A", "dept_B"),
        max_level=3,
        dept_id="dept_A",
        doc_type="pdf",
    )

    assert 'dept_id == "dept_A"' in expr
    assert 'doc_type == "pdf"' in expr
    assert 'dept_id in ["dept_A", "dept_B"]' in expr


def test_es_filter_matches_milvus_conditions():
    payload = rbac_filter.es_filter(dept_scope=("dept_A",), max_level=2)
    clauses = payload["bool"]["filter"]

    assert {"term": {"status": "indexed"}} in clauses
    assert {"terms": {"dept_id": ["dept_A"]}} in clauses
    assert {"range": {"security_level": {"lte": 2}}} in clauses


def test_es_filter_admin_only_level():
    payload = rbac_filter.es_filter(dept_scope=("*",), max_level=2)
    clauses = payload["bool"]["filter"]

    assert all("dept_id" not in str(clause) for clause in clauses)
    assert {"range": {"security_level": {"lte": 2}}} in clauses


def test_quote_in_scope_is_escaped():
    expr = rbac_filter.milvus_filter(dept_scope=('dept"X',), max_level=1)

    assert 'dept_id in ["dept\\"X"]' in expr
