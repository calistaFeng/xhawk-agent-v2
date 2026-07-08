from __future__ import annotations

from fastapi import APIRouter, HTTPException
from pydantic import ValidationError

from app.schemas import L1DiagnosisResponse, L2DiagnosisResponse, L3DiagnosisResponse

from ..schemas import (
    AssembleReportRequest,
    InventoryDiagnosisReport,
    ValidateReportRequest,
    ValidateReportResponse,
)
from ..services import assemble_inventory_report


def create_router() -> APIRouter:
    """创建库存通报告组装与校验路由。

    `assemble-report` 用 DiagnosisService 已经算好的 L1-L3DiagnosisResponse
    做结构化组装（不重新计算业务规则）；`validate-report` 校验 Dify LLM
    填完 narrative 后的最终报告形状，模式与 starship_agent 的
    validate-skill-output 保持一致。
    """
    router = APIRouter(prefix="/api/v1/agent/inventory", tags=["inventory-agent"])

    @router.post("/assemble-report", response_model=InventoryDiagnosisReport)
    def assemble_report(payload: AssembleReportRequest) -> InventoryDiagnosisReport:
        try:
            l1 = L1DiagnosisResponse.model_validate(payload.l1) if payload.l1 is not None else None
            l2 = L2DiagnosisResponse.model_validate(payload.l2) if payload.l2 is not None else None
            l3 = L3DiagnosisResponse.model_validate(payload.l3) if payload.l3 is not None else None
        except ValidationError as exc:
            raise HTTPException(status_code=422, detail=_format_validation_errors(exc)) from exc

        try:
            return assemble_inventory_report(payload.scope, l1=l1, l2=l2, l3=l3)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @router.post("/validate-report", response_model=ValidateReportResponse)
    def validate_report(payload: ValidateReportRequest) -> ValidateReportResponse:
        errors: list[str] = []
        warnings: list[str] = []
        try:
            report = InventoryDiagnosisReport.model_validate(payload.report)
        except ValidationError as exc:
            errors.extend(_format_validation_errors(exc))
            return ValidateReportResponse(valid=False, errors=errors, warnings=warnings)

        if report.narrative is None:
            warnings.append("narrative 为空，报告尚未经过 LLM 叙事生成，不应作为最终结果展示。")
        if not report.risk_events and report.status != "Healthy":
            warnings.append("status 非 Healthy 但 risk_events 为空，请检查组装来源数据。")

        return ValidateReportResponse(valid=not errors, errors=errors, warnings=warnings)

    return router


def _format_validation_errors(exc: ValidationError) -> list[str]:
    errors: list[str] = []
    for item in exc.errors():
        location = ".".join(str(part) for part in item.get("loc", ()))
        message = item.get("msg", "Invalid value")
        errors.append(f"{location}: {message}" if location else str(message))
    return errors
