from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app import main as app_main
from app.main import app
from app.schemas import ReportScope
from inventory_agent.schemas import InventoryAnalysisTask
from inventory_agent.services import InventoryAnalysisPlanner, InventoryDiagnosisService

client = TestClient(app)


class TestInventoryAnalysisPlanner:
    """库存通通用分析 Planner：把多变用户问题归一成分析计划。"""

    def test_distribution_question_maps_to_category_warehouse_dimensions(self) -> None:
        planner = InventoryAnalysisPlanner(app_main.repository)

        plan = planner.plan(
            InventoryAnalysisTask(task_id="TASK-DIST-PLAN", user_query="各品类在不同仓库的分布情况")
        )

        assert plan.task_type == "distribution"
        assert plan.dimensions == ["category", "warehouse"]
        assert any(operator.operator_type == "distribution" for operator in plan.operators)

    def test_comparison_question_resolves_category_subjects(self) -> None:
        planner = InventoryAnalysisPlanner(app_main.repository)

        plan = planner.plan(InventoryAnalysisTask(task_id="TASK-CMP-PLAN", user_query="对比水果和蔬菜品类"))

        assert plan.task_type == "comparison"
        assert {subject.subject_id for subject in plan.subjects} >= {"CAT-FRUIT", "CAT-VEG"}


class TestInventoryDiagnosisService:
    """库存通内部 L1-L3 诊断技能仍与旧 DiagnosisService 门面保持同一计算口径。"""

    def test_facade_and_inventory_service_return_same_l1_l2_l3_payloads(self) -> None:
        inventory_service = InventoryDiagnosisService(app_main.repository, app_main.rule_resolver)
        facade_service = app_main.diagnosis_service

        assert facade_service.diagnose_l1().model_dump() == inventory_service.diagnose_l1().model_dump()
        assert facade_service.diagnose_l2("CAT-FRUIT").model_dump() == inventory_service.diagnose_l2(
            "CAT-FRUIT"
        ).model_dump()
        assert facade_service.diagnose_l3(category_id="CAT-FRUIT").model_dump() == inventory_service.diagnose_l3(
            category_id="CAT-FRUIT"
        ).model_dump()


class TestInventoryAnalyzeEndpoint:
    """POST /api/v1/agent/inventory/analyze"""

    def test_distribution_analysis_returns_category_warehouse_matrix(self) -> None:
        response = client.post(
            "/api/v1/agent/inventory/analyze",
            json={
                "task_id": "TASK-ENDPOINT-DIST",
                "user_query": "各品类在不同仓库的分布情况",
            },
        )

        assert response.status_code == 200
        body = response.json()
        assert body["plan"]["task_type"] == "distribution"
        assert body["report"]["dimensions"] == ["category", "warehouse"]
        assert body["report"]["rows"]
        assert {"category_id", "warehouse_id", "inventory_value"}.issubset(body["report"]["rows"][0])

    def test_category_comparison_analysis_returns_subject_rows(self) -> None:
        response = client.post(
            "/api/v1/agent/inventory/analyze",
            json={
                "task_id": "TASK-ENDPOINT-CMP",
                "user_query": "对比水果和蔬菜品类库存风险",
                "need_diagnosis": False,
            },
        )

        assert response.status_code == 200
        body = response.json()
        assert body["plan"]["task_type"] == "comparison"
        assert {row["subject_id"] for row in body["report"]["rows"]} >= {"CAT-FRUIT", "CAT-VEG"}
        assert body["report"]["insights"]

    def test_in_transit_fact_query_returns_current_fact_summary(self) -> None:
        response = client.post(
            "/api/v1/agent/inventory/analyze",
            json={
                "task_id": "TASK-ENDPOINT-FACT",
                "user_query": "水蜜桃现在有多少在途库存？",
            },
        )

        assert response.status_code == 200
        body = response.json()
        assert body["plan"]["task_type"] == "fact_query"
        assert body["report"]["rows"]
        assert "in_transit_qty" in body["report"]["rows"][0]

    def test_time_range_without_history_reports_missing_evidence(self) -> None:
        response = client.post(
            "/api/v1/agent/inventory/analyze",
            json={
                "task_id": "TASK-ENDPOINT-TREND",
                "user_query": "对比水果过去7天库存有没有恶化",
                "need_diagnosis": False,
            },
        )

        assert response.status_code == 200
        body = response.json()
        assert body["plan"]["time_window"]["relative_days"] == 7
        assert "MetricSnapshot.history" in body["report"]["missing_evidence"]

    def test_inventory_analysis_can_be_wrapped_as_agent_task_result(self) -> None:
        result = app_main.inventory_agent_service.analyze_as_agent_task_result(
            InventoryAnalysisTask(
                task_id="TASK-AGENT-RESULT",
                user_query="水蜜桃库存高，能不能调拨，临期批次有没有风险？",
                need_diagnosis=True,
            )
        )

        assert result.task_id == "TASK-AGENT-RESULT"
        assert result.agent_id == "inventory"
        assert result.agent_name == "库存通"
        assert result.status in {"OK", "PARTIAL"}
        assert result.summary
        assert result.result["report"]["summary"] == result.summary
        assert result.evidence[0].source == "inventory_analyze"
        assert any(request.target_agent == "replenishment" for request in result.handoff_requests)
        assert result.next_steps

    def test_removed_legacy_inventory_agent_endpoints_return_404(self) -> None:
        for path in (
            "/api/v1/agent/inventory/diagnose",
            "/api/v1/agent/inventory/assemble-report",
            "/api/v1/agent/inventory/validate-report",
        ):
            assert client.post(path, json={}).status_code == 404


def test_report_scope_import_is_shared_across_common_schema() -> None:
    """ReportScope 定义在 app/schemas/common.py，不应该在 inventory_agent 内部重复定义。"""
    with pytest.raises(ValidationError):
        ReportScope.model_validate({"horizon_days": "not-an-int"})
