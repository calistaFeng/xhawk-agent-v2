from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.v1.endpoints.traces import create_router
from app.api.v1.tracing_middleware import TraceMiddleware
from app.core.config import Settings
from app.core.tracing import trace_recorder
from app.repository.tracing import InMemoryTraceRepository
from app.schemas.tracing import (
    TraceCompleteRequest,
    TraceEventCreate,
    TraceEventResponse,
    TraceEventSource,
    TraceEventStatus,
    TraceRunCreate,
    TraceRunDetailResponse,
    TraceRunResponse,
    TraceRunStatus,
    TraceStage,
    WorkflowTraceCompleteRequest,
    WorkflowTraceCompleteResponse,
)
from app.services.tracing import TraceSanitizer, TraceService


def build_service(*, max_payload_bytes: int = 4096, preview_rows: int = 2) -> TraceService:
    return TraceService(
        InMemoryTraceRepository(),
        TraceSanitizer(max_payload_bytes=max_payload_bytes, preview_rows=preview_rows),
    )


def event(
    client_event_id: str,
    *,
    stage: TraceStage = TraceStage.TOOL,
    status: TraceEventStatus = TraceEventStatus.SUCCESS,
) -> TraceEventCreate:
    return TraceEventCreate(
        client_event_id=client_event_id,
        parent_event_id=None,
        source=TraceEventSource.FASTAPI,
        stage=stage,
        event_type="TEST_EVENT",
        name="test_tool",
        status=status,
        duration_ms=None,
    )


def test_trace_sanitizer_redacts_nested_secrets_and_truncates_rows() -> None:
    sanitizer = TraceSanitizer(max_payload_bytes=4096, preview_rows=2)

    payload, truncated = sanitizer.sanitize_mapping(
        {
            "authorization": "Bearer top-secret",
            "nested": {"database_url": "postgresql://user:password@localhost/db"},
            "rows": [{"id": 1}, {"id": 2}, {"id": 3}],
        }
    )

    assert payload["authorization"] == "[REDACTED]"
    assert payload["nested"]["database_url"] == "[REDACTED]"
    assert payload["rows"] == [{"id": 1}, {"id": 2}, {"_truncated_items": 1}]
    assert truncated is True


def test_trace_service_is_idempotent_and_derives_partial_status() -> None:
    async def run() -> tuple[list[TraceEventResponse], TraceRunResponse | None, TraceRunDetailResponse | None]:
        service = build_service()
        trace_id = "tr_idempotent_123"
        await service.create_run(
            TraceRunCreate(trace_id=trace_id, dify_workflow_run_id=None, user_query="库存异常")
        )
        first = await service.add_events(trace_id, [event("tool-1"), event("tool-1")])
        await service.add_events(
            trace_id,
            [event("warning-1", stage=TraceStage.AGENT, status=TraceEventStatus.WARNING)],
        )
        completed = await service.complete_run(trace_id, TraceCompleteRequest(intent="inventory_analysis"))
        detail = await service.get_detail(trace_id)
        return first, completed, detail

    first, completed, detail = asyncio.run(run())

    assert len(first) == 1
    assert completed is not None
    assert completed.status == TraceRunStatus.PARTIAL
    assert detail is not None
    assert [item.sequence for item in detail.events] == [1, 2]


def test_trace_cleanup_removes_only_expired_runs() -> None:
    async def run() -> tuple[int, TraceRunDetailResponse | None, TraceRunDetailResponse | None]:
        repository = InMemoryTraceRepository()
        service = TraceService(repository, TraceSanitizer(max_payload_bytes=4096, preview_rows=10))
        await service.create_run(
            TraceRunCreate(
                trace_id="tr_expired_123",
                dify_workflow_run_id=None,
                started_at=datetime.now(UTC) - timedelta(days=31),
            )
        )
        await service.create_run(TraceRunCreate(trace_id="tr_current_123", dify_workflow_run_id=None))
        deleted = await service.cleanup(30)
        return deleted, await service.get_detail("tr_expired_123"), await service.get_detail("tr_current_123")

    deleted, expired, current = asyncio.run(run())
    assert deleted == 1
    assert expired is None
    assert current is not None


