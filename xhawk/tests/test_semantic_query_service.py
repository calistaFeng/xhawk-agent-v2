from __future__ import annotations

import pytest

from app.services import SemanticQueryRequest, SemanticQueryService


class _FakeOntologyDataService:
    def latest_snapshot_id(self) -> str:
        return "SNAP-TEST"


def test_semantic_query_planner_infers_warehouse_inventory_context() -> None:
    service = SemanticQueryService(_FakeOntologyDataService())  # type: ignore[arg-type]

    plan = service.plan(SemanticQueryRequest(user_query="查看 SH001 仓的库存金额和资金占用"))

    assert plan.intent == "warehouse_inventory_context"
    assert plan.warehouse_ids == ["SH001"]
    assert plan.planner_notes


def test_semantic_query_planner_rejects_unknown_intent() -> None:
    service = SemanticQueryService(_FakeOntologyDataService())  # type: ignore[arg-type]

    with pytest.raises(ValueError, match="Unsupported semantic intent"):
        service.plan(SemanticQueryRequest(user_query="随便查一下", intent="free_ngql"))
