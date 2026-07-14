from __future__ import annotations

import re
import subprocess
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from time import perf_counter
from typing import Any

from app.core.config import Settings, settings
from app.core.tracing import trace_recorder
from app.schemas.tracing import TraceEventSource, TraceEventStatus, TraceStage
from ontology.query import GraphQuery, NqlAuditGuard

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
    PurchaseOrder,
    PurchasePrice,
    ReplenishmentParam,
    SalesSignal,
    Sku,
    StoreDemand,
    Warehouse,
    WarehouseInventory,
)


@dataclass(frozen=True)
class GraphNodeRef:
    """NebulaGraph 顶点引用。
    第一版 read-only adapter 只返回 VID 和从 VID 解析出的标准 Tag / 业务 ID，
    避免把 nGQL 表格解析细节泄漏给 API 和 Agent。
    """
    vid: str
    tag: str
    object_id: str


@dataclass(frozen=True)
class CategorySkuGraph:
    """品类到 SKU 的图谱查询结果。"""
    category: GraphNodeRef
    skus: list[GraphNodeRef]


@dataclass(frozen=True)
class SkuSupplySignals:
    """SKU 关联的供应链信号。"""
    sku: GraphNodeRef
    demand_forecasts: list[GraphNodeRef]
    purchase_orders: list[GraphNodeRef]
    transfer_in_transits: list[GraphNodeRef]


@dataclass(frozen=True)
class RiskActionPath:
    """风险事件到动作建议的图谱路径。"""
    risk_event: GraphNodeRef
    action_recommendations: list[GraphNodeRef]


Runner = Callable[[str], str]


