from __future__ import annotations

from app.method_provider import (
    calculate_dii,
    calculate_overstock_quantity,
    calculate_sell_through_probability,
    calculate_target_turnover_days,
    calculate_transfer_net_benefit,
    calculate_turnover_days,
)
from app.repository import BatchLot, Category, Sku
from app.rule_resolver import RuleResolver


def test_method_provider_core_calculations_match_mvp_formulae() -> None:
    rules = RuleResolver.load_default()
    category = Category("CAT-FRUIT", "Fruit", "Watch", 0.8, 4.0, 7.0)
    sku = Sku("MAT-FR-005", "Peach", "CAT-FRUIT", "Decline", 0.8, "C", False, 90, 130, 10, 7)

    target_days = calculate_target_turnover_days(category, sku)
    turnover_days = calculate_turnover_days(13600, 43, rules, sku=sku, category=category)
    overstock_qty = calculate_overstock_quantity(13600, 43, target_days)
    dii = calculate_dii(turnover_days, target_days, rules, category=category)
    economics = calculate_transfer_net_benefit(100, sku, rules, category)
    probability = calculate_sell_through_probability(BatchLot("B1", sku.sku_id, "SH001", 230, 2, 1), rules, sku, category)

    assert target_days == 2.5600000000000005
    assert round(turnover_days, 2) == 316.28
    assert round(overstock_qty, 2) == 13489.92
    assert round(dii, 2) == 12354.65
    assert economics.transport_cost == 40.0
    assert economics.avoided_shortage_loss == 220.0
    assert economics.net_benefit == 180.0
    assert round(probability, 4) == 0.1535
