"""脚本：写入 PostgreSQL realistic ontology mirror。
把 xHawk 演示供应链本体数据写入 PostgreSQL，作为 NebulaGraph 投影的源数据。"""
from __future__ import annotations

import asyncio
import sys
import uuid
from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import asdict, is_dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, cast

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sqlalchemy import delete, text

from app.core.config import settings
from app.core.database import AsyncSessionLocal, engine
from app.orm.ontology import ActionRecommendation, AquilairObject, RiskEvent
from app.repository import (
    BatchLot,
    CapitalOccupancy,
    Category,
    DemandForecast,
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

OBJECT_TYPES = [
    "ProductCategory",
    "OrgWarehouse",
    "SKU",
    "OnhandInventory",
    "Lot",
    "PurchaseOrder",
    "PurchasePrice",
    "InventoryAmount",
    "WarehouseInventory",
    "InventoryTransaction",
    "DemandForecast",
    "ReplenishmentParam",
    "SalesSignal",
    "StoreDemand",
    "InventoryBudget",
    "CapitalOccupancy",
]

DEMO_RISK_EVENT_ID = uuid.UUID("11111111-1111-4111-8111-111111111111")
DEMO_ACTION_ID = uuid.UUID("22222222-2222-4222-8222-222222222222")


def _dt(value: str) -> datetime:
    """把固定演示日期转为 datetime，保持 seed 数据可复现。"""
    return datetime.fromisoformat(value)


async def seed() -> None:
    """写入 PostgreSQL realistic ontology mirror。

    该脚本直接构造一套覆盖 ERP、WMS、POS、计划和财务
    的本体对象镜像。PostgreSQL 在 MVP 中扮演本地 ODS/数据湖仓替身；后续可由真实 ETL 或 CDC
    将同类 payload 写入 aquilair_object，再投影关系到 NebulaGraph。
    """
    dataset = _build_realistic_dataset()
    _validate_dataset(dataset)

    async with AsyncSessionLocal() as session:
        await session.execute(delete(ActionRecommendation).where(ActionRecommendation.action_id == DEMO_ACTION_ID))
        await session.execute(delete(RiskEvent).where(RiskEvent.event_id == DEMO_RISK_EVENT_ID))
        await session.execute(
            delete(AquilairObject).where(
                AquilairObject.tenant_id == settings.tenant_id,
                AquilairObject.object_type.in_(OBJECT_TYPES),
            )
        )
        objects = _to_ontology_objects(dataset)
        session.add_all(objects)
        session.add(_demo_risk_event())
        await session.flush()
        session.add(_demo_action_recommendation())
        await session.commit()

    await engine.dispose()
    counts = Counter(obj.object_type for obj in objects)
    print("Seeded PostgreSQL realistic ontology mirror:")
    for object_type in OBJECT_TYPES:
        print(f"  {object_type}: {counts[object_type]}")
    print("  RiskEvent: 1")
    print("  ActionRecommendation: 1")


def _build_realistic_dataset() -> dict[str, Sequence[Any]]:
    """构造一套业务 ID 可追溯的供应链真实场景镜像数据。"""
    categories = [
        Category("CAT-MEAT", "肉类原料", "Star", 1.3, 5.0, 8.0),
        Category("CAT-FRUIT", "水果", "Watch", 0.8, 4.0, 7.0),
        Category("CAT-VEG", "蔬菜", "Normal", 1.0, 3.0, 6.0),
    ]
    warehouses = [
        Warehouse("SH001", "上海中央仓", "华东"),
        Warehouse("NJ001", "南京前置仓", "华东"),
        Warehouse("HZ001", "杭州城市仓", "华东"),
        Warehouse("WH001", "武汉区域仓", "华中"),
        Warehouse("GZ001", "广州区域仓", "华南"),
        Warehouse("SZ001", "苏州城市仓", "华东"),
    ]
    skus = [
        Sku("MAT-ME-001", "五花肉", "CAT-MEAT", "Growth", 1.05, "A", True, 120, 180, 32, 90),
        Sku("MAT-ME-003", "牛腩", "CAT-MEAT", "Maturity", 1.0, "A", True, 497, 650, 45, 90),
        Sku("MAT-ME-007", "冻鸡翅", "CAT-MEAT", "Growth", 1.05, "A", True, 180, 260, 18, 120),
        Sku("MAT-FR-001", "红富士苹果", "CAT-FRUIT", "Maturity", 1.0, "A", True, 180, 250, 8, 45),
        Sku("MAT-FR-002", "香蕉", "CAT-FRUIT", "Maturity", 1.0, "A", True, 160, 220, 5, 7),
        Sku("MAT-FR-005", "水蜜桃", "CAT-FRUIT", "Decline", 0.8, "C", False, 90, 130, 10, 7),
        Sku("MAT-FR-006", "草莓盒", "CAT-FRUIT", "Growth", 1.05, "A", True, 120, 180, 16, 5),
        Sku("MAT-VE-001", "白萝卜", "CAT-VEG", "Maturity", 1.0, "C", False, 100, 180, 3, 20),
        Sku("MAT-VE-003", "菠菜", "CAT-VEG", "Growth", 1.05, "A", True, 80, 130, 6, 5),
        Sku("MAT-VE-005", "生菜", "CAT-VEG", "Growth", 1.05, "A", True, 90, 140, 3.5, 4),
    ]
    positions = [
        InventoryPosition("MAT-ME-001", "SH001", 30, 50, 50),
        InventoryPosition("MAT-ME-001", "NJ001", 420, 45, 0),
        InventoryPosition("MAT-ME-001", "WH001", 500, 35, 80),
        InventoryPosition("MAT-ME-003", "SH001", 220, 80, 0),
        InventoryPosition("MAT-ME-003", "NJ001", 272, 70, 120),
        InventoryPosition("MAT-ME-007", "SH001", 90, 42, 80),
        InventoryPosition("MAT-ME-007", "NJ001", 430, 30, 0),
        InventoryPosition("MAT-FR-001", "SH001", 50, 180, 0),
        InventoryPosition("MAT-FR-001", "NJ001", 1200, 150, 0),
        InventoryPosition("MAT-FR-002", "SH001", 900, 260, 100),
        InventoryPosition("MAT-FR-005", "SH001", 7600, 25, 0),
        InventoryPosition("MAT-FR-005", "NJ001", 40, 18, 0),
        InventoryPosition("MAT-FR-005", "WH001", 420, 12, 200),
        InventoryPosition("MAT-FR-006", "SH001", 720, 80, 0),
        InventoryPosition("MAT-FR-006", "HZ001", 90, 45, 0),
        InventoryPosition("MAT-VE-001", "SH001", 58000, 80, 1200),
        InventoryPosition("MAT-VE-001", "NJ001", 26241, 55, 0),
        InventoryPosition("MAT-VE-003", "SH001", 700, 90, 0),
        InventoryPosition("MAT-VE-003", "NJ001", 280, 80, 0),
        InventoryPosition("MAT-VE-005", "SH001", 80, 60, 0),
        InventoryPosition("MAT-VE-005", "NJ001", 460, 38, 0),
    ]
    lots = [
        BatchLot("BATCH-PEACH-001", "MAT-FR-005", "SH001", 230, 2, 1),
        BatchLot("BATCH-PEACH-002", "MAT-FR-005", "SH001", 580, 4, 2),
        BatchLot("BATCH-PEACH-003", "MAT-FR-005", "NJ001", 40, 3, 1),
        BatchLot("BATCH-STRAW-001", "MAT-FR-006", "SH001", 180, 1, 1),
        BatchLot("BATCH-STRAW-002", "MAT-FR-006", "SH001", 540, 3, 2),
        BatchLot("BATCH-BEEF-001", "MAT-ME-003", "SH001", 120, 79, 1),
        BatchLot("BATCH-BEEF-002", "MAT-ME-003", "SH001", 100, 18, 2),
        BatchLot("BATCH-SPINACH-001", "MAT-VE-003", "SH001", 150, 1, 1),
        BatchLot("BATCH-LETTUCE-001", "MAT-VE-005", "NJ001", 220, 2, 1),
    ]
    purchase_orders = [
        PurchaseOrder("PO-001", "MAT-ME-001", "SH001", 500, 30, "IN_TRANSIT", _dt("2026-07-05T00:00:00"), _dt("2026-06-28T00:00:00")),
        PurchaseOrder("PO-002", "MAT-ME-003", "NJ001", 300, 42, "PENDING", _dt("2026-07-08T00:00:00"), _dt("2026-06-29T00:00:00")),
        PurchaseOrder("PO-003", "MAT-FR-001", "SH001", 2000, 7.5, "DELIVERED", _dt("2026-06-30T00:00:00"), _dt("2026-06-25T00:00:00")),
        PurchaseOrder("PO-004", "MAT-FR-002", "NJ001", 1500, 4.8, "IN_TRANSIT", _dt("2026-07-03T00:00:00"), _dt("2026-06-27T00:00:00")),
        PurchaseOrder("PO-005", "MAT-FR-005", "WH001", 200, 9.5, "PENDING", _dt("2026-07-04T00:00:00"), _dt("2026-07-01T00:00:00")),
        PurchaseOrder("PO-006", "MAT-VE-003", "NJ001", 500, 5.5, "IN_TRANSIT", _dt("2026-07-02T00:00:00"), _dt("2026-06-28T00:00:00")),
    ]
    purchase_prices = [
        PurchasePrice("PP-001", "MAT-ME-001", "SUP-ME-001", 32, "CNY", _dt("2026-01-01T00:00:00"), None),
        PurchasePrice("PP-002", "MAT-ME-003", "SUP-ME-002", 45, "CNY", _dt("2026-01-01T00:00:00"), None),
        PurchasePrice("PP-003", "MAT-ME-007", "SUP-ME-003", 18, "CNY", _dt("2026-01-01T00:00:00"), None),
        PurchasePrice("PP-004", "MAT-FR-001", "SUP-FR-001", 8, "CNY", _dt("2026-01-01T00:00:00"), None),
        PurchasePrice("PP-005", "MAT-FR-002", "SUP-FR-001", 5, "CNY", _dt("2026-01-01T00:00:00"), None),
        PurchasePrice("PP-006", "MAT-FR-005", "SUP-FR-002", 10, "CNY", _dt("2026-01-01T00:00:00"), None),
        PurchasePrice("PP-007", "MAT-FR-006", "SUP-FR-002", 16, "CNY", _dt("2026-01-01T00:00:00"), None),
        PurchasePrice("PP-008", "MAT-VE-001", "SUP-VE-001", 3, "CNY", _dt("2026-01-01T00:00:00"), None),
        PurchasePrice("PP-009", "MAT-VE-003", "SUP-VE-002", 6, "CNY", _dt("2026-01-01T00:00:00"), None),
        PurchasePrice("PP-010", "MAT-VE-005", "SUP-VE-002", 3.5, "CNY", _dt("2026-01-01T00:00:00"), None),
    ]
    inventory_amounts = [
        InventoryAmount("IA-001", "MAT-ME-001", "SH001", 960, "CNY", _dt("2026-07-02T00:00:00")),
        InventoryAmount("IA-002", "MAT-ME-001", "NJ001", 13440, "CNY", _dt("2026-07-02T00:00:00")),
        InventoryAmount("IA-003", "MAT-FR-005", "SH001", 76000, "CNY", _dt("2026-07-02T00:00:00")),
        InventoryAmount("IA-004", "MAT-FR-005", "NJ001", 400, "CNY", _dt("2026-07-02T00:00:00")),
        InventoryAmount("IA-005", "MAT-VE-001", "SH001", 174000, "CNY", _dt("2026-07-02T00:00:00")),
    ]
    warehouse_inventories = [
        WarehouseInventory("WI-001", "SH001", "MAT-ME-001", 30, 32, 960, _dt("2026-07-02T00:00:00")),
        WarehouseInventory("WI-002", "NJ001", "MAT-ME-001", 420, 32, 13440, _dt("2026-07-02T00:00:00")),
        WarehouseInventory("WI-003", "SH001", "MAT-FR-005", 7600, 10, 76000, _dt("2026-07-02T00:00:00")),
        WarehouseInventory("WI-004", "NJ001", "MAT-FR-005", 40, 10, 400, _dt("2026-07-02T00:00:00")),
        WarehouseInventory("WI-005", "SH001", "MAT-VE-001", 58000, 3, 174000, _dt("2026-07-02T00:00:00")),
    ]
    inventory_transactions = [
        InventoryTransaction("IT-001", "SH001", "MAT-ME-001", "IN", 100, 32, _dt("2026-06-30T00:00:00"), "PO-001"),
        InventoryTransaction("IT-002", "SH001", "MAT-ME-001", "OUT", 50, 32, _dt("2026-06-29T00:00:00"), "SO-001"),
        InventoryTransaction("IT-003", "NJ001", "MAT-FR-002", "IN", 200, 5, _dt("2026-06-28T00:00:00"), "PO-004"),
        InventoryTransaction("IT-004", "SH001", "MAT-FR-005", "OUT", 120, 10, _dt("2026-07-01T00:00:00"), "SO-PEACH-001"),
        InventoryTransaction("IT-005", "NJ001", "MAT-FR-005", "TRANSFER_IN", 80, 10, _dt("2026-07-01T00:00:00"), "TR-PEACH-001"),
    ]
    demand_forecasts = [
        DemandForecast("DF-001", "MAT-ME-001", "SH001", _dt("2026-07-02T00:00:00"), 7, 350, 0.85, "moving_average"),
        DemandForecast("DF-002", "MAT-ME-001", "NJ001", _dt("2026-07-02T00:00:00"), 7, 315, 0.82, "moving_average"),
        DemandForecast("DF-003", "MAT-FR-005", "SH001", _dt("2026-07-02T00:00:00"), 7, 175, 0.78, "seasonal_decay"),
        DemandForecast("DF-004", "MAT-FR-005", "NJ001", _dt("2026-07-02T00:00:00"), 7, 126, 0.8, "seasonal_decay"),
        DemandForecast("DF-005", "MAT-VE-001", "SH001", _dt("2026-07-02T00:00:00"), 7, 560, 0.9, "moving_average"),
    ]
    replenishment_params = [
        ReplenishmentParam("RP-001", "MAT-ME-001", None, 100, 1000, 7, 3, 5),
        ReplenishmentParam("RP-002", "MAT-FR-005", None, 80, 500, 2, 1, 1),
        ReplenishmentParam("RP-003", "MAT-FR-006", None, 100, 600, 2, 1, 1),
        ReplenishmentParam("RP-004", "MAT-VE-001", None, 1000, 10000, 7, 2, 3),
        ReplenishmentParam("RP-005", "MAT-VE-005", None, 120, 800, 1, 1, 1),
    ]
    sales_signals = [
        SalesSignal("SS-001", "MAT-ME-001", "ST-SH-001", "SH001", _dt("2026-07-01T00:00:00"), 50, 1600, 32),
        SalesSignal("SS-002", "MAT-ME-001", "ST-NJ-001", "NJ001", _dt("2026-07-01T00:00:00"), 45, 1440, 32),
        SalesSignal("SS-003", "MAT-FR-005", "ST-SH-002", "SH001", _dt("2026-07-01T00:00:00"), 25, 250, 10),
        SalesSignal("SS-004", "MAT-FR-005", "ST-NJ-002", "NJ001", _dt("2026-07-01T00:00:00"), 18, 180, 10),
        SalesSignal("SS-005", "MAT-VE-001", "ST-SH-003", "SH001", _dt("2026-07-01T00:00:00"), 80, 240, 3),
    ]
    store_demands = [
        StoreDemand("SD-001", "华东-SH-001", "MAT-ME-001", _dt("2026-07-02T00:00:00"), 60, 1920, "CONFIRMED"),
        StoreDemand("SD-002", "华东-NJ-001", "MAT-ME-001", _dt("2026-07-02T00:00:00"), 50, 1600, "PENDING"),
        StoreDemand("SD-003", "华东-SH-002", "MAT-FR-005", _dt("2026-07-02T00:00:00"), 35, 350, "CONFIRMED"),
        StoreDemand("SD-004", "华东-NJ-002", "MAT-FR-005", _dt("2026-07-02T00:00:00"), 28, 280, "CONFIRMED"),
        StoreDemand("SD-005", "华东-SH-003", "MAT-VE-001", _dt("2026-07-02T00:00:00"), 100, 300, "PENDING"),
    ]
    inventory_budgets = [
        InventoryBudget("IB-001", "CAT-MEAT", None, 500000, "CNY", 385000, _dt("2026-07-01T00:00:00"), _dt("2026-07-31T00:00:00")),
        InventoryBudget("IB-002", "CAT-FRUIT", None, 800000, "CNY", 675000, _dt("2026-07-01T00:00:00"), _dt("2026-07-31T00:00:00")),
        InventoryBudget("IB-003", "CAT-VEG", None, 600000, "CNY", 520000, _dt("2026-07-01T00:00:00"), _dt("2026-07-31T00:00:00")),
        InventoryBudget("IB-004", None, "SH001", 800000, "CNY", 650000, _dt("2026-07-01T00:00:00"), _dt("2026-07-31T00:00:00")),
        InventoryBudget("IB-005", None, "WH001", 400000, "CNY", 320000, _dt("2026-07-01T00:00:00"), _dt("2026-07-31T00:00:00")),
    ]
    capital_occupancies = [
        CapitalOccupancy("CO-001", None, "SH001", None, 650000, "CNY", 0.08, _dt("2026-07-02T00:00:00")),
        CapitalOccupancy("CO-002", None, "NJ001", None, 285000, "CNY", 0.08, _dt("2026-07-02T00:00:00")),
        CapitalOccupancy("CO-003", None, "WH001", None, 320000, "CNY", 0.08, _dt("2026-07-02T00:00:00")),
        CapitalOccupancy("CO-004", None, None, "CAT-MEAT", 385000, "CNY", 0.08, _dt("2026-07-02T00:00:00")),
        CapitalOccupancy("CO-005", "MAT-FR-005", None, "CAT-FRUIT", 76400, "CNY", 0.08, _dt("2026-07-02T00:00:00")),
    ]
    return {
        "ProductCategory": categories,
        "OrgWarehouse": warehouses,
        "SKU": skus,
        "OnhandInventory": positions,
        "Lot": lots,
        "PurchaseOrder": purchase_orders,
        "PurchasePrice": purchase_prices,
        "InventoryAmount": inventory_amounts,
        "WarehouseInventory": warehouse_inventories,
        "InventoryTransaction": inventory_transactions,
        "DemandForecast": demand_forecasts,
        "ReplenishmentParam": replenishment_params,
        "SalesSignal": sales_signals,
        "StoreDemand": store_demands,
        "InventoryBudget": inventory_budgets,
        "CapitalOccupancy": capital_occupancies,
    }


def _to_ontology_objects(dataset: dict[str, Sequence[Any]]) -> list[AquilairObject]:
    objects: list[AquilairObject] = []
    for object_type, rows in dataset.items():
        objects.extend(_objects(object_type, ((_pk_biz(item), item) for item in rows)))
    return objects


def _demo_risk_event() -> RiskEvent:
    """生成固定 ID 的演示风险事件，支撑 NebulaGraph 风险链路投影验证。"""
    return RiskEvent(
        event_id=DEMO_RISK_EVENT_ID,
        tenant_id=settings.tenant_id,
        event_type="SKU_OVERSTOCK",
        severity="HIGH",
        status="OPEN",
        title="水蜜桃高库存风险",
        description="水蜜桃在上海中央仓库存显著高于短保质期销售消化能力。",
        object_refs=[
            {"object_type": "ProductCategory", "object_id": "CAT-FRUIT"},
            {"object_type": "SKU", "object_id": "MAT-FR-005"},
            {"object_type": "OrgWarehouse", "object_id": "SH001"},
        ],
        reason_card={
            "summary": "MAT-FR-005 在 SH001 出现高库存和近效期叠加风险。",
            "evidence": [
                {"metric": "onhand_qty", "value": 7600, "source": "OnhandInventory"},
                {"metric": "forecast_qty_7d", "value": 175, "source": "DemandForecast"},
            ],
        },
        event_metadata={"scope_type": "SKU", "run_id": "RUN-NEBULA-PROJECTION-001"},
        created_by="InventoryDiagnosisAgent",
        opened_at=_dt("2026-07-02T08:00:00"),
    )


def _demo_action_recommendation() -> ActionRecommendation:
    """生成固定 ID 的动作建议，用于验证 RiskEvent -> ActionRecommendation 边。"""
    return ActionRecommendation(
        action_id=DEMO_ACTION_ID,
        tenant_id=settings.tenant_id,
        event_id=DEMO_RISK_EVENT_ID,
        action_type="TRANSFER",
        action_subtype="CROSS_WAREHOUSE_REBALANCE",
        priority=90,
        status="PENDING",
        target_objects=[
            {"object_type": "SKU", "object_id": "MAT-FR-005"},
            {"object_type": "OrgWarehouse", "object_id": "SH001"},
        ],
        action_params={
            "sku_id": "MAT-FR-005",
            "warehouse_id": "SH001",
            "target_qty": 100,
            "to_warehouse_id": "NJ001",
        },
        expected_benefit={"net_benefit": 180.0, "currency": "CNY"},
        simulation_result={"transfer_net_benefit": 180.0, "feasible": True},
        created_at=_dt("2026-07-02T08:05:00"),
    )


def _objects(object_type: str, rows: Iterable[tuple[str, Any]]) -> list[AquilairObject]:
    """把业务对象批量转换为通用本体对象 ORM。"""
    return [
        AquilairObject(
            object_type=object_type,
            tenant_id=settings.tenant_id,
            pk_biz=pk_biz,
            payload=_payload(item),
        )
        for pk_biz, item in rows
    ]


def _pk_biz(item: Any) -> str:
    if isinstance(item, Category):
        return item.category_id
    if isinstance(item, Warehouse):
        return item.warehouse_id
    if isinstance(item, Sku):
        return item.sku_id
    if isinstance(item, InventoryPosition):
        return f"{item.sku_id}@{item.warehouse_id}"
    if isinstance(item, BatchLot):
        return item.batch_id
    if isinstance(item, PurchaseOrder):
        return item.po_id
    if isinstance(item, PurchasePrice):
        return item.price_id
    if isinstance(item, InventoryAmount):
        return item.amount_id
    if isinstance(item, WarehouseInventory):
        return item.inventory_id
    if isinstance(item, InventoryTransaction):
        return item.transaction_id
    if isinstance(item, DemandForecast):
        return item.forecast_id
    if isinstance(item, ReplenishmentParam):
        return item.param_id
    if isinstance(item, SalesSignal):
        return item.signal_id
    if isinstance(item, StoreDemand):
        return item.demand_id
    if isinstance(item, InventoryBudget):
        return item.budget_id
    if isinstance(item, CapitalOccupancy):
        return item.occupancy_id
    raise TypeError(f"Unsupported ontology item: {item!r}")


def _payload(item: Any) -> dict[str, Any]:
    """将 dataclass 转为 JSON payload，并补充部分兼容字段。"""
    if not is_dataclass(item):
        raise TypeError(f"Seed payload must be a dataclass: {item!r}")
    payload = cast(dict[str, Any], _jsonable(asdict(item)))
    if isinstance(item, Category):
        payload["category_name"] = item.name
    return payload


def _jsonable(value: Any) -> Any:
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, dict):
        return {key: _jsonable(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_jsonable(item) for item in value]
    return value


def _validate_dataset(dataset: dict[str, Sequence[Any]]) -> None:
    """校验本体镜像中的关键引用，避免 seed 出无法诊断的脏数据。"""
    sku_ids = {sku.sku_id for sku in dataset["SKU"] if isinstance(sku, Sku)}
    warehouse_ids = {warehouse.warehouse_id for warehouse in dataset["OrgWarehouse"] if isinstance(warehouse, Warehouse)}
    category_ids = {category.category_id for category in dataset["ProductCategory"] if isinstance(category, Category)}

    for sku in dataset["SKU"]:
        if isinstance(sku, Sku):
            _require(sku.category_id in category_ids, f"SKU {sku.sku_id} references missing category {sku.category_id}")

    for object_type in [
        "OnhandInventory",
        "Lot",
        "PurchaseOrder",
        "InventoryAmount",
        "WarehouseInventory",
        "InventoryTransaction",
        "DemandForecast",
        "SalesSignal",
    ]:
        for item in dataset[object_type]:
            sku_id = getattr(item, "sku_id")
            warehouse_id = getattr(item, "warehouse_id")
            _require(sku_id in sku_ids, f"{object_type} {_pk_biz(item)} references missing SKU {sku_id}")
            _require(warehouse_id in warehouse_ids, f"{object_type} {_pk_biz(item)} references missing warehouse {warehouse_id}")

    for item in dataset["PurchasePrice"]:
        _require(isinstance(item, PurchasePrice) and item.sku_id in sku_ids, f"PurchasePrice {_pk_biz(item)} references missing SKU")
    for item in dataset["ReplenishmentParam"]:
        _require(isinstance(item, ReplenishmentParam) and item.sku_id in sku_ids, f"ReplenishmentParam {_pk_biz(item)} references missing SKU")
    for item in dataset["StoreDemand"]:
        _require(isinstance(item, StoreDemand) and item.sku_id in sku_ids, f"StoreDemand {_pk_biz(item)} references missing SKU")
    for item in dataset["InventoryBudget"]:
        if isinstance(item, InventoryBudget):
            if item.category_id:
                _require(item.category_id in category_ids, f"InventoryBudget {item.budget_id} references missing category {item.category_id}")
            if item.warehouse_id:
                _require(item.warehouse_id in warehouse_ids, f"InventoryBudget {item.budget_id} references missing warehouse {item.warehouse_id}")
    for item in dataset["CapitalOccupancy"]:
        if isinstance(item, CapitalOccupancy):
            if item.sku_id:
                _require(item.sku_id in sku_ids, f"CapitalOccupancy {item.occupancy_id} references missing SKU {item.sku_id}")
            if item.warehouse_id:
                _require(item.warehouse_id in warehouse_ids, f"CapitalOccupancy {item.occupancy_id} references missing warehouse {item.warehouse_id}")
            if item.category_id:
                _require(item.category_id in category_ids, f"CapitalOccupancy {item.occupancy_id} references missing category {item.category_id}")


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise ValueError(message)


async def _ensure_database_connection() -> None:
    """验证数据库连接可用，失败时让脚本直接抛出异常。"""
    async with engine.connect() as conn:
        await conn.execute(text("SELECT 1"))


async def main() -> None:
    """脚本入口：先检查连接，再执行 seed。"""
    await _ensure_database_connection()
    await seed()


if __name__ == "__main__":
    asyncio.run(main())
