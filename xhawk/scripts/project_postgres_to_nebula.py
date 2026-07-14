"""执行 NebulaGraph DDL 语句。
把 PostgreSQL 镜像的 P0 对象投影到 NebulaGraph 图数据库,
把ddl投影写入 NebulaGraph。
--execute 投影数据到 NebulaGraph。

关系边说明：CAT_HAS_SKU/INV_BELONGS_TO_SKU/INV_LOCATED_AT_WH/BATCH_BELONGS_TO_SKU/
BATCH_LOCATED_AT_WH/INV_CONSISTS_OF_BATCH/PO_BELONGS_TO_SKU 这 7 种边从 PostgreSQL
的 object_link 表读取（而非重复从 aquilair_object 外键推导），因此运行本脚本前必须
先执行 scripts/backfill_object_links.py 回填 object_link，否则这 7 种边不会产出。
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import create_engine, select
from sqlalchemy.engine import URL
from sqlalchemy.orm import Session, sessionmaker

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.core.config import settings
from app.orm.ontology import ActionRecommendation, AquilairObject, RiskEvent
from app.repository import standardize_ontology_tag
from app.repository.postgres import PostgresGraphRepository
from scripts.backfill_object_links import LINK_TYPES as OBJECT_LINK_EDGE_TYPES

GRAPH_SPACE = "xhawk_ontology"
DEFAULT_BRANCH_ID = "MAIN"
DEFAULT_ORG_ID = "ORG_AQUILAIR"
DEFAULT_ORG_NAME = "Aquilair"


@dataclass(frozen=True)
class Vertex:
    """NebulaGraph Vertex 投影结果。"""

    tag: str
    vid: str
    props: dict[str, Any]


@dataclass(frozen=True)
class Edge:
    """NebulaGraph Edge 投影结果。"""

    edge_type: str
    src_vid: str
    dst_vid: str
    props: dict[str, Any]


@dataclass(frozen=True)
class ProjectionResult:
    """PostgreSQL 镜像到 NebulaGraph 的投影结果。"""

    vertices: list[Vertex]
    edges: list[Edge]


# object_link 表中 7 种重叠关系类型对应的边属性构造函数。
# from_vertex/to_vertex 的角色与 scripts/backfill_object_links.py 的 _derive_links 保持一致；
# 属性字段和取值来源与重构前的内联推导逐字段对齐，未新增/删减字段。
_OBJECT_LINK_EDGE_PROPS: dict[str, Callable[[Vertex, Vertex, dict[str, Any]], dict[str, Any]]] = {
    "CAT_HAS_SKU": lambda frm, to, ctx: _edge_context(ctx, category_level=0),
    "INV_BELONGS_TO_SKU": lambda frm, to, ctx: _edge_context(
        ctx, inventory_type=frm.props.get("inventory_type"), snapshot_time=frm.props.get("snapshot_time")
    ),
    "INV_LOCATED_AT_WH": lambda frm, to, ctx: _edge_context(
        ctx, snapshot_time=frm.props.get("snapshot_time"), inventory_type=frm.props.get("inventory_type")
    ),
    "BATCH_BELONGS_TO_SKU": lambda frm, to, ctx: _edge_context(
        ctx, lot_qty=frm.props.get("lot_qty"), expiry_date=frm.props.get("expiry_date")
    ),
    "BATCH_LOCATED_AT_WH": lambda frm, to, ctx: _edge_context(
        ctx, remaining_days=frm.props.get("remaining_days"), lot_qty=frm.props.get("lot_qty")
    ),
    "INV_CONSISTS_OF_BATCH": lambda frm, to, ctx: _edge_context(
        ctx, qty_share=to.props.get("lot_qty"), snapshot_time=to.props.get("snapshot_time")
    ),
    "PO_BELONGS_TO_SKU": lambda frm, to, ctx: _edge_context(
        ctx,
        po_qty=frm.props.get("po_qty"),
        open_qty=frm.props.get("open_qty"),
        expected_arrival_date=frm.props.get("expected_arrival_date"),
    ),
}


def main() -> int:
    """脚本入口：生成 P0 投影 nGQL，并按需执行。"""
    _configure_console()
    args = _parse_args()
    result = build_projection(
        database_url=args.database_url,
        tenant_id=args.tenant_id,
        snapshot_id=args.snapshot_id,
        branch_id=args.branch_id,
    )
    statements = render_projection(result)
    output_path = Path(args.output)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text("\n".join(statements) + "\n", encoding="utf-8")

    _print_summary(result, output_path)
    if args.execute:
        return execute_statements(statements)
    print("未执行 NebulaGraph 写入；如需执行请追加 --execute。")
    return 0


def build_projection(database_url: str, tenant_id: str, snapshot_id: str, branch_id: str) -> ProjectionResult:
    """从 PostgreSQL 镜像读取 P0 对象并构造标准图谱投影。"""
    engine = create_engine(_to_sync_database_url(database_url), pool_pre_ping=True)
    session_factory = sessionmaker(engine, expire_on_commit=False)
    try:
        with session_factory() as session:
            mirror_objects = _load_aquilair_objects(session, tenant_id)
            risk_events = _load_risk_events(session, tenant_id)
            actions = _load_action_recommendations(session, tenant_id)
    finally:
        engine.dispose()

    context = _common_context(tenant_id, snapshot_id, branch_id)
    vertices: list[Vertex] = []
    edges: list[Edge] = []

    warehouses = _objects_by_standard_tag(mirror_objects, "Warehouse")
    categories = _objects_by_standard_tag(mirror_objects, "ProductCategory")
    skus = _objects_by_standard_tag(mirror_objects, "SKU")
    policies = _objects_by_standard_tag(mirror_objects, "ReplenishmentPolicy")
    onhand_objects = _objects_by_standard_tag(mirror_objects, "OnhandInventory")
    batch_lots = _objects_by_standard_tag(mirror_objects, "BatchLot")
    sku_costs = _objects_by_standard_tag(mirror_objects, "SKUCost")
    cost_finance_objects = _objects_by_standard_tag(mirror_objects, "CostFinance")
    inventory_txns = _objects_by_standard_tag(mirror_objects, "InventoryTransaction")
    store_sales = _objects_by_standard_tag(mirror_objects, "StoreSales")
    store_demands = _objects_by_standard_tag(mirror_objects, "StoreDemandSignal")
    forecasts = _objects_by_standard_tag(mirror_objects, "DemandForecast")
    purchase_orders = _objects_by_standard_tag(mirror_objects, "PurchaseOrder")
    transfer_objects = _objects_by_standard_tag(mirror_objects, "TransferInTransit")
    transfer_txns = _transfer_transactions(inventory_txns)
    amount_by_sku_wh = _inventory_amount_by_sku_warehouse(mirror_objects)
    unit_cost_by_sku = _unit_cost_by_sku(mirror_objects)

    org_vertex = _organization_vertex(tenant_id, context)
    vertices.append(org_vertex)
    region_vids: dict[str, str] = {}
    warehouse_vids: dict[str, str] = {}
    # 供 object_link 关系边解析使用：按 (原始 object_type, pk_biz) 业务键索引顶点。
    vertex_by_key: dict[tuple[str, str], Vertex] = {}

    for row in warehouses:
        payload = row.payload
        region_name = str(payload.get("region") or payload.get("region_code") or "UNKNOWN")
        region_id = _region_id(region_name)
        if region_id not in region_vids:
            region_vertex = _region_vertex(region_id, region_name, tenant_id, context)
            region_vids[region_id] = region_vertex.vid
            vertices.append(region_vertex)
            edges.append(
                Edge(
                    "ORG_HAS_REGION",
                    org_vertex.vid,
                    region_vertex.vid,
                    _edge_context(context, effective_date=None, status="ACTIVE"),
                )
            )

        warehouse_vertex = _warehouse_vertex(row, region_id, context)
        warehouse_id = str(warehouse_vertex.props["warehouse_id"])
        warehouse_vids[warehouse_id] = warehouse_vertex.vid
        vertices.append(warehouse_vertex)
        vertex_by_key[(row.object_type, row.pk_biz)] = warehouse_vertex
        edges.append(
            Edge(
                "REGION_HAS_WAREHOUSE",
                region_vids[region_id],
                warehouse_vertex.vid,
                _edge_context(context, effective_date=None, status="ACTIVE"),
            )
        )

    category_vids: dict[str, str] = {}
    for row in categories:
        vertex = _category_vertex(row, context)
        category_vids[str(vertex.props["category_id"])] = vertex.vid
        vertices.append(vertex)
        vertex_by_key[(row.object_type, row.pk_biz)] = vertex

    sku_vids: dict[str, str] = {}
    for row in skus:
        vertex = _sku_vertex(row, context)
        sku_id = str(vertex.props["sku_id"])
        sku_vids[sku_id] = vertex.vid
        vertices.append(vertex)
        vertex_by_key[(row.object_type, row.pk_biz)] = vertex

    policy_vid_by_scope: dict[tuple[str, str], str] = {}
    for row in policies:
        vertex = _policy_vertex(row, context)
        vertices.append(vertex)
        policy_vid_by_scope[(str(vertex.props.get("sku_id") or ""), str(vertex.props.get("warehouse_id") or ""))] = vertex.vid

    onhand_vid_by_sku_wh: dict[tuple[str, str], str] = {}
    for row in onhand_objects:
        vertex = _onhand_vertex(row, amount_by_sku_wh, context)
        sku_id = str(vertex.props.get("sku_id") or "")
        warehouse_id = str(vertex.props.get("warehouse_id") or "")
        if (sku_id, warehouse_id) in onhand_vid_by_sku_wh:
            continue
        vertices.append(vertex)
        onhand_vid_by_sku_wh[(sku_id, warehouse_id)] = vertex.vid
        vertex_by_key[(row.object_type, row.pk_biz)] = vertex
        policy_vid = policy_vid_by_scope.get((sku_id, warehouse_id)) or policy_vid_by_scope.get((sku_id, ""))
        if policy_vid:
            edges.append(
                Edge(
                    "INV_GOVERNED_BY_POLICY",
                    vertex.vid,
                    policy_vid,
                    _edge_context(context, policy_scope="SKU_WAREHOUSE" if (sku_id, warehouse_id) in policy_vid_by_scope else "SKU"),
                )
            )

    for row in batch_lots:
        vertex = _batch_lot_vertex(row, unit_cost_by_sku, context)
        vertices.append(vertex)
        vertex_by_key[(row.object_type, row.pk_biz)] = vertex

    for row in sku_costs:
        vertices.append(_sku_cost_vertex(row, context))

    for row in cost_finance_objects:
        vertices.append(_cost_finance_vertex(row, context))

    txn_vids: dict[str, Vertex] = {}
    for row in inventory_txns:
        vertex = _inventory_txn_vertex(row, context)
        txn_vids[str(vertex.props.get("inv_txn_id") or "")] = vertex
        vertices.append(vertex)
        sku_id = str(vertex.props.get("sku_id") or "")
        warehouse_id = str(vertex.props.get("warehouse_id") or "")
        onhand_vid = onhand_vid_by_sku_wh.get((sku_id, warehouse_id))
        if sku_id in sku_vids:
            edges.append(
                Edge(
                    "INVTXN_BELONGS_TO_SKU",
                    vertex.vid,
                    sku_vids[sku_id],
                    _edge_context(context, txn_qty=vertex.props.get("txn_qty"), txn_type=vertex.props.get("txn_type"), txn_date=vertex.props.get("txn_date")),
                )
            )
        if warehouse_id in warehouse_vids:
            edges.append(
                Edge(
                    "INVTXN_LOCATED_AT_WH",
                    vertex.vid,
                    warehouse_vids[warehouse_id],
                    _edge_context(context, txn_qty=vertex.props.get("txn_qty"), txn_type=vertex.props.get("txn_type"), txn_date=vertex.props.get("txn_date")),
                )
            )
        if onhand_vid:
            edges.append(
                Edge(
                    "INV_UPDATED_BY_TXN",
                    onhand_vid,
                    vertex.vid,
                    _edge_context(context, txn_type=vertex.props.get("txn_type"), txn_time=vertex.props.get("txn_date")),
                )
            )

    for row in store_sales:
        vertex = _store_sales_vertex(row, context)
        vertices.append(vertex)
        sku_id = str(vertex.props.get("sku_id") or "")
        if sku_id in sku_vids:
            edges.append(
                Edge(
                    "STORE_SALES_FOR_SKU",
                    vertex.vid,
                    sku_vids[sku_id],
                    _edge_context(context, sales_qty=vertex.props.get("sales_qty"), sales_date=vertex.props.get("sales_date")),
                )
            )

    for row in store_demands:
        vertex = _store_demand_signal_vertex(row, context)
        vertices.append(vertex)
        sku_id = str(vertex.props.get("sku_id") or "")
        if sku_id in sku_vids:
            edges.append(
                Edge(
                    "STORE_SIGNAL_FOR_SKU",
                    vertex.vid,
                    sku_vids[sku_id],
                    _edge_context(context, signal_value=vertex.props.get("signal_value"), confidence=vertex.props.get("confidence")),
                )
            )

    for row in forecasts:
        vertex = _forecast_vertex(row, context)
        vertices.append(vertex)
        sku_id = str(vertex.props.get("sku_id") or "")
        warehouse_id = str(vertex.props.get("warehouse_id") or "")
        if sku_id in sku_vids:
            edges.append(
                Edge(
                    "FORECAST_PREDICTS_SKU",
                    vertex.vid,
                    sku_vids[sku_id],
                    _edge_context(
                        context,
                        forecast_version=vertex.props.get("forecast_version"),
                        horizon_days=vertex.props.get("horizon_days"),
                    ),
                )
            )
        if warehouse_id in warehouse_vids:
            edges.append(
                Edge(
                    "FORECAST_SCOPED_TO_WH",
                    vertex.vid,
                    warehouse_vids[warehouse_id],
                    _edge_context(context, forecast_scope="WAREHOUSE", horizon_days=vertex.props.get("horizon_days")),
                )
            )
        onhand_vid = onhand_vid_by_sku_wh.get((sku_id, warehouse_id))
        if onhand_vid:
            edges.append(
                Edge(
                    "INV_PREDICTED_BY_FORECAST",
                    onhand_vid,
                    vertex.vid,
                    _edge_context(
                        context,
                        forecast_version=vertex.props.get("forecast_version"),
                        horizon_days=vertex.props.get("horizon_days"),
                    ),
                )
            )

    for row in purchase_orders:
        vertex = _purchase_order_vertex(row, context)
        vertices.append(vertex)
        vertex_by_key[(row.object_type, row.pk_biz)] = vertex
        sku_id = str(vertex.props.get("sku_id") or "")
        warehouse_id = str(vertex.props.get("warehouse_id") or "")
        if warehouse_id in warehouse_vids:
            edges.append(
                Edge(
                    "PO_SHIPS_TO_WAREHOUSE",
                    vertex.vid,
                    warehouse_vids[warehouse_id],
                    _edge_context(
                        context,
                        expected_arrival_date=vertex.props.get("expected_arrival_date"),
                        open_qty=vertex.props.get("open_qty"),
                    ),
                )
            )
        onhand_vid = onhand_vid_by_sku_wh.get((sku_id, warehouse_id))
        if onhand_vid:
            edges.append(
                Edge(
                    "INV_AFFECTED_BY_PO",
                    onhand_vid,
                    vertex.vid,
                    _edge_context(
                        context,
                        po_open_qty=vertex.props.get("open_qty"),
                        expected_arrival_date=vertex.props.get("expected_arrival_date"),
                    ),
                )
            )

    # CAT_HAS_SKU/INV_BELONGS_TO_SKU/INV_LOCATED_AT_WH/BATCH_BELONGS_TO_SKU/BATCH_LOCATED_AT_WH/
    # INV_CONSISTS_OF_BATCH/PO_BELONGS_TO_SKU 这 7 种边从 object_link 表读取，
    # 不再重复从外键推导（消除与 backfill_object_links.py 的重复逻辑）。
    object_link_repo = PostgresGraphRepository(database_url, tenant_id)
    try:
        for link in object_link_repo.object_links(link_types=OBJECT_LINK_EDGE_TYPES):
            from_vertex = vertex_by_key.get((link.from_object_type, link.from_pk_biz))
            to_vertex = vertex_by_key.get((link.to_object_type, link.to_pk_biz))
            if from_vertex is None or to_vertex is None:
                continue
            builder = _OBJECT_LINK_EDGE_PROPS[link.link_type]
            edges.append(Edge(link.link_type, from_vertex.vid, to_vertex.vid, builder(from_vertex, to_vertex, context)))
    finally:
        object_link_repo._engine.dispose()

    for row in transfer_objects:
        _append_transfer(vertices, edges, _transfer_vertex(row, context), sku_vids, warehouse_vids, context)
    for row in transfer_txns:
        _append_transfer(vertices, edges, _transfer_from_transaction(row, context), sku_vids, warehouse_vids, context)

    risk_vids: dict[str, str] = {}
    for event in risk_events:
        vertex = _risk_vertex(event, context)
        risk_id = str(vertex.props["evt_id"])
        risk_vids[risk_id] = vertex.vid
        vertices.append(vertex)
        edges.extend(_risk_scope_edges(vertex, event, category_vids, sku_vids, warehouse_vids, context))

    for action in actions:
        vertex = _action_vertex(action, context)
        vertices.append(vertex)
        if action.event_id and str(action.event_id) in risk_vids:
            edges.append(
                Edge(
                    "RISK_RECOMMENDS_ACTION",
                    risk_vids[str(action.event_id)],
                    vertex.vid,
                    _edge_context(context, recommendation_level=vertex.props.get("recommendation_level")),
                )
            )

    return ProjectionResult(vertices=_dedupe_vertices(vertices), edges=_dedupe_edges(edges))


def render_projection(result: ProjectionResult) -> list[str]:
    """将 Vertex/Edge 投影结果渲染为可执行 nGQL。"""
    statements = [f"USE {GRAPH_SPACE};"]
    for vertex in result.vertices:
        fields = list(vertex.props)
        values = [_ngql_value(vertex.props[field]) for field in fields]
        statements.append(
            f"INSERT VERTEX {vertex.tag}({', '.join(fields)}) "
            f"VALUES {_ngql_string(vertex.vid)}:({', '.join(values)});"
        )
    for edge in result.edges:
        fields = list(edge.props)
        values = [_ngql_value(edge.props[field]) for field in fields]
        statements.append(
            f"INSERT EDGE {edge.edge_type}({', '.join(fields)}) "
            f"VALUES {_ngql_string(edge.src_vid)}->{_ngql_string(edge.dst_vid)}:({', '.join(values)});"
        )
    return statements


def execute_statements(statements: list[str]) -> int:
    """通过 Nebula console 执行投影语句。"""
    success_count = 0
    fail_count = 0
    for index, statement in enumerate(statements, start=1):
        if statement == f"USE {GRAPH_SPACE};":
            continue
        result = _run_nebula(f"USE {GRAPH_SPACE}; {statement}")
        stdout = result.stdout or ""
        stderr = result.stderr or ""
        if result.returncode != 0 or "ERROR" in stdout or "ERROR" in stderr:
            fail_count += 1
            print(f"✗ 投影语句 {index}: 执行失败")
            print((stdout or stderr)[:500])
        else:
            success_count += 1
    print(f"投影执行结果: {success_count} 成功, {fail_count} 失败")
    return 0 if fail_count == 0 else 1


def _load_aquilair_objects(session: Session, tenant_id: str) -> list[AquilairObject]:
    stmt = (
        select(AquilairObject)
        .where(AquilairObject.tenant_id == tenant_id)
        .where(AquilairObject.branch_id.is_(None))
        .order_by(AquilairObject.object_type, AquilairObject.pk_biz)
    )
    return list(session.scalars(stmt).all())


def _load_risk_events(session: Session, tenant_id: str) -> list[RiskEvent]:
    stmt = select(RiskEvent).where(RiskEvent.tenant_id == tenant_id).order_by(RiskEvent.opened_at)
    return list(session.scalars(stmt).all())


def _load_action_recommendations(session: Session, tenant_id: str) -> list[ActionRecommendation]:
    stmt = (
        select(ActionRecommendation)
        .where(ActionRecommendation.tenant_id == tenant_id)
        .order_by(ActionRecommendation.created_at)
    )
    return list(session.scalars(stmt).all())


def _objects_by_standard_tag(rows: list[AquilairObject], standard_tag: str) -> list[AquilairObject]:
    """按标准 Tag 过滤对象；历史 object_type 只作为 alias 输入。"""
    return [row for row in rows if standardize_ontology_tag(row.object_type) == standard_tag]


def _organization_vertex(tenant_id: str, context: dict[str, Any]) -> Vertex:
    props = {
        "organization_id": DEFAULT_ORG_ID,
        "organization_code": DEFAULT_ORG_ID,
        "organization_name": DEFAULT_ORG_NAME,
        "organization_type": "COMPANY",
        "status": "ACTIVE",
        **context,
    }
    return Vertex("Organization", _vid(tenant_id, "Organization", DEFAULT_ORG_ID), props)


def _region_vertex(region_id: str, region_name: str, tenant_id: str, context: dict[str, Any]) -> Vertex:
    props = {
        "region_id": region_id,
        "region_code": region_id,
        "region_name": region_name,
        "parent_region_id": "",
        "status": "ACTIVE",
        **context,
    }
    return Vertex("Region", _vid(tenant_id, "Region", region_id), props)


def _warehouse_vertex(row: AquilairObject, region_id: str, context: dict[str, Any]) -> Vertex:
    payload = _payload(row)
    warehouse_id = str(payload.get("warehouse_id") or payload.get("warehouse_code") or row.pk_biz)
    props = {
        "warehouse_id": warehouse_id,
        "warehouse_code": str(payload.get("warehouse_code") or warehouse_id),
        "warehouse_name": str(payload.get("name") or payload.get("warehouse_name") or row.pk_biz),
        "region_code": region_id,
        "warehouse_type": str(payload.get("warehouse_type") or "WAREHOUSE"),
        "temperature_zone": str(payload.get("temperature_zone") or ""),
        "capacity": _float(payload.get("capacity")),
        "status": str(payload.get("status") or "ACTIVE"),
        **context,
    }
    return Vertex("Warehouse", _vid(str(context["tenant_id"]), "Warehouse", warehouse_id), props)


def _category_vertex(row: AquilairObject, context: dict[str, Any]) -> Vertex:
    payload = _payload(row)
    category_id = str(payload.get("category_id") or row.pk_biz)
    props = {
        "category_id": category_id,
        "category_code": str(payload.get("category_code") or category_id),
        "category_name": str(payload.get("category_name") or payload.get("name") or row.pk_biz),
        "parent_category_id": str(payload.get("parent_category_id") or ""),
        "category_level": _int(payload.get("category_level")),
        "category_path": str(payload.get("category_path") or category_id),
        "role": str(payload.get("role") or "Normal"),
        "role_coeff": _float(payload.get("role_coeff"), 1.0),
        "target_turnover_days": _float(payload.get("target_turnover_days")),
        "max_inventory_multiplier": _float(payload.get("max_inventory_multiplier"), 1.0),
        "status": str(payload.get("status") or "ACTIVE"),
        **context,
    }
    return Vertex("ProductCategory", _vid(str(context["tenant_id"]), "ProductCategory", category_id), props)


def _sku_vertex(row: AquilairObject, context: dict[str, Any]) -> Vertex:
    payload = _payload(row)
    sku_id = str(payload.get("sku_id") or payload.get("sku_code") or row.pk_biz)
    unit_cost = _float(payload.get("unit_cost"))
    props = {
        "sku_id": sku_id,
        "sku_code": str(payload.get("sku_code") or sku_id),
        "sku_name": str(payload.get("name") or payload.get("sku_name") or row.pk_biz),
        "sku_spec": str(payload.get("sku_spec") or ""),
        "category_id": str(payload.get("category_id") or payload.get("category") or ""),
        "unit": str(payload.get("unit") or "EA"),
        "unit_cost": unit_cost,
        "unit_price": _float(payload.get("unit_price"), unit_cost),
        "abc_class": str(payload.get("abc_class") or "C"),
        "lifecycle_status": str(payload.get("lifecycle_status") or payload.get("lifecycle") or "Maturity"),
        "shelf_life_days": _int(payload.get("shelf_life_days")),
        "is_core": bool(payload.get("is_core", False)),
        "status": str(payload.get("status") or "ACTIVE"),
        **context,
    }
    return Vertex("SKU", _vid(str(context["tenant_id"]), "SKU", sku_id), props)


def _policy_vertex(row: AquilairObject, context: dict[str, Any]) -> Vertex:
    payload = _payload(row)
    policy_id = str(payload.get("policy_id") or payload.get("param_id") or row.pk_biz)
    min_order_qty = _float(payload.get("min_order_qty"))
    max_order_qty = _float(payload.get("max_order_qty"))
    props = {
        "policy_id": policy_id,
        "sku_id": str(payload.get("sku_id") or ""),
        "warehouse_id": str(payload.get("warehouse_id") or ""),
        "safety_stock": _float(payload.get("safety_stock") or payload.get("safety_stock_days")),
        "max_stock": max_order_qty,
        "rop": min_order_qty,
        "target_stock": max_order_qty,
        "moq": min_order_qty,
        "lead_time_days": _int(payload.get("lead_time_days")),
        "order_cycle_days": _int(payload.get("order_cycle_days") or payload.get("order_interval_days") or payload.get("replenish_cycle_days")),
        "effective_date": _datetime(payload.get("effective_date")),
        "expiry_date": _datetime(payload.get("expiry_date")),
        "status": str(payload.get("status") or "ACTIVE"),
        **context,
    }
    return Vertex("ReplenishmentPolicy", _vid(str(context["tenant_id"]), "ReplenishmentPolicy", policy_id), props)


def _onhand_vertex(
    row: AquilairObject,
    amount_by_sku_wh: dict[tuple[str, str], float],
    context: dict[str, Any],
) -> Vertex:
    payload = _payload(row)
    sku_id = str(payload.get("sku_id") or row.pk_biz.split("@")[0])
    warehouse_id = str(payload.get("warehouse_id") or row.pk_biz.split("@")[-1])
    onhand_id = str(payload.get("onhand_id") or payload.get("inventory_id") or payload.get("inv_id") or f"{sku_id}@{warehouse_id}")
    qty = _float(payload.get("onhand_qty") or payload.get("qty"))
    available_qty = _float(payload.get("available_qty"), qty)
    inventory_amount = _float(
        payload.get("inventory_amount") or payload.get("total_value") or payload.get("amount"),
        amount_by_sku_wh.get((sku_id, warehouse_id), 0.0),
    )
    props = {
        "onhand_id": onhand_id,
        "sku_id": sku_id,
        "warehouse_id": warehouse_id,
        "onhand_qty": qty,
        "available_qty": available_qty,
        "frozen_qty": _float(payload.get("frozen_qty")),
        "near_expiry_qty": _float(payload.get("near_expiry_qty")),
        "daily_sales_qty": _float(payload.get("daily_sales_qty") or payload.get("daily_avg_qty")),
        "in_transit_in_qty": _float(payload.get("in_transit_in_qty") or payload.get("in_transit_po_qty")),
        "in_transit_out_qty": _float(payload.get("in_transit_out_qty")),
        "dii_days": _float(payload.get("dii_days")),
        "inventory_amount": inventory_amount,
        "inventory_type": str(payload.get("inventory_type") or "ONHAND"),
        "snapshot_time": _fact_time(
            payload,
            context,
            "snapshot_time",
            "snapshot_date",
            "last_updated",
            "updated_at",
        ),
        **context,
    }
    return Vertex("OnhandInventory", _vid(str(context["tenant_id"]), "OnhandInventory", onhand_id), props)


def _batch_lot_vertex(row: AquilairObject, unit_cost_by_sku: dict[str, float], context: dict[str, Any]) -> Vertex:
    payload = _payload(row)
    lot_id = str(payload.get("lot_id") or payload.get("batch_id") or row.pk_biz)
    sku_id = str(payload.get("sku_id") or "")
    warehouse_id = str(payload.get("warehouse_id") or "")
    lot_qty = _float(payload.get("lot_qty") or payload.get("qty"))
    props = {
        "lot_id": lot_id,
        "sku_id": sku_id,
        "warehouse_id": warehouse_id,
        "batch_no": str(payload.get("batch_no") or lot_id),
        "production_date": _datetime(payload.get("production_date")),
        "expiry_date": _datetime(payload.get("expiry_date")),
        "remaining_days": _int(payload.get("remaining_days")),
        "lot_qty": lot_qty,
        "available_qty": _float(payload.get("available_qty"), lot_qty),
        "locked_qty": _float(payload.get("locked_qty")),
        "lot_amount": _float(payload.get("lot_amount"), lot_qty * unit_cost_by_sku.get(sku_id, 0.0)),
        "fefo_priority": _int(payload.get("fefo_priority") or payload.get("fefo_rank")),
        "is_transferable": bool(payload.get("is_transferable", True)),
        "is_sellable": bool(payload.get("is_sellable", True)),
        "snapshot_time": _datetime(payload.get("snapshot_time")),
        **context,
    }
    return Vertex("BatchLot", _vid(str(context["tenant_id"]), "BatchLot", lot_id), props)


def _sku_cost_vertex(row: AquilairObject, context: dict[str, Any]) -> Vertex:
    payload = _payload(row)
    cost_id = str(payload.get("cost_id") or payload.get("price_id") or row.pk_biz)
    unit_price = _float(payload.get("unit_price") or payload.get("last_purchase_price"))
    props = {
        "cost_id": cost_id,
        "sku_id": str(payload.get("sku_id") or ""),
        "org_code": str(payload.get("org_code") or DEFAULT_ORG_ID),
        "standard_cost": _float(payload.get("standard_cost"), unit_price),
        "moving_avg_cost": _float(payload.get("moving_avg_cost"), unit_price),
        "last_purchase_price": unit_price,
        "currency": str(payload.get("currency") or "CNY"),
        "effective_date": _datetime(payload.get("effective_date") or payload.get("effective_from") or payload.get("valid_from")),
        "expiry_date": _datetime(payload.get("expiry_date") or payload.get("effective_to") or payload.get("valid_to")),
        "status": str(payload.get("status") or "ACTIVE"),
        **context,
    }
    return Vertex("SKUCost", _vid(str(context["tenant_id"]), "SKUCost", cost_id), props)


def _cost_finance_vertex(row: AquilairObject, context: dict[str, Any]) -> Vertex:
    payload = _payload(row)
    cost_finance_id = str(
        payload.get("cost_finance_id")
        or payload.get("amount_id")
        or payload.get("budget_id")
        or payload.get("occupancy_id")
        or row.pk_biz
    )
    budget_amount = _float(payload.get("budget_amount"))
    actual_amount = _float(payload.get("actual_amount") or payload.get("used_amount"))
    inventory_amount = _float(payload.get("inventory_amount") or payload.get("amount"), actual_amount)
    capital_occupied = _float(payload.get("capital_occupied"), _float(payload.get("amount")) if "occupancy_id" in payload else 0.0)
    snapshot_time = _datetime(
        payload.get("snapshot_time")
        or payload.get("snapshot_date")
        or payload.get("calculation_date")
        or payload.get("period_start")
        or payload.get("start_date")
    )
    props = {
        "cost_finance_id": cost_finance_id,
        "sku_id": str(payload.get("sku_id") or ""),
        "warehouse_id": str(payload.get("warehouse_id") or ""),
        "category_id": str(payload.get("category_id") or ""),
        "inventory_amount": inventory_amount,
        "capital_occupied": capital_occupied,
        "budget_amount": budget_amount,
        "budget_execution_rate": actual_amount / budget_amount if budget_amount else 0.0,
        "period": str(payload.get("period") or (snapshot_time.date().isoformat() if snapshot_time else "")),
        "snapshot_time": snapshot_time,
        **context,
    }
    return Vertex("CostFinance", _vid(str(context["tenant_id"]), "CostFinance", cost_finance_id), props)


def _inventory_txn_vertex(row: AquilairObject, context: dict[str, Any]) -> Vertex:
    payload = _payload(row)
    inv_txn_id = str(payload.get("inv_txn_id") or payload.get("transaction_id") or row.pk_biz)
    props = {
        "inv_txn_id": inv_txn_id,
        "sku_id": str(payload.get("sku_id") or ""),
        "warehouse_id": str(payload.get("warehouse_id") or ""),
        "lot_id": str(payload.get("lot_id") or payload.get("batch_id") or ""),
        "txn_type": str(payload.get("txn_type") or payload.get("transaction_type") or payload.get("trans_type") or ""),
        "txn_qty": _float(payload.get("txn_qty") or payload.get("qty")),
        "txn_amount": _float(payload.get("txn_amount") or payload.get("amount")),
        "txn_date": _datetime(payload.get("txn_date") or payload.get("transaction_date") or payload.get("trans_date")),
        "ref_doc_no": str(payload.get("ref_doc_no") or payload.get("reference_doc") or payload.get("source_doc_id") or ""),
        "ref_doc_type": str(payload.get("ref_doc_type") or ""),
        "fefo_flag": bool(payload.get("fefo_flag", False)),
        **context,
    }
    return Vertex("InventoryTransaction", _vid(str(context["tenant_id"]), "InventoryTransaction", inv_txn_id), props)


def _store_sales_vertex(row: AquilairObject, context: dict[str, Any]) -> Vertex:
    payload = _payload(row)
    store_sales_id = str(payload.get("store_sales_id") or payload.get("signal_id") or row.pk_biz)
    sales_qty = _float(payload.get("sales_qty") or payload.get("quantity"))
    props = {
        "store_sales_id": store_sales_id,
        "store_id": str(payload.get("store_id") or ""),
        "sku_id": str(payload.get("sku_id") or ""),
        "sales_qty": sales_qty,
        "sales_amount": _float(payload.get("sales_amount") or payload.get("amount")),
        "daily_avg_qty": _float(payload.get("daily_avg_qty"), sales_qty),
        "sales_date": _datetime(payload.get("sales_date") or payload.get("date")),
        **context,
    }
    return Vertex("StoreSales", _vid(str(context["tenant_id"]), "StoreSales", store_sales_id), props)


def _store_demand_signal_vertex(row: AquilairObject, context: dict[str, Any]) -> Vertex:
    payload = _payload(row)
    signal_id = str(payload.get("signal_id") or payload.get("demand_id") or row.pk_biz)
    demand_qty = _float(payload.get("demand_qty") or payload.get("quantity"))
    props = {
        "signal_id": signal_id,
        "store_id": str(payload.get("store_id") or ""),
        "sku_id": str(payload.get("sku_id") or ""),
        "demand_qty": demand_qty,
        "signal_value": _float(payload.get("signal_value"), demand_qty),
        "signal_type": str(payload.get("signal_type") or payload.get("status") or "DEMAND"),
        "signal_time": _datetime(payload.get("signal_time") or payload.get("date")),
        "confidence": _float(payload.get("confidence"), 1.0),
        "source_system": str(payload.get("source_system") or "StoreDemand"),
        **context,
    }
    return Vertex("StoreDemandSignal", _vid(str(context["tenant_id"]), "StoreDemandSignal", signal_id), props)


def _forecast_vertex(row: AquilairObject, context: dict[str, Any]) -> Vertex:
    payload = _payload(row)
    forecast_id = str(payload.get("forecast_id") or payload.get("fcst_id") or row.pk_biz)
    forecast_date = _datetime(payload.get("forecast_date"))
    horizon_days = _int(payload.get("horizon_days") or payload.get("period_days"), 7)
    props = {
        "forecast_id": forecast_id,
        "sku_id": str(payload.get("sku_id") or ""),
        "warehouse_id": str(payload.get("warehouse_id") or ""),
        "forecast_qty": _float(payload.get("forecast_qty")),
        "forecast_date": forecast_date,
        "horizon_days": horizon_days,
        "forecast_version": str(payload.get("forecast_version") or context["snapshot_id"]),
        "method": str(payload.get("method") or "unknown"),
        "confidence": _float(payload.get("confidence") or payload.get("confidence_level"), 0.0),
        "snapshot_time": forecast_date,
        **context,
    }
    return Vertex("DemandForecast", _vid(str(context["tenant_id"]), "DemandForecast", forecast_id), props)


def _purchase_order_vertex(row: AquilairObject, context: dict[str, Any]) -> Vertex:
    payload = _payload(row)
    po_id = str(payload.get("po_id") or payload.get("order_id") or row.pk_biz)
    quantity = _float(payload.get("po_qty") or payload.get("quantity"))
    status = str(payload.get("po_status") or payload.get("status") or "PENDING")
    expected_arrival_date = _datetime(
        payload.get("expected_arrival_date") or payload.get("expected_delivery_date") or payload.get("delivery_date")
    )
    props = {
        "po_id": po_id,
        "po_no": str(payload.get("po_no") or po_id),
        "po_item_no": str(payload.get("po_item_no") or ""),
        "sku_id": str(payload.get("sku_id") or ""),
        "supplier_id": str(payload.get("supplier_id") or ""),
        "warehouse_id": str(payload.get("warehouse_id") or ""),
        "po_qty": quantity,
        "open_qty": _float(payload.get("open_qty"), quantity if status.upper() != "DELIVERED" else 0.0),
        "unit_price": _float(payload.get("unit_price")),
        "expected_arrival_date": expected_arrival_date,
        "po_status": status,
        "effective_date": _datetime(payload.get("created_at") or payload.get("create_date")),
        **context,
    }
    return Vertex("PurchaseOrder", _vid(str(context["tenant_id"]), "PurchaseOrder", po_id), props)


def _transfer_vertex(row: AquilairObject, context: dict[str, Any]) -> Vertex:
    payload = _payload(row)
    transfer_id = str(payload.get("transfer_id") or payload.get("transfer_no") or row.pk_biz)
    props = {
        "transfer_id": transfer_id,
        "transfer_no": str(payload.get("transfer_no") or transfer_id),
        "sku_id": str(payload.get("sku_id") or ""),
        "from_warehouse_id": str(payload.get("from_warehouse_id") or payload.get("out_warehouse_id") or ""),
        "to_warehouse_id": str(payload.get("to_warehouse_id") or payload.get("in_warehouse_id") or payload.get("warehouse_id") or ""),
        "transfer_qty": _float(payload.get("transfer_qty") or payload.get("qty")),
        "in_transit_qty": _float(payload.get("in_transit_qty") or payload.get("qty")),
        "depart_date": _datetime(payload.get("depart_date")),
        "eta_date": _datetime(payload.get("eta_date") or payload.get("expected_arrival_date")),
        "transfer_status": str(payload.get("transfer_status") or payload.get("status") or "IN_TRANSIT"),
        "transfer_cost": _float(payload.get("transfer_cost")),
        "effective_date": _datetime(payload.get("effective_date")),
        **context,
    }
    return Vertex("TransferInTransit", _vid(str(context["tenant_id"]), "TransferInTransit", transfer_id), props)


def _transfer_from_transaction(row: AquilairObject, context: dict[str, Any]) -> Vertex:
    payload = _payload(row)
    transfer_id = str(payload.get("reference_doc") or payload.get("source_doc_id") or payload.get("ref_doc_no") or row.pk_biz)
    txn_type = str(payload.get("transaction_type") or payload.get("trans_type") or "")
    warehouse_id = str(payload.get("warehouse_id") or "")
    from_warehouse_id = warehouse_id if "OUT" in txn_type.upper() else ""
    to_warehouse_id = warehouse_id if "IN" in txn_type.upper() else ""
    props = {
        "transfer_id": transfer_id,
        "transfer_no": transfer_id,
        "sku_id": str(payload.get("sku_id") or ""),
        "from_warehouse_id": from_warehouse_id,
        "to_warehouse_id": to_warehouse_id,
        "transfer_qty": abs(_float(payload.get("qty") or payload.get("txn_qty"))),
        "in_transit_qty": abs(_float(payload.get("qty") or payload.get("txn_qty"))),
        "depart_date": _datetime(payload.get("transaction_date") or payload.get("trans_date")),
        "eta_date": _datetime(payload.get("eta_date")),
        "transfer_status": "IN_TRANSIT",
        "transfer_cost": 0.0,
        "effective_date": _datetime(payload.get("transaction_date") or payload.get("trans_date")),
        **context,
    }
    return Vertex("TransferInTransit", _vid(str(context["tenant_id"]), "TransferInTransit", transfer_id), props)


def _risk_vertex(event: RiskEvent, context: dict[str, Any]) -> Vertex:
    refs = _object_refs(event.object_refs)
    props = {
        "evt_id": str(event.event_id),
        "risk_type": event.event_type,
        "risk_level": event.severity,
        "scope_type": str(event.event_metadata.get("scope_type") or _first_ref_type(refs) or ""),
        "sku_id": _first_ref_id(refs, {"SKU", "Sku"}),
        "warehouse_id": _first_ref_id(refs, {"Warehouse"}),
        "category_id": _first_ref_id(refs, {"ProductCategory", "Category"}),
        "evidence_json": json.dumps({"reason_card": event.reason_card, "metadata": event.event_metadata}, ensure_ascii=False),
        "status": event.status,
        "agent_name": str(event.created_by or ""),
        "run_id": str(event.event_metadata.get("run_id") or ""),
        "created_at": event.opened_at,
        **context,
        "updated_at": event.updated_at,
    }
    return Vertex("RiskEvent", _vid(str(context["tenant_id"]), "RiskEvent", str(event.event_id)), props)


def _action_vertex(action: ActionRecommendation, context: dict[str, Any]) -> Vertex:
    target_refs = _object_refs(action.target_objects)
    expected_benefit = action.expected_benefit or {}
    props = {
        "action_id": str(action.action_id),
        "action_type": action.action_type,
        "sku_id": _first_ref_id(target_refs, {"SKU", "Sku"}) or str(action.action_params.get("sku_id") or ""),
        "warehouse_id": _first_ref_id(target_refs, {"Warehouse"}) or str(action.action_params.get("warehouse_id") or ""),
        "target_qty": _float(action.action_params.get("target_qty") or action.action_params.get("quantity")),
        "expected_benefit": _float(expected_benefit.get("net_benefit") or expected_benefit.get("amount") or expected_benefit.get("value")),
        "recommendation_level": _recommendation_level(action.priority),
        "status": action.status,
        "created_at": action.created_at,
        **context,
        "branch_id": str(action.branch_id) if action.branch_id else str(context["branch_id"]),
        "updated_at": action.updated_at,
    }
    return Vertex("ActionRecommendation", _vid(str(context["tenant_id"]), "ActionRecommendation", str(action.action_id)), props)


def _append_transfer(
    vertices: list[Vertex],
    edges: list[Edge],
    vertex: Vertex,
    sku_vids: dict[str, str],
    warehouse_vids: dict[str, str],
    context: dict[str, Any],
) -> None:
    vertices.append(vertex)
    sku_id = str(vertex.props.get("sku_id") or "")
    from_warehouse_id = str(vertex.props.get("from_warehouse_id") or "")
    to_warehouse_id = str(vertex.props.get("to_warehouse_id") or "")
    if sku_id in sku_vids:
        edges.append(
            Edge(
                "TRANSFER_INTRANSIT_FOR_SKU",
                vertex.vid,
                sku_vids[sku_id],
                _edge_context(context, transfer_qty=vertex.props.get("transfer_qty"), eta_date=vertex.props.get("eta_date")),
            )
        )
    if from_warehouse_id in warehouse_vids:
        edges.append(
            Edge(
                "TRANSFER_FROM_WH",
                vertex.vid,
                warehouse_vids[from_warehouse_id],
                _edge_context(context, transfer_out_qty=vertex.props.get("transfer_qty"), depart_date=vertex.props.get("depart_date")),
            )
        )
    if to_warehouse_id in warehouse_vids:
        edges.append(
            Edge(
                "TRANSFER_TO_WH",
                vertex.vid,
                warehouse_vids[to_warehouse_id],
                _edge_context(context, transfer_in_qty=vertex.props.get("transfer_qty"), eta_date=vertex.props.get("eta_date")),
            )
        )


def _risk_scope_edges(
    vertex: Vertex,
    event: RiskEvent,
    category_vids: dict[str, str],
    sku_vids: dict[str, str],
    warehouse_vids: dict[str, str],
    context: dict[str, Any],
) -> list[Edge]:
    refs = _object_refs(event.object_refs)
    edges: list[Edge] = []
    edge_props = _edge_context(context, scope_type=vertex.props.get("scope_type"), risk_level=vertex.props.get("risk_level"))
    for ref in refs:
        ref_type = standardize_ontology_tag(str(ref.get("object_type") or ref.get("type") or ""))
        ref_id = str(ref.get("object_id") or ref.get("id") or ref.get("pk_biz") or "")
        if ref_type in {"ProductCategory", "Category"} and ref_id in category_vids:
            edges.append(Edge("RISK_OCCURS_ON_CATEGORY", vertex.vid, category_vids[ref_id], edge_props))
        elif ref_type in {"SKU", "Sku"} and ref_id in sku_vids:
            edges.append(Edge("RISK_OCCURS_ON_SKU", vertex.vid, sku_vids[ref_id], edge_props))
        elif ref_type == "Warehouse" and ref_id in warehouse_vids:
            edges.append(Edge("RISK_OCCURS_ON_WAREHOUSE", vertex.vid, warehouse_vids[ref_id], edge_props))
    return edges


def _transfer_transactions(rows: list[AquilairObject]) -> list[AquilairObject]:
    return [
        row
        for row in rows
        if "TRANSFER" in str(_payload(row).get("transaction_type") or _payload(row).get("trans_type") or "").upper()
    ]


def _inventory_amount_by_sku_warehouse(rows: list[AquilairObject]) -> dict[tuple[str, str], float]:
    amounts: dict[tuple[str, str], float] = {}
    for row in rows:
        payload = _payload(row)
        if standardize_ontology_tag(row.object_type) != "CostFinance":
            continue
        sku_id = str(payload.get("sku_id") or "")
        warehouse_id = str(payload.get("warehouse_id") or "")
        if not sku_id or not warehouse_id:
            continue
        amount = _float(payload.get("inventory_amount") or payload.get("amount") or payload.get("actual_amount") or payload.get("used_amount"))
        if amount:
            amounts[(sku_id, warehouse_id)] = amount
    return amounts


def _unit_cost_by_sku(rows: list[AquilairObject]) -> dict[str, float]:
    costs: dict[str, float] = {}
    for row in rows:
        payload = _payload(row)
        if standardize_ontology_tag(row.object_type) == "SKU":
            sku_id = str(payload.get("sku_id") or payload.get("sku_code") or row.pk_biz)
            costs[sku_id] = _float(payload.get("unit_cost"))
        elif standardize_ontology_tag(row.object_type) == "SKUCost":
            sku_id = str(payload.get("sku_id") or "")
            if sku_id:
                costs[sku_id] = _float(payload.get("unit_price") or payload.get("last_purchase_price"), costs.get(sku_id, 0.0))
    return costs


def _common_context(tenant_id: str, snapshot_id: str, branch_id: str) -> dict[str, Any]:
    return {
        "tenant_id": tenant_id,
        "snapshot_id": snapshot_id,
        "branch_id": branch_id,
        "updated_at": datetime.now(UTC),
    }


def _edge_context(context: dict[str, Any], **props: Any) -> dict[str, Any]:
    merged = dict(props)
    merged.update(
        {
            "tenant_id": context["tenant_id"],
            "snapshot_id": context["snapshot_id"],
            "branch_id": context["branch_id"],
            "updated_at": context["updated_at"],
        }
    )
    return merged


def _payload(row: AquilairObject) -> dict[str, Any]:
    payload = dict(row.payload or {})
    payload.setdefault("pk_biz", row.pk_biz)
    return payload


def _object_refs(value: Any) -> list[dict[str, Any]]:
    if not isinstance(value, list):
        return []
    return [item for item in value if isinstance(item, dict)]


def _first_ref_type(refs: list[dict[str, Any]]) -> str:
    if not refs:
        return ""
    return standardize_ontology_tag(str(refs[0].get("object_type") or refs[0].get("type") or ""))


def _first_ref_id(refs: list[dict[str, Any]], allowed_types: set[str]) -> str:
    for ref in refs:
        if standardize_ontology_tag(str(ref.get("object_type") or ref.get("type") or "")) in allowed_types:
            return str(ref.get("object_id") or ref.get("id") or ref.get("pk_biz") or "")
    return ""


def _recommendation_level(priority: int) -> str:
    if priority >= 80:
        return "HIGH"
    if priority >= 40:
        return "MEDIUM"
    return "LOW"


def _dedupe_vertices(vertices: list[Vertex]) -> list[Vertex]:
    deduped: dict[tuple[str, str], Vertex] = {}
    for vertex in vertices:
        deduped[(vertex.tag, vertex.vid)] = vertex
    return list(deduped.values())


def _dedupe_edges(edges: list[Edge]) -> list[Edge]:
    deduped: dict[tuple[str, str, str], Edge] = {}
    for edge in edges:
        deduped[(edge.edge_type, edge.src_vid, edge.dst_vid)] = edge
    return list(deduped.values())


def _vid(tenant_id: str, tag: str, natural_key: str) -> str:
    return f"{tenant_id}:{tag}:{natural_key}"


def _region_id(region_name: str) -> str:
    normalized = region_name.strip() or "UNKNOWN"
    return "REGION_" + normalized.replace(" ", "_").replace("-", "_")


def _float(value: Any, default: float = 0.0) -> float:
    if value in {None, ""}:
        return default
    return float(value)


def _int(value: Any, default: int = 0) -> int:
    if value in {None, ""}:
        return default
    return int(value)


def _datetime(value: Any) -> datetime | None:
    if value in {None, ""}:
        return None
    if isinstance(value, datetime):
        return value
    if isinstance(value, str):
        return datetime.fromisoformat(value)
    raise TypeError(f"Unsupported datetime value: {value!r}")


def _fact_time(payload: dict[str, Any], context: dict[str, Any], *field_names: str) -> datetime | None:
    """事实类 Tag 的时间口径：优先源字段，其次从快照 ID 派生业务日期。"""
    for field_name in field_names:
        value = payload.get(field_name)
        if value not in {None, ""}:
            return _datetime(value)
    return _snapshot_time_from_id(str(context.get("snapshot_id") or ""))


def _snapshot_time_from_id(snapshot_id: str) -> datetime | None:
    """从 `SNAP-YYYYMMDD-*` 形式的快照 ID 派生快照日期。"""
    match = re.search(r"(\d{8})", snapshot_id)
    if not match:
        return None
    raw = match.group(1)
    return datetime(int(raw[:4]), int(raw[4:6]), int(raw[6:8]), tzinfo=UTC)


def _ngql_value(value: Any) -> str:
    if value is None:
        return "NULL"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int | float):
        return str(value)
    if isinstance(value, datetime):
        return f'datetime("{value.replace(tzinfo=None).isoformat(timespec="seconds")}")'
    return _ngql_string(str(value))


def _ngql_string(value: str) -> str:
    return json.dumps(value, ensure_ascii=False)


def _to_sync_database_url(database_url: str) -> str | URL:
    if database_url.startswith("postgresql+asyncpg://"):
        return database_url.replace("postgresql+asyncpg://", "postgresql+psycopg2://", 1)
    if database_url.startswith("postgres://"):
        return database_url.replace("postgres://", "postgresql+psycopg2://", 1)
    if database_url.startswith("postgresql://"):
        return database_url.replace("postgresql://", "postgresql+psycopg2://", 1)
    return database_url


def _run_nebula(statement: str) -> subprocess.CompletedProcess[str]:
    cmd = [
        "docker",
        "exec",
        "-i",
        "xhawk-nebula-console",
        "nebula-console",
        "-addr",
        "nebula-graphd",
        "-port",
        "9669",
        "-u",
        "root",
        "-p",
        "nebula",
        "-e",
        statement,
    ]
    return subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30)


def _print_summary(result: ProjectionResult, output_path: Path) -> None:
    vertex_counts = Counter(vertex.tag for vertex in result.vertices)
    edge_counts = Counter(edge.edge_type for edge in result.edges)
    print(f"生成投影文件: {output_path}")
    print(f"Vertex: {len(result.vertices)}")
    for tag, count in sorted(vertex_counts.items()):
        print(f"  {tag}: {count}")
    print(f"Edge: {len(result.edges)}")
    for edge_type, count in sorted(edge_counts.items()):
        print(f"  {edge_type}: {count}")


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Project PostgreSQL ontology mirror into NebulaGraph P0 schema.")
    parser.add_argument("--database-url", default=settings.database_url)
    parser.add_argument("--tenant-id", default=settings.tenant_id)
    parser.add_argument("--snapshot-id", default=settings.default_snapshot_id)
    parser.add_argument("--branch-id", default=DEFAULT_BRANCH_ID)
    parser.add_argument("--output", default="db/generated/nebula_p0_projection.ngql")
    parser.add_argument("--execute", action="store_true", help="执行生成的 nGQL；默认只生成文件。")
    return parser.parse_args()


def _configure_console() -> None:
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if callable(reconfigure):
            reconfigure(encoding="utf-8", errors="replace")


if __name__ == "__main__":
    raise SystemExit(main())
