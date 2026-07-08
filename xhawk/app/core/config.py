"""应用核心配置管理"""
from __future__ import annotations

from functools import lru_cache
from typing import Any

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """应用运行配置。

    配置来源为环境变量和 `.env` 文件；字段命名保持现有 xhwak/xhawk 兼容关系，
    不在配置层做无关重命名。
    """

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
    # 运行时事实数据源可走 PostgreSQL 或 NebulaGraph；PostgreSQL 仍保留为 seed / 投影源。
    repository_type: str = "postgres"
    tenant_id: str = "T001"
    default_snapshot_id: str = "SNAP-20260702-POSTGRES-REALISTIC"

    # 数据库配置
    database_url: str = "postgresql+asyncpg://xhwak:xhwak_secret@localhost:5432/xhwak_db"
    database_pool_size: int = 10
    database_max_overflow: int = 20
    database_echo: bool = False

    # Redis
    redis_url: str = "redis://localhost:6379/0"
    redis_max_connections: int = 50

    # NebulaGraph 本地图谱查询配置。当前 read-only adapter 通过 nebula-console 执行固定 nGQL 模板。
    nebula_graph_space: str = "xhawk_ontology"
    nebula_console_container: str = "xhawk-nebula-console"
    nebula_graph_addr: str = "nebula-graphd"
    nebula_graph_port: int = 9669
    nebula_user: str = "root"
    nebula_password: str = "nebula"

    # 安全配置
    secret_key: str = "your-secret-key-change-in-production"
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 30

    # Dify
    dify_api_url: str = "http://localhost:5001"
    dify_api_key: str = "your-dify-api-key"

    @field_validator("repository_type", mode="before")
    @classmethod
    def parse_repository_type(cls, value: Any) -> str:
        """解析并校验 repository（存储库）类型；运行时支持 PostgreSQL 或 NebulaGraph。"""
        repository_type = str(value or "postgres").strip().lower()
        allowed = {"nebula", "postgres"}
        if repository_type not in allowed:
            raise ValueError(f"repository_type must be one of {sorted(allowed)}")
        return repository_type

    @field_validator("debug", mode="before")
    @classmethod
    def parse_debug(cls, value: Any) -> bool:
        """兼容字符串形式的 debug 开关。"""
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
        """兼容字符串形式的 SQLAlchemy echo 开关。"""
        if isinstance(value, str):
            return value.lower() in {"true", "1", "yes"}
        return bool(value)


@lru_cache
def get_settings() -> Settings:
    """获取全局配置单例，避免在请求处理中重复解析环境变量。"""
    return Settings()


settings = get_settings()
