from __future__ import annotations

from pydantic import BaseModel, Field


class Conflict(BaseModel):
    """S003 conflict_resolution 输出中的冲突项。"""

    agents: list[str]
    conflict: str
    resolution: str
    evidence_refs: list[str] = Field(default_factory=list)


class ConvergedFact(BaseModel):
    """S003 conflict_resolution 输出中的已收敛事实。"""

    fact: str
    source_agents: list[str]
    uncontested: bool


class ConflictResolution(BaseModel):
    """S003 conflict_resolution 输出。"""

    conflicts: list[Conflict] = Field(default_factory=list)
    converged_facts: list[ConvergedFact] = Field(default_factory=list)
    missing_evidence: list[str] = Field(default_factory=list)


class AlternativeStrategy(BaseModel):
    """S004 strategy_ranking 输出中的替代方案。"""

    strategy_id: str
    summary: str
    tradeoff: str


class EvidenceChainItem(BaseModel):
    """ReasonCard 证据链项。"""

    agent: str
    source: str
    claim: str


class OrchestratedReasonCard(BaseModel):
    """S004 strategy_ranking 输出中的 ReasonCard。"""

    title: str
    conclusion: str
    evidence_chain: list[EvidenceChainItem] = Field(default_factory=list)
    recommended_path: list[str] = Field(default_factory=list)
    final_next_step: str


class DecisionSynthesis(BaseModel):
    """S004 strategy_ranking 输出。"""

    recommended_strategy: str
    alternatives: list[AlternativeStrategy] = Field(default_factory=list)
    risk_tradeoffs: list[str] = Field(default_factory=list)
    reason_card: OrchestratedReasonCard
    handoff_to: str


class AggregationOutput(BaseModel):
    """Aggregator LLM 完整输出。

    星航者 Aggregator LLM 在 Dify 中执行 conflict_resolution 和 strategy_ranking。
    FastAPI 只校验该输出结构，不替 LLM 做收敛。
    """

    conflict_resolution: ConflictResolution
    decision_synthesis: DecisionSynthesis

