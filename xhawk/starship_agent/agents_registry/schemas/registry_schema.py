from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, model_validator

AgentLayer = Literal["orchestration", "cognitive", "decision", "execution"]
AgentStatus = Literal["active", "handoff_only", "planned", "disabled"]


class HandoffRule(BaseModel):
    """Agent 之间的转交规则，用于提示星航者下一步应交给谁。"""

    condition: str
    target_agent: str


class AgentCard(BaseModel):
    """星航者可调度 Agent 的能力卡片。

    Registry 是星航者路由的真相源：LLM 可以建议路线，但最终必须由这些
    能力卡片和工具白名单做治理校验。
    """

    id: str
    name: str
    dify_node: str = ""
    layer: AgentLayer
    status: AgentStatus
    responsibilities: list[str] = Field(default_factory=list)
    non_responsibilities: list[str] = Field(default_factory=list)
    intent_patterns: list[str] = Field(default_factory=list)
    tool_whitelist: list[str] = Field(default_factory=list)
    input_contract: str = ""
    output_contract: str = ""
    handoff_rules: list[HandoffRule] = Field(default_factory=list)


class AgentRegistry(BaseModel):
    """下游 Agent 注册表。"""

    version: int
    agents: list[AgentCard]

    @model_validator(mode="after")
    def validate_registry(self) -> AgentRegistry:
        ids = [agent.id for agent in self.agents]
        names = [agent.name for agent in self.agents]

        duplicate_ids = sorted({agent_id for agent_id in ids if ids.count(agent_id) > 1})
        if duplicate_ids:
            raise ValueError(f"AgentRegistry 存在重复 id：{', '.join(duplicate_ids)}")

        duplicate_names = sorted({name for name in names if names.count(name) > 1})
        if duplicate_names:
            raise ValueError(f"AgentRegistry 存在重复 name：{', '.join(duplicate_names)}")

        known_ids = set(ids)
        for agent in self.agents:
            for tool in agent.tool_whitelist:
                if not tool.strip():
                    raise ValueError(f"{agent.id}.tool_whitelist 存在空工具名")
            for rule in agent.handoff_rules:
                if rule.target_agent not in known_ids:
                    raise ValueError(f"{agent.id}.handoff_rules 指向未知 Agent：{rule.target_agent}")

        return self

