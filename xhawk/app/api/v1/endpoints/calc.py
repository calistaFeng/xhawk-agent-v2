from __future__ import annotations

from collections.abc import Callable

from fastapi import APIRouter, HTTPException

from ....schemas import (
    CalcFefoComplianceRequest,
    CalcInventoryAmountRequest,
    CalcResponse,
    CalcSellThroughProbabilityRequest,
    CalcTransferNetBenefitRequest,
    CalcTurnoverRequest,
)
from ....services import CalcService


def create_router(calc_service: CalcService) -> APIRouter:
    """创建计算工具路由，供 Dify tool 节点调用。"""
    router = APIRouter()

    @router.post("/api/v1/calc/inventory_amount", response_model=CalcResponse)
    def inventory_amount(payload: CalcInventoryAmountRequest) -> CalcResponse:
        """计算库存金额。"""
        return _handle(lambda: calc_service.inventory_amount(payload))

    @router.post("/api/v1/calc/transfer_net_benefit", response_model=CalcResponse)
    def transfer_net_benefit(payload: CalcTransferNetBenefitRequest) -> CalcResponse:
        """计算调拨净收益。"""
        return _handle(lambda: calc_service.transfer_net_benefit(payload))

    @router.post("/api/v1/calc/fefo_compliance", response_model=CalcResponse)
    def fefo_compliance(payload: CalcFefoComplianceRequest) -> CalcResponse:
        """计算批次 FEFO 合规性。"""
        return _handle(lambda: calc_service.fefo_compliance(payload))

    @router.post("/api/v1/calc/turnover", response_model=CalcResponse)
    def turnover(payload: CalcTurnoverRequest) -> CalcResponse:
        """计算 SKU 周转天数。"""
        return _handle(lambda: calc_service.turnover(payload))

    @router.post("/api/v1/calc/sell_through_probability", response_model=CalcResponse)
    def sell_through_probability(payload: CalcSellThroughProbabilityRequest) -> CalcResponse:
        """计算批次售罄概率。"""
        return _handle(lambda: calc_service.sell_through_probability(payload))

    return router


def _handle(callback: Callable[[], CalcResponse]) -> CalcResponse:
    """把业务层 ValueError 转为工具调用更容易理解的 404。"""
    try:
        return callback()
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
