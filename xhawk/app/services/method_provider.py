"""计算服务：提供纯计算函数，供 Dify 工具节点调用。"""
from __future__ import annotations

from dataclasses import dataclass
from math import exp
from typing import Any

from ontology.rules import RuleResolver

from ..repository import BatchLot, Category, InventoryPosition, Sku


@dataclass(frozen=True)
class TransferEconomics:
    """调拨收益计算的结构化结果，供诊断和计算接口共同复用。"""
    quantity: float
    transport_cost: float
    avoided_shortage_loss: float
    net_benefit: float
    rule_keys: list[str]
    rule_values: dict[str, Any]


def calculate_inventory_amount(qty: float, unit_cost: float) -> float:
    """库存金额 = 数量 * 单位成本。"""
    return float(qty) * float(unit_cost)


def calculate_position_inventory_amount(position: InventoryPosition, sku: Sku) -> float:
    """基于库存位置和 SKU 成本计算库存金额。"""
    return calculate_inventory_amount(position.qty, sku.unit_cost)


def calculate_turnover_days(
    qty: float,
    daily_sales_qty: float,
    rules: RuleResolver,
    sku: Sku | None = None,
    category: Category | None = None,
) -> float:
    """计算周转天数；无销量时使用规则中的哨兵值避免除零。"""
    if daily_sales_qty:
        return float(qty) / float(daily_sales_qty)
    return float(rules.get("turnover.no_sales_sentinel", sku=sku, category=category))


def calculate_target_turnover_days(category: Category, sku: Sku) -> float:
    """按品类角色系数和 SKU 生命周期系数修正目标周转天数。"""
    return category.target_turnover_days * category.role_coeff * sku.lifecycle_coeff


def calculate_dii(
    actual_turnover_days: float,
    target_turnover_days: float,
    rules: RuleResolver,
    category: Category | None = None,
) -> float:
    """DII = 实际周转天数 / 目标周转天数 * 规则缩放系数。"""
    if not target_turnover_days:
        return 0.0
    scale = float(rules.get("dii.scale_factor", category=category))
    return (float(actual_turnover_days) / float(target_turnover_days)) * scale


def calculate_overstock_quantity(qty: float, daily_sales_qty: float, target_days: float) -> float:
    """计算超过目标周转库存的数量。"""
    return max(float(qty) - float(target_days) * float(daily_sales_qty), 0.0)


def calculate_transfer_net_benefit(
    quantity: float,
    sku: Sku,
    rules: RuleResolver,
    category: Category | None = None,
) -> TransferEconomics:
    """计算调拨净收益，规则项来自 RuleResolver 以支持 SKU/品类覆盖。"""
    rule_keys = ["transfer.transport_cost_rate", "transfer.shortage_loss_rate"]
    rule_values = rules.values(rule_keys, sku=sku, category=category)
    transport_cost = float(quantity) * sku.unit_cost * float(rule_values["transfer.transport_cost_rate"])
    avoided_shortage_loss = float(quantity) * sku.unit_cost * float(rule_values["transfer.shortage_loss_rate"])
    return TransferEconomics(
        quantity=float(quantity),
        transport_cost=transport_cost,
        avoided_shortage_loss=avoided_shortage_loss,
        net_benefit=avoided_shortage_loss - transport_cost,
        rule_keys=rule_keys,
        rule_values=rule_values,
    )


def calculate_transfer_hours(from_warehouse_id: str, rules: RuleResolver) -> float:
    """按起始仓是否在近仓清单中估算调拨耗时。"""
    nearby = set(rules.get("transfer.nearby_warehouse_list"))
    key = "transfer.hours_nearby" if from_warehouse_id in nearby else "transfer.hours_distant"
    return float(rules.get(key))


def needs_l5_check(sku: Sku, rules: RuleResolver, category: Category | None = None) -> bool:
    """短保 SKU 的调拨计划需要进入 L5 批次检查。"""
    return sku.shelf_life_days <= int(rules.get("shelf.l5_check_max_days", sku=sku, category=category))


def is_short_life(sku: Sku, rules: RuleResolver, category: Category | None = None) -> bool:
    """判断 SKU 是否属于短保商品。"""
    return sku.shelf_life_days <= int(rules.get("shelf.short_life_days", sku=sku, category=category))


def is_severe_overstock(
    turnover_days: float,
    target_days: float,
    sku: Sku,
    rules: RuleResolver,
    category: Category | None = None,
) -> bool:
    """当实际周转超过目标周转的规则倍数时，判定为严重过量库存。"""
    multiplier = float(rules.get("overstock.severe_multiplier", sku=sku, category=category))
    return turnover_days > target_days * multiplier