def test_idempotent_create_enriches_auto_created_run_metadata() -> None:
    async def run() -> TraceRunDetailResponse | None:
        service = build_service()
        await service.add_events("tr_enrich_123", [event("auto-event")])
        await service.create_run(
            TraceRunCreate(
                trace_id="tr_enrich_123",
                dify_workflow_run_id="dify-run-1",
                user_query="补齐用户问题",
            )
        )
        return await service.get_detail("tr_enrich_123")

    detail = asyncio.run(run())
    assert detail is not None
    assert detail.run.user_query == "补齐用户问题"
    assert detail.run.dify_workflow_run_id == "dify-run-1"


def test_trace_api_enforces_configured_tokens_and_exports_detail() -> None:
    service = build_service()
    app = FastAPI()
    app.include_router(
        create_router(
            service,
            Settings(trace_write_token="write-token", trace_read_token="read-token"),
        )
    )
    client = TestClient(app)

    unauthorized = client.post("/api/v1/traces/runs", json={"trace_id": "tr_api_123456"})
    created = client.post(
        "/api/v1/traces/runs",
        headers={"X-Trace-Token": "write-token"},
        json={"trace_id": "tr_api_123456", "user_query": "检查库存"},
    )
    added = client.post(
        "/api/v1/traces/tr_api_123456/events",
        headers={"X-Trace-Token": "write-token"},
        json={
            "events": [
                {
                    "client_event_id": "answer-1",
                    "source": "dify",
                    "stage": "answer",
                    "event_type": "ANSWER_GENERATED",
                    "name": "Starship Answer",
                    "status": "success",
                }
            ]
        },
    )
    completed = client.post(
        "/api/v1/traces/tr_api_123456/complete",
        headers={"X-Trace-Token": "write-token"},
        json={"intent": "inventory_analysis"},
    )
    exported = client.get(
        "/api/v1/traces/tr_api_123456/export",
        headers={"X-Trace-Token": "read-token"},
    )

    assert unauthorized.status_code == 401
    assert created.status_code == 201
    assert added.status_code == 200
    assert completed.json()["status"] == "COMPLETED"
    assert exported.status_code == 200
    assert exported.headers["content-disposition"] == 'attachment; filename="tr_api_123456.json"'
    assert exported.json()["events"][0]["event_type"] == "ANSWER_GENERATED"


def test_trace_middleware_propagates_id_and_persists_buffered_events() -> None:
    repository = InMemoryTraceRepository()
    service = TraceService(repository, TraceSanitizer(max_payload_bytes=4096, preview_rows=10))
    app = FastAPI()
    app.add_middleware(TraceMiddleware, trace_service=service)

    @app.get("/work")
    def work() -> dict[str, str]:
        trace_recorder.record(
            source=TraceEventSource.TOOL,
            stage=TraceStage.TOOL,
            event_type="TOOL_CALLED",
            name="inventory_analyze",
        )
        return {"status": "ok"}

    client = TestClient(app)
    response = client.get("/work", headers={"X-Trace-ID": "tr_middleware_123"})
    repeated = client.get("/work", headers={"X-Trace-ID": "tr_middleware_123"})

    assert response.status_code == 200
    assert repeated.status_code == 200
    assert response.headers["X-Trace-ID"] == "tr_middleware_123"
    assert [item.event_type for item in repository.events["tr_middleware_123"]] == [
        "REQUEST_STARTED",
        "TOOL_CALLED",
        "REQUEST_COMPLETED",
    ] * 2


def test_trace_middleware_does_not_break_business_when_store_fails() -> None:
    class FailingTraceService:
        async def flush_buffer(self, _buffer: object) -> None:
            raise RuntimeError("trace store unavailable")

    app = FastAPI()
    app.add_middleware(TraceMiddleware, trace_service=FailingTraceService())  # type: ignore[arg-type]

    @app.get("/business")
    def business() -> dict[str, str]:
        return {"status": "ok"}

    response = TestClient(app).get("/business")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
    assert response.headers["X-Trace-ID"].startswith("tr_")


