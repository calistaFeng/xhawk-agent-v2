from __future__ import annotations

import pytest

from app.repository import Category, Sku
from app.rule_resolver import OntologyRule, RuleResolver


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
