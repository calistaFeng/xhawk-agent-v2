"""业务请求 Trace ID 传播与请求级事件批量落库。"""
from __future__ import annotations

import logging
from time import perf_counter

from fastapi import Request, Response
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint

from ...core.tracing import new_trace_id, trace_recorder
from ...schemas.tracing import TraceCompleteRequest, TraceEventSource, TraceEventStatus, TraceStage
from ...services.tracing import TraceService

logger = logging.getLogger(__name__)


class TraceMiddleware(BaseHTTPMiddleware):
    """缓冲一次业务请求的事件，并在响应结束后统一写入。"""

    def __init__(self, app: object, trace_service: TraceService) -> None:
        super().__init__(app)  # type: ignore[arg-type]
        self._trace_service = trace_service

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        if request.url.path.startswith(
            ("/api/v1/traces", "/internal/traces", "/docs", "/redoc", "/openapi.json", "/health")
        ):
            return await call_next(request)
        provided_trace_id = request.headers.get("X-Trace-ID") or request.query_params.get("trace_id")
        trace_id = provided_trace_id or new_trace_id()
        buffer, token = trace_recorder.begin(trace_id)
        buffer.externally_bound = provided_trace_id is not None
        started_at = perf_counter()
        trace_recorder.record(
            source=TraceEventSource.FASTAPI,
            stage=TraceStage.REQUEST,
            event_type="REQUEST_STARTED",
            name=f"{request.method} {request.url.path}",
            status=TraceEventStatus.STARTED,
            input={"method": request.method, "path": request.url.path, "query": dict(request.query_params)},
            client_event_id=f"fastapi:{buffer.request_id}:{request.method}:{request.url.path}:started",
        )
        response: Response | None = None
        try:
            response = await call_next(request)
            trace_recorder.record(
                source=TraceEventSource.FASTAPI,
                stage=TraceStage.REQUEST,
                event_type="REQUEST_COMPLETED",
                name=f"{request.method} {request.url.path}",
                status=TraceEventStatus.SUCCESS if response.status_code < 400 else TraceEventStatus.ERROR,
                output={"status_code": response.status_code},
                duration_ms=int((perf_counter() - started_at) * 1000),
                client_event_id=f"fastapi:{buffer.request_id}:{request.method}:{request.url.path}:completed",
            )
            response.headers["X-Trace-ID"] = trace_id
            return response
        except Exception as exc:
            trace_recorder.record(
                source=TraceEventSource.FASTAPI,
                stage=TraceStage.REQUEST,
                event_type="REQUEST_FAILED",
                name=f"{request.method} {request.url.path}",
                status=TraceEventStatus.ERROR,
                error={"type": type(exc).__name__, "message": str(exc)},
                duration_ms=int((perf_counter() - started_at) * 1000),
                client_event_id=f"fastapi:{buffer.request_id}:{request.method}:{request.url.path}:failed",
            )
            raise
        finally:
            trace_recorder.end(token)
            try:
                await self._trace_service.flush_buffer(buffer)
                if not buffer.externally_bound:
                    await self._trace_service.complete_run(buffer.trace_id, TraceCompleteRequest(intent=None))
            except Exception:
                logger.exception("Trace persistence failed", extra={"trace_id": trace_id})