def calculate_sell_through_probability(
    lot: BatchLot,
    rules: RuleResolver,
    sku: Sku | None = None,
    category: Category | None = None,
) -> float:
    """用剩余货架期和基础周转规则估算批次售罄概率。"""
    base_turnover = float(rules.get("batch.prob_base_turnover", sku=sku, category=category))
    if lot.qty <= 0:
        return 1.0
    expected_sales = max(lot.remaining_days, 0) * max(lot.qty / base_turnover, 1)
    return max(0.0, min(1.0, 1 - exp(-expected_sales / lot.qty)))


def calculate_expected_loss_qty(lot: BatchLot, sell_through_probability: float) -> float:
    """根据售罄概率估算批次剩余损失数量。"""
    return max(lot.qty * (1 - sell_through_probability), 0.0)


def requires_batch_disposition(
    lot: BatchLot,
    sell_through_probability: float,
    rules: RuleResolver,
    sku: Sku | None = None,
    category: Category | None = None,
) -> bool:
    """判断批次是否需要促销、清结或报损风险处置。"""
    critical_days = int(rules.get("batch.critical_days", sku=sku, category=category))
    min_probability = float(rules.get("batch.sellthrough_min_prob", sku=sku, category=category))
    return lot.remaining_days <= critical_days or sell_through_probability < min_probability


def is_fefo_compliant(lot: BatchLot, rules: RuleResolver, sku: Sku | None = None) -> bool:
    """按 FEFO 排名判断批次是否可被优先调拨。"""
    min_rank = int(rules.get("batch.fefo_transfer_min_rank", sku=sku))
    return lot.fefo_rank < min_rank


def calculate_near_expiry_amount(
    lots: list[BatchLot],
    sku_by_id: dict[str, Sku],
    rules: RuleResolver,
    category: Category | None = None,
) -> float:
    """近效期金额：剩余天数不超过批次关键阈值（复用 batch.critical_days）的批次库存金额汇总。"""
    total = 0.0
    for lot in lots:
        sku = sku_by_id.get(lot.sku_id)
        if sku is None:
            continue
        critical_days = int(rules.get("batch.critical_days", sku=sku, category=category))
        if lot.remaining_days <= critical_days:
            total += float(lot.qty) * sku.unit_cost
    return total


def calculate_dead_stock_amount(
    positions: list[InventoryPosition],
    sku_by_id: dict[str, Sku],
    rules: RuleResolver,
    category: Category | None = None,
) -> float:
    """呆滞库存金额：日均动销不超过呆滞阈值且仍有库存的库存位置金额汇总。"""
    total = 0.0
    for position in positions:
        sku = sku_by_id.get(position.sku_id)
        if sku is None:
            continue
        threshold = float(rules.get("dead_stock.max_daily_sales_qty", sku=sku, category=category))
        if position.qty > 0 and position.daily_sales_qty <= threshold:
            total += float(position.qty) * sku.unit_cost
    return total


def calculate_abc_breakdown(
    skus: list[Sku],
    positions_by_sku: dict[str, list[InventoryPosition]],
) -> dict[str, float]:
    """按 ABC 分级汇总库存金额占比；无库存时各分级占比为 0。"""
    amount_by_class: dict[str, float] = {}
    for sku in skus:
        positions = positions_by_sku.get(sku.sku_id, [])
        sku_amount = sum(float(position.qty) * sku.unit_cost for position in positions)
        amount_by_class[sku.abc_class] = amount_by_class.get(sku.abc_class, 0.0) + sku_amount
    total = sum(amount_by_class.values())
    if not total:
        return {abc_class: 0.0 for abc_class in amount_by_class}
    return {abc_class: amount / total for abc_class, amount in amount_by_class.items()}


def recommend_batch_disposition(
    lot: BatchLot,
    sell_through_probability: float,
    rules: RuleResolver,
    sku: Sku | None = None,
    category: Category | None = None,
) -> str:
    """根据货架期和售罄概率生成批次处置建议文本。"""
    clearance_days = int(rules.get("batch.clearance_days", sku=sku, category=category))
    clearance_discount = float(rules.get("batch.clearance_discount", sku=sku, category=category))
    promo_threshold = float(rules.get("batch.promo_prob_threshold", sku=sku, category=category))
    moderate_discount = float(rules.get("batch.promo_moderate_discount", sku=sku, category=category))
    light_discount = float(rules.get("batch.promo_light_discount", sku=sku, category=category))
    if lot.remaining_days <= clearance_days:
        return f"{clearance_discount:g} discount clearance and block cross-warehouse transfer"
    if sell_through_probability < promo_threshold:
        return f"{moderate_discount:g} discount promotion, prioritize local depletion"
    return f"{light_discount:g} discount promotion and continue sell-through monitoring"
