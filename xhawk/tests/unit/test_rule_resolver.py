from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.repository import Category, Sku
from ontology.rules import GraphRuleSource, JsonRuleSource, OntologyRule, RuleResolver


class FakeRuleGraphQuery:
    """GraphRuleSource 测试用假图谱查询器。"""

    def lookup_tag(self, tag: str, fields: list[str]) -> list[dict]:
        assert tag == "OntologyRule"
        assert "rule_key" in fields
        return [
            {
                "rule_key": "transfer.nearby_warehouse_list",
                "value_json": '["SH001", "NJ001"]',
                "value_type": "array",
                "scope": "GLOBAL",
                "target_id": "",
                "unit": "warehouse_id_list",
                "rule_type": "POLICY",
                "business_owner": "logistics_planning",
                "configurable": True,
                "calibration_required": False,
                "description": "近仓白名单。",
                "version": 3,
                "effective_from": "2026-07-01T00:00:00",
                "updated_by": "planner",
                "source": "nebula",
            },
            {
                "rule_key": "shelf.short_life_days",
                "value_json": "7",
                "value_type": "integer",
                "scope": "CATEGORY",
                "target_id": "CAT-FRUIT",
                "unit": "days",
                "rule_type": "THRESHOLD",
                "business_owner": "inventory_planning",
                "configurable": True,
                "calibration_required": False,
                "description": "水果短保线。",
                "version": 2,
                "effective_from": "2026-07-01T00:00:00",
                "updated_by": "planner",
                "source": "nebula",
            },
        ]


def test_rule_resolver_reads_global_default() -> None:
    resolver = RuleResolver([OntologyRule(key="shelf.short_life_days", value=10)])

    assert resolver.get("shelf.short_life_days") == 10


def test_rule_resolver_category_overrides_global() -> None:
    resolver = RuleResolver(
        [
            OntologyRule(key="shelf.short_life_days", value=10),
            OntologyRule(key="shelf.short_life_days", value=7, scope="CATEGORY", target_id="CAT-FRUIT"),
        ]
    )
    category = Category("CAT-FRUIT", "Fruit", "Watch", 1.0, 4.0, 7.0)

    assert resolver.get("shelf.short_life_days", category=category) == 7


def test_rule_resolver_sku_overrides_category() -> None:
    resolver = RuleResolver(
        [
            OntologyRule(key="shelf.short_life_days", value=10),
            OntologyRule(key="shelf.short_life_days", value=7, scope="CATEGORY", target_id="CAT-FRUIT"),
            OntologyRule(key="shelf.short_life_days", value=3, scope="SKU", target_id="SKU-STRAW"),
        ]
    )
    sku = Sku("SKU-STRAW", "Strawberry", "CAT-FRUIT", "Growth", 1.0, "A", True, 10, 20, 8, 5)

    assert resolver.get("shelf.short_life_days", sku=sku) == 3


def test_rule_resolver_missing_key_uses_default_or_raises() -> None:
    resolver = RuleResolver([])

    assert resolver.get("missing", default=123) == 123
    with pytest.raises(KeyError):
        resolver.get("missing")


def test_json_rule_source_reads_enterprise_metadata(tmp_path: Path) -> None:
    rule_path = tmp_path / "rules.json"
    rule_path.write_text(
        json.dumps(
            {
                "rules": [
                    {
                        "key": "transfer.transport_cost_rate",
                        "scope": "GLOBAL",
                        "value": 0.04,
                        "value_type": "number",
                        "unit": "ratio",
                        "rule_type": "CALIBRATION_PARAMETER",
                        "business_owner": "inventory_planning",
                        "configurable": True,
                        "calibration_required": True,
                        "version": 2,
                        "effective_from": "2026-07-01",
                        "updated_by": "planning_admin",
                        "description": "运输成本率。",
                    }
                ]
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    center = RuleResolver.from_source(JsonRuleSource(rule_path))
    match = center.resolve("transfer.transport_cost_rate")
    rule = center.rules()[0]

    assert match.value == 0.04
    assert match.rule_type == "CALIBRATION_PARAMETER"
    assert match.unit == "ratio"
    assert match.business_owner == "inventory_planning"
    assert match.calibration_required is True
    assert match.source == "json"
    assert rule.unit == "ratio"
    assert rule.business_owner == "inventory_planning"
    assert rule.calibration_required is True


def test_rule_resolver_load_uses_rule_center_source(tmp_path: Path) -> None:
    rule_path = tmp_path / "rules.json"
    rule_path.write_text(
        json.dumps(
            [
                {
                    "key": "grade.category.dii_p1",
                    "scope": "CATEGORY",
                    "target_id": "CAT-FRUIT",
                    "value": 280,
                    "rule_type": "THRESHOLD",
                },
                {"key": "grade.category.dii_p1", "scope": "GLOBAL", "value": 300},
            ]
        ),
        encoding="utf-8",
    )
    category = Category("CAT-FRUIT", "Fruit", "Watch", 1.0, 4.0, 7.0)

    resolver = RuleResolver.load(rule_path)

    assert resolver.get("grade.category.dii_p1", category=category) == 280
    assert resolver.resolve("grade.category.dii_p1", category=category).rule_type == "THRESHOLD"


def test_default_rule_json_has_governance_fields() -> None:
    resolver = RuleResolver.load_default()

    rules = resolver.rules()

    assert rules
    assert all(rule.unit for rule in rules)
    assert all(rule.rule_type for rule in rules)
    assert all(rule.business_owner for rule in rules)
    assert all(rule.effective_from for rule in rules)
    assert all(rule.updated_by for rule in rules)


def test_graph_rule_source_reads_nebula_rule_rows() -> None:
    resolver = RuleResolver.from_source(GraphRuleSource(FakeRuleGraphQuery()))
    category = Category("CAT-FRUIT", "Fruit", "Watch", 1.0, 4.0, 7.0)

    assert resolver.get("transfer.nearby_warehouse_list") == ["SH001", "NJ001"]
    assert resolver.get("shelf.short_life_days", category=category) == 7
    match = resolver.resolve("shelf.short_life_days", category=category)
    assert match.scope == "CATEGORY"
    assert match.target_id == "CAT-FRUIT"
    assert match.version == 2
    assert match.unit == "days"
    assert match.business_owner == "inventory_planning"
    assert match.source == "nebula"


def test_graph_rule_source_calls_lookup_tag_for_ontology_rule() -> None:
    class RecordingRuleGraphQuery:
        def __init__(self) -> None:
            self.calls: list[tuple[str, list[str]]] = []

        def lookup_tag(self, tag: str, fields: list[str]) -> list[dict]:
            self.calls.append((tag, fields))
            return [
                {
                    "rule_key": "grade.category.dii_p1",
                    "value_json": "300",
                    "value_type": "integer",
                    "scope": "GLOBAL",
                    "target_id": "",
                }
            ]

    query = RecordingRuleGraphQuery()

    resolver = RuleResolver.from_source(GraphRuleSource(query))

    assert resolver.get("grade.category.dii_p1") == 300
    assert query.calls == [("OntologyRule", GraphRuleSource.FIELDS)]


def test_graph_rule_source_rejects_empty_nebula_rule_rows() -> None:
    class EmptyRuleGraphQuery:
        def lookup_tag(self, tag: str, fields: list[str]) -> list[dict]:
            return []

    with pytest.raises(RuntimeError, match="OntologyRule returned no rows"):
        GraphRuleSource(EmptyRuleGraphQuery()).load_rules()
