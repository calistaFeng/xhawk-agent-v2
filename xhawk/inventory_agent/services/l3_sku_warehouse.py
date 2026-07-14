"""L3 SKU×仓风险识别。

L3 是库存通诊断里的原子风险层：从品类异常继续穿透到“某个 SKU 在某个仓库”的
可执行风险实例，并输出标准 RiskEvent JSON。它会把库存、销售、采购、预测、批次和
补货参数信号组织成根因追溯，供 L4 调拨、L5 批次治理或参数动作使用。
"""

from __future__ import annotations

from collections import defaultdict

from app.repository import BatchLot, Category, GraphRepository, InventoryPosition, PurchaseOrder, Sku
from app.schemas import (
    ActionRecommendation,
    ActionType,
    EvidenceItem,
    L3AtomicMetrics,
    L3DiagnosisResponse,
    L3RootCauseTraceItem,
    L3SkuWarehouseRisk,
    RiskEvent,
    Severity,
)
from app.services.method_provider import (
    calculate_dii,
    calculate_target_turnover_days,
    calculate_turnover_days,
    is_severe_overstock,
    is_short_life,
)
from ontology.rules import RuleResolver

from .rule_evidence import rule_evidence


def _round(value: float, digits: int = 2) -> float:
    """统一 L3 原子指标精度。"""
    return round(float(value), digits)


