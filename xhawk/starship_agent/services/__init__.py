"""Starship Agent service package.

A 路线中，星航者智能执行发生在 Dify 双 LLM 节点。
FastAPI 只提供输出校验，不提供后端规划/收敛执行器。
"""

from ..agents_registry.services import AgentRegistryService, load_default_agent_registry

__all__ = ["AgentRegistryService", "load_default_agent_registry"]
