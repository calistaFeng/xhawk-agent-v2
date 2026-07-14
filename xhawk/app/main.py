from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from inventory_agent.api.router import create_router as create_inventory_agent_router
from inventory_agent.services import InventoryAgentService, InventoryDiagnosisService, InventoryGraphRelationService
from ontology.query import GraphQueryBuilder, GraphReasoningService
from ontology.rules import GraphRuleSource, RuleResolver
from ontology.semantic import OntologySemanticService
from ontology.services import OntologyDataService
from starship_agent.api.router import create_router as create_agent_router

from .api.v1.endpoints.actions import create_router as create_actions_router
from .api.v1.endpoints.calc import create_router as create_calc_router
from .api.v1.endpoints.diagnosis import create_router as create_diagnosis_router
from .api.v1.endpoints.graph import create_router as create_graph_router
from .api.v1.endpoints.traces import create_router as create_traces_router
from .api.v1.tracing_middleware import TraceMiddleware
from .core.config import settings
from .repository import NebulaGraphQueryRepository, NebulaGraphRepository
from .repository.tracing import SqlTraceRepository
from .services import CalcService, DiagnosisService, SemanticQueryService
from .services.tracing import TraceSanitizer, TraceService

app = FastAPI(
    title="xHawk Graph Query Service",
    description="Dify-facing supply-chain ontology query and diagnosis service.",
    version="0.1.0",
)


nebula_query_repository = NebulaGraphQueryRepository.from_settings(settings)
repository = NebulaGraphRepository(nebula_query_repository, settings.default_snapshot_id)


def build_rule_resolver(query_repository: NebulaGraphQueryRepository) -> RuleResolver:
    """从 NebulaGraph OntologyRule 创建在线规则中心。"""
    return RuleResolver.from_source(GraphRuleSource(query_repository))


rule_resolver = build_rule_resolver(nebula_query_repository)
ontology_service = OntologyDataService(repository)
graph_relation_service = InventoryGraphRelationService(ontology_service)
ontology_semantic_service = OntologySemanticService.load_default()
graph_query_builder = GraphQueryBuilder(tenant_id=settings.tenant_id)
graph_reasoning_service = GraphReasoningService(
    query_builder=graph_query_builder,
    graph_executor=nebula_query_repository,
)
semantic_query_service = SemanticQueryService(
    ontology_service,
    semantic_service=ontology_semantic_service,
    graph_reasoning_service=graph_reasoning_service,
)
diagnosis_service = DiagnosisService(repository, rule_resolver)
inventory_diagnosis_service = InventoryDiagnosisService(repository, rule_resolver)
inventory_agent_service = InventoryAgentService(repository, inventory_diagnosis_service)
calc_service = CalcService(repository, rule_resolver)


@app.get("/health")
def health() -> dict:
    return {
        "status": "ok",
        "service": "xhawk-graph-query-service",
        "repository_type": settings.repository_type,
        "repository": repository.__class__.__name__,
        "rule_source": settings.rule_source,
    }


app.include_router(create_diagnosis_router(diagnosis_service))
app.include_router(create_actions_router(repository))
app.include_router(create_calc_router(calc_service))
app.include_router(create_graph_router(graph_relation_service, ontology_service, semantic_query_service))
app.include_router(create_agent_router())
app.include_router(create_inventory_agent_router(inventory_agent_service))


if settings.trace_enabled:
    from .core.database import AsyncSessionLocal

    trace_service = TraceService(
        SqlTraceRepository(AsyncSessionLocal),
        TraceSanitizer(
            max_payload_bytes=settings.trace_max_payload_bytes,
            preview_rows=settings.trace_preview_rows,
        ),
    )
    app.add_middleware(TraceMiddleware, trace_service=trace_service)
    app.include_router(create_traces_router(trace_service, settings))

    if settings.trace_ui_enabled:
        trace_static_dir = Path(__file__).resolve().parent / "static" / "traces"
        app.mount(
            "/internal/traces/assets",
            StaticFiles(directory=trace_static_dir),
            name="trace-assets",
        )

        @app.get("/internal/traces", include_in_schema=False)
        @app.get("/internal/traces/{trace_id}", include_in_schema=False)
        def trace_console(trace_id: str | None = None) -> FileResponse:
            """返回开发/测试运行追踪台；详情选择由前端按路径加载。"""
            del trace_id
            return FileResponse(trace_static_dir / "index.html")
