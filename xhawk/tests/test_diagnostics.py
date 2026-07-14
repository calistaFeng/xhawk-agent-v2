from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_l1_returns_structural_diagnosis() -> None:
    response = client.post("/api/v1/diagnosis/l1", json={})

    assert response.status_code == 200
    body = response.json()
    assert body["snapshot_id"] == "SNAP-20260702-POSTGRES-REALISTIC"
    assert body["status"] in {"StructuralImbalance", "Overstock", "PerishabilityRisk"}
    assert body["top_categories"]
    assert body["risk_events"][0]["target_type"] == "GLOBAL"
    assert any(metric["metric"] == "total_inventory_value" for metric in body["key_metrics"])
    assert any(metric["metric"] == "total_near_expiry_amount" for metric in body["key_metrics"])
    assert any(metric["metric"] == "total_dead_stock_amount" for metric in body["key_metrics"])
    assert any(metric["metric"] == "abc_class_a_share" for metric in body["key_metrics"])
    assert body["anomaly_classification"]["primary_status"] == body["status"]
    assert body["priority_categories"][0]["category_id"] == body["top_categories"][0]["category_id"]
    assert body["trend_summary"]["trend_status"] == "UNKNOWN"
    assert body["trend_summary"]["missing_evidence"]
    assert body["evidence_chain"]
    assert any(item["metric"].startswith("rule.") for item in body["evidence_chain"][0]["metrics"])
    assert body["drill_down_navigation"][0]["next_level"] == "L2"


def test_l2_category_drilldown_returns_enterprise_root_causes() -> None:
    response = client.post("/api/v1/diagnosis/l2", json={"category_id": "CAT-FRUIT"})

    assert response.status_code == 200
    body = response.json()
    assert body["category_id"] == "CAT-FRUIT"
    assert body["structure_breakdown"]["near_expiry_amount"] == 14220.0
    assert body["structure_breakdown"]["dead_stock_amount"] == 0.0
    assert body["structure_breakdown"]["abc_breakdown"]
    assert round(sum(body["structure_breakdown"]["abc_breakdown"].values()), 4) == 1.0
    assert body["root_cause_analysis"]
    assert any(item["metric"].startswith("rule.") for cause in body["root_cause_analysis"] for item in cause["evidence"])
    assert body["drill_down_targets"]
    assert body["next_steps"][0] == "DRILL_TO_L3_SKU_WAREHOUSE"


def test_l3_generates_risk_events_and_actions() -> None:
    response = client.post("/api/v1/diagnosis/l3", json={"category_id": "CAT-FRUIT"})

    assert response.status_code == 200
    body = response.json()
    assert body["sku_warehouse_risks"]
    assert any(event["target_type"] == "SKU_WAREHOUSE" for event in body["risk_events"])
    assert any(item["metric"].startswith("rule.") for event in body["risk_events"] for item in event["evidence"])
    assert any(trace["source_table"] == "OntologyRule" for trace in body["root_cause_trace"])
    assert any(event["risk_type"] in {"SKU_WAREHOUSE_OVERSTOCK", "PERISHABLE_SKU_WAREHOUSE_RISK", "ABNORMAL_REPLENISHMENT"} for event in body["risk_events"])
    assert body["action_recommendations"]


def test_l4_returns_transfer_planning_contract() -> None:
    response = client.post("/api/v1/diagnosis/l4", json={"sku_ids": ["MAT-FR-005"]})

    assert response.status_code == 200
    body = response.json()
    assert body["snapshot_id"] == "SNAP-20260702-POSTGRES-REALISTIC"
    assert isinstance(body["transfer_plans"], list)
    assert isinstance(body["risk_events"], list)
    assert isinstance(body["action_recommendations"], list)
    assert body["next_steps"] == [
        "RUN_TRANSFER_SIMULATION",
        "DRILL_TO_L5_IF_SHORT_SHELF_LIFE",
        "SUBMIT_ACTION",
    ]


def test_l5_batch_corrections_for_peach() -> None:
    response = client.post("/api/v1/diagnosis/l5", json={"sku_ids": ["MAT-FR-005"]})

    assert response.status_code == 200
    body = response.json()
    assert body["corrections"]
    assert any(correction["action"] == "PROMOTION" for correction in body["corrections"])


def test_simulation_returns_comparison_table() -> None:
    response = client.post(
        "/api/v1/simulation/run",
        json={
            "scenario_type": "combined",
            "sku_ids": ["MAT-FR-005"],
            "assumptions": {"horizon_days": 7, "discount": 0.7},
        },
    )

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "DRAFT"
    assert len(body["comparison_table"]) == 3


