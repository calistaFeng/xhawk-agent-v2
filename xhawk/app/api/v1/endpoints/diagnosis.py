from __future__ import annotations

from collections.abc import Callable
from time import perf_counter
from typing import TypeVar

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from ....core.tracing import trace_recorder
from ....schemas import (
    L1DiagnosisResponse,
    L2DiagnosisResponse,
    L2Request,
    L3DiagnosisResponse,
    L3Request,
    L4DiagnosisResponse,
    L4Request,
    L5DiagnosisResponse,
    L5Request,
    SimulationRequest,
    SimulationResponse,
    WarehouseScopeRequest,
)
from ....schemas.tracing import TraceEventSource, TraceEventStatus, TraceStage
from ....services import DiagnosisService

T = TypeVar("T")


def create_router(diagnosis_service: DiagnosisService) -> APIRouter:
    """创建诊断与模拟路由，保持 endpoint 层只做 HTTP 适配。"""
    router = APIRouter()

    @router.get("/api/v1/snapshot/latest")
    def latest_snapshot() -> dict:
        """返回当前可用的最新诊断快照。"""
        return _trace_tool("latest_snapshot", {}, diagnosis_service.latest_snapshot)

    @router.post("/api/v1/diagnosis/l1", response_model=L1DiagnosisResponse)
    def diagnose_l1(payload: WarehouseScopeRequest) -> L1DiagnosisResponse:
        """执行 L1 全局库存诊断。"""
        trace_recorder.bind(payload.trace_id)
        return _trace_tool(
            "diagnose_l1",
            payload.model_dump(mode="json"),
            lambda: diagnosis_service.diagnose_l1(payload.snapshot_id, payload.warehouse_scope),
        )

    @router.post("/api/v1/diagnosis/l2", response_model=L2DiagnosisResponse)
    def diagnose_l2(payload: L2Request) -> L2DiagnosisResponse:
        """执行 L2 品类下钻诊断。"""
        trace_recorder.bind(payload.trace_id)
        try:
            return _trace_tool(
                "diagnose_l2",
                payload.model_dump(mode="json"),
                lambda: diagnosis_service.diagnose_l2(
                    payload.category_id,
                    payload.snapshot_id,
                    payload.warehouse_scope,
                ),
            )
        except ValueError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @router.post("/api/v1/diagnosis/l3", response_model=L3DiagnosisResponse)
    def diagnose_l3(payload: L3Request) -> L3DiagnosisResponse:
        """执行 L3 SKU 级诊断。"""
        trace_recorder.bind(payload.trace_id)
        return _trace_tool(
            "diagnose_l3",
            payload.model_dump(mode="json"),
            lambda: diagnosis_service.diagnose_l3(
                snapshot_id=payload.snapshot_id,
                warehouse_scope=payload.warehouse_scope,
                category_id=payload.category_id,
                sku_ids=payload.sku_ids,
            ),
        )

    @router.post("/api/v1/diagnosis/l4", response_model=L4DiagnosisResponse)
    def diagnose_l4(payload: L4Request) -> L4DiagnosisResponse:
        """执行 L4 跨仓调拨诊断。"""
        trace_recorder.bind(payload.trace_id)
        return _trace_tool(
            "diagnose_l4",
            payload.model_dump(mode="json"),
            lambda: diagnosis_service.diagnose_l4(
                snapshot_id=payload.snapshot_id,
                warehouse_scope=payload.warehouse_scope,
                sku_ids=payload.sku_ids,
            ),
        )

    @router.post("/api/v1/diagnosis/l5", response_model=L5DiagnosisResponse)
    def diagnose_l5(payload: L5Request) -> L5DiagnosisResponse:
        """执行 L5 批次级效期和 FEFO 诊断。"""
        trace_recorder.bind(payload.trace_id)
        return _trace_tool(
            "diagnose_l5",
            payload.model_dump(mode="json"),
            lambda: diagnosis_service.diagnose_l5(
                snapshot_id=payload.snapshot_id,
                sku_ids=payload.sku_ids,
                warehouse_ids=payload.warehouse_ids,
            ),
        )

    @router.post("/api/v1/simulation/run", response_model=SimulationResponse)
    def run_simulation(payload: SimulationRequest) -> SimulationResponse:
        """执行 what-if 模拟并返回方案比较。"""
        trace_recorder.bind(payload.trace_id)
        return _trace_tool(
            "run_simulation",
            payload.model_dump(mode="json"),
            lambda: diagnosis_service.run_simulation(
                scenario_type=payload.scenario_type,
                snapshot_id=payload.snapshot_id,
                assumptions=payload.assumptions,
                sku_ids=payload.sku_ids,
            ),
        )

    return router


def _trace_tool(name: str, input_payload: dict, callback: Callable[[], T]) -> T:
    """记录诊断工具输入输出，不改变原有异常契约。"""
    started_at = perf_counter()
    try:
        result = callback()
        output = result.model_dump(mode="json") if isinstance(result, BaseModel) else result
        trace_recorder.record(
            source=TraceEventSource.TOOL,
            stage=TraceStage.TOOL,
            event_type="TOOL_COMPLETED",
            name=name,
            input=input_payload,
            output=output if isinstance(output, dict) else {"result": output},
            duration_ms=int((perf_counter() - started_at) * 1000),
        )
        return result
    except Exception as exc:
        trace_recorder.record(
            source=TraceEventSource.TOOL,
            stage=TraceStage.TOOL,
            event_type="TOOL_FAILED",
            name=name,
            status=TraceEventStatus.ERROR,
            input=input_payload,
            error={"type": type(exc).__name__, "message": str(exc)},
            duration_ms=int((perf_counter() - started_at) * 1000),
        )
        raise
