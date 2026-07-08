from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def _assert_keys(payload: Mapping[str, Any], expected: set[str]) -> None:
    assert expected.issubset(payload)


def test_graph_transfer_opportunities_contract() -> None:
    response = client.get("/api/v1/graph/transfer-opportunities", params={"sku_id": "MAT-ME-001"})

    assert response.status_code == 200
    body = response.json()
    _assert_keys(body, {"snapshot_id", "transfer_opportunities", "total_opportunities"})
    assert body["total_opportunities"] == len(body["transfer_opportunities"])
    assert body["transfer_opportunities"]
    _assert_keys(
        body["transfer_opportunities"][0],
        {
            "source_warehouse",
            "target_warehouse",
            "sku",
            "available_qty",
            "shortage_qty",
            "suggested_qty",
            "unit_cost",
            "transfer_net_benefit",
        },
    )


def test_graph_warehouse_summary_contract_and_empty_filter() -> None:
    response = client.get("/api/v1/graph/warehouse-summary", params={"warehouse_id": "SH001"})

    assert response.status_code == 200
    body = response.json()
    assert [item["warehouse_id"] for item in body["warehouse_summaries"]] == ["SH001"]
    _assert_keys(
        body["warehouse_summaries"][0],
        {
            "warehouse_id",
            "warehouse_name",
            "region",
            "total_inventory_amount",
            "total_qty",
            "overstock_count",
            "shortage_count",
        },
    )

    empty = client.get("/api/v1/graph/warehouse-summary", params={"warehouse_id": "UNKNOWN"})
    assert empty.status_code == 200
    assert empty.json()["warehouse_summaries"] == []


def test_graph_supply_chain_path_contract() -> None:
    response = client.get("/api/v1/graph/supply-chain-path/MAT-ME-001")

    assert response.status_code == 200
    body = response.json()
    _assert_keys(body, {"snapshot_id", "sku_id", "supply_chain_path"})
    node_types = {node["node_type"] for node in body["supply_chain_path"]}
    assert {"purchase_order", "inventory_position", "sales_signal", "store_demand", "category"}.issubset(node_types)

    purchase_node = next(node for node in body["supply_chain_path"] if node["node_type"] == "purchase_order")
    _assert_keys(purchase_node, {"node_id", "quantity", "unit_price", "status", "delivery_date"})


def test_graph_risk_propagation_contract() -> None:
    response = client.get("/api/v1/graph/risk-propagation/MAT-ME-001")

    assert response.status_code == 200
    body = response.json()
    _assert_keys(body, {"snapshot_id", "sku_id", "risk_propagation", "high_risk_count", "medium_risk_count"})
    assert body["risk_propagation"]
    _assert_keys(body["risk_propagation"][0], {"risk_type", "risk_level", "sku_id", "sku_name", "recommendations"})


def test_graph_cross_region_balance_contract() -> None:
    response = client.get("/api/v1/graph/cross-region-balance", params={"region_a": "华东", "region_b": "华中"})

    assert response.status_code == 200
    body = response.json()
    _assert_keys(
        body,
        {
            "snapshot_id",
            "region_a",
            "region_b",
            "region_a_warehouses",
            "region_b_warehouses",
            "region_a_total_amount",
            "region_b_total_amount",
            "region_a_total_qty",
            "region_b_total_qty",
            "transfer_opportunities",
            "sku_details",
        },
    )
    assert body["region_a"] == "华东"
    assert body["region_b"] == "华中"


def test_graph_semantic_query_contract() -> None:
    response = client.post(
        "/api/v1/graph/semantic/query",
        json={"user_query": "查看 SH001 仓的库存金额和资金占用", "warehouse_ids": ["SH001"]},
    )

    assert response.status_code == 200
    body = response.json()
    _assert_keys(body, {"snapshot_id", "semantic_plan", "result", "context_pack", "hard_constraints"})
    assert body["semantic_plan"]["intent"] == "warehouse_inventory_context"
    assert body["semantic_plan"]["warehouse_ids"] == ["SH001"]
    assert body["hard_constraints"]["agent_must_not_execute_ngql"] is True
    assert body["hard_constraints"]["semantic_plan_whitelist_only"] is True
    assert body["result"]["summary"]["total_inventory_amount"] > 0
    assert body["result"]["inventory_positions"]
    assert body["context_pack"]["hard_constraints"]["agent_must_not_execute_ngql"] is True


