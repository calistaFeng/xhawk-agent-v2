from __future__ import annotations

import json
import re
from collections.abc import Callable
from pathlib import Path
from typing import Any, cast

import yaml  # type: ignore[import-untyped]

STARSHIP_DSL = Path("dify/templates/xHawk Starship + Inventory Agent Registry Enterprise.yml")
LEGACY_DSL = Path("dify/templates/_xHawk Starship Inventory Agent Registry Enterprise.yml")


def _load_yaml(path: Path = STARSHIP_DSL) -> dict[str, Any]:
    return cast(dict[str, Any], yaml.safe_load(path.read_text(encoding="utf-8")))


def _nodes() -> dict[str, dict[str, Any]]:
    return {str(node["id"]): node for node in _load_yaml()["workflow"]["graph"]["nodes"]}


def _code_main(node_id: str) -> Callable[..., dict[str, Any]]:
    namespace: dict[str, Any] = {}
    exec(_nodes()[node_id]["data"]["code"], namespace)
    return cast(Callable[..., dict[str, Any]], namespace["main"])


def _planning(subtasks: list[dict[str, Any]]) -> str:
    return json.dumps(
        {
            "intent": {
                "primary_intent": "replenishment_decision",
                "intent_level": "L4",
            },
            "task_plan": {
                "goal": "测试 DAG",
                "planning_rationale": "验证拓扑调度",
                "react_trace": [],
                "subtasks": subtasks,
                "execution_gate": "动作建议交给知行者二次确认",
            },
        },
        ensure_ascii=False,
    )


def _task(task_id: str, agent: str, depends_on: list[str]) -> dict[str, Any]:
    return {
        "task_id": task_id,
        "assigned_agent": agent,
        "objective": f"执行 {agent} 任务",
        "required_tools": [],
        "routing_reason": "测试",
        "depends_on": depends_on,
        "expected_output": "AgentTaskResult",
    }


def test_starship_workflow_dsl_is_the_only_active_enterprise_template() -> None:
    starship = _load_yaml()

    assert starship["app"]["name"] == "xHawk Starship + Inventory Agent Registry Enterprise"
    assert starship["app"]["mode"] == "advanced-chat"
    assert starship["kind"] == "app"
    assert not LEGACY_DSL.exists()


def test_starship_workflow_has_closed_graph_and_no_temporary_answer() -> None:
    workflow = _load_yaml()["workflow"]
    nodes = workflow["graph"]["nodes"]
    edges = workflow["graph"]["edges"]
    node_ids = {str(node["id"]) for node in nodes}
    answer_titles = {
        node["data"]["title"]
        for node in nodes
        if node["data"].get("type") == "answer"
    }

    assert len(nodes) >= 40
    assert len(edges) >= 45
    assert answer_titles == {"Final Answer"}
    assert "直接回复 2" not in STARSHIP_DSL.read_text(encoding="utf-8")
    for edge in edges:
        assert str(edge["source"]) in node_ids
        assert str(edge["target"]) in node_ids


def test_starship_workflow_has_no_dangling_template_or_selector_node_references() -> None:
    document = _load_yaml()
    graph = document["workflow"]["graph"]
    node_ids = {str(node["id"]) for node in graph["nodes"]}
    content = STARSHIP_DSL.read_text(encoding="utf-8")
    template_refs = set(re.findall(r"\{\{#([^.}]+)\.", content))

    assert template_refs <= node_ids | {"sys", "conversation", "env"}
    for node in graph["nodes"]:
        stack: list[Any] = [node["data"]]
        while stack:
            value = stack.pop()
            if isinstance(value, dict):
                for key, child in value.items():
                    if key in {"value_selector", "variable_selector"} and isinstance(child, list) and child:
                        assert str(child[0]) in node_ids | {"sys", "conversation", "env"}, (
                            node["id"],
                            child,
                        )
                    stack.append(child)
            elif isinstance(value, list):
                stack.extend(value)


