"""格式校验请求/响应模型，字段与 docs/05 3.7 一致。"""
from pydantic import BaseModel, Field


class ReviewRequest(BaseModel):
    request_id: str | None = None
    content: str = Field(min_length=1, max_length=50000)
    doc_type: str | None = None


class ReviewIssue(BaseModel):
    rule_id: str | None = None
    level: str
    location: str
    message: str


class ReviewResponse(BaseModel):
    code: int = 0
    hard_issues: list[ReviewIssue]
    suggestions: list[ReviewIssue]
