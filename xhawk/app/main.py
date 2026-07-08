from __future__ import annotations

from fastapi import FastAPI

from inventory_agent.api.router import create_router as create_inventory_agent_router
from starship_agent.api.router import create_router as create_agent_router

from .api.v1.endpoints.actions import create_router as create_actions_router
from .api.v1.endpoints.calc import create_router as create_calc_router
from .api.v1.endpoints.diagnosis import create_router as create_diagnosis_router
from .api.v1.endpoints.graph import create_router as create_graph_router
from .core.config import settings
from .repository import GraphRepository, NebulaGraphQueryRepository, NebulaGraphRepository, PostgresGraphRepository
from .rule_resolver import RuleResolver
from .services import CalcService, DiagnosisService, GraphRelationService, OntologyService, SemanticQueryService

app = FastAPI(
    title="xHawk Graph Query Service",
    description="Dify-facing supply-chain ontology query and diagnosis service.",
    version="0.1.0",
)


def build_repository() -> GraphRepository:
    """根据配置创建事实数据访问实现；PostgreSQL 和 NebulaGraph 均通过 GraphRepository 接口接入。"""
    if settings.repository_type == "postgres":
        return PostgresGraphRepository(
            database_url=settings.database_url,
            tenant_id=settings.tenant_id,
            snapshot_id=settings.default_snapshot_id,
        )
    if settings.repository_type == "nebula":
        return NebulaGraphRepository.from_settings(settings)
    raise RuntimeError(f"Unsupported repository_type: {settings.repository_type}")


repository = build_repository()
rule_resolver = RuleResolver.load_default()
nebula_query_repository = NebulaGraphQueryRepository.from_settings(settings)
ontology_service = OntologyService(repository, nebula_query_repository)
graph_relation_service = GraphRelationService(ontology_service)
semantic_query_service = SemanticQueryService(ontology_service)
diagnosis_service = DiagnosisService(repository, rule_resolver)
calc_service = CalcService(repository, rule_resolver)


@app.get("/health")
def health() -> dict:
    return {
        "status": "ok",
        "service": "xhawk-graph-query-service",
        "repository_type": settings.repository_type,
        "repository": repository.__class__.__name__,
    }


app.include_router(create_diagnosis_router(diagnosis_service))
app.include_router(create_actions_router(repository))
app.include_router(create_calc_router(calc_service))
app.include_router(create_graph_router(graph_relation_service, ontology_service, semantic_query_service))
app.include_router(create_agent_router())
app.include_router(create_inventory_agent_router())
