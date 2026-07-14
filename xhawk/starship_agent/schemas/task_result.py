from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

AgentTaskStatus = Literal["OK", "PARTIAL", "NEEDS_CLARIFICATION", "FAILED", "SKIPPED"]


class AgentEvidence(BaseModel):
    """下游 Agent 返回给星航者的证据项。

    星航者只聚合证据，不重新计算专业指标；因此证据需要保留来源和声明，
    便于 Aggregator 生成可审计的 Reason Card。
    """

    source: str
    claim: str
    refs: list[str] = Field(default_factory=list)
    data: dict[str, Any] = Field(default_factory=dict)


class HandoffRequest(BaseModel):
    """下游 Agent 请求星航者转交给另一个专业 Agent。"""

    target_agent: str
    reason: str
    required_inputs: list[str] = Field(default_factory=list)


class AgentTaskResult(BaseModel):
    """下游 Agent 返回给星航者的统一任务结果。

    企业级编排中，星航者不消费下游 Agent 的散文回答，而是消费这个结构化结果。
    Aggregator 基于 `summary`、`evidence`、`missing_evidence`、`handoff_requests`
    做证据聚合、冲突消解和下一步判断。
    """

    task_id: str
    agent_id: str
    agent_name: str
    status: AgentTaskStatus
    summary: str
    result: dict[str, Any] = Field(default_factory=dict)
    evidence: list[AgentEvidence] = Field(default_factory=list)
    missing_evidence: list[str] = Field(default_factory=list)
    risk_events: list[dict[str, Any]] = Field(default_factory=list)
    action_recommendations: list[dict[str, Any]] = Field(default_factory=list)
    handoff_requests: list[HandoffRequest] = Field(default_factory=list)
    next_steps: list[str] = Field(default_factory=list)