def test_action_submit_returns_receipts() -> None:
    response = client.post("/api/v1/actions/submit", json={"action_ids": ["ACT-001", "ACT-002"]})

    assert response.status_code == 200
    body = response.json()
    assert body["submitted_count"] == 2
    assert all(receipt["status"] == "SUBMITTED" for receipt in body["action_receipts"])


def test_calc_endpoints_return_rule_evidence() -> None:
    requests = [
        ("/api/v1/calc/inventory_amount", {"sku_id": "MAT-FR-005"}),
        (
            "/api/v1/calc/transfer_net_benefit",
            {"sku_id": "MAT-FR-005", "quantity": 100, "from_warehouse_id": "SH001", "to_warehouse_id": "NJ001"},
        ),
        ("/api/v1/calc/fefo_compliance", {"batch_id": "BATCH-PEACH-002"}),
        ("/api/v1/calc/turnover", {"sku_id": "MAT-FR-005"}),
        ("/api/v1/calc/sell_through_probability", {"batch_id": "BATCH-PEACH-001"}),
        ("/api/v1/calc/near_expiry_amount", {"category_id": "CAT-FRUIT"}),
        ("/api/v1/calc/dead_stock_amount", {"category_id": "CAT-FRUIT"}),
        ("/api/v1/calc/abc_breakdown", {"category_id": "CAT-FRUIT"}),
    ]

    for path, payload in requests:
        response = client.post(path, json=payload)
        assert response.status_code == 200
        body = response.json()
        assert body["calculation"]
        assert isinstance(body["inputs"], dict)
        assert isinstance(body["result"], dict)
        assert "rule_keys" in body
        assert "rule_values" in body


def test_calc_transfer_net_benefit_for_peach_100_units() -> None:
    response = client.post(
        "/api/v1/calc/transfer_net_benefit",
        json={
            "sku_id": "MAT-FR-005",
            "quantity": 100,
            "from_warehouse_id": "SH001",
            "to_warehouse_id": "NJ001",
        },
    )

    assert response.status_code == 200
    body = response.json()
    assert body["calculation"] == "transfer_net_benefit"
    assert body["inputs"]["sku_id"] == "MAT-FR-005"
    assert body["inputs"]["quantity"] == 100
    assert body["result"] == {
        "transport_cost": 40.0,
        "avoided_shortage_loss": 220.0,
        "net_benefit": 180.0,
    }
    assert body["rule_values"] == {
        "transfer.transport_cost_rate": 0.04,
        "transfer.shortage_loss_rate": 0.22,
    }


def test_calc_near_expiry_amount_for_fruit_category() -> None:
    response = client.post("/api/v1/calc/near_expiry_amount", json={"category_id": "CAT-FRUIT"})

    assert response.status_code == 200
    body = response.json()
    assert body["calculation"] == "near_expiry_amount"
    # BATCH-PEACH-001(230*10) + BATCH-PEACH-003(40*10) + BATCH-STRAW-001(180*16) + BATCH-STRAW-002(540*16)
    # remaining_days <= batch.critical_days(3)，BATCH-PEACH-002(remaining_days=4) 被排除。
    assert body["result"]["near_expiry_amount"] == 14220.0
    assert body["rule_values"]["batch.critical_days"] == 3


def test_calc_dead_stock_amount_for_fruit_category_is_zero_with_demo_data() -> None:
    response = client.post("/api/v1/calc/dead_stock_amount", json={"category_id": "CAT-FRUIT"})

    assert response.status_code == 200
    body = response.json()
    assert body["calculation"] == "dead_stock_amount"
    # 演示数据中 CAT-FRUIT 各库存位置 daily_sales_qty 均大于 0，因此当前呆滞金额为 0。
    assert body["result"]["dead_stock_amount"] == 0.0
    assert body["rule_values"]["dead_stock.max_daily_sales_qty"] == 0


def test_calc_abc_breakdown_for_fruit_category_sums_to_one() -> None:
    response = client.post("/api/v1/calc/abc_breakdown", json={"category_id": "CAT-FRUIT"})

    assert response.status_code == 200
    body = response.json()
    assert body["calculation"] == "abc_breakdown"
    breakdown = body["result"]["abc_breakdown"]
    assert "B" not in breakdown
    assert round(sum(breakdown.values()), 4) == 1.0


def test_calc_batch_endpoints_require_batch_or_sku_scope() -> None:
    response = client.post("/api/v1/calc/fefo_compliance", json={})

    assert response.status_code == 404
    assert "batch_id or sku_id is required" in response.json()["detail"]
