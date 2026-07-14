from __future__ import annotations

from collections.abc import Callable
from time import perf_counter

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from ....core.tracing import trace_recorder
from ....schemas import (
    CalcAbcBreakdownRequest,
    CalcDeadStockAmountRequest,
    CalcFefoComplianceRequest,
    CalcInventoryAmountRequest,
    CalcNearExpiryAmountRequest,
    CalcResponse,
    CalcSellThroughProbabilityRequest,
    CalcTransferNetBenefitRequest,
    CalcTurnoverRequest,
)
from ....schemas.tracing import TraceEventSource, TraceEventStatus, TraceStage
from ....services import CalcService


def create_router(calc_service: CalcService) -> APIRouter:
    """创建计算工具路由，供 Dify tool 节点调用。"""
    router = APIRouter()

    @router.post("/api/v1/calc/inventory_amount", response_model=CalcResponse)
    def inventory_amount(payload: CalcInventoryAmountRequest) -> CalcResponse:
        """计算库存金额。"""
        return _handle("calc_inventory_amount", payload, lambda: calc_service.inventory_amount(payload))

    @router.post("/api/v1/calc/transfer_net_benefit", response_model=CalcResponse)
    def transfer_net_benefit(payload: CalcTransferNetBenefitRequest) -> CalcResponse:
        """计算调拨净收益。"""
        return _handle("calc_transfer_net_benefit", payload, lambda: calc_service.transfer_net_benefit(payload))

    @router.post("/api/v1/calc/fefo_compliance", response_model=CalcResponse)
    def fefo_compliance(payload: CalcFefoComplianceRequest) -> CalcResponse:
        """计算批次 FEFO 合规性。"""
        return _handle("calc_fefo_compliance", payload, lambda: calc_service.fefo_compliance(payload))

    @router.post("/api/v1/calc/turnover", response_model=CalcResponse)
    def turnover(payload: CalcTurnoverRequest) -> CalcResponse:
        """计算 SKU 周转天数。"""
        return _handle("calc_turnover", payload, lambda: calc_service.turnover(payload))

    @router.post("/api/v1/calc/sell_through_probability", response_model=CalcResponse)
    def sell_through_probability(payload: CalcSellThroughProbabilityRequest) -> CalcResponse:
        """计算批次售罄概率。"""
        return _handle(
            "calc_sell_through_probability",
            payload,
            lambda: calc_service.sell_through_probability(payload),
        )

    @router.post("/api/v1/calc/near_expiry_amount", response_model=CalcResponse)
    def near_expiry_amount(payload: CalcNearExpiryAmountRequest) -> CalcResponse:
        """计算近效期批次库存金额。"""
        return _handle("calc_near_expiry_amount", payload, lambda: calc_service.near_expiry_amount(payload))

    @router.post("/api/v1/calc/dead_stock_amount", response_model=CalcResponse)
    def dead_stock_amount(payload: CalcDeadStockAmountRequest) -> CalcResponse:
        """计算呆滞库存金额。"""
        return _handle("calc_dead_stock_amount", payload, lambda: calc_service.dead_stock_amount(payload))

    @router.post("/api/v1/calc/abc_breakdown", response_model=CalcResponse)
    def abc_breakdown(payload: CalcAbcBreakdownRequest) -> CalcResponse:
        """计算 ABC 分类库存金额占比。"""
        return _handle("calc_abc_breakdown", payload, lambda: calc_service.abc_breakdown(payload))

    return router


def _handle(name: str, payload: BaseModel, callback: Callable[[], CalcResponse]) -> CalcResponse:
    """把业务层 ValueError 转为工具调用更容易理解的 404。"""
    started_at = perf_counter()
    try:
        result = callback()
        trace_recorder.record(
            source=TraceEventSource.TOOL,
            stage=TraceStage.TOOL,
            event_type="TOOL_COMPLETED",
            name=name,
            input=payload.model_dump(mode="json"),
            output=result.model_dump(mode="json"),
            duration_ms=int((perf_counter() - started_at) * 1000),
        )
        return result
    except ValueError as exc:
        trace_recorder.record(
            source=TraceEventSource.TOOL,
            stage=TraceStage.TOOL,
            event_type="TOOL_FAILED",
            name=name,
            status=TraceEventStatus.ERROR,
            input=payload.model_dump(mode="json"),
            error={"type": type(exc).__name__, "message": str(exc)},
            duration_ms=int((perf_counter() - started_at) * 1000),
        )
        raise HTTPException(status_code=404, detail=str(exc)) from exc
