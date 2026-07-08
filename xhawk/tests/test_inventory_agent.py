from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.main import app
from app.schemas import (
    ActionRecommendation,
    ActionType,
    CategorySummary,
    DiagnosisStatus,
    L1DiagnosisResponse,
    L2DiagnosisResponse,
    L3DiagnosisResponse,
    ReportScope,
    RiskEvent,
    Severity,
)
from inventory_agent.schemas import InventoryNarrative
from inventory_agent.services import assemble_inventory_report

client = TestClient(app)


def _scope() -> ReportScope:
    return ReportScope(category_id="CAT-FRUIT", warehouse_scope=["SH001"], sku_ids=["MAT-FR-005"], horizon_days=14)


def _risk_event(risk_type: str = "SKU_OVERSTOCK", severity: Severity = Severity.P1) -> RiskEvent:
    return RiskEvent(
        risk_event_id="RISK-0001",
        severity=severity,
        risk_type=risk_type,
        target_type="SKU",
        target_id="MAT-FR-005",
        title="水蜜桃超储风险",
        evidence=[],
        suggested_next_step="DRILL_TO_L4",
    )


def _action_recommendation() -> ActionRecommendation:
    return ActionRecommendation(
        action_id="ACT-001",
        action_type=ActionType.TRANSFER,
        severity=Severity.P1,
        title="调拨水蜜桃至 SH002",
        target={"sku_id": "MAT-FR-005"},
        expected_impact={"net_benefit": 1000.0},
    )


def _category_summary() -> CategorySummary:
    return CategorySummary(
        category_id="CAT-FRUIT",
        category_name="水果",
        status=DiagnosisStatus.OVERSTOCK,
        severity=Severity.P1,
        dii=25.0,
        actual_turnover_days=25.0,
        target_turnover_days=10.0,
        overstock_amount=5000.0,
        inventory_value=20000.0,
        core_sku_shortage_rate=0.0,
        longtail_backlog_value=0.0,
    )


def _l1_response() -> L1DiagnosisResponse:
    return L1DiagnosisResponse(
        diagnosis_id="DIAG-L1-0001",
        snapshot_id="SNAP-2026-07-07",
        status=DiagnosisStatus.OVERSTOCK,
        severity=Severity.P1,
        tags=["OVERSTOCK"],
        summary="水果品类存在超储风险",
        total_inventory_value=100000.0,
        corrected_max_value=80000.0,
        global_dii=20.0,
        top_categories=[_category_summary()],
        risk_events=[_risk_event()],
        action_recommendations=[_action_recommendation()],
        next_steps=["DRILL_TO_L2"],
    )


def _l2_response() -> L2DiagnosisResponse:
    return L2DiagnosisResponse(
        diagnosis_id="DIAG-L2-0001",
        snapshot_id="SNAP-2026-07-07",
        category=_category_summary(),
        drill_down_skus=[{"sku_id": "MAT-FR-005", "sku_name": "水蜜桃"}],
        risk_events=[_risk_event()],
        action_recommendations=[_action_recommendation()],
        next_steps=["DRILL_TO_L3"],
    )


def _l3_response(risk_events: list[RiskEvent] | None = None) -> L3DiagnosisResponse:
    return L3DiagnosisResponse(
        diagnosis_id="DIAG-L3-0001",
        snapshot_id="SNAP-2026-07-07",
        risk_events=risk_events if risk_events is not None else [_risk_event()],
        action_recommendations=[_action_recommendation()],
        investigations=[{"sku_id": "MAT-FR-005"}],
        next_steps=[],
    )


