from __future__ import annotations

from pathlib import Path
from typing import Any, cast

import yaml  # type: ignore[import-untyped]

from ..schemas.registry_schema import AgentCard, AgentRegistry

REGISTRY_PATH = Path(__file__).resolve().parents[1] / "registry.yaml"


class AgentRegistryService:
    """读取和查询星航者 Agent Registry。

    服务层只负责把静态注册表转成可校验、可注入 Dify Prompt 的结构；
    具体规划仍由星航者 Planning LLM 完成。
    """

    def __init__(self, registry: AgentRegistry) -> None:
        self.registry = registry
        self._by_id = {agent.id: agent for agent in registry.agents}
        self._by_name = {agent.name: agent for agent in registry.agents}

    @classmethod
    def from_file(cls, path: Path = REGISTRY_PATH) -> AgentRegistryService:
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            raise ValueError(f"Agent Registry 必须是 YAML mapping：{path}")
        registry = AgentRegistry.model_validate(cast(dict[str, Any], raw))
        return cls(registry)

    def get_by_id(self, agent_id: str) -> AgentCard | None:
        return self._by_id.get(agent_id)

    def get_by_name(self, name: str) -> AgentCard | None:
        return self._by_name.get(name)

    def require_by_name(self, name: str) -> AgentCard:
        agent = self.get_by_name(name)
        if agent is None:
            raise KeyError(name)
        return agent

    def known_tool_names(self) -> set[str]:
        return {tool for agent in self.registry.agents for tool in agent.tool_whitelist}

    def active_agent_names(self) -> set[str]:
        return {agent.name for agent in self.registry.agents if agent.status == "active"}

    def available_agents_text(self) -> str:
        """渲染给 Planning LLM 的可用 Agent 摘要。"""

        lines = ["可用 Agent 注册表："]
        for agent in self.registry.agents:
            responsibilities = "、".join(agent.responsibilities) or "未配置"
            tools = "、".join(agent.tool_whitelist) or "无"
            lines.append(
                f"- {agent.name}({agent.id}) status={agent.status}, layer={agent.layer}, "
                f"tools=[{tools}], responsibilities={responsibilities}"
            )
        return "\n".join(lines)

    def agent_tool_policy_text(self) -> str:
        """渲染给 Planning LLM 的工具治理策略。"""

        lines = ["Agent 工具白名单策略："]
        for agent in self.registry.agents:
            tools = "、".join(agent.tool_whitelist) or "无"
            lines.append(f"- {agent.name}: 只能使用 [{tools}]；状态为 {agent.status}。")
        lines.append("- 任何 Agent 都不能使用自由 SQL、自由 nGQL、raw_query 或未登记工具。")
        lines.append("- 库存通必须通过 inventory_analyze 获取库存事实；L1/L2/L3 是后端内部技能。")
        return "\n".join(lines)


def load_default_agent_registry() -> AgentRegistryService:
    """加载默认 Agent Registry。"""

    return AgentRegistryService.from_file()

