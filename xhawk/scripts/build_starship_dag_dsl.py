"""把最新 Dify 导出画布规范化为星航者四 Agent 完整 DAG 正式模板。"""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

import yaml  # type: ignore[import-untyped]

ROOT = Path(__file__).resolve().parents[1]
DSL_PATH = ROOT / "dify" / "templates" / "xHawk Starship + Inventory Agent Registry Enterprise.yml"

ITERATION_ID = "starship_dag_iteration"
ROLE_NODE_IDS = {
    "库存通": "starship_inventory_agent",
    "远见者": "starship_forecast_agent",
    "采购通": "starship_procurement_agent",
    "补给通": "starship_replenishment_agent",
}
ROLE_KEYS = {
    "库存通": "inventory",
    "远见者": "forecast",
    "采购通": "procurement",
    "补给通": "replenishment",
}

MANAGED_NODE_IDS = {
    "starship_trace_initializer",
    "starship_initialize_dag_state",
    ITERATION_ID,
    "starship_dag_iteration_start",
    "starship_dag_wave_router",
    "starship_dag_wave_join",
    "starship_assign_wave_state",
}
for role_key in ROLE_KEYS.values():
    MANAGED_NODE_IDS.update(
        {
            f"starship_{role_key}_gate",
            f"starship_{role_key}_skip",
            f"starship_{role_key}_normalize",
            f"starship_{role_key}_result",
        }
    )

REMOVED_NODE_IDS = {
    "1784005918881",
    "starship_batch_agent",
    "starship_sandbox_tool",
}

TERMINAL_STATUSES = {"SUCCESS", "PARTIAL", "FAILED", "BLOCKED"}


DAG_COMPILER_CODE = r'''
import json

AGENTS = ("库存通", "远见者", "采购通", "补给通")


def _json_object(value):
    if isinstance(value, dict):
        return value
    if not isinstance(value, str) or not value.strip():
        return {}
    parsed = json.loads(value)
    return parsed if isinstance(parsed, dict) else {}


def main(planning_text: str, validation_text: str) -> dict:
    errors = []
    validation = {}
    planning = {}
    try:
        validation = _json_object(validation_text)
    except Exception as exc:
        errors.append(f"规划校验结果不是合法 JSON：{exc}")
    try:
        planning = _json_object(planning_text)
    except Exception as exc:
        errors.append(f"PlanningOutput 不是合法 JSON：{exc}")

    if validation.get("valid") is False:
        errors.extend(str(item) for item in validation.get("errors", []) if item)

    raw_tasks = planning.get("task_plan", {}).get("subtasks", [])
    if not isinstance(raw_tasks, list):
        errors.append("task_plan.subtasks 必须是数组。")
        raw_tasks = []
    if not raw_tasks:
        errors.append("TaskPlan 没有可执行的专业 Agent 子任务。")
    if len(raw_tasks) > 4:
        errors.append("当前正式画布每轮最多支持四个专业 Agent 子任务。")

    tasks = {}
    agent_to_task = {}
    for index, raw_task in enumerate(raw_tasks):
        if not isinstance(raw_task, dict):
            errors.append(f"subtasks[{index}] 不是对象。")
            continue
        task = dict(raw_task)
        task_id = str(task.get("task_id") or "").strip()
        agent = str(task.get("assigned_agent") or "").strip()
        if not task_id:
            errors.append(f"subtasks[{index}].task_id 为空。")
            continue
        if task_id in tasks:
            errors.append(f"task_id 重复：{task_id}。")
            continue
        if agent not in AGENTS:
            errors.append(f"{task_id}.assigned_agent 不属于四个专业 Agent：{agent}。")
        if agent in agent_to_task:
            errors.append(f"同一 Agent 只能有一个顶层子任务：{agent}。")
        task["task_id"] = task_id
        task["assigned_agent"] = agent
        task["depends_on"] = [str(item) for item in task.get("depends_on", []) if item]
        task["required_tools"] = [str(item) for item in task.get("required_tools", []) if item]
        tasks[task_id] = task
        agent_to_task[agent] = task_id

    task_ids = set(tasks)
    for task in tasks.values():
        task_id = task["task_id"]
        for dependency in task["depends_on"]:
            if dependency == task_id:
                errors.append(f"{task_id} 不允许自依赖。")
            elif dependency not in task_ids:
                errors.append(f"{task_id}.depends_on 引用了不存在的任务：{dependency}。")

    waves = []
    completed = set()
    remaining = set(tasks)
    while remaining and not errors:
        ready = sorted(
            task_id
            for task_id in remaining
            if set(tasks[task_id]["depends_on"]).issubset(completed)
        )
        if not ready:
            errors.append("TaskPlan.depends_on 存在循环依赖，无法生成拓扑波次。")
            break
        wave_tasks = [tasks[task_id] for task_id in ready]
        waves.append(
            {
                "wave_index": len(waves),
                "task_ids": ready,
                "agents": [task["assigned_agent"] for task in wave_tasks],
                "tasks": wave_tasks,
            }
        )
        completed.update(ready)
        remaining.difference_update(ready)

    valid = not errors
    if not valid:
        waves = [{"wave_index": 0, "task_ids": [], "agents": [], "tasks": [], "invalid": True}]

    state = {
        "tasks": tasks,
        "statuses": {task_id: "PENDING" for task_id in tasks},
        "results": {},
        "executed_waves": [],
        "blocked_tasks": [],
        "errors": errors,
        "scheduler_status": "RUNNING" if valid else "INVALID_PLAN",
        "total_waves": len(waves),
    }
    return {
        "task_plan_text": planning_text or "",
        "task_plan_valid": valid,
        "task_plan_errors_text": "\n".join(errors),
        "execution_waves": waves,
        "scheduler_state_json": json.dumps(state, ensure_ascii=False),
        "scheduler_status": state["scheduler_status"],
        "scheduler_waves_text": json.dumps(waves, ensure_ascii=False),
        "scheduler_errors_text": json.dumps(errors, ensure_ascii=False),
    }
'''.strip()


