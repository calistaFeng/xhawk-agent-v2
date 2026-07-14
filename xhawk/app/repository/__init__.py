from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Final

# xHawk 演示供应链本体数据的最小可行映射，定义核心实体到 NebulaGraph 标准 Tag 的名称对应关系。
MVP_ONTOLOGY_MAPPING: Final[dict[str, str]] = {
    "Category": "ProductCategory",
    "Warehouse": "Warehouse",
    "Sku": "SKU",
    "InventoryPosition": "OnhandInventory",
    "BatchLot": "BatchLot",
}

# 旧对象名只作为导入 alias，进入投影脚本前必须归一化为标准 Tag。
ONTOLOGY_TAG_ALIASES: Final[dict[str, str]] = {
    **MVP_ONTOLOGY_MAPPING,
    "ProductCategory": "ProductCategory",
    "OrgWarehouse": "Warehouse",
    "SKU": "SKU",
    "OnhandInventory": "OnhandInventory",
    "Lot": "BatchLot",
    "ReplenishmentParam": "ReplenishmentPolicy",
    "Replenishment": "ReplenishmentPolicy",
    "Forecast": "DemandForecast",
    "PO": "PurchaseOrder",
    "PurchasePrice": "SKUCost",
    "InventoryAmount": "CostFinance",
    "WarehouseInventory": "OnhandInventory",
    "Transaction": "InventoryTransaction",
    "SalesSignal": "StoreSales",
    "StoreDemand": "StoreDemandSignal",
    "InventoryBudget": "CostFinance",
    "CapitalOccupancy": "CostFinance",
    "TransferInTransit": "TransferInTransit",
    "RiskEvent": "RiskEvent",
    "ActionRecommendation": "ActionRecommendation",
}


def standardize_ontology_tag(object_type: str) -> str:
    """把历史对象名或导入别名转换为当前 NebulaGraph 标准 Tag。"""
    return ONTOLOGY_TAG_ALIASES.get(object_type, object_type)


@dataclass(frozen=True)
class Category:
    """品类主数据。
    记录品类的战略角色、周转目标和库存上限倍率，是 L1/L2 诊断的重要规则上下文。
    """
    category_id: str
    name: str
    role: str
    role_coeff: float
    target_turnover_days: float
    max_inventory_multiplier: float


@dataclass(frozen=True)
class Warehouse:
    """仓库主数据。
    用于描述仓库 ID、展示名称和所属区域，支持跨仓与跨区域分析。
    """
    warehouse_id: str
    name: str
    region: str


@dataclass(frozen=True)
class Sku:
    """SKU 主数据。
    包含生命周期、ABC 分级、核心品标识、安全库存和成本等诊断所需属性。
    """
    sku_id: str
    name: str
    category_id: str
    lifecycle: str
    lifecycle_coeff: float
    abc_class: str
    is_core: bool
    safety_stock: float
    reorder_point: float
    unit_cost: float
    shelf_life_days: int


@dataclass(frozen=True)
class InventoryPosition:
    """库存位置快照。
    表示某个 SKU 在某个仓库的当前库存、日均动销和在途采购数量。
    """

    sku_id: str
    warehouse_id: str
    qty: float
    daily_sales_qty: float
    in_transit_po_qty: float = 0.0

    @property
    def inventory_value_hint(self) -> float:
        """兼容早期调用方的库存值提示字段，当前返回库存数量。"""
        return self.qty


@dataclass(frozen=True)
class BatchLot:
    """批次库存数据。
    用于 L5 批次级效期检查和 FEFO 风险判断。
    """

    batch_id: str
    sku_id: str
    warehouse_id: str
    qty: float
    remaining_days: int
    fefo_rank: int


@dataclass(frozen=True)
class PurchaseOrder:
    """ERP 采购订单数据。"""
    po_id: str
    sku_id: str
    warehouse_id: str
    quantity: float
    unit_price: float
    status: str
    expected_delivery_date: datetime | None
    created_at: datetime | None


@dataclass(frozen=True)
class PurchasePrice:
    """ERP 采购价格数据。"""
    price_id: str
    sku_id: str
    supplier_id: str
    unit_price: float
    currency: str
    effective_from: datetime
    effective_to: datetime | None


@dataclass(frozen=True)
class InventoryAmount:
    """ERP/财务库存金额数据。"""
    amount_id: str
    sku_id: str
    warehouse_id: str
    amount: float
    currency: str
    snapshot_date: datetime


