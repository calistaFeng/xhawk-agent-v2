from __future__ import annotations

from app.repository import (
    NebulaGraphQueryRepository,
    NebulaGraphRepository,
)


def test_nebula_query_repository_uses_fixed_templates_and_parses_vids() -> None:
    calls: list[str] = []

    def runner(statement: str) -> str:
        calls.append(statement)
        if "CAT_HAS_SKU" in statement:
            return '| "T001:SKU:MAT-FR-005" |\n| "T001:SKU:MAT-FR-006" |'
        if "FORECAST_PREDICTS_SKU" in statement:
            return '| "T001:DemandForecast:DF-003" |'
        if "PO_BELONGS_TO_SKU" in statement:
            return '| "T001:PurchaseOrder:PO-005" |'
        if "TRANSFER_INTRANSIT_FOR_SKU" in statement:
            return '| "T001:TransferInTransit:TR-PEACH-001" |'
        if "RISK_RECOMMENDS_ACTION" in statement:
            return '| "T001:ActionRecommendation:22222222-2222-4222-8222-222222222222" |'
        return ""

    repository = NebulaGraphQueryRepository(tenant_id="T001", graph_space="xhawk_ontology", runner=runner)

    category_graph = repository.get_category_sku_graph("CAT-FRUIT")
    assert [sku.object_id for sku in category_graph.skus] == ["MAT-FR-005", "MAT-FR-006"]

    signals = repository.get_sku_supply_signals("MAT-FR-005")
    assert signals.demand_forecasts[0].object_id == "DF-003"
    assert signals.purchase_orders[0].object_id == "PO-005"
    assert signals.transfer_in_transits[0].object_id == "TR-PEACH-001"

    risk_path = repository.get_risk_action_path("11111111-1111-4111-8111-111111111111")
    assert risk_path.action_recommendations[0].tag == "ActionRecommendation"

    assert all(call.startswith("USE xhawk_ontology; ") for call in calls)
    assert any("OVER CAT_HAS_SKU" in call for call in calls)
    assert any("OVER FORECAST_PREDICTS_SKU REVERSELY" in call for call in calls)
    assert any("OVER PO_BELONGS_TO_SKU REVERSELY" in call for call in calls)
    assert any("OVER TRANSFER_INTRANSIT_FOR_SKU REVERSELY" in call for call in calls)
    assert any("OVER RISK_RECOMMENDS_ACTION" in call for call in calls)


def test_nebula_query_repository_looks_up_tag_rows_and_parses_values() -> None:
    calls: list[str] = []

    def runner(statement: str) -> str:
        calls.append(statement)
        return """
| vid | sku_id | sku_name | unit_cost | is_core | updated_at | tenant_id |
| "T001:SKU:MAT-FR-005" | "MAT-FR-005" | "水蜜桃" | 10.0 | false | datetime("2026-07-06T05:40:00") | "T001" |
"""

    query = NebulaGraphQueryRepository(tenant_id="T001", graph_space="xhawk_ontology", runner=runner)

    rows = query.lookup_tag("SKU", ["sku_id", "sku_name", "unit_cost", "is_core", "updated_at", "tenant_id"])

    assert calls == [
        "USE xhawk_ontology; LOOKUP ON SKU YIELD id(vertex) AS vid, SKU.sku_id AS sku_id, SKU.sku_name AS sku_name, SKU.unit_cost AS unit_cost, SKU.is_core AS is_core, SKU.updated_at AS updated_at, SKU.tenant_id AS tenant_id;"
    ]
    assert rows[0]["sku_id"] == "MAT-FR-005"
    assert rows[0]["unit_cost"] == 10.0
    assert rows[0]["is_core"] is False
    assert rows[0]["updated_at"].isoformat() == "2026-07-06T05:40:00"


