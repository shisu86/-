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
    # PDF 单页有效字符少于此值时视为扫描页，渲染后走 OCR
    pdf_min_text_chars_per_page: int = 30
    # OCR 未安装时关闭该开关也不会改变结果，这里用于临时停用 OCR 排查问题
    ocr_enabled: bool = True
    ocr_lang: str = "ch"
    # 内网离线模型目录；留空则使用 PaddleOCR 默认缓存位置
    ocr_model_dir: str = ""
    ocr_render_dpi: int = 200

    # 开发期前端跨域直连；生产由 Nginx 同源托管时置空
    cors_origins: list[str] = ["http://127.0.0.1:5173", "http://localhost:5173"]


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