@dataclass(frozen=True)
class WarehouseInventory:
    """WMS 仓库库存数据。"""
    inventory_id: str
    warehouse_id: str
    sku_id: str
    qty: float
    unit_cost: float
    total_value: float
    last_updated: datetime


@dataclass(frozen=True)
class InventoryTransaction:
    """WMS 出入库流水数据模型。"""
    transaction_id: str       # 流水唯一标识 ID（通常由系统自动生成，如 UUID）
    warehouse_id: str         # 发生业务的仓库 ID
    sku_id: str               # 发生业务的 SKU ID
    transaction_type: str     # 业务类型枚举（例如：'INBOUND' 入库, 'OUTBOUND' 出库, 'TRANSFER' 调拨）
    qty: float                # 变动数量（建议：入库为正数，出库为负数，或配合 type 字段区分）
    unit_cost: float          # 商品单位成本（用于计算本次流水的库存总价值变动）
    transaction_date: datetime# 业务发生时间（精确到秒/毫秒，用于对账和先进先出 FIFO 计算）
    reference_doc: str | None # 关联的单据号（如采购单号 PO-xxx、出库单号 SO-xxx，便于追溯溯源）


@dataclass(frozen=True)
class DemandForecast:
    """计划/BI 需求预测数据。"""
    forecast_id: str
    sku_id: str
    warehouse_id: str
    forecast_date: datetime
    horizon_days: int
    forecast_qty: float
    confidence_level: float
    method: str


@dataclass(frozen=True)
class ReplenishmentParam:
    """计划/BI 补货参数数据。"""
    param_id: str
    sku_id: str
    warehouse_id: str | None
    min_order_qty: float
    max_order_qty: float
    order_interval_days: int
    safety_stock_days: float
    lead_time_days: int


@dataclass(frozen=True)
class SalesSignal:
    """POS/订单系统动销信号。"""
    signal_id: str
    sku_id: str
    store_id: str | None
    warehouse_id: str
    date: datetime
    sales_qty: float
    sales_amount: float
    avg_price: float


@dataclass(frozen=True)
class StoreDemand:
    """POS/订单系统门店需求信号。"""
    demand_id: str
    store_id: str
    sku_id: str
    date: datetime
    demand_qty: float
    demand_amount: float
    status: str


@dataclass(frozen=True)
class InventoryBudget:
    """财务库存预算数据。"""
    budget_id: str
    category_id: str | None
    warehouse_id: str | None
    budget_amount: float
    budget_currency: str
    actual_amount: float | None
    period_start: datetime
    period_end: datetime


@dataclass(frozen=True)
class CapitalOccupancy:
    """财务资金占用数据。"""
    occupancy_id: str
    sku_id: str | None
    warehouse_id: str | None
    category_id: str | None
    amount: float
    currency: str
    rate: float
    calculation_date: datetime


@dataclass(frozen=True)
class ObjectLinkRef:
    """对象关系边的只读引用。
    使用业务键（object_type + pk_biz）而非数据库 UUID，便于跨 repository 消费。
    """

    link_type: str
    from_object_type: str
    from_pk_biz: str
    to_object_type: str
    to_pk_biz: str
    properties: dict[str, Any]