def test_starship_workflow_uses_sequential_dag_wave_iteration_with_parallel_gates() -> None:
    nodes = _nodes()
    graph = _load_yaml()["workflow"]["graph"]
    iteration = nodes["starship_dag_iteration"]
    children = [node for node in nodes.values() if node.get("parentId") == iteration["id"]]
    gates = [node for node in children if node["data"].get("type") == "if-else"]

    assert iteration["data"]["iterator_selector"] == ["starship_task_plan_parser", "execution_waves"]
    assert iteration["data"]["is_parallel"] is False
    assert iteration["data"]["output_type"] == "array[string]"
    assert len(gates) == 4
    assert {
        "Inventory Ready Gate",
        "Forecast Ready Gate",
        "Procurement Ready Gate",
        "Replenishment Ready Gate",
    } == {node["data"]["title"] for node in gates}
    router_targets = {
        edge["target"]
        for edge in graph["edges"]
        if edge["source"] == "starship_dag_wave_router"
    }
    assert router_targets == {str(node["id"]) for node in gates}


def test_starship_workflow_uses_agent_nodes_for_inventory_and_replenishment() -> None:
    nodes = _nodes()
    inventory = nodes["starship_inventory_agent"]
    replenishment = nodes["starship_replenishment_agent"]

    assert inventory["data"]["type"] == "agent"
    assert replenishment["data"]["type"] == "agent"
    assert [
        tool["tool_name"]
        for tool in inventory["data"]["agent_parameters"]["tools"]["value"]
    ] == ["inventory_analyze"]
    assert {
        tool["tool_name"]
        for tool in replenishment["data"]["agent_parameters"]["tools"]["value"]
    } == {"diagnose_l4", "diagnose_l5"}
    inventory_params = inventory["data"]["agent_parameters"]["tools"]["value"][0]["parameters"]
    assert inventory_params["trace_id"]["value"]["value"] == [
        "starship_context_pack_builder",
        "trace_id",
    ]
    assert inventory_params["user_query"]["value"]["value"] == ["sys", "query"]


def test_starship_workflow_initializes_trace_before_planning_and_finalizes_in_parallel() -> None:
    graph = _load_yaml()["workflow"]["graph"]
    nodes = _nodes()
    edge_pairs = {(str(edge["source"]), str(edge["target"])) for edge in graph["edges"]}
    initializer = nodes["starship_trace_initializer"]
    finalizer = nodes["starship_trace_finalizer"]

    assert initializer["data"]["tool_name"] == "initialize_workflow_trace"
    assert initializer["data"]["tool_parameters"]["user_query"] == {
        "type": "variable",
        "value": ["sys", "query"],
    }
    assert (
        "starship_context_pack_builder",
        "starship_trace_initializer",
    ) in edge_pairs
    assert (
        "starship_trace_initializer",
        "starship_knowledge_retrieval",
    ) in edge_pairs
    assert finalizer["data"]["tool_name"] == "complete_workflow_trace"
    assert {
        "scheduler_status",
        "scheduler_waves",
        "agent_task_results",
        "blocked_tasks",
        "scheduler_errors",
    }.issubset(finalizer["data"]["tool_parameters"])
    assert {
        ("starship_validate_aggregation", "starship_final_answer"),
        ("starship_validate_aggregation", "starship_trace_finalizer"),
    }.issubset(edge_pairs)


def test_dag_compiler_runs_inventory_and_replenishment_in_same_wave() -> None:
    compile_dag = _code_main("starship_task_plan_parser")
    result = compile_dag(
        _planning(
            [
                _task("T1", "库存通", []),
                _task("T2", "补给通", []),
            ]
        ),
        json.dumps({"valid": True, "errors": [], "warnings": []}),
    )

    assert result["task_plan_valid"] is True
    assert len(result["execution_waves"]) == 1
    assert set(result["execution_waves"][0]["agents"]) == {"库存通", "补给通"}


