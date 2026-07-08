from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.orm.ontology import ActionRecommendation, AquilairObject, Base, RiskEvent
from scripts.project_postgres_to_nebula import build_projection, render_projection


def test_project_postgres_to_nebula_projects_approach_a_objects(tmp_path) -> None:
    """验证 Approach A：PostgreSQL 镜像先生成标准 NebulaGraph nGQL。"""
    db_path = tmp_path / "ontology_projection.db"
    database_url = f"sqlite:///{db_path.as_posix()}"
    engine = create_engine(database_url)
    Base.metadata.create_all(engine)

    event_id = uuid.uuid4()
    action_id = uuid.uuid4()
    with Session(engine) as session:
        session.add_all(
            [
                AquilairObject(
                    object_type="OrgWarehouse",
                    tenant_id="T001",
                    pk_biz="WH-A",
                    payload={"warehouse_id": "WH-A", "name": "华东中心仓", "region": "华东"},
                ),
                AquilairObject(
                    object_type="ProductCategory",
                    tenant_id="T001",
                    pk_biz="CAT-A",
                    payload={"category_id": "CAT-A", "category_name": "水果", "role": "Watch"},
                ),
                AquilairObject(
                    object_type="SKU",
                    tenant_id="T001",
                    pk_biz="SKU-A",
                    payload={"sku_id": "SKU-A", "sku_name": "水蜜桃", "category_id": "CAT-A", "unit_cost": 10},
                ),
                AquilairObject(
                    object_type="ReplenishmentParam",
                    tenant_id="T001",
                    pk_biz="RP-A",
                    payload={"param_id": "RP-A", "sku_id": "SKU-A", "min_order_qty": 20, "max_order_qty": 200},
                ),
                AquilairObject(
                    object_type="OnhandInventory",
                    tenant_id="T001",
                    pk_biz="SKU-A@WH-A",
                    payload={"sku_id": "SKU-A", "warehouse_id": "WH-A", "qty": 300, "in_transit_po_qty": 20},
                ),
                AquilairObject(
                    object_type="Lot",
                    tenant_id="T001",
                    pk_biz="LOT-A",
                    payload={"batch_id": "LOT-A", "sku_id": "SKU-A", "warehouse_id": "WH-A", "qty": 80, "remaining_days": 3, "fefo_rank": 1},
                ),
                AquilairObject(
                    object_type="PurchasePrice",
                    tenant_id="T001",
                    pk_biz="PP-A",
                    payload={"price_id": "PP-A", "sku_id": "SKU-A", "unit_price": 10, "currency": "CNY"},
                ),
                AquilairObject(
                    object_type="InventoryAmount",
                    tenant_id="T001",
                    pk_biz="IA-A",
                    payload={"amount_id": "IA-A", "sku_id": "SKU-A", "warehouse_id": "WH-A", "amount": 3000},
                ),
                AquilairObject(
                    object_type="DemandForecast",
                    tenant_id="T001",
                    pk_biz="DF-A",
                    payload={
                        "forecast_id": "DF-A",
                        "sku_id": "SKU-A",
                        "warehouse_id": "WH-A",
                        "forecast_qty": 88,
                        "forecast_date": "2026-07-02T00:00:00",
                    },
                ),
                AquilairObject(
                    object_type="PurchaseOrder",
                    tenant_id="T001",
                    pk_biz="PO-A",
                    payload={
                        "po_id": "PO-A",
                        "sku_id": "SKU-A",
                        "warehouse_id": "WH-A",
                        "quantity": 100,
                        "status": "IN_TRANSIT",
                        "expected_delivery_date": "2026-07-08T00:00:00",
                    },
                ),
                AquilairObject(
                    object_type="TransferInTransit",
                    tenant_id="T001",
                    pk_biz="TR-A",
                    payload={
                        "transfer_id": "TR-A",
                        "sku_id": "SKU-A",
                        "from_warehouse_id": "WH-A",
                        "to_warehouse_id": "WH-A",
                        "transfer_qty": 30,
                        "eta_date": "2026-07-09T00:00:00",
                    },
                ),
                RiskEvent(
                    event_id=event_id,
                    tenant_id="T001",
                    event_type="SKU_OVERSTOCK",
                    severity="HIGH",
                    status="OPEN",
                    title="水蜜桃高库存",
                    object_refs=[
                        {"object_type": "ProductCategory", "object_id": "CAT-A"},
                        {"object_type": "SKU", "object_id": "SKU-A"},
                        {"object_type": "OrgWarehouse", "object_id": "WH-A"},
                    ],
                    reason_card={"summary": "库存高于目标"},
                    event_metadata={"scope_type": "SKU", "run_id": "RUN-A"},
                    created_by="InventoryAgent",
                    opened_at=datetime(2026, 7, 2, 8, 0, 0),
                ),
                ActionRecommendation(
                    action_id=action_id,
                    tenant_id="T001",
                    event_id=event_id,
                    action_type="TRANSFER",
                    priority=90,
                    status="PENDING",
                    target_objects=[{"object_type": "SKU", "object_id": "SKU-A"}],
                    action_params={"warehouse_id": "WH-A", "target_qty": 30},
                    expected_benefit={"net_benefit": 180},
                    created_at=datetime(2026, 7, 2, 8, 5, 0),
                ),
            ]
        )
        session.commit()

    result = build_projection(database_url, tenant_id="T001", snapshot_id="SNAP-20260702-TEST", branch_id="MAIN")

    tags = {vertex.tag for vertex in result.vertices}
    assert {
        "Organization",
        "Region",
        "Warehouse",
        "ProductCategory",
        "SKU",
        "ReplenishmentPolicy",
        "OnhandInventory",
        "BatchLot",
        "SKUCost",
        "CostFinance",
        "DemandForecast",
        "PurchaseOrder",
        "TransferInTransit",
        "RiskEvent",
        "ActionRecommendation",
    }.issubset(tags)

    edge_types = {edge.edge_type for edge in result.edges}
    assert {
        "ORG_HAS_REGION",
        "REGION_HAS_WAREHOUSE",
        "CAT_HAS_SKU",
        "INV_BELONGS_TO_SKU",
        "INV_LOCATED_AT_WH",
        "INV_GOVERNED_BY_POLICY",
        "INV_CONSISTS_OF_BATCH",
        "BATCH_BELONGS_TO_SKU",
        "BATCH_LOCATED_AT_WH",
        "FORECAST_PREDICTS_SKU",
        "FORECAST_SCOPED_TO_WH",
        "INV_PREDICTED_BY_FORECAST",
        "PO_BELONGS_TO_SKU",
        "PO_SHIPS_TO_WAREHOUSE",
        "INV_AFFECTED_BY_PO",
        "TRANSFER_INTRANSIT_FOR_SKU",
        "TRANSFER_FROM_WH",
        "TRANSFER_TO_WH",
        "RISK_OCCURS_ON_CATEGORY",
        "RISK_OCCURS_ON_SKU",
        "RISK_OCCURS_ON_WAREHOUSE",
        "RISK_RECOMMENDS_ACTION",
    }.issubset(edge_types)

    purchase_order = next(vertex for vertex in result.vertices if vertex.tag == "PurchaseOrder")
    assert purchase_order.props["expected_arrival_date"] == datetime(2026, 7, 8)
    onhand = next(vertex for vertex in result.vertices if vertex.tag == "OnhandInventory")
    assert onhand.props["inventory_amount"] == 3000.0
    assert onhand.props["snapshot_time"].date().isoformat() == "2026-07-02"
    batch = next(vertex for vertex in result.vertices if vertex.tag == "BatchLot")
    assert batch.props["lot_amount"] == 800.0
    sku_cost = next(vertex for vertex in result.vertices if vertex.tag == "SKUCost")
    assert sku_cost.props["last_purchase_price"] == 10.0
    cost_finance = next(vertex for vertex in result.vertices if vertex.tag == "CostFinance")
    assert cost_finance.props["inventory_amount"] == 3000.0
    risk_event = next(vertex for vertex in result.vertices if vertex.tag == "RiskEvent")
    assert risk_event.props["warehouse_id"] == "WH-A"

    statements = render_projection(result)
    rendered = "\n".join(statements)
    assert statements[0] == "USE xhawk_ontology;"
    assert "INSERT VERTEX SKU" in rendered
    assert "INSERT VERTEX OnhandInventory" in rendered
    assert "INSERT VERTEX BatchLot" in rendered
    assert "INSERT VERTEX SKUCost" in rendered
    assert "INSERT VERTEX CostFinance" in rendered
    assert "INSERT EDGE RISK_RECOMMENDS_ACTION" in rendered
    assert 'datetime("2026-07-08T00:00:00")' in rendered