WAVE_ROUTER_CODE = r'''
import json

AGENTS = {
    "inventory": "库存通",
    "forecast": "远见者",
    "procurement": "采购通",
    "replenishment": "补给通",
}


def _load(value, default):
    if isinstance(value, type(default)):
        return value
    if isinstance(value, str) and value.strip():
        try:
            parsed = json.loads(value)
            return parsed
        except Exception:
            return default
    return default


def main(wave: dict, scheduler_state_json: str) -> dict:
    wave = _load(wave, {})
    state = _load(scheduler_state_json, {})
    tasks = wave.get("tasks", []) if isinstance(wave, dict) else []
    statuses = state.get("statuses", {})
    scheduler_running = state.get("scheduler_status") == "RUNNING"
    output = {"current_wave_json": json.dumps(wave, ensure_ascii=False)}

    by_agent = {
        str(task.get("assigned_agent")): task
        for task in tasks
        if isinstance(task, dict)
    }
    for key, agent in AGENTS.items():
        task = by_agent.get(agent)
        run = False
        skip_result = ""
        if task and scheduler_running:
            dependencies = [str(item) for item in task.get("depends_on", [])]
            failed_dependencies = [
                dependency
                for dependency in dependencies
                if statuses.get(dependency) in {"FAILED", "BLOCKED"}
            ]
            missing_dependencies = [
                dependency
                for dependency in dependencies
                if statuses.get(dependency) not in {"SUCCESS", "PARTIAL", "FAILED", "BLOCKED"}
            ]
            if failed_dependencies or missing_dependencies:
                reason = (
                    f"依赖失败或被阻断：{', '.join(failed_dependencies)}"
                    if failed_dependencies
                    else f"依赖尚未完成：{', '.join(missing_dependencies)}"
                )
                skip_result = json.dumps(
                    {
                        "task_id": task.get("task_id", ""),
                        "agent": agent,
                        "status": "BLOCKED",
                        "summary": reason,
                        "result": {},
                        "evidence": [],
                        "missing_evidence": [reason],
                        "handoff_requests": [],
                        "next_steps": [],
                        "tools_used": [],
                        "error": reason,
                    },
                    ensure_ascii=False,
                )
            else:
                run = True
        output[f"run_{key}"] = run
        output[f"{key}_task_json"] = json.dumps(task or {}, ensure_ascii=False)
        output[f"{key}_task_id"] = str((task or {}).get("task_id") or "")
        output[f"{key}_skip_result"] = skip_result
    return output
'''.strip()


NORMALIZE_RESULT_CODE = r'''
import json


def _parse(value):
    if isinstance(value, dict):
        return value
    if isinstance(value, str) and value.strip():
        try:
            parsed = json.loads(value)
            return parsed if isinstance(parsed, dict) else {"text": value}
        except Exception:
            return {"text": value}
    return {}


def main(raw_text: str, task_json: str, agent_name: str, tools_json: str) -> dict:
    task = _parse(task_json)
    parsed = _parse(raw_text)
    missing = parsed.get("missing_evidence", [])
    if not isinstance(missing, list):
        missing = [str(missing)]
    status = "SUCCESS"
    error = None
    if not raw_text:
        status = "FAILED"
        error = "Agent 未返回结果。"
    elif missing:
        status = "PARTIAL"
    try:
        tools_used = json.loads(tools_json or "[]")
    except Exception:
        tools_used = []
    result = {
        "task_id": task.get("task_id", ""),
        "agent": agent_name,
        "status": status,
        "summary": parsed.get("summary") or parsed.get("text") or raw_text or error or "",
        "result": parsed,
        "evidence": parsed.get("evidence", []),
        "missing_evidence": missing,
        "handoff_requests": parsed.get("handoff_requests", []),
        "next_steps": parsed.get("next_steps", []),
        "tools_used": tools_used,
        "error": error,
    }
    return {"result_text": json.dumps(result, ensure_ascii=False)}
'''.strip()


SKIP_RESULT_CODE = r'''
def main(skip_result: str) -> dict:
    return {"result_text": skip_result or ""}
'''.strip()


WAVE_JOIN_CODE = r'''
import json

TERMINAL = {"SUCCESS", "PARTIAL", "FAILED", "BLOCKED"}


def _load(value, default):
    if isinstance(value, type(default)):
        return value
    if isinstance(value, str) and value.strip():
        try:
            return json.loads(value)
        except Exception:
            return default
    return default


def main(
    scheduler_state_json: str,
    current_wave_json: str,
    inventory_result: str,
    forecast_result: str,
    procurement_result: str,
    replenishment_result: str,
) -> dict:
    state = _load(scheduler_state_json, {})
    wave = _load(current_wave_json, {})
    results = []
    for raw in (
        inventory_result,
        forecast_result,
        procurement_result,
        replenishment_result,
    ):
        parsed = _load(raw, {})
        if parsed:
            results.append(parsed)

    statuses = state.setdefault("statuses", {})
    result_map = state.setdefault("results", {})
    wave_log = {
        "wave_index": wave.get("wave_index", len(state.get("executed_waves", []))),
        "task_ids": wave.get("task_ids", []),
        "agents": wave.get("agents", []),
        "results": [],
    }
    for result in results:
        task_id = str(result.get("task_id") or "")
        agent = str(result.get("agent") or "")
        status = str(result.get("status") or "FAILED").upper()
        if task_id:
            statuses[task_id] = status
        if agent:
            result_map[agent] = result
        wave_log["results"].append(
            {"task_id": task_id, "agent": agent, "status": status}
        )
    state.setdefault("executed_waves", []).append(wave_log)

    all_terminal = bool(statuses) and all(status in TERMINAL for status in statuses.values())
    if state.get("scheduler_status") not in {"INVALID_PLAN", "DEADLOCK"}:
        if all_terminal:
            usable = any(status in {"SUCCESS", "PARTIAL"} for status in statuses.values())
            degraded = any(status in {"PARTIAL", "FAILED", "BLOCKED"} for status in statuses.values())
            state["scheduler_status"] = "PARTIAL" if usable and degraded else "COMPLETED" if usable else "FAILED"
        else:
            state["scheduler_status"] = "RUNNING"

    blocked = [
        result
        for result in result_map.values()
        if str(result.get("status", "")).upper() == "BLOCKED"
    ]
    state["blocked_tasks"] = blocked
    ordered_results = [
        result_map[agent]
        for agent in ("库存通", "远见者", "采购通", "补给通")
        if agent in result_map
    ]

    def result_text(agent):
        value = result_map.get(agent)
        return json.dumps(value, ensure_ascii=False) if value else ""

    return {
        "scheduler_state_json": json.dumps(state, ensure_ascii=False),
        "scheduler_status": state.get("scheduler_status", ""),
        "agent_task_results_text": json.dumps(ordered_results, ensure_ascii=False),
        "blocked_tasks_text": json.dumps(blocked, ensure_ascii=False),
        "scheduler_errors_text": json.dumps(state.get("errors", []), ensure_ascii=False),
        "agent_inventory_result_text": result_text("库存通"),
        "agent_forecast_result_text": result_text("远见者"),
        "agent_procurement_result_text": result_text("采购通"),
        "agent_replenishment_result_text": result_text("补给通"),
    }
'''.strip()


