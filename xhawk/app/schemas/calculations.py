from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class CalcInventoryAmountRequest(BaseModel):
    """库存金额计算请求。"""
    sku_id: str
    warehouse_id: str | None = None
    qty: float | None = None
    unit_cost: float | None = None


class CalcTransferNetBenefitRequest(BaseModel):
    """调拨净收益计算请求。"""
    sku_id: str
    quantity: float
    from_warehouse_id: str | None = None
    to_warehouse_id: str | None = None


class CalcFefoComplianceRequest(BaseModel):
    """FEFO 合规性计算请求。"""

    batch_id: str | None = None
    sku_id: str | None = None
    warehouse_id: str | None = None


class CalcTurnoverRequest(BaseModel):
    """周转天数计算请求。"""

    sku_id: str
    warehouse_id: str | None = None
    qty: float | None = None
    daily_sales_qty: float | None = None


class CalcSellThroughProbabilityRequest(BaseModel):
    """批次售罄概率计算请求。"""

    batch_id: str | None = None
    sku_id: str | None = None
    warehouse_id: str | None = None
    qty: float | None = None
    remaining_days: int | None = None


class CalcNearExpiryAmountRequest(BaseModel):
    """近效期金额计算请求。"""

    category_id: str | None = None
    warehouse_id: str | None = None


class CalcDeadStockAmountRequest(BaseModel):
    """呆滞库存金额计算请求。"""

    category_id: str | None = None
    warehouse_id: str | None = None


class CalcAbcBreakdownRequest(BaseModel):
    """ABC 分类占比计算请求。"""

    category_id: str | None = None


class CalcResponse(BaseModel):
    """统一计算响应，包含结果、用到的规则和证据说明。"""
    calculation: str
    inputs: dict[str, Any]
    result: dict[str, Any]
    rule_keys: list[str] = Field(default_factory=list)
    rule_values: dict[str, Any] = Field(default_factory=dict)
    evidence: list[dict[str, Any]] = Field(default_factory=list)