class L3SkuWarehouseAnalyzer:
    """SKU×仓风险识别器。
    L3 的职责是把品类异常继续拆到最小可执行对象：某个 SKU 在某个仓库的风险实例。
    输出 sku_warehouse_risks，包含 SKU×仓 P0-P3 风险、原子指标、根因追溯，并映射为标准 RiskEvent。
    """

    def __init__(self, repository: GraphRepository, rule_resolver: RuleResolver) -> None:
        self.repository = repository
        self.rules = rule_resolver

    def analyze(
        self,
        snapshot_id: str | None = None,
        warehouse_scope: list[str] | None = None,
        category_id: str | None = None,
        sku_ids: list[str] | None = None,
    ) -> L3DiagnosisResponse:
        """扫描 SKU×仓风险实例。

        `category_id` 和 `sku_ids` 是可选过滤器：L1/L2 下钻时会传入更窄范围；
        直接调用 L3 时也可以扫描全局。输出按严重等级和超储/缺货规模排序。
        """
        snapshot = snapshot_id or self.repository.latest_snapshot_id()
        warehouse_scope = warehouse_scope or []
        sku_scope = set(sku_ids or [])
        skus = self.repository.skus()
        if category_id:
            skus = [sku for sku in skus if sku.category_id == category_id]
        if sku_scope:
            skus = [sku for sku in skus if sku.sku_id in sku_scope]

        sku_map = {sku.sku_id: sku for sku in skus}
        categories = {category.category_id: category for category in self.repository.categories()}
        positions = [
            position
            for position in self.repository.inventory_positions(warehouse_scope)
            if position.sku_id in sku_map
        ]
        lots_by_key = self._batch_lots_by_sku_warehouse(list(sku_map), warehouse_scope)
        po_by_key = self._purchase_orders_by_sku_warehouse(list(sku_map), warehouse_scope)
        forecast_by_key = self._forecast_qty_by_sku_warehouse(list(sku_map), warehouse_scope)
        sales_by_key = self._sales_qty_by_sku_warehouse(list(sku_map), warehouse_scope)
        replenishment_by_sku = {param.sku_id: param for param in self.repository.replenishment_params(list(sku_map))}

        risks: list[L3SkuWarehouseRisk] = []
        risk_events: list[RiskEvent] = []
        actions: list[ActionRecommendation] = []
        root_cause_trace: list[L3RootCauseTraceItem] = []

        for position in positions:
            sku = sku_map[position.sku_id]
            category = categories[sku.category_id]
            key = (sku.sku_id, position.warehouse_id)
            metrics = self._atomic_metrics(
                sku=sku,
                category=category,
                position=position,
                lots=lots_by_key.get(key, []),
                open_purchase_orders=po_by_key.get(key, []),
                forecast_qty=forecast_by_key.get(key),
                sales_signal_qty=sales_by_key.get(key),
            )
            risk_type, severity, root_cause = self._classify_risk(sku, category, metrics)
            if risk_type is None:
                continue

            # 根因追溯保留跨表证据：库存是主证据，采购/批次/预测/销售/补货参数按可用性补充。
            trace = self._trace_root_cause(
                sku=sku,
                category=category,
                position=position,
                metrics=metrics,
                open_purchase_orders=po_by_key.get(key, []),
                has_forecast=key in forecast_by_key,
                has_sales_signal=key in sales_by_key,
                has_replenishment=sku.sku_id in replenishment_by_sku,
            )
            risk = L3SkuWarehouseRisk(
                risk_instance_id=f"L3RISK-{sku.sku_id}-{position.warehouse_id}-{snapshot}",
                sku_id=sku.sku_id,
                sku_name=sku.name,
                warehouse_id=position.warehouse_id,
                category_id=category.category_id,
                severity=severity,
                risk_type=risk_type,
                root_cause=root_cause,
                atomic_metrics=metrics,
                root_cause_trace=trace,
                suggested_next_step="DRILL_TO_L4" if risk_type.endswith("SHORTAGE") else "DRILL_TO_L5" if metrics.near_expiry_qty > 0 else "SUBMIT_PARAMETER_ACTION",
            )
            event = self._risk_event(snapshot, risk)
            event.evidence.extend(
                rule_evidence(
                    self.rules,
                    [
                        "dii.scale_factor",
                        "overstock.severe_multiplier",
                        "shelf.short_life_days",
                        "batch.critical_days",
                        "turnover.no_sales_sentinel",
                    ],
                    sku=sku,
                    category=category,
                )
            )
            risks.append(risk)
            risk_events.append(event)
            root_cause_trace.extend(trace)
            actions.append(self._action_for_risk(snapshot, risk, event))

        missing_evidence = []
        # 缺失证据是数据接入状态，不等同于没有风险；上游可据此补数或降低置信度。
        if not forecast_by_key:
            missing_evidence.append("DemandForecast")
        if not sales_by_key:
            missing_evidence.append("SalesSignal")
        if not replenishment_by_sku:
            missing_evidence.append("ReplenishmentParam")
        if not lots_by_key:
            missing_evidence.append("BatchLot")

        risks.sort(key=lambda item: (item.severity.value, -item.atomic_metrics.overstock_value, -item.atomic_metrics.shortage_qty))
        return L3DiagnosisResponse(
            diagnosis_id=f"DIAG-L3-{snapshot}",
            snapshot_id=snapshot,
            scan_scope={
                "category_id": category_id,
                "sku_ids": sku_ids or [],
                "warehouse_scope": warehouse_scope,
                "risk_instance_count": len(risks),
            },
            sku_warehouse_risks=risks,
            risk_events=sorted(risk_events, key=lambda event: event.severity.value),
            action_recommendations=actions,
            root_cause_trace=root_cause_trace,
            next_steps=["DRILL_TO_L4_FOR_TRANSFER", "DRILL_TO_L5_FOR_BATCH", "RUN_SKU_WAREHOUSE_SIMULATION"],
            missing_evidence=missing_evidence,
        )

    def _atomic_metrics(
        self,
        sku: Sku,
        category: Category,
        position: InventoryPosition,
        lots: list[BatchLot],
        open_purchase_orders: list[PurchaseOrder],
        forecast_qty: float | None,
        sales_signal_qty: float | None,
    ) -> L3AtomicMetrics:
        """计算 SKU×仓原子指标。

        原子指标是 L3 的可解释基础：库存量、日销、库存金额、目标周转、DII、超储率、
        缺货量、可消化天数、在途采购和近效期数量。后续风险分类只引用这些指标。
        """
        target_days = calculate_target_turnover_days(category, sku)
        turnover_days = calculate_turnover_days(position.qty, position.daily_sales_qty, self.rules, sku=sku, category=category)
        dii = calculate_dii(turnover_days, target_days, self.rules, category=category)
        target_qty = target_days * position.daily_sales_qty
        overstock_qty = max(position.qty - target_qty, 0.0)
        shortage_qty = max(sku.safety_stock - position.qty, 0.0) if sku.is_core else 0.0
        near_expiry_qty = sum(
            lot.qty
            for lot in lots
            if lot.remaining_days <= int(self.rules.get("batch.critical_days", sku=sku, category=category))
        )
        # 在途数量同时吸收库存位置上的在途量和未关闭采购订单，避免低估即将入库的压力。
        in_transit_po_qty = position.in_transit_po_qty + sum(
            order.quantity for order in open_purchase_orders if order.status.upper() not in {"CANCELLED", "CLOSED"}
        )
        digest_days = position.qty / position.daily_sales_qty if position.daily_sales_qty else 9999.0
        overstock_rate = overstock_qty / max(target_qty, 1.0)
        return L3AtomicMetrics(
            qty=_round(position.qty),
            daily_sales_qty=_round(position.daily_sales_qty),
            inventory_value=_round(position.qty * sku.unit_cost),
            target_days=_round(target_days),
            turnover_days=_round(turnover_days),
            dii=_round(dii),
            overstock_qty=_round(overstock_qty),
            overstock_value=_round(overstock_qty * sku.unit_cost),
            overstock_rate=_round(overstock_rate, 4),
            shortage_qty=_round(shortage_qty),
            digest_days=_round(digest_days),
            in_transit_po_qty=_round(in_transit_po_qty),
            near_expiry_qty=_round(near_expiry_qty),
            forecast_qty=_round(forecast_qty) if forecast_qty is not None else None,
            sales_signal_qty=_round(sales_signal_qty) if sales_signal_qty is not None else None,
        )

    def _classify_risk(
        self,
        sku: Sku,
        category: Category,
        metrics: L3AtomicMetrics,
    ) -> tuple[str | None, Severity, str]:
        """按业务优先级给 SKU×仓实例分类。

        分类顺序体现处置优先级：核心缺货优先于短保损耗，短保损耗优先于普通超储；
        已超储仍有在途采购时识别为异常补货；没有库存风险但预测和动销不一致时标记为
        预测需求错配。
        """
        if sku.is_core and metrics.shortage_qty > 0:
            return "CORE_SKU_WAREHOUSE_SHORTAGE", Severity.P0, "核心 SKU 低于安全库存，需优先补位。"
        if metrics.near_expiry_qty > 0 and metrics.overstock_qty > 0:
            return "PERISHABLE_SKU_WAREHOUSE_RISK", Severity.P0, "短保库存与超储叠加，存在快速损耗风险。"
        if metrics.overstock_qty > 0:
            severe = is_severe_overstock(metrics.turnover_days, metrics.target_days, sku, self.rules, category)
            if metrics.in_transit_po_qty > 0:
                return "ABNORMAL_REPLENISHMENT", Severity.P1, "当前已超目标库存且仍有在途采购，补货节奏可能异常。"
            if is_short_life(sku, self.rules, category):
                return "LIFECYCLE_CLEARANCE", Severity.P0, "短生命周期 SKU 已进入清退或促销优先范围。"
            return "SKU_WAREHOUSE_OVERSTOCK", Severity.P0 if severe else Severity.P1, "SKU×仓库存高于目标库存。"
        if metrics.forecast_qty is not None and metrics.qty > metrics.forecast_qty * 2 and metrics.daily_sales_qty <= 0:
            return "FORECAST_DEMAND_MISMATCH", Severity.P2, "预测需求与实际动销信号不一致。"
        return None, Severity.P3, "未识别到 SKU×仓风险。"

    def _trace_root_cause(
        self,
        sku: Sku,
        category: Category,
        position: InventoryPosition,
        metrics: L3AtomicMetrics,
        open_purchase_orders: list[PurchaseOrder],
        has_forecast: bool,
        has_sales_signal: bool,
        has_replenishment: bool,
    ) -> list[L3RootCauseTraceItem]:
        """生成跨表根因追溯链。

        L3 不只给一个风险标签，还要告诉用户标签来自哪张事实表、哪些指标，以及这些
        指标如何支持结论。缺失的数据源不会被伪造，只在 `missing_evidence` 中体现。
        """
        trace = [
            L3RootCauseTraceItem(
                source_table="OnhandInventory",
                signal_type="INVENTORY_POSITION",
                evidence=[
                    EvidenceItem(metric="qty", value=metrics.qty, explanation="SKU 在当前仓库的库存数量。"),
                    EvidenceItem(metric="daily_sales_qty", value=metrics.daily_sales_qty, explanation="库存位置上的日均动销。"),
                    EvidenceItem(metric="dii", value=metrics.dii, explanation="实际周转天数相对目标周转天数的指数。"),
                ],
                conclusion="库存持仓是 L3 风险判定的主证据。",
            )
        ]
        if open_purchase_orders or metrics.in_transit_po_qty > 0:
            trace.append(
                L3RootCauseTraceItem(
                    source_table="PurchaseOrder",
                    signal_type="OPEN_PO_OR_IN_TRANSIT",
                    evidence=[
                        EvidenceItem(metric="open_po_count", value=len(open_purchase_orders), explanation="未关闭采购订单数量。"),
                        EvidenceItem(metric="in_transit_po_qty", value=metrics.in_transit_po_qty, explanation="在途采购数量。"),
                    ],
                    conclusion="在途采购会放大超储或延迟清退风险。",
                )
            )
        if metrics.near_expiry_qty > 0:
            trace.append(
                L3RootCauseTraceItem(
                    source_table="BatchLot",
                    signal_type="NEAR_EXPIRY",
                    evidence=[EvidenceItem(metric="near_expiry_qty", value=metrics.near_expiry_qty, explanation="近效期批次数量。")],
                    conclusion="近效期批次使同等超储具备更高损耗优先级。",
                )
            )
        if has_forecast:
            trace.append(
                L3RootCauseTraceItem(
                    source_table="DemandForecast",
                    signal_type="FORECAST_SIGNAL",
                    evidence=[EvidenceItem(metric="forecast_qty", value=metrics.forecast_qty, explanation="当前 SKU×仓预测需求量。")],
                    conclusion="预测需求用于解释库存是否能被未来需求消化。",
                )
            )
        if has_sales_signal:
            trace.append(
                L3RootCauseTraceItem(
                    source_table="SalesSignal",
                    signal_type="SALES_SIGNAL",
                    evidence=[EvidenceItem(metric="sales_signal_qty", value=metrics.sales_signal_qty, explanation="当前 SKU×仓销售动销信号。")],
                    conclusion="销售动销用于校验库存可消化速度。",
                )
            )
        if has_replenishment:
            trace.append(
                L3RootCauseTraceItem(
                    source_table="ReplenishmentParam",
                    signal_type="POLICY_CONTEXT",
                    evidence=[
                        EvidenceItem(metric="safety_stock", value=sku.safety_stock, explanation="SKU 安全库存。"),
                        EvidenceItem(metric="target_turnover_days", value=category.target_turnover_days, explanation="品类目标周转天数。"),
                    ],
                    conclusion="补货参数用于判断安全库存和目标库存是否错配。",
                )
            )
        # 规则命中作为独立追溯节点，说明 L3 风险分类依赖的阈值和覆盖层级。
        trace.append(
            L3RootCauseTraceItem(
                source_table="OntologyRule",
                signal_type="RULE_MATCH",
                evidence=rule_evidence(
                    self.rules,
                    [
                        "dii.scale_factor",
                        "overstock.severe_multiplier",
                        "shelf.short_life_days",
                        "batch.critical_days",
                        "turnover.no_sales_sentinel",
                    ],
                    sku=sku,
                    category=category,
                ),
                conclusion="规则命中用于解释 SKU×仓风险分类、严重等级和下钻方向。",
            )
        )
        return trace

    def _risk_event(self, snapshot: str, risk: L3SkuWarehouseRisk) -> RiskEvent:
        """将 SKU×仓风险实例映射为标准 RiskEvent JSON。"""
        metrics = risk.atomic_metrics
        return RiskEvent(
            risk_event_id=f"RISK-L3-{risk.sku_id}-{risk.warehouse_id}-{snapshot}",
            severity=risk.severity,
            risk_type=risk.risk_type,
            target_type="SKU_WAREHOUSE",
            target_id=f"{risk.sku_id}@{risk.warehouse_id}",
            title=f"{risk.sku_name} at {risk.warehouse_id}: {risk.risk_type}",
            evidence=[
                EvidenceItem(metric="overstock_value", value=metrics.overstock_value, explanation="SKU×仓超目标库存金额。"),
                EvidenceItem(metric="shortage_qty", value=metrics.shortage_qty, explanation="SKU×仓低于安全库存的缺口。"),
                EvidenceItem(metric="dii", value=metrics.dii, explanation="SKU×仓 DII 指数。"),
                EvidenceItem(metric="digest_days", value=metrics.digest_days, explanation="按当前动销消化现有库存所需天数。"),
            ],
            suggested_next_step=risk.suggested_next_step,
            write_back_required=risk.severity in {Severity.P0, Severity.P1},
        )

    def _action_for_risk(self, snapshot: str, risk: L3SkuWarehouseRisk, event: RiskEvent) -> ActionRecommendation:
        """为每个 SKU×仓风险生成建议动作。

        动作类型与风险类型一一对应：核心缺货走调拨，短保/清退走促销清结，异常补货走
        停采/冻结，其余超储更多是参数调整。
        """
        if risk.risk_type == "CORE_SKU_WAREHOUSE_SHORTAGE":
            action_type = ActionType.TRANSFER
            expected_impact = {"avoid_shortage_qty": risk.atomic_metrics.shortage_qty}
        elif risk.risk_type in {"PERISHABLE_SKU_WAREHOUSE_RISK", "LIFECYCLE_CLEARANCE"}:
            action_type = ActionType.PROMO_TASK
            expected_impact = {"clearance_qty": risk.atomic_metrics.overstock_qty}
        elif risk.risk_type == "ABNORMAL_REPLENISHMENT":
            action_type = ActionType.STOP_PO
            expected_impact = {"freeze_or_reduce_po_qty": risk.atomic_metrics.in_transit_po_qty}
        else:
            action_type = ActionType.PARAMETER_ADJUST
            expected_impact = {"risk_reduction_value": risk.atomic_metrics.overstock_value}
        return ActionRecommendation(
            action_id=f"ACT-L3-{action_type.value}-{risk.sku_id}-{risk.warehouse_id}-{snapshot}",
            action_type=action_type,
            severity=risk.severity,
            title=f"{risk.sku_name} {risk.warehouse_id} {risk.risk_type} recommendation",
            target={"sku_id": risk.sku_id, "warehouse_id": risk.warehouse_id, "risk_instance_id": risk.risk_instance_id},
            expected_impact=expected_impact,
            requires_human_approval=risk.severity == Severity.P0,
            source_risk_event_id=event.risk_event_id,
        )

    def _batch_lots_by_sku_warehouse(
        self, sku_ids: list[str], warehouse_scope: list[str]
    ) -> dict[tuple[str, str], list[BatchLot]]:
        """按 SKU×仓聚合批次，支撑近效期风险识别。"""
        grouped: dict[tuple[str, str], list[BatchLot]] = defaultdict(list)
        for lot in self.repository.batch_lots(sku_ids, warehouse_scope):
            grouped[(lot.sku_id, lot.warehouse_id)].append(lot)
        return grouped

    def _purchase_orders_by_sku_warehouse(
        self, sku_ids: list[str], warehouse_scope: list[str]
    ) -> dict[tuple[str, str], list[PurchaseOrder]]:
        """按 SKU×仓聚合采购订单，支撑异常补货和在途压力判断。"""
        grouped: dict[tuple[str, str], list[PurchaseOrder]] = defaultdict(list)
        for order in self.repository.purchase_orders(sku_ids, warehouse_scope):
            grouped[(order.sku_id, order.warehouse_id)].append(order)
        return grouped

    def _forecast_qty_by_sku_warehouse(self, sku_ids: list[str], warehouse_scope: list[str]) -> dict[tuple[str, str], float]:
        """按 SKU×仓聚合预测需求，支撑库存是否可被未来需求消化的判断。"""
        qty_by_key: dict[tuple[str, str], float] = defaultdict(float)
        for forecast in self.repository.demand_forecasts(sku_ids, warehouse_scope):
            qty_by_key[(forecast.sku_id, forecast.warehouse_id)] += forecast.forecast_qty
        return dict(qty_by_key)

    def _sales_qty_by_sku_warehouse(self, sku_ids: list[str], warehouse_scope: list[str]) -> dict[tuple[str, str], float]:
        """按 SKU×仓聚合销售动销信号，校验库存可消化速度。"""
        qty_by_key: dict[tuple[str, str], float] = defaultdict(float)
        for signal in self.repository.sales_signals(sku_ids, warehouse_scope):
            qty_by_key[(signal.sku_id, signal.warehouse_id)] += signal.sales_qty
        return dict(qty_by_key)
