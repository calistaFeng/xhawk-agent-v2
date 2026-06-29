"""TODO:Pydantic 模型 : API 层的 Pydantic schemas
这些枚举用于在诊断响应中标识风险事件的严重性、
诊断状态、推荐的操作类型，
帮助用户理解诊断结果并采取相应的措施。"""

from __future__ import annotations

from enum import Enum
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator


# todo 1. 定义诊断结果的严重性等级，包括 P0、P1、P2 和 P3。
class Severity(Enum):
    P0 = "P0"
    P1 = "P1"
    P2 = "P2"
    P3 = "P3"


# todo 2. 定义诊断结果的状态，包括健康、过剩、结构性不平衡、易腐风险和短缺风险。
class DiagnosisStatus(Enum):
    HEALTHY = "Healthy"
    OVERSTOCK = "Overstock"
    STRUCTURAL_IMBALANCE = "StructuralImbalance"
    PERISHABILITY_RISK = "PerishabilityRisk"
    SHORTAGE_RISK = "ShortageRisk"


# todo 3. 定义可能的操作类型，包括转移、停止采购订单、减少采购订单、促销任务、转移纠正和参数调整。
class ActionType(str, Enum):
    TRANSFER = "ACT_TRANSFER"
    STOP_PO = "ACT_STOP_PO"
    REDUCE_PO = "ACT_REDUCE_PO"
    PROMO_TASK = "ACT_PROMO_TASK"
    TRANSFER_CORRECT = "ACT_TRANSFER_CORRECT"
    PARAMETER_ADJUST = "ACT_PARAMETER_ADJUST"


# TODO 这些 Pydantic 模型用于定义诊断请求和响应的数据结构，确保数据的验证和序列化。
# todo 1. WarehouseScopeRequest 模型用于定义仓库范围请求，包括快照 ID 和仓库范围列表。
class WarehouseScopeRequest(BaseModel):
    snapshot_id: str | None = None
    warehouse_scope: list[str] = Field(default_factory=list)

    @field_validator("warehouse_scope", mode="before")
    @classmethod
    def _none_scope_to_empty_list(cls, value: Any) -> Any:
        return [] if value is None else value


# todo 2. L2Request 模型继承自 WarehouseScopeRequest，
# 并添加了 category_id 字段，用于指定品类 ID。
class L2Request(WarehouseScopeRequest):
    category_id: str


# todo 3. L3Request 模型继承自 WarehouseScopeRequest，
# 并添加了 category_id、sku_ids 和 scan_mode 字段，用于指定品类 ID、SKU 列表和扫描模式。
class L3Request(WarehouseScopeRequest):
    category_id: str | None = None
    sku_ids: list[str] = Field(default_factory=list)
    scan_mode: Literal["inherited", "full", "focused"] = "focused"

    @field_validator("sku_ids", mode="before")
    @classmethod
    def _none_skus_to_empty_list(cls, value: Any) -> Any:
        return [] if value is None else value


# todo 4. L4Request 模型继承自 WarehouseScopeRequest，
# 并添加了 risk_event_ids 和 sku_ids 字段，用于指定风险事件 ID 列表和 SKU 列表。"""
class L4Request(WarehouseScopeRequest):
    risk_event_ids: list[str] = Field(default_factory=list)
    sku_ids: list[str] = Field(default_factory=list)

    @field_validator("risk_event_ids", "sku_ids", mode="before")
    @classmethod
    def _none_l4_lists_to_empty_list(cls, value: Any) -> Any:
        return [] if value is None else value


# todo 5. L5Request 模型继承自 WarehouseScopeRequest，
# 并添加了 action_ids、sku_ids 和 warehouse_ids 字段，用于指定操作 ID 列表、SKU 列表和仓库 ID 列表。
class L5Request(WarehouseScopeRequest):
    action_ids: list[str] = Field(default_factory=list)
    sku_ids: list[str] = Field(default_factory=list)
    warehouse_ids: list[str] = Field(default_factory=list)

    @field_validator("action_ids", "sku_ids", "warehouse_ids", mode="before")
    @classmethod
    def _none_l5_lists_to_empty_list(cls, value: Any) -> Any:
        return [] if value is None else value


# todo 6. SimulationRequest 模型继承自 WarehouseScopeRequest，
# 并添加了 scenario_type、assumptions 和 sku_ids 字段，用于指定模拟场景类型、假设条件和 SKU 列表。
class SimulationRequest(WarehouseScopeRequest):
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


# todo 7. SubmitActionRequest 模型用于定义提交操作请求，包括操作 ID 列表、操作详情列表、审批人和备注。
class SubmitActionRequest(BaseModel):
    action_ids: list[str] = Field(default_factory=list)
    actions: list[dict[str, Any]] = Field(default_factory=list)
    approver: str | None = None
    note: str | None = None

    @field_validator("action_ids", "actions", mode="before")
    @classmethod
    def _none_submit_lists_to_empty_list(cls, value: Any) -> Any:
        return [] if value is None else value


# todo 8. EvidenceItem 模型用于定义证据项，
# 包括指标名称、指标值和解释说明。
class EvidenceItem(BaseModel):
    metric: str
    value: Any
    explanation: str


