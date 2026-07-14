from __future__ import annotations

from time import perf_counter

from fastapi import APIRouter, HTTPException

from app.core.tracing import trace_recorder
from app.schemas.tracing import TraceEventSource, TraceEventStatus, TraceStage

from ..schemas import (
    InventoryAnalysisResult,
    InventoryAnalysisTask,
)
from ..services import InventoryAgentService


def create_router(agent_service: InventoryAgentService) -> APIRouter:
    """创建库存通 Agent 路由。

    `analyze` 是库存通唯一对外主入口：库存通先判断任务属于分布、对比、事实查询、趋势还是诊断，
    再从图谱取数并按需触发 L1-L3 诊断技能。
    """
    router = APIRouter(prefix="/api/v1/agent/inventory", tags=["inventory-agent"])

    @router.post("/analyze", response_model=InventoryAnalysisResult)
    def analyze(payload: InventoryAnalysisTask) -> InventoryAnalysisResult:
        trace_recorder.bind(payload.trace_id)
        started_at = perf_counter()
        try:
            result = agent_service.analyze(payload)
            trace_recorder.record(
                source=TraceEventSource.AGENT,
                stage=TraceStage.AGENT,
                event_type="AGENT_COMPLETED",
                name="inventory_analyze",
                input=payload.model_dump(mode="json"),
                output=result.model_dump(mode="json"),
                evidence_refs=result.report.source_refs,
                status=(
                    TraceEventStatus.WARNING
                    if result.report.missing_evidence or result.report.warnings
                    else TraceEventStatus.SUCCESS
                ),
                duration_ms=int((perf_counter() - started_at) * 1000),
            )
            return result
        except ValueError as exc:
            trace_recorder.record(
                source=TraceEventSource.AGENT,
                stage=TraceStage.AGENT,
                event_type="AGENT_FAILED",
                name="inventory_analyze",
                status=TraceEventStatus.ERROR,
                input=payload.model_dump(mode="json"),
                error={"type": type(exc).__name__, "message": str(exc)},
                duration_ms=int((perf_counter() - started_at) * 1000),
            )
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    return router