def test_trace_middleware_completes_standalone_request() -> None:
    repository = InMemoryTraceRepository()
    service = TraceService(repository, TraceSanitizer(max_payload_bytes=4096, preview_rows=10))
    app = FastAPI()
    app.add_middleware(TraceMiddleware, trace_service=service)

    @app.get("/standalone")
    def standalone() -> dict[str, str]:
        return {"status": "ok"}

    response = TestClient(app).get("/standalone")
    trace_id = response.headers["X-Trace-ID"]

    assert repository.runs[trace_id].status == TraceRunStatus.COMPLETED


def test_trace_middleware_excludes_health_and_schema_paths() -> None:
    repository = InMemoryTraceRepository()
    service = TraceService(repository, TraceSanitizer(max_payload_bytes=4096, preview_rows=10))
    app = FastAPI()
    app.add_middleware(TraceMiddleware, trace_service=service)

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    client = TestClient(app)
    assert client.get("/health").status_code == 200
    assert client.get("/openapi.json").status_code == 200
    assert repository.runs == {}


def test_workflow_finalizer_builds_dify_milestones_and_summary() -> None:
    async def run() -> tuple[WorkflowTraceCompleteResponse, TraceRunDetailResponse | None]:
        service = build_service()
        completed = await service.complete_workflow(
            WorkflowTraceCompleteRequest(
                trace_id="tr_workflow_123",
                dify_workflow_run_id=None,
                user_query="水蜜桃库存高，能不能调拨？",
                planning_output={
                    "intent": {"primary_intent": "replenishment_decision", "intent_level": "L4"},
                    "task_plan": {"subtasks": [{"assigned_agent": "库存通"}]},
                },
                planning_validation={"valid": True, "errors": [], "warnings": []},
                inventory_output={"report": {"summary": "存在高库存", "missing_evidence": []}},
                replenishment_output={"transfer_plans": []},
                aggregation_output={
                    "decision_synthesis": {
                        "reason_card": {
                            "evidence_chain": [{"agent": "库存通", "claim": "存在高库存"}]
                        }
                    }
                },
                aggregation_validation={"valid": True, "errors": [], "warnings": []},
                scheduler_status="COMPLETED",
                scheduler_waves=[
                    {
                        "wave": 0,
                        "task_ids": ["T1", "T2"],
                        "agents": ["库存通", "补给通"],
                    }
                ],
                agent_task_results=[
                    {
                        "task_id": "T1",
                        "agent": "库存通",
                        "status": "SUCCESS",
                        "tools_used": ["inventory_analyze"],
                        "missing_evidence": [],
                    },
                    {
                        "task_id": "T2",
                        "agent": "补给通",
                        "status": "PARTIAL",
                        "tools_used": ["diagnose_l4"],
                        "missing_evidence": ["缺少目标仓批次数据"],
                    },
                ],
                blocked_tasks=[],
                scheduler_errors=[],
            ),
            trace_ui_base_url="http://127.0.0.1:8010/internal/traces",
        )
        return completed, await service.get_detail("tr_workflow_123")

    completed, detail = asyncio.run(run())
    assert completed.status == TraceRunStatus.PARTIAL
    assert completed.trace_url.endswith("/tr_workflow_123")
    assert "参与 Agent：库存通、补给通" in completed.summary_markdown
    assert detail is not None
    assert [item.event_type for item in detail.events] == [
        "INTENT_RECOGNIZED",
        "PLAN_CREATED",
        "PLAN_VALIDATED",
        "DAG_SCHEDULED",
        "AGENT_SUCCESS",
        "AGENT_PARTIAL",
        "AGGREGATION_COMPLETED",
        "AGGREGATION_VALIDATED",
        "ANSWER_GENERATED",
    ]
    assert detail.run.summary["scheduler_status"] == "COMPLETED"
    assert detail.run.summary["tools"] == ["inventory_analyze", "diagnose_l4"]
    assert detail.run.summary["blocked_tasks"] == []
