from __future__ import annotations

from fastapi import APIRouter, HTTPException

from ....schemas import (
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
    WarehouseScopeRequest,
)
from ....services import DiagnosisService


def create_router(diagnosis_service: DiagnosisService) -> APIRouter:
    """创建诊断与模拟路由，保持 endpoint 层只做 HTTP 适配。"""
    router = APIRouter()

    @router.get("/api/v1/snapshot/latest")
    def latest_snapshot() -> dict:
        """返回当前可用的最新诊断快照。"""
        return diagnosis_service.latest_snapshot()

    @router.post("/api/v1/diagnosis/l1", response_model=L1DiagnosisResponse)
    def diagnose_l1(payload: WarehouseScopeRequest) -> L1DiagnosisResponse:
        """执行 L1 全局库存诊断。"""
        return diagnosis_service.diagnose_l1(payload.snapshot_id, payload.warehouse_scope)

    @router.post("/api/v1/diagnosis/l2", response_model=L2DiagnosisResponse)
    def diagnose_l2(payload: L2Request) -> L2DiagnosisResponse:
        """执行 L2 品类下钻诊断。"""
        try:
            return diagnosis_service.diagnose_l2(payload.category_id, payload.snapshot_id, payload.warehouse_scope)
        except ValueError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @router.post("/api/v1/diagnosis/l3", response_model=L3DiagnosisResponse)
    def diagnose_l3(payload: L3Request) -> L3DiagnosisResponse:
        """执行 L3 SKU 级诊断。"""
        return diagnosis_service.diagnose_l3(
            snapshot_id=payload.snapshot_id,
            warehouse_scope=payload.warehouse_scope,
            category_id=payload.category_id,
            sku_ids=payload.sku_ids,
        )

    @router.post("/api/v1/diagnosis/l4", response_model=L4DiagnosisResponse)
    def diagnose_l4(payload: L4Request) -> L4DiagnosisResponse:
        """执行 L4 跨仓调拨诊断。"""
        return diagnosis_service.diagnose_l4(
            snapshot_id=payload.snapshot_id,
            warehouse_scope=payload.warehouse_scope,
            sku_ids=payload.sku_ids,
        )

    @router.post("/api/v1/diagnosis/l5", response_model=L5DiagnosisResponse)
    def diagnose_l5(payload: L5Request) -> L5DiagnosisResponse:
        """执行 L5 批次级效期和 FEFO 诊断。"""
        return diagnosis_service.diagnose_l5(
            snapshot_id=payload.snapshot_id,
            sku_ids=payload.sku_ids,
            warehouse_ids=payload.warehouse_ids,
        )

    @router.post("/api/v1/simulation/run", response_model=SimulationResponse)
    def run_simulation(payload: SimulationRequest) -> SimulationResponse:
        """执行 what-if 模拟并返回方案比较。"""
        return diagnosis_service.run_simulation(
            scenario_type=payload.scenario_type,
            snapshot_id=payload.snapshot_id,
            assumptions=payload.assumptions,
            sku_ids=payload.sku_ids,
        )

    return router
