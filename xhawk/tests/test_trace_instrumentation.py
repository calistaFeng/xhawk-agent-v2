from __future__ import annotations

from app.core.tracing import trace_recorder
from app.repository import NebulaGraphQueryRepository
from app.services import SemanticQueryRequest, SemanticQueryService
from ontology.query import GraphQuery


class _MinimalOntologyDataService:
    def latest_snapshot_id(self) -> str:
        return "SNAP-TRACE"


def test_semantic_query_records_plan_and_completion_events() -> None:
    service = SemanticQueryService(_MinimalOntologyDataService())  # type: ignore[arg-type]
    buffer, token = trace_recorder.begin("tr_semantic_trace")
    try:
        response = service.run(
            SemanticQueryRequest(
                user_query="查看风险动作上下文",
                intent="risk_action_context",
                risk_event_ids=["RISK-001"],
            )
        )
    finally:
        trace_recorder.end(token)

    assert response["semantic_plan"]["intent"] == "risk_action_context"
    assert [event.event_type for event in buffer.events] == [
        "SEMANTIC_PLAN_CREATED",
        "SEMANTIC_QUERY_COMPLETED",
    ]
    assert buffer.events[0].evidence_refs == []


def test_nebula_repository_records_audited_statement_and_rows() -> None:
    def runner(_statement: str) -> str:
        return '| sku_vid |\n| "T001:SKU:MAT-FR-005" |'

    repository = NebulaGraphQueryRepository(
        tenant_id="T001",
        graph_space="xhawk_ontology",
        runner=runner,
    )
    query = GraphQuery(
        name="lookup_sku",
        statement="LOOKUP ON SKU YIELD id(vertex) AS sku_vid;",
        intent="sku_supply_context",
        expected_columns=["sku_vid"],
    )
    buffer, token = trace_recorder.begin("tr_nebula_trace")
    try:
        result = repository.execute_audited(query)
    finally:
        trace_recorder.end(token)

    assert result["row_count"] == 1
    assert [event.event_type for event in buffer.events] == ["NQL_AUDITED", "NQL_EXECUTED"]
    assert buffer.events[1].output["statement"] == query.statement
    assert buffer.events[1].output["rows"] == [{"sku_vid": "T001:SKU:MAT-FR-005"}]
