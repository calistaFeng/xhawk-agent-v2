from __future__ import annotations

from time import perf_counter
from typing import Any

from fastapi import APIRouter
from pydantic import ValidationError

from app.core.tracing import trace_recorder
from app.schemas.tracing import TraceEventSource, TraceEventStatus, TraceStage

from ..schemas import (
    AggregationOutput,
    ConflictResolution,
    IntentRecognition,
    PlanningOutput,
    ValidateSkillOutputRequest,
    ValidateSkillOutputResponse,
)
from ..services import AgentRegistryService, load_default_agent_registry

FORBIDDEN_TOOL_KEYWORDS = ("sql", "ngql", "cypher", "raw_query", "query_raw")

LEVEL_REQUIRED_TOOLS = {
    "L1": {"inventory_analyze"},
    "L2": {"inventory_analyze"},
    "L3": {"inventory_analyze"},
    "L4": {"diagnose_l4"},
    "L5": {"diagnose_l5"},
    "SIM": {"run_simulation"},
    "ACTION": {"submit_actions"},
}

PRIMARY_INTENT_LEVELS = {
    "global_inventory_health": {"L1"},
    "category_inventory_risk": {"L2"},
    "sku_inventory_risk": {"L3"},
    "demand_forecast_explanation": {"L3", "EXPLAIN"},
    "procurement_intervention": {"L3", "ACTION"},
    "replenishment_decision": {"L4"},
    "batch_fefo_check": {"L5"},
    "simulation_what_if": {"SIM"},
    "action_submission": {"ACTION"},
    "ontology_or_rule_explanation": {"EXPLAIN"},
}


def create_router() -> APIRouter:
    """创建星航者 Skill 输出校验 API 路由。
    A 路线中，星航者智能执行发生在 Dify 的 Planning LLM 和 Aggregator LLM。
    FastAPI 不做规划、不做收敛，只校验 LLM 输出能否进入下一步 Workflow。
    """
    router = APIRouter(prefix="/api/v1/agent", tags=["agent"])

    @router.post("/validate-skill-output", response_model=ValidateSkillOutputResponse)
    def validate_skill_output(payload: ValidateSkillOutputRequest) -> ValidateSkillOutputResponse:
        trace_recorder.bind(payload.trace_id)
        started_at = perf_counter()
        errors: list[str] = []
        warnings: list[str] = []

        try:
            registry = load_default_agent_registry()
            if payload.skill_name == "intent_recognition":
                intent = _validate_intent_recognition(payload.output)
                warnings.extend(_intent_warnings(intent))
            elif payload.skill_name == "goal_decomposition":
                planning = PlanningOutput.model_validate(payload.output)
                errors.extend(_planning_errors(planning, registry))
                warnings.extend(_planning_warnings(planning, registry))
            elif payload.skill_name == "conflict_resolution":
                _validate_conflict_resolution(payload.output)
            elif payload.skill_name == "strategy_ranking":
                aggregation = AggregationOutput.model_validate(payload.output)
                errors.extend(_aggregation_errors(aggregation, registry))
                warnings.extend(_aggregation_warnings(aggregation))
        except ValidationError as exc:
            errors.extend(_format_validation_errors(exc))

        result = ValidateSkillOutputResponse(valid=not errors, errors=errors, warnings=warnings)
        trace_recorder.record(
            source=TraceEventSource.FASTAPI,
            stage=TraceStage.VALIDATE,
            event_type="SKILL_OUTPUT_VALIDATED",
            name=payload.skill_name,
            status=(
                TraceEventStatus.ERROR
                if errors
                else TraceEventStatus.WARNING
                if warnings
                else TraceEventStatus.SUCCESS
            ),
            input={"skill_name": payload.skill_name, "output": payload.output},
            output=result.model_dump(mode="json"),
            error={"type": "SkillValidationError", "messages": errors} if errors else None,
            duration_ms=int((perf_counter() - started_at) * 1000),
        )
        return result

    return router


def _validate_intent_recognition(output: dict[str, Any]) -> IntentRecognition:
    if "intent" in output and isinstance(output["intent"], dict):
        return IntentRecognition.model_validate(output["intent"])
    return IntentRecognition.model_validate(output)


