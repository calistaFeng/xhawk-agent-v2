from __future__ import annotations

from typing import Any, Literal

from inventory_agent.services.diagnosis_service import InventoryDiagnosisService
from ontology.rules import RuleResolver

from ..repository import GraphRepository
from ..schemas import (
    ActionRecommendation,
    ActionType,
    BatchCorrection,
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
    calculate_expected_loss_qty,
    calculate_sell_through_probability,
    calculate_target_turnover_days,
    calculate_transfer_hours,
    calculate_transfer_net_benefit,
    is_fefo_compliant,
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
        self._inventory_diagnosis = InventoryDiagnosisService(repository, self.rules)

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
        """兼容旧 API：L1 诊断由 inventory_agent 接管。"""
        return self._inventory_diagnosis.diagnose_l1(snapshot_id=snapshot_id, warehouse_scope=warehouse_scope)

    def diagnose_l2(
        self,
        category_id: str,
        snapshot_id: str | None = None,
        warehouse_scope: list[str] | None = None,
    ) -> L2DiagnosisResponse:
        """兼容旧 API：L2 诊断由 inventory_agent 接管。"""
        return self._inventory_diagnosis.diagnose_l2(
            category_id=category_id,
            snapshot_id=snapshot_id,
            warehouse_scope=warehouse_scope,
        )

    def diagnose_l3(
        self,
        snapshot_id: str | None = None,
        warehouse_scope: list[str] | None = None,
        category_id: str | None = None,
        sku_ids: list[str] | None = None,
    ) -> L3DiagnosisResponse:
        """兼容旧 API：L3 诊断由 inventory_agent 接管。"""
        return self._inventory_diagnosis.diagnose_l3(
            snapshot_id=snapshot_id,
            warehouse_scope=warehouse_scope,
            category_id=category_id,
            sku_ids=sku_ids,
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