def test_dag_compiler_supports_four_level_chain() -> None:
    compile_dag = _code_main("starship_task_plan_parser")
    result = compile_dag(
        _planning(
            [
                _task("T1", "库存通", []),
                _task("T2", "远见者", ["T1"]),
                _task("T3", "补给通", ["T2"]),
                _task("T4", "采购通", ["T3"]),
            ]
        ),
        json.dumps({"valid": True, "errors": [], "warnings": []}),
    )

    assert result["task_plan_valid"] is True
    assert [wave["task_ids"] for wave in result["execution_waves"]] == [
        ["T1"],
        ["T2"],
        ["T3"],
        ["T4"],
    ]


def test_dag_compiler_rejects_cycle_before_agent_execution() -> None:
    compile_dag = _code_main("starship_task_plan_parser")
    result = compile_dag(
        _planning(
            [
                _task("T1", "库存通", ["T2"]),
                _task("T2", "补给通", ["T1"]),
            ]
        ),
        json.dumps({"valid": True, "errors": [], "warnings": []}),
    )

    state = json.loads(result["scheduler_state_json"])
    assert result["task_plan_valid"] is False
    assert state["scheduler_status"] == "INVALID_PLAN"
    assert "循环依赖" in result["task_plan_errors_text"]
    assert result["execution_waves"][0]["tasks"] == []


def test_wave_router_blocks_failed_dependency_and_join_preserves_independent_results() -> None:
    compile_dag = _code_main("starship_task_plan_parser")
    route_wave = _code_main("starship_dag_wave_router")
    join_wave = _code_main("starship_dag_wave_join")
    compiled = compile_dag(
        _planning(
            [
                _task("T1", "库存通", []),
                _task("T2", "远见者", ["T1"]),
                _task("T3", "补给通", []),
            ]
        ),
        json.dumps({"valid": True, "errors": [], "warnings": []}),
    )
    first_wave = compiled["execution_waves"][0]
    routed = route_wave(first_wave, compiled["scheduler_state_json"])
    assert routed["run_inventory"] is True
    assert routed["run_replenishment"] is True
    failed_inventory = json.dumps(
        {"task_id": "T1", "agent": "库存通", "status": "FAILED", "tools_used": []},
        ensure_ascii=False,
    )
    successful_replenishment = json.dumps(
        {"task_id": "T3", "agent": "补给通", "status": "SUCCESS", "tools_used": ["diagnose_l4"]},
        ensure_ascii=False,
    )
    joined = join_wave(
        compiled["scheduler_state_json"],
        routed["current_wave_json"],
        failed_inventory,
        "",
        "",
        successful_replenishment,
    )
    second_routed = route_wave(compiled["execution_waves"][1], joined["scheduler_state_json"])
    blocked = json.loads(second_routed["forecast_skip_result"])

    assert second_routed["run_forecast"] is False
    assert blocked["status"] == "BLOCKED"
    assert "T1" in blocked["summary"]
    assert "补给通" in json.loads(joined["agent_task_results_text"])[1]["agent"]


def test_all_embedded_python_code_nodes_compile() -> None:
    for node_id, node in _nodes().items():
        if node["data"].get("type") == "code":
            compile(node["data"]["code"], node_id, "exec")


def test_starship_workflow_declares_dag_conversation_variables() -> None:
    variables = _load_yaml()["workflow"]["conversation_variables"]
    names = {variable["name"] for variable in variables}

    assert {
        "task_plan_text",
        "task_plan_valid",
        "task_plan_errors_text",
        "agent_inventory_result_text",
        "agent_forecast_result_text",
        "agent_procurement_result_text",
        "agent_replenishment_result_text",
        "dag_scheduler_state_text",
        "dag_scheduler_status",
        "dag_scheduler_waves_text",
        "agent_task_results_text",
        "dag_blocked_tasks_text",
        "dag_scheduler_errors_text",
    }.issubset(names)


def test_starship_workflow_has_no_removed_backend_planner_fallback_or_mojibake() -> None:
    content = STARSHIP_DSL.read_text(encoding="utf-8")

    assert "/api/v1/starship/plan" not in content
    assert "starship/plan" not in content
    assert "????" not in content
    assert "validate_skill_output" in content
    assert "goal_decomposition" in content
    assert "strategy_ranking" in content