class TestAssembleInventoryReport:
    """assemble_inventory_report 纯函数的字段搬运和层级选择逻辑。"""

    def test_raises_when_no_diagnosis_response_given(self) -> None:
        with pytest.raises(ValueError):
            assemble_inventory_report(_scope())

    def test_l1_only_uses_l1_status_and_severity(self) -> None:
        report = assemble_inventory_report(_scope(), l1=_l1_response())

        assert report.diagnosis_level == "L1"
        assert report.status == "Overstock"
        assert report.severity == "P1"
        assert report.total_inventory_value == 100000.0
        assert report.global_dii == 20.0
        assert len(report.top_categories) == 1
        assert report.narrative is None

    def test_l2_prefers_category_status_over_l1(self) -> None:
        l1 = _l1_response()
        l1.status = DiagnosisStatus.HEALTHY
        l1.severity = Severity.P3

        report = assemble_inventory_report(_scope(), l1=l1, l2=_l2_response())

        assert report.diagnosis_level == "L2"
        assert report.status == "Overstock"
        assert report.severity == "P1"

    def test_l3_present_selects_deepest_level(self) -> None:
        report = assemble_inventory_report(_scope(), l1=_l1_response(), l2=_l2_response(), l3=_l3_response())

        assert report.diagnosis_level == "L3"
        assert len(report.risk_events) == 3
        assert len(report.action_recommendations) == 3

    def test_l3_only_derives_status_from_risk_events(self) -> None:
        report = assemble_inventory_report(_scope(), l3=_l3_response(risk_events=[_risk_event("CORE_SHORTAGE")]))

        assert report.diagnosis_level == "L3"
        assert report.status == "ShortageRisk"
        assert report.severity == "P1"
        assert report.total_inventory_value == 0.0
        assert report.global_dii is None

    def test_l3_only_healthy_when_no_risk_events(self) -> None:
        report = assemble_inventory_report(_scope(), l3=_l3_response(risk_events=[]))

        assert report.diagnosis_level == "L3"
        assert report.status == "Healthy"
        assert report.severity == "P3"

    def test_drill_down_targets_collect_ids_from_each_level(self) -> None:
        report = assemble_inventory_report(_scope(), l1=_l1_response(), l2=_l2_response(), l3=_l3_response())

        assert report.drill_down_targets["l2_category_ids"] == ["CAT-FRUIT"]
        assert report.drill_down_targets["l3_sku_ids"] == ["MAT-FR-005"]
        assert report.drill_down_targets["l4_sku_ids"] == ["MAT-FR-005"]


class TestAssembleReportEndpoint:
    """POST /api/v1/agent/inventory/assemble-report"""

    def test_assembles_report_skeleton_from_l3(self) -> None:
        response = client.post(
            "/api/v1/agent/inventory/assemble-report",
            json={
                "l1": None,
                "l2": None,
                "l3": _l3_response().model_dump(mode="json"),
                "scope": _scope().model_dump(mode="json"),
            },
        )

        assert response.status_code == 200
        body = response.json()
        assert body["diagnosis_level"] == "L3"
        assert body["narrative"] is None
        assert body["scope"]["category_id"] == "CAT-FRUIT"

    def test_rejects_invalid_l3_payload(self) -> None:
        response = client.post(
            "/api/v1/agent/inventory/assemble-report",
            json={
                "l1": None,
                "l2": None,
                "l3": {"diagnosis_id": "DIAG-L3-BAD"},
                "scope": _scope().model_dump(mode="json"),
            },
        )

        assert response.status_code == 422

    def test_rejects_when_all_levels_missing(self) -> None:
        response = client.post(
            "/api/v1/agent/inventory/assemble-report",
            json={"l1": None, "l2": None, "l3": None, "scope": _scope().model_dump(mode="json")},
        )

        assert response.status_code == 400


class TestValidateReportEndpoint:
    """POST /api/v1/agent/inventory/validate-report"""

    def test_valid_report_with_narrative_has_no_warnings(self) -> None:
        report = assemble_inventory_report(_scope(), l3=_l3_response())
        report.narrative = InventoryNarrative(
            summary="水蜜桃存在超储风险",
            risk_analysis="库存周转慢于目标周转天数",
            key_findings=["超储金额较高"],
        )

        response = client.post(
            "/api/v1/agent/inventory/validate-report",
            json={"report": report.model_dump(mode="json")},
        )

        assert response.status_code == 200
        body = response.json()
        assert body["valid"] is True
        assert body["warnings"] == []

    def test_missing_narrative_warns_but_still_valid(self) -> None:
        report = assemble_inventory_report(_scope(), l3=_l3_response())

        response = client.post(
            "/api/v1/agent/inventory/validate-report",
            json={"report": report.model_dump(mode="json")},
        )

        assert response.status_code == 200
        body = response.json()
        assert body["valid"] is True
        assert any("narrative" in warning for warning in body["warnings"])

    def test_invalid_report_json_returns_errors(self) -> None:
        response = client.post(
            "/api/v1/agent/inventory/validate-report",
            json={"report": {"report_id": "INV-REPORT-BAD"}},
        )

        assert response.status_code == 200
        body = response.json()
        assert body["valid"] is False
        assert body["errors"]


def test_report_scope_import_is_shared_across_common_schema() -> None:
    """ReportScope 定义在 app/schemas/common.py，不应该在 inventory_agent 内部重复定义。"""
    with pytest.raises(ValidationError):
        ReportScope.model_validate({"horizon_days": "not-an-int"})
