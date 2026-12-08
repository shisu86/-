"""知识库相关请求/响应模型，字段与 docs/05 接口契约保持一致。"""
from pydantic import BaseModel, Field


class SearchRequest(BaseModel):
    """权限感知检索请求。dept_id / security_level 只能收窄服务端算出的范围。"""

    request_id: str | None = None
    query: str = Field(min_length=1, max_length=500)
    dept_id: str | None = None
    security_level: int | None = Field(default=None, ge=1, le=4)
    doc_type: str | None = None
    top_k: int = Field(default=20, ge=1, le=50)


class SearchHit(BaseModel):
    doc_id: str
    title: str
    chunk_id: str
    seq: int
    page_no: int | None = None
    snippet: str
    dept_id: str
    security_level: int
    score: float


class SearchResponse(BaseModel):
    code: int = 0
    request_id: str | None = None
    degraded: bool = False
    total: int
    hits: list[SearchHit]


class ChunkItem(BaseModel):
    chunk_id: str
    seq: int
    page_no: int | None = None
    content: str
    token_count: int


class ChunkPage(BaseModel):
    total: int
    page: int
    size: int
    items: list[ChunkItem]


class UploadResponse(BaseModel):
    code: int = 0
    task_id: str
    request_id: str
    doc_id: str | None = None
    dedup: bool = False


class TaskStatus(BaseModel):
    """入库任务状态，字段与 docs/05 接口契约 3.2 一致。"""

    task_id: str
    status: str
    parser_engine: str | None = None
    retry_count: int = 0
    doc_id: str | None = None
    error: str | None = None
    created_at: str
    finished_at: str | None = None
    # 原始文件名，任务列表展示用；单任务查询也返回
    file_name: str | None = None


class TaskListPage(BaseModel):
    """任务列表分页，仅管理端使用。"""

    total: int
    page: int
    size: int
    items: list[TaskStatus]


class DocumentDetail(BaseModel):
    """文档元数据；切片正文通过 chunks 接口分页获取，不内嵌。"""

    doc_id: str
    title: str
    dept_id: str
    security_level: int
    doc_type: str | None = None
    page_count: int | None = None
    chunk_count: int
    index_status: str
    version: int
    created_at: str


class DocumentListPage(BaseModel):
    total: int
    page: int
    size: int
    items: list[DocumentDetail]


class KbStats(BaseModel):
    """工作台统计。

    所有数字都按调用者的可读范围计算（部门范围 + 密级上限），
    不返回「全局有多少文档」这类越权信息。
    """

    documents_total: int
    documents_indexed: int
    documents_failed: int
    chunks_total: int
    # 入库任务：active=排队或处理中，failed/dead 分开统计便于发现问题
    tasks_active: int
    tasks_failed: int
    tasks_dead: int
    drafts_total: int
    drafts_awaiting_confirm: int
    # 本周使用次数：检索、问答、起草、确认的审计条数
    week_usage: int