SPECIALIST_PACK_CODE = r'''
import json


def _load(value, default):
    if isinstance(value, type(default)):
        return value
    if isinstance(value, str) and value.strip():
        try:
            return json.loads(value)
        except Exception:
            return default
    return default


def main(scheduler_state_json: str, scheduler_waves: list) -> dict:
    state = _load(scheduler_state_json, {})
    results = state.get("results", {})

    def text(agent):
        value = results.get(agent)
        return json.dumps(value, ensure_ascii=False) if value else ""

    ordered_results = [
        results[agent]
        for agent in ("库存通", "远见者", "采购通", "补给通")
        if agent in results
    ]
    return {
        "agent_inventory_result_text": text("库存通"),
        "agent_forecast_result_text": text("远见者"),
        "agent_procurement_result_text": text("采购通"),
        "agent_replenishment_result_text": text("补给通"),
        "current_tool_result_text": json.dumps(results, ensure_ascii=False),
        "scheduler_status": state.get("scheduler_status", ""),
        "scheduler_waves_text": json.dumps(scheduler_waves or [], ensure_ascii=False),
        "agent_task_results_text": json.dumps(ordered_results, ensure_ascii=False),
        "blocked_tasks_text": json.dumps(state.get("blocked_tasks", []), ensure_ascii=False),
        "scheduler_errors_text": json.dumps(state.get("errors", []), ensure_ascii=False),
    }
'''.strip()


