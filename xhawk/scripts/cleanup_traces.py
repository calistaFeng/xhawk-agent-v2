"""按配置清理过期执行追踪。"""
from __future__ import annotations

import argparse
import asyncio

from app.core.config import settings
from app.core.database import AsyncSessionLocal
from app.repository.tracing import SqlTraceRepository
from app.services.tracing import TraceSanitizer, TraceService


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="清理 xHawk PostgreSQL telemetry schema 中的过期 Trace。")
    parser.add_argument(
        "--retention-days",
        type=int,
        default=settings.trace_retention_days,
        help="保留天数，默认读取 TRACE_RETENTION_DAYS。",
    )
    return parser.parse_args()


async def cleanup(retention_days: int) -> int:
    if retention_days < 1:
        raise ValueError("retention_days must be greater than zero")
    service = TraceService(
        SqlTraceRepository(AsyncSessionLocal),
        TraceSanitizer(
            max_payload_bytes=settings.trace_max_payload_bytes,
            preview_rows=settings.trace_preview_rows,
        ),
    )
    return await service.cleanup(retention_days)


def main() -> None:
    args = parse_args()
    deleted = asyncio.run(cleanup(args.retention_days))
    print(f"Deleted {deleted} trace runs older than {args.retention_days} days.")


if __name__ == "__main__":
    main()
