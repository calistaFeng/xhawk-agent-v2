from __future__ import annotations

from ontology.semantic import SemanticIntent, SemanticQueryPlan

from .audit import NqlAuditGuard
from .models import GraphQuery


class GraphQueryBuilder:
    """
    图谱查询语句构建器。
    把白名单语义计划转换成模板化 nGQL。
    Builder 只消费 `SemanticQueryPlan`，不会接收原始自然语言。模板里的 Tag、Edge 和字段
    都由代码白名单控制，业务 ID 也会先转义后注入。
    """

    def __init__(self, *, tenant_id: str, audit_guard: NqlAuditGuard | None = None) -> None:
        self._tenant_id = tenant_id
        self._audit_guard = audit_guard or NqlAuditGuard()

    def build(self, plan: SemanticQueryPlan) -> list[GraphQuery]:
        if plan.intent == SemanticIntent.CATEGORY_INVENTORY_DRILLDOWN:
            return self._category_inventory_drilldown(plan)
        if plan.intent == SemanticIntent.SKU_SUPPLY_CONTEXT:
            return self._sku_supply_context(plan)
        if plan.intent == SemanticIntent.WAREHOUSE_INVENTORY_CONTEXT:
            return self._warehouse_inventory_context(plan)
        if plan.intent == SemanticIntent.RISK_ACTION_CONTEXT:
            return self._risk_action_context(plan)
        raise ValueError(f"Unsupported semantic intent: {plan.intent}")

    def _category_inventory_drilldown(self, plan: SemanticQueryPlan) -> list[GraphQuery]:
        category_id = plan.category_id
        if not category_id:
            return [
                self._query(
                    name="lookup_categories",
                    intent=plan.intent.value,
                    statement=(
                        "LOOKUP ON ProductCategory "
                        "YIELD id(vertex) AS category_vid, "
                        "ProductCategory.category_id AS category_id, "
                        "ProductCategory.category_name AS category_name, "
                        "ProductCategory.tenant_id AS tenant_id;"
                    ),
                    expected_columns=["category_vid", "category_id", "category_name", "tenant_id"],
                )
            ]
        category_vid = self._vid("ProductCategory", category_id)
        return [
            self._query(
                name="category_sku_inventory_path",
                intent=plan.intent.value,
                statement=(
                    f'GO FROM "{category_vid}" OVER CAT_HAS_SKU '
                    "YIELD dst(edge) AS sku_vid "
                    "| GO FROM $-.sku_vid OVER INV_BELONGS_TO_SKU REVERSELY "
                    "YIELD $-.sku_vid AS sku_vid, src(edge) AS inventory_vid;"
                ),
                expected_columns=["sku_vid", "inventory_vid"],
            )
        ]

    def _sku_supply_context(self, plan: SemanticQueryPlan) -> list[GraphQuery]:
        sku_id = self._first_or_none(plan.sku_ids)
        if not sku_id:
            return []
        sku_vid = self._vid("SKU", sku_id)
        return [
            self._query(
                name="sku_supply_signal_path",
                intent=plan.intent.value,
                statement=(
                    f'GO FROM "{sku_vid}" OVER FORECAST_PREDICTS_SKU,PO_BELONGS_TO_SKU,TRANSFER_INTRANSIT_FOR_SKU '
                    "REVERSELY YIELD src(edge) AS signal_vid;"
                ),
                expected_columns=["signal_vid"],
            )
        ]

    def _warehouse_inventory_context(self, plan: SemanticQueryPlan) -> list[GraphQuery]:
        warehouse_id = self._first_or_none(plan.warehouse_ids)
        if warehouse_id:
            warehouse_vid = self._vid("Warehouse", warehouse_id)
            statement = (
                f'GO FROM "{warehouse_vid}" OVER INV_LOCATED_AT_WH REVERSELY '
                "YIELD src(edge) AS inventory_vid;"
            )
            return [
                self._query(
                    name="warehouse_inventory_path",
                    intent=plan.intent.value,
                    statement=statement,
                    expected_columns=["inventory_vid"],
                )
            ]
        return [
            self._query(
                name="lookup_onhand_inventory",
                intent=plan.intent.value,
                statement=(
                    "LOOKUP ON OnhandInventory "
                    "YIELD id(vertex) AS inventory_vid, "
                    "OnhandInventory.sku_id AS sku_id, "
                    "OnhandInventory.warehouse_id AS warehouse_id, "
                    "OnhandInventory.onhand_qty AS onhand_qty, "
                    "OnhandInventory.inventory_amount AS inventory_amount, "
                    "OnhandInventory.tenant_id AS tenant_id;"
                ),
                expected_columns=["inventory_vid", "sku_id", "warehouse_id", "onhand_qty", "inventory_amount", "tenant_id"],
            )
        ]

    def _risk_action_context(self, plan: SemanticQueryPlan) -> list[GraphQuery]:
        risk_event_id = self._first_or_none(plan.risk_event_ids)
        if not risk_event_id:
            return []
        risk_vid = self._vid("RiskEvent", risk_event_id)
        return [
            self._query(
                name="risk_action_path",
                intent=plan.intent.value,
                statement=(
                    f'GO FROM "{risk_vid}" OVER RISK_RECOMMENDS_ACTION '
                    "YIELD dst(edge) AS action_vid;"
                ),
                expected_columns=["action_vid"],
            )
        ]

    def _query(self, *, name: str, intent: str, statement: str, expected_columns: list[str]) -> GraphQuery:
        audited = self._audit_guard.assert_allowed(statement)
        return GraphQuery(name=name, statement=audited, intent=intent, expected_columns=expected_columns)

    def _vid(self, tag: str, object_id: str) -> str:
        return f"{self._escape(self._tenant_id)}:{tag}:{self._escape(object_id)}"

    @staticmethod
    def _escape(value: str) -> str:
        return value.replace("\\", "\\\\").replace('"', '\\"')

    @staticmethod
    def _first_or_none(values: list[str]) -> str | None:
        return values[0] if values else None
