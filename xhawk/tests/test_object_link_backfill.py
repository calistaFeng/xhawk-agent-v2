"""object_link 关系边回填与读方法测试。

覆盖两部分：
1. `scripts/backfill_object_links.py` 的纯函数 `_derive_links`（不依赖数据库）。
2. `PostgresGraphRepository.object_links()` 的契约测试（复用 sqlite 内存库 + 真实 ORM 插入）。
"""
from __future__ import annotations

import uuid

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.orm.ontology import AquilairObject, Base, ObjectLink
from app.repository import ObjectLinkRef
from app.repository.postgres import PostgresGraphRepository
from scripts.backfill_object_links import LINK_TYPES, SKIPPED_LINK_TYPES, _derive_links


def _make_object(object_type: str, pk_biz: str, payload: dict, object_id: uuid.UUID) -> AquilairObject:
    """构造一个未持久化的 AquilairObject，仅用于喂给 _derive_links 做纯函数测试。"""
    return AquilairObject(object_id=object_id, object_type=object_type, tenant_id="T001", pk_biz=pk_biz, payload=payload)


def test_derive_links_covers_seven_relation_types() -> None:
    """7 种可推导关系类型均应从业务外键正确推导出来。"""
    cat_id, sku_id, wh_id, pos_id, lot_id, po_id = (uuid.uuid4() for _ in range(6))

    category = _make_object("ProductCategory", "CAT-DEMO", {"category_id": "CAT-DEMO"}, cat_id)
    sku = _make_object("SKU", "SKU-DEMO", {"sku_id": "SKU-DEMO", "category_id": "CAT-DEMO"}, sku_id)
    warehouse = _make_object("OrgWarehouse", "WH-DEMO", {"warehouse_id": "WH-DEMO"}, wh_id)
    position = _make_object(
        "OnhandInventory", "SKU-DEMO@WH-DEMO", {"sku_id": "SKU-DEMO", "warehouse_id": "WH-DEMO"}, pos_id
    )
    lot = _make_object(
        "Lot", "LOT-DEMO", {"batch_id": "LOT-DEMO", "sku_id": "SKU-DEMO", "warehouse_id": "WH-DEMO"}, lot_id
    )
    po = _make_object("PurchaseOrder", "PO-DEMO", {"po_id": "PO-DEMO", "sku_id": "SKU-DEMO"}, po_id)

    objects = [category, sku, warehouse, position, lot, po]
    index = {(obj.object_type, obj.pk_biz): obj.object_id for obj in objects}
    by_type: dict[str, list[AquilairObject]] = {}
    for obj in objects:
        by_type.setdefault(obj.object_type, []).append(obj)

    links = _derive_links(index, by_type)
    link_map = {link_type: (from_id, to_id) for link_type, from_id, to_id in links}

    assert set(link_map) == set(LINK_TYPES)
    assert link_map["CAT_HAS_SKU"] == (cat_id, sku_id)
    assert link_map["INV_BELONGS_TO_SKU"] == (pos_id, sku_id)
    assert link_map["INV_LOCATED_AT_WH"] == (pos_id, wh_id)
    assert link_map["BATCH_BELONGS_TO_SKU"] == (lot_id, sku_id)
    assert link_map["BATCH_LOCATED_AT_WH"] == (lot_id, wh_id)
    assert link_map["INV_CONSISTS_OF_BATCH"] == (pos_id, lot_id)
    assert link_map["PO_BELONGS_TO_SKU"] == (po_id, sku_id)


def test_derive_links_skips_when_foreign_key_target_missing() -> None:
    """外键指向的对象不在索引中时（脏数据/缺失），不应产出关系边，也不应抛异常。"""
    sku_id = uuid.uuid4()
    sku = _make_object("SKU", "SKU-ORPHAN", {"sku_id": "SKU-ORPHAN", "category_id": "CAT-MISSING"}, sku_id)

    links = _derive_links({}, {"SKU": [sku]})

    assert links == []


def test_skipped_link_types_are_explicit_and_documented() -> None:
    """CAT_HAS_CHILD_CAT 和 BATCH_AVAIL_ADJUSTS_INV 必须被显式跳过并给出原因，不能编造数据源。"""
    assert set(SKIPPED_LINK_TYPES) == {"CAT_HAS_CHILD_CAT", "BATCH_AVAIL_ADJUSTS_INV"}
    assert all(reason for reason in SKIPPED_LINK_TYPES.values())


def test_postgres_repository_object_links_resolves_business_keys() -> None:
    """object_links() 应通过两次 join 把 UUID 边解析为 (object_type, pk_biz) 业务键，并支持过滤参数。"""
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)

    cat_id, sku_id = uuid.uuid4(), uuid.uuid4()
    with Session(engine) as session:
        session.add_all(
            [
                AquilairObject(
                    object_id=cat_id,
                    object_type="ProductCategory",
                    tenant_id="T001",
                    pk_biz="CAT-LINK",
                    payload={"category_id": "CAT-LINK"},
                ),
                AquilairObject(
                    object_id=sku_id,
                    object_type="SKU",
                    tenant_id="T001",
                    pk_biz="SKU-LINK",
                    payload={"sku_id": "SKU-LINK", "category_id": "CAT-LINK"},
                ),
                ObjectLink(
                    tenant_id="T001",
                    link_type="CAT_HAS_SKU",
                    from_object_id=cat_id,
                    to_object_id=sku_id,
                    properties={},
                ),
            ]
        )
        session.commit()

    repository = PostgresGraphRepository("sqlite:///:memory:", tenant_id="T001")
    repository._engine = engine
    repository._session_factory = lambda: Session(engine)  # type: ignore[assignment]

    expected = [
        ObjectLinkRef(
            link_type="CAT_HAS_SKU",
            from_object_type="ProductCategory",
            from_pk_biz="CAT-LINK",
            to_object_type="SKU",
            to_pk_biz="SKU-LINK",
            properties={},
        )
    ]

    assert repository.object_links() == expected
    assert repository.object_links(link_types=["CAT_HAS_SKU"]) == expected
    assert repository.object_links(link_types=["OTHER_TYPE"]) == []
    assert repository.object_links(from_pk_biz="CAT-LINK") == expected
    assert repository.object_links(to_pk_biz="SKU-LINK") == expected
    assert repository.object_links(from_pk_biz="NOPE") == []
