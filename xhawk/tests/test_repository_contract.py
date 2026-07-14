from __future__ import annotations

from datetime import datetime
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.main import app
from app.orm.ontology import AquilairObject, Base
from app.repository import (
    MVP_ONTOLOGY_MAPPING,
    ONTOLOGY_TAG_ALIASES,
    BatchLot,
    CapitalOccupancy,
    DemandForecast,
    InventoryAmount,
    InventoryBudget,
    InventoryTransaction,
    PurchaseOrder,
    PurchasePrice,
    ReplenishmentParam,
    SalesSignal,
    StoreDemand,
    WarehouseInventory,
)
from app.repository.postgres import PostgresGraphRepository


def test_mvp_ontology_mapping_is_explicit() -> None:
    assert MVP_ONTOLOGY_MAPPING == {
        "Category": "ProductCategory",
        "Warehouse": "Warehouse",
        "Sku": "SKU",
        "InventoryPosition": "OnhandInventory",
        "BatchLot": "BatchLot",
    }
    assert ONTOLOGY_TAG_ALIASES["OrgWarehouse"] == "Warehouse"
    assert ONTOLOGY_TAG_ALIASES["Lot"] == "BatchLot"


def test_health_reports_nebula_repository_contract() -> None:
    client = TestClient(app)

    response = client.get("/health")

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["repository_type"] == "nebula"
    assert body["repository"] == "NebulaGraphRepository"
    assert body["rule_source"] == "nebula"


def test_repository_type_allows_only_nebula_runtime_source() -> None:
    assert Settings(repository_type="nebula").repository_type == "nebula"
    with pytest.raises(ValueError):
        Settings(repository_type="postgres")


def test_rule_source_allows_only_nebula_runtime_sources() -> None:
    assert Settings(rule_source="nebula").rule_source == "nebula"
    assert Settings(rule_source="graph").rule_source == "graph"
    with pytest.raises(ValueError):
        Settings(rule_source="json")