def _node_map(graph: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {str(node["id"]): node for node in graph["nodes"]}


def _edge(
    source: str,
    target: str,
    source_type: str,
    target_type: str,
    *,
    source_handle: str = "source",
    in_iteration: bool = False,
) -> dict[str, Any]:
    data: dict[str, Any] = {
        "isInIteration": in_iteration,
        "isInLoop": False,
        "sourceType": source_type,
        "targetType": target_type,
    }
    if in_iteration:
        data["iteration_id"] = ITERATION_ID
    return {
        "data": data,
        "id": f"{source}-{source_handle}-{target}-target",
        "selected": False,
        "source": source,
        "sourceHandle": source_handle,
        "target": target,
        "targetHandle": "target",
        "type": "custom",
        "zIndex": 1002 if in_iteration else 0,
    }


def _custom_node(
    node_id: str,
    data: dict[str, Any],
    x: float,
    y: float,
    *,
    width: float = 241,
    height: float = 90,
    parent: bool = False,
    node_type: str = "custom",
) -> dict[str, Any]:
    if parent:
        data["isInIteration"] = True
        data["iteration_id"] = ITERATION_ID
    node: dict[str, Any] = {
        "data": data,
        "height": height,
        "id": node_id,
        "position": {"x": x, "y": y},
        "positionAbsolute": {"x": x, "y": y},
        "selected": False,
        "sourcePosition": "right",
        "targetPosition": "left",
        "type": node_type,
        "width": width,
    }
    if parent:
        node["parentId"] = ITERATION_ID
        node["extent"] = "parent"
        node["zIndex"] = 1002
    return node


def _code_node(
    node_id: str,
    title: str,
    code: str,
    variables: list[dict[str, Any]],
    outputs: dict[str, str],
    x: float,
    y: float,
    *,
    parent: bool = False,
    desc: str = "",
) -> dict[str, Any]:
    return _custom_node(
        node_id,
        {
            "code": code,
            "code_language": "python3",
            "desc": desc,
            "outputs": {
                name: {"children": None, "type": output_type}
                for name, output_type in outputs.items()
            },
            "selected": False,
            "title": title,
            "type": "code",
            "variables": variables,
        },
        x,
        y,
        parent=parent,
        height=90,
    )


def _variable(name: str, selector: list[str], value_type: str = "string") -> dict[str, Any]:
    return {
        "value_selector": selector,
        "value_type": value_type,
        "variable": name,
    }


def _assigner_node(
    node_id: str,
    title: str,
    items: list[dict[str, Any]],
    x: float,
    y: float,
    *,
    parent: bool = False,
) -> dict[str, Any]:
    return _custom_node(
        node_id,
        {
            "desc": title,
            "items": items,
            "selected": False,
            "title": title,
            "type": "assigner",
            "version": "2",
        },
        x,
        y,
        parent=parent,
        height=90,
    )


def _assign_variable(target: str, source: list[str]) -> dict[str, Any]:
    return {
        "input_type": "variable",
        "operation": "over-write",
        "value": source,
        "variable_selector": ["conversation", target],
    }


def _assign_constant(target: str, value: Any) -> dict[str, Any]:
    return {
        "input_type": "constant",
        "operation": "over-write",
        "value": value,
        "variable_selector": ["conversation", target],
    }


def _ensure_conversation_variable(workflow: dict[str, Any], name: str, value_type: str, value: Any) -> None:
    variables = workflow.setdefault("conversation_variables", [])
    if any(item.get("name") == name for item in variables):
        return
    variables.append(
        {
            "description": f"星航者 DAG 调度变量：{name}",
            "id": f"dag-{name}",
            "name": name,
            "selector": ["conversation", name],
            "value": value,
            "value_type": value_type,
        }
    )


def _agent_tool(
    name: str,
    description: str,
    parameters: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    return {
        "enabled": True,
        "extra": {"description": description},
        "parameters": {
            key: {"auto": 0, "value": value}
            for key, value in parameters.items()
        },
        "provider_name": "d56ceeab-0f8a-4c72-9fd7-41dc7c3ac41d",
        "provider_show_name": "xhawk tools",
        "settings": {},
        "tool_description": description,
        "tool_label": name,
        "tool_name": name,
        "type": "api",
    }


def _mixed(value: Any = None) -> dict[str, Any]:
    return {"type": "mixed", "value": value}


def _selector(value: list[str]) -> dict[str, Any]:
    return {"type": "variable", "value": value}


def _configure_inventory_agent(node: dict[str, Any]) -> None:
    node["id"] = ROLE_NODE_IDS["库存通"]
    data = node["data"]
    data["title"] = "Inventory Agent - inventory_analyze"
    data["desc"] = "库存通：在当前 DAG 波次内自主调用 inventory_analyze。"
    data["agent_parameters"]["query"]["value"] = (
        "用户问题：{{#sys.query#}}\n"
        "当前 DAG 波次：{{#starship_dag_iteration.item#}}\n"
        "已有 Agent 结果：{{#conversation.dag_scheduler_state_text#}}\n"
        "Trace ID：{{#starship_context_pack_builder.trace_id#}}\n"
        "只处理分派给库存通的子任务。必须调用 inventory_analyze 获取事实，"
        "并输出结论、证据、missing_evidence、handoff_requests 和 next_steps。"
    )
    tool = data["agent_parameters"]["tools"]["value"][0]
    tool["parameters"]["task_id"]["value"] = _selector(
        ["starship_dag_wave_router", "inventory_task_id"]
    )
    tool["parameters"]["trace_id"]["value"] = _selector(
        ["starship_context_pack_builder", "trace_id"]
    )
    tool["parameters"]["user_query"]["value"] = _selector(["sys", "query"])
    data["memory"]["query_prompt_template"] = "{{#sys.query#}}\n\n{{#sys.files#}}"


def _configure_replenishment_agent(inventory_node: dict[str, Any]) -> dict[str, Any]:
    node = copy.deepcopy(inventory_node)
    node["id"] = ROLE_NODE_IDS["补给通"]
    data = node["data"]
    data["title"] = "Replenishment Agent - L4/L5"
    data["desc"] = "补给通：在 Registry 白名单内自主规划 diagnose_l4 与 diagnose_l5。"
    data["agent_parameters"]["instruction"]["value"] = (
        "你是 xHawk 补给通 Agent，只负责调拨可行性、仓间平衡、批次效期和 FEFO 校验。\n"
        "你可以在白名单内自主调用 diagnose_l4 和 diagnose_l5，并根据 L4 观察决定是否继续 L5。\n"
        "所有事实必须来自工具结果；不得声称 WMS 已执行；动作提交必须交给知行者。"
    )
    data["agent_parameters"]["query"]["value"] = (
        "用户问题：{{#sys.query#}}\n"
        "当前 DAG 波次：{{#starship_dag_iteration.item#}}\n"
        "上游 Agent 结果：{{#conversation.dag_scheduler_state_text#}}\n"
        "SKU 范围：{{#starship_extract_params.sku_ids#}}\n"
        "仓库范围：{{#starship_extract_params.warehouse_scope#}}\n"
        "Trace ID：{{#starship_context_pack_builder.trace_id#}}\n"
        "只处理分派给补给通的子任务。先规划所需工具，再调用 L4/L5，输出证据和缺口。"
    )
    l4_parameters = {
        "trace_id": _selector(["starship_context_pack_builder", "trace_id"]),
        "snapshot_id": _selector(["conversation", "last_snapshot_id"]),
        "warehouse_scope": _selector(["starship_extract_params", "warehouse_scope"]),
        "risk_event_ids": _mixed("[]"),
        "sku_ids": _selector(["starship_extract_params", "sku_ids"]),
    }
    l5_parameters = {
        "trace_id": _selector(["starship_context_pack_builder", "trace_id"]),
        "snapshot_id": _selector(["conversation", "last_snapshot_id"]),
        "action_ids": _mixed("[]"),
        "sku_ids": _selector(["starship_extract_params", "sku_ids"]),
        "warehouse_ids": _selector(["starship_extract_params", "warehouse_scope"]),
    }
    data["agent_parameters"]["tools"]["value"] = [
        _agent_tool(
            "diagnose_l4",
            "Run L4 cross-warehouse transfer diagnosis.",
            l4_parameters,
        ),
        _agent_tool(
            "diagnose_l5",
            "Run L5 batch expiry and FEFO diagnosis.",
            l5_parameters,
        ),
    ]
    return node


def _configure_evidence_llm(
    node: dict[str, Any],
    *,
    title: str,
    system_text: str,
    agent_name: str,
) -> None:
    data = node["data"]
    data["title"] = title
    data["prompt_template"] = [
        {
            "id": f"starship-{ROLE_KEYS[agent_name]}-system",
            "role": "system",
            "text": system_text,
        },
        {
            "id": f"starship-{ROLE_KEYS[agent_name]}-user",
            "role": "user",
            "text": (
                "用户问题：{{#sys.query#}}\n"
                "当前 DAG 波次：{{#starship_dag_iteration.item#}}\n"
                "上游 Agent 结果：{{#conversation.dag_scheduler_state_text#}}\n"
                "只处理当前波次分派给你的子任务。输出 JSON，必须包含 summary、"
                "missing_evidence、handoff_requests 和 next_steps。"
            ),
        },
    ]


def _parent_role_node(node: dict[str, Any], x: float, y: float) -> None:
    node["position"] = {"x": x, "y": y}
    node["positionAbsolute"] = {"x": x, "y": y}
    node["parentId"] = ITERATION_ID
    node["extent"] = "parent"
    node["zIndex"] = 1002
    node["data"]["isInIteration"] = True
    node["data"]["iteration_id"] = ITERATION_ID


def _gate_node(role_key: str, x: float, y: float) -> dict[str, Any]:
    return _custom_node(
        f"starship_{role_key}_gate",
        {
            "cases": [
                {
                    "case_id": "true",
                    "logical_operator": "and",
                    "conditions": [
                        {
                            "comparison_operator": "is",
                            "id": f"{role_key}-ready",
                            "value": "true",
                            "varType": "boolean",
                            "variable_selector": [
                                "starship_dag_wave_router",
                                f"run_{role_key}",
                            ],
                        }
                    ],
                }
            ],
            "logical_operator": "and",
            "selected": False,
            "title": f"{role_key.title()} Ready Gate",
            "type": "if-else",
        },
        x,
        y,
        parent=True,
        height=126,
    )


def _result_aggregator(role_key: str, x: float, y: float) -> dict[str, Any]:
    return _custom_node(
        f"starship_{role_key}_result",
        {
            "advanced_settings": {"group_enabled": False, "groups": []},
            "output_type": "string",
            "selected": False,
            "title": f"{role_key.title()} Result Slot",
            "type": "variable-aggregator",
            "variables": [
                [f"starship_{role_key}_normalize", "result_text"],
                [f"starship_{role_key}_skip", "result_text"],
            ],
        },
        x,
        y,
        parent=True,
        height=126,
    )


def _tool_parameter_map(values: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    params: dict[str, Any] = {}
    tool_parameters: dict[str, Any] = {}
    for key, value in values.items():
        if isinstance(value, list):
            params[key] = f"{{{{#{'.'.join(value)}#}}}}"
            tool_parameters[key] = {"type": "variable", "value": value}
        else:
            params[key] = value
            tool_parameters[key] = {"type": "mixed", "value": value}
    return params, tool_parameters


def _configure_trace_initializer(finalizer_node: dict[str, Any]) -> dict[str, Any]:
    node = copy.deepcopy(finalizer_node)
    node["id"] = "starship_trace_initializer"
    node["position"] = {"x": 1030, "y": 320}
    node["positionAbsolute"] = {"x": 1030, "y": 320}
    data = node["data"]
    data["title"] = "Trace Initializer - record user query"
    data["desc"] = "在 Planning 前幂等创建 TraceRun，先记录用户原问题。"
    data["tool_label"] = "initialize_workflow_trace"
    data["tool_name"] = "initialize_workflow_trace"
    data["tool_description"] = "Initialize workflow trace before planning."
    values = {
        "trace_id": ["starship_context_pack_builder", "trace_id"],
        "dify_workflow_run_id": ["sys", "workflow_run_id"],
        "tenant_id": "T001",
        "user_query": ["sys", "query"],
        "attributes": "{}",
    }
    data["params"], data["tool_parameters"] = _tool_parameter_map(values)
    return node


def _configure_finalizer(node: dict[str, Any]) -> None:
    values = {
        "trace_id": ["starship_context_pack_builder", "trace_id"],
        "dify_workflow_run_id": ["sys", "workflow_run_id"],
        "tenant_id": "T001",
        "user_query": ["sys", "query"],
        "planning_output": ["starship_planning_llm", "text"],
        "planning_validation": ["1784000657039", "text"],
        "inventory_output": ["starship_specialist_result_pack", "agent_inventory_result_text"],
        "forecast_output": ["starship_specialist_result_pack", "agent_forecast_result_text"],
        "procurement_output": ["starship_specialist_result_pack", "agent_procurement_result_text"],
        "replenishment_output": ["starship_specialist_result_pack", "agent_replenishment_result_text"],
        "batch_output": "",
        "simulation_output": "",
        "aggregation_output": ["starship_aggregator_llm", "text"],
        "aggregation_validation": ["starship_validate_aggregation", "text"],
        "scheduler_status": ["starship_specialist_result_pack", "scheduler_status"],
        "scheduler_waves": ["starship_specialist_result_pack", "scheduler_waves_text"],
        "agent_task_results": ["starship_specialist_result_pack", "agent_task_results_text"],
        "blocked_tasks": ["starship_specialist_result_pack", "blocked_tasks_text"],
        "scheduler_errors": ["starship_specialist_result_pack", "scheduler_errors_text"],
    }
    node["data"]["params"], node["data"]["tool_parameters"] = _tool_parameter_map(values)


def build() -> None:
    document = yaml.safe_load(DSL_PATH.read_text(encoding="utf-8"))
    workflow = document["workflow"]
    graph = workflow["graph"]
    nodes = _node_map(graph)

    inventory_source_id = (
        "starship_inventory_agent"
        if "starship_inventory_agent" in nodes
        else "1784000789117"
    )
    inventory_node = copy.deepcopy(nodes[inventory_source_id])
    forecast_node = copy.deepcopy(nodes["starship_forecast_agent"])
    procurement_node = copy.deepcopy(nodes["starship_procurement_agent"])
    specialist_pack = copy.deepcopy(nodes["starship_specialist_result_pack"])
    assign_specialist = copy.deepcopy(nodes["starship_assign_specialist_results"])
    aggregator = copy.deepcopy(nodes["starship_aggregator_llm"])
    validate_aggregation = copy.deepcopy(nodes["starship_validate_aggregation"])
    trace_finalizer = copy.deepcopy(nodes["starship_trace_finalizer"])
    final_answer = copy.deepcopy(nodes["starship_final_answer"])

    _configure_inventory_agent(inventory_node)
    replenishment_node = _configure_replenishment_agent(inventory_node)
    _configure_evidence_llm(
        forecast_node,
        title="Forecast Agent - Evidence Gap",
        agent_name="远见者",
        system_text=(
            "你是远见者，负责需求趋势、预测偏差、生命周期和外部因子证据判断。"
            "当前 Registry 状态为 handoff_only；没有已接入工具事实时必须返回 missing_evidence，"
            "不得编造预测数值。"
        ),
    )
    _configure_evidence_llm(
        procurement_node,
        title="Procurement Agent - Evidence Gap",
        agent_name="采购通",
        system_text=(
            "你是采购通，负责 PO、供应商、到货和采购动作空间。"
            "当前 Registry 状态为 handoff_only；没有已接入工具事实时必须返回 missing_evidence，"
            "不得声称采购单已修改或已执行。"
        ),
    )

    _parent_role_node(inventory_node, 510, 150)
    _parent_role_node(forecast_node, 510, 430)
    _parent_role_node(procurement_node, 510, 710)
    _parent_role_node(replenishment_node, 510, 990)

    parser = nodes["starship_task_plan_parser"]
    parser["data"]["code"] = DAG_COMPILER_CODE
    parser["data"]["desc"] = "解析并校验 PlanningOutput，生成完整 DAG 拓扑波次。"
    parser["data"]["title"] = "TaskPlan DAG Compiler"
    parser["data"]["outputs"] = {
        "task_plan_errors_text": {"children": None, "type": "string"},
        "task_plan_text": {"children": None, "type": "string"},
        "task_plan_valid": {"children": None, "type": "boolean"},
        "execution_waves": {"children": None, "type": "array[object]"},
        "scheduler_state_json": {"children": None, "type": "string"},
        "scheduler_status": {"children": None, "type": "string"},
        "scheduler_waves_text": {"children": None, "type": "string"},
        "scheduler_errors_text": {"children": None, "type": "string"},
    }

    for name, value_type, value in (
        ("dag_scheduler_state_text", "string", ""),
        ("dag_scheduler_status", "string", ""),
        ("dag_scheduler_waves_text", "string", ""),
        ("agent_task_results_text", "string", ""),
        ("dag_blocked_tasks_text", "string", ""),
        ("dag_scheduler_errors_text", "string", ""),
    ):
        _ensure_conversation_variable(workflow, name, value_type, value)

    trace_initializer = _configure_trace_initializer(trace_finalizer)
    _configure_finalizer(trace_finalizer)

    init_assigner = _assigner_node(
        "starship_initialize_dag_state",
        "Initialize DAG State",
        [
            _assign_variable(
                "dag_scheduler_state_text",
                ["starship_task_plan_parser", "scheduler_state_json"],
            ),
            _assign_variable(
                "dag_scheduler_status",
                ["starship_task_plan_parser", "scheduler_status"],
            ),
            _assign_variable(
                "dag_scheduler_waves_text",
                ["starship_task_plan_parser", "scheduler_waves_text"],
            ),
            _assign_variable(
                "dag_scheduler_errors_text",
                ["starship_task_plan_parser", "scheduler_errors_text"],
            ),
            _assign_constant("agent_inventory_result_text", ""),
            _assign_constant("agent_forecast_result_text", ""),
            _assign_constant("agent_procurement_result_text", ""),
            _assign_constant("agent_replenishment_result_text", ""),
            _assign_constant("agent_task_results_text", ""),
            _assign_constant("dag_blocked_tasks_text", ""),
        ],
        2760,
        320,
    )

    iteration_node = _custom_node(
        ITERATION_ID,
        {
            "desc": "按 DAG Compiler 生成的拓扑波次顺序执行；每个波次内 Agent 并行。",
            "error_handle_mode": "continue-on-error",
            "is_parallel": False,
            "iterator_selector": ["starship_task_plan_parser", "execution_waves"],
            "output_selector": ["starship_dag_wave_join", "scheduler_state_json"],
            "output_type": "array[string]",
            "parallel_nums": 4,
            "selected": False,
            "startNodeType": "iteration-start",
            "start_node_id": "starship_dag_iteration_start",
            "title": "DAG Wave Iteration",
            "type": "iteration",
        },
        3060,
        80,
        width=2220,
        height=1400,
    )
    iteration_start = _custom_node(
        "starship_dag_iteration_start",
        {
            "isInIteration": True,
            "iteration_id": ITERATION_ID,
            "selected": False,
            "title": "DAG Wave Start",
            "type": "iteration-start",
        },
        24,
        660,
        parent=True,
        width=44,
        height=48,
        node_type="custom-iteration-start",
    )

    wave_router = _code_node(
        "starship_dag_wave_router",
        "Current Wave Router",
        WAVE_ROUTER_CODE,
        [
            _variable("wave", [ITERATION_ID, "item"], "object"),
            _variable(
                "scheduler_state_json",
                ["conversation", "dag_scheduler_state_text"],
            ),
        ],
        {
            "current_wave_json": "string",
            **{f"run_{key}": "boolean" for key in ROLE_KEYS.values()},
            **{f"{key}_task_json": "string" for key in ROLE_KEYS.values()},
            **{f"{key}_task_id": "string" for key in ROLE_KEYS.values()},
            **{f"{key}_skip_result": "string" for key in ROLE_KEYS.values()},
        },
        100,
        620,
        parent=True,
        desc="读取当前拓扑波次并计算四个 Agent Gate。",
    )

    role_nodes: list[dict[str, Any]] = []
    role_edges: list[dict[str, Any]] = []
    role_sources = {
        "inventory": inventory_node,
        "forecast": forecast_node,
        "procurement": procurement_node,
        "replenishment": replenishment_node,
    }
    role_tools = {
        "inventory": ["inventory_analyze"],
        "forecast": [],
        "procurement": [],
        "replenishment": ["diagnose_l4", "diagnose_l5"],
    }
    role_names = {value: key for key, value in ROLE_KEYS.items()}
    role_y = {"inventory": 120, "forecast": 400, "procurement": 680, "replenishment": 960}

    for role_key, y in role_y.items():
        agent_name = role_names[role_key]
        role_node = role_sources[role_key]
        gate = _gate_node(role_key, 320, y)
        skip = _code_node(
            f"starship_{role_key}_skip",
            f"{agent_name} Skip/Blocked",
            SKIP_RESULT_CODE,
            [
                _variable(
                    "skip_result",
                    ["starship_dag_wave_router", f"{role_key}_skip_result"],
                )
            ],
            {"result_text": "string"},
            790,
            y + 110,
            parent=True,
        )
        normalize = _code_node(
            f"starship_{role_key}_normalize",
            f"Normalize {agent_name} Result",
            NORMALIZE_RESULT_CODE,
            [
                _variable("raw_text", [role_node["id"], "text"]),
                _variable(
                    "task_json",
                    ["starship_dag_wave_router", f"{role_key}_task_json"],
                ),
                _variable(
                    "agent_name",
                    ["starship_dag_wave_router", f"{role_key}_agent_name"],
                ),
                _variable(
                    "tools_json",
                    ["starship_dag_wave_router", f"{role_key}_tools_json"],
                ),
            ],
            {"result_text": "string"},
            790,
            y,
            parent=True,
        )
        # 常量通过 Code 节点变量传入不稳定，改为在代码前缀中固化 Agent 名称和工具白名单。
        normalize["data"]["code"] = (
            NORMALIZE_RESULT_CODE.replace(
                "def main(raw_text: str, task_json: str, agent_name: str, tools_json: str) -> dict:",
                "def _normalize(raw_text: str, task_json: str, agent_name: str, tools_json: str) -> dict:",
            )
            + "\n\n"
            + "def main(raw_text: str, task_json: str) -> dict:\n"
            + f"    return _normalize(raw_text, task_json, {agent_name!r}, "
            + repr(json.dumps(role_tools[role_key], ensure_ascii=False))
            + ")\n"
        )
        normalize["data"]["variables"] = normalize["data"]["variables"][:2]
        result_slot = _result_aggregator(role_key, 1080, y + 45)

        role_nodes.extend([gate, role_node, skip, normalize, result_slot])
        role_edges.extend(
            [
                _edge(
                    "starship_dag_wave_router",
                    gate["id"],
                    "code",
                    "if-else",
                    in_iteration=True,
                ),
                _edge(
                    gate["id"],
                    role_node["id"],
                    "if-else",
                    role_node["data"]["type"],
                    source_handle="true",
                    in_iteration=True,
                ),
                _edge(
                    gate["id"],
                    skip["id"],
                    "if-else",
                    "code",
                    source_handle="false",
                    in_iteration=True,
                ),
                _edge(
                    role_node["id"],
                    normalize["id"],
                    role_node["data"]["type"],
                    "code",
                    in_iteration=True,
                ),
                _edge(
                    normalize["id"],
                    result_slot["id"],
                    "code",
                    "variable-aggregator",
                    in_iteration=True,
                ),
                _edge(
                    skip["id"],
                    result_slot["id"],
                    "code",
                    "variable-aggregator",
                    in_iteration=True,
                ),
            ]
        )

    wave_join = _code_node(
        "starship_dag_wave_join",
        "Wave Join / Failure Propagation",
        WAVE_JOIN_CODE,
        [
            _variable(
                "scheduler_state_json",
                ["conversation", "dag_scheduler_state_text"],
            ),
            _variable(
                "current_wave_json",
                ["starship_dag_wave_router", "current_wave_json"],
            ),
            *[
                _variable(
                    f"{role_key}_result",
                    [f"starship_{role_key}_result", "output"],
                )
                for role_key in ROLE_KEYS.values()
            ],
        ],
        {
            "scheduler_state_json": "string",
            "scheduler_status": "string",
            "agent_task_results_text": "string",
            "blocked_tasks_text": "string",
            "scheduler_errors_text": "string",
            "agent_inventory_result_text": "string",
            "agent_forecast_result_text": "string",
            "agent_procurement_result_text": "string",
            "agent_replenishment_result_text": "string",
        },
        1410,
        620,
        parent=True,
        desc="汇合当前波次，传播 FAILED/BLOCKED 并更新调度状态。",
    )
    assign_wave = _assigner_node(
        "starship_assign_wave_state",
        "Persist Wave State",
        [
            _assign_variable(
                "dag_scheduler_state_text",
                ["starship_dag_wave_join", "scheduler_state_json"],
            ),
            _assign_variable(
                "dag_scheduler_status",
                ["starship_dag_wave_join", "scheduler_status"],
            ),
            _assign_variable(
                "agent_task_results_text",
                ["starship_dag_wave_join", "agent_task_results_text"],
            ),
            _assign_variable(
                "dag_blocked_tasks_text",
                ["starship_dag_wave_join", "blocked_tasks_text"],
            ),
            _assign_variable(
                "dag_scheduler_errors_text",
                ["starship_dag_wave_join", "scheduler_errors_text"],
            ),
            _assign_variable(
                "agent_inventory_result_text",
                ["starship_dag_wave_join", "agent_inventory_result_text"],
            ),
            _assign_variable(
                "agent_forecast_result_text",
                ["starship_dag_wave_join", "agent_forecast_result_text"],
            ),
            _assign_variable(
                "agent_procurement_result_text",
                ["starship_dag_wave_join", "agent_procurement_result_text"],
            ),
            _assign_variable(
                "agent_replenishment_result_text",
                ["starship_dag_wave_join", "agent_replenishment_result_text"],
            ),
        ],
        1720,
        620,
        parent=True,
    )

    specialist_pack["data"]["code"] = SPECIALIST_PACK_CODE
    specialist_pack["data"]["desc"] = "从最终 DAG 状态生成专业 Agent 结果包。"
    specialist_pack["data"]["variables"] = [
        _variable(
            "scheduler_state_json",
            ["conversation", "dag_scheduler_state_text"],
        ),
        _variable(
            "scheduler_waves",
            ["starship_task_plan_parser", "execution_waves"],
            "array[object]",
        ),
    ]
    specialist_pack["data"]["outputs"] = {
        "agent_inventory_result_text": {"children": None, "type": "string"},
        "agent_forecast_result_text": {"children": None, "type": "string"},
        "agent_procurement_result_text": {"children": None, "type": "string"},
        "agent_replenishment_result_text": {"children": None, "type": "string"},
        "current_tool_result_text": {"children": None, "type": "string"},
        "scheduler_status": {"children": None, "type": "string"},
        "scheduler_waves_text": {"children": None, "type": "string"},
        "agent_task_results_text": {"children": None, "type": "string"},
        "blocked_tasks_text": {"children": None, "type": "string"},
        "scheduler_errors_text": {"children": None, "type": "string"},
    }
    specialist_pack["position"] = {"x": 5400, "y": 320}
    specialist_pack["positionAbsolute"] = {"x": 5400, "y": 320}

    assign_specialist["position"] = {"x": 5700, "y": 320}
    assign_specialist["positionAbsolute"] = {"x": 5700, "y": 320}
    aggregator["position"] = {"x": 6000, "y": 320}
    aggregator["positionAbsolute"] = {"x": 6000, "y": 320}
    validate_aggregation["position"] = {"x": 6300, "y": 320}
    validate_aggregation["positionAbsolute"] = {"x": 6300, "y": 320}
    trace_finalizer["position"] = {"x": 6600, "y": 140}
    trace_finalizer["positionAbsolute"] = {"x": 6600, "y": 140}
    final_answer["position"] = {"x": 6600, "y": 450}
    final_answer["positionAbsolute"] = {"x": 6600, "y": 450}

    aggregator_prompt = next(
        item
        for item in aggregator["data"]["prompt_template"]
        if item.get("role") == "user"
    )
    aggregator_prompt["text"] = (
        "用户问题：{{#sys.query#}}\n"
        "规划输出：{{#conversation.task_plan_text#}}\n"
        "规划校验：valid={{#conversation.task_plan_valid#}}；"
        "errors={{#conversation.task_plan_errors_text#}}\n"
        "DAG 状态：{{#conversation.dag_scheduler_status#}}\n"
        "调度错误：{{#conversation.dag_scheduler_errors_text#}}\n"
        "专业 Agent 结果：{{#conversation.agent_task_results_text#}}\n"
        "知识库上下文仅用于解释：{{#conversation.knowledge_context_text#}}\n"
        "请保留工具事实、失败、BLOCKED 和 missing_evidence，输出 DecisionSynthesis JSON。"
    )

    owned = MANAGED_NODE_IDS | REMOVED_NODE_IDS | {
        inventory_source_id,
        "starship_inventory_agent",
        "starship_forecast_agent",
        "starship_procurement_agent",
        "starship_replenishment_agent",
        "starship_specialist_result_pack",
        "starship_assign_specialist_results",
        "starship_aggregator_llm",
        "starship_validate_aggregation",
        "starship_trace_finalizer",
        "starship_final_answer",
    }
    graph["nodes"] = [
        node
        for node in graph["nodes"]
        if str(node["id"]) not in owned
    ]
    graph["nodes"].extend(
        [
            trace_initializer,
            init_assigner,
            iteration_node,
            iteration_start,
            wave_router,
            *role_nodes,
            wave_join,
            assign_wave,
            specialist_pack,
            assign_specialist,
            aggregator,
            validate_aggregation,
            trace_finalizer,
            final_answer,
        ]
    )

    upstream_edge_ids = {
        "starship_start-source-starship_extract_params-target",
        "starship_extract_params-source-starship_context_pack_builder-target",
        "starship_knowledge_retrieval-source-starship_knowledge_formatter-target",
        "starship_knowledge_formatter-source-starship_assign_context-target",
        "starship_assign_context-source-starship_planning_llm-target",
        "starship_planning_llm-source-1784000657039-target",
        "1784000657039-source-starship_task_plan_parser-target",
    }
    graph["edges"] = [
        edge
        for edge in graph["edges"]
        if edge.get("id") in upstream_edge_ids
    ]
    graph["edges"].extend(
        [
            _edge(
                "starship_context_pack_builder",
                "starship_trace_initializer",
                "code",
                "tool",
            ),
            _edge(
                "starship_trace_initializer",
                "starship_knowledge_retrieval",
                "tool",
                "knowledge-retrieval",
            ),
            _edge(
                "starship_task_plan_parser",
                "starship_initialize_dag_state",
                "code",
                "assigner",
            ),
            _edge(
                "starship_initialize_dag_state",
                ITERATION_ID,
                "assigner",
                "iteration",
            ),
            _edge(
                "starship_dag_iteration_start",
                "starship_dag_wave_router",
                "iteration-start",
                "code",
                in_iteration=True,
            ),
            *role_edges,
            *[
                _edge(
                    f"starship_{role_key}_result",
                    "starship_dag_wave_join",
                    "variable-aggregator",
                    "code",
                    in_iteration=True,
                )
                for role_key in ROLE_KEYS.values()
            ],
            _edge(
                "starship_dag_wave_join",
                "starship_assign_wave_state",
                "code",
                "assigner",
                in_iteration=True,
            ),
            _edge(
                ITERATION_ID,
                "starship_specialist_result_pack",
                "iteration",
                "code",
            ),
            _edge(
                "starship_specialist_result_pack",
                "starship_assign_specialist_results",
                "code",
                "assigner",
            ),
            _edge(
                "starship_assign_specialist_results",
                "starship_aggregator_llm",
                "assigner",
                "llm",
            ),
            _edge(
                "starship_aggregator_llm",
                "starship_validate_aggregation",
                "llm",
                "tool",
            ),
            _edge(
                "starship_validate_aggregation",
                "starship_final_answer",
                "tool",
                "answer",
            ),
            _edge(
                "starship_validate_aggregation",
                "starship_trace_finalizer",
                "tool",
                "tool",
            ),
        ]
    )

    graph["viewport"] = {"x": -900, "y": 180, "zoom": 0.55}
    DSL_PATH.write_text(
        yaml.safe_dump(
            document,
            allow_unicode=True,
            sort_keys=False,
            width=120,
        ),
        encoding="utf-8",
        newline="\n",
    )


if __name__ == "__main__":
    build()