def _validate_conflict_resolution(output: dict[str, Any]) -> ConflictResolution:
    if "conflict_resolution" in output and isinstance(output["conflict_resolution"], dict):
        return ConflictResolution.model_validate(output["conflict_resolution"])
    return ConflictResolution.model_validate(output)


def _intent_warnings(output: IntentRecognition) -> list[str]:
    warnings: list[str] = []

    if output.requires_clarification and not output.clarification_question.strip():
        warnings.append("requires_clarification=true 但 clarification_question 为空。")

    if output.primary_intent:
        expected_levels = PRIMARY_INTENT_LEVELS.get(output.primary_intent, set())
        if expected_levels and output.intent_level not in expected_levels:
            warnings.append(
                f"primary_intent={output.primary_intent} 与 intent_level={output.intent_level} 不匹配。"
            )

    if output.intent_level in {"L4", "L5", "SIM"} and "sku_ids" in output.missing_slots:
        warnings.append(f"intent_level={output.intent_level} 但缺少 sku_ids，建议先澄清或回退到库存诊断。")

    if output.intent_level == "ACTION" and "action_ids" in output.missing_slots:
        warnings.append("ACTION 意图缺少 action_ids，不能直接进入动作提交。")

    return warnings


def _planning_errors(output: PlanningOutput, registry: AgentRegistryService) -> list[str]:
    errors: list[str] = []
    subtasks = output.task_plan.subtasks
    task_ids = {task.task_id for task in subtasks}
    all_tools = {tool for task in subtasks for tool in task.required_tools}

    known_tools = registry.known_tool_names()
    unknown_tools = sorted(tool for tool in all_tools if tool not in known_tools)
    if unknown_tools:
        errors.append(f"TaskPlan.required_tools 包含 Agent Registry 未登记工具：{', '.join(unknown_tools)}。")

    forbidden_tools = sorted(
        tool for tool in all_tools if any(keyword in tool.lower() for keyword in FORBIDDEN_TOOL_KEYWORDS)
    )
    if forbidden_tools:
        errors.append(f"TaskPlan.required_tools 包含未治理自由查询工具：{', '.join(forbidden_tools)}。")

    for task in subtasks:
        agent = registry.get_by_name(task.assigned_agent)
        if agent is None:
            errors.append(f"{task.task_id}.assigned_agent 未登记在 Agent Registry：{task.assigned_agent}。")
        else:
            disallowed_tools = sorted(tool for tool in task.required_tools if tool not in set(agent.tool_whitelist))
            if disallowed_tools:
                allowed = ", ".join(agent.tool_whitelist) if agent.tool_whitelist else "无"
                errors.append(
                    f"{task.task_id}.required_tools 越过 {task.assigned_agent} 工具白名单："
                    f"{', '.join(disallowed_tools)}；允许工具：{allowed}。"
                )

        missing_dependencies = sorted(dep for dep in task.depends_on if dep not in task_ids)
        if missing_dependencies:
            errors.append(f"{task.task_id}.depends_on 引用了不存在的任务：{', '.join(missing_dependencies)}。")

    if output.intent.requires_clarification and not output.intent.clarification_question.strip():
        errors.append("requires_clarification=true 但 clarification_question 为空。")

    return errors


