from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

os.environ.setdefault("REPOSITORY_TYPE", "postgres")
os.environ.setdefault("DEFAULT_SNAPSHOT_ID", "SNAP-20260702-POSTGRES-REALISTIC")
os.environ.setdefault("DATABASE_URL", "postgresql+asyncpg://xhwak:xhwak_secret@localhost:5432/xhwak_db")

from app.repository import PostgresGraphRepository  # noqa: E402
from scripts.seed_demo_ontology import _build_realistic_dataset, _payload, _pk_biz  # noqa: E402


def _realistic_payloads(object_types: list[str]) -> list[dict[str, Any]]:
    """为 API contract 测试提供 PostgreSQL payload 镜像。"""
    requested = set(object_types)
    payloads: list[dict[str, Any]] = []
    for object_type, rows in _build_realistic_dataset().items():
        if object_type not in requested:
            continue
        for row in rows:
            payload = _payload(row)
            payload.setdefault("pk_biz", _pk_biz(row))
            payload.setdefault("object_type", object_type)
            payloads.append(payload)
    return payloads


def pytest_configure() -> None:
    """让默认 TestClient 走 PostgresGraphRepository，但用 realistic payload 镜像避免测试依赖外部数据库。"""
    from app import main as app_main

    if isinstance(app_main.repository, PostgresGraphRepository):
        app_main.repository._payloads = _realistic_payloads  # type: ignore[method-assign]