# todo 9. RiskEvent 模型，用于定义风险事件，
# 包括风险事件 ID、严重性、风险类型、目标类型、目标 ID、标题、证据列表、建议的下一步操作和是否需要回写。
class RiskEvent(BaseModel):
    risk_event_id: str
    severity: Severity
    risk_type: str
    target_type: Literal["GLOBAL", "CATEGORY", "SKU", "WAREHOUSE", "BATCH"]
    target_id: str
    title: str
    evidence: list[EvidenceItem] = Field(default_factory=list)
    suggested_next_step: str
    write_back_required: bool = True


# todo 10. ActionRecommendation 模型用于定义操作建议，
# 包括操作 ID、操作类型、严重性、标题、目标信息、预期影响、是否需要人工审批、来源风险事件 ID 和状态。
class ActionRecommendation(BaseModel):
    action_id: str
    action_type: ActionType
    severity: Severity
    title: str
    target: dict[str, Any]
    expected_impact: dict[str, Any]
    requires_human_approval: bool = True
    source_risk_event_id: str | None = None
    status: str = "GENERATED"


# todo 11. CategorySummary 模型用于定义品类摘要，
# 包括品类 ID、品类名称、诊断状态、严重性、DII、实际周转天数、目标周转天数、过剩金额、库存价值、核心 SKU 缺货率、长尾积压价值、前风险 SKU 列表
class CategorySummary(BaseModel):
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


# todo 12. L1DiagnosisResponse 模型用于定义 L1 诊断响应，
# 包括诊断 ID、快照 ID、诊断状态、严重性、标签、摘要、总库存价值、纠正后的最大价值、全局 DII、前风险品类列表、风险事件列表、操作建议列表和下一步操作指引。
class L1DiagnosisResponse(BaseModel):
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


# todo 13. L2DiagnosisResponse 模型用于定义 L2 诊断响应，
# 包括诊断 ID、快照 ID、品类摘要、下钻 SKU列表、风险事件列表、操作建议列表和下一步操作指引。
class L2DiagnosisResponse(BaseModel):
    diagnosis_id: str
    snapshot_id: str
    category: CategorySummary
    drill_down_skus: list[dict[str, Any]]
    risk_events: list[RiskEvent]
    action_recommendations: list[ActionRecommendation]
    next_steps: list[str]


# todo 14. L3DiagnosisResponse 模型用于定义 L3 诊断响应，
# 包括诊断 ID、快照 ID、风险事件列表、操作建议列表、调查列表和下一步操作指引。
class L3DiagnosisResponse(BaseModel):
    diagnosis_id: str
    snapshot_id: str
    risk_events: list[RiskEvent]
    action_recommendations: list[ActionRecommendation]
    investigations: list[dict[str, Any]]
    next_steps: list[str]


# todo 15. TransferPlan 模型用于定义转移计划，
# 包括计划 ID、SKU ID、SKU 名称、源仓库 ID、目标仓库 ID、数量、净收益、完成所需小时数、检查列表和是否需要 L5 检查。
class TransferPlan(BaseModel):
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


# todo 16. L4DiagnosisResponse 模型用于定义 L4 诊断响应，
# 包括诊断 ID、快照 ID、转移计划列表、风险事件列表、操作建议列表和下一步操作指引。
class L4DiagnosisResponse(BaseModel):
    diagnosis_id: str
    snapshot_id: str
    transfer_plans: list[TransferPlan]
    risk_events: list[RiskEvent]
    action_recommendations: list[ActionRecommendation]
    next_steps: list[str]


# todo 17. BatchCorrection 模型用于定义批次纠正，
# 包括纠正 ID、SKU ID、仓库 ID、批次 ID、操作类型、剩余天数、售罄概率、预期损失数量和建议。
class BatchCorrection(BaseModel):
    correction_id: str
    sku_id: str
    warehouse_id: str
    batch_id: str
    action: Literal["TRANSFER_WHITELIST", "PROMOTION", "WRITE_OFF_RISK", "FEFO_WARNING"]
    remaining_days: int
    sell_through_probability: float
    expected_loss_qty: float
    recommendation: str


# todo 18. L5DiagnosisResponse 模型用于定义 L5 诊断响应，
# 包括诊断 ID、快照 ID、批次纠正列表、操作建议列表和下一步操作指引。
class L5DiagnosisResponse(BaseModel):
    diagnosis_id: str
    snapshot_id: str
    corrections: list[BatchCorrection]
    action_recommendations: list[ActionRecommendation]
    next_steps: list[str]


# todo 19. SimulationResponse 模型用于定义模拟响应，
# 包括模拟 ID、快照 ID、场景类型、推荐操作、比较表、结果 JSON、回写目标和状态。
class SimulationResponse(BaseModel):
    simulation_id: str
    snapshot_id: str
    scenario_type: str
    recommendation: str
    comparison_table: list[dict[str, Any]]
    result_json: dict[str, Any]
    write_back_target: str = "ds_simulation_run"
    status: str = "DRAFT"


# todo 20. SubmitActionResponse 模型用于定义提交操作响应，
# 包括提交的操作数量、操作回执列表和下一步操作指引。
class SubmitActionResponse(BaseModel):
    submitted_count: int
    action_receipts: list[dict[str, Any]]
    next_step: str
