"""知识问答请求模型。"""
from pydantic import BaseModel, Field


class QaRequest(BaseModel):
    """问答请求；权限范围由 JWT 决定，这里只能收窄。"""

    request_id: str | None = None
    query: str = Field(min_length=1, max_length=1000)
    dept_id: str | None = None
    security_level: int | None = Field(default=None, ge=1, le=4)
    doc_type: str | None = None
    top_k: int = Field(default=8, ge=1, le=20)
