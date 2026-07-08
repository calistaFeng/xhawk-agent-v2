from __future__ import annotations

from collections import defaultdict
from statistics import mean
from typing import Any, Literal

from ..repository import Category, GraphRepository, InventoryPosition, Sku
from ..rule_resolver import RuleResolver
from ..schemas import (
    ActionRecommendation,
    ActionType,
    BatchCorrection,
    CategorySummary,
    DiagnosisStatus,
    EvidenceItem,
    L1DiagnosisResponse,
    L2DiagnosisResponse,
    L3DiagnosisResponse,
    L4DiagnosisResponse,
    L5DiagnosisResponse,
    RiskEvent,
    Severity,
    SimulationResponse,
    TransferPlan,
)
from .method_provider import (
    calculate_dii,
    calculate_expected_loss_qty,
    calculate_sell_through_probability,
    calculate_target_turnover_days,
    calculate_transfer_hours,
    calculate_transfer_net_benefit,
    calculate_turnover_days,
    is_fefo_compliant,
    is_severe_overstock,
    is_short_life,
    needs_l5_check,
    recommend_batch_disposition,
    requires_batch_disposition,
)


def _round(value: float, digits: int = 2) -> float:
    """统一诊断响应中的浮点数精度，避免前端和 Dify 展示过长小数。"""
    return round(float(value), digits)


