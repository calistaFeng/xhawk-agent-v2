from fastapi.testclient import TestClient
from xhawk.app.main import app

client = TestClient(app)


def test_l1_returns_structural_diagnosis() -> None:
    response = client.post("/api/v1/diagnosis/l1", json={})

    assert response.status_code == 200
    body = response.json()
    assert body["snapshot_id"] == "SNAP-20260608-MOCK"
    assert body["status"] in {"StructuralImbalance", "Overstock", "PerishabilityRisk"}
    assert body["top_categories"]
    assert body["risk_events"][0]["target_type"] == "GLOBAL"


def test_l2_category_drilldown_returns_risk_skus() -> None:
    response = client.post("/api/v1/diagnosis/l2", json={"category_id": "CAT-FRUIT"})

    assert response.status_code == 200
    body = response.json()
    assert body["category"]["category_id"] == "CAT-FRUIT"
    assert body["drill_down_skus"]
    assert body["next_steps"][0] == "DRILL_TO_L3"


def test_l3_generates_risk_events_and_actions() -> None:
    response = client.post("/api/v1/diagnosis/l3", json={"category_id": "CAT-FRUIT"})

    assert response.status_code == 200
    body = response.json()
    assert any(event["risk_type"] == "SKU_OVERSTOCK" for event in body["risk_events"])
    assert body["action_recommendations"]


def test_l4_returns_transfer_planning_contract() -> None:
    response = client.post("/api/v1/diagnosis/l4", json={"sku_ids": ["MAT-FR-005"]})

    assert response.status_code == 200
    body = response.json()
    assert body["snapshot_id"] == "SNAP-20260608-MOCK"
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
