"""公文起草请求模型，字段与 docs/05 3.5 / 3.6 一致。"""
from pydantic import BaseModel, Field


class DraftRequest(BaseModel):
    request_id: str = Field(min_length=1, max_length=128)
    # 不传则服务端生成
    thread_id: str | None = None
    points: str = Field(min_length=1, max_length=2000)


class DraftConfirmRequest(BaseModel):
    request_id: str = Field(min_length=1, max_length=128)
    edited_content: str = Field(min_length=1, max_length=50000)


class DraftListItem(BaseModel):
    thread_id: str
    title: str | None = None
    status: str
    updated_at: str


class DraftListPage(BaseModel):
    total: int
    items: list[DraftListItem]
