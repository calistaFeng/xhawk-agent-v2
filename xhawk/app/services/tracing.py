"""执行追踪采集、脱敏、状态归并与查询服务。"""
from __future__ import annotations

import json
import re
from datetime import UTC, datetime, timedelta
from typing import Any

from ..core.tracing import TraceBuffer
from ..repository.tracing import TraceRepository
from ..schemas.tracing import (
    TraceCompleteRequest,
    TraceEventCreate,
    TraceEventResponse,
    TraceEventSource,
    TraceEventStatus,
    TraceRunCreate,
    TraceRunDetailResponse,
    TraceRunListResponse,
    TraceRunResponse,
    TraceRunStatus,
    TraceStage,
    WorkflowTraceCompleteRequest,
    WorkflowTraceCompleteResponse,
)


class TraceSanitizer:
    """持久化前递归脱敏并限制事件体积。"""

    SENSITIVE_KEYS = {
        "authorization",
        "cookie",
        "connection_string",
        "database_url",
        "dsn",
        "password",
        "secret",
        "secret_key",
        "token",
        "x-api-key",
        "x-trace-token",
    }
    BEARER_PATTERN = re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._~+/=-]+")
    URL_PASSWORD_PATTERN = re.compile(r"(?P<prefix>://[^:/\s]+:)[^@/\s]+@")

    def __init__(self, *, max_payload_bytes: int, preview_rows: int) -> None:
        self._max_payload_bytes = max_payload_bytes
        self._preview_rows = preview_rows

    def sanitize_text(self, value: str) -> str:
        sanitized = self.BEARER_PATTERN.sub("Bearer [REDACTED]", value)
        return self.URL_PASSWORD_PATTERN.sub(r"\g<prefix>[REDACTED]@", sanitized)

    def sanitize_mapping(self, value: dict[str, Any]) -> tuple[dict[str, Any], bool]:
        sanitized = self._sanitize(value)
        assert isinstance(sanitized, dict)
        truncated = self._truncate_lists(sanitized)
        encoded = json.dumps(truncated, ensure_ascii=False, default=str).encode("utf-8")
        if len(encoded) <= self._max_payload_bytes:
            return truncated, truncated != sanitized
        preview_size = max(256, self._max_payload_bytes // 2)
        return {
            "_truncated": True,
            "_original_size_bytes": len(encoded),
            "preview": self.sanitize_text(str(truncated))[:preview_size],
        }, True

    def sanitize_list(self, value: list[Any]) -> tuple[list[Any], bool]:
        sanitized = self._sanitize(value)
        assert isinstance(sanitized, list)
        if len(sanitized) <= self._preview_rows:
            return sanitized, False
        return [*sanitized[: self._preview_rows], {"_truncated_items": len(sanitized) - self._preview_rows}], True

    def _sanitize(self, value: Any, *, key: str | None = None) -> Any:
        if key and self._is_sensitive_key(key):
            return "[REDACTED]"
        if isinstance(value, dict):
            return {str(item_key): self._sanitize(item_value, key=str(item_key)) for item_key, item_value in value.items()}
        if isinstance(value, list):
            return [self._sanitize(item) for item in value]
        if isinstance(value, tuple):
            return [self._sanitize(item) for item in value]
        if isinstance(value, str):
            return self.sanitize_text(value)
        if value is None or isinstance(value, (bool, int, float)):
            return value
        return self.sanitize_text(str(value))

    def _truncate_lists(self, value: dict[str, Any]) -> dict[str, Any]:
        def visit(item: Any) -> Any:
            if isinstance(item, dict):
                return {key: visit(child) for key, child in item.items()}
            if isinstance(item, list):
                children = [visit(child) for child in item[: self._preview_rows]]
                if len(item) > self._preview_rows:
                    children.append({"_truncated_items": len(item) - self._preview_rows})
                return children
            return item

        result = visit(value)
        assert isinstance(result, dict)
        return result

    def _is_sensitive_key(self, key: str) -> bool:
        normalized = key.casefold().replace("-", "_")
        return normalized in {item.replace("-", "_") for item in self.SENSITIVE_KEYS} or any(
            marker in normalized for marker in ("password", "secret", "token", "authorization", "cookie")
        )


class TraceService:
    """Trace API 与请求级事件缓冲的统一业务入口。"""

    def __init__(self, repository: TraceRepository, sanitizer: TraceSanitizer) -> None:
        self._repository = repository
        self._sanitizer = sanitizer

    async def create_run(self, payload: TraceRunCreate) -> TraceRunResponse:
        clean_query = self._sanitizer.sanitize_text(payload.user_query)
        clean_attributes, _ = self._sanitizer.sanitize_mapping(payload.attributes)
        return await self._repository.create_run(
            payload.model_copy(update={"user_query": clean_query, "attributes": clean_attributes})
        )

    async def add_events(self, trace_id: str, events: list[TraceEventCreate]) -> list[TraceEventResponse]:
        if await self._repository.get_run(trace_id) is None:
            await self.create_run(TraceRunCreate(trace_id=trace_id, dify_workflow_run_id=None))
        sanitized = [self._sanitize_event(event) for event in events]
        return await self._repository.append_events(trace_id, sanitized)

    async def flush_buffer(self, buffer: TraceBuffer) -> list[TraceEventResponse]:
        return await self.add_events(buffer.trace_id, buffer.events)

    async def complete_run(self, trace_id: str, payload: TraceCompleteRequest) -> TraceRunResponse | None:
        events = await self._repository.get_events(trace_id)
        status = payload.status or self._derive_status(events)
        summary, _ = self._sanitizer.sanitize_mapping(payload.summary)
        return await self._repository.update_run(
            trace_id,
            status=status,
            intent=payload.intent,
            summary=summary,
            completed_at=payload.completed_at or datetime.now(UTC),
        )

    async def get_detail(self, trace_id: str) -> TraceRunDetailResponse | None:
        run = await self._repository.get_run(trace_id)
        if run is None:
            return None
        return TraceRunDetailResponse(run=run, events=await self._repository.get_events(trace_id))

    async def list_runs(
        self,
        *,
        status: TraceRunStatus | None,
        query: str | None,
        limit: int,
        offset: int,
    ) -> TraceRunListResponse:
        items, total = await self._repository.list_runs(
            status=status,
            query=query,
            limit=limit,
            offset=offset,
        )
        return TraceRunListResponse(items=items, total=total, limit=limit, offset=offset)

    async def cleanup(self, retention_days: int) -> int:
        cutoff = datetime.now(UTC) - timedelta(days=retention_days)
        return await self._repository.delete_before(cutoff)

    async def complete_workflow(
        self,
        payload: WorkflowTraceCompleteRequest,
        *,
        trace_ui_base_url: str,
    ) -> WorkflowTraceCompleteResponse:
        """把 Dify 关键节点输出归一化为里程碑事件并完成运行。"""
        planning = self._parse_jsonish(payload.planning_output)
        planning_validation = self._parse_jsonish(payload.planning_validation)
        aggregation = self._parse_jsonish(payload.aggregation_output)
        aggregation_validation = self._parse_jsonish(payload.aggregation_validation)
        scheduler_waves = self._parse_jsonish_value(payload.scheduler_waves)
        agent_task_results = self._parse_jsonish_value(payload.agent_task_results)
        blocked_tasks = self._parse_jsonish_value(payload.blocked_tasks)
        scheduler_errors = self._parse_jsonish_value(payload.scheduler_errors)
        await self.create_run(
            TraceRunCreate(
                trace_id=payload.trace_id,
                dify_workflow_run_id=payload.dify_workflow_run_id,
                tenant_id=payload.tenant_id,
                user_query=payload.user_query,
            )
        )
        events: list[TraceEventCreate] = []
        intent = planning.get("intent", {}) if isinstance(planning.get("intent"), dict) else {}
        if intent:
            events.append(
                self._workflow_event(
                    "dify:intent",
                    TraceStage.INTENT,
                    "INTENT_RECOGNIZED",
                    "Starship Intent Recognition",
                    output=intent,
                )
            )
        if planning:
            events.append(
                self._workflow_event(
                    "dify:plan",
                    TraceStage.PLAN,
                    "PLAN_CREATED",
                    "Starship Planning LLM",
                    output=planning,
                )
            )
        if planning_validation:
            events.append(
                self._workflow_event(
                    "dify:plan-validation",
                    TraceStage.VALIDATE,
                    "PLAN_VALIDATED",
                    "Validate Task Plan",
                    output=planning_validation,
                    status=self._validation_status(planning_validation),
                )
            )
        if payload.scheduler_status or scheduler_waves or blocked_tasks or scheduler_errors:
            scheduler_output = {
                "status": payload.scheduler_status,
                "waves": scheduler_waves,
                "blocked_tasks": blocked_tasks,
                "errors": scheduler_errors,
            }
            events.append(
                self._workflow_event(
                    "dify:dag-scheduler",
                    TraceStage.PLAN,
                    "DAG_SCHEDULED",
                    "Starship DAG Scheduler",
                    output=scheduler_output,
                    status=self._scheduler_status(payload.scheduler_status, scheduler_errors),
                )
            )
        agent_outputs = [
            ("inventory", "库存通", "inventory_analyze", payload.inventory_output),
            ("forecast", "远见者", "forecast_analysis", payload.forecast_output),
            ("procurement", "采购通", "procurement_analysis", payload.procurement_output),
            ("replenishment", "补给通 L4", "diagnose_l4", payload.replenishment_output),
            ("batch", "补给通 L5", "diagnose_l5", payload.batch_output),
            ("simulation", "仿真沙箱", "run_simulation", payload.simulation_output),
        ]
        active_agents: list[str] = []
        tools: list[str] = []
        missing_evidence: list[Any] = []
        if isinstance(agent_task_results, list):
            for index, task_result in enumerate(agent_task_results):
                if not isinstance(task_result, dict):
                    continue
                task_id = str(task_result.get("task_id") or index)
                agent_name = str(task_result.get("agent") or "unknown")
                result_status = str(task_result.get("status") or "SUCCESS").upper()
                tools_used = [str(item) for item in task_result.get("tools_used", []) if item]
                if result_status not in {"BLOCKED", "SKIPPED"}:
                    active_agents.append(agent_name)
                tools.extend(tools_used)
                missing = self._collect_missing_evidence(task_result)
                missing_evidence.extend(missing)
                events.append(
                    self._workflow_event(
                        f"dify:agent-task:{task_id}",
                        TraceStage.AGENT,
                        f"AGENT_{result_status}",
                        agent_name,
                        output=task_result,
                        status=self._agent_task_status(result_status),
                        attributes={"task_id": task_id, "tools_used": tools_used},
                    )
                )
        else:
            for key, agent_name, tool_name, raw_output in agent_outputs:
                output = self._parse_jsonish(raw_output)
                if not output:
                    continue
                active_agents.append(agent_name)
                tools.append(tool_name)
                missing = self._collect_missing_evidence(output)
                missing_evidence.extend(missing)
                events.append(
                    self._workflow_event(
                        f"dify:agent:{key}",
                        TraceStage.AGENT,
                        "AGENT_COMPLETED",
                        agent_name,
                        output=output,
                        status=TraceEventStatus.WARNING if missing else TraceEventStatus.SUCCESS,
                        attributes={"tool": tool_name},
                    )
                )
        if aggregation:
            events.append(
                self._workflow_event(
                    "dify:aggregation",
                    TraceStage.AGGREGATE,
                    "AGGREGATION_COMPLETED",
                    "Starship Aggregator LLM",
                    output=aggregation,
                )
            )
        if aggregation_validation:
            events.append(
                self._workflow_event(
                    "dify:aggregation-validation",
                    TraceStage.VALIDATE,
                    "AGGREGATION_VALIDATED",
                    "Validate Aggregation",
                    output=aggregation_validation,
                    status=self._validation_status(aggregation_validation),
                )
            )
        trace_url = f"{trace_ui_base_url.rstrip('/')}/{payload.trace_id}"
        events.append(
            self._workflow_event(
                "dify:answer",
                TraceStage.ANSWER,
                "ANSWER_GENERATED",
                "Final Answer",
                output={"aggregation": aggregation, "trace_url": trace_url},
            )
        )
        await self.add_events(payload.trace_id, events)
        evidence = self._aggregation_evidence(aggregation)
        summary = {
            "agents": self._deduplicate(active_agents),
            "tools": self._deduplicate(tools),
            "key_evidence": evidence,
            "missing_evidence": self._deduplicate(missing_evidence),
            "scheduler_status": payload.scheduler_status,
            "scheduler_waves": scheduler_waves,
            "blocked_tasks": blocked_tasks,
            "scheduler_errors": scheduler_errors,
        }
        intent_name = str(intent.get("primary_intent") or intent.get("intent_level") or "") or None
        run = await self.complete_run(
            payload.trace_id,
            TraceCompleteRequest(intent=intent_name, summary=summary),
        )
        if run is None:
            raise RuntimeError(f"Trace run disappeared during completion: {payload.trace_id}")
        summary_markdown = self._summary_markdown(run, summary, trace_url)
        return WorkflowTraceCompleteResponse(
            trace_id=payload.trace_id,
            status=run.status,
            trace_url=trace_url,
            summary_markdown=summary_markdown,
            event_count=run.event_count,
        )

    def _sanitize_event(self, event: TraceEventCreate) -> TraceEventCreate:
        input_payload, input_truncated = self._sanitizer.sanitize_mapping(event.input)
        output_payload, output_truncated = self._sanitizer.sanitize_mapping(event.output)
        evidence_refs, evidence_truncated = self._sanitizer.sanitize_list(event.evidence_refs)
        error_payload = None
        error_truncated = False
        if event.error is not None:
            error_payload, error_truncated = self._sanitizer.sanitize_mapping(event.error)
        attributes, attributes_truncated = self._sanitizer.sanitize_mapping(event.attributes)
        if any((input_truncated, output_truncated, evidence_truncated, error_truncated, attributes_truncated)):
            attributes["trace_payload_truncated"] = True
        return event.model_copy(
            update={
                "input": input_payload,
                "output": output_payload,
                "evidence_refs": evidence_refs,
                "error": error_payload,
                "attributes": attributes,
            }
        )

    @staticmethod
    def _derive_status(events: list[TraceEventResponse]) -> TraceRunStatus:
        if not events:
            return TraceRunStatus.TRACE_INCOMPLETE
        has_answer = any(event.stage == TraceStage.ANSWER and event.status == TraceEventStatus.SUCCESS for event in events)
        has_error = any(event.status == TraceEventStatus.ERROR for event in events)
        has_warning = any(event.status == TraceEventStatus.WARNING for event in events)
        if has_error and not has_answer:
            return TraceRunStatus.FAILED
        if has_error or has_warning:
            return TraceRunStatus.PARTIAL
        return TraceRunStatus.COMPLETED

    @staticmethod
    def _parse_jsonish(value: Any) -> dict[str, Any]:
        if isinstance(value, dict):
            return value
        if isinstance(value, str) and value.strip():
            try:
                parsed = json.loads(value)
            except json.JSONDecodeError:
                return {"text": value}
            return parsed if isinstance(parsed, dict) else {"value": parsed}
        return {}

    @staticmethod
    def _parse_jsonish_value(value: Any) -> Any:
        if isinstance(value, str):
            if not value.strip():
                return None
            try:
                return json.loads(value)
            except json.JSONDecodeError:
                return value
        return value

    @staticmethod
    def _workflow_event(
        client_event_id: str,
        stage: TraceStage,
        event_type: str,
        name: str,
        *,
        output: dict[str, Any],
        status: TraceEventStatus = TraceEventStatus.SUCCESS,
        attributes: dict[str, Any] | None = None,
    ) -> TraceEventCreate:
        return TraceEventCreate(
            client_event_id=client_event_id,
            parent_event_id=None,
            source=TraceEventSource.DIFY,
            stage=stage,
            event_type=event_type,
            name=name,
            status=status,
            output=output,
            duration_ms=None,
            attributes=attributes or {},
        )

    @staticmethod
    def _validation_status(output: dict[str, Any]) -> TraceEventStatus:
        if output.get("valid") is False or output.get("errors"):
            return TraceEventStatus.ERROR
        if output.get("warnings"):
            return TraceEventStatus.WARNING
        return TraceEventStatus.SUCCESS

    @staticmethod
    def _scheduler_status(status: str, errors: Any) -> TraceEventStatus:
        normalized = status.upper()
        if normalized in {"FAILED", "INVALID_PLAN", "DEADLOCK"} or errors:
            return TraceEventStatus.ERROR
        if normalized == "PARTIAL":
            return TraceEventStatus.WARNING
        return TraceEventStatus.SUCCESS

    @staticmethod
    def _agent_task_status(status: str) -> TraceEventStatus:
        if status == "FAILED":
            return TraceEventStatus.ERROR
        if status in {"PARTIAL", "BLOCKED", "SKIPPED"}:
            return TraceEventStatus.WARNING
        return TraceEventStatus.SUCCESS

    @classmethod
    def _collect_missing_evidence(cls, value: Any) -> list[Any]:
        found: list[Any] = []
        if isinstance(value, dict):
            for key, child in value.items():
                if key == "missing_evidence" and isinstance(child, list):
                    found.extend(child)
                else:
                    found.extend(cls._collect_missing_evidence(child))
        elif isinstance(value, list):
            for child in value:
                found.extend(cls._collect_missing_evidence(child))
        return found

    @staticmethod
    def _aggregation_evidence(aggregation: dict[str, Any]) -> list[Any]:
        synthesis = aggregation.get("decision_synthesis", {})
        if not isinstance(synthesis, dict):
            return []
        reason_card = synthesis.get("reason_card", {})
        if not isinstance(reason_card, dict):
            return []
        evidence = reason_card.get("evidence_chain", [])
        return list(evidence) if isinstance(evidence, list) else []

    @staticmethod
    def _deduplicate(values: list[Any]) -> list[Any]:
        unique: list[Any] = []
        seen: set[str] = set()
        for value in values:
            marker = json.dumps(value, ensure_ascii=False, sort_keys=True, default=str)
            if marker not in seen:
                seen.add(marker)
                unique.append(value)
        return unique

    @staticmethod
    def _summary_markdown(run: TraceRunResponse, summary: dict[str, Any], trace_url: str) -> str:
        agents = "、".join(str(item) for item in summary.get("agents", [])) or "无"
        tools = "、".join(str(item) for item in summary.get("tools", [])) or "无"
        missing_count = len(summary.get("missing_evidence", []))
        return (
            "### 本次分析过程\n"
            f"- 识别意图：{run.intent or '未归一化'}\n"
            f"- 执行状态：{run.status.value}\n"
            f"- 参与 Agent：{agents}\n"
            f"- 调用能力：{tools}\n"
            f"- 证据缺口：{missing_count} 项\n"
            f"- [查看运行详情]({trace_url})\n"
            f"- Trace ID：`{run.trace_id}`"
        )
