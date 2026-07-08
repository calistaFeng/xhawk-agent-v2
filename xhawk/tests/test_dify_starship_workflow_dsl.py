from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

STARSHIP_DSL = Path("dify/templates/_xHawk Starship Workflow MVP.yml")
LEGACY_DSL = Path("dify/templates/_xHawk Supply Chain Diagnosis MVP .yml")


def _load_yaml(path: Path) -> dict[str, Any]:
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def test_starship_workflow_dsl_parses_and_keeps_legacy_template() -> None:
    starship = _load_yaml(STARSHIP_DSL)
    legacy = _load_yaml(LEGACY_DSL)

    assert starship["app"]["name"] == "xHawk Starship Workflow MVP"
    assert legacy["app"]["name"].strip() == "xHawk Supply Chain Diagnosis MVP"
    assert starship["app"]["mode"] == "advanced-chat"
    assert starship["kind"] == "app"


def test_starship_workflow_has_closed_graph_topology() -> None:
    workflow = _load_yaml(STARSHIP_DSL)["workflow"]
    nodes = workflow["graph"]["nodes"]
    edges = workflow["graph"]["edges"]
    node_ids = {node["id"] for node in nodes}

    assert len(nodes) >= 18
    assert len(edges) >= 17
    for edge in edges:
        assert edge["source"] in node_ids
        assert edge["target"] in node_ids


def test_starship_workflow_uses_double_llm_and_skill_validation() -> None:
    nodes = _load_yaml(STARSHIP_DSL)["workflow"]["graph"]["nodes"]
    titles = {node["data"]["title"] for node in nodes}
    tool_names = [node["data"].get("tool_name") for node in nodes if node["data"].get("type") == "tool"]
    params = [node["data"].get("params", {}) for node in nodes]

    assert "Starship Planning LLM" in titles
    assert "Validate Task Plan" in titles
    assert "TaskPlan Parser" in titles
    assert "Starship Aggregator LLM" in titles
    assert "Validate Aggregation" in titles
    assert tool_names.count("validate_skill_output") == 2
    assert {"skill_name": "goal_decomposition", "output": "{{#starship_planning_llm.text#}}"} in params
    assert {"skill_name": "strategy_ranking", "output": "{{#starship_aggregator_llm.text#}}"} in params


def test_starship_planning_llm_prompt_matches_enterprise_planning_schema() -> None:
    nodes = _load_yaml(STARSHIP_DSL)["workflow"]["graph"]["nodes"]
    planning = next(node for node in nodes if node["id"] == "starship_planning_llm")
    system_prompt = next(
        prompt["text"] for prompt in planning["data"]["prompt_template"] if prompt["role"] == "system"
    )

    assert "primary_intent 必须从以下枚举选择" in system_prompt
    assert "batch_fefo_check" in system_prompt
    assert "replenishment_decision" in system_prompt
    assert '"intent_level": "L5"' in system_prompt
    assert '"task_type": "mixed"' in system_prompt
    assert '"react_trace"' in system_prompt
    assert '"subtasks"' in system_prompt
    assert '"routing_reason"' in system_prompt
    assert "不要输出 steps、tool_calls" in system_prompt


def test_starship_workflow_tool_nodes_include_dify_render_metadata() -> None:
    nodes = _load_yaml(STARSHIP_DSL)["workflow"]["graph"]["nodes"]
    required_keys = {
        "paramSchemas",
        "plugin_id",
        "plugin_unique_identifier",
        "provider_icon",
        "provider_id",
        "tool_configurations",
        "tool_description",
        "tool_node_version",
        "tool_parameters",
    }

    tool_nodes = [node["data"] for node in nodes if node["data"].get("type") == "tool"]
    assert tool_nodes
    for node in tool_nodes:
        assert required_keys.issubset(node), node["title"]
        assert isinstance(node["paramSchemas"], list), node["title"]
        assert isinstance(node["tool_parameters"], dict), node["title"]


def test_starship_workflow_tool_parameters_match_dify_114_shape() -> None:
    nodes = _load_yaml(STARSHIP_DSL)["workflow"]["graph"]["nodes"]
    tool_nodes = [node for node in nodes if node["data"].get("type") == "tool"]

    assert tool_nodes
    for node in tool_nodes:
        for param_name, param in node["data"]["tool_parameters"].items():
            param_type = param.get("type")
            param_value = param.get("value")

            assert param_type in {"mixed", "variable", "constant"}, (node["id"], param_name)
            if param_type == "variable":
                assert isinstance(param_value, list), (node["id"], param_name)
                assert all(isinstance(selector, str) for selector in param_value), (node["id"], param_name)
            if param_type == "mixed" and param_value is not None:
                assert isinstance(param_value, str), (node["id"], param_name)

    replenishment = next(node for node in tool_nodes if node["id"] == "starship_replenishment_agent")
    assert replenishment["data"]["tool_parameters"]["risk_event_ids"] == {
        "type": "constant",
        "value": [],
    }
    assert replenishment["data"]["params"]["risk_event_ids"] == []


def test_starship_workflow_declares_context_and_specialist_variables() -> None:
    variables = _load_yaml(STARSHIP_DSL)["workflow"]["conversation_variables"]
    names = {variable["name"] for variable in variables}

    assert {
        "context_pack_text",
        "task_plan_text",
        "task_plan_valid",
        "task_plan_errors_text",
        "agent_inventory_result_text",
        "agent_forecast_result_text",
        "agent_procurement_result_text",
        "agent_replenishment_result_text",
        "agent_orchestrator_result_text",
        "aggregation_valid",
        "aggregation_errors_text",
        "knowledge_context_text",
        "current_tool_result_text",
    }.issubset(names)


def test_starship_workflow_has_no_removed_backend_planner_fallback() -> None:
    content = STARSHIP_DSL.read_text(encoding="utf-8")

    assert "/api/v1/starship/plan" not in content
    assert "starship/plan" not in content
    assert "validate_skill_output" in content
    assert "goal_decomposition" in content
    assert "strategy_ranking" in content
