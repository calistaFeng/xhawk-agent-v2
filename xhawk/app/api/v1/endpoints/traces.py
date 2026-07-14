"""开发/测试执行追踪 API。"""
from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Response, status

from ....core.config import Settings
from ....schemas.tracing import (
    TraceCompleteRequest,
    TraceEventBatchCreate,
    TraceEventResponse,
    TraceRunCreate,
    TraceRunDetailResponse,
    TraceRunListResponse,
    TraceRunResponse,
    TraceRunStatus,
    WorkflowTraceCompleteRequest,
    WorkflowTraceCompleteResponse,
)
from ....services.tracing import TraceService


def create_router(trace_service: TraceService, config: Settings) -> APIRouter:
    """创建 Trace API；鉴权与业务 Trace 完全隔离。"""

    router = APIRouter(prefix="/api/v1/traces", tags=["traces"])

    def require_write_token(x_trace_token: Annotated[str | None, Header()] = None) -> None:
        _require_token(config.trace_write_token, x_trace_token)

    def require_read_token(x_trace_token: Annotated[str | None, Header()] = None) -> None:
        _require_token(config.trace_read_token, x_trace_token)

    @router.post("/runs", response_model=TraceRunResponse, status_code=status.HTTP_201_CREATED)
    async def create_run(payload: TraceRunCreate, _: None = Depends(require_write_token)) -> TraceRunResponse:
        return await trace_service.create_run(payload)

    @router.post("/workflow/complete", response_model=WorkflowTraceCompleteResponse)
    async def complete_workflow(
        payload: WorkflowTraceCompleteRequest,
        _: None = Depends(require_write_token),
    ) -> WorkflowTraceCompleteResponse:
        return await trace_service.complete_workflow(
            payload,
            trace_ui_base_url=config.trace_ui_base_url,
        )

    @router.post("/{trace_id}/events", response_model=list[TraceEventResponse])
    async def add_events(
        trace_id: str,
        payload: TraceEventBatchCreate,
        _: None = Depends(require_write_token),
    ) -> list[TraceEventResponse]:
        return await trace_service.add_events(trace_id, payload.events)

    @router.post("/{trace_id}/complete", response_model=TraceRunResponse)
    async def complete_run(
        trace_id: str,
        payload: TraceCompleteRequest,
        _: None = Depends(require_write_token),
    ) -> TraceRunResponse:
        run = await trace_service.complete_run(trace_id, payload)
        if run is None:
            raise HTTPException(status_code=404, detail="Trace run not found.")
        return run

    @router.get("", response_model=TraceRunListResponse)
    async def list_runs(
        run_status: TraceRunStatus | None = Query(None, alias="status"),
        query: str | None = Query(None, max_length=200),
        limit: int = Query(50, ge=1, le=200),
        offset: int = Query(0, ge=0),
        _: None = Depends(require_read_token),
    ) -> TraceRunListResponse:
        return await trace_service.list_runs(
            status=run_status,
            query=query,
            limit=limit,
            offset=offset,
        )

    @router.get("/{trace_id}", response_model=TraceRunDetailResponse)
    async def get_run(trace_id: str, _: None = Depends(require_read_token)) -> TraceRunDetailResponse:
        detail = await trace_service.get_detail(trace_id)
        if detail is None:
            raise HTTPException(status_code=404, detail="Trace run not found.")
        return detail

    @router.get("/{trace_id}/events", response_model=list[TraceEventResponse])
    async def get_events(trace_id: str, _: None = Depends(require_read_token)) -> list[TraceEventResponse]:
        detail = await trace_service.get_detail(trace_id)
        if detail is None:
            raise HTTPException(status_code=404, detail="Trace run not found.")
        return detail.events

    @router.get("/{trace_id}/export", response_model=TraceRunDetailResponse)
    async def export_run(
        trace_id: str,
        response: Response,
        _: None = Depends(require_read_token),
    ) -> TraceRunDetailResponse:
        detail = await trace_service.get_detail(trace_id)
        if detail is None:
            raise HTTPException(status_code=404, detail="Trace run not found.")
        response.headers["Content-Disposition"] = f'attachment; filename="{trace_id}.json"'
        return detail

    return router


def _require_token(expected: str, provided: str | None) -> None:
    """本地开发允许空 Token；配置后必须精确匹配。"""

    if expected and provided != expected:
        raise HTTPException(status_code=401, detail="Invalid trace token.")
