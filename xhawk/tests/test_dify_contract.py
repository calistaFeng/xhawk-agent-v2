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
            "top_risk_skus",
            "evidence",
            "next_step",
        },
    )
    _assert_risk_event(body["risk_events"][0])
    _assert_action_recommendation(body["action_recommendations"][0])


def test_dify_l2_l3_l4_l5_response_contracts() -> None:
    cases = [
        (
            "/api/v1/diagnosis/l2",
            {"category_id": "CAT-FRUIT"},
            {"diagnosis_id", "snapshot_id", "category", "drill_down_skus", "risk_events", "action_recommendations", "next_steps"},
        ),
        (
            "/api/v1/diagnosis/l3",
            {"sku_ids": ["MAT-FR-005"]},
            {"diagnosis_id", "snapshot_id", "risk_events", "action_recommendations", "investigations", "next_steps"},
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
