from __future__ import annotations

from app.repository import BatchLot, Category, InventoryPosition, Sku
from app.services.method_provider import (
    calculate_abc_breakdown,
    calculate_dead_stock_amount,
    calculate_dii,
    calculate_near_expiry_amount,
    calculate_overstock_quantity,
    calculate_sell_through_probability,
    calculate_target_turnover_days,
    calculate_transfer_net_benefit,
    calculate_turnover_days,
)
from ontology.rules import RuleResolver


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


def test_calculate_near_expiry_amount_uses_critical_days_boundary() -> None:
    rules = RuleResolver.load_default()
    category = Category("CAT-FRUIT", "Fruit", "Watch", 0.8, 4.0, 7.0)
    sku = Sku("MAT-FR-005", "Peach", "CAT-FRUIT", "Decline", 0.8, "C", False, 90, 130, 10, 7)
    sku_by_id = {sku.sku_id: sku}
    lots = [
        BatchLot("B1", sku.sku_id, "SH001", 100, 3, 1),  # remaining_days == critical_days(3)，纳入
        BatchLot("B2", sku.sku_id, "SH001", 50, 4, 2),  # 超过阈值，不纳入
    ]

    amount = calculate_near_expiry_amount(lots, sku_by_id, rules, category=category)

    assert amount == 1000.0


def test_calculate_dead_stock_amount_requires_zero_sales_and_positive_qty() -> None:
    rules = RuleResolver.load_default()
    category = Category("CAT-FRUIT", "Fruit", "Watch", 0.8, 4.0, 7.0)
    sku = Sku("MAT-FR-005", "Peach", "CAT-FRUIT", "Decline", 0.8, "C", False, 90, 130, 10, 7)
    sku_by_id = {sku.sku_id: sku}
    positions = [
        InventoryPosition(sku.sku_id, "SH001", 200, 0),  # 日均动销为 0 且有库存，判定呆滞
        InventoryPosition(sku.sku_id, "NJ001", 150, 5),  # 有动销，不判定呆滞
        InventoryPosition(sku.sku_id, "WH001", 0, 0),  # 无库存，不判定呆滞
    ]

    amount = calculate_dead_stock_amount(positions, sku_by_id, rules, category=category)

    assert amount == 2000.0


def test_calculate_abc_breakdown_normalizes_to_share_of_total() -> None:
    sku_a = Sku("SKU-A", "A 品", "CAT-FRUIT", "Growth", 1.0, "A", True, 10, 20, 10, 30)
    sku_c = Sku("SKU-C", "C 品", "CAT-FRUIT", "Decline", 0.8, "C", False, 5, 10, 5, 30)
    positions_by_sku = {
        sku_a.sku_id: [InventoryPosition(sku_a.sku_id, "SH001", 100, 10)],
        sku_c.sku_id: [InventoryPosition(sku_c.sku_id, "SH001", 200, 10)],
    }

    breakdown = calculate_abc_breakdown([sku_a, sku_c], positions_by_sku)

    assert breakdown == {"A": 0.5, "C": 0.5}


def test_calculate_abc_breakdown_returns_zero_shares_when_no_inventory() -> None:
    sku_a = Sku("SKU-A", "A 品", "CAT-FRUIT", "Growth", 1.0, "A", True, 10, 20, 10, 30)

    breakdown = calculate_abc_breakdown([sku_a], {})

    assert breakdown == {"A": 0.0}
