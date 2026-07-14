"""请求级 Trace 上下文与同步事件缓冲。"""
from __future__ import annotations

import uuid
from contextvars import ContextVar, Token
from dataclasses import dataclass, field
from datetime import UTC, datetime
from time import perf_counter
from typing import Any

from ..schemas.tracing import (
    TraceEventCreate,
    TraceEventSource,
    TraceEventStatus,
    TraceStage,
)


def new_trace_id() -> str:
    """生成不携带业务含义的 Trace ID。"""

    return f"tr_{uuid.uuid4().hex}"


@dataclass
class TraceBuffer:
    """单个 HTTP 请求内共享的可变事件缓冲。"""

    trace_id: str
    request_id: str = field(default_factory=lambda: uuid.uuid4().hex)
    externally_bound: bool = False
    events: list[TraceEventCreate] = field(default_factory=list)
    started_at: float = field(default_factory=perf_counter)


_current_trace: ContextVar[TraceBuffer | None] = ContextVar("xhawk_current_trace", default=None)


class TraceRecorder:
    """业务层使用的无 I/O 事件记录器。"""

    def begin(self, trace_id: str | None = None) -> tuple[TraceBuffer, Token[TraceBuffer | None]]:
        buffer = TraceBuffer(trace_id=trace_id or new_trace_id())
        return buffer, _current_trace.set(buffer)

    def end(self, token: Token[TraceBuffer | None]) -> None:
        _current_trace.reset(token)

    def current(self) -> TraceBuffer | None:
        return _current_trace.get()

    def current_trace_id(self) -> str | None:
        buffer = self.current()
        return buffer.trace_id if buffer else None

    def bind(self, trace_id: str | None) -> None:
        """把当前请求缓冲绑定到编排层传入的 Trace ID。"""
        buffer = self.current()
        if buffer is not None and trace_id:
            if trace_id != buffer.trace_id:
                buffer.externally_bound = True
            buffer.trace_id = trace_id

    def record(
        self,
        *,
        source: TraceEventSource,
        stage: TraceStage,
        event_type: str,
        name: str,
        status: TraceEventStatus = TraceEventStatus.SUCCESS,
        input: dict[str, Any] | None = None,
        output: dict[str, Any] | None = None,
        evidence_refs: list[Any] | None = None,
        error: dict[str, Any] | None = None,
        duration_ms: int | None = None,
        parent_event_id: str | None = None,
        attributes: dict[str, Any] | None = None,
        client_event_id: str | None = None,
    ) -> str | None:
        buffer = self.current()
        if buffer is None:
            return None
        event_key = client_event_id or f"{source.value}:{buffer.request_id}:{event_type}:{len(buffer.events) + 1}"
        buffer.events.append(
            TraceEventCreate(
                client_event_id=event_key,
                parent_event_id=parent_event_id,
                source=source,
                stage=stage,
                event_type=event_type,
                name=name,
                status=status,
                input=input or {},
                output=output or {},
                evidence_refs=evidence_refs or [],
                error=error,
                occurred_at=datetime.now(UTC),
                duration_ms=duration_ms,
                attributes=attributes or {},
            )
        )
        return event_key


trace_recorder = TraceRecorder()
