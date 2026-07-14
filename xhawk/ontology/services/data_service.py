from __future__ import annotations

from typing import TYPE_CHECKING

from app.repository import (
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


class OntologyDataService:
    """本体业务数据服务，统一整合 ERP/WMS/计划/POS/财务等多数据源。

    该服务只负责本体业务数据访问、主数据缓存、品类-SKU 索引、仓库区域索引
    不负责自然语言语义映射、nGQL 生成或图谱推理。
    语义和图查询能力统一放在 `ontology.semantic` 与 `ontology.query`。
    """

    def __init__(self, repository: GraphRepository) -> None:
        """初始化本体业务数据服务。
        Args:
            repository (GraphRepository): 多数据源统一访问接口，可由 PostgreSQL 或 NebulaGraph 实现。
        """
        self._repository = repository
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
