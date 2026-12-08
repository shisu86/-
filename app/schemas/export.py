"""导出请求模型。"""
from pydantic import BaseModel, Field


class ExportRequest(BaseModel):
    doc_id: str
    # 一期只支持 pdf（docs/05 3.11）
    format: str = Field(default="pdf", pattern="^pdf$")
