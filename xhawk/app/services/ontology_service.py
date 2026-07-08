from __future__ import annotations

from typing import TYPE_CHECKING, Any

from ..repository import (
    BatchLot,
    CapitalOccupancy,
    Category,
    DemandForecast,
    GraphRepository,
    InventoryAmount,
    InventoryBudget,
    InventoryPosition,
    InventoryTransaction,
    PurchaseOrder,
    PurchasePrice,
    ReplenishmentParam,
    SalesSignal,
    Sku,
    StoreDemand,
    Warehouse,
    WarehouseInventory,
)

if TYPE_CHECKING:
    from collections.abc import Sequence

    from ..repository import GraphNodeRef, NebulaGraphQueryRepository


class OntologyService:
    """本体服务层，统一整合 ERP/WMS/计划/POS/财务等多数据源。"""

    def __init__(
        self,
        repository: GraphRepository,
        nebula_query_repository: NebulaGraphQueryRepository | None = None,
    ) -> None:
        """初始化本体服务。
        Args:
            repository (GraphRepository): 多数据源统一访问接口，当前运行时使用 PostgreSQL 事实源实现。
            nebula_query_repository (NebulaGraphQueryRepository | None): 可选 NebulaGraph 只读查询适配器。
        """
        self._repository = repository
        self._nebula_query_repository = nebula_query_repository
        self._categories: dict[str, Category] = {}
        self._warehouses: dict[str, Warehouse] = {}
        self._skus: dict[str, Sku] = {}
        self._sku_category_map: dict[str, Category] = {}
        self._sku_price_map: dict[str, PurchasePrice] = {}
        self._category_skus_map: dict[str, list[Sku]] = {}

    def _ensure_cached(self) -> None:
        """懒加载并缓存主数据映射。

        品类、仓库、SKU、SKU->品类、品类->SKU、SKU->最新价格都是高频查询对象，
        在服务层缓存可以减少图谱关系推理时的重复遍历。
        """
        if not self._categories:
            # 1. 读取稳定主数据，并构建按 ID 查询的字典。
            self._categories = {c.category_id: c for c in self._repository.categories()}
            self._warehouses = {w.warehouse_id: w for w in self._repository.warehouses()}
            self._skus = {s.sku_id: s for s in self._repository.skus()}
            # 2. 建立 SKU 与品类之间的关系，缺失品类时跳过，避免脏数据导致整体失败。
            self._sku_category_map = {
                sku.sku_id: category
                for sku in self._skus.values()
                if (category := self._categories.get(sku.category_id)) is not None
            }
            # 3. 反向索引品类下的 SKU，支撑 graph API 的目录查询。
            self._category_skus_map = {}
            for sku in self._skus.values():
                self._category_skus_map.setdefault(sku.category_id, []).append(sku)
            # 4. 同一 SKU 可能有多个价格记录，选择 effective_from 最新的一条。
            for price in self._repository.purchase_prices():
                existing = self._sku_price_map.get(price.sku_id)
                if existing is None or price.effective_from > existing.effective_from:
                    self._sku_price_map[price.sku_id] = price

    def get_category(self, category_id: str) -> Category | None:
        """按品类 ID 获取品类主数据。"""
        self._ensure_cached()
        return self._categories.get(category_id)

    def get_warehouse(self, warehouse_id: str) -> Warehouse | None:
        """按仓库 ID 获取仓库主数据。"""
        self._ensure_cached()
        return self._warehouses.get(warehouse_id)

    def get_sku(self, sku_id: str) -> Sku | None:
        """按 SKU ID 获取 SKU 主数据。"""
        self._ensure_cached()
        return self._skus.get(sku_id)

    def get_sku_category(self, sku_id: str) -> Category | None:
        """根据 SKU ID 获取所属品类。"""
        self._ensure_cached()
        return self._sku_category_map.get(sku_id)

    def get_sku_price(self, sku_id: str) -> PurchasePrice | None:
        """获取 SKU 当前生效的最新采购价格。"""
        self._ensure_cached()
        return self._sku_price_map.get(sku_id)

    def get_category_skus(self, category_id: str) -> list[Sku]:
        """获取指定品类下的 SKU 列表。"""
        self._ensure_cached()
        return self._category_skus_map.get(category_id, [])

    def build_nebula_context_pack(
        self,
        *,
        category_id: str | None = None,
        sku_id: str | None = None,
        risk_event_id: str | None = None,
        scenario_type: str = "nebula_fixed_query",
        assumptions: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """组装面向 Agent 的 NebulaGraph P0 Context Pack。

        Agent 不直接消费 Nebula adapter 的 dataclass，也不拼接 nGQL；本方法把固定图查询
        归集为稳定 JSON，后续语义层动态查询只需要替换这里的组装来源。
        """
        pack: dict[str, Any] = {
            "snapshot_id": self.latest_snapshot_id(),
            "context_pack_version": "nebula-p0",
            "enabled": self._nebula_query_repository is not None,
            "graph_backend": "nebula",
            "scenario_type": scenario_type,
            "category_id": category_id,
            "sku_ids": [sku_id] if sku_id else [],
            "risk_event_ids": [risk_event_id] if risk_event_id else [],
            "action_ids": [],
            "assumptions": assumptions or {},
            "hard_constraints": {
                "read_only_graph": True,
                "fixed_query_templates": True,
                "agent_must_not_execute_ngql": True,
            },
            "graph_context": {
                "category_sku_graph": None,
                "sku_supply_signals": None,
                "risk_action_path": None,
            },
        }
        if self._nebula_query_repository is None:
            return pack

        if category_id:
            category_graph = self._nebula_query_repository.get_category_sku_graph(category_id)
            category_skus = [self._node_ref_payload(sku) for sku in category_graph.skus]
            pack["graph_context"]["category_sku_graph"] = {
                "category": self._node_ref_payload(category_graph.category),
                "skus": category_skus,
                "sku_count": len(category_skus),
            }
            pack["sku_ids"] = self._merge_ordered_ids(pack["sku_ids"], [sku["object_id"] for sku in category_skus])

        if sku_id:
            signals = self._nebula_query_repository.get_sku_supply_signals(sku_id)
            pack["graph_context"]["sku_supply_signals"] = {
                "sku": self._node_ref_payload(signals.sku),
                "demand_forecasts": [self._node_ref_payload(item) for item in signals.demand_forecasts],
                "purchase_orders": [self._node_ref_payload(item) for item in signals.purchase_orders],
                "transfer_in_transits": [self._node_ref_payload(item) for item in signals.transfer_in_transits],
            }

        if risk_event_id:
            path = self._nebula_query_repository.get_risk_action_path(risk_event_id)
            action_recommendations = [self._node_ref_payload(item) for item in path.action_recommendations]
            pack["graph_context"]["risk_action_path"] = {
                "risk_event": self._node_ref_payload(path.risk_event),
                "action_recommendations": action_recommendations,
                "action_count": len(action_recommendations),
            }
            pack["action_ids"] = [action["object_id"] for action in action_recommendations]

        return pack

    @staticmethod
    def _node_ref_payload(node: GraphNodeRef) -> dict[str, str]:
        """把 Nebula 顶点引用转换为 Context Pack 稳定 JSON。"""
        return {
            "vid": node.vid,
            "tag": node.tag,
            "object_id": node.object_id,
        }

    @staticmethod
    def _merge_ordered_ids(existing: list[str], incoming: list[str]) -> list[str]:
        """按出现顺序合并 ID，避免 Context Pack 中重复列出同一实体。"""
        merged = list(existing)
        seen = set(existing)
        for item in incoming:
            if item in seen:
                continue
            seen.add(item)
            merged.append(item)
        return merged

    def get_warehouses_by_region(self, region: str) -> list[Warehouse]:
        """按区域名称获取仓库列表。"""
        self._ensure_cached()
        return [w for w in self._warehouses.values() if w.region == region]

    def categories(self) -> list[Category]:
        """获取全部品类主数据。"""
        self._ensure_cached()
        return list(self._categories.values())

    def warehouses(self) -> list[Warehouse]:
        """获取全部仓库主数据。"""
        self._ensure_cached()
        return list(self._warehouses.values())

    def skus(self) -> list[Sku]:
        """获取全部 SKU 主数据。"""
        self._ensure_cached()
        return list(self._skus.values())

    def inventory_positions(self, warehouse_ids: Sequence[str] | None = None) -> list[InventoryPosition]:
        """获取库存位置，可按仓库集合过滤。"""
        return self._repository.inventory_positions(list(warehouse_ids) if warehouse_ids else None)

    def batch_lots(self, sku_ids: Sequence[str] | None = None, warehouse_ids: Sequence[str] | None = None) -> list[BatchLot]:
        """获取批次库存，可按 SKU 和仓库集合过滤。"""
        return self._repository.batch_lots(list(sku_ids) if sku_ids else None, list(warehouse_ids) if warehouse_ids else None)

    def purchase_orders(self, sku_ids: Sequence[str] | None = None, warehouse_ids: Sequence[str] | None = None) -> list[PurchaseOrder]:
        """获取 ERP 采购订单，可按 SKU 和仓库集合过滤。"""
        return self._repository.purchase_orders(list(sku_ids) if sku_ids else None, list(warehouse_ids) if warehouse_ids else None)

    def purchase_prices(self, sku_ids: Sequence[str] | None = None) -> list[PurchasePrice]:
        """获取 ERP 采购价格，可按 SKU 集合过滤。"""
        return self._repository.purchase_prices(list(sku_ids) if sku_ids else None)

    def inventory_amounts(self, warehouse_ids: Sequence[str] | None = None) -> list[InventoryAmount]:
        """获取库存金额，可按仓库集合过滤。"""
        return self._repository.inventory_amounts(list(warehouse_ids) if warehouse_ids else None)

    def warehouse_inventories(self, warehouse_ids: Sequence[str] | None = None) -> list[WarehouseInventory]:
        """获取 WMS 仓库库存，可按仓库集合过滤。"""
        return self._repository.warehouse_inventories(list(warehouse_ids) if warehouse_ids else None)

    def inventory_transactions(self, warehouse_ids: Sequence[str] | None = None, sku_ids: Sequence[str] | None = None) -> list[InventoryTransaction]:
        """获取 WMS 出入库流水，可按仓库和 SKU 集合过滤。"""
        return self._repository.inventory_transactions(list(warehouse_ids) if warehouse_ids else None, list(sku_ids) if sku_ids else None)

    def demand_forecasts(self, sku_ids: Sequence[str] | None = None, warehouse_ids: Sequence[str] | None = None) -> list[DemandForecast]:
        """获取计划/BI 需求预测，可按 SKU 和仓库集合过滤。"""
        return self._repository.demand_forecasts(list(sku_ids) if sku_ids else None, list(warehouse_ids) if warehouse_ids else None)

    def replenishment_params(self, sku_ids: Sequence[str] | None = None) -> list[ReplenishmentParam]:
        """获取计划/BI 补货参数，可按 SKU 集合过滤。"""
        return self._repository.replenishment_params(list(sku_ids) if sku_ids else None)

    def sales_signals(self, sku_ids: Sequence[str] | None = None, warehouse_ids: Sequence[str] | None = None) -> list[SalesSignal]:
        """获取 POS/订单动销信号，可按 SKU 和仓库集合过滤。"""
        return self._repository.sales_signals(list(sku_ids) if sku_ids else None, list(warehouse_ids) if warehouse_ids else None)

    def store_demands(self, store_ids: Sequence[str] | None = None, sku_ids: Sequence[str] | None = None) -> list[StoreDemand]:
        """获取门店需求信号，可按门店和 SKU 集合过滤。"""
        return self._repository.store_demands(list(store_ids) if store_ids else None, list(sku_ids) if sku_ids else None)

    def inventory_budgets(self) -> list[InventoryBudget]:
        """获取财务库存预算。"""
        return self._repository.inventory_budgets()

    def capital_occupancies(self, warehouse_ids: Sequence[str] | None = None) -> list[CapitalOccupancy]:
        """获取财务资金占用，可按仓库集合过滤。"""
        return self._repository.capital_occupancies(list(warehouse_ids) if warehouse_ids else None)

    def write_action_receipts(self, action_payloads: list[dict]) -> list[dict]:
        """提交动作并返回动作中心回执。"""
        return self._repository.write_action_receipts(action_payloads)

    def latest_snapshot_id(self) -> str:
        """返回最新快照 ID。"""
        return self._repository.latest_snapshot_id()