def test_graph_ontology_catalog_contracts() -> None:
    warehouses = client.get("/api/v1/graph/ontology/warehouses")
    assert warehouses.status_code == 200
    _assert_keys(warehouses.json()["warehouses"][0], {"warehouse_id", "name", "region"})

    skus = client.get("/api/v1/graph/ontology/skus", params={"category_id": "CAT-FRUIT"})
    assert skus.status_code == 200
    assert {sku["category_id"] for sku in skus.json()["skus"]} == {"CAT-FRUIT"}
    _assert_keys(skus.json()["skus"][0], {"sku_id", "name", "unit_price", "reorder_point", "shelf_life_days"})

    categories = client.get("/api/v1/graph/ontology/categories")
    assert categories.status_code == 200
    _assert_keys(
        categories.json()["categories"][0],
        {"category_id", "name", "role", "role_coeff", "target_turnover_days", "max_inventory_multiplier", "sku_count"},
    )


def test_graph_data_source_contracts() -> None:
    cases = [
        (
            "/api/v1/graph/data/purchase-orders",
            {"sku_id": "MAT-ME-001"},
            "purchase_orders",
            {"po_id", "sku_id", "warehouse_id", "quantity", "unit_price", "status", "delivery_date", "created_at"},
        ),
        (
            "/api/v1/graph/data/inventory-positions",
            {"warehouse_id": "SH001"},
            "inventory_positions",
            {"sku_id", "warehouse_id", "quantity", "daily_sales_qty", "in_transit_po_qty"},
        ),
        (
            "/api/v1/graph/data/batch-lots",
            {"sku_id": "MAT-FR-005"},
            "batch_lots",
            {"batch_id", "sku_id", "warehouse_id", "quantity", "remaining_days", "fefo_rank"},
        ),
        (
            "/api/v1/graph/data/purchase-prices",
            {"sku_id": "MAT-FR-005"},
            "purchase_prices",
            {"price_id", "sku_id", "supplier_id", "unit_price", "currency", "effective_from", "effective_to"},
        ),
        (
            "/api/v1/graph/data/inventory-amounts",
            {"warehouse_id": "SH001"},
            "inventory_amounts",
            {"amount_id", "sku_id", "warehouse_id", "amount", "currency", "snapshot_date"},
        ),
        (
            "/api/v1/graph/data/warehouse-inventories",
            {"warehouse_id": "SH001"},
            "warehouse_inventories",
            {"inventory_id", "warehouse_id", "sku_id", "quantity", "unit_cost", "total_value", "last_updated"},
        ),
        (
            "/api/v1/graph/data/demand-forecasts",
            {"warehouse_id": "SH001"},
            "demand_forecasts",
            {"forecast_id", "sku_id", "warehouse_id", "forecast_date", "period_days", "forecast_qty", "confidence", "method"},
        ),
        (
            "/api/v1/graph/data/sales-signals",
            {"sku_id": "MAT-ME-001"},
            "sales_signals",
            {"signal_id", "sku_id", "store_id", "warehouse_id", "date", "quantity", "amount", "avg_price"},
        ),
        (
            "/api/v1/graph/data/inventory-budgets",
            {},
            "inventory_budgets",
            {"budget_id", "category_id", "warehouse_id", "budget_amount", "currency", "used_amount", "remaining_amount"},
        ),
        (
            "/api/v1/graph/data/capital-occupancies",
            {"warehouse_id": "SH001"},
            "capital_occupancies",
            {"occupancy_id", "warehouse_id", "category_id", "amount", "currency", "interest_rate", "calculation_date"},
        ),
    ]

    for path, params, collection_key, expected_keys in cases:
        response = client.get(path, params=params)
        assert response.status_code == 200
        body = response.json()
        assert body[collection_key]
        _assert_keys(body[collection_key][0], expected_keys)
