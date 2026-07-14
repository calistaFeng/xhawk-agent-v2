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
    near_expiry_amount: float
    dead_stock_amount: float
    abc_breakdown: dict[str, float] = Field(default_factory=dict)
    top_risk_skus: list[dict[str, Any]] = Field(default_factory=list)
    evidence: list[EvidenceItem] = Field(default_factory=list)
    next_step: str = "DRILL_TO_L3"


class L1KeyMetric(BaseModel):
    """L1 关键指标摘要，面向经营会总览和 Dify 直接引用。"""
    metric: str
    value: Any
    unit: str | None = None
    explanation: str


class L1AnomalyClassification(BaseModel):
    """L1 异常分类结果，回答“异常属于哪一类”。"""
    primary_status: DiagnosisStatus
    severity: Severity
    anomaly_types: list[str] = Field(default_factory=list)
    reason_codes: list[str] = Field(default_factory=list)


class L1PriorityCategory(BaseModel):
    """L1 优先关注品类，不默认展开到 SKU 层。"""
    rank: int
    category_id: str
    category_name: str
    status: DiagnosisStatus
    severity: Severity
    priority_score: float
    priority_reason: str
    overstock_amount: float
    dii: float
    next_step: str = "DRILL_TO_L2"


class L1TrendSummary(BaseModel):
    """L1 趋势判断；证据不足时必须显式返回 UNKNOWN 和缺失证据。"""
    trend_status: Literal["RISING_RISK", "FALLING_RISK", "STABLE", "UNKNOWN"]
    direction: Literal["UP", "DOWN", "FLAT", "UNKNOWN"] = "UNKNOWN"
    basis: str
    missing_evidence: list[str] = Field(default_factory=list)


class L1EvidenceChainItem(BaseModel):
    """L1 证据链节点，连接结论、字段证据和推理结论。"""
    claim: str
    evidence_refs: list[str] = Field(default_factory=list)
    metrics: list[EvidenceItem] = Field(default_factory=list)
    conclusion: str


class L1DrillDownNavigation(BaseModel):
    """L1 下钻导航，给星航者或 Dify 画布明确下一层调用参数。"""
    next_level: Literal["L2", "L3", "L4", "L5", "SIM", "ACTION_CONFIRM"]
    target_type: str
    target_ids: list[str] = Field(default_factory=list)
    reason: str
    request_payload: dict[str, Any] = Field(default_factory=dict)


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
    key_metrics: list[L1KeyMetric]
    anomaly_classification: L1AnomalyClassification
    priority_categories: list[L1PriorityCategory]
    trend_summary: L1TrendSummary
    evidence_chain: list[L1EvidenceChainItem]
    drill_down_navigation: list[L1DrillDownNavigation]


class L2StructureBreakdown(BaseModel):
    """L2 品类内部结构拆解。"""
    total_sku_count: int
    core_sku_count: int
    longtail_sku_count: int
    short_life_sku_count: int
    total_inventory_value: float
    core_inventory_value: float
    longtail_inventory_value: float
    longtail_overstock_value: float
    near_expiry_amount: float
    dead_stock_amount: float
    open_po_qty: float
    abc_breakdown: dict[str, float] = Field(default_factory=dict)


class L2RootCauseItem(BaseModel):
    """L2 根因候选，带证据和置信度。"""
    cause_type: str
    severity: Severity
    confidence: float
    description: str
    evidence: list[EvidenceItem] = Field(default_factory=list)
    recommended_next_step: str


class L2SkuStructureItem(BaseModel):
    """L2 品类内部 SKU 结构行。"""
    sku_id: str
    sku_name: str
    warehouse_count: int
    role: Literal["CORE", "LONGTAIL", "NORMAL"]
    lifecycle: str
    abc_class: str
    inventory_value: float
    overstock_value: float
    shortage_qty: float
    dii: float
    root_cause_tags: list[str] = Field(default_factory=list)


class L2PerishableDeteriorationItem(BaseModel):
    """L2 短保品类恶化线索。"""
    sku_id: str
    sku_name: str
    near_expiry_qty: float
    near_expiry_value: float
    min_remaining_days: int | None
    deterioration_speed: Literal["FAST", "MEDIUM", "SLOW", "UNKNOWN"]
    evidence: list[EvidenceItem] = Field(default_factory=list)


class L2RoleLifecycleMismatchItem(BaseModel):
    """L2 品类角色与生命周期参数错配。"""
    sku_id: str
    sku_name: str
    mismatch_type: str
    role: str
    lifecycle: str
    target_turnover_days: float
    actual_turnover_days: float
    explanation: str


class L2DiagnosisResponse(BaseModel):
    """L2 品类根因诊断响应。"""
    diagnosis_id: str
    snapshot_id: str
    category_id: str
    category_name: str
    status: DiagnosisStatus
    severity: Severity
    summary: str
    structure_breakdown: L2StructureBreakdown
    root_cause_analysis: list[L2RootCauseItem]
    core_sku_analysis: list[L2SkuStructureItem]
    longtail_capital_analysis: list[L2SkuStructureItem]
    perishable_deterioration: list[L2PerishableDeteriorationItem]
    role_lifecycle_mismatch: list[L2RoleLifecycleMismatchItem]
    evidence_chain: list[L1EvidenceChainItem]
    drill_down_targets: list[dict[str, Any]]
    risk_events: list[RiskEvent]
    action_recommendations: list[ActionRecommendation]
    next_steps: list[str]
    missing_evidence: list[str] = Field(default_factory=list)


class L3AtomicMetrics(BaseModel):
    """L3 SKU×仓原子指标。"""
    qty: float
    daily_sales_qty: float
    inventory_value: float
    target_days: float
    turnover_days: float
    dii: float
    overstock_qty: float
    overstock_value: float
    overstock_rate: float
    shortage_qty: float
    digest_days: float
    in_transit_po_qty: float
    near_expiry_qty: float
    forecast_qty: float | None = None
    sales_signal_qty: float | None = None


class L3RootCauseTraceItem(BaseModel):
    """L3 跨事实表根因追溯节点。"""
    source_table: str
    signal_type: str
    evidence: list[EvidenceItem] = Field(default_factory=list)
    conclusion: str


class L3SkuWarehouseRisk(BaseModel):
    """L3 SKU×仓风险实例。"""
    risk_instance_id: str
    sku_id: str
    sku_name: str
    warehouse_id: str
    category_id: str
    severity: Severity
    risk_type: str
    root_cause: str
    atomic_metrics: L3AtomicMetrics
    root_cause_trace: list[L3RootCauseTraceItem] = Field(default_factory=list)
    suggested_next_step: str


class L3DiagnosisResponse(BaseModel):
    """L3 企业级 SKU×仓风险识别响应。"""
    diagnosis_id: str
    snapshot_id: str
    scan_scope: dict[str, Any]
    sku_warehouse_risks: list[L3SkuWarehouseRisk]
    risk_events: list[RiskEvent]
    action_recommendations: list[ActionRecommendation]
    root_cause_trace: list[L3RootCauseTraceItem]
    next_steps: list[str]
    missing_evidence: list[str] = Field(default_factory=list)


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