# TODO 诊断服务只认此接口！
class GraphRepository(ABC):
    """Read/write boundary for xHawk demo supply-chain ontology data.
    xHawk 演示供应链本体数据的读写边界。"""

    @abstractmethod
    def latest_snapshot_id(self) -> str:
        """返回当前 repository 可用的最新快照 ID。"""
        raise NotImplementedError

    @abstractmethod
    def categories(self) -> list[Category]:
        """读取品类主数据。"""
        raise NotImplementedError

    @abstractmethod
    def warehouses(self) -> list[Warehouse]:
        """读取仓库主数据。"""
        raise NotImplementedError

    @abstractmethod
    def skus(self) -> list[Sku]:
        """读取 SKU 主数据。"""
        raise NotImplementedError

    @abstractmethod
    def inventory_positions(self, warehouse_scope: list[str] | None = None) -> list[InventoryPosition]:
        """读取库存位置快照，可按仓库范围过滤。"""
        raise NotImplementedError

    @abstractmethod
    def batch_lots(
        self,
        sku_ids: list[str] | None = None,
        warehouse_ids: list[str] | None = None,
    ) -> list[BatchLot]:
        """读取批次数据，可按 SKU 和仓库过滤。"""
        raise NotImplementedError

    @abstractmethod
    def write_action_receipts(self, action_payloads: list[dict]) -> list[dict]:
        """写入或模拟提交动作，并返回动作中心回执。"""
        raise NotImplementedError

    @abstractmethod
    def purchase_orders(
        self, sku_ids: list[str] | None = None, warehouse_ids: list[str] | None = None
    ) -> list[PurchaseOrder]:
        """读取 ERP 采购订单，可按 SKU 和仓库过滤。"""
        raise NotImplementedError

    @abstractmethod
    def purchase_prices(self, sku_ids: list[str] | None = None) -> list[PurchasePrice]:
        """读取 ERP 采购价格，可按 SKU 过滤。"""
        raise NotImplementedError

    @abstractmethod
    def inventory_amounts(self, warehouse_ids: list[str] | None = None) -> list[InventoryAmount]:
        """读取库存金额数据，可按仓库过滤。"""
        raise NotImplementedError

    @abstractmethod
    def warehouse_inventories(self, warehouse_ids: list[str] | None = None) -> list[WarehouseInventory]:
        """读取 WMS 仓库库存数据，可按仓库过滤。"""
        raise NotImplementedError

    @abstractmethod
    def inventory_transactions(
        self, warehouse_ids: list[str] | None = None, sku_ids: list[str] | None = None
    ) -> list[InventoryTransaction]:
        """读取 WMS 出入库流水，可按仓库和 SKU 过滤。"""
        raise NotImplementedError

    @abstractmethod
    def demand_forecasts(
        self, sku_ids: list[str] | None = None, warehouse_ids: list[str] | None = None
    ) -> list[DemandForecast]:
        """读取计划/BI 需求预测，可按 SKU 和仓库过滤。"""
        raise NotImplementedError

    @abstractmethod
    def replenishment_params(self, sku_ids: list[str] | None = None) -> list[ReplenishmentParam]:
        """读取计划/BI 补货参数，可按 SKU 过滤。"""
        raise NotImplementedError

    @abstractmethod
    def sales_signals(
        self, sku_ids: list[str] | None = None, warehouse_ids: list[str] | None = None
    ) -> list[SalesSignal]:
        """读取 POS/订单动销信号，可按 SKU 和仓库过滤。"""
        raise NotImplementedError

    @abstractmethod
    def store_demands(self, store_ids: list[str] | None = None, sku_ids: list[str] | None = None) -> list[StoreDemand]:
        """读取门店需求信号，可按门店和 SKU 过滤。"""
        raise NotImplementedError

    @abstractmethod
    def inventory_budgets(self) -> list[InventoryBudget]:
        """读取财务库存预算。"""
        raise NotImplementedError

    @abstractmethod
    def capital_occupancies(self, warehouse_ids: list[str] | None = None) -> list[CapitalOccupancy]:
        """读取财务资金占用，可按仓库过滤。"""
        raise NotImplementedError

    def object_links(
        self,
        link_types: list[str] | None = None,
        from_pk_biz: str | None = None,
        to_pk_biz: str | None = None,
    ) -> list[ObjectLinkRef]:
        """读取对象关系边，可按关系类型、起点或终点业务键过滤。
        非抽象方法：默认未实现；PostgreSQL staging 工具可按需覆写，
        在线诊断路径应优先使用 NebulaGraph 原生图边。
        """
        raise NotImplementedError("object_links() is not implemented for this repository")


from .nebula import (  # noqa: E402
    CategorySkuGraph,
    GraphNodeRef,
    NebulaGraphQueryRepository,
    NebulaGraphRepository,
    RiskActionPath,
    SkuSupplySignals,
)

__all__ = [
    "BatchLot",
    "CapitalOccupancy",
    "Category",
    "CategorySkuGraph",
    "DemandForecast",
    "GraphRepository",
    "GraphNodeRef",
    "InventoryAmount",
    "InventoryPosition",
    "InventoryTransaction",
    "MVP_ONTOLOGY_MAPPING",
    "NebulaGraphRepository",
    "NebulaGraphQueryRepository",
    "ONTOLOGY_TAG_ALIASES",
    "ObjectLinkRef",
    "PurchaseOrder",
    "PurchasePrice",
    "ReplenishmentParam",
    "RiskActionPath",
    "SalesSignal",
    "SkuSupplySignals",
    "Sku",
    "StoreDemand",
    "Warehouse",
    "WarehouseInventory",
    "standardize_ontology_tag",
]
