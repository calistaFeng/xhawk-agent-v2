from __future__ import annotations

from starship_agent.services import load_default_agent_registry


def test_agent_registry_loads_default_cards() -> None:
    registry = load_default_agent_registry()

    inventory = registry.require_by_name("库存通")

    assert inventory.id == "inventory"
    assert inventory.status == "active"
    assert inventory.tool_whitelist == ["inventory_analyze"]
    assert "库存事实查询" in inventory.responsibilities


def test_agent_registry_indexes_by_id_and_name() -> None:
    registry = load_default_agent_registry()

    assert registry.get_by_id("inventory") == registry.get_by_name("库存通")
    assert registry.get_by_id("missing") is None
    assert registry.get_by_name("不存在的Agent") is None


def test_agent_registry_known_tools_are_governed() -> None:
    registry = load_default_agent_registry()
    known_tools = registry.known_tool_names()

    assert "inventory_analyze" in known_tools
    assert "diagnose_l4" in known_tools
    assert "submit_actions" in known_tools
    assert "diagnose_l1" not in known_tools
    assert "diagnose_l2" not in known_tools
    assert "diagnose_l3" not in known_tools


def test_agent_registry_rendered_context_mentions_inventory_policy() -> None:
    registry = load_default_agent_registry()

    available_agents_text = registry.available_agents_text()
    policy_text = registry.agent_tool_policy_text()

    assert "库存通(inventory)" in available_agents_text
    assert "status=active" in available_agents_text
    assert "库存通: 只能使用 [inventory_analyze]" in policy_text
    assert "L1/L2/L3 是后端内部技能" in policy_text

