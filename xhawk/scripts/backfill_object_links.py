"""脚本：从 aquilair_object 已有业务外键 回填 object_link 关系边。

只推导当前数据可以完整支撑的关系类型，明确跳过缺少数据源的关系类型（见 SKIPPED_LINK_TYPES），
不编造数据。运行前需先执行 seed_demo_ontology.py，因为本脚本依赖 aquilair_object 中已有数据。
"""
from __future__ import annotations

import asyncio
import sys
import uuid
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sqlalchemy import delete, select, text

from app.core.config import settings
from app.core.database import AsyncSessionLocal, engine
from app.orm.ontology import AquilairObject, ObjectLink

# 回填依赖的源对象类型：品类、仓库、SKU、库存位置、批次、采购订单。
SOURCE_OBJECT_TYPES = [
    "ProductCategory",
    "OrgWarehouse",
    "SKU",
    "OnhandInventory",
    "Lot",
    "PurchaseOrder",
]

# 本次回填覆盖的 7 种关系类型，命名对齐 03. 关系 Link （608更新）。
LINK_TYPES = [
    "CAT_HAS_SKU",
    "INV_BELONGS_TO_SKU",
    "INV_LOCATED_AT_WH",
    "BATCH_BELONGS_TO_SKU",
    "BATCH_LOCATED_AT_WH",
    "INV_CONSISTS_OF_BATCH",
    "PO_BELONGS_TO_SKU",
]

# 明确跳过的关系类型及原因，避免用推测数据补造关系边。
SKIPPED_LINK_TYPES = {
    "CAT_HAS_CHILD_CAT": "当前 Category 本体对象无父子层级字段，无法推导品类树关系。",
    "BATCH_AVAIL_ADJUSTS_INV": "当前无独立 BatchAvailability 对象类型，无法推导批次可用性修正关系。",
}


async def backfill() -> None:
    """回填 object_link 关系边：从既有业务外键推导，先删后插，幂等可重跑。"""
    async with AsyncSessionLocal() as session:
        objects = (
            await session.scalars(
                select(AquilairObject)
                .where(AquilairObject.tenant_id == settings.tenant_id)
                .where(AquilairObject.object_type.in_(SOURCE_OBJECT_TYPES))
                .where(AquilairObject.branch_id.is_(None))
            )
        ).all()

        index = {(obj.object_type, obj.pk_biz): obj.object_id for obj in objects}
        by_type: dict[str, list[AquilairObject]] = {}
        for obj in objects:
            by_type.setdefault(obj.object_type, []).append(obj)

        links = _derive_links(index, by_type)

        await session.execute(
            delete(ObjectLink).where(
                ObjectLink.tenant_id == settings.tenant_id,
                ObjectLink.link_type.in_(LINK_TYPES),
            )
        )
        session.add_all(
            ObjectLink(
                tenant_id=settings.tenant_id,
                link_type=link_type,
                from_object_id=from_id,
                to_object_id=to_id,
                properties={},
            )
            for link_type, from_id, to_id in links
        )
        await session.commit()

    await engine.dispose()
    counts = Counter(link_type for link_type, _, _ in links)
    print("Backfilled object_link relations:")
    for link_type in LINK_TYPES:
        print(f"  {link_type}: {counts[link_type]}")
    print("Skipped relation types (missing data source, not backfilled):")
    for link_type, reason in SKIPPED_LINK_TYPES.items():
        print(f"  {link_type}: {reason}")


def _derive_links(
    index: dict[tuple[str, str], uuid.UUID],
    by_type: dict[str, list[AquilairObject]],
) -> list[tuple[str, uuid.UUID, uuid.UUID]]:
    """按已有业务外键推导 7 种关系边，返回 (link_type, from_object_id, to_object_id) 列表。"""
    links: list[tuple[str, uuid.UUID, uuid.UUID]] = []

    for sku in by_type.get("SKU", []):
        category_id = _payload_str(sku, "category_id")
        if category_id and ("ProductCategory", category_id) in index:
            links.append(("CAT_HAS_SKU", index[("ProductCategory", category_id)], sku.object_id))

    for position in by_type.get("OnhandInventory", []):
        sku_id = _payload_str(position, "sku_id")
        warehouse_id = _payload_str(position, "warehouse_id")
        if sku_id and ("SKU", sku_id) in index:
            links.append(("INV_BELONGS_TO_SKU", position.object_id, index[("SKU", sku_id)]))
        if warehouse_id and ("OrgWarehouse", warehouse_id) in index:
            links.append(("INV_LOCATED_AT_WH", position.object_id, index[("OrgWarehouse", warehouse_id)]))

    for lot in by_type.get("Lot", []):
        sku_id = _payload_str(lot, "sku_id")
        warehouse_id = _payload_str(lot, "warehouse_id")
        if sku_id and ("SKU", sku_id) in index:
            links.append(("BATCH_BELONGS_TO_SKU", lot.object_id, index[("SKU", sku_id)]))
        if warehouse_id and ("OrgWarehouse", warehouse_id) in index:
            links.append(("BATCH_LOCATED_AT_WH", lot.object_id, index[("OrgWarehouse", warehouse_id)]))
        if sku_id and warehouse_id:
            position_pk = f"{sku_id}@{warehouse_id}"
            if ("OnhandInventory", position_pk) in index:
                links.append(("INV_CONSISTS_OF_BATCH", index[("OnhandInventory", position_pk)], lot.object_id))

    for po in by_type.get("PurchaseOrder", []):
        sku_id = _payload_str(po, "sku_id")
        if sku_id and ("SKU", sku_id) in index:
            links.append(("PO_BELONGS_TO_SKU", po.object_id, index[("SKU", sku_id)]))

    return links


def _payload_str(obj: AquilairObject, key: str) -> str | None:
    """从 payload 中读取字符串外键字段，缺失时返回 None。"""
    value = (obj.payload or {}).get(key)
    return str(value) if value else None


async def _ensure_database_connection() -> None:
    """验证数据库连接可用，失败时让脚本直接抛出异常。"""
    async with engine.connect() as conn:
        await conn.execute(text("SELECT 1"))


async def main() -> None:
    """脚本入口：先检查连接，再执行回填。"""
    await _ensure_database_connection()
    await backfill()


if __name__ == "__main__":
    asyncio.run(main())
