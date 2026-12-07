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

    # JWT：只验签，不签发
    jwt_public_key_path: str = ""
    jwt_issuer: str = "gov-auth"
    jwt_audience: str = "gov-ai"
    jwt_algorithms: list[str] = ["RS256"]

    # 审计独立连接池
    audit_pool_min_size: int = 1
    audit_pool_max_size: int = 4


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