def _planning_warnings(output: PlanningOutput, registry: AgentRegistryService) -> list[str]:
    warnings: list[str] = []
    subtasks = output.task_plan.subtasks
    all_tools = {tool for task in subtasks for tool in task.required_tools}

    if not subtasks:
        warnings.append("TaskPlan.subtasks 为空，Dify Workflow 无法路由到专业 Agent。")

    if output.intent.requires_action and not any(task.assigned_agent == "知行者" for task in subtasks):
        warnings.append("requires_action=true 但 TaskPlan 未分派知行者。")

    if "知行者" not in output.task_plan.execution_gate:
        warnings.append("execution_gate 未明确声明动作建议必须交给知行者二次确认。")

    if any(task.assigned_agent == "远见者" for task in subtasks) and not output.intent.requires_forecast:
        warnings.append("TaskPlan 分派了远见者，但 intent.requires_forecast=false。")

    for task in subtasks:
        agent = registry.get_by_name(task.assigned_agent)
        if agent and agent.status == "handoff_only" and task.required_tools:
            warnings.append(
                f"{task.task_id}.assigned_agent={task.assigned_agent} 当前状态为 handoff_only，"
                "只能作为转交目标，不应在当前阶段描述为已执行事实来源。"
            )
        if agent and agent.status in {"planned", "disabled"}:
            warnings.append(
                f"{task.task_id}.assigned_agent={task.assigned_agent} 当前状态为 {agent.status}，"
                "不能作为当前可执行 Agent。"
            )

    required_tools = LEVEL_REQUIRED_TOOLS.get(output.intent.intent_level, set())
    missing_tools = sorted(required_tools - all_tools)
    if missing_tools and output.intent.intent_level != "EXPLAIN":
        warnings.append(
            f"intent_level={output.intent.intent_level} 但 TaskPlan 缺少建议工具：{', '.join(missing_tools)}。"
        )

    if output.intent.primary_intent:
        expected_levels = PRIMARY_INTENT_LEVELS.get(output.intent.primary_intent, set())
        if expected_levels and output.intent.intent_level not in expected_levels:
            warnings.append(
                f"primary_intent={output.intent.primary_intent} 与 intent_level={output.intent.intent_level} 不匹配。"
            )

    if output.intent.intent_level == "EXPLAIN" and any(tool != "semantic_query" for tool in all_tools):
        warnings.append("EXPLAIN 意图不应调用诊断、仿真或执行工具；仅允许语义解释类工具。")

    if output.intent.intent_level in {"L4", "L5", "SIM"} and "sku_ids" in output.intent.missing_slots:
        warnings.append(f"intent_level={output.intent.intent_level} 但缺少 sku_ids，建议先澄清或回退到库存诊断。")

    if output.intent.intent_level == "ACTION" and "action_ids" in output.intent.missing_slots:
        warnings.append("ACTION 意图缺少 action_ids，不能直接进入动作提交。")

    if not output.task_plan.react_trace:
        warnings.append("TaskPlan.react_trace 为空，缺少规划型 ReAct 审计轨迹。")

    if any(not task.routing_reason.strip() for task in subtasks):
        warnings.append("部分 Subtask.routing_reason 为空，后续难以审计 Agent 路由依据。")

    return warnings


def _aggregation_errors(output: AggregationOutput, registry: AgentRegistryService) -> list[str]:
    errors: list[str] = []
    for item in output.decision_synthesis.reason_card.evidence_chain:
        agent = registry.get_by_name(item.agent)
        if agent is None:
            errors.append(f"reason_card.evidence_chain 包含未登记 Agent：{item.agent}。")
            continue
        if agent.status in {"handoff_only", "planned", "disabled"}:
            errors.append(
                f"reason_card.evidence_chain 把 {item.agent} 当作已执行事实来源，"
                f"但该 Agent 当前状态为 {agent.status}。"
            )
    return errors


def _aggregation_warnings(output: AggregationOutput) -> list[str]:
    warnings: list[str] = []
    reason_card = output.decision_synthesis.reason_card

    if not reason_card.evidence_chain:
        warnings.append("reason_card.evidence_chain 为空，最终回答缺少专业 Agent 证据来源。")

    if "知行者" not in output.decision_synthesis.handoff_to and _looks_action_strategy(
        output.decision_synthesis.recommended_strategy
    ):
        warnings.append("推荐策略包含动作倾向，但 handoff_to 未交给知行者。")

    text = " ".join(
        [
            output.decision_synthesis.recommended_strategy,
            reason_card.conclusion,
            reason_card.final_next_step,
        ]
    )
    if "SUBMITTED" in text and any(term in text for term in ["执行完成", "已完成", "已生效"]):
        warnings.append("输出可能把 SUBMITTED 解释为业务已执行完成，请修正执行状态边界。")

    return warnings


def _looks_action_strategy(text: str) -> bool:
    return any(keyword in text for keyword in ["提交", "调拨", "促销", "停采", "减采", "参数调整", "执行"])


def _format_validation_errors(exc: ValidationError) -> list[str]:
    errors: list[str] = []
    for item in exc.errors():
        location = ".".join(str(part) for part in item.get("loc", ()))
        message = item.get("msg", "Invalid value")
        errors.append(f"{location}: {message}" if location else str(message))
    return errors
