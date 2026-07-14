"""
Dify API 合约测试:
Dify contract 回归测试：
锁住 latest_snapshot、L1-L5、simulation、action submit、calc 的关键返回字段。
"""
from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def _assert_keys(payload: Mapping[str, Any], expected: set[str]) -> None:
    assert set(payload) == expected


def _assert_risk_event(payload: Mapping[str, Any]) -> None:
    assert {
        "risk_event_id",
        "severity",
        "risk_type",
        "target_type",
        "target_id",
        "title",
        "evidence",
        "suggested_next_step",
        "write_back_required",
    }.issubset(payload)


def _assert_action_recommendation(payload: Mapping[str, Any]) -> None:
    assert {
        "action_id",
        "action_type",
        "severity",
        "title",
        "target",
        "expected_impact",
        "requires_human_approval",
        "source_risk_event_id",
        "status",
    }.issubset(payload)


def test_dify_l1_response_contract() -> None:
    latest = client.get("/api/v1/snapshot/latest")
    assert latest.status_code == 200
    _assert_keys(latest.json(), {"snapshot_id", "status", "source"})

    response = client.post("/api/v1/diagnosis/l1", json={})

    assert response.status_code == 200
    body = response.json()
    _assert_keys(
        body,
        {
            "diagnosis_id",
            "snapshot_id",
            "status",
            "severity",
            "tags",
            "summary",
            "total_inventory_value",
            "corrected_max_value",
            "global_dii",
            "top_categories",
            "risk_events",
            "action_recommendations",
            "next_steps",
            "key_metrics",
            "anomaly_classification",
            "priority_categories",
            "trend_summary",
            "evidence_chain",
            "drill_down_navigation",
        },
    )
    _assert_keys(
        body["top_categories"][0],
        {
            "category_id",
            "category_name",
            "status",
            "severity",
            "dii",
            "actual_turnover_days",
            "target_turnover_days",
            "overstock_amount",
            "inventory_value",
            "core_sku_shortage_rate",
            "longtail_backlog_value",
            "near_expiry_amount",
            "dead_stock_amount",
            "abc_breakdown",
            "top_risk_skus",
            "evidence",
            "next_step",
        },
    )
    _assert_keys(body["key_metrics"][0], {"metric", "value", "unit", "explanation"})
    _assert_keys(
        body["anomaly_classification"],
        {"primary_status", "severity", "anomaly_types", "reason_codes"},
    )
    _assert_keys(
        body["priority_categories"][0],
        {
            "rank",
            "category_id",
            "category_name",
            "status",
            "severity",
            "priority_score",
            "priority_reason",
            "overstock_amount",
            "dii",
            "next_step",
        },
    )
    _assert_keys(body["trend_summary"], {"trend_status", "direction", "basis", "missing_evidence"})
    _assert_keys(body["evidence_chain"][0], {"claim", "evidence_refs", "metrics", "conclusion"})
    _assert_keys(
        body["drill_down_navigation"][0],
        {"next_level", "target_type", "target_ids", "reason", "request_payload"},
    )
    assert body["trend_summary"]["trend_status"] == "UNKNOWN"
    _assert_risk_event(body["risk_events"][0])
    _assert_action_recommendation(body["action_recommendations"][0])


