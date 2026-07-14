from __future__ import annotations

from typing import Any

import pytest

from ontology.query import GraphQueryBuilder, GraphReasoningService, NqlAuditGuard
from ontology.query.models import GraphQuery
from ontology.semantic import OntologySemanticService, SemanticIntent, SemanticQueryRequest


def test_ontology_semantic_service_resolves_terms_to_whitelist_entities() -> None:
    service = OntologySemanticService.load_default()

    entity = service.resolve_term("水果")
    metric = service.resolve_term("库存有点高")

    assert entity is not None
    assert getattr(entity, "entity_type") == "ProductCategory"
    assert getattr(entity, "business_id") == "CAT-FRUIT"
    assert metric is not None
    assert getattr(metric, "metric_id") == "overstock_rate"


def test_ontology_semantic_service_builds_category_drilldown_plan() -> None:
    service = OntologySemanticService.load_default()

    plan = service.plan(SemanticQueryRequest(user_query="水果品类库存有点高，帮我看结构性失衡"))

    assert plan.intent == SemanticIntent.CATEGORY_INVENTORY_DRILLDOWN
    assert plan.category_id == "CAT-FRUIT"
    assert "overstock_rate" in plan.metric_ids()
    assert plan.planner_notes


def test_graph_query_builder_generates_audited_ngql_from_semantic_plan() -> None:
    semantic = OntologySemanticService.load_default()
    plan = semantic.plan(SemanticQueryRequest(user_query="水果品类库存有点高"))
    builder = GraphQueryBuilder(tenant_id="T001")

    queries = builder.build(plan)

    assert queries[0].name == "category_sku_inventory_path"
    assert 'GO FROM "T001:ProductCategory:CAT-FRUIT" OVER CAT_HAS_SKU' in queries[0].statement
    assert "INV_BELONGS_TO_SKU REVERSELY" in queries[0].statement


def test_nql_audit_guard_rejects_write_or_ddl_statements() -> None:
    guard = NqlAuditGuard()

    with pytest.raises(ValueError, match="Unsafe nGQL rejected"):
        guard.assert_allowed('DELETE VERTEX "T001:SKU:MAT-FR-005";')

    with pytest.raises(ValueError, match="Unsafe nGQL rejected"):
        guard.assert_allowed('USE xhawk_ontology; GO FROM "T001:SKU:MAT-FR-005" OVER PO_BELONGS_TO_SKU;')


def test_graph_reasoning_service_wraps_rows_as_relation_paths() -> None:
    class FakeExecutor:
        def execute_audited(self, query: GraphQuery) -> dict[str, Any]:
            return {
                "query_name": query.name,
                "intent": query.intent,
                "statement": query.statement,
                "rows": [
                    {
                        "sku_vid": "T001:SKU:MAT-FR-005",
                        "inventory_vid": "T001:OnhandInventory:MAT-FR-005@SH001",
                    }
                ],
                "row_count": 1,
                "vids": ["T001:SKU:MAT-FR-005", "T001:OnhandInventory:MAT-FR-005@SH001"],
            }

    semantic = OntologySemanticService.load_default()
    plan = semantic.plan(SemanticQueryRequest(user_query="水果品类库存有点高"))
    reasoning = GraphReasoningService(
        query_builder=GraphQueryBuilder(tenant_id="T001"),
        graph_executor=FakeExecutor(),
    )

    context = reasoning.build_context(plan)

    assert context["enabled"] is True
    assert context["generated_queries"][0]["name"] == "category_sku_inventory_path"
    assert context["graph_paths"][0]["nodes"][0]["tag"] == "SKU"
    assert "SKU:MAT-FR-005" in context["graph_paths"][0]["evidence"]["relation_path_text"]