class NebulaGraphQueryRepository:
    """NebulaGraph 只读查询适配器。（会说 nGQL 的底层查询器）
    该类只封装固定 nGQL 模板，不接受外部传入任意 nGQL，
    避免 Agent/API 层直接拼图查询。
    当前实现复用本地 Docker 中的 nebula-console；
    后续可替换为官方 client，方法签名保持不变。
    """
    VID_PATTERN = re.compile(r'"([^"]+:[A-Za-z][A-Za-z0-9]*:[^"]+)"')
    DATETIME_PATTERN = re.compile(r'^(?:datetime|date)\("([^"]+)"\)$')

    def __init__(
        self,
        *,
        tenant_id: str,
        graph_space: str,
        runner: Runner,
    ) -> None:
        self.tenant_id = tenant_id
        self.graph_space = graph_space
        self._runner = runner

    @classmethod
    def from_settings(cls, config: Settings = settings) -> NebulaGraphQueryRepository:
        """从应用配置创建本地 NebulaGraph 查询适配器。"""
        return cls(
            tenant_id=config.tenant_id,
            graph_space=config.nebula_graph_space,
            runner=_DockerNebulaConsoleRunner(config),
        )

    def get_category_sku_graph(self, category_id: str) -> CategorySkuGraph:
        """查询某个品类下的一跳 SKU。"""
        category = self._node("ProductCategory", category_id)
        statement = f'GO FROM "{category.vid}" OVER CAT_HAS_SKU YIELD dst(edge) AS sku_vid;'
        output = self._execute(statement)
        return CategorySkuGraph(
            category=category,
            skus=[self._node_from_vid(vid) for vid in self._extract_vids(output) if self._tag_from_vid(vid) == "SKU"],
        )

    def get_sku_supply_signals(self, sku_id: str) -> SkuSupplySignals:
        """查询 SKU 关联的预测、采购在途和调拨在途节点。"""
        sku = self._node("SKU", sku_id)
        forecasts = self._reverse_neighbors(sku.vid, "FORECAST_PREDICTS_SKU", "DemandForecast")
        purchase_orders = self._reverse_neighbors(sku.vid, "PO_BELONGS_TO_SKU", "PurchaseOrder")
        transfers = self._reverse_neighbors(sku.vid, "TRANSFER_INTRANSIT_FOR_SKU", "TransferInTransit")
        return SkuSupplySignals(
            sku=sku,
            demand_forecasts=forecasts,
            purchase_orders=purchase_orders,
            transfer_in_transits=transfers,
        )

    def get_risk_action_path(self, risk_event_id: str) -> RiskActionPath:
        """查询风险事件触发的动作建议。"""
        risk = self._node("RiskEvent", risk_event_id)
        statement = f'GO FROM "{risk.vid}" OVER RISK_RECOMMENDS_ACTION YIELD dst(edge) AS action_vid;'
        output = self._execute(statement)
        return RiskActionPath(
            risk_event=risk,
            action_recommendations=[
                self._node_from_vid(vid)
                for vid in self._extract_vids(output)
                if self._tag_from_vid(vid) == "ActionRecommendation"
            ],
        )

    def lookup_tag(self, tag: str, fields: list[str]) -> list[dict[str, Any]]:
        """按固定 Tag 和字段读取顶点属性。

        `tag` 与 `fields` 只由 repository 内部常量传入，避免外部调用方拼接任意 nGQL。
        当前 P0 数据量较小，过滤租户/快照/分支在 Python 层完成，减少对索引字段的耦合。
        """
        if not tag.isidentifier():
            raise ValueError(f"Unsupported Nebula tag: {tag}")
        for field in fields:
            if not field.isidentifier():
                raise ValueError(f"Unsupported Nebula field: {field}")
        projections = ["id(vertex) AS vid", *(f"{tag}.{field} AS {field}" for field in fields)]
        output = self._execute(f"LOOKUP ON {tag} YIELD {', '.join(projections)};")
        return self._filter_context_rows(self._parse_table(output))

    def execute_audited(self, query: GraphQuery, audit_guard: NqlAuditGuard | None = None) -> dict[str, Any]:
        """执行后端模板生成且通过审计的动态只读 nGQL。

        这是企业级 NL -> 本体语义 -> nGQL 链路唯一允许的动态执行入口。调用方只能传入
        GraphQueryBuilder 生成的 `GraphQuery`，这里会再次审计，防止绕过 Builder。
        """
        guard = audit_guard or NqlAuditGuard()
        started_at = perf_counter()
        try:
            statement = guard.assert_allowed(query.statement)
        except ValueError as exc:
            trace_recorder.record(
                source=TraceEventSource.NEBULA,
                stage=TraceStage.GRAPH_QUERY,
                event_type="NQL_REJECTED",
                name=query.name,
                status=TraceEventStatus.ERROR,
                input={"intent": query.intent, "statement": query.statement},
                error={"type": type(exc).__name__, "message": str(exc)},
                duration_ms=int((perf_counter() - started_at) * 1000),
            )
            raise
        trace_recorder.record(
            source=TraceEventSource.NEBULA,
            stage=TraceStage.GRAPH_QUERY,
            event_type="NQL_AUDITED",
            name=query.name,
            input={"intent": query.intent, "statement": statement},
            output={"allowed": True, "read_only": True},
        )
        try:
            output = self._execute(statement, record_event=False)
            rows = self._filter_context_rows(self._parse_table(output))
            result: dict[str, Any] = {
                "query_name": query.name,
                "intent": query.intent,
                "statement": statement,
                "rows": rows,
                "row_count": len(rows),
                "vids": self._extract_vids(output),
            }
            trace_recorder.record(
                source=TraceEventSource.NEBULA,
                stage=TraceStage.GRAPH_QUERY,
                event_type="NQL_EXECUTED",
                name=query.name,
                input={"intent": query.intent, "statement": statement},
                output=result,
                evidence_refs=list(result["vids"]),
                duration_ms=int((perf_counter() - started_at) * 1000),
            )
            return result
        except (OSError, RuntimeError, ValueError) as exc:
            trace_recorder.record(
                source=TraceEventSource.NEBULA,
                stage=TraceStage.GRAPH_QUERY,
                event_type="NQL_EXECUTION_FAILED",
                name=query.name,
                status=TraceEventStatus.ERROR,
                input={"intent": query.intent, "statement": statement},
                error={"type": type(exc).__name__, "message": str(exc)},
                duration_ms=int((perf_counter() - started_at) * 1000),
            )
            raise

    def _reverse_neighbors(self, vid: str, edge_type: str, expected_tag: str) -> list[GraphNodeRef]:
        statement = f'GO FROM "{vid}" OVER {edge_type} REVERSELY YIELD src(edge) AS source_vid;'
        output = self._execute(statement)
        return [self._node_from_vid(item) for item in self._extract_vids(output) if self._tag_from_vid(item) == expected_tag]

    def _execute(self, statement: str, *, record_event: bool = True) -> str:
        started_at = perf_counter()
        try:
            output = self._runner(f"USE {self.graph_space}; {statement}")
            if "ERROR" in output:
                raise RuntimeError(f"NebulaGraph query failed: {statement}\n{output[:1000]}")
        except (OSError, RuntimeError) as exc:
            if record_event:
                trace_recorder.record(
                    source=TraceEventSource.NEBULA,
                    stage=TraceStage.GRAPH_QUERY,
                    event_type="NEBULA_QUERY_FAILED",
                    name="fixed_template_query",
                    status=TraceEventStatus.ERROR,
                    input={"graph_space": self.graph_space, "statement": statement},
                    error={"type": type(exc).__name__, "message": str(exc)},
                    duration_ms=int((perf_counter() - started_at) * 1000),
                )
            raise
        if record_event:
            trace_recorder.record(
                source=TraceEventSource.NEBULA,
                stage=TraceStage.GRAPH_QUERY,
                event_type="NEBULA_QUERY_EXECUTED",
                name="fixed_template_query",
                input={"graph_space": self.graph_space, "statement": statement},
                output={"raw_preview": output[:2000]},
                duration_ms=int((perf_counter() - started_at) * 1000),
            )
        return output

    def _node(self, tag: str, object_id: str) -> GraphNodeRef:
        return GraphNodeRef(vid=f"{self.tenant_id}:{tag}:{object_id}", tag=tag, object_id=object_id)

    def _node_from_vid(self, vid: str) -> GraphNodeRef:
        parts = vid.split(":", 2)
        if len(parts) != 3:
            raise ValueError(f"Unsupported Nebula VID format: {vid}")
        return GraphNodeRef(vid=vid, tag=parts[1], object_id=parts[2])

    def _tag_from_vid(self, vid: str) -> str:
        return self._node_from_vid(vid).tag

    def _extract_vids(self, output: str) -> list[str]:
        seen: set[str] = set()
        vids: list[str] = []
        for vid in self.VID_PATTERN.findall(output):
            if vid in seen:
                continue
            seen.add(vid)
            vids.append(vid)
        return vids

    def _filter_context_rows(self, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
        filtered: list[dict[str, Any]] = []
        for row in rows:
            if row.get("tenant_id") not in {None, "", self.tenant_id}:
                continue
            filtered.append(row)
        return filtered

    def _parse_table(self, output: str) -> list[dict[str, Any]]:
        table_lines = [line.strip() for line in output.splitlines() if line.strip().startswith("|")]
        if len(table_lines) < 2:
            return []
        header = self._split_table_line(table_lines[0])
        rows: list[dict[str, Any]] = []
        for line in table_lines[1:]:
            cells = self._split_table_line(line)
            if len(cells) != len(header):
                continue
            rows.append({key: self._parse_value(value) for key, value in zip(header, cells, strict=True)})
        return rows

    def _split_table_line(self, line: str) -> list[str]:
        return [cell.strip() for cell in line.strip().strip("|").split("|")]

    def _parse_value(self, raw: str) -> Any:
        value = raw.strip()
        if value in {"NULL", "__NULL__", "EMPTY"}:
            return None
        datetime_match = self.DATETIME_PATTERN.match(value)
        if datetime_match:
            return datetime.fromisoformat(datetime_match.group(1))
        if len(value) >= 2 and value[0] == '"' and value[-1] == '"':
            return value[1:-1].replace('\\"', '"')
        if value.lower() == "true":
            return True
        if value.lower() == "false":
            return False
        try:
            if "." in value:
                return float(value)
            return int(value)
        except ValueError:
            return value


class NebulaGraphRepository(GraphRepository):
    """NebulaGraph 业务数据读取适配器。
    实现 GraphRepository 接口，把 Nebula P0 投影 Tag 映射成现有业务 dataclass。
    它实现 `GraphRepository` 接口，让诊断、计算和图关系服务可以在不感知 nGQL 的情况下
    读取 NebulaGraph。当前实现覆盖 P0 投影中已有 Tag，未投影的事实对象返回空列表或由
    已有当前态 Tag 派生，后续补齐投影后可继续扩展映射。
    """
    CATEGORY_FIELDS = [
        "category_id",
        "category_name",
        "role",
        "role_coeff",
        "target_turnover_days",
        "max_inventory_multiplier",
        "tenant_id",
        "snapshot_id",
    ]
    WAREHOUSE_FIELDS = ["warehouse_id", "warehouse_name", "region_code", "tenant_id", "snapshot_id"]
    SKU_FIELDS = [
        "sku_id",
        "sku_name",
        "category_id",
        "unit_cost",
        "abc_class",
        "lifecycle_status",
        "shelf_life_days",
        "is_core",
        "tenant_id",
        "snapshot_id",
    ]
    POLICY_FIELDS = [
        "policy_id",
        "sku_id",
        "warehouse_id",
        "safety_stock",
        "max_stock",
        "rop",
        "moq",
        "lead_time_days",
        "order_cycle_days",
        "tenant_id",
        "snapshot_id",
    ]
    ONHAND_FIELDS = [
        "onhand_id",
        "sku_id",
        "warehouse_id",
        "onhand_qty",
        "available_qty",
        "daily_sales_qty",
        "in_transit_in_qty",
        "inventory_amount",
        "snapshot_time",
        "tenant_id",
        "snapshot_id",
    ]
    BATCH_FIELDS = [
        "lot_id",
        "sku_id",
        "warehouse_id",
        "lot_qty",
        "remaining_days",
        "fefo_priority",
        "tenant_id",
        "snapshot_id",
    ]
    PO_FIELDS = [
        "po_id",
        "sku_id",
        "warehouse_id",
        "po_qty",
        "unit_price",
        "po_status",
        "expected_arrival_date",
        "effective_date",
        "tenant_id",
        "snapshot_id",
    ]
    COST_FIELDS = [
        "cost_id",
        "sku_id",
        "last_purchase_price",
        "moving_avg_cost",
        "standard_cost",
        "currency",
        "effective_date",
        "expiry_date",
        "tenant_id",
        "snapshot_id",
    ]
    TXN_FIELDS = [
        "inv_txn_id",
        "sku_id",
        "warehouse_id",
        "txn_type",
        "txn_qty",
        "txn_amount",
        "txn_date",
        "ref_doc_no",
        "tenant_id",
        "snapshot_id",
    ]
    FORECAST_FIELDS = [
        "forecast_id",
        "sku_id",
        "warehouse_id",
        "forecast_date",
        "horizon_days",
        "forecast_qty",
        "confidence",
        "method",
        "tenant_id",
        "snapshot_id",
    ]
    STORE_SALES_FIELDS = [
        "store_sales_id",
        "store_id",
        "sku_id",
        "sales_qty",
        "sales_amount",
        "daily_avg_qty",
        "sales_date",
        "tenant_id",
        "snapshot_id",
    ]
    STORE_DEMAND_FIELDS = [
        "signal_id",
        "store_id",
        "sku_id",
        "demand_qty",
        "signal_value",
        "signal_time",
        "confidence",
        "source_system",
        "tenant_id",
        "snapshot_id",
    ]
    FINANCE_FIELDS = [
        "cost_finance_id",
        "sku_id",
        "warehouse_id",
        "category_id",
        "inventory_amount",
        "capital_occupied",
        "budget_amount",
        "snapshot_time",
        "tenant_id",
        "snapshot_id",
    ]

    def __init__(self, query_repository: NebulaGraphQueryRepository, snapshot_id: str) -> None:
        self._query = query_repository
        self._snapshot_id = snapshot_id

    @classmethod
    def from_settings(cls, config: Settings = settings) -> NebulaGraphRepository:
        """从应用配置创建 NebulaGraph 业务数据读取适配器。"""
        return cls(NebulaGraphQueryRepository.from_settings(config), config.default_snapshot_id)

    def latest_snapshot_id(self) -> str:
        """返回当前 NebulaGraph 投影快照 ID。"""
        return self._snapshot_id

    def categories(self) -> list[Category]:
        return [
            Category(
                category_id=str(row.get("category_id") or ""),
                name=str(row.get("category_name") or row.get("category_id") or ""),
                role=str(row.get("role") or "Normal"),
                role_coeff=float(row.get("role_coeff") or 1.0),
                target_turnover_days=float(row.get("target_turnover_days") or 0.0),
                max_inventory_multiplier=float(row.get("max_inventory_multiplier") or 1.0),
            )
            for row in self._rows("ProductCategory", self.CATEGORY_FIELDS)
        ]

    def warehouses(self) -> list[Warehouse]:
        return [
            Warehouse(
                warehouse_id=str(row.get("warehouse_id") or ""),
                name=str(row.get("warehouse_name") or row.get("warehouse_id") or ""),
                region=self._region_name(row.get("region_code")),
            )
            for row in self._rows("Warehouse", self.WAREHOUSE_FIELDS)
        ]

    def skus(self) -> list[Sku]:
        policies = self._latest_policy_by_sku()
        return [
            Sku(
                sku_id=str(row.get("sku_id") or ""),
                name=str(row.get("sku_name") or row.get("sku_id") or ""),
                category_id=str(row.get("category_id") or ""),
                lifecycle=str(row.get("lifecycle_status") or "Maturity"),
                lifecycle_coeff=self._lifecycle_coeff(row.get("lifecycle_status")),
                abc_class=str(row.get("abc_class") or "C"),
                is_core=bool(row.get("is_core") or False),
                safety_stock=float(policies.get(str(row.get("sku_id") or ""), {}).get("safety_stock") or 0.0),
                reorder_point=float(policies.get(str(row.get("sku_id") or ""), {}).get("rop") or 0.0),
                unit_cost=float(row.get("unit_cost") or 0.0),
                shelf_life_days=int(row.get("shelf_life_days") or 0),
            )
            for row in self._rows("SKU", self.SKU_FIELDS)
        ]

    def inventory_positions(self, warehouse_scope: list[str] | None = None) -> list[InventoryPosition]:
        scope = set(warehouse_scope or [])
        positions = [
            InventoryPosition(
                sku_id=str(row.get("sku_id") or ""),
                warehouse_id=str(row.get("warehouse_id") or ""),
                qty=float(row.get("onhand_qty") or row.get("available_qty") or 0.0),
                daily_sales_qty=float(row.get("daily_sales_qty") or 0.0),
                in_transit_po_qty=float(row.get("in_transit_in_qty") or 0.0),
            )
            for row in self._rows("OnhandInventory", self.ONHAND_FIELDS)
        ]
        return [item for item in positions if not scope or item.warehouse_id in scope]

    def batch_lots(
        self,
        sku_ids: list[str] | None = None,
        warehouse_ids: list[str] | None = None,
    ) -> list[BatchLot]:
        sku_scope = set(sku_ids or [])
        warehouse_scope = set(warehouse_ids or [])
        lots = [
            BatchLot(
                batch_id=str(row.get("lot_id") or ""),
                sku_id=str(row.get("sku_id") or ""),
                warehouse_id=str(row.get("warehouse_id") or ""),
                qty=float(row.get("lot_qty") or 0.0),
                remaining_days=int(row.get("remaining_days") or 0),
                fefo_rank=int(row.get("fefo_priority") or 0),
            )
            for row in self._rows("BatchLot", self.BATCH_FIELDS)
        ]
        return [
            lot
            for lot in lots
            if (not sku_scope or lot.sku_id in sku_scope) and (not warehouse_scope or lot.warehouse_id in warehouse_scope)
        ]

    def write_action_receipts(self, action_payloads: list[dict]) -> list[dict]:
        """NebulaGraph 读路径不直接写业务系统，动作提交仍返回网关回执。"""
        now = datetime.now(UTC).isoformat()
        return [
            {
                "action_id": payload.get("action_id") or f"ACT-NEBULA-{index:04d}",
                "status": "SUBMITTED",
                "submitted_at": now,
                "target_system": "NebulaGraphActionGateway",
            }
            for index, payload in enumerate(action_payloads, start=1)
        ]

    def purchase_orders(
        self, sku_ids: list[str] | None = None, warehouse_ids: list[str] | None = None
    ) -> list[PurchaseOrder]:
        sku_scope = set(sku_ids or [])
        warehouse_scope = set(warehouse_ids or [])
        orders = [
            PurchaseOrder(
                po_id=str(row.get("po_id") or ""),
                sku_id=str(row.get("sku_id") or ""),
                warehouse_id=str(row.get("warehouse_id") or ""),
                quantity=float(row.get("po_qty") or 0.0),
                unit_price=float(row.get("unit_price") or 0.0),
                status=str(row.get("po_status") or "PENDING"),
                expected_delivery_date=self._optional_datetime(row.get("expected_arrival_date")),
                created_at=self._optional_datetime(row.get("effective_date")),
            )
            for row in self._rows("PurchaseOrder", self.PO_FIELDS)
        ]
        return [
            order
            for order in orders
            if (not sku_scope or order.sku_id in sku_scope)
            and (not warehouse_scope or order.warehouse_id in warehouse_scope)
        ]

    def purchase_prices(self, sku_ids: list[str] | None = None) -> list[PurchasePrice]:
        sku_scope = set(sku_ids or [])
        prices = [
            PurchasePrice(
                price_id=str(row.get("cost_id") or ""),
                sku_id=str(row.get("sku_id") or ""),
                supplier_id="",
                unit_price=float(row.get("last_purchase_price") or row.get("moving_avg_cost") or row.get("standard_cost") or 0.0),
                currency=str(row.get("currency") or "CNY"),
                effective_from=self._datetime_or_default(row.get("effective_date")),
                effective_to=self._optional_datetime(row.get("expiry_date")),
            )
            for row in self._rows("SKUCost", self.COST_FIELDS)
        ]
        return [price for price in prices if not sku_scope or price.sku_id in sku_scope]

    def inventory_amounts(self, warehouse_ids: list[str] | None = None) -> list[InventoryAmount]:
        warehouse_scope = set(warehouse_ids or [])
        amounts = [
            InventoryAmount(
                amount_id=str(row.get("onhand_id") or row.get("cost_finance_id") or ""),
                sku_id=str(row.get("sku_id") or ""),
                warehouse_id=str(row.get("warehouse_id") or ""),
                amount=float(row.get("inventory_amount") or 0.0),
                currency="CNY",
                snapshot_date=self._datetime_or_default(row.get("snapshot_time")),
            )
            for row in [*self._rows("OnhandInventory", self.ONHAND_FIELDS), *self._rows("CostFinance", self.FINANCE_FIELDS)]
        ]
        return [amount for amount in amounts if not warehouse_scope or amount.warehouse_id in warehouse_scope]

    def warehouse_inventories(self, warehouse_ids: list[str] | None = None) -> list[WarehouseInventory]:
        warehouse_scope = set(warehouse_ids or [])
        inventories = [
            WarehouseInventory(
                inventory_id=str(row.get("onhand_id") or ""),
                warehouse_id=str(row.get("warehouse_id") or ""),
                sku_id=str(row.get("sku_id") or ""),
                qty=float(row.get("onhand_qty") or row.get("available_qty") or 0.0),
                unit_cost=0.0,
                total_value=float(row.get("inventory_amount") or 0.0),
                last_updated=self._datetime_or_default(row.get("snapshot_time")),
            )
            for row in self._rows("OnhandInventory", self.ONHAND_FIELDS)
        ]
        return [item for item in inventories if not warehouse_scope or item.warehouse_id in warehouse_scope]

    def inventory_transactions(
        self, warehouse_ids: list[str] | None = None, sku_ids: list[str] | None = None
    ) -> list[InventoryTransaction]:
        warehouse_scope = set(warehouse_ids or [])
        sku_scope = set(sku_ids or [])
        transactions = [
            InventoryTransaction(
                transaction_id=str(row.get("inv_txn_id") or ""),
                warehouse_id=str(row.get("warehouse_id") or ""),
                sku_id=str(row.get("sku_id") or ""),
                transaction_type=str(row.get("txn_type") or ""),
                qty=float(row.get("txn_qty") or 0.0),
                unit_cost=0.0,
                transaction_date=self._datetime_or_default(row.get("txn_date")),
                reference_doc=str(row.get("ref_doc_no") or "") or None,
            )
            for row in self._rows("InventoryTransaction", self.TXN_FIELDS)
        ]
        return [
            item
            for item in transactions
            if (not warehouse_scope or item.warehouse_id in warehouse_scope) and (not sku_scope or item.sku_id in sku_scope)
        ]

    def demand_forecasts(
        self, sku_ids: list[str] | None = None, warehouse_ids: list[str] | None = None
    ) -> list[DemandForecast]:
        sku_scope = set(sku_ids or [])
        warehouse_scope = set(warehouse_ids or [])
        forecasts = [
            DemandForecast(
                forecast_id=str(row.get("forecast_id") or ""),
                sku_id=str(row.get("sku_id") or ""),
                warehouse_id=str(row.get("warehouse_id") or ""),
                forecast_date=self._datetime_or_default(row.get("forecast_date")),
                horizon_days=int(row.get("horizon_days") or 7),
                forecast_qty=float(row.get("forecast_qty") or 0.0),
                confidence_level=float(row.get("confidence") or 0.0),
                method=str(row.get("method") or ""),
            )
            for row in self._rows("DemandForecast", self.FORECAST_FIELDS)
        ]
        return [
            item
            for item in forecasts
            if (not sku_scope or item.sku_id in sku_scope) and (not warehouse_scope or item.warehouse_id in warehouse_scope)
        ]

    def replenishment_params(self, sku_ids: list[str] | None = None) -> list[ReplenishmentParam]:
        sku_scope = set(sku_ids or [])
        params = [
            ReplenishmentParam(
                param_id=str(row.get("policy_id") or ""),
                sku_id=str(row.get("sku_id") or ""),
                warehouse_id=str(row.get("warehouse_id") or "") or None,
                min_order_qty=float(row.get("moq") or 0.0),
                max_order_qty=float(row.get("max_stock") or 0.0),
                order_interval_days=int(row.get("order_cycle_days") or 0),
                safety_stock_days=float(row.get("safety_stock") or 0.0),
                lead_time_days=int(row.get("lead_time_days") or 0),
            )
            for row in self._rows("ReplenishmentPolicy", self.POLICY_FIELDS)
        ]
        return [item for item in params if not sku_scope or item.sku_id in sku_scope]

    def sales_signals(
        self, sku_ids: list[str] | None = None, warehouse_ids: list[str] | None = None
    ) -> list[SalesSignal]:
        sku_scope = set(sku_ids or [])
        signals = [
            SalesSignal(
                signal_id=str(row.get("store_sales_id") or ""),
                sku_id=str(row.get("sku_id") or ""),
                store_id=str(row.get("store_id") or "") or None,
                warehouse_id="",
                date=self._datetime_or_default(row.get("sales_date")),
                sales_qty=float(row.get("sales_qty") or 0.0),
                sales_amount=float(row.get("sales_amount") or 0.0),
                avg_price=self._avg_price(row.get("sales_amount"), row.get("sales_qty")),
            )
            for row in self._rows("StoreSales", self.STORE_SALES_FIELDS)
        ]
        return [item for item in signals if not sku_scope or item.sku_id in sku_scope]

    def store_demands(self, store_ids: list[str] | None = None, sku_ids: list[str] | None = None) -> list[StoreDemand]:
        store_scope = set(store_ids or [])
        sku_scope = set(sku_ids or [])
        demands = [
            StoreDemand(
                demand_id=str(row.get("signal_id") or ""),
                store_id=str(row.get("store_id") or ""),
                sku_id=str(row.get("sku_id") or ""),
                date=self._datetime_or_default(row.get("signal_time")),
                demand_qty=float(row.get("demand_qty") or row.get("signal_value") or 0.0),
                demand_amount=0.0,
                status=str(row.get("source_system") or "SIGNAL"),
            )
            for row in self._rows("StoreDemandSignal", self.STORE_DEMAND_FIELDS)
        ]
        return [
            item
            for item in demands
            if (not store_scope or item.store_id in store_scope) and (not sku_scope or item.sku_id in sku_scope)
        ]

    def inventory_budgets(self) -> list[InventoryBudget]:
        return [
            InventoryBudget(
                budget_id=str(row.get("cost_finance_id") or ""),
                category_id=str(row.get("category_id") or "") or None,
                warehouse_id=str(row.get("warehouse_id") or "") or None,
                budget_amount=float(row.get("budget_amount") or 0.0),
                budget_currency="CNY",
                actual_amount=float(row.get("inventory_amount") or 0.0),
                period_start=self._datetime_or_default(row.get("snapshot_time")),
                period_end=self._datetime_or_default(row.get("snapshot_time")),
            )
            for row in self._rows("CostFinance", self.FINANCE_FIELDS)
        ]

    def capital_occupancies(self, warehouse_ids: list[str] | None = None) -> list[CapitalOccupancy]:
        warehouse_scope = set(warehouse_ids or [])
        occupancies = [
            CapitalOccupancy(
                occupancy_id=str(row.get("cost_finance_id") or ""),
                sku_id=str(row.get("sku_id") or "") or None,
                warehouse_id=str(row.get("warehouse_id") or "") or None,
                category_id=str(row.get("category_id") or "") or None,
                amount=float(row.get("capital_occupied") or row.get("inventory_amount") or 0.0),
                currency="CNY",
                rate=0.08,
                calculation_date=self._datetime_or_default(row.get("snapshot_time")),
            )
            for row in self._rows("CostFinance", self.FINANCE_FIELDS)
        ]
        return [item for item in occupancies if not warehouse_scope or item.warehouse_id in warehouse_scope]

    def _rows(self, tag: str, fields: list[str]) -> list[dict[str, Any]]:
        return [
            row
            for row in self._query.lookup_tag(tag, fields)
            if row.get("snapshot_id") in {None, "", self._snapshot_id}
        ]

    def _latest_policy_by_sku(self) -> dict[str, dict[str, Any]]:
        policies: dict[str, dict[str, Any]] = {}
        for row in self._rows("ReplenishmentPolicy", self.POLICY_FIELDS):
            sku_id = str(row.get("sku_id") or "")
            if sku_id:
                policies[sku_id] = row
        return policies

    def _region_name(self, value: Any) -> str:
        region = str(value or "")
        return region.removeprefix("REGION_")

    def _lifecycle_coeff(self, value: Any) -> float:
        lifecycle = str(value or "").lower()
        if lifecycle == "growth":
            return 1.1
        if lifecycle == "decline":
            return 0.8
        return 1.0

    def _optional_datetime(self, value: Any) -> datetime | None:
        if value in {None, ""}:
            return None
        if isinstance(value, datetime):
            return value
        if isinstance(value, str):
            return datetime.fromisoformat(value)
        raise TypeError(f"Unsupported datetime value: {value!r}")

    def _datetime_or_default(self, value: Any) -> datetime:
        return self._optional_datetime(value) or datetime(1970, 1, 1, tzinfo=UTC)

    def _avg_price(self, amount: Any, qty: Any) -> float:
        quantity = float(qty or 0.0)
        if not quantity:
            return 0.0
        return float(amount or 0.0) / quantity


class _DockerNebulaConsoleRunner:
    """通过 Docker 中的 nebula-console 执行只读 nGQL。"""

    def __init__(self, config: Settings) -> None:
        self._config = config

    def __call__(self, statement: str) -> str:
        cmd = [
            "docker",
            "exec",
            "-i",
            self._config.nebula_console_container,
            "nebula-console",
            "-addr",
            self._config.nebula_graph_addr,
            "-port",
            str(self._config.nebula_graph_port),
            "-u",
            self._config.nebula_user,
            "-p",
            self._config.nebula_password,
            "-e",
            statement,
        ]
        result = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30)
        output = (result.stdout or "") + (result.stderr or "")
        if result.returncode != 0:
            raise RuntimeError(f"nebula-console exited with {result.returncode}: {output[:1000]}")
        return output
