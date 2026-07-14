from __future__ import annotations

from enum import Enum, StrEnum
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator


class Severity(Enum):
    """诊断风险等级，P0 表示最高优先级。"""
    P0 = "P0"
    P1 = "P1"
    P2 = "P2"
    P3 = "P3"


class DiagnosisStatus(Enum):
    """诊断状态，用于统一 API 返回和 Dify 节点分支判断。"""
    HEALTHY = "Healthy"
    OVERSTOCK = "Overstock"
    STRUCTURAL_IMBALANCE = "StructuralImbalance"
    PERISHABILITY_RISK = "PerishabilityRisk"
    SHORTAGE_RISK = "ShortageRisk"


class ActionType(StrEnum):
    """动作中心可识别的推荐动作类型。"""
    TRANSFER = "ACT_TRANSFER"
    STOP_PO = "ACT_STOP_PO"
    REDUCE_PO = "ACT_REDUCE_PO"
    PROMO_TASK = "ACT_PROMO_TASK"
    TRANSFER_CORRECT = "ACT_TRANSFER_CORRECT"
    PARAMETER_ADJUST = "ACT_PARAMETER_ADJUST"


class ReportScope(BaseModel):
    """跨 Agent 报告共用的诊断范围描述。
    库存通 `InventoryDiagnosisReport`、远见者 `DemandForecastReport`、
    汇聚 `CognitionReport` 三层报告都复用这个范围结构，放在 common.py
    避免未来 forecast_agent / cognition_agent 包之间产生交叉依赖。
    """
    category_id: str | None = None
    warehouse_scope: list[str] = Field(default_factory=list)
    sku_ids: list[str] = Field(default_factory=list)
    horizon_days: int = 0


class WarehouseScopeRequest(BaseModel):
    """所有诊断类请求的公共范围参数。"""
    trace_id: str | None = None
    snapshot_id: str | None = None
    warehouse_scope: list[str] = Field(default_factory=list)

    @field_validator("warehouse_scope", mode="before")
    @classmethod
    def _none_scope_to_empty_list(cls, value: Any) -> Any:
        return [] if value is None else value


class EvidenceItem(BaseModel):
    """诊断证据项，解释结论背后的关键指标和值。"""
    metric: str
    value: Any
    explanation: str


class RiskEvent(BaseModel):
    """诊断服务识别出的风险事件。"""
    risk_event_id: str
    severity: Severity
    risk_type: str
    target_type: Literal["GLOBAL", "CATEGORY", "SKU", "SKU_WAREHOUSE", "WAREHOUSE", "BATCH"]
    target_id: str
    title: str
    evidence: list[EvidenceItem] = Field(default_factory=list)
    suggested_next_step: str
    write_back_required: bool = True


class ActionRecommendation(BaseModel):
    """诊断服务生成的动作建议，供动作中心审批或回写。"""
    action_id: str
    action_type: ActionType
    severity: Severity
    title: str
    target: dict[str, Any]
    expected_impact: dict[str, Any]
    requires_human_approval: bool = True
    source_risk_event_id: str | None = None
    status: str = "GENERATED"
