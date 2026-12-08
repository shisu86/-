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

    # 开发期前端跨域直连；生产由 Nginx 同源托管时置空
    cors_origins: list[str] = ["http://127.0.0.1:5173", "http://localhost:5173"]


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
