from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import create_engine, select
from sqlalchemy.engine import URL
from sqlalchemy.orm import Session, aliased, sessionmaker

from ..orm.ontology import AquilairObject, ObjectLink
from . import (
    BatchLot,
    CapitalOccupancy,
    Category,
    DemandForecast,
    GraphRepository,
    InventoryAmount,
    InventoryBudget,
    InventoryPosition,
    InventoryTransaction,
    ObjectLinkRef,
    PurchaseOrder,
    PurchasePrice,
    ReplenishmentParam,
    SalesSignal,
    Sku,
    StoreDemand,
    Warehouse,
    WarehouseInventory,
)

"""默认日期时间常量，用于在 PostgreSQL 演示仓库中表示缺失或无效的日期时间值。"""
DEFAULT_DATETIME = datetime(1970, 1, 1, tzinfo=UTC)


class PostgresGraphRepository(GraphRepository):
    """PostgreSQL 演示仓库适配器。
    当前实现从 ``aquilair_object.payload`` 读取 JSON，并映射为同步的
    GraphRepository 数据类；它不是完整本体图数据库实现，只服务 MVP 验证路径。
    """
    def __init__(
        self,
        database_url: str,
        tenant_id: str,
        snapshot_id: str = "SNAP-20260702-POSTGRES-REALISTIC",
    ) -> None:
        self.database_url = _to_sync_database_url(database_url)
        self.tenant_id = tenant_id
        self._snapshot_id = snapshot_id
        self._engine = create_engine(self.database_url, pool_pre_ping=True)
        self._session_factory = sessionmaker(self._engine, expire_on_commit=False)

    def latest_snapshot_id(self) -> str:
        """返回 PostgreSQL 演示仓库使用的快照 ID。"""
        return self._snapshot_id

    def categories(self) -> list[Category]:
        """从 aquilair_object 读取品类 payload 并映射为 Category。"""
        return [
            Category(
                category_id=str(payload.get("category_id") or payload.get("id") or payload["pk_biz"]),
                name=str(payload.get("name") or payload.get("category_name") or payload["pk_biz"]),
                role=str(payload.get("role", "Normal")),
                role_coeff=float(payload.get("role_coeff", 1.0)),
                target_turnover_days=float(payload.get("target_turnover_days", 0.0)),
                max_inventory_multiplier=float(payload.get("max_inventory_multiplier", 1.0)),
            )
            for payload in self._payloads(["ProductCategory", "Category"])
        ]

    def warehouses(self) -> list[Warehouse]:
        """从 aquilair_object 读取仓库 payload 并映射为 Warehouse。"""
        return [
            Warehouse(
                warehouse_id=str(payload.get("warehouse_id") or payload.get("warehouse_code") or payload["pk_biz"]),
                name=str(payload.get("name") or payload.get("warehouse_name") or payload["pk_biz"]),
                region=str(payload.get("region") or payload.get("city") or ""),
            )
            for payload in self._payloads(["OrgWarehouse", "Warehouse"])
        ]

    def skus(self) -> list[Sku]:
        """从 aquilair_object 读取 SKU payload 并映射为 Sku。"""
        return [
            Sku(
                sku_id=str(payload.get("sku_id") or payload.get("sku_code") or payload["pk_biz"]),
                name=str(payload.get("name") or payload.get("sku_name") or payload["pk_biz"]),
                category_id=str(payload.get("category_id") or payload.get("category") or ""),
                lifecycle=str(payload.get("lifecycle", "Maturity")),
                lifecycle_coeff=float(payload.get("lifecycle_coeff", 1.0)),
                abc_class=str(payload.get("abc_class", "C")),
                is_core=bool(payload.get("is_core", False)),
                safety_stock=float(payload.get("safety_stock", 0.0)),
                reorder_point=float(payload.get("reorder_point", 0.0)),
                unit_cost=float(payload.get("unit_cost", 0.0)),
                shelf_life_days=int(payload.get("shelf_life_days", 0)),
            )
            for payload in self._payloads(["SKU", "Sku"])
        ]

    def inventory_positions(self, warehouse_scope: list[str] | None = None) -> list[InventoryPosition]:
        """读取库存位置，并按可选仓库范围过滤。"""
        scope = set(warehouse_scope or [])
        positions = [
            InventoryPosition(
                sku_id=str(payload.get("sku_id") or payload["pk_biz"].split("@")[0]),
                warehouse_id=str(payload.get("warehouse_id") or payload["pk_biz"].split("@")[-1]),
                qty=float(payload.get("qty", 0.0)),
                daily_sales_qty=float(payload.get("daily_sales_qty", 0.0)),
                in_transit_po_qty=float(payload.get("in_transit_po_qty", 0.0)),
            )
            for payload in self._payloads(["OnhandInventory", "InventoryPosition"])
        ]
        if not scope:
            return positions
        return [position for position in positions if position.warehouse_id in scope]

    def batch_lots(
        self,
        sku_ids: list[str] | None = None,
        warehouse_ids: list[str] | None = None,
    ) -> list[BatchLot]:
        """读取批次信息，并按 SKU 或仓库范围过滤。"""
        sku_scope = set(sku_ids or [])
        warehouse_scope = set(warehouse_ids or [])
        lots = [
            BatchLot(
                batch_id=str(payload.get("batch_id") or payload.get("lot_id") or payload["pk_biz"]),
                sku_id=str(payload.get("sku_id") or ""),
                warehouse_id=str(payload.get("warehouse_id") or ""),
                qty=float(payload.get("qty", 0.0)),
                remaining_days=int(payload.get("remaining_days", 0)),
                fefo_rank=int(payload.get("fefo_rank", 0)),
            )
            for payload in self._payloads(["Lot", "BatchLot"])
        ]
        if sku_scope:
            lots = [lot for lot in lots if lot.sku_id in sku_scope]
        if warehouse_scope:
            lots = [lot for lot in lots if lot.warehouse_id in warehouse_scope]
        return lots

    def write_action_receipts(self, action_payloads: list[dict]) -> list[dict]:
        """MVP 阶段只返回提交回执，不直接写动作中心正式表。"""
        now = datetime.now(UTC).isoformat()
        return [
            {
                "action_id": payload.get("action_id") or f"ACT-PG-DEMO-{index:04d}",
                "status": "SUBMITTED",
                "submitted_at": now,
                "target_system": "PostgresDemoActionCenter",
            }
            for index, payload in enumerate(action_payloads, start=1)
        ]

    def purchase_orders(self, sku_ids: list[str] | None = None, warehouse_ids: list[str] | None = None) -> list[PurchaseOrder]:
        """读取 ERP 采购订单 payload，并兼容旧字段 delivery_date/create_date。"""
        sku_scope = set(sku_ids or [])
        warehouse_scope = set(warehouse_ids or [])
        orders = [
            PurchaseOrder(
                po_id=str(payload.get("po_id") or payload.get("order_id") or payload["pk_biz"]),
                sku_id=str(payload.get("sku_id") or ""),
                warehouse_id=str(payload.get("warehouse_id") or ""),
                quantity=float(payload.get("quantity", 0.0)),
                unit_price=float(payload.get("unit_price", 0.0)),
                status=str(payload.get("status", "PENDING")),
                # 兼容旧 payload 字段，同时输出统一的 repository 数据类字段。
                expected_delivery_date=_optional_datetime(
                    payload.get("expected_delivery_date") or payload.get("delivery_date")
                ),
                created_at=_optional_datetime(payload.get("created_at") or payload.get("create_date")),
            )
            for payload in self._payloads(["PurchaseOrder", "PO"])
        ]
        if sku_scope:
            orders = [o for o in orders if o.sku_id in sku_scope]
        if warehouse_scope:
            orders = [o for o in orders if o.warehouse_id in warehouse_scope]
        return orders

    def purchase_prices(self, sku_ids: list[str] | None = None) -> list[PurchasePrice]:
        """读取 ERP 采购价格 payload，并兼容旧字段 valid_from/valid_to。"""
        sku_scope = set(sku_ids or [])
        prices = [
            PurchasePrice(
                price_id=str(payload.get("price_id") or payload["pk_biz"]),
                sku_id=str(payload.get("sku_id") or ""),
                supplier_id=str(payload.get("supplier_id") or ""),
                unit_price=float(payload.get("unit_price", 0.0)),
                currency=str(payload.get("currency", "CNY")),
                # 价格有效期统一映射为 effective_from/effective_to。
                effective_from=_datetime_or_default(payload.get("effective_from") or payload.get("valid_from")),
                effective_to=_optional_datetime(payload.get("effective_to") or payload.get("valid_to")),
            )
            for payload in self._payloads(["PurchasePrice", "Price"])
        ]
        if sku_scope:
            prices = [p for p in prices if p.sku_id in sku_scope]
        return prices

    def inventory_amounts(self, warehouse_ids: list[str] | None = None) -> list[InventoryAmount]:
        """读取库存金额 payload，可按仓库过滤。"""
        warehouse_scope = set(warehouse_ids or [])
        amounts = [
            InventoryAmount(
                amount_id=str(payload.get("amount_id") or payload["pk_biz"]),
                sku_id=str(payload.get("sku_id") or ""),
                warehouse_id=str(payload.get("warehouse_id") or ""),
                amount=float(payload.get("amount", 0.0)),
                currency=str(payload.get("currency", "CNY")),
                snapshot_date=_datetime_or_default(payload.get("snapshot_date")),
            )
            for payload in self._payloads(["InventoryAmount"])
        ]
        if warehouse_scope:
            amounts = [a for a in amounts if a.warehouse_id in warehouse_scope]
        return amounts

    def warehouse_inventories(self, warehouse_ids: list[str] | None = None) -> list[WarehouseInventory]:
        """读取 WMS 仓库库存 payload，并兼容 inv_id/unit_price/amount 等旧字段。"""
        warehouse_scope = set(warehouse_ids or [])
        inventories = [
            WarehouseInventory(
                inventory_id=str(payload.get("inventory_id") or payload.get("inv_id") or payload["pk_biz"]),
                warehouse_id=str(payload.get("warehouse_id") or ""),
                sku_id=str(payload.get("sku_id") or ""),
                qty=float(payload.get("qty", 0.0)),
                unit_cost=float(payload.get("unit_cost") or payload.get("unit_price") or 0.0),
                total_value=float(payload.get("total_value") or payload.get("amount") or 0.0),
                last_updated=_datetime_or_default(payload.get("last_updated") or payload.get("snapshot_date")),
            )
            for payload in self._payloads(["WarehouseInventory"])
        ]
        if warehouse_scope:
            inventories = [i for i in inventories if i.warehouse_id in warehouse_scope]
        return inventories

    def inventory_transactions(self, warehouse_ids: list[str] | None = None, sku_ids: list[str] | None = None) -> list[InventoryTransaction]:
        """读取 WMS 出入库流水 payload，并兼容 trans_type/trans_date/source_doc_id。"""
        warehouse_scope = set(warehouse_ids or [])
        sku_scope = set(sku_ids or [])
        transactions = [
            InventoryTransaction(
                transaction_id=str(payload.get("transaction_id") or payload["pk_biz"]),
                warehouse_id=str(payload.get("warehouse_id") or ""),
                sku_id=str(payload.get("sku_id") or ""),
                transaction_type=str(payload.get("transaction_type") or payload.get("trans_type") or "IN"),
                qty=float(payload.get("qty", 0.0)),
                unit_cost=float(payload.get("unit_cost") or payload.get("unit_price") or 0.0),
                transaction_date=_datetime_or_default(payload.get("transaction_date") or payload.get("trans_date")),
                reference_doc=str(payload.get("reference_doc") or payload.get("source_doc_id") or "") or None,
            )
            for payload in self._payloads(["InventoryTransaction", "Transaction"])
        ]
        if warehouse_scope:
            transactions = [t for t in transactions if t.warehouse_id in warehouse_scope]
        if sku_scope:
            transactions = [t for t in transactions if t.sku_id in sku_scope]
        return transactions

    def demand_forecasts(self, sku_ids: list[str] | None = None, warehouse_ids: list[str] | None = None) -> list[DemandForecast]:
        """读取计划/BI 需求预测 payload，并兼容 period_days/confidence。"""
        sku_scope = set(sku_ids or [])
        warehouse_scope = set(warehouse_ids or [])
        forecasts = [
            DemandForecast(
                forecast_id=str(payload.get("forecast_id") or payload["pk_biz"]),
                sku_id=str(payload.get("sku_id") or ""),
                warehouse_id=str(payload.get("warehouse_id") or ""),
                forecast_date=_datetime_or_default(payload.get("forecast_date")),
                horizon_days=int(payload.get("horizon_days") or payload.get("period_days") or 7),
                forecast_qty=float(payload.get("forecast_qty", 0.0)),
                confidence_level=float(payload.get("confidence_level") or payload.get("confidence") or 0.8),
                method=str(payload.get("method", "moving_average")),
            )
            for payload in self._payloads(["DemandForecast", "Forecast"])
        ]
        if sku_scope:
            forecasts = [f for f in forecasts if f.sku_id in sku_scope]
        if warehouse_scope:
            forecasts = [f for f in forecasts if f.warehouse_id in warehouse_scope]
        return forecasts

    def replenishment_params(self, sku_ids: list[str] | None = None) -> list[ReplenishmentParam]:
        """读取计划/BI 补货参数 payload，并兼容 replenish_cycle_days/safety_stock。"""
        sku_scope = set(sku_ids or [])
        params = [
            ReplenishmentParam(
                param_id=str(payload.get("param_id") or payload["pk_biz"]),
                sku_id=str(payload.get("sku_id") or ""),
                warehouse_id=str(payload.get("warehouse_id") or ""),
                min_order_qty=int(payload.get("min_order_qty", 0)),
                max_order_qty=int(payload.get("max_order_qty", 0)),
                order_interval_days=int(payload.get("order_interval_days") or payload.get("replenish_cycle_days") or 7),
                safety_stock_days=float(payload.get("safety_stock_days") or payload.get("safety_stock") or 0.0),
                lead_time_days=int(payload.get("lead_time_days", 0)),
            )
            for payload in self._payloads(["ReplenishmentParam", "Replenishment"])
            if payload.get("sku_id")
        ]
        if sku_scope:
            params = [p for p in params if p.sku_id in sku_scope]
        return params

    def sales_signals(self, sku_ids: list[str] | None = None, warehouse_ids: list[str] | None = None) -> list[SalesSignal]:
        """读取 POS/订单动销 payload，并兼容 quantity/amount/unit_price。"""
        sku_scope = set(sku_ids or [])
        warehouse_scope = set(warehouse_ids or [])
        signals = [
            SalesSignal(
                signal_id=str(payload.get("signal_id") or payload["pk_biz"]),
                sku_id=str(payload.get("sku_id") or ""),
                store_id=str(payload.get("store_id") or ""),
                warehouse_id=str(payload.get("warehouse_id") or ""),
                date=_datetime_or_default(payload.get("date")),
                sales_qty=float(payload.get("sales_qty") or payload.get("quantity") or 0.0),
                sales_amount=float(payload.get("sales_amount") or payload.get("amount") or 0.0),
                avg_price=float(payload.get("avg_price") or payload.get("unit_price") or 0.0),
            )
            for payload in self._payloads(["SalesSignal", "Sales"])
        ]
        if sku_scope:
            signals = [s for s in signals if s.sku_id in sku_scope]
        if warehouse_scope:
            signals = [s for s in signals if s.warehouse_id in warehouse_scope]
        return signals

    def store_demands(self, store_ids: list[str] | None = None, sku_ids: list[str] | None = None) -> list[StoreDemand]:
        """读取门店需求 payload，并兼容 quantity/amount。"""
        store_scope = set(store_ids or [])
        sku_scope = set(sku_ids or [])
        demands = [
            StoreDemand(
                demand_id=str(payload.get("demand_id") or payload["pk_biz"]),
                store_id=str(payload.get("store_id") or ""),
                sku_id=str(payload.get("sku_id") or ""),
                date=_datetime_or_default(payload.get("date")),
                demand_qty=float(payload.get("demand_qty") or payload.get("quantity") or 0.0),
                demand_amount=float(payload.get("demand_amount") or payload.get("amount") or 0.0),
                status=str(payload.get("status", "PENDING")),
            )
            for payload in self._payloads(["StoreDemand", "Demand"])
        ]
        if store_scope:
            demands = [d for d in demands if d.store_id in store_scope]
        if sku_scope:
            demands = [d for d in demands if d.sku_id in sku_scope]
        return demands

    def inventory_budgets(self) -> list[InventoryBudget]:
        """读取财务库存预算 payload，并兼容 currency/used_amount/start_date/end_date。"""
        return [
            InventoryBudget(
                budget_id=str(payload.get("budget_id") or payload["pk_biz"]),
                category_id=str(payload.get("category_id") or ""),
                warehouse_id=str(payload.get("warehouse_id") or ""),
                budget_amount=float(payload.get("budget_amount", 0.0)),
                budget_currency=str(payload.get("budget_currency") or payload.get("currency") or "CNY"),
                actual_amount=float(payload.get("actual_amount") or payload.get("used_amount") or 0.0),
                period_start=_datetime_or_default(payload.get("period_start") or payload.get("start_date")),
                period_end=_datetime_or_default(payload.get("period_end") or payload.get("end_date")),
            )
            for payload in self._payloads(["InventoryBudget", "Budget"])
        ]

    def capital_occupancies(self, warehouse_ids: list[str] | None = None) -> list[CapitalOccupancy]:
        """读取财务资金占用 payload，并兼容 interest_rate/snapshot_date。"""
        warehouse_scope = set(warehouse_ids or [])
        occupancies = [
            CapitalOccupancy(
                occupancy_id=str(payload.get("occupancy_id") or payload["pk_biz"]),
                sku_id=str(payload.get("sku_id") or ""),
                warehouse_id=str(payload.get("warehouse_id") or ""),
                category_id=str(payload.get("category_id") or ""),
                amount=float(payload.get("amount", 0.0)),
                currency=str(payload.get("currency", "CNY")),
                rate=float(payload.get("rate") or payload.get("interest_rate") or 0.08),
                calculation_date=_datetime_or_default(payload.get("calculation_date") or payload.get("snapshot_date")),
            )
            for payload in self._payloads(["CapitalOccupancy"])
        ]
        if warehouse_scope:
            occupancies = [o for o in occupancies if o.warehouse_id in warehouse_scope]
        return occupancies

    def object_links(
        self,
        link_types: list[str] | None = None,
        from_pk_biz: str | None = None,
        to_pk_biz: str | None = None,
    ) -> list[ObjectLinkRef]:
        """通过对 aquilair_object 做两次 join 解析 object_link 边，返回业务键而非数据库 UUID。"""
        from_obj = aliased(AquilairObject)
        to_obj = aliased(AquilairObject)
        with self._session_factory() as session:
            stmt = (
                select(ObjectLink, from_obj, to_obj)
                .join(from_obj, ObjectLink.from_object_id == from_obj.object_id)
                .join(to_obj, ObjectLink.to_object_id == to_obj.object_id)
                .where(ObjectLink.tenant_id == self.tenant_id)
            )
            if link_types:
                stmt = stmt.where(ObjectLink.link_type.in_(link_types))
            if from_pk_biz:
                stmt = stmt.where(from_obj.pk_biz == from_pk_biz)
            if to_pk_biz:
                stmt = stmt.where(to_obj.pk_biz == to_pk_biz)
            rows = session.execute(stmt).all()
            return [
                ObjectLinkRef(
                    link_type=link.link_type,
                    from_object_type=from_row.object_type,
                    from_pk_biz=from_row.pk_biz,
                    to_object_type=to_row.object_type,
                    to_pk_biz=to_row.pk_biz,
                    properties=dict(link.properties or {}),
                )
                for link, from_row, to_row in rows
            ]

    def _payloads(self, object_types: list[str]) -> list[dict[str, Any]]:
        """按对象类型读取 payload，自动管理数据库会话。"""
        with self._session_factory() as session:
            return self._payloads_with_session(session, object_types)

    def _payloads_with_session(self, session: Session, object_types: list[str]) -> list[dict[str, Any]]:
        """复用外部 session 读取 payload，便于测试替换。"""
        stmt = (
            select(AquilairObject)
            .where(AquilairObject.tenant_id == self.tenant_id)
            .where(AquilairObject.object_type.in_(object_types))
            .where(AquilairObject.branch_id.is_(None))
            .order_by(AquilairObject.object_type, AquilairObject.pk_biz)
        )
        objects = session.scalars(stmt).all()
        payloads = []
        for obj in objects:
            payload = dict(obj.payload or {})
            payload.setdefault("pk_biz", obj.pk_biz)
            payload.setdefault("object_type", obj.object_type)
            payloads.append(payload)
        return payloads


def _to_sync_database_url(database_url: str) -> str | URL:
    """将 asyncpg 风格 URL 转为 SQLAlchemy 同步 engine 可用的 psycopg2 URL。"""
    if database_url.startswith("postgresql+asyncpg://"):
        return database_url.replace("postgresql+asyncpg://", "postgresql+psycopg2://", 1)
    if database_url.startswith("postgres://"):
        return database_url.replace("postgres://", "postgresql+psycopg2://", 1)
    if database_url.startswith("postgresql://"):
        return database_url.replace("postgresql://", "postgresql+psycopg2://", 1)
    return database_url


def _optional_datetime(value: Any) -> datetime | None:
    """兼容 JSON 字符串和数据库驱动直接返回的 datetime。"""
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        return value
    if isinstance(value, str):
        return datetime.fromisoformat(value)
    raise TypeError(f"Unsupported datetime value: {value!r}")


def _datetime_or_default(value: Any) -> datetime:
    return _optional_datetime(value) or DEFAULT_DATETIME