class DiagnosisService:
    """供应链 L1-L5 诊断服务。
    API 层只负责参数接收和异常转换；诊断编排、规则读取和推荐动作生成都集中在这里，
    这样 Dify-facing contract 与业务逻辑可以分别维护。
    """

    def __init__(self, repository: GraphRepository, rule_resolver: RuleResolver | None = None) -> None:
        """初始化诊断服务。
        Args:
            repository (GraphRepository): 供应链本体数据读取接口。
            rule_resolver (RuleResolver | None): 可注入的规则解析器；为空时加载默认规则。
        """
        self.repository = repository
        self.rules = rule_resolver or RuleResolver.load_default()

    def latest_snapshot(self) -> dict:
        """返回当前诊断服务可用的最新快照信息。"""
        return {
            "snapshot_id": self.repository.latest_snapshot_id(),
            "status": "READY",
            "source": self.repository.__class__.__name__,
        }

    def diagnose_l1(
        self, snapshot_id: str | None = None, warehouse_scope: list[str] | None = None
    ) -> L1DiagnosisResponse:
        """执行 L1 全局诊断。
        Args:
            snapshot_id (str | None): 可选快照 ID；为空时使用 repository 最新快照。
            warehouse_scope (list[str] | None): 可选仓库范围。
        Returns:
            L1DiagnosisResponse: 全局库存状态、异常品类、风险事件和建议动作。
        """
        snapshot = snapshot_id or self.repository.latest_snapshot_id()
        # 1. 先按品类生成摘要，再挑选超储金额最高的异常品类作为 Drill-down 入口。
        categories = [
            self._category_summary(category, warehouse_scope or []) for category in self.repository.categories()
        ]
        categories.sort(key=lambda item: (item.severity.value, -item.overstock_amount))
        top_categories = sorted(categories, key=lambda item: item.overstock_amount, reverse=True)[:3]

        total_inventory_value = sum(category.inventory_value for category in categories)
        corrected_max_value = self._global_corrected_max_value(warehouse_scope or [])
        global_daily_cost = self._global_daily_cost(warehouse_scope or [])
        global_dii = total_inventory_value / global_daily_cost if global_daily_cost else 0.0

        shortage_categories = [category for category in categories if category.core_sku_shortage_rate > 0]
        overstock_categories = [category for category in categories if category.overstock_amount > 0]
        perishability_categories = [
            category for category in categories if any(evidence.metric == "perishable_scope" for evidence in category.evidence)
        ]

        # 2. 根据全局超储、核心缺货和短保风险组合，决定 L1 状态和严重级别。
        status = DiagnosisStatus.HEALTHY
        tags: list[str] = []
        severity = Severity.P3
        if overstock_categories and shortage_categories:
            status = DiagnosisStatus.STRUCTURAL_IMBALANCE
            tags.extend(["TOTAL_OVERSTOCK", "CORE_SHORTAGE", "LONGTAIL_BACKLOG"])
            severity = Severity.P0
        elif perishability_categories:
            status = DiagnosisStatus.PERISHABILITY_RISK
            tags.append("PERISHABILITY_RISK")
            severity = Severity.P0
        elif overstock_categories:
            status = DiagnosisStatus.OVERSTOCK
            tags.append("TOTAL_OVERSTOCK")
            severity = Severity.P1
        elif shortage_categories:
            status = DiagnosisStatus.SHORTAGE_RISK
            tags.append("CORE_SHORTAGE")
            severity = Severity.P0

        risk_events = [
            RiskEvent(
                risk_event_id=f"RISK-L1-{snapshot}",
                severity=severity,
                risk_type=status.value,
                target_type="GLOBAL",
                target_id="GLOBAL",
                title=f"Global inventory status: {status.value}",
                evidence=[
                    EvidenceItem(
                        metric="total_inventory_value",
                        value=_round(total_inventory_value),
                        explanation="Total inventory value in the current diagnosis scope.",
                    ),
                    EvidenceItem(
                        metric="global_dii",
                        value=_round(global_dii),
                        explanation="Global inventory value divided by estimated daily sales cost.",
                    ),
                ],
                suggested_next_step="DRILL_TO_L2",
                write_back_required=severity in {Severity.P0, Severity.P1},
            )
        ]
        # 3. L1 动作是进入 L2/L3 的治理建议，不直接生成具体调拨或促销动作。
        release_rate = float(self.rules.get("benefit.l1_drill_cash_release_rate"))
        actions = [
            ActionRecommendation(
                action_id=f"ACT-L1-DRILL-{snapshot}",
                action_type=ActionType.PARAMETER_ADJUST,
                severity=severity,
                title="Drill into abnormal categories and generate action package",
                target={"level": "L2", "category_ids": [category.category_id for category in top_categories]},
                expected_impact={
                    "expected_cash_release": _round(sum(c.overstock_amount for c in top_categories) * release_rate)
                },
                requires_human_approval=severity == Severity.P0,
                source_risk_event_id=risk_events[0].risk_event_id,
            )
        ]
        top_names = ", ".join(category.category_name for category in top_categories)
        summary = f"Current global status is {status.value}; top abnormal categories: {top_names}."
        return L1DiagnosisResponse(
            diagnosis_id=f"DIAG-L1-{snapshot}",
            snapshot_id=snapshot,
            status=status,
            severity=severity,
            tags=tags,
            summary=summary,
            total_inventory_value=_round(total_inventory_value),
            corrected_max_value=_round(corrected_max_value),
            global_dii=_round(global_dii),
            top_categories=top_categories,
            risk_events=risk_events,
            action_recommendations=actions,
            next_steps=["DRILL_TO_L2", "RUN_SIMULATION", "SUBMIT_ACTION_AFTER_APPROVAL"],
        )

    def diagnose_l2(
        self,
        category_id: str,
        snapshot_id: str | None = None,
        warehouse_scope: list[str] | None = None,
    ) -> L2DiagnosisResponse:
        """执行 L2 品类诊断。

        Args:
            category_id (str): 品类 ID。
            snapshot_id (str | None): 可选快照 ID。
            warehouse_scope (list[str] | None): 可选仓库范围。

        Returns:
            L2DiagnosisResponse: 品类摘要、下钻 SKU、风险事件和品类级动作建议。
        """
        snapshot = snapshot_id or self.repository.latest_snapshot_id()
        # 1. 复用统一的品类摘要逻辑，保证 L1/L2 指标口径一致。
        category = self._get_category(category_id)
        summary = self._category_summary(category, warehouse_scope or [])
        risk_event = RiskEvent(
            risk_event_id=f"RISK-L2-{category.category_id}-{snapshot}",
            severity=summary.severity,
            risk_type="CATEGORY_STRUCTURAL_RISK",
            target_type="CATEGORY",
            target_id=category.category_id,
            title=f"{category.name} category structure risk",
            evidence=summary.evidence,
            suggested_next_step="DRILL_TO_L3",
            write_back_required=summary.severity in {Severity.P0, Severity.P1},
        )
        drill_down_skus = summary.top_risk_skus[:5]
        actions = []
        # 2. 品类超储时建议先检查补货参数和效期策略。
        if summary.overstock_amount > 0:
            actions.append(
                ActionRecommendation(
                    action_id=f"ACT-L2-PARAM-{category.category_id}-{snapshot}",
                    action_type=ActionType.PARAMETER_ADJUST,
                    severity=summary.severity,
                    title=f"Review replenishment parameters and shelf-life settings for {category.name}",
                    target={"category_id": category.category_id},
                    expected_impact={"overstock_amount_reference": summary.overstock_amount},
                    source_risk_event_id=risk_event.risk_event_id,
                )
            )
        return L2DiagnosisResponse(
            diagnosis_id=f"DIAG-L2-{category.category_id}-{snapshot}",
            snapshot_id=snapshot,
            category=summary,
            drill_down_skus=drill_down_skus,
            risk_events=[risk_event],
            action_recommendations=actions,
            next_steps=["DRILL_TO_L3", "RUN_CATEGORY_WHAT_IF", "SUBMIT_PARAMETER_ACTION"],
        )

    def diagnose_l3(
        self,
        snapshot_id: str | None = None,
        warehouse_scope: list[str] | None = None,
        category_id: str | None = None,
        sku_ids: list[str] | None = None,
    ) -> L3DiagnosisResponse:
        """执行 L3 SKU 诊断。
        Args:
            snapshot_id (str | None): 可选快照 ID。
            warehouse_scope (list[str] | None): 可选仓库范围。
            category_id (str | None): 可选品类过滤。
            sku_ids (list[str] | None): 可选 SKU 过滤。
        Returns:
            L3DiagnosisResponse: SKU 级风险事件、建议动作和进一步调查线索。
        """
        snapshot = snapshot_id or self.repository.latest_snapshot_id()
        # 1. 根据品类和 SKU 入参收缩诊断对象范围。
        sku_scope = set(sku_ids or [])
        skus = self.repository.skus()
        if category_id:
            skus = [sku for sku in skus if sku.category_id == category_id]
        if sku_scope:
            skus = [sku for sku in skus if sku.sku_id in sku_scope]

        categories = {category.category_id: category for category in self.repository.categories()}
        positions = self.repository.inventory_positions(warehouse_scope or [])
        by_sku = self._positions_by_sku(positions)
        risk_events: list[RiskEvent] = []
        actions: list[ActionRecommendation] = []
        investigations: list[dict] = []

        # 2. 对每个 SKU 汇总跨仓库存，判断核心缺货或超储。
        for sku in skus:
            category = categories[sku.category_id]
            sku_positions = by_sku.get(sku.sku_id, [])
            qty = sum(position.qty for position in sku_positions)
            daily_sales_qty = sum(position.daily_sales_qty for position in sku_positions)
            in_transit = sum(position.in_transit_po_qty for position in sku_positions)
            turnover_days = calculate_turnover_days(qty, daily_sales_qty, self.rules, sku=sku, category=category)
            target_days = calculate_target_turnover_days(category, sku)
            overstock_qty = max(qty - target_days * daily_sales_qty, 0.0)
            shortage_qty = max(sku.safety_stock - qty, 0.0) if sku.is_core else 0.0

            # 核心 SKU 低于安全库存时优先生成 P0 缺货风险。
            if shortage_qty > 0:
                event = RiskEvent(
                    risk_event_id=f"RISK-L3-SHORTAGE-{sku.sku_id}-{snapshot}",
                    severity=Severity.P0,
                    risk_type="CORE_SKU_SHORTAGE",
                    target_type="SKU",
                    target_id=sku.sku_id,
                    title=f"{sku.name} core SKU is below safety stock",
                    evidence=[
                        EvidenceItem(metric="qty", value=_round(qty), explanation="Current available inventory."),
                        EvidenceItem(metric="safety_stock", value=sku.safety_stock, explanation="Safety stock."),
                    ],
                    suggested_next_step="DRILL_TO_L4",
                )
                risk_events.append(event)
                actions.append(self._transfer_action_for_sku(snapshot, sku, event, shortage_qty, category))
            # 非缺货时继续判断是否超过目标周转库存。
            elif overstock_qty > 0:
                short_life = is_short_life(sku, self.rules, category)
                severity = (
                    Severity.P0
                    if short_life or is_severe_overstock(turnover_days, target_days, sku, self.rules, category)
                    else Severity.P1
                )
                event = RiskEvent(
                    risk_event_id=f"RISK-L3-OVERSTOCK-{sku.sku_id}-{snapshot}",
                    severity=severity,
                    risk_type="SKU_OVERSTOCK",
                    target_type="SKU",
                    target_id=sku.sku_id,
                    title=f"{sku.name} SKU overstock",
                    evidence=[
                        EvidenceItem(
                            metric="turnover_days", value=_round(turnover_days), explanation="Inventory qty / daily sales qty."
                        ),
                        EvidenceItem(
                            metric="target_days",
                            value=_round(target_days),
                            explanation="Target days adjusted by category role and SKU lifecycle.",
                        ),
                        EvidenceItem(
                            metric="overstock_value",
                            value=_round(overstock_qty * sku.unit_cost),
                            explanation="Inventory value above target level.",
                        ),
                    ],
                    suggested_next_step="DRILL_TO_L4" if not short_life else "DRILL_TO_L5",
                )
                risk_events.append(event)
                action_type = ActionType.PROMO_TASK if short_life else ActionType.STOP_PO
                risk_reduction_rate = float(self.rules.get("benefit.l3_risk_reduction_rate", sku=sku, category=category))
                actions.append(
                    ActionRecommendation(
                        action_id=f"ACT-L3-{action_type.value}-{sku.sku_id}-{snapshot}",
                        action_type=action_type,
                        severity=severity,
                        title=f"{sku.name} {'promotion clearance' if action_type == ActionType.PROMO_TASK else 'PO freeze/reduction'} recommendation",
                        target={"sku_id": sku.sku_id, "overstock_qty": _round(overstock_qty)},
                        expected_impact={"risk_reduction_value": _round(overstock_qty * sku.unit_cost * risk_reduction_rate)},
                        source_risk_event_id=event.risk_event_id,
                    )
                )
            if in_transit > 0:
                # 在途采购是超储诊断的重要解释变量，作为调查线索返回给 agent。
                investigations.append(
                    {
                        "sku_id": sku.sku_id,
                        "sku_name": sku.name,
                        "type": "IN_TRANSIT_PO_CHECK",
                        "in_transit_po_qty": _round(in_transit),
                        "suggested_question": f"What changes if in-transit PO for {sku.name} is frozen?",
                    }
                )

        return L3DiagnosisResponse(
            diagnosis_id=f"DIAG-L3-{snapshot}",
            snapshot_id=snapshot,
            risk_events=sorted(risk_events, key=lambda event: event.severity.value),
            action_recommendations=actions,
            investigations=investigations,
            next_steps=["DRILL_TO_L4_FOR_TRANSFER", "DRILL_TO_L5_FOR_BATCH", "RUN_SKU_SIMULATION"],
        )

    def diagnose_l4(
        self,
        snapshot_id: str | None = None,
        warehouse_scope: list[str] | None = None,
        sku_ids: list[str] | None = None,
    ) -> L4DiagnosisResponse:
        """执行 L4 跨仓调拨诊断。

        Args:
            snapshot_id (str | None): 可选快照 ID。
            warehouse_scope (list[str] | None): 可选仓库范围。
            sku_ids (list[str] | None): 可选 SKU 过滤。

        Returns:
            L4DiagnosisResponse: 调拨方案、风险事件和动作建议。
        """
        snapshot = snapshot_id or self.repository.latest_snapshot_id()
        # 1. 选择需要参与调拨分析的 SKU 和库存位置。
        skus = self.repository.skus()
        sku_scope = set(sku_ids or [])
        if sku_scope:
            skus = [sku for sku in skus if sku.sku_id in sku_scope]
        categories = {category.category_id: category for category in self.repository.categories()}
        positions = self.repository.inventory_positions(warehouse_scope or [])
        plans: list[TransferPlan] = []
        actions: list[ActionRecommendation] = []

        # 2. 对每个 SKU 寻找一个高库存仓和一个低库存仓，形成简化调拨候选。
        for sku in skus:
            category = categories[sku.category_id]
            sku_positions = [position for position in positions if position.sku_id == sku.sku_id]
            if len(sku_positions) < 2:
                continue
            target_days = calculate_target_turnover_days(category, sku)
            high = sorted(
                sku_positions,
                key=lambda position: position.qty - (target_days * position.daily_sales_qty),
                reverse=True,
            )[0]
            low = sorted(
                sku_positions,
                key=lambda position: position.qty - (sku.reorder_point or sku.safety_stock),
            )[0]
            high_excess = high.qty - max(sku.safety_stock, target_days * high.daily_sales_qty)
            low_gap = max(sku.reorder_point - low.qty, 0)
            if high.warehouse_id == low.warehouse_id or high_excess <= 0 or low_gap <= 0:
                continue
            qty = min(high_excess, low_gap)
            if qty <= 0:
                continue
            # 3. 只有净收益为正的调拨候选才进入方案列表。
            economics = calculate_transfer_net_benefit(qty, sku, self.rules, category)
            if economics.net_benefit <= 0:
                continue
            plan = TransferPlan(
                plan_id=f"TR-{sku.sku_id}-{high.warehouse_id}-{low.warehouse_id}-{snapshot}",
                sku_id=sku.sku_id,
                sku_name=sku.name,
                from_warehouse_id=high.warehouse_id,
                to_warehouse_id=low.warehouse_id,
                quantity=_round(qty),
                net_benefit=_round(economics.net_benefit),
                hours_to_complete=calculate_transfer_hours(high.warehouse_id, self.rules),
                checks=[
                    "Source inventory remains above safety stock after transfer",
                    "Destination inventory is below ROP gap",
                    "Net benefit is positive",
                ],
                need_l5_check=needs_l5_check(sku, self.rules, category),
            )
            plans.append(plan)
            actions.append(
                ActionRecommendation(
                    action_id=f"ACT-L4-TRANSFER-{sku.sku_id}-{snapshot}",
                    action_type=ActionType.TRANSFER,
                    severity=Severity.P0 if sku.is_core else Severity.P1,
                    title=f"{sku.name} {high.warehouse_id}->{low.warehouse_id} transfer recommendation",
                    target=plan.model_dump(),
                    expected_impact={"net_benefit": plan.net_benefit, "risk_removed": True},
                    requires_human_approval=True,
                )
            )

        risk_events = [
            RiskEvent(
                risk_event_id=f"RISK-L4-TRANSFER-{plan.sku_id}-{snapshot}",
                severity=Severity.P0 if plan.need_l5_check else Severity.P1,
                risk_type="WAREHOUSE_IMBALANCE",
                target_type="WAREHOUSE",
                target_id=f"{plan.from_warehouse_id}->{plan.to_warehouse_id}",
                title=f"{plan.sku_name} has an inter-warehouse balancing opportunity",
                evidence=[
                    EvidenceItem(metric="quantity", value=plan.quantity, explanation="Recommended transfer quantity."),
                    EvidenceItem(metric="net_benefit", value=plan.net_benefit, explanation="Transfer net benefit."),
                ],
                suggested_next_step="DRILL_TO_L5" if plan.need_l5_check else "SUBMIT_ACTION",
            )
            for plan in plans
        ]
        return L4DiagnosisResponse(
            diagnosis_id=f"DIAG-L4-{snapshot}",
            snapshot_id=snapshot,
            transfer_plans=plans,
            risk_events=risk_events,
            action_recommendations=actions,
            next_steps=["RUN_TRANSFER_SIMULATION", "DRILL_TO_L5_IF_SHORT_SHELF_LIFE", "SUBMIT_ACTION"],
        )

    def diagnose_l5(
        self,
        snapshot_id: str | None = None,
        sku_ids: list[str] | None = None,
        warehouse_ids: list[str] | None = None,
    ) -> L5DiagnosisResponse:
        """执行 L5 批次级效期诊断。

        Args:
            snapshot_id (str | None): 可选快照 ID。
            sku_ids (list[str] | None): 可选 SKU 过滤。
            warehouse_ids (list[str] | None): 可选仓库过滤。

        Returns:
            L5DiagnosisResponse: 批次修正建议和促销/清结动作。
        """
        snapshot = snapshot_id or self.repository.latest_snapshot_id()
        # 1. 读取批次并准备 SKU/品类映射，批次判断需要商品成本和规则上下文。
        sku_map = {sku.sku_id: sku for sku in self.repository.skus()}
        category_map = {category.category_id: category for category in self.repository.categories()}
        lots = self.repository.batch_lots(sku_ids or [], warehouse_ids or [])
        corrections: list[BatchCorrection] = []
        actions: list[ActionRecommendation] = []
        for lot in lots:
            sku = sku_map[lot.sku_id]
            category = category_map[sku.category_id]
            # 2. 计算批次售罄概率和潜在损失量。
            probability = calculate_sell_through_probability(lot, self.rules, sku=sku, category=category)
            expected_loss_qty = calculate_expected_loss_qty(lot, probability)
            if requires_batch_disposition(lot, probability, self.rules, sku=sku, category=category):
                # 3. 低售罄概率或临期批次需要进入促销/报损风险处置。
                action: Literal["PROMOTION", "WRITE_OFF_RISK"] = (
                    "PROMOTION" if lot.remaining_days > 0 else "WRITE_OFF_RISK"
                )
                recommendation = recommend_batch_disposition(lot, probability, self.rules, sku=sku, category=category)
                correction = BatchCorrection(
                    correction_id=f"BC-{lot.batch_id}-{snapshot}",
                    sku_id=lot.sku_id,
                    warehouse_id=lot.warehouse_id,
                    batch_id=lot.batch_id,
                    action=action,
                    remaining_days=lot.remaining_days,
                    sell_through_probability=_round(probability, 4),
                    expected_loss_qty=_round(expected_loss_qty),
                    recommendation=recommendation,
                )
                corrections.append(correction)
                loss_reduction = float(self.rules.get("benefit.l5_promo_loss_reduction", sku=sku, category=category))
                recovered_rate = float(self.rules.get("benefit.l5_recovered_value_rate", sku=sku, category=category))
                actions.append(
                    ActionRecommendation(
                        action_id=f"ACT-L5-PROMO-{lot.batch_id}-{snapshot}",
                        action_type=ActionType.PROMO_TASK,
                        severity=Severity.P0
                        if lot.remaining_days <= int(self.rules.get("batch.critical_days", sku=sku, category=category))
                        else Severity.P1,
                        title=f"{sku.name} {lot.warehouse_id} batch promotion/clearance recommendation",
                        target=correction.model_dump(),
                        expected_impact={
                            "expected_loss_qty_before": _round(expected_loss_qty),
                            "expected_loss_qty_after": _round(expected_loss_qty * loss_reduction),
                            "recovered_value": _round(expected_loss_qty * sku.unit_cost * recovered_rate),
                        },
                    )
                )
            elif not is_fefo_compliant(lot, self.rules, sku=sku):
                # 4. 不满足 FEFO 的批次不建议跨仓调拨，只加入白名单修正建议。
                corrections.append(
                    BatchCorrection(
                        correction_id=f"BC-{lot.batch_id}-{snapshot}",
                        sku_id=lot.sku_id,
                        warehouse_id=lot.warehouse_id,
                        batch_id=lot.batch_id,
                        action="TRANSFER_WHITELIST",
                        remaining_days=lot.remaining_days,
                        sell_through_probability=_round(probability, 4),
                        expected_loss_qty=_round(expected_loss_qty),
                        recommendation=(
                            "Eligible for transfer whitelist; keep older batches prioritized for local FEFO outbound."
                        ),
                    )
                )
        return L5DiagnosisResponse(
            diagnosis_id=f"DIAG-L5-{snapshot}",
            snapshot_id=snapshot,
            corrections=corrections,
            action_recommendations=actions,
            next_steps=["RUN_BATCH_SIMULATION", "SUBMIT_PROMOTION_ACTION", "SEND_CORRECTION_BACK_TO_L4"],
        )

    def run_simulation(
        self,
        scenario_type: str,
        snapshot_id: str | None = None,
        assumptions: dict | None = None,
        sku_ids: list[str] | None = None,
    ) -> SimulationResponse:
        """执行简单 what-if 模拟。

        Args:
            scenario_type (str): 场景类型，例如 combined。
            snapshot_id (str | None): 可选快照 ID。
            assumptions (dict | None): 模拟假设，如 horizon_days、discount。
            sku_ids (list[str] | None): 可选 SKU 范围。

        Returns:
            SimulationResponse: 三种处理方案的比较表和推荐结论。
        """
        snapshot = snapshot_id or self.repository.latest_snapshot_id()
        # 1. 复用 L3/L4 结果作为模拟输入，保证模拟口径与诊断口径一致。
        assumptions = assumptions or {}
        horizon_days = float(assumptions.get("horizon_days", self.rules.get("sim.default_horizon_days")))
        discount = float(assumptions.get("discount", self.rules.get("sim.default_discount")))
        l3 = self.diagnose_l3(snapshot_id=snapshot, sku_ids=sku_ids or [])
        risk_value = sum(
            float(next((e.value for e in event.evidence if e.metric == "overstock_value"), 0) or 0)
            for event in l3.risk_events
        )
        normalization_days = float(self.rules.get("sim.loss_normalization_days"))
        max_rate = float(self.rules.get("sim.promo_recovery_max_rate"))
        cap = float(self.rules.get("sim.promo_recovery_cap"))
        floor = float(self.rules.get("sim.promo_recovery_floor"))
        transfer_unit_benefit = float(self.rules.get("sim.transfer_unit_benefit"))
        no_action_loss = risk_value * min(horizon_days / normalization_days, 1.0)
        # 2. 估算促销恢复和调拨收益，形成 A/B/C 方案比较。
        promo_recovery = no_action_loss * max(min(max_rate - discount, cap), floor)
        transfer_benefit = len(self.diagnose_l4(snapshot_id=snapshot, sku_ids=sku_ids or []).transfer_plans) * transfer_unit_benefit
        comparison_table: list[dict[str, Any]] = [
            {"方案": "A-不处理", "预计损失": _round(no_action_loss), "净收益": _round(-no_action_loss), "风险": "高"},
            {
                "方案": "B-促销清结",
                "预计损失": _round(no_action_loss - promo_recovery),
                "净收益": _round(promo_recovery),
                "风险": "中",
            },
            {
                "方案": "C-调拨补位",
                "预计损失": _round(max(no_action_loss - transfer_benefit, 0)),
                "净收益": _round(transfer_benefit),
                "风险": "低",
            },
        ]
        best = max(comparison_table, key=lambda row: float(row["净收益"]))
        return SimulationResponse(
            simulation_id=f"SIM-{scenario_type.upper()}-{snapshot}",
            snapshot_id=snapshot,
            scenario_type=scenario_type,
            recommendation=f"推荐{best['方案']}，预计净收益{best['净收益']}元。",
            comparison_table=comparison_table,
            result_json={
                "horizon_days": horizon_days,
                "discount": discount,
                "risk_event_count": len(l3.risk_events),
                "assumptions": assumptions,
            },
        )

    def _category_summary(self, category: Category, warehouse_scope: list[str]) -> CategorySummary:
        skus = [sku for sku in self.repository.skus() if sku.category_id == category.category_id]
        sku_map = {sku.sku_id: sku for sku in skus}
        positions = [
            position for position in self.repository.inventory_positions(warehouse_scope) if position.sku_id in sku_map
        ]
        by_sku = self._positions_by_sku(positions)
        inventory_value = 0.0
        daily_cost = 0.0
        lifecycle_coeffs = []
        top_risk_skus: list[dict[str, Any]] = []
        core_total = 0
        core_shortage = 0
        longtail_backlog_value = 0.0
        longtail_class = str(self.rules.get("longtail.abc_class", category=category))

        for sku in skus:
            sku_positions = by_sku.get(sku.sku_id, [])
            qty = sum(position.qty for position in sku_positions)
            daily_sales_qty = sum(position.daily_sales_qty for position in sku_positions)
            sku_value = qty * sku.unit_cost
            sku_daily_cost = daily_sales_qty * sku.unit_cost
            turnover_days = calculate_turnover_days(qty, daily_sales_qty, self.rules, sku=sku, category=category)
            target_days = calculate_target_turnover_days(category, sku)
            overstock_qty = max(qty - target_days * daily_sales_qty, 0.0)
            overstock_value = overstock_qty * sku.unit_cost
            inventory_value += sku_value
            daily_cost += sku_daily_cost
            lifecycle_coeffs.append(sku.lifecycle_coeff)
            if sku.is_core:
                core_total += 1
                if qty < sku.safety_stock:
                    core_shortage += 1
            if sku.abc_class == longtail_class and overstock_value > 0:
                longtail_backlog_value += overstock_value
            if overstock_value > 0 or (sku.is_core and qty < sku.safety_stock):
                risk_type = "CORE_SHORTAGE" if sku.is_core and qty < sku.safety_stock else "LONGTAIL_OVERSTOCK"
                top_risk_skus.append(
                    {
                        "sku_id": sku.sku_id,
                        "sku_name": sku.name,
                        "risk_type": risk_type,
                        "severity": "P0" if risk_type == "CORE_SHORTAGE" or is_short_life(sku, self.rules, category) else "P1",
                        "turnover_days": _round(turnover_days),
                        "overstock_value": _round(overstock_value),
                        "evidence": [
                            f"lifecycle={sku.lifecycle}",
                            f"ABC={sku.abc_class}",
                            f"turnover_days={_round(turnover_days)}",
                        ],
                    }
                )

        actual_turnover_days = inventory_value / daily_cost if daily_cost else 0.0
        lifecycle_coeff = mean(lifecycle_coeffs) if lifecycle_coeffs else 1.0
        corrected_target_days = category.target_turnover_days * category.role_coeff * lifecycle_coeff
        dii = calculate_dii(actual_turnover_days, corrected_target_days, self.rules, category=category)
        target_value = corrected_target_days * daily_cost
        overstock_amount = max(inventory_value - target_value, 0.0)
        core_sku_shortage_rate = core_shortage / core_total if core_total else 0.0
        severity = self._severity_for_category(dii, core_sku_shortage_rate, skus, category)
        status = self._status_for_category(overstock_amount, core_sku_shortage_rate, skus, category)
        top_risk_skus.sort(key=lambda row: float(row["overstock_value"]), reverse=True)
        evidence = [
            EvidenceItem(metric="dii", value=_round(dii), explanation="Actual turnover days / target turnover days * 100."),
            EvidenceItem(
                metric="actual_turnover_days", value=_round(actual_turnover_days), explanation="Inventory value / daily sales cost."
            ),
            EvidenceItem(
                metric="overstock_amount", value=_round(overstock_amount), explanation="Inventory value above corrected target level."
            ),
            EvidenceItem(
                metric="core_sku_shortage_rate",
                value=_round(core_sku_shortage_rate, 4),
                explanation="Share of core SKUs below safety stock.",
            ),
        ]
        if any(is_short_life(sku, self.rules, category) for sku in skus):
            evidence.append(
                EvidenceItem(metric="perishable_scope", value=True, explanation="Contains short shelf-life SKUs requiring L5 batch check.")
            )
        return CategorySummary(
            category_id=category.category_id,
            category_name=category.name,
            status=status,
            severity=severity,
            dii=_round(dii),
            actual_turnover_days=_round(actual_turnover_days),
            target_turnover_days=_round(corrected_target_days),
            overstock_amount=_round(overstock_amount),
            inventory_value=_round(inventory_value),
            core_sku_shortage_rate=_round(core_sku_shortage_rate, 4),
            longtail_backlog_value=_round(longtail_backlog_value),
            top_risk_skus=top_risk_skus[:5],
            evidence=evidence,
        )

    def _get_category(self, category_id: str) -> Category:
        for category in self.repository.categories():
            if category.category_id == category_id:
                return category
        raise ValueError(f"Unknown category_id: {category_id}")

    def _global_corrected_max_value(self, warehouse_scope: list[str]) -> float:
        """按品类目标周转与最大库存倍率计算全局库存上限。"""
        total = 0.0
        categories = {category.category_id: category for category in self.repository.categories()}
        sku_map = {sku.sku_id: sku for sku in self.repository.skus()}
        positions = self.repository.inventory_positions(warehouse_scope)
        for position in positions:
            sku = sku_map[position.sku_id]
            category = categories[sku.category_id]
            total += (
                position.daily_sales_qty
                * sku.unit_cost
                * category.target_turnover_days
                * category.max_inventory_multiplier
            )
        return total

    def _global_daily_cost(self, warehouse_scope: list[str]) -> float:
        """按诊断范围汇总每日销售成本，用于估算全局 DII。"""
        sku_map = {sku.sku_id: sku for sku in self.repository.skus()}
        return sum(
            position.daily_sales_qty * sku_map[position.sku_id].unit_cost
            for position in self.repository.inventory_positions(warehouse_scope)
        )

    @staticmethod
    def _positions_by_sku(positions: list[InventoryPosition]) -> dict[str, list[InventoryPosition]]:
        """将库存位置按 SKU 聚合，减少诊断循环中的重复过滤。"""
        grouped: dict[str, list[InventoryPosition]] = defaultdict(list)
        for position in positions:
            grouped[position.sku_id].append(position)
        return grouped

    def _severity_for_category(
        self,
        dii: float,
        core_sku_shortage_rate: float,
        skus: list[Sku],
        category: Category,
    ) -> Severity:
        # 核心 SKU 缺货和短保过量库存优先判为最高风险。
        if core_sku_shortage_rate > 0 or (
            dii >= float(self.rules.get("grade.category.dii_p0", category=category))
            and any(is_short_life(sku, self.rules, category) for sku in skus)
        ):
            return Severity.P0
        if dii >= float(self.rules.get("grade.category.dii_p1", category=category)):
            return Severity.P1
        if dii >= float(self.rules.get("grade.category.dii_p2", category=category)):
            return Severity.P2
        return Severity.P3

    def _status_for_category(
        self,
        overstock_amount: float,
        core_sku_shortage_rate: float,
        skus: list[Sku],
        category: Category,
    ) -> DiagnosisStatus:
        """根据过量库存、核心缺货和短保属性生成品类诊断状态。"""
        if overstock_amount > 0 and core_sku_shortage_rate > 0:
            return DiagnosisStatus.STRUCTURAL_IMBALANCE
        if any(is_short_life(sku, self.rules, category) for sku in skus) and overstock_amount > 0:
            return DiagnosisStatus.PERISHABILITY_RISK
        if overstock_amount > 0:
            return DiagnosisStatus.OVERSTOCK
        if core_sku_shortage_rate > 0:
            return DiagnosisStatus.SHORTAGE_RISK
        return DiagnosisStatus.HEALTHY

    def _transfer_action_for_sku(
        self,
        snapshot: str,
        sku: Sku,
        event: RiskEvent,
        shortage_qty: float,
        category: Category,
    ) -> ActionRecommendation:
        # 短缺损失率来自规则中心，方便后续按品类或 SKU 做覆盖。
        shortage_loss_rate = float(self.rules.get("transfer.shortage_loss_rate", sku=sku, category=category))
        return ActionRecommendation(
            action_id=f"ACT-L3-TRANSFER-{sku.sku_id}-{snapshot}",
            action_type=ActionType.TRANSFER,
            severity=Severity.P0,
            title=f"{sku.name} core shortage transfer replenishment recommendation",
            target={"sku_id": sku.sku_id, "shortage_qty": _round(shortage_qty)},
            expected_impact={"avoid_shortage_loss": _round(shortage_qty * sku.unit_cost * shortage_loss_rate)},
            source_risk_event_id=event.risk_event_id,
        )
