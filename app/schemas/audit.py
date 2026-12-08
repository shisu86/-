"""审计查询响应模型，字段与 docs/05 3.10 一致。"""
from pydantic import BaseModel


class AuditItem(BaseModel):
    user_id: str
    role: str | None = None
    dept_id: str | None = None
    action: str
    request_id: str | None = None
    retrieved_doc_ids: list[str] | None = None
    latency_ms: int | None = None
    degraded: bool = False
    result_status: str = "ok"
    created_at: str


class AuditPage(BaseModel):
    total: int
    page: int
    size: int
    items: list[AuditItem]
