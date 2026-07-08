from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

IntentLevel = Literal["L1", "L2", "L3", "L4", "L5", "SIM", "ACTION", "EXPLAIN"]
TaskType = Literal["cognition", "decision", "execution", "mixed"]
Confidence = Literal["high", "medium", "low"]
AgentName = Literal["库存通", "远见者", "采购通", "补给通", "知行者"]
PrimaryIntent = Literal[
    "global_inventory_health",
    "category_inventory_risk",
    "sku_inventory_risk",
    "demand_forecast_explanation",
    "procurement_intervention",
    "replenishment_decision",
    "batch_fefo_check",
    "simulation_what_if",
    "action_submission",
    "ontology_or_rule_explanation",
]


class IntentRecognition(BaseModel):
    """S001 intent_recognition 输出。"""
    primary_intent: PrimaryIntent | None = None
    secondary_intents: list[PrimaryIntent] = Field(default_factory=list)
    intent_level: IntentLevel
    task_type: TaskType
    user_goal: str
    confidence: Confidence
    evidence: list[str] = Field(default_factory=list)
    missing_slots: list[str] = Field(default_factory=list)
    requires_clarification: bool = False
    clarification_question: str = ""
    requires_forecast: bool
    requires_action: bool


class ReactTraceStep(BaseModel):
    """规划型 ReAct 轨迹，用于审计星航者为什么这样拆解和路由。"""
    thought: str
    observation: str
    decision: str


class Subtask(BaseModel):
    """S002 goal_decomposition 中的子任务。"""
    task_id: str
    assigned_agent: AgentName
    objective: str
    required_tools: list[str] = Field(default_factory=list)
    routing_reason: str = ""
    depends_on: list[str] = Field(default_factory=list)
    expected_output: str


class TaskPlan(BaseModel):
    """S002 goal_decomposition 输出。"""

    goal: str
    planning_rationale: str
    react_trace: list[ReactTraceStep] = Field(default_factory=list)
    subtasks: list[Subtask]
    execution_gate: str


class PlanningOutput(BaseModel):
    """Planning LLM 完整输出。

    星航者 Planning LLM 在 Dify 中执行 intent_recognition 和 goal_decomposition。
    FastAPI 只校验该输出结构，不替 LLM 做规划。
    """

    intent: IntentRecognition
    task_plan: TaskPlan