def test_nebula_graph_repository_maps_projected_tags_to_graph_repository_models() -> None:
    calls: list[str] = []

    def table(headers: list[str], rows: list[list[str]]) -> str:
        lines = ["| " + " | ".join(headers) + " |"]
        lines.extend("| " + " | ".join(row) + " |" for row in rows)
        return "\n".join(lines)

    def runner(statement: str) -> str:
        calls.append(statement)
        if "LOOKUP ON ProductCategory" in statement:
            return table(
                [
                    "vid",
                    "category_id",
                    "category_name",
                    "role",
                    "role_coeff",
                    "target_turnover_days",
                    "max_inventory_multiplier",
                    "tenant_id",
                    "snapshot_id",
                ],
                [["\"T001:ProductCategory:CAT-FRUIT\"", "\"CAT-FRUIT\"", "\"水果\"", "\"Watch\"", "0.8", "4.0", "7.0", "\"T001\"", "\"SNAP-TEST\""]],
            )
        if "LOOKUP ON Warehouse" in statement:
            return table(
                ["vid", "warehouse_id", "warehouse_name", "region_code", "tenant_id", "snapshot_id"],
                [["\"T001:Warehouse:SH001\"", "\"SH001\"", "\"上海中央仓\"", "\"REGION_华东\"", "\"T001\"", "\"SNAP-TEST\""]],
            )
        if "LOOKUP ON SKU" in statement:
            return table(
                [
                    "vid",
                    "sku_id",
                    "sku_name",
                    "category_id",
                    "unit_cost",
                    "abc_class",
                    "lifecycle_status",
                    "shelf_life_days",
                    "is_core",
                    "tenant_id",
                    "snapshot_id",
                ],
                [["\"T001:SKU:MAT-FR-005\"", "\"MAT-FR-005\"", "\"水蜜桃\"", "\"CAT-FRUIT\"", "10.0", "\"C\"", "\"Decline\"", "7", "false", "\"T001\"", "\"SNAP-TEST\""]],
            )
        if "LOOKUP ON ReplenishmentPolicy" in statement:
            return table(
                [
                    "vid",
                    "policy_id",
                    "sku_id",
                    "warehouse_id",
                    "safety_stock",
                    "max_stock",
                    "rop",
                    "moq",
                    "lead_time_days",
                    "order_cycle_days",
                    "tenant_id",
                    "snapshot_id",
                ],
                [["\"T001:ReplenishmentPolicy:RP-002\"", "\"RP-002\"", "\"MAT-FR-005\"", "\"\"", "1.0", "500.0", "80.0", "80.0", "1", "2", "\"T001\"", "\"SNAP-TEST\""]],
            )
        if "LOOKUP ON PurchaseOrder" in statement:
            return table(
                [
                    "vid",
                    "po_id",
                    "sku_id",
                    "warehouse_id",
                    "po_qty",
                    "unit_price",
                    "po_status",
                    "expected_arrival_date",
                    "effective_date",
                    "tenant_id",
                    "snapshot_id",
                ],
                [["\"T001:PurchaseOrder:PO-005\"", "\"PO-005\"", "\"MAT-FR-005\"", "\"WH001\"", "200.0", "9.5", "\"PENDING\"", "datetime(\"2026-07-04T00:00:00\")", "datetime(\"2026-07-01T00:00:00\")", "\"T001\"", "\"SNAP-TEST\""]],
            )
        if "LOOKUP ON DemandForecast" in statement:
            return table(
                [
                    "vid",
                    "forecast_id",
                    "sku_id",
                    "warehouse_id",
                    "forecast_date",
                    "horizon_days",
                    "forecast_qty",
                    "confidence",
                    "method",
                    "tenant_id",
                    "snapshot_id",
                ],
                [["\"T001:DemandForecast:DF-003\"", "\"DF-003\"", "\"MAT-FR-005\"", "\"SH001\"", "datetime(\"2026-07-02T00:00:00\")", "7", "175.0", "0.78", "\"seasonal_decay\"", "\"T001\"", "\"SNAP-TEST\""]],
            )
        return ""

    query = NebulaGraphQueryRepository(tenant_id="T001", graph_space="xhawk_ontology", runner=runner)
    repository = NebulaGraphRepository(query, snapshot_id="SNAP-TEST")

    assert repository.categories()[0].name == "水果"
    assert repository.warehouses()[0].region == "华东"
    sku = repository.skus()[0]
    assert sku.sku_id == "MAT-FR-005"
    assert sku.safety_stock == 1.0
    assert sku.reorder_point == 80.0
    assert sku.lifecycle_coeff == 0.8
    assert repository.replenishment_params(["MAT-FR-005"])[0].lead_time_days == 1
    assert repository.purchase_orders(["MAT-FR-005"])[0].po_id == "PO-005"
    assert repository.demand_forecasts(["MAT-FR-005"], ["SH001"])[0].forecast_qty == 175.0
    assert any("LOOKUP ON ProductCategory" in call for call in calls)