def test_action_submit_accepts_full_action_payloads() -> None:
    client = TestClient(app)

    response = client.post(
        "/api/v1/actions/submit",
        json={"actions": [{"action_id": "ACT-CONTRACT-001", "target": {"sku_id": "MAT-FR-005"}}]},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["submitted_count"] == 1
    assert body["action_receipts"][0]["action_id"] == "ACT-CONTRACT-001"
    assert body["action_receipts"][0]["status"] == "SUBMITTED"


def test_postgres_repository_maps_payload_objects(monkeypatch: Any) -> None:
    repository = PostgresGraphRepository("sqlite:///:memory:", tenant_id="T001", snapshot_id="SNAP-20260702-POSTGRES-REALISTIC")
    payloads: dict[tuple[str, ...], list[dict[str, Any]]] = {
        ("ProductCategory", "Category"): [
            {
                "pk_biz": "CAT-DEMO",
                "category_id": "CAT-DEMO",
                "name": "Demo Category",
                "role": "Star",
                "role_coeff": 1.2,
                "target_turnover_days": 5,
                "max_inventory_multiplier": 8,
            }
        ],
        ("OrgWarehouse", "Warehouse"): [
            {"pk_biz": "WH-DEMO", "warehouse_id": "WH-DEMO", "name": "Demo Warehouse", "region": "East"}
        ],
        ("SKU", "Sku"): [
            {
                "pk_biz": "SKU-DEMO",
                "sku_id": "SKU-DEMO",
                "name": "Demo SKU",
                "category_id": "CAT-DEMO",
                "lifecycle": "Growth",
                "lifecycle_coeff": 1.05,
                "abc_class": "A",
                "is_core": True,
                "safety_stock": 10,
                "reorder_point": 20,
                "unit_cost": 6,
                "shelf_life_days": 7,
            }
        ],
        ("OnhandInventory", "InventoryPosition"): [
            {
                "pk_biz": "SKU-DEMO@WH-DEMO",
                "sku_id": "SKU-DEMO",
                "warehouse_id": "WH-DEMO",
                "qty": 99,
                "daily_sales_qty": 11,
                "in_transit_po_qty": 3,
            }
        ],
        ("Lot", "BatchLot"): [
            {
                "pk_biz": "LOT-DEMO",
                "batch_id": "LOT-DEMO",
                "sku_id": "SKU-DEMO",
                "warehouse_id": "WH-DEMO",
                "qty": 40,
                "remaining_days": 2,
                "fefo_rank": 1,
            }
        ],
        ("PurchaseOrder", "PO"): [
            {
                "pk_biz": "PO-DEMO",
                "po_id": "PO-DEMO",
                "sku_id": "SKU-DEMO",
                "warehouse_id": "WH-DEMO",
                "quantity": 12,
                "unit_price": 5.5,
                "status": "IN_TRANSIT",
                "delivery_date": "2026-07-05T00:00:00",
                "create_date": "2026-07-01T00:00:00",
            }
        ],
        ("PurchasePrice", "Price"): [
            {
                "pk_biz": "PP-DEMO",
                "price_id": "PP-DEMO",
                "sku_id": "SKU-DEMO",
                "supplier_id": "SUP-DEMO",
                "unit_price": 5.5,
                "currency": "CNY",
                "valid_from": "2026-01-01T00:00:00",
                "valid_to": None,
            }
        ],
        ("InventoryAmount",): [
            {
                "pk_biz": "IA-DEMO",
                "amount_id": "IA-DEMO",
                "sku_id": "SKU-DEMO",
                "warehouse_id": "WH-DEMO",
                "amount": 660,
                "currency": "CNY",
                "snapshot_date": "2026-07-02T00:00:00",
            }
        ],
        ("WarehouseInventory",): [
            {
                "pk_biz": "WI-DEMO",
                "inv_id": "WI-DEMO",
                "sku_id": "SKU-DEMO",
                "warehouse_id": "WH-DEMO",
                "qty": 120,
                "unit_price": 5.5,
                "amount": 660,
                "snapshot_date": "2026-07-02T00:00:00",
            }
        ],
        ("InventoryTransaction", "Transaction"): [
            {
                "pk_biz": "IT-DEMO",
                "transaction_id": "IT-DEMO",
                "sku_id": "SKU-DEMO",
                "warehouse_id": "WH-DEMO",
                "trans_type": "IN",
                "qty": 20,
                "unit_price": 5.5,
                "trans_date": "2026-07-02T00:00:00",
                "source_doc_id": "PO-DEMO",
            }
        ],
        ("DemandForecast", "Forecast"): [
            {
                "pk_biz": "DF-DEMO",
                "forecast_id": "DF-DEMO",
                "sku_id": "SKU-DEMO",
                "warehouse_id": "WH-DEMO",
                "forecast_date": "2026-07-02T00:00:00",
                "period_days": 7,
                "forecast_qty": 77,
                "confidence": 0.91,
                "method": "demo",
            }
        ],
        ("ReplenishmentParam", "Replenishment"): [
            {
                "pk_biz": "RP-DEMO",
                "param_id": "RP-DEMO",
                "sku_id": "SKU-DEMO",
                "warehouse_id": "WH-DEMO",
                "min_order_qty": 10,
                "max_order_qty": 100,
                "replenish_cycle_days": 5,
                "safety_stock": 3,
                "lead_time_days": 2,
            }
        ],
        ("SalesSignal", "Sales"): [
            {
                "pk_biz": "SS-DEMO",
                "signal_id": "SS-DEMO",
                "sku_id": "SKU-DEMO",
                "store_id": "ST-DEMO",
                "warehouse_id": "WH-DEMO",
                "date": "2026-07-02T00:00:00",
                "quantity": 8,
                "amount": 44,
                "unit_price": 5.5,
            }
        ],
        ("StoreDemand", "Demand"): [
            {
                "pk_biz": "SD-DEMO",
                "demand_id": "SD-DEMO",
                "store_id": "ST-DEMO",
                "sku_id": "SKU-DEMO",
                "date": "2026-07-02T00:00:00",
                "quantity": 9,
                "amount": 49.5,
                "status": "CONFIRMED",
            }
        ],
        ("InventoryBudget", "Budget"): [
            {
                "pk_biz": "IB-DEMO",
                "budget_id": "IB-DEMO",
                "category_id": "CAT-DEMO",
                "warehouse_id": "WH-DEMO",
                "budget_amount": 1000,
                "currency": "CNY",
                "used_amount": 660,
                "start_date": "2026-07-01T00:00:00",
                "end_date": "2026-07-31T00:00:00",
            }
        ],
        ("CapitalOccupancy",): [
            {
                "pk_biz": "CO-DEMO",
                "occupancy_id": "CO-DEMO",
                "sku_id": "SKU-DEMO",
                "warehouse_id": "WH-DEMO",
                "category_id": "CAT-DEMO",
                "amount": 660,
                "currency": "CNY",
                "interest_rate": 0.08,
                "snapshot_date": "2026-07-02T00:00:00",
            }
        ],
    }

    monkeypatch.setattr(repository, "_payloads", lambda object_types: payloads[tuple(object_types)])

    assert repository.categories()[0].category_id == "CAT-DEMO"
    assert repository.warehouses()[0].warehouse_id == "WH-DEMO"
    assert repository.skus()[0].sku_id == "SKU-DEMO"
    assert repository.inventory_positions(["WH-DEMO"])[0].qty == 99
    assert repository.batch_lots(["SKU-DEMO"], ["WH-DEMO"]) == [BatchLot("LOT-DEMO", "SKU-DEMO", "WH-DEMO", 40, 2, 1)]
    assert repository.purchase_orders(["SKU-DEMO"]) == [
        PurchaseOrder(
            "PO-DEMO",
            "SKU-DEMO",
            "WH-DEMO",
            12,
            5.5,
            "IN_TRANSIT",
            datetime(2026, 7, 5),
            datetime(2026, 7, 1),
        )
    ]
    assert repository.purchase_prices(["SKU-DEMO"]) == [
        PurchasePrice("PP-DEMO", "SKU-DEMO", "SUP-DEMO", 5.5, "CNY", datetime(2026, 1, 1), None)
    ]
    assert repository.inventory_amounts(["WH-DEMO"]) == [
        InventoryAmount("IA-DEMO", "SKU-DEMO", "WH-DEMO", 660, "CNY", datetime(2026, 7, 2))
    ]
    assert repository.warehouse_inventories(["WH-DEMO"]) == [
        WarehouseInventory("WI-DEMO", "WH-DEMO", "SKU-DEMO", 120, 5.5, 660, datetime(2026, 7, 2))
    ]
    assert repository.inventory_transactions(["WH-DEMO"], ["SKU-DEMO"]) == [
        InventoryTransaction("IT-DEMO", "WH-DEMO", "SKU-DEMO", "IN", 20, 5.5, datetime(2026, 7, 2), "PO-DEMO")
    ]
    assert repository.demand_forecasts(["SKU-DEMO"], ["WH-DEMO"]) == [
        DemandForecast("DF-DEMO", "SKU-DEMO", "WH-DEMO", datetime(2026, 7, 2), 7, 77, 0.91, "demo")
    ]
    assert repository.replenishment_params(["SKU-DEMO"]) == [
        ReplenishmentParam("RP-DEMO", "SKU-DEMO", "WH-DEMO", 10, 100, 5, 3, 2)
    ]
    assert repository.sales_signals(["SKU-DEMO"], ["WH-DEMO"]) == [
        SalesSignal("SS-DEMO", "SKU-DEMO", "ST-DEMO", "WH-DEMO", datetime(2026, 7, 2), 8, 44, 5.5)
    ]
    assert repository.store_demands(["ST-DEMO"], ["SKU-DEMO"]) == [
        StoreDemand("SD-DEMO", "ST-DEMO", "SKU-DEMO", datetime(2026, 7, 2), 9, 49.5, "CONFIRMED")
    ]
    assert repository.inventory_budgets() == [
        InventoryBudget("IB-DEMO", "CAT-DEMO", "WH-DEMO", 1000, "CNY", 660, datetime(2026, 7, 1), datetime(2026, 7, 31))
    ]
    assert repository.capital_occupancies(["WH-DEMO"]) == [
        CapitalOccupancy("CO-DEMO", "SKU-DEMO", "WH-DEMO", "CAT-DEMO", 660, "CNY", 0.08, datetime(2026, 7, 2))
    ]


def test_postgres_repository_reads_aquilair_object_table() -> None:
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        session.add_all(
            [
                AquilairObject(
                    object_type="ProductCategory",
                    tenant_id="T001",
                    pk_biz="CAT-SQL",
                    payload={
                        "category_id": "CAT-SQL",
                        "name": "SQL Category",
                        "role": "Normal",
                        "role_coeff": 1.0,
                        "target_turnover_days": 4,
                        "max_inventory_multiplier": 6,
                    },
                ),
                AquilairObject(
                    object_type="SKU",
                    tenant_id="T001",
                    pk_biz="SKU-SQL",
                    payload={
                        "sku_id": "SKU-SQL",
                        "name": "SQL SKU",
                        "category_id": "CAT-SQL",
                        "lifecycle": "Maturity",
                        "lifecycle_coeff": 1.0,
                        "abc_class": "A",
                        "is_core": True,
                        "safety_stock": 10,
                        "reorder_point": 20,
                        "unit_cost": 8,
                        "shelf_life_days": 7,
                    },
                ),
                AquilairObject(
                    object_type="OnhandInventory",
                    tenant_id="T001",
                    pk_biz="SKU-SQL@WH-SQL",
                    payload={"sku_id": "SKU-SQL", "warehouse_id": "WH-SQL", "qty": 30, "daily_sales_qty": 5},
                ),
                AquilairObject(
                    object_type="PurchaseOrder",
                    tenant_id="T001",
                    pk_biz="PO-SQL",
                    payload={
                        "po_id": "PO-SQL",
                        "sku_id": "SKU-SQL",
                        "warehouse_id": "WH-SQL",
                        "quantity": 100,
                        "unit_price": 8,
                        "status": "IN_TRANSIT",
                        "expected_delivery_date": "2026-07-03T00:00:00",
                    },
                ),
                AquilairObject(
                    object_type="SalesSignal",
                    tenant_id="T001",
                    pk_biz="SS-SQL",
                    payload={
                        "signal_id": "SS-SQL",
                        "sku_id": "SKU-SQL",
                        "store_id": "ST-SQL",
                        "warehouse_id": "WH-SQL",
                        "date": "2026-07-02T00:00:00",
                        "sales_qty": 5,
                        "sales_amount": 40,
                        "avg_price": 8,
                    },
                ),
                AquilairObject(
                    object_type="CapitalOccupancy",
                    tenant_id="T001",
                    pk_biz="CO-SQL",
                    payload={
                        "occupancy_id": "CO-SQL",
                        "sku_id": "SKU-SQL",
                        "warehouse_id": "WH-SQL",
                        "category_id": "CAT-SQL",
                        "amount": 240,
                        "currency": "CNY",
                        "rate": 0.08,
                        "calculation_date": "2026-07-02T00:00:00",
                    },
                ),
            ]
        )
        session.commit()

    repository = PostgresGraphRepository("sqlite:///:memory:", tenant_id="T001")
    repository._engine = engine
    repository._session_factory = lambda: Session(engine)  # type: ignore[assignment]

    assert repository.categories()[0].category_id == "CAT-SQL"
    assert repository.skus()[0].sku_id == "SKU-SQL"
    assert repository.inventory_positions()[0].qty == 30
    assert repository.purchase_orders()[0].po_id == "PO-SQL"
    assert repository.sales_signals()[0].signal_id == "SS-SQL"
    assert repository.capital_occupancies()[0].occupancy_id == "CO-SQL"
