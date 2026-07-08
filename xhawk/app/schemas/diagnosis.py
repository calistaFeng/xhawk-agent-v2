from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

from .common import ActionRecommendation, DiagnosisStatus, EvidenceItem, RiskEvent, Severity, WarehouseScopeRequest


class L2Request(WarehouseScopeRequest):
    """L2 品类下钻请求。"""

    category_id: str


class L3Request(WarehouseScopeRequest):
    """L3 SKU 诊断请求，可按品类或指定 SKU 收窄范围。"""

    category_id: str | None = None
    sku_ids: list[str] = Field(default_factory=list)
    scan_mode: Literal["inherited", "full", "focused"] = "focused"

    @field_validator("sku_ids", mode="before")
    @classmethod
    def _none_skus_to_empty_list(cls, value: Any) -> Any:
        return [] if value is None else value


class L4Request(WarehouseScopeRequest):
    """L4 仓间调拨诊断请求。"""

    risk_event_ids: list[str] = Field(default_factory=list)
    sku_ids: list[str] = Field(default_factory=list)

    @field_validator("risk_event_ids", "sku_ids", mode="before")
    @classmethod
    def _none_l4_lists_to_empty_list(cls, value: Any) -> Any:
        return [] if value is None else value


class L5Request(WarehouseScopeRequest):
    """L5 批次纠正诊断请求。"""

    action_ids: list[str] = Field(default_factory=list)
    sku_ids: list[str] = Field(default_factory=list)
    warehouse_ids: list[str] = Field(default_factory=list)

    @field_validator("action_ids", "sku_ids", "warehouse_ids", mode="before")
    @classmethod
    def _none_l5_lists_to_empty_list(cls, value: Any) -> Any:
        return [] if value is None else value


class SimulationRequest(WarehouseScopeRequest):
    """what-if 模拟请求，用于比较不同行动方案的收益和风险。"""
    scenario_type: Literal[
        "no_action",
        "transfer",
        "promotion",
        "stop_po",
        "parameter_adjustment",
        "combined",
    ]
    assumptions: dict[str, Any] = Field(default_factory=dict)
    sku_ids: list[str] = Field(default_factory=list)

    @field_validator("assumptions", mode="before")
    @classmethod
    def _none_assumptions_to_empty_dict(cls, value: Any) -> Any:
        return {} if value is None else value

    @field_validator("sku_ids", mode="before")
    @classmethod
    def _none_simulation_skus_to_empty_list(cls, value: Any) -> Any:
        return [] if value is None else value


class CategorySummary(BaseModel):
    """品类层诊断摘要，承载 L1 概览和 L2 下钻结果。"""
    category_id: str
    category_name: str
    status: DiagnosisStatus
    severity: Severity
    dii: float
    actual_turnover_days: float
    target_turnover_days: float
    overstock_amount: float
    inventory_value: float
    core_sku_shortage_rate: float
    longtail_backlog_value: float
    top_risk_skus: list[dict[str, Any]] = Field(default_factory=list)
    evidence: list[EvidenceItem] = Field(default_factory=list)
    next_step: str = "DRILL_TO_L3"


class L1DiagnosisResponse(BaseModel):
    """L1 全局诊断响应。"""
    diagnosis_id: str
    snapshot_id: str
    status: DiagnosisStatus
    severity: Severity
    tags: list[str]
    summary: str
    total_inventory_value: float
    corrected_max_value: float
    global_dii: float
    top_categories: list[CategorySummary]
    risk_events: list[RiskEvent]
    action_recommendations: list[ActionRecommendation]
    next_steps: list[str]


class L2DiagnosisResponse(BaseModel):
    """L2 品类诊断响应。"""
    diagnosis_id: str
    snapshot_id: str
    category: CategorySummary
    drill_down_skus: list[dict[str, Any]]
    risk_events: list[RiskEvent]
    action_recommendations: list[ActionRecommendation]
    next_steps: list[str]


class L3DiagnosisResponse(BaseModel):
    """L3 SKU 诊断响应。"""
    diagnosis_id: str
    snapshot_id: str
    risk_events: list[RiskEvent]
    action_recommendations: list[ActionRecommendation]
    investigations: list[dict[str, Any]]
    next_steps: list[str]


class TransferPlan(BaseModel):
    """L4 调拨计划，描述源仓、目标仓、数量和经济性检查。"""
    plan_id: str
    sku_id: str
    sku_name: str
    from_warehouse_id: str
    to_warehouse_id: str
    quantity: float
    net_benefit: float
    hours_to_complete: float
    checks: list[str] = Field(default_factory=list)
    need_l5_check: bool = False


class L4DiagnosisResponse(BaseModel):
    """L4 仓间调拨诊断响应。"""
    diagnosis_id: str
    snapshot_id: str
    transfer_plans: list[TransferPlan]
    risk_events: list[RiskEvent]
    action_recommendations: list[ActionRecommendation]
    next_steps: list[str]


class BatchCorrection(BaseModel):
    """L5 批次纠正建议。"""
    correction_id: str
    sku_id: str
    warehouse_id: str
    batch_id: str
    action: Literal["TRANSFER_WHITELIST", "PROMOTION", "WRITE_OFF_RISK", "FEFO_WARNING"]
    remaining_days: int
    sell_through_probability: float
    expected_loss_qty: float
    recommendation: str


class L5DiagnosisResponse(BaseModel):
    """L5 批次诊断响应。"""
    diagnosis_id: str
    snapshot_id: str
    corrections: list[BatchCorrection]
    action_recommendations: list[ActionRecommendation]
    next_steps: list[str]


class SimulationResponse(BaseModel):
    """what-if 模拟响应。"""
    simulation_id: str
    snapshot_id: str
    scenario_type: str
    recommendation: str
    comparison_table: list[dict[str, Any]]
    result_json: dict[str, Any]
    write_back_target: str = "ds_simulation_run"
    status: str = "DRAFT"
