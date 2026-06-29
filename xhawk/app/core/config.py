"""应用核心配置管理"""
from __future__ import annotations

from functools import lru_cache
from typing import Any

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """应用配置Runtime settings loaded from environment variables and .env."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # 应用配置
    app_name: str = "xhwak"
    app_version: str = "0.1.0"
    debug: bool = False
    log_level: str = "INFO"
    repository_type: str = "mock"
    tenant_id: str = "T001"
    default_snapshot_id: str = "SNAP-20260608-MOCK"

    # 数据库配置
    database_url: str = "postgresql+asyncpg://xhwak:xhwak_secret@localhost:5432/xhwak_db"
    database_pool_size: int = 10
    database_max_overflow: int = 20
    database_echo: bool = False

    # Redis
    redis_url: str = "redis://localhost:6379/0"
    redis_max_connections: int = 50

    # 安全配置
    secret_key: str = "your-secret-key-change-in-production"
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 30

    # Dify
    dify_api_url: str = "http://localhost:5001"
    dify_api_key: str = "your-dify-api-key"

    # External data platform, reserved for the post-MVP RemoteOntologyRepository.
    # 外部数据平台，专为MVP之后的RemoteOntologyRepository保留。
    data_platform_api_url: str = "http://localhost:8000"
    data_platform_api_key: str = "mock-key"
    remote_repository_http_enabled: bool = False
    remote_repository_timeout_seconds: float = 3.0

    @field_validator("remote_repository_timeout_seconds", mode="before")
    @classmethod
    def parse_remote_repository_timeout_seconds(cls, value: Any) -> float:
        timeout = float(value)
        if timeout <= 0:
            raise ValueError("remote_repository_timeout_seconds must be greater than 0")
        return timeout

    @field_validator("repository_type", mode="before")
    @classmethod
    def parse_repository_type(cls, value: Any) -> str:
        repository_type = str(value or "mock").strip().lower()
        allowed = {"mock", "remote", "postgres", "nebula"}
        if repository_type not in allowed:
            raise ValueError(f"repository_type must be one of {sorted(allowed)}")
        return repository_type

    @field_validator("debug", mode="before")
    @classmethod
    def parse_debug(cls, value: Any) -> bool:
        if isinstance(value, str):
            normalized = value.strip().lower()
            if normalized in {"true", "1", "yes", "on", "debug", "dev", "development"}:
                return True
            if normalized in {"false", "0", "no", "off", "release", "prod", "production"}:
                return False
        return bool(value)

    @field_validator("database_echo", mode="before")
    @classmethod
    def parse_db_echo(cls, value: Any) -> bool:
        if isinstance(value, str):
            return value.lower() in {"true", "1", "yes"}
        return bool(value)

    @field_validator("remote_repository_http_enabled", mode="before")
    @classmethod
    def parse_remote_repository_http_enabled(cls, value: Any) -> bool:
        if isinstance(value, str):
            return value.strip().lower() in {"true", "1", "yes", "on"}
        return bool(value)


@lru_cache
def get_settings() -> Settings:
    """获取全局配置单例."""
    return Settings()


settings = get_settings()
