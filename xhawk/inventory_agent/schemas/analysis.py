"""库存通通用分析契约。

这些模型是库存通 Agent 节点的新主契约：
用户问题不再被硬塞进固定 L1/L2/L3
接口，而是先归一成分析任务、分析计划和分析报告。L1-L3 诊断只是其中一种可调用
的内部技能。
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

from .report import DiagnosisRunResult

InventoryAnalysisType = Literal[
    "auto",
    "diagnosis",
    "fact_query",
    "comparison",
    "distribution",
    "trend",
    "root_cause",
    "recommendation",
]
InventorySubjectType = Literal["GLOBAL", "CATEGORY", "SKU", "WAREHOUSE", "SKU_WAREHOUSE"]
InventoryAnalysisOperatorType = Literal[
    "semantic_resolve",
    "graph_fetch",
    "aggregate",
    "compare",
    "distribution",
    "trend",
    "diagnose",
    "report",
]


class TimeWindow(BaseModel):
    """分析时间范围。
    当前图谱主链路以最新快照为主；如果请求包含历史时间段但图谱缺少时序快照，
    Executor 必须把缺口写入 `missing_evidence`，不能编造趋势。
    """
    start_date: str | None = None
    end_date: str | None = None
    relative_days: int | None = None
    granularity: Literal["snapshot", "day", "week", "month"] = "snapshot"


class InventoryAnalysisSubject(BaseModel):
    """分析对象，例如品类、SKU、仓库或全局。"""
    subject_type: InventorySubjectType
    subject_id: str
    display_name: str = ""


class GraphDataRequirement(BaseModel):
    """分析计划需要从图谱读取的数据范围。"""
    requirement_id: str
    purpose: str
    start_tags: list[str] = Field(default_factory=list)
    traversals: list[str] = Field(default_factory=list)
    fields: list[str] = Field(default_factory=list)
    filters: dict[str, Any] = Field(default_factory=dict)


class AnalysisOperator(BaseModel):
    """分析计划中的通用算子。"""
    operator_id: str
    operator_type: InventoryAnalysisOperatorType
    description: str
    depends_on: list[str] = Field(default_factory=list)
    outputs: list[str] = Field(default_factory=list)


class InventoryAnalysisTask(BaseModel):
    """星航者交给库存通 Agent 的通用分析任务信封。"""
    task_id: str
    trace_id: str | None = None
    user_query: str
    task_type: InventoryAnalysisType = "auto"
    analysis_goal: str = ""
    subjects: list[InventoryAnalysisSubject] = Field(default_factory=list)
    metrics: list[str] = Field(default_factory=list)
    dimensions: list[str] = Field(default_factory=list)
    time_window: TimeWindow = Field(default_factory=TimeWindow)
    filters: dict[str, Any] = Field(default_factory=dict)
    need_diagnosis: bool | None = None
    constraints: dict[str, Any] = Field(default_factory=dict)


class InventoryAnalysisPlan(BaseModel):
    """库存通 Agent 生成的通用分析计划。"""
    plan_id: str
    task_id: str
    task_type: str
    analysis_goal: str
    subjects: list[InventoryAnalysisSubject] = Field(default_factory=list)
    metrics: list[str] = Field(default_factory=list)
    dimensions: list[str] = Field(default_factory=list)
    time_window: TimeWindow = Field(default_factory=TimeWindow)
    data_requirements: list[GraphDataRequirement] = Field(default_factory=list)
    operators: list[AnalysisOperator] = Field(default_factory=list)
    need_diagnosis: bool = False
    reason: str


class DiagnosisRecommendation(BaseModel):
    """分析报告给出的下钻诊断建议。"""
    should_diagnose: bool = False
    level: Literal["L1", "L2", "L3"] | None = None
    targets: list[InventoryAnalysisSubject] = Field(default_factory=list)
    reason: str = ""


class InventoryAnalysisReport(BaseModel):
    """库存通通用分析报告。"""
    report_id: str
    snapshot_id: str
    task_type: str
    title: str
    summary: str
    subjects: list[InventoryAnalysisSubject] = Field(default_factory=list)
    metrics: list[str] = Field(default_factory=list)
    dimensions: list[str] = Field(default_factory=list)
    rows: list[dict[str, Any]] = Field(default_factory=list)
    insights: list[str] = Field(default_factory=list)
    risk_ranking: list[dict[str, Any]] = Field(default_factory=list)
    diagnosis_recommendation: DiagnosisRecommendation = Field(default_factory=DiagnosisRecommendation)
    source_refs: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    missing_evidence: list[str] = Field(default_factory=list)


class InventoryAnalysisResult(BaseModel):
    """库存通通用分析执行结果。"""
    task_id: str
    plan: InventoryAnalysisPlan
    report: InventoryAnalysisReport
    diagnosis_result: DiagnosisRunResult | None = None
