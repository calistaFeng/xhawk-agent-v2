from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

from app.schemas import (
    ActionRecommendation,
    L1DiagnosisResponse,
    L2DiagnosisResponse,
    L3DiagnosisResponse,
    ReportScope,
    RiskEvent,
)

"""
诊断深度、诊断级别、诊断策略、诊断目标类型、诊断执行策略等枚举类型定义。"""
DiagnosisDepth = Literal["auto", "l1", "l2", "l3", "full"]
DiagnosisLevel = Literal["L1", "L2", "L3"]
DiagnosisStrategy = Literal["l1_only", "l2_direct", "l3_direct", "progressive_drilldown", "full_diagnosis"]
DiagnosisTargetType = Literal["GLOBAL", "CATEGORY", "SKU", "SKU_WAREHOUSE"]
DiagnosisExecutionPolicy = Literal["required", "optional_context", "downstream_generated"]


class InventoryDiagnosisReport(BaseModel):
    """库存通内部 L1-L3 诊断报告骨架。
    当前对外主契约是 `InventoryAnalysisReport`；本模型仅用于通用分析执行器触发
    L1-L3 下钻后承载内部诊断技能结果。
    """

    report_id: str
    snapshot_id: str
    scope: ReportScope
    diagnosis_level: Literal["L1", "L2", "L3"]
    status: str
    severity: str
    total_inventory_value: float
    global_dii: float | None = None
    top_categories: list[dict] = Field(default_factory=list)
    risk_events: list[RiskEvent] = Field(default_factory=list)
    action_recommendations: list[ActionRecommendation] = Field(default_factory=list)
    drill_down_targets: dict = Field(default_factory=dict)


class InventoryDiagnosisTask(BaseModel):
    """星航者交给库存通的诊断任务信封。
    这里不接收任意查询语句，只接收经过星航者意图识别后的白名单字段；
    后续诊断事实仍统一从 NebulaGraph repository 和图谱规则中心读取。
    """

    task_id: str
    user_query: str = ""
    intent: str = "inventory_diagnosis"
    diagnosis_depth: DiagnosisDepth = "auto"
    category_ids: list[str] = Field(default_factory=list)
    sku_ids: list[str] = Field(default_factory=list)
    warehouse_ids: list[str] = Field(default_factory=list)
    time_horizon_days: int = 14
    constraints: dict[str, Any] = Field(default_factory=dict)


class DiagnosisPlanNode(BaseModel):
    """库存通 DAG 中的单个诊断节点。"""

    node_id: str
    level: DiagnosisLevel
    target_type: DiagnosisTargetType
    target_ids: list[str] = Field(default_factory=list)
    depends_on: list[str] = Field(default_factory=list)
    execution_policy: DiagnosisExecutionPolicy = "required"


class DiagnosisPlanEdge(BaseModel):
    """诊断节点之间的依赖边。"""

    source: str
    target: str
    reason: str


class DiagnosisPlan(BaseModel):
    """库存通根据任务生成的 L1-L3 诊断 DAG。"""

    plan_id: str
    task_id: str
    strategy: DiagnosisStrategy
    nodes: list[DiagnosisPlanNode]
    edges: list[DiagnosisPlanEdge] = Field(default_factory=list)
    parallel_groups: list[list[str]] = Field(default_factory=list)
    reason: str


class DiagnosisRunResult(BaseModel):
    """库存通 DAG 执行结果。

    `l2_results` 和 `l3_results` 保留完整多节点结果，`report` 是给星航者和前端消费的
    统一报告信封。
    """

    task_id: str
    plan: DiagnosisPlan
    l1: L1DiagnosisResponse | None = None
    l2_results: dict[str, L2DiagnosisResponse] = Field(default_factory=dict)
    l3_results: dict[str, L3DiagnosisResponse] = Field(default_factory=dict)
    report: InventoryDiagnosisReport
    warnings: list[str] = Field(default_factory=list)
    missing_evidence: list[str] = Field(default_factory=list)
