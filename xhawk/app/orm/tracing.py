"""执行追踪 PostgreSQL ORM 模型。"""
from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import JSON, Boolean, DateTime, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class TraceBase(DeclarativeBase):
    """与业务 ORM 元数据隔离的 telemetry 声明基类。"""

    pass


class TraceRunModel(TraceBase):
    """一次跨 Dify/FastAPI 的完整运行。"""

    __tablename__ = "trace_runs"
    __table_args__ = (
        Index("idx_trace_runs_started_at", "started_at"),
        Index("idx_trace_runs_status", "status"),
        {"schema": "telemetry"},
    )

    trace_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    dify_workflow_run_id: Mapped[str | None] = mapped_column(String(128), nullable=True, index=True)
    tenant_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    user_query: Mapped[str] = mapped_column(Text, nullable=False, default="")
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="RUNNING")
    intent: Mapped[str | None] = mapped_column(String(128), nullable=True, index=True)
    summary: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    attributes: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    duration_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    event_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    has_truncated_payload: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(UTC))
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(UTC),
        onupdate=lambda: datetime.now(UTC),
    )


class TraceEventModel(TraceBase):
    """一次运行中的结构化阶段事件。"""

    __tablename__ = "trace_events"
    __table_args__ = (
        UniqueConstraint("trace_id", "client_event_id", name="uq_trace_event_client_id"),
        Index("idx_trace_events_trace_sequence", "trace_id", "sequence"),
        Index("idx_trace_events_stage_status", "stage", "status"),
        {"schema": "telemetry"},
    )

    event_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    trace_id: Mapped[str] = mapped_column(
        String(128),
        ForeignKey("telemetry.trace_runs.trace_id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    client_event_id: Mapped[str] = mapped_column(String(160), nullable=False)
    parent_event_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    sequence: Mapped[int] = mapped_column(Integer, nullable=False)
    source: Mapped[str] = mapped_column(String(32), nullable=False)
    stage: Mapped[str] = mapped_column(String(32), nullable=False)
    event_type: Mapped[str] = mapped_column(String(96), nullable=False)
    name: Mapped[str] = mapped_column(String(256), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    input_payload: Mapped[dict[str, Any]] = mapped_column("input", JSON, nullable=False, default=dict)
    output_payload: Mapped[dict[str, Any]] = mapped_column("output", JSON, nullable=False, default=dict)
    evidence_refs: Mapped[list[Any]] = mapped_column(JSON, nullable=False, default=list)
    error: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    attributes: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    duration_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    is_truncated: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
