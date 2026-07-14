from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from app.repository import InventoryPosition, Sku
    from ontology.services import OntologyDataService


@dataclass(frozen=True)
class TransferOpportunity:
    """跨仓调拨机会。
    用于描述某个 SKU 从冗余仓调拨到缺货仓的建议数量、单位成本和预估净收益。
    """
    source_warehouse_id: str
    source_warehouse_name: str
    target_warehouse_id: str
    target_warehouse_name: str
    sku_id: str
    sku_name: str
    available_qty: float
    shortage_qty: float
    suggested_qty: float
    unit_cost: float
    transfer_net_benefit: float


@dataclass(frozen=True)
class WarehouseInventorySummary:
    """仓库库存摘要。
    汇总单个仓库的库存数量、库存金额，以及按安全库存规则判断出的超储/缺货 SKU 数量。
    """
    warehouse_id: str
    warehouse_name: str
    region: str
    total_inventory_amount: float
    total_qty: float
    overstock_count: int
    shortage_count: int


class InventoryGraphRelationService:
    """库存通关系分析服务。
    库存领域的 Python 关系分析能力，例如跨仓调拨、仓库摘要、供应链路径、风险传播、区域平衡
    自然语言语义映射、nGQL 生成和图谱路径推理统一由 `ontology.semantic` / `ontology.query` 负责。
    """
    TRANSFER_COST_PER_UNIT = 2.0

    def __init__(self, ontology_service: OntologyDataService) -> None:
        """初始化库存关系分析服务。
        Args:
            ontology_service (OntologyDataService): 本体业务数据服务，负责提供统一后的多源数据。
        """
        self._ontology = ontology_service

    def find_transfer_opportunities(self, sku_id: str | None = None) -> list[TransferOpportunity]:
        """
        找出跨仓调拨机会：从冗余仓库调拨到缺货仓库。
        Args:
            sku_id (str | None): 可选参数。指定需要分析的 SKU ID。若为 None，则分析所有 SKU。
        Returns:
            list[TransferOpportunity]: 调拨机会对象列表，按净收益从高到低排序。
        """
        # 1. 获取库存位置数据，若指定了 sku_id 则仅分析该 SKU。
        positions = self._ontology.inventory_positions()
        if sku_id:
            positions = [p for p in positions if p.sku_id == sku_id]

        # 2. 构建基础数据映射，避免在内层循环重复遍历。
        sku_map = {s.sku_id: s for s in self._ontology.skus()}
        warehouse_map = {w.warehouse_id: w for w in self._ontology.warehouses()}
        price_map = {p.sku_id: p.unit_price for p in self._ontology.purchase_prices()}

        # 3. 将库存位置按 SKU 分组，便于比较同一 SKU 在不同仓库的分布。
        sku_positions: dict[str, list[InventoryPosition]] = defaultdict(list)
        for pos in positions:
            sku_positions[pos.sku_id].append(pos)

        opportunities: list[TransferOpportunity] = []

        # 4. 遍历每个 SKU 的跨仓库存，识别冗余仓和缺货仓。
        for sid, sku_pos_list in sku_positions.items():
            sku = sku_map.get(sid)
            if not sku:
                continue

            overstock_positions: list[tuple[InventoryPosition, float]] = []
            shortage_positions: list[tuple[InventoryPosition, float]] = []

            # 5. 用企业库存水位做判定：优先使用 ROP，其次用安全库存天数 × 日均动销换算数量。
            for pos in sku_pos_list:
                warehouse = warehouse_map.get(pos.warehouse_id)
                if not warehouse:
                    continue

                stock_floor = self._stock_floor_qty(sku, pos)
                if pos.qty > stock_floor * 2:
                    available_qty = pos.qty - stock_floor * 2
                    overstock_positions.append((pos, available_qty))
                elif pos.qty < stock_floor:
                    shortage_qty = stock_floor - pos.qty
                    shortage_positions.append((pos, shortage_qty))

            # 6. 对冗余仓和缺货仓做两两匹配，生成可解释的调拨机会。
            for over_pos, available in overstock_positions:
                source_warehouse = warehouse_map.get(over_pos.warehouse_id)
                if not source_warehouse:
                    continue

                for short_pos, shortage in shortage_positions:
                    target_warehouse = warehouse_map.get(short_pos.warehouse_id)
                    if not target_warehouse:
                        continue

                    if over_pos.warehouse_id == short_pos.warehouse_id:
                        continue

                    # 7. 建议调拨量取可调拨量与缺口量的较小值。
                    suggested = min(available, shortage)
                    unit_cost = price_map.get(sid, sku.unit_cost)
                    transfer_cost = suggested * self.TRANSFER_COST_PER_UNIT
                    benefit = (suggested * unit_cost) - transfer_cost

                    # 8. 输出面向 agent 的结构化机会对象。
                    opportunities.append(
                        TransferOpportunity(
                            source_warehouse_id=source_warehouse.warehouse_id,
                            source_warehouse_name=source_warehouse.name,
                            target_warehouse_id=target_warehouse.warehouse_id,
                            target_warehouse_name=target_warehouse.name,
                            sku_id=sid,
                            sku_name=sku.name,
                            available_qty=available,
                            shortage_qty=shortage,
                            suggested_qty=suggested,
                            unit_cost=unit_cost,
                            transfer_net_benefit=benefit,
                        )
                    )

        # 9. 按净收益倒序返回，优先展示价值更高的动作候选。
        return sorted(opportunities, key=lambda o: o.transfer_net_benefit, reverse=True)

    def get_warehouse_inventory_summary(self, warehouse_id: str | None = None) -> list[WarehouseInventorySummary]:
        """
        获取仓库库存摘要，包含总金额、总数量、超储SKU数、缺货SKU数。
        Args:
            warehouse_id (str | None): 可选仓库 ID。若传入，则只统计该仓库。
        Returns:
            list[WarehouseInventorySummary]: 仓库库存摘要列表。
        """
        # 1. 读取库存位置和基础主数据，价格优先使用采购价，缺失时使用 SKU 默认成本。
        positions = self._ontology.inventory_positions()
        warehouse_map = {w.warehouse_id: w for w in self._ontology.warehouses()}
        sku_map = {s.sku_id: s for s in self._ontology.skus()}
        price_map = {p.sku_id: p.unit_price for p in self._ontology.purchase_prices()}

        # 2. 如果指定仓库，则先缩小统计范围。
        if warehouse_id:
            positions = [p for p in positions if p.warehouse_id == warehouse_id]

        summaries: dict[str, WarehouseInventorySummary] = {}
        for pos in positions:
            warehouse = warehouse_map.get(pos.warehouse_id)
            sku = sku_map.get(pos.sku_id)
            if not warehouse or not sku:
                continue

            # 3. 首次遇到仓库时初始化摘要对象。
            if pos.warehouse_id not in summaries:
                summaries[pos.warehouse_id] = WarehouseInventorySummary(
                    warehouse_id=warehouse.warehouse_id,
                    warehouse_name=warehouse.name,
                    region=warehouse.region,
                    total_inventory_amount=0,
                    total_qty=0,
                    overstock_count=0,
                    shortage_count=0,
                )

            # 4. 累加库存数量、库存金额，并基于安全库存更新风险计数。
            summary = summaries[pos.warehouse_id]
            unit_cost = price_map.get(pos.sku_id, sku.unit_cost)
            summary = WarehouseInventorySummary(
                warehouse_id=summary.warehouse_id,
                warehouse_name=summary.warehouse_name,
                region=summary.region,
                total_inventory_amount=summary.total_inventory_amount + pos.qty * unit_cost,
                total_qty=summary.total_qty + pos.qty,
                overstock_count=summary.overstock_count + (1 if pos.qty > self._stock_floor_qty(sku, pos) * 2 else 0),
                shortage_count=summary.shortage_count + (1 if pos.qty < self._stock_floor_qty(sku, pos) else 0),
            )
            summaries[pos.warehouse_id] = summary

        return list(summaries.values())

    def get_supply_chain_path(self, sku_id: str) -> list[dict]:
        """
        获取SKU的供应链路径：采购->入库->库存->销售。
        Args:
            sku_id (str): 需要追踪供应链路径的 SKU ID。
        Returns:
            list[dict]: 路径节点列表。每个节点包含 node_type 和对应业务字段。
        """
        # 1. 校验 SKU 是否存在，不存在则返回空路径，避免 API 层抛出 500。
        sku = self._ontology.get_sku(sku_id)
        if not sku:
            return []

        # 2. 收集与 SKU 直接相关的采购、库存、销售和门店需求数据。
        category = self._ontology.get_sku_category(sku_id)
        purchase_orders = self._ontology.purchase_orders(sku_ids=[sku_id])
        positions = self._ontology.inventory_positions()
        positions = [p for p in positions if p.sku_id == sku_id]
        sales_signals = self._ontology.sales_signals(sku_ids=[sku_id])
        store_demands = self._ontology.store_demands(sku_ids=[sku_id])

        path = []

        # 3. 采购订单节点：表示上游 ERP 的采购补货状态。
        for po in purchase_orders:
            warehouse = self._ontology.get_warehouse(po.warehouse_id)
            path.append(
                {
                    "node_type": "purchase_order",
                    "node_id": po.po_id,
                    "sku_id": sku_id,
                    "sku_name": sku.name,
                    "quantity": po.quantity,
                    "unit_price": po.unit_price,
                    "status": po.status,
                    "warehouse_id": po.warehouse_id,
                    "warehouse_name": warehouse.name if warehouse else "",
                    "delivery_date": po.expected_delivery_date.isoformat() if po.expected_delivery_date else None,
                }
            )
        # 4. 库存节点：表示 WMS/库存快照中的仓库持有量。
        for pos in positions:
            warehouse = self._ontology.get_warehouse(pos.warehouse_id)
            path.append(
                {
                    "node_type": "inventory_position",
                    "sku_id": sku_id,
                    "sku_name": sku.name,
                    "warehouse_id": pos.warehouse_id,
                    "warehouse_name": warehouse.name if warehouse else "",
                    "quantity": pos.qty,
                    "safety_stock": sku.safety_stock,
                    "in_transit": pos.in_transit_po_qty,
                }
            )
        # 5. 动销节点：表示 POS/订单系统中的实际销售信号。
        for signal in sales_signals:
            path.append(
                {
                    "node_type": "sales_signal",
                    "signal_id": signal.signal_id,
                    "sku_id": sku_id,
                    "sku_name": sku.name,
                    "store_id": signal.store_id,
                    "warehouse_id": signal.warehouse_id,
                    "quantity": signal.sales_qty,
                    "amount": signal.sales_amount,
                    "date": signal.date.isoformat() if signal.date else None,
                }
            )
        # 6. 门店需求节点：表示下游门店的需求信号和确认状态。
        for demand in store_demands:
            path.append(
                {
                    "node_type": "store_demand",
                    "demand_id": demand.demand_id,
                    "sku_id": sku_id,
                    "sku_name": sku.name,
                    "store_id": demand.store_id,
                    "quantity": demand.demand_qty,
                    "amount": demand.demand_amount,
                    "status": demand.status,
                    "date": demand.date.isoformat() if demand.date else None,
                }
            )
        # 7. 品类节点：补充 SKU 所属品类，方便 agent 向上追溯规则和策略。
        if category:
            path.append(
                {
                    "node_type": "category",
                    "category_id": category.category_id,
                    "category_name": category.name,
                    "sku_count": len(self._ontology.get_category_skus(category.category_id)),
                }
            )

        return path

    def analyze_inventory_risk_propagation(self, sku_id: str) -> list[dict]:
        """
        分析库存风险传播：缺货/超储对上下游的影响。
        Args:
            sku_id (str): 需要分析风险传播的 SKU ID。

        Returns:
            list[dict]: 风险传播节点列表，按风险等级排序。
        """
        # 1. 获取 SKU 和上下游关联数据，SKU 不存在时返回空列表。
        sku = self._ontology.get_sku(sku_id)
        if not sku:
            return []

        category = self._ontology.get_sku_category(sku_id)
        positions = self._ontology.inventory_positions()
        positions = [p for p in positions if p.sku_id == sku_id]
        forecasts = self._ontology.demand_forecasts(sku_ids=[sku_id])
        store_demands = self._ontology.store_demands(sku_ids=[sku_id])
        purchase_orders = self._ontology.purchase_orders(sku_ids=[sku_id])

        risks: list[dict] = []

        # 2. 基于库存位置识别即时缺货/超储风险。
        for pos in positions:
            warehouse = self._ontology.get_warehouse(pos.warehouse_id)
            if not warehouse:
                continue

            stock_floor = self._stock_floor_qty(sku, pos)
            # 缺货风险：当前库存低于企业库存水位，可能影响下游门店需求。
            if pos.qty < stock_floor:
                shortage = stock_floor - pos.qty
                risk_level = "high" if shortage > stock_floor else "medium"

                affected_demands = [d for d in store_demands if d.store_id.startswith(warehouse.region[:2])]
                risks.append(
                    {
                        "risk_type": "shortage",
                        "risk_level": risk_level,
                        "warehouse_id": pos.warehouse_id,
                        "warehouse_name": warehouse.name,
                        "region": warehouse.region,
                        "sku_id": sku_id,
                        "sku_name": sku.name,
                        "current_stock": pos.qty,
                        "safety_stock": stock_floor,
                        "shortage_qty": shortage,
                        "affected_stores": len(affected_demands),
                        "potential_sales_loss": sum(d.demand_amount for d in affected_demands) if affected_demands else 0,
                        "recommendations": [
                            f"从其他仓库调拨 {shortage} 单位",
                            "紧急采购补充库存",
                        ],
                    }
                )
            # 超储风险：当前库存超过 2 倍企业库存水位，重点关注资金占用。
            elif pos.qty > stock_floor * 2:
                overstock = pos.qty - stock_floor * 2
                risk_level = "medium" if overstock < stock_floor * 0.5 else "high"

                risks.append(
                    {
                        "risk_type": "overstock",
                        "risk_level": risk_level,
                        "warehouse_id": pos.warehouse_id,
                        "warehouse_name": warehouse.name,
                        "region": warehouse.region,
                        "sku_id": sku_id,
                        "sku_name": sku.name,
                        "current_stock": pos.qty,
                        "safety_stock": stock_floor,
                        "overstock_qty": overstock,
                        "capital_occupied": overstock * sku.unit_cost,
                        "recommendations": [
                            f"调拨 {overstock} 单位到缺货仓库",
                            "启动促销活动消化库存",
                        ],
                    }
                )
        # 3. 叠加需求预测，识别未来预测期内可能发生的缺货。
        for forecast in forecasts:
            warehouse = self._ontology.get_warehouse(forecast.warehouse_id)
            current_pos = next((p for p in positions if p.warehouse_id == forecast.warehouse_id), None)
            if warehouse and current_pos:
                projected_shortage = max(0, forecast.forecast_qty - current_pos.qty)
                if projected_shortage > 0:
                    risks.append(
                        {
                            "risk_type": "forecast_shortage",
                            "risk_level": "medium",
                            "warehouse_id": forecast.warehouse_id,
                            "warehouse_name": warehouse.name,
                            "sku_id": sku_id,
                            "sku_name": sku.name,
                            "forecast_qty": forecast.forecast_qty,
                            "current_stock": current_pos.qty,
                            "projected_shortage": projected_shortage,
                            "forecast_confidence": forecast.confidence_level,
                            "recommendations": [
                                "提前补货",
                                "调整分配策略",
                            ],
                        }
                    )
        # 4. 补充品类影响节点，帮助 agent 从 SKU 风险上卷到品类治理。
        if category:
            risks.append(
                {
                    "risk_type": "category_impact",
                    "risk_level": "info",
                    "category_id": category.category_id,
                    "category_name": category.name,
                    "sku_id": sku_id,
                    "sku_name": sku.name,
                    "category_sku_count": len(self._ontology.get_category_skus(category.category_id)),
                    "open_purchase_orders": len(purchase_orders),
                }
            )

        return sorted(risks, key=lambda r: {"high": 0, "medium": 1, "info": 2}.get(r.get("risk_level", "info"), 2))

    def get_cross_region_balance(self, region_a: str, region_b: str) -> dict:
        """
        获取两个区域之间的库存平衡情况。
        Args:
            region_a (str): 第一个区域名称，例如“华东”。
            region_b (str): 第二个区域名称，例如“华中”。
        Returns:
            dict: 区域库存金额、数量、SKU 明细和区域间调拨机会。
        """
        # 1. 根据区域找到仓库集合，再用仓库 ID 拉取库存位置。
        warehouses_a = self._ontology.get_warehouses_by_region(region_a)
        warehouses_b = self._ontology.get_warehouses_by_region(region_b)

        warehouse_ids_a = [w.warehouse_id for w in warehouses_a]
        warehouse_ids_b = [w.warehouse_id for w in warehouses_b]

        positions_a = self._ontology.inventory_positions(warehouse_ids=warehouse_ids_a)
        positions_b = self._ontology.inventory_positions(warehouse_ids=warehouse_ids_b)

        sku_map = {s.sku_id: s for s in self._ontology.skus()}
        price_map = {p.sku_id: p.unit_price for p in self._ontology.purchase_prices()}

        # 2. 将两个区域的库存按 SKU 聚合，分别累计数量和金额。
        sku_balance: dict[str, dict] = {}
        for pos in positions_a + positions_b:
            sku = sku_map.get(pos.sku_id)
            if not sku:
                continue

            if pos.sku_id not in sku_balance:
                sku_balance[pos.sku_id] = {
                    "sku_id": pos.sku_id,
                    "sku_name": sku.name,
                    "region_a_qty": 0,
                    "region_b_qty": 0,
                    "region_a_amount": 0,
                    "region_b_amount": 0,
                    "safety_stock": self._stock_floor_qty(sku, pos),
                    "unit_cost": price_map.get(pos.sku_id, sku.unit_cost),
                }

            unit_cost = price_map.get(pos.sku_id, sku.unit_cost)
            if pos.warehouse_id in warehouse_ids_a:
                sku_balance[pos.sku_id]["region_a_qty"] += pos.qty
                sku_balance[pos.sku_id]["region_a_amount"] += pos.qty * unit_cost
            else:
                sku_balance[pos.sku_id]["region_b_qty"] += pos.qty
                sku_balance[pos.sku_id]["region_b_amount"] += pos.qty * unit_cost

        opportunities = []

        # 3. 对每个 SKU 判断区域 A/B 是否存在一边冗余、一边缺货的平衡机会。
        for balance in sku_balance.values():
            ss = balance["safety_stock"]
            a_qty = balance["region_a_qty"]
            b_qty = balance["region_b_qty"]

            if a_qty > ss * 2 and b_qty < ss:
                available = a_qty - ss * 2
                shortage = ss - b_qty
                suggested = min(available, shortage)
                opportunities.append(
                    {
                        "sku_id": balance["sku_id"],
                        "sku_name": balance["sku_name"],
                        "transfer_from": region_a,
                        "transfer_to": region_b,
                        "available_qty": available,
                        "shortage_qty": shortage,
                        "suggested_qty": suggested,
                        "estimated_benefit": suggested * balance["unit_cost"] - suggested * self.TRANSFER_COST_PER_UNIT,
                    }
                )
            elif b_qty > ss * 2 and a_qty < ss:
                available = b_qty - ss * 2
                shortage = ss - a_qty
                suggested = min(available, shortage)
                opportunities.append(
                    {
                        "sku_id": balance["sku_id"],
                        "sku_name": balance["sku_name"],
                        "transfer_from": region_b,
                        "transfer_to": region_a,
                        "available_qty": available,
                        "shortage_qty": shortage,
                        "suggested_qty": suggested,
                        "estimated_benefit": suggested * balance["unit_cost"] - suggested * self.TRANSFER_COST_PER_UNIT,
                    }
                )

        return {
            "region_a": region_a,
            "region_b": region_b,
            "region_a_warehouses": [w.name for w in warehouses_a],
            "region_b_warehouses": [w.name for w in warehouses_b],
            "region_a_total_amount": sum(b["region_a_amount"] for b in sku_balance.values()),
            "region_b_total_amount": sum(b["region_b_amount"] for b in sku_balance.values()),
            "region_a_total_qty": sum(b["region_a_qty"] for b in sku_balance.values()),
            "region_b_total_qty": sum(b["region_b_qty"] for b in sku_balance.values()),
            "transfer_opportunities": opportunities,
            "sku_details": list(sku_balance.values()),
        }

    def _stock_floor_qty(self, sku: Sku, position: InventoryPosition) -> float:
        """把图谱中的补货参数转换为可比较的库存水位数量。

        当前规则中心和投影数据中 `safety_stock` 可能表示安全库存天数，而 ROP 表示件数水位；
        因此在线关系分析统一取 ROP、安全天数换算数量和原始 safety_stock 三者的最大值。
        """
        daily_sales_qty = max(float(position.daily_sales_qty), 0.0)
        safety_days_qty = float(sku.safety_stock) * daily_sales_qty
        return max(float(sku.reorder_point), safety_days_qty, float(sku.safety_stock))
