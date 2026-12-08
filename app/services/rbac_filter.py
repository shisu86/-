"""检索权限过滤表达式。

红线（CLAUDE.md §6）：权限条件必须下推到 Milvus / ES，禁止召回后在应用层过滤。
向量路与关键词路必须使用同一套条件，避免两路结果范围不一致。

条件（docs/13 §5.3）：
    dept_id in (dept_scope)  and  security_level <= max_level  and  status = 'indexed'

术语说明：
- dept_scope：JWT 里 Java 展开好的可读科室列表；含 '*' 表示全局（管理员）。
  管理员只放开部门，密级上限仍然生效。
- max_level：本人密级上限，检索只能向下，不能放大。
- status：只有已索引的切片才可召回，避免半成品进入结果。
"""
from typing import Any


def milvus_filter(
    *,
    dept_scope: tuple[str, ...],
    max_level: int,
    dept_id: str | None = None,
    doc_type: str | None = None,
) -> str:
    """生成 Milvus 布尔表达式。

    例：status == "indexed" and dept_id in ["dept_A"] and security_level <= 2
    """
    conditions = ['status == "indexed"']

    if "*" not in dept_scope:
        values = ", ".join(f'"{_escape(value)}"' for value in dept_scope)
        conditions.append(f"dept_id in [{values}]")

    conditions.append(f"security_level <= {int(max_level)}")

    # 用户请求的科室只能是本人范围里的一个，接口层已校验不得放大
    if dept_id:
        conditions.append(f'dept_id == "{_escape(dept_id)}"')
    if doc_type:
        conditions.append(f'doc_type == "{_escape(doc_type)}"')

    return " and ".join(conditions)


def es_filter(
    *,
    dept_scope: tuple[str, ...],
    max_level: int,
    dept_id: str | None = None,
    doc_type: str | None = None,
) -> dict[str, Any]:
    """生成 Elasticsearch bool.filter 子句，条件与 Milvus 严格一致。"""
    clauses: list[dict[str, Any]] = [
        {"term": {"status": "indexed"}},
        {"range": {"security_level": {"lte": int(max_level)}}},
    ]

    if "*" not in dept_scope:
        clauses.append({"terms": {"dept_id": list(dept_scope)}})

    if dept_id:
        clauses.append({"term": {"dept_id": dept_id}})
    if doc_type:
        clauses.append({"term": {"doc_type": doc_type}})

    return {"bool": {"filter": clauses}}


def _escape(value: str) -> str:
    """过滤表达式是字符串拼接，科室 ID 理论上来自 JWT，仍需防引号注入。"""
    return str(value).replace("\\", "\\\\").replace('"', '\\"')