def test_dify_l2_l3_l4_l5_response_contracts() -> None:
    cases = [
        (
            "/api/v1/diagnosis/l2",
            {"category_id": "CAT-FRUIT"},
            {
                "diagnosis_id",
                "snapshot_id",
                "category_id",
                "category_name",
                "status",
                "severity",
                "summary",
                "structure_breakdown",
                "root_cause_analysis",
                "core_sku_analysis",
                "longtail_capital_analysis",
                "perishable_deterioration",
                "role_lifecycle_mismatch",
                "evidence_chain",
                "drill_down_targets",
                "risk_events",
                "action_recommendations",
                "next_steps",
                "missing_evidence",
            },
        ),
        (
            "/api/v1/diagnosis/l3",
            {"sku_ids": ["MAT-FR-005"]},
            {
                "diagnosis_id",
                "snapshot_id",
                "scan_scope",
                "sku_warehouse_risks",
                "risk_events",
                "action_recommendations",
                "root_cause_trace",
                "next_steps",
                "missing_evidence",
            },
        ),
        (
            "/api/v1/diagnosis/l4",
            {"sku_ids": ["MAT-FR-005"]},
            {"diagnosis_id", "snapshot_id", "transfer_plans", "risk_events", "action_recommendations", "next_steps"},
        ),
        (
            "/api/v1/diagnosis/l5",
            {"sku_ids": ["MAT-FR-005"]},
            {"diagnosis_id", "snapshot_id", "corrections", "action_recommendations", "next_steps"},
        ),
    ]

    for path, payload, expected_keys in cases:
        response = client.post(path, json=payload)
        assert response.status_code == 200
        _assert_keys(response.json(), expected_keys)

    l2 = client.post("/api/v1/diagnosis/l2", json={"category_id": "CAT-FRUIT"}).json()
    _assert_keys(
        l2["structure_breakdown"],
        {
            "total_sku_count",
            "core_sku_count",
            "longtail_sku_count",
            "short_life_sku_count",
            "total_inventory_value",
            "core_inventory_value",
            "longtail_inventory_value",
            "longtail_overstock_value",
            "near_expiry_amount",
            "dead_stock_amount",
            "open_po_qty",
            "abc_breakdown",
        },
    )
    _assert_keys(
        l2["root_cause_analysis"][0],
        {"cause_type", "severity", "confidence", "description", "evidence", "recommended_next_step"},
    )

    l3 = client.post("/api/v1/diagnosis/l3", json={"sku_ids": ["MAT-FR-005"]}).json()
    _assert_keys(
        l3["sku_warehouse_risks"][0],
        {
            "risk_instance_id",
            "sku_id",
            "sku_name",
            "warehouse_id",
            "category_id",
            "severity",
            "risk_type",
            "root_cause",
            "atomic_metrics",
            "root_cause_trace",
            "suggested_next_step",
        },
    )
    _assert_keys(
        l3["sku_warehouse_risks"][0]["atomic_metrics"],
        {
            "qty",
            "daily_sales_qty",
            "inventory_value",
            "target_days",
            "turnover_days",
            "dii",
            "overstock_qty",
            "overstock_value",
            "overstock_rate",
            "shortage_qty",
            "digest_days",
            "in_transit_po_qty",
            "near_expiry_qty",
            "forecast_qty",
            "sales_signal_qty",
        },
    )

    l4 = client.post("/api/v1/diagnosis/l4", json={"sku_ids": ["MAT-FR-005"]}).json()
    if l4["transfer_plans"]:
        _assert_keys(
            l4["transfer_plans"][0],
            {
                "plan_id",
                "sku_id",
                "sku_name",
                "from_warehouse_id",
                "to_warehouse_id",
                "quantity",
                "net_benefit",
                "hours_to_complete",
                "checks",
                "need_l5_check",
            },
        )

    l5 = client.post("/api/v1/diagnosis/l5", json={"sku_ids": ["MAT-FR-005"]}).json()
    _assert_keys(
        l5["corrections"][0],
        {
            "correction_id",
            "sku_id",
            "warehouse_id",
            "batch_id",
            "action",
            "remaining_days",
            "sell_through_probability",
            "expected_loss_qty",
            "recommendation",
        },
    )


def test_dify_simulation_action_and_calc_contracts() -> None:
    simulation = client.post(
        "/api/v1/simulation/run",
        json={
            "scenario_type": "combined",
            "sku_ids": ["MAT-FR-005"],
            "assumptions": {"horizon_days": 7, "discount": 0.7},
        },
    )
    assert simulation.status_code == 200
    _assert_keys(
        simulation.json(),
        {
            "simulation_id",
            "snapshot_id",
            "scenario_type",
            "recommendation",
            "comparison_table",
            "result_json",
            "write_back_target",
            "status",
        },
    )

    action = client.post("/api/v1/actions/submit", json={"action_ids": ["ACT-001"]})
    assert action.status_code == 200
    _assert_keys(action.json(), {"submitted_count", "action_receipts", "next_step"})
    assert {"action_id", "status", "submitted_at", "target_system"}.issubset(action.json()["action_receipts"][0])

    calc = client.post("/api/v1/calc/transfer_net_benefit", json={"sku_id": "MAT-FR-005", "quantity": 100})
    assert calc.status_code == 200
    _assert_keys(calc.json(), {"calculation", "inputs", "result", "rule_keys", "rule_values", "evidence"})

    for path, payload in (
        ("/api/v1/calc/near_expiry_amount", {"category_id": "CAT-FRUIT"}),
        ("/api/v1/calc/dead_stock_amount", {"category_id": "CAT-FRUIT"}),
        ("/api/v1/calc/abc_breakdown", {"category_id": "CAT-FRUIT"}),
    ):
        calc_response = client.post(path, json=payload)
        assert calc_response.status_code == 200
        _assert_keys(calc_response.json(), {"calculation", "inputs", "result", "rule_keys", "rule_values", "evidence"})


def test_inventory_analyze_contract() -> None:
    response = client.post(
        "/api/v1/agent/inventory/analyze",
        json={
            "task_id": "TASK-DIFY-INVENTORY-ANALYZE-001",
            "user_query": "各品类在不同仓库的分布情况",
            "task_type": "auto",
        },
    )

    assert response.status_code == 200
    body = response.json()
    _assert_keys(body, {"task_id", "plan", "report", "diagnosis_result"})
    assert body["plan"]["task_type"] == "distribution"
    assert body["report"]["report_id"].startswith("INV-ANALYSIS-")
    assert body["report"]["rows"]
