"""
诊断服务的实现，用于分析库存数据并生成诊断报告和操作建议。
1. 诊断服务提供了多级诊断功能，从全局库存状态（L1）到具体SKU的批次效期分析（L5）。
2. 诊断结果包括风险事件、操作建议和下一步操作指引，帮助用户优化库存管理。"""
from __future__ import annotations

from collections import defaultdict
from math import exp
from statistics import mean

from .models import (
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
from .repository import BatchLot, Category, GraphRepository, InventoryPosition, Sku


def _round(value: float, digits: int = 2) -> float:
    # 将浮点数四舍五入到指定的小数位数，默认保留两位小数。
    return round(float(value), digits)


# TODO: 诊断服务的核心实现
# 1. DiagnosisService 类提供了库存诊断的核心功能。
# 2. 它依赖于 GraphRepository 来获取库存数据、SKU 信息和品类信息。
# 3. 该服务实现了从全局库存状态诊断（L1）到具体SKU批次效期分析（L5）的多级诊断功能。
# 4. 每个诊断级别返回相应的诊断响应对象，包括风险事件、操作建议和下一步操作指引。
class DiagnosisService:
    def __init__(self, repository: GraphRepository) -> None:
        self.repository = repository

    def latest_snapshot(self) -> dict:
        return {
            "snapshot_id": self.repository.latest_snapshot_id(),
            "status": "READY",
            "source": self.repository.__class__.__name__,
        }

    def diagnose_l1(
        self, snapshot_id: str | None = None, warehouse_scope: list[str] | None = None
    ) -> L1DiagnosisResponse:
        snapshot = snapshot_id or self.repository.latest_snapshot_id()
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
            category for category in categories if any("短保" in evidence.explanation for evidence in category.evidence)
        ]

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
                title=f"全局库存状态：{status.value}",
                evidence=[
                    EvidenceItem(
                        metric="total_inventory_value",
                        value=_round(total_inventory_value),
                        explanation="当前诊断范围内库存金额汇总",
                    ),
                    EvidenceItem(
                        metric="global_dii",
                        value=_round(global_dii),
                        explanation="全局库存金额 / 近似日均销售成本",
                    ),
                ],
                suggested_next_step="DRILL_TO_L2",
                write_back_required=severity in {Severity.P0, Severity.P1},
            )
        ]
        actions = [
            ActionRecommendation(
                action_id=f"ACT-L1-DRILL-{snapshot}",
                action_type=ActionType.PARAMETER_ADJUST,
                severity=severity,
                title="下钻异常品类并生成压降动作包",
                target={"level": "L2", "category_ids": [category.category_id for category in top_categories]},
                expected_impact={
                    "expected_cash_release": _round(sum(c.overstock_amount for c in top_categories) * 0.35)
                },
                requires_human_approval=severity == Severity.P0,
                source_risk_event_id=risk_events[0].risk_event_id,
            )
        ]
        summary = (
            f"当前为{status.value}，TOP异常品类为{'、'.join(category.category_name for category in top_categories)}。"
        )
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
        snapshot = snapshot_id or self.repository.latest_snapshot_id()
        category = self._get_category(category_id)
        summary = self._category_summary(category, warehouse_scope or [])
        risk_event = RiskEvent(
            risk_event_id=f"RISK-L2-{category.category_id}-{snapshot}",
            severity=summary.severity,
            risk_type="CATEGORY_STRUCTURAL_RISK",
            target_type="CATEGORY",
            target_id=category.category_id,
            title=f"{category.name}品类结构风险",
            evidence=summary.evidence,
            suggested_next_step="DRILL_TO_L3",
            write_back_required=summary.severity in {Severity.P0, Severity.P1},
        )
        drill_down_skus = summary.top_risk_skus[:5]
        actions = []
        if summary.overstock_amount > 0:
            actions.append(
                ActionRecommendation(
                    action_id=f"ACT-L2-PARAM-{category.category_id}-{snapshot}",
                    action_type=ActionType.PARAMETER_ADJUST,
                    severity=summary.severity,
                    title=f"复核{category.name}补货参数与生命周期配置",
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
        snapshot = snapshot_id or self.repository.latest_snapshot_id()
        sku_scope = set(sku_ids or [])
        skus = self.repository.skus()
        if category_id:
            skus = [sku for sku in skus if sku.category_id == category_id]
        if sku_scope:
            skus = [sku for sku in skus if sku.sku_id in sku_scope]

        positions = self.repository.inventory_positions(warehouse_scope or [])
        by_sku = self._positions_by_sku(positions)
        risk_events: list[RiskEvent] = []
        actions: list[ActionRecommendation] = []
        investigations: list[dict] = []

        for sku in skus:
            sku_positions = by_sku.get(sku.sku_id, [])
            qty = sum(position.qty for position in sku_positions)
            daily_sales_qty = sum(position.daily_sales_qty for position in sku_positions)
            in_transit = sum(position.in_transit_po_qty for position in sku_positions)
            turnover_days = qty / daily_sales_qty if daily_sales_qty else 999.0
            target_days = self._target_days_for_sku(sku)
            overstock_qty = max(qty - target_days * daily_sales_qty, 0.0)
            shortage_qty = max(sku.safety_stock - qty, 0.0) if sku.is_core else 0.0

            if shortage_qty > 0:
                event = RiskEvent(
                    risk_event_id=f"RISK-L3-SHORTAGE-{sku.sku_id}-{snapshot}",
                    severity=Severity.P0,
                    risk_type="CORE_SKU_SHORTAGE",
                    target_type="SKU",
                    target_id=sku.sku_id,
                    title=f"{sku.name}核心SKU低于安全库存",
                    evidence=[
                        EvidenceItem(metric="qty", value=_round(qty), explanation="当前可用库存"),
                        EvidenceItem(metric="safety_stock", value=sku.safety_stock, explanation="安全库存阈值"),
                    ],
                    suggested_next_step="DRILL_TO_L4",
                )
                risk_events.append(event)
                actions.append(self._transfer_action_for_sku(snapshot, sku, event, shortage_qty))
            elif overstock_qty > 0:
                severity = Severity.P0 if sku.shelf_life_days <= 10 or turnover_days > target_days * 8 else Severity.P1
                event = RiskEvent(
                    risk_event_id=f"RISK-L3-OVERSTOCK-{sku.sku_id}-{snapshot}",
                    severity=severity,
                    risk_type="SKU_OVERSTOCK",
                    target_type="SKU",
                    target_id=sku.sku_id,
                    title=f"{sku.name}SKU超储",
                    evidence=[
                        EvidenceItem(
                            metric="turnover_days", value=_round(turnover_days), explanation="库存量 / 日均销量"
                        ),
                        EvidenceItem(
                            metric="target_days",
                            value=_round(target_days),
                            explanation="按品类角色与生命周期修正后的目标天数",
                        ),
                        EvidenceItem(
                            metric="overstock_value",
                            value=_round(overstock_qty * sku.unit_cost),
                            explanation="超出目标水位的库存金额",
                        ),
                    ],
                    suggested_next_step="DRILL_TO_L4" if sku.shelf_life_days > 10 else "DRILL_TO_L5",
                )
                risk_events.append(event)
                action_type = ActionType.PROMO_TASK if sku.shelf_life_days <= 10 else ActionType.STOP_PO
                actions.append(
                    ActionRecommendation(
                        action_id=f"ACT-L3-{action_type.value}-{sku.sku_id}-{snapshot}",
                        action_type=action_type,
                        severity=severity,
                        title=f"{sku.name}{'促销清仓' if action_type == ActionType.PROMO_TASK else '冻结/减少在途采购'}建议",
                        target={"sku_id": sku.sku_id, "overstock_qty": _round(overstock_qty)},
                        expected_impact={"risk_reduction_value": _round(overstock_qty * sku.unit_cost * 0.45)},
                        source_risk_event_id=event.risk_event_id,
                    )
                )
            if in_transit > 0:
                investigations.append(
                    {
                        "sku_id": sku.sku_id,
                        "sku_name": sku.name,
                        "type": "IN_TRANSIT_PO_CHECK",
                        "in_transit_po_qty": _round(in_transit),
                        "suggested_question": f"如果冻结{sku.name}在途PO会怎样？",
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
        snapshot = snapshot_id or self.repository.latest_snapshot_id()
        skus = self.repository.skus()
        sku_scope = set(sku_ids or [])
        if sku_scope:
            skus = [sku for sku in skus if sku.sku_id in sku_scope]
        positions = self.repository.inventory_positions(warehouse_scope or [])
        plans: list[TransferPlan] = []
        actions: list[ActionRecommendation] = []

        for sku in skus:
            sku_positions = [position for position in positions if position.sku_id == sku.sku_id]
            if len(sku_positions) < 2:
                continue
            target_days = self._target_days_for_sku(sku)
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
            transport_cost = qty * sku.unit_cost * 0.04
            avoided_shortage_loss = qty * sku.unit_cost * 0.22
            net_benefit = avoided_shortage_loss - transport_cost
            if net_benefit <= 0:
                continue
            plan = TransferPlan(
                plan_id=f"TR-{sku.sku_id}-{high.warehouse_id}-{low.warehouse_id}-{snapshot}",
                sku_id=sku.sku_id,
                sku_name=sku.name,
                from_warehouse_id=high.warehouse_id,
                to_warehouse_id=low.warehouse_id,
                quantity=_round(qty),
                net_benefit=_round(net_benefit),
                hours_to_complete=8.0 if high.warehouse_id in {"SH001", "NJ001"} else 12.0,
                checks=[
                    "调出后库存高于安全库存",
                    "调入仓存在ROP缺口",
                    "净收益为正",
                ],
                need_l5_check=sku.shelf_life_days <= 90,
            )
            plans.append(plan)
            actions.append(
                ActionRecommendation(
                    action_id=f"ACT-L4-TRANSFER-{sku.sku_id}-{snapshot}",
                    action_type=ActionType.TRANSFER,
                    severity=Severity.P0 if sku.is_core else Severity.P1,
                    title=f"{sku.name}{high.warehouse_id}->{low.warehouse_id}调拨建议",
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
                title=f"{plan.sku_name}存在仓间补位机会",
                evidence=[
                    EvidenceItem(metric="quantity", value=plan.quantity, explanation="建议调拨数量"),
                    EvidenceItem(metric="net_benefit", value=plan.net_benefit, explanation="调拨净收益"),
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
        snapshot = snapshot_id or self.repository.latest_snapshot_id()
        sku_map = {sku.sku_id: sku for sku in self.repository.skus()}
        lots = self.repository.batch_lots(sku_ids or [], warehouse_ids or [])
        corrections: list[BatchCorrection] = []
        actions: list[ActionRecommendation] = []
        for lot in lots:
            sku = sku_map[lot.sku_id]
            probability = self._sell_through_probability(lot)
            expected_loss_qty = max(lot.qty * (1 - probability), 0.0)
            if lot.remaining_days <= 3 or probability < 0.5:
                action = "PROMOTION" if lot.remaining_days > 0 else "WRITE_OFF_RISK"
                recommendation = self._batch_recommendation(lot, probability)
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
                actions.append(
                    ActionRecommendation(
                        action_id=f"ACT-L5-PROMO-{lot.batch_id}-{snapshot}",
                        action_type=ActionType.PROMO_TASK,
                        severity=Severity.P0 if lot.remaining_days <= 3 else Severity.P1,
                        title=f"{sku.name}{lot.warehouse_id}批次促销/清仓建议",
                        target=correction.model_dump(),
                        expected_impact={
                            "expected_loss_qty_before": _round(expected_loss_qty),
                            "expected_loss_qty_after": _round(expected_loss_qty * 0.4),
                            "recovered_value": _round(expected_loss_qty * sku.unit_cost * 0.6),
                        },
                    )
                )
            elif lot.fefo_rank > 1:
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
                        recommendation="可作为调拨白名单批次，保留更老批次在本仓优先FEFO出库",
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
        snapshot = snapshot_id or self.repository.latest_snapshot_id()
        assumptions = assumptions or {}
        horizon_days = float(assumptions.get("horizon_days", 7))
        discount = float(assumptions.get("discount", 0.7))
        l3 = self.diagnose_l3(snapshot_id=snapshot, sku_ids=sku_ids or [])
        risk_value = sum(
            float(next((e.value for e in event.evidence if e.metric == "overstock_value"), 0) or 0)
            for event in l3.risk_events
        )
        no_action_loss = risk_value * min(horizon_days / 14.0, 1.0)
        promo_recovery = no_action_loss * max(min(1.2 - discount, 0.8), 0.1)
        transfer_benefit = len(self.diagnose_l4(snapshot_id=snapshot, sku_ids=sku_ids or []).transfer_plans) * 3200
        comparison_table = [
            {"方案": "A-不处理", "预计损失": _round(no_action_loss), "净收益": _round(-no_action_loss), "风险": "高"},
            {
                "方案": "B-促销清仓",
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
        best = max(comparison_table, key=lambda row: row["净收益"])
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

    # 注释：计算品类摘要信息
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
        top_risk_skus = []
        core_total = 0
        core_shortage = 0
        longtail_backlog_value = 0.0

        for sku in skus:
            sku_positions = by_sku.get(sku.sku_id, [])
            qty = sum(position.qty for position in sku_positions)
            daily_sales_qty = sum(position.daily_sales_qty for position in sku_positions)
            sku_value = qty * sku.unit_cost
            sku_daily_cost = daily_sales_qty * sku.unit_cost
            turnover_days = qty / daily_sales_qty if daily_sales_qty else 999.0
            target_days = category.target_turnover_days * category.role_coeff * sku.lifecycle_coeff
            overstock_qty = max(qty - target_days * daily_sales_qty, 0.0)
            overstock_value = overstock_qty * sku.unit_cost
            inventory_value += sku_value
            daily_cost += sku_daily_cost
            lifecycle_coeffs.append(sku.lifecycle_coeff)
            if sku.is_core:
                core_total += 1
                if qty < sku.safety_stock:
                    core_shortage += 1
            if sku.abc_class == "C" and overstock_value > 0:
                longtail_backlog_value += overstock_value
            if overstock_value > 0 or (sku.is_core and qty < sku.safety_stock):
                risk_type = "CORE_SHORTAGE" if sku.is_core and qty < sku.safety_stock else "LONGTAIL_OVERSTOCK"
                top_risk_skus.append(
                    {
                        "sku_id": sku.sku_id,
                        "sku_name": sku.name,
                        "risk_type": risk_type,
                        "severity": "P0" if risk_type == "CORE_SHORTAGE" or sku.shelf_life_days <= 10 else "P1",
                        "turnover_days": _round(turnover_days),
                        "overstock_value": _round(overstock_value),
                        "evidence": [
                            f"生命周期={sku.lifecycle}",
                            f"ABC={sku.abc_class}",
                            f"周转={_round(turnover_days)}天",
                        ],
                    }
                )

        actual_turnover_days = inventory_value / daily_cost if daily_cost else 0.0
        lifecycle_coeff = mean(lifecycle_coeffs) if lifecycle_coeffs else 1.0
        corrected_target_days = category.target_turnover_days * category.role_coeff * lifecycle_coeff
        dii = (actual_turnover_days / corrected_target_days) * 100 if corrected_target_days else 0.0
        target_value = corrected_target_days * daily_cost
        overstock_amount = max(inventory_value - target_value, 0.0)
        core_sku_shortage_rate = core_shortage / core_total if core_total else 0.0
        severity = self._severity_for_category(dii, core_sku_shortage_rate, skus)
        status = self._status_for_category(overstock_amount, core_sku_shortage_rate, skus)
        top_risk_skus.sort(key=lambda row: row["overstock_value"], reverse=True)
        evidence = [
            EvidenceItem(metric="dii", value=_round(dii), explanation="实际周转天数 / 修正目标周转天数 * 100"),
            EvidenceItem(
                metric="actual_turnover_days", value=_round(actual_turnover_days), explanation="库存金额 / 日均销售成本"
            ),
            EvidenceItem(
                metric="overstock_amount", value=_round(overstock_amount), explanation="库存金额超过修正目标水位的金额"
            ),
            EvidenceItem(
                metric="core_sku_shortage_rate",
                value=_round(core_sku_shortage_rate, 4),
                explanation="核心SKU低于安全库存的比例",
            ),
        ]
        if any(sku.shelf_life_days <= 10 for sku in skus):
            evidence.append(
                EvidenceItem(metric="perishable_scope", value=True, explanation="包含短保SKU，需在L5穿透批次效期")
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

    # 根据 category_id 获取 Category 对象，如果不存在则抛出 ValueError
    def _get_category(self, category_id: str) -> Category:
        for category in self.repository.categories():
            if category.category_id == category_id:
                return category
        raise ValueError(f"Unknown category_id: {category_id}")

    # 计算全局修正后的最大库存金额
    def _global_corrected_max_value(self, warehouse_scope: list[str]) -> float:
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

    # 计算全局日均销售成本
    def _global_daily_cost(self, warehouse_scope: list[str]) -> float:
        sku_map = {sku.sku_id: sku for sku in self.repository.skus()}
        return sum(
            position.daily_sales_qty * sku_map[position.sku_id].unit_cost
            for position in self.repository.inventory_positions(warehouse_scope)
        )

    # 将库存位置按 SKU 分组，返回一个字典，键为 SKU ID，值为该 SKU 的库存位置列表
    @staticmethod
    def _positions_by_sku(positions: list[InventoryPosition]) -> dict[str, list[InventoryPosition]]:
        grouped: dict[str, list[InventoryPosition]] = defaultdict(list)
        for position in positions:
            grouped[position.sku_id].append(position)
        return grouped

    # 计算 SKU 的目标周转天数，考虑品类的目标周转天数、角色系数和 SKU 的生命周期系数
    def _target_days_for_sku(self, sku: Sku) -> float:
        category = self._get_category(sku.category_id)
        return category.target_turnover_days * category.role_coeff * sku.lifecycle_coeff

    # 根据 DII、核心 SKU 缺货率和 SKU 列表确定品类的严重性等级
    @staticmethod
    def _severity_for_category(dii: float, core_sku_shortage_rate: float, skus: list[Sku]) -> Severity:
        if core_sku_shortage_rate > 0 or (dii >= 500 and any(sku.shelf_life_days <= 10 for sku in skus)):
            return Severity.P0
        if dii >= 300:
            return Severity.P1
        if dii >= 130:
            return Severity.P2
        return Severity.P3

    # 根据超储金额、核心 SKU 缺货率和 SKU 列表确定品类的诊断状态
    @staticmethod
    def _status_for_category(
        overstock_amount: float,
        core_sku_shortage_rate: float,
        skus: list[Sku],
    ) -> DiagnosisStatus:
        if overstock_amount > 0 and core_sku_shortage_rate > 0:
            return DiagnosisStatus.STRUCTURAL_IMBALANCE
        if any(sku.shelf_life_days <= 10 for sku in skus) and overstock_amount > 0:
            return DiagnosisStatus.PERISHABILITY_RISK
        if overstock_amount > 0:
            return DiagnosisStatus.OVERSTOCK
        if core_sku_shortage_rate > 0:
            return DiagnosisStatus.SHORTAGE_RISK
        return DiagnosisStatus.HEALTHY

    # 计算批次的售完概率，基于剩余天数和库存数量进行估算
    @staticmethod
    def _sell_through_probability(lot: BatchLot) -> float:
        expected_sales = max(lot.remaining_days, 0) * max(lot.qty / 12, 1)
        if lot.qty <= 0:
            return 1.0
        return max(0.0, min(1.0, 1 - exp(-expected_sales / lot.qty)))

    # 根据批次的剩余天数和售完概率生成操作建议
    @staticmethod
    def _batch_recommendation(lot: BatchLot, probability: float) -> str:
        if lot.remaining_days <= 2:
            return "5折清仓并禁止跨仓调拨"
        if probability < 0.3:
            return "7折促销，优先本仓消化"
        return "9折促销并持续监控售完概率"

    # 生成针对 SKU 的调拨操作建议，包含调拨数量和预期影响
    @staticmethod
    def _transfer_action_for_sku(
        snapshot: str,
        sku: Sku,
        event: RiskEvent,
        shortage_qty: float,
    ) -> ActionRecommendation:
        return ActionRecommendation(
            action_id=f"ACT-L3-TRANSFER-{sku.sku_id}-{snapshot}",
            action_type=ActionType.TRANSFER,
            severity=Severity.P0,
            title=f"{sku.name}核心缺货调拨补位建议",
            target={"sku_id": sku.sku_id, "shortage_qty": _round(shortage_qty)},
            expected_impact={"avoid_shortage_loss": _round(shortage_qty * sku.unit_cost * 0.22)},
            source_risk_event_id=event.risk_event_id,
        )
