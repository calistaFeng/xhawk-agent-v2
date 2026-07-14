
from __future__ import annotations

from dataclasses import replace
from typing import Any

from ontology.rules import RuleResolver

from ..repository import BatchLot, Category, GraphRepository, InventoryPosition, Sku
from ..schemas import (
    CalcAbcBreakdownRequest,
    CalcDeadStockAmountRequest,
    CalcFefoComplianceRequest,
    CalcInventoryAmountRequest,
    CalcNearExpiryAmountRequest,
    CalcResponse,
    CalcSellThroughProbabilityRequest,
    CalcTransferNetBenefitRequest,
    CalcTurnoverRequest,
)
from .method_provider import (
    calculate_abc_breakdown,
    calculate_dead_stock_amount,
    calculate_inventory_amount,
    calculate_near_expiry_amount,
    calculate_sell_through_probability,
    calculate_target_turnover_days,
    calculate_transfer_net_benefit,
    calculate_turnover_days,
    is_fefo_compliant,
)


#TODO ：计算服务
class CalcService:
    """面向 Dify 工具节点的计算服务。
    这里负责把 API 请求转换为领域对象，再调用 method_provider 中的纯计算函数。
    """

    def __init__(self, repository: GraphRepository, rule_resolver: RuleResolver | None = None) -> None:
        self.repository = repository
        self.rules = rule_resolver or RuleResolver.load_default()

    def inventory_amount(self, payload: CalcInventoryAmountRequest) -> CalcResponse:
        """计算指定 SKU 或仓库范围下的库存金额。"""
        # 1. 获取 SKU 和库存位置，若请求显式传入 qty/unit_cost，则优先使用请求值。
        sku = self._get_sku(payload.sku_id)
        position = self._position_for(payload.sku_id, payload.warehouse_id)
        qty = float(payload.qty if payload.qty is not None else (position.qty if position else 0.0))
        unit_cost = float(payload.unit_cost if payload.unit_cost is not None else sku.unit_cost)

        # 2. 调用纯计算函数，API 层返回公式证据，便于 Dify tool 节点解释结果。
        amount = calculate_inventory_amount(qty, unit_cost)
        return CalcResponse(
            calculation="inventory_amount",
            inputs={"sku_id": sku.sku_id, "warehouse_id": payload.warehouse_id, "qty": qty, "unit_cost": unit_cost},
            result={"inventory_amount": amount},
            evidence=[{"formula": "qty * unit_cost"}],
        )

    def transfer_net_benefit(self, payload: CalcTransferNetBenefitRequest) -> CalcResponse:
        """计算调拨动作的运输成本、缺货损失规避和净收益。"""
        # 1. 调拨收益需要 SKU 成本和品类规则上下文。
        sku = self._get_sku(payload.sku_id)
        category = self._get_category(sku.category_id)

        # 2. 具体费率和损失率由 method_provider 通过 RuleResolver 获取。
        economics = calculate_transfer_net_benefit(payload.quantity, sku, self.rules, category)
        inputs: dict[str, Any] = {
            "sku_id": sku.sku_id,
            "quantity": payload.quantity,
            "unit_cost": sku.unit_cost,
            "from_warehouse_id": payload.from_warehouse_id,
            "to_warehouse_id": payload.to_warehouse_id,
        }
        return CalcResponse(
            calculation="transfer_net_benefit",
            inputs=inputs,
            result={
                "transport_cost": economics.transport_cost,
                "avoided_shortage_loss": economics.avoided_shortage_loss,
                "net_benefit": economics.net_benefit,
            },
            rule_keys=economics.rule_keys,
            rule_values=economics.rule_values,
            evidence=[{"formula": "quantity * unit_cost * shortage_loss_rate - quantity * unit_cost * transport_cost_rate"}],
        )

    def fefo_compliance(self, payload: CalcFefoComplianceRequest) -> CalcResponse:
        """判断批次是否满足 FEFO 调拨白名单前置条件。"""
        # 1. 找到目标批次后，根据批次所属 SKU 读取对应 FEFO 规则。
        lot = self._get_lot(payload.batch_id, payload.sku_id, payload.warehouse_id)
        sku = self._get_sku(lot.sku_id)
        key = "batch.fefo_transfer_min_rank"
        rule_value = self.rules.get(key, sku=sku)
        compliant = is_fefo_compliant(lot, self.rules, sku=sku)
        return CalcResponse(
            calculation="fefo_compliance",
            inputs={
                "batch_id": lot.batch_id,
                "sku_id": lot.sku_id,
                "warehouse_id": lot.warehouse_id,
                "fefo_rank": lot.fefo_rank,
            },
            result={"fefo_compliant": compliant, "actionable_for_transfer_whitelist": not compliant},
            rule_keys=[key],
            rule_values={key: rule_value},
            evidence=[{"condition": f"fefo_rank < {key}"}],
        )

    def turnover(self, payload: CalcTurnoverRequest) -> CalcResponse:
        """计算实际周转天数，并返回规则修正后的目标周转天数。"""
        # 1. 周转计算既可使用请求传入的 what-if 数量，也可回落到当前库存位置。
        sku = self._get_sku(payload.sku_id)
        category = self._get_category(sku.category_id)
        position = self._position_for(payload.sku_id, payload.warehouse_id)
        qty = float(payload.qty if payload.qty is not None else (position.qty if position else 0.0))
        daily_sales_qty = float(
            payload.daily_sales_qty if payload.daily_sales_qty is not None else (position.daily_sales_qty if position else 0.0)
        )
        key = "turnover.no_sales_sentinel"
        # 2. 无销量时由规则哨兵值兜底，避免除零。
        turnover_days = calculate_turnover_days(qty, daily_sales_qty, self.rules, sku=sku, category=category)
        target_days = calculate_target_turnover_days(category, sku)
        return CalcResponse(
            calculation="turnover",
            inputs={
                "sku_id": sku.sku_id,
                "warehouse_id": payload.warehouse_id,
                "qty": qty,
                "daily_sales_qty": daily_sales_qty,
            },
            result={"turnover_days": turnover_days, "target_turnover_days": target_days},
            rule_keys=[key],
            rule_values={key: self.rules.get(key, sku=sku, category=category)},
            evidence=[{"formula": "qty / daily_sales_qty, or no_sales_sentinel when daily_sales_qty is 0"}],
        )

    def sell_through_probability(self, payload: CalcSellThroughProbabilityRequest) -> CalcResponse:
        """计算短保批次在剩余货架期内的售罄概率。"""
        # 1. 请求可以覆盖批次数量和剩余天数，用于模拟促销或时间推进场景。
        lot = self._lot_from_probability_payload(payload)
        sku = self._get_sku(lot.sku_id)
        category = self._get_category(sku.category_id)
        key = "batch.prob_base_turnover"
        probability = calculate_sell_through_probability(lot, self.rules, sku=sku, category=category)
        return CalcResponse(
            calculation="sell_through_probability",
            inputs={
                "batch_id": lot.batch_id,
                "sku_id": lot.sku_id,
                "warehouse_id": lot.warehouse_id,
                "qty": lot.qty,
                "remaining_days": lot.remaining_days,
            },
            result={"sell_through_probability": probability},
            rule_keys=[key],
            rule_values={key: self.rules.get(key, sku=sku, category=category)},
            evidence=[{"formula": "1 - exp(-expected_sales / qty)"}],
        )

    def near_expiry_amount(self, payload: CalcNearExpiryAmountRequest) -> CalcResponse:
        """计算指定品类/仓库范围下的近效期批次库存金额。"""
        skus = self._skus_for_scope(payload.category_id)
        sku_map = {sku.sku_id: sku for sku in skus}
        category = self._get_category(payload.category_id) if payload.category_id else None
        lots = self.repository.batch_lots(
            list(sku_map.keys()), [payload.warehouse_id] if payload.warehouse_id else []
        )
        key = "batch.critical_days"
        amount = calculate_near_expiry_amount(lots, sku_map, self.rules, category=category)
        return CalcResponse(
            calculation="near_expiry_amount",
            inputs={"category_id": payload.category_id, "warehouse_id": payload.warehouse_id, "lot_count": len(lots)},
            result={"near_expiry_amount": amount},
            rule_keys=[key],
            rule_values={key: self.rules.get(key, category=category)},
            evidence=[{"formula": "sum(lot.qty * sku.unit_cost) where lot.remaining_days <= batch.critical_days"}],
        )

    def dead_stock_amount(self, payload: CalcDeadStockAmountRequest) -> CalcResponse:
        """计算指定品类/仓库范围下的呆滞库存金额。"""
        skus = self._skus_for_scope(payload.category_id)
        sku_map = {sku.sku_id: sku for sku in skus}
        category = self._get_category(payload.category_id) if payload.category_id else None
        positions = [
            position
            for position in self.repository.inventory_positions([payload.warehouse_id] if payload.warehouse_id else [])
            if position.sku_id in sku_map
        ]
        key = "dead_stock.max_daily_sales_qty"
        amount = calculate_dead_stock_amount(positions, sku_map, self.rules, category=category)
        return CalcResponse(
            calculation="dead_stock_amount",
            inputs={
                "category_id": payload.category_id,
                "warehouse_id": payload.warehouse_id,
                "position_count": len(positions),
            },
            result={"dead_stock_amount": amount},
            rule_keys=[key],
            rule_values={key: self.rules.get(key, category=category)},
            evidence=[
                {"formula": "sum(position.qty * sku.unit_cost) where daily_sales_qty <= dead_stock.max_daily_sales_qty and qty > 0"}
            ],
        )

    def abc_breakdown(self, payload: CalcAbcBreakdownRequest) -> CalcResponse:
        """计算指定品类范围（或全量）下的 ABC 分类库存金额占比。"""
        skus = self._skus_for_scope(payload.category_id)
        sku_ids = {sku.sku_id for sku in skus}
        positions_by_sku: dict[str, list[InventoryPosition]] = {}
        for position in self.repository.inventory_positions([]):
            if position.sku_id in sku_ids:
                positions_by_sku.setdefault(position.sku_id, []).append(position)
        breakdown = calculate_abc_breakdown(skus, positions_by_sku)
        return CalcResponse(
            calculation="abc_breakdown",
            inputs={"category_id": payload.category_id, "sku_count": len(skus)},
            result={"abc_breakdown": breakdown},
            evidence=[{"formula": "sum(qty * unit_cost) grouped by sku.abc_class, normalized to share of total"}],
        )

    def _skus_for_scope(self, category_id: str | None) -> list[Sku]:
        """按可选品类范围过滤 SKU；不传 category_id 时返回全量 SKU。"""
        skus = self.repository.skus()
        if category_id:
            return [sku for sku in skus if sku.category_id == category_id]
        return skus

    def _get_category(self, category_id: str) -> Category:
        """从 repository 查询品类对象，找不到时抛出业务错误。"""
        for category in self.repository.categories():
            if category.category_id == category_id:
                return category
        raise ValueError(f"Unknown category_id: {category_id}")

    def _get_sku(self, sku_id: str) -> Sku:
        """从 repository 查询 SKU 对象，找不到时抛出业务错误。"""
        for sku in self.repository.skus():
            if sku.sku_id == sku_id:
                return sku
        raise ValueError(f"Unknown sku_id: {sku_id}")

    def _position_for(self, sku_id: str, warehouse_id: str | None = None) -> InventoryPosition | None:
        """获取单仓库存；不指定仓库时聚合为虚拟 ALL 库存位置。"""
        # 1. 先按可选仓库范围读取库存，再过滤指定 SKU。
        positions = [
            position
            for position in self.repository.inventory_positions([warehouse_id] if warehouse_id else [])
            if position.sku_id == sku_id
        ]
        if not positions:
            return None
        if warehouse_id:
            return positions[0]

        # 2. 未指定仓库时聚合为虚拟 ALL，用于全局计算接口。
        qty = sum(position.qty for position in positions)
        daily_sales_qty = sum(position.daily_sales_qty for position in positions)
        in_transit = sum(position.in_transit_po_qty for position in positions)
        return InventoryPosition(sku_id=sku_id, warehouse_id="ALL", qty=qty, daily_sales_qty=daily_sales_qty, in_transit_po_qty=in_transit)

    def _get_lot(
        self,
        batch_id: str | None = None,
        sku_id: str | None = None,
        warehouse_id: str | None = None,
    ) -> BatchLot:
        """按批次、SKU 或仓库范围查询第一个匹配批次。"""
        # 批次级计算至少需要 batch_id 或 sku_id，避免误扫全量批次。
        if not batch_id and not sku_id:
            raise ValueError("batch_id or sku_id is required for batch-level calculations.")
        lots = self.repository.batch_lots([sku_id] if sku_id else [], [warehouse_id] if warehouse_id else [])
        if batch_id:
            lots = [lot for lot in lots if lot.batch_id == batch_id]
        if not lots:
            raise ValueError("No batch lot matched the provided identifiers.")
        return lots[0]

    def _lot_from_probability_payload(self, payload: CalcSellThroughProbabilityRequest) -> BatchLot:
        """支持在请求中覆盖批次数量和剩余天数，便于做 what-if 计算。"""
        lot = self._get_lot(payload.batch_id, payload.sku_id, payload.warehouse_id)
        if payload.qty is None and payload.remaining_days is None:
            return lot
        # 使用 dataclasses.replace 保持原批次其他字段不变，只覆盖 what-if 字段。
        return replace(
            lot,
            qty=float(payload.qty if payload.qty is not None else lot.qty),
            remaining_days=int(payload.remaining_days if payload.remaining_days is not None else lot.remaining_days),
        )
