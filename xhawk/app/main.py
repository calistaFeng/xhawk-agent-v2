from __future__ import annotations

from fastapi import FastAPI, HTTPException

from .core.config import settings
from .diagnostics import DiagnosisService
from .models import (
    L1DiagnosisResponse,
    L2DiagnosisResponse,
    L2Request,
    L3DiagnosisResponse,
    L3Request,
    L4DiagnosisResponse,
    L4Request,
    L5DiagnosisResponse,
    L5Request,
    SimulationRequest,
    SimulationResponse,
    SubmitActionRequest,
    SubmitActionResponse,
    WarehouseScopeRequest,
)
from .repository import GraphRepository, MockGraphRepository, NebulaGraphRepository, RemoteOntologyRepository

# TODO: FastAPI应用实例化
app = FastAPI(
    title="xHawk Graph Query Service",
    description="Dify-facing supply-chain ontology query and diagnosis service.",
    version="0.1.0",
)

# TODO: 根据配置构建相应的图数据库仓库实例
def build_repository() -> GraphRepository:
    if settings.repository_type == "mock":
        return MockGraphRepository()
    if settings.repository_type == "remote":
        return RemoteOntologyRepository(
            base_url=settings.data_platform_api_url,
            api_key=settings.data_platform_api_key,
            tenant_id=settings.tenant_id,
            fallback=MockGraphRepository(),
            use_http=settings.remote_repository_http_enabled,
            timeout_seconds=settings.remote_repository_timeout_seconds,
        )
    if settings.repository_type == "nebula":
        return NebulaGraphRepository()
    if settings.repository_type == "postgres":
        raise RuntimeError(
            "repository_type=postgres is reserved for optional local integration checks. "
            "Use repository_type=mock for the MVP simulation service, or repository_type=remote "
            "after the data-platform API contract is ready."
        )
    raise RuntimeError(f"Unsupported repository_type: {settings.repository_type}")


repository = build_repository()
diagnosis_service = DiagnosisService(repository)


@app.get("/health")
def health() -> dict:
    return {
        "status": "ok",
        "service": "xhawk-graph-query-service",
        "repository_type": settings.repository_type,
        "repository": repository.__class__.__name__,
    }


@app.get("/api/v1/snapshot/latest")
def latest_snapshot() -> dict:
    return diagnosis_service.latest_snapshot()


@app.post("/api/v1/diagnosis/l1", response_model=L1DiagnosisResponse)
def diagnose_l1(payload: WarehouseScopeRequest) -> L1DiagnosisResponse:
    return diagnosis_service.diagnose_l1(payload.snapshot_id, payload.warehouse_scope)


@app.post("/api/v1/diagnosis/l2", response_model=L2DiagnosisResponse)
def diagnose_l2(payload: L2Request) -> L2DiagnosisResponse:
    try:
        return diagnosis_service.diagnose_l2(payload.category_id, payload.snapshot_id, payload.warehouse_scope)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.post("/api/v1/diagnosis/l3", response_model=L3DiagnosisResponse)
def diagnose_l3(payload: L3Request) -> L3DiagnosisResponse:
    return diagnosis_service.diagnose_l3(
        snapshot_id=payload.snapshot_id,
        warehouse_scope=payload.warehouse_scope,
        category_id=payload.category_id,
        sku_ids=payload.sku_ids,
    )


@app.post("/api/v1/diagnosis/l4", response_model=L4DiagnosisResponse)
def diagnose_l4(payload: L4Request) -> L4DiagnosisResponse:
    return diagnosis_service.diagnose_l4(
        snapshot_id=payload.snapshot_id,
        warehouse_scope=payload.warehouse_scope,
        sku_ids=payload.sku_ids,
    )


@app.post("/api/v1/diagnosis/l5", response_model=L5DiagnosisResponse)
def diagnose_l5(payload: L5Request) -> L5DiagnosisResponse:
    return diagnosis_service.diagnose_l5(
        snapshot_id=payload.snapshot_id,
        sku_ids=payload.sku_ids,
        warehouse_ids=payload.warehouse_ids,
    )


@app.post("/api/v1/simulation/run", response_model=SimulationResponse)
def run_simulation(payload: SimulationRequest) -> SimulationResponse:
    return diagnosis_service.run_simulation(
        scenario_type=payload.scenario_type,
        snapshot_id=payload.snapshot_id,
        assumptions=payload.assumptions,
        sku_ids=payload.sku_ids,
    )


@app.post("/api/v1/actions/submit", response_model=SubmitActionResponse)
def submit_actions(payload: SubmitActionRequest) -> SubmitActionResponse:
    action_payloads = payload.actions or [{"action_id": action_id} for action_id in payload.action_ids]
    receipts = repository.write_action_receipts(action_payloads)
    return SubmitActionResponse(
        submitted_count=len(receipts),
        action_receipts=receipts,
        next_step="WAIT_FOR_ACTION_CENTER_RECEIPT",
    )
