"""应用配置。所有 DSN、地址、路径走配置，不硬编码。"""
from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    app_name: str = "gov-doc-ai"
    debug: bool = False

    # PostgreSQL（Web 与 Worker 共用 DSN，占位符不同）
    pg_dsn: str = "postgresql://govdoc:govdoc_dev@localhost:5433/govdoc"

    # Redis：broker、幂等锁、降级标记
    redis_url: str = "redis://localhost:6380/0"

    # Celery：留空则复用 redis_url；结果后端默认切到 db 1，与队列隔离
    celery_broker_url: str = ""
    celery_result_backend: str = ""

    # 入库任务：重试上限、指数退避基数（秒）、软/硬超时（秒）
    ingest_max_retries: int = 3
    ingest_retry_backoff: int = 5
    ingest_task_soft_time_limit: int = 300
    ingest_task_time_limit: int = 360

    # JWT：只验签，不签发
    jwt_public_key_path: str = ""
    jwt_issuer: str = "gov-auth"
    jwt_audience: str = "gov-ai"
    jwt_algorithms: list[str] = ["RS256"]

    # 审计独立连接池
    audit_pool_min_size: int = 1
    audit_pool_max_size: int = 4

    # 文件上传：落盘目录与单文件大小上限（默认 200MB）
    upload_dir: str = "./data/uploads"
    max_upload_size: int = 200 * 1024 * 1024

    # 向量化：local=本机 sentence-transformers 加载模型；http=内网 vLLM 的 OpenAI 兼容接口
    embedding_provider: str = "local"
    embedding_model_path: str = "D:/vibecoding/models/bge-m3"
    # 本地推理设备：cpu / cuda（有可用 GPU 时可切到 cuda）
    embedding_device: str = "cpu"
    # http 模式的接口根地址，例如 http://127.0.0.1:8001/v1
    embedding_base_url: str = ""
    embedding_model: str = "BAAI/bge-m3"
    # BGE-M3 输出维度，必须与 Milvus collection 定义一致
    embedding_dim: int = 1024
    # 每批送模型的文本条数：太大占内存，太小时批调用开销占比高
    embedding_batch_size: int = 16
    # http 模式单次请求超时（秒）
    embedding_timeout: int = 60
    # 是否启用向量化：关闭后解析完成即置 success，不投递向量化任务
    embedding_enabled: bool = True

    # Milvus 向量库
    milvus_uri: str = "http://localhost:19530"
    milvus_collection: str = "govdoc_chunks"
    # Elasticsearch 关键词索引
    es_url: str = "http://localhost:9201"
    es_index: str = "govdoc_chunks"
    # 中文分词器：ik_max_word 按词切（需 ES 镜像带 IK 插件，见 deploy/elasticsearch）；
    # 没有插件的环境用 standard（按单字切，召回噪声大，仅作回退）
    es_analyzer: str = "ik_max_word"
    # 是否启用双索引：关闭后向量化完成即置 success，不写 Milvus/ES
    index_enabled: bool = True

    # 对账任务执行间隔（秒）
    reconcile_interval_seconds: int = 600

    # 检索：两路各召回多少候选、RRF 的 k 值、降级冷却时间（秒）
    retrieval_top_k_vec: int = 40
    retrieval_top_k_kw: int = 40
    retrieval_rrf_k: int = 60
    retrieval_cooldown_seconds: int = 60
    # LLM：内网 vLLM 的 OpenAI 兼容接口，例如 http://127.0.0.1:8001/v1
    llm_base_url: str = ""
    llm_model: str = "qwen2.5-7b-instruct"
    # 内网通常不需要鉴权；需要时填入
    llm_api_key: str = ""
    # 单次生成超时（秒）；流式场景下是「无数据」的最长等待
    llm_timeout: int = 120
    # 公文场景要稳定、少发挥，温度调低
    llm_temperature: float = 0.2
    llm_max_tokens: int = 1024

    # 向量召回的最低余弦相似度：低于该值的切片视为不相关，避免「总能返回一屏」。
    # 短文本相似度普遍偏高，0.6 是当前测试语料下的经验值，接入真实语料后需再校准。
    retrieval_min_vector_score: float = 0.6

    # 文档解析
    # PDF 单页有效字符（不计空白）少于此值时视为扫描页，渲染成图片后走 OCR。
    # 调大：更多页面走 OCR，慢但能识别「少量文字 + 图片」的页；
    # 调小：更多页面按文字层处理，快但可能漏掉图片里的文字。
    pdf_min_text_chars_per_page: int = 30
    # OCR 总开关。未安装 PaddleOCR 时开不开结果都一样（只能走文字层）
    ocr_enabled: bool = True
    # 识别语言：ch 表示中文（同时支持中英文混排）
    ocr_lang: str = "ch"
    # 内网离线模型目录；留空则使用 PaddleOCR 默认缓存位置。
    # 内网无法联网下载模型，正式部署必须指向本地目录
    ocr_model_dir: str = ""
    # 扫描页渲染 DPI（每英寸点数）：越高越清晰、越慢；200 是清晰度与速度的折中
    ocr_render_dpi: int = 200

    # 限流：按「用户 + 动作」计数，固定窗口 60 秒（docs/11 5.4 约定 10 次/分钟）。
    # 只保护消耗资源或产生副作用的接口；列表查询与任务轮询不计数，
    # 否则前端轮询任务状态会把自己限死。
    rate_limit_enabled: bool = True
    rate_limit_per_minute: int = 10

    # 幂等记录保留时长（秒）：同一 request_id 在该窗口内重发，返回首次结果。
    # 窗口过短起不到防重作用，过长会让 request_id 复用更容易撞车，5 分钟是文档约定值。
    idempotency_ttl_seconds: int = 300

    # 开发期前端跨域直连；生产由 Nginx 同源托管时置空
    cors_origins: list[str] = ["http://127.0.0.1:5173", "http://localhost:5173"]


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
