"""L2 品类结构性根因诊断。

L2 的产品定位是把 L1 的“某个品类值得关注”解释清楚：到底是核心 SKU 缺货、
长尾 SKU 压资金、短保批次恶化，还是品类角色和生命周期参数错配。它不直接执行动作，
而是给 L3、L5、simulation 或 action submit 提供可追溯的下钻目标。
"""

from __future__ import annotations

from collections import defaultdict
from typing import Literal

from app.repository import BatchLot, Category, GraphRepository, InventoryPosition, Sku
from app.schemas import (
    ActionRecommendation,
    ActionType,
    CategorySummary,
    DiagnosisStatus,
    EvidenceItem,
    L1EvidenceChainItem,
    L2DiagnosisResponse,
    L2PerishableDeteriorationItem,
    L2RoleLifecycleMismatchItem,
    L2RootCauseItem,
    L2SkuStructureItem,
    L2StructureBreakdown,
    RiskEvent,
    Severity,
)
from app.services.method_provider import calculate_target_turnover_days, calculate_turnover_days, is_short_life
from ontology.rules import RuleResolver

from .l3_sku_warehouse import L3SkuWarehouseAnalyzer
from .rule_evidence import rule_evidence


def _round(value: float, digits: int = 2) -> float:
    """统一 L2 响应中的数值精度。"""
    return round(float(value), digits)


class L2RootCauseAnalyzer:
    """品类结构性根因分析器。
    L2 不再只返回品类摘要，而是回答“这个品类为什么异常、异常结构在哪里”。
    输出：品类结构拆解、根因分析、核心 SKU、长尾资金占压、短保恶化、角色生命周期错配、下钻目标和缺失证据。
    """

    def __init__(self, repository: GraphRepository, rule_resolver: RuleResolver) -> None:
        self.repository = repository
        self.rules = rule_resolver
        self.l3_analyzer = L3SkuWarehouseAnalyzer(repository, rule_resolver)

    def analyze(
        self,
        category: Category,
        summary: CategorySummary,
        snapshot_id: str | None = None,
        warehouse_scope: list[str] | None = None,
    ) -> L2DiagnosisResponse:
        """执行单品类根因诊断。

        输入的 `summary` 来自共享品类汇总口径；本方法在此基础上读取 SKU、库存位置、
        批次、采购、补货参数以及 L3 风险实例，形成结构拆解和根因列表。
        """
        snapshot = snapshot_id or self.repository.latest_snapshot_id()
        warehouse_scope = warehouse_scope or []
        skus = [sku for sku in self.repository.skus() if sku.category_id == category.category_id]
        sku_map = {sku.sku_id: sku for sku in skus}
        positions = [
            position
            for position in self.repository.inventory_positions(warehouse_scope)
            if position.sku_id in sku_map
        ]
        positions_by_sku = self._positions_by_sku(positions)
        lots_by_sku = self._batch_lots_by_sku(list(sku_map), warehouse_scope)
        po_qty_by_sku = self._open_po_qty_by_sku(list(sku_map), warehouse_scope)
        replenishment_params = self.repository.replenishment_params(list(sku_map))
        l3 = self.l3_analyzer.analyze(
            snapshot_id=snapshot,
            warehouse_scope=warehouse_scope,
            category_id=category.category_id,
            sku_ids=list(sku_map),
        )

        # SKU 结构行是 L2 的基础明细：后续核心、长尾、短保、参数错配都从这里筛出。
        sku_rows = [
            self._sku_structure_item(
                sku=sku,
                category=category,
                positions=positions_by_sku.get(sku.sku_id, []),
            )
            for sku in skus
        ]
        core_sku_analysis = [row for row in sku_rows if row.role == "CORE" and (row.shortage_qty > 0 or row.overstock_value > 0)]
        longtail_capital_analysis = sorted(
            [row for row in sku_rows if row.role == "LONGTAIL" and row.overstock_value > 0],
            key=lambda item: item.overstock_value,
            reverse=True,
        )
        perishable_deterioration = self._perishable_deterioration(skus, lots_by_sku, positions_by_sku, category)
        role_lifecycle_mismatch = self._role_lifecycle_mismatch(skus, positions_by_sku, category)
        structure = self._structure_breakdown(
            skus=skus,
            sku_rows=sku_rows,
            summary=summary,
            po_qty_by_sku=po_qty_by_sku,
        )
        root_causes = self._root_causes(
            summary=summary,
            structure=structure,
            core_sku_analysis=core_sku_analysis,
            longtail_capital_analysis=longtail_capital_analysis,
            perishable_deterioration=perishable_deterioration,
            role_lifecycle_mismatch=role_lifecycle_mismatch,
        )
        risk_event = self._risk_event(snapshot, category, summary, root_causes)
        actions = self._actions(snapshot, category, root_causes, risk_event)
        evidence_chain = self._evidence_chain(summary, root_causes)
        # L2 的下钻目标来自 L3 已识别的最高优先级 SKU×仓风险，而不是把品类下所有 SKU 全部展开。
        drill_down_targets = [
            {
                "next_level": "L3",
                "target_type": "SKU_WAREHOUSE",
                "sku_id": risk.sku_id,
                "warehouse_id": risk.warehouse_id,
                "reason": risk.root_cause,
                "request_payload": {
                    "snapshot_id": snapshot,
                    "warehouse_scope": [risk.warehouse_id],
                    "category_id": category.category_id,
                    "sku_ids": [risk.sku_id],
                },
            }
            for risk in l3.sku_warehouse_risks[:8]
        ]
        missing_evidence = []
        # missing_evidence 显式告诉上游“哪些事实源没有接上”，避免把证据缺口误读成业务健康。
        if not replenishment_params:
            missing_evidence.append("ReplenishmentParam")
        if "DemandForecast" in l3.missing_evidence:
            missing_evidence.append("DemandForecast")
        if "SalesSignal" in l3.missing_evidence:
            missing_evidence.append("SalesSignal")

        return L2DiagnosisResponse(
            diagnosis_id=f"DIAG-L2-{category.category_id}-{snapshot}",
            snapshot_id=snapshot,
            category_id=category.category_id,
            category_name=category.name,
            status=summary.status,
            severity=summary.severity,
            summary=self._summary_text(category, summary, root_causes),
            structure_breakdown=structure,
            root_cause_analysis=root_causes,
            core_sku_analysis=core_sku_analysis,
            longtail_capital_analysis=longtail_capital_analysis,
            perishable_deterioration=perishable_deterioration,
            role_lifecycle_mismatch=role_lifecycle_mismatch,
            evidence_chain=evidence_chain,
            drill_down_targets=drill_down_targets,
            risk_events=[risk_event],
            action_recommendations=actions,
            next_steps=["DRILL_TO_L3_SKU_WAREHOUSE", "RUN_CATEGORY_SIMULATION", "SUBMIT_PARAMETER_ACTION"],
            missing_evidence=missing_evidence,
        )

    def _structure_breakdown(
        self,
        skus: list[Sku],
        sku_rows: list[L2SkuStructureItem],
        summary: CategorySummary,
        po_qty_by_sku: dict[str, float],
    ) -> L2StructureBreakdown:
        """汇总品类内部结构。

        输出的是品类层结构看板：SKU 数量结构、库存金额结构、长尾超储、近效期、呆滞、
        在途采购和 ABC 分布。它回答“这个品类内部哪里在变形”。
        """
        return L2StructureBreakdown(
            total_sku_count=len(skus),
            core_sku_count=len([sku for sku in skus if sku.is_core]),
            longtail_sku_count=len([sku for sku in skus if sku.abc_class == str(self.rules.get("longtail.abc_class"))]),
            short_life_sku_count=len([sku for sku in skus if is_short_life(sku, self.rules)]),
            total_inventory_value=summary.inventory_value,
            core_inventory_value=_round(sum(row.inventory_value for row in sku_rows if row.role == "CORE")),
            longtail_inventory_value=_round(sum(row.inventory_value for row in sku_rows if row.role == "LONGTAIL")),
            longtail_overstock_value=_round(sum(row.overstock_value for row in sku_rows if row.role == "LONGTAIL")),
            near_expiry_amount=summary.near_expiry_amount,
            dead_stock_amount=summary.dead_stock_amount,
            open_po_qty=_round(sum(po_qty_by_sku.values())),
            abc_breakdown=summary.abc_breakdown,
        )

    def _sku_structure_item(
        self,
        sku: Sku,
        category: Category,
        positions: list[InventoryPosition],
    ) -> L2SkuStructureItem:
        """生成单个 SKU 的结构画像。

        这里不区分仓库，只在品类内汇总 SKU：用于判断它是核心、长尾还是普通 SKU，
        以及它贡献的是缺货、长尾资金占压还是短保超储。
        """
        qty = sum(position.qty for position in positions)
        daily_sales_qty = sum(position.daily_sales_qty for position in positions)
        target_days = calculate_target_turnover_days(category, sku)
        turnover_days = calculate_turnover_days(qty, daily_sales_qty, self.rules, sku=sku, category=category)
        overstock_qty = max(qty - target_days * daily_sales_qty, 0.0)
        shortage_qty = max(sku.safety_stock - qty, 0.0) if sku.is_core else 0.0
        tags = []
        # 根因标签可以叠加：同一 SKU 可能既是短保品，又存在长尾资金压力。
        if shortage_qty > 0:
            tags.append("CORE_SHORTAGE")
        if overstock_qty > 0 and sku.abc_class == str(self.rules.get("longtail.abc_class", category=category)):
            tags.append("LONGTAIL_CAPITAL_PRESSURE")
        if is_short_life(sku, self.rules, category) and overstock_qty > 0:
            tags.append("SHORT_LIFE_OVERSTOCK")
        role: Literal["CORE", "LONGTAIL", "NORMAL"] = (
            "CORE"
            if sku.is_core
            else "LONGTAIL"
            if sku.abc_class == str(self.rules.get("longtail.abc_class", category=category))
            else "NORMAL"
        )
        return L2SkuStructureItem(
            sku_id=sku.sku_id,
            sku_name=sku.name,
            warehouse_count=len({position.warehouse_id for position in positions}),
            role=role,
            lifecycle=sku.lifecycle,
            abc_class=sku.abc_class,
            inventory_value=_round(qty * sku.unit_cost),
            overstock_value=_round(overstock_qty * sku.unit_cost),
            shortage_qty=_round(shortage_qty),
            dii=_round(turnover_days / target_days * 100 if target_days else 0.0),
            root_cause_tags=tags,
        )

    def _root_causes(
        self,
        summary: CategorySummary,
        structure: L2StructureBreakdown,
        core_sku_analysis: list[L2SkuStructureItem],
        longtail_capital_analysis: list[L2SkuStructureItem],
        perishable_deterioration: list[L2PerishableDeteriorationItem],
        role_lifecycle_mismatch: list[L2RoleLifecycleMismatchItem],
    ) -> list[L2RootCauseItem]:
        """把结构信号归并成品类根因。

        L2 根因按业务处置优先级组织：核心缺货通常 P0；短保恶化也需要高优先级；
        长尾资金占压和参数错配更多进入参数/清退策略。
        """
        causes: list[L2RootCauseItem] = []
        if core_sku_analysis:
            causes.append(
                L2RootCauseItem(
                    cause_type="CORE_SKU_SHORTAGE",
                    severity=Severity.P0,
                    confidence=0.92,
                    description="核心 SKU 存在安全库存缺口，品类表现为结构性失衡。",
                    evidence=[
                        EvidenceItem(metric="core_sku_count", value=len(core_sku_analysis), explanation="存在缺口或超储的核心 SKU 数量。"),
                        EvidenceItem(metric="core_sku_shortage_rate", value=summary.core_sku_shortage_rate, explanation="核心 SKU 缺货比例。"),
                        *rule_evidence(self.rules, ["grade.category.dii_p0", "grade.category.dii_p1"]),
                    ],
                    recommended_next_step="DRILL_TO_L3_SKU_WAREHOUSE",
                )
            )
        if longtail_capital_analysis:
            causes.append(
                L2RootCauseItem(
                    cause_type="LONGTAIL_CAPITAL_PRESSURE",
                    severity=Severity.P1,
                    confidence=0.86,
                    description="长尾 SKU 占用库存资金，是品类超储的重要来源。",
                    evidence=[
                        EvidenceItem(metric="longtail_overstock_value", value=structure.longtail_overstock_value, explanation="长尾 SKU 超储金额。"),
                        EvidenceItem(metric="longtail_inventory_value", value=structure.longtail_inventory_value, explanation="长尾 SKU 库存金额。"),
                        *rule_evidence(self.rules, ["longtail.abc_class"]),
                    ],
                    recommended_next_step="DRILL_TO_L3_SKU_WAREHOUSE",
                )
            )
        if perishable_deterioration:
            causes.append(
                L2RootCauseItem(
                    cause_type="PERISHABLE_DETERIORATION",
                    severity=Severity.P0,
                    confidence=0.9,
                    description="短保 SKU 存在近效期风险，恶化速度高于普通超储。",
                    evidence=[
                        EvidenceItem(metric="near_expiry_amount", value=structure.near_expiry_amount, explanation="品类近效期金额。"),
                        EvidenceItem(metric="short_life_sku_count", value=structure.short_life_sku_count, explanation="短保 SKU 数量。"),
                        *rule_evidence(self.rules, ["shelf.short_life_days", "batch.critical_days"]),
                    ],
                    recommended_next_step="DRILL_TO_L5_BATCH",
                )
            )
        if role_lifecycle_mismatch:
            causes.append(
                L2RootCauseItem(
                    cause_type="ROLE_LIFECYCLE_MISMATCH",
                    severity=Severity.P1,
                    confidence=0.78,
                    description="品类角色、生命周期和目标库存参数存在错配。",
                    evidence=[
                        EvidenceItem(metric="mismatch_count", value=len(role_lifecycle_mismatch), explanation="参数错配 SKU 数量。"),
                        *rule_evidence(self.rules, ["dii.scale_factor"]),
                    ],
                    recommended_next_step="SUBMIT_PARAMETER_ACTION",
                )
            )
        if not causes and summary.status != DiagnosisStatus.HEALTHY:
            # 保底根因让异常品类仍有可解释输出，同时通过较低置信度表达证据不足。
            causes.append(
                L2RootCauseItem(
                    cause_type="CATEGORY_OVERSTOCK",
                    severity=summary.severity,
                    confidence=0.7,
                    description="品类库存超过修正目标库存，但当前证据不足以定位到更细根因。",
                    evidence=summary.evidence,
                    recommended_next_step="DRILL_TO_L3_SKU_WAREHOUSE",
                )
            )
        return causes

    def _perishable_deterioration(
        self,
        skus: list[Sku],
        lots_by_sku: dict[str, list[BatchLot]],
        positions_by_sku: dict[str, list[InventoryPosition]],
        category: Category,
    ) -> list[L2PerishableDeteriorationItem]:
        """识别短保 SKU 中恶化最快的对象。

        判断依据是近效期数量、最小剩余天数和当前动销速度；日销不足或可消化天数偏高时
        标记为 FAST，提示后续进入 L5 批次处置。
        """
        rows: list[L2PerishableDeteriorationItem] = []
        sku_map = {sku.sku_id: sku for sku in skus}
        for sku in skus:
            if not is_short_life(sku, self.rules, category):
                continue
            lots = lots_by_sku.get(sku.sku_id, [])
            near_expiry_lots = [
                lot
                for lot in lots
                if lot.remaining_days <= int(self.rules.get("batch.critical_days", sku=sku, category=category))
            ]
            if not near_expiry_lots:
                continue
            near_expiry_qty = sum(lot.qty for lot in near_expiry_lots)
            daily_sales_qty = sum(position.daily_sales_qty for position in positions_by_sku.get(sku.sku_id, []))
            speed: Literal["FAST", "MEDIUM"] = (
                "FAST" if daily_sales_qty <= 0 or near_expiry_qty / max(daily_sales_qty, 1.0) >= 3 else "MEDIUM"
            )
            rows.append(
                L2PerishableDeteriorationItem(
                    sku_id=sku.sku_id,
                    sku_name=sku.name,
                    near_expiry_qty=_round(near_expiry_qty),
                    near_expiry_value=_round(near_expiry_qty * sku_map[sku.sku_id].unit_cost),
                    min_remaining_days=min(lot.remaining_days for lot in near_expiry_lots),
                    deterioration_speed=speed,
                    evidence=[
                        EvidenceItem(metric="near_expiry_qty", value=_round(near_expiry_qty), explanation="近效期批次数量。"),
                        EvidenceItem(metric="daily_sales_qty", value=_round(daily_sales_qty), explanation="当前日均动销。"),
                        *rule_evidence(self.rules, ["shelf.short_life_days", "batch.critical_days"], sku=sku, category=category),
                    ],
                )
            )
        return sorted(rows, key=lambda item: (item.min_remaining_days or 999, -item.near_expiry_value))

    def _role_lifecycle_mismatch(
        self,
        skus: list[Sku],
        positions_by_sku: dict[str, list[InventoryPosition]],
        category: Category,
    ) -> list[L2RoleLifecycleMismatchItem]:
        """识别品类角色、生命周期与库存参数错配。

        当前覆盖两类常见错配：清退/衰退 SKU 周转目标过松，以及核心 SKU 安全库存低于
        日均动销。后续可以继续扩展为客户化参数规则。
        """
        rows: list[L2RoleLifecycleMismatchItem] = []
        for sku in skus:
            positions = positions_by_sku.get(sku.sku_id, [])
            qty = sum(position.qty for position in positions)
            daily_sales_qty = sum(position.daily_sales_qty for position in positions)
            target_days = calculate_target_turnover_days(category, sku)
            actual_days = calculate_turnover_days(qty, daily_sales_qty, self.rules, sku=sku, category=category)
            if sku.lifecycle.lower() in {"phase_out", "decline", "clearance"} and actual_days > target_days:
                rows.append(
                    L2RoleLifecycleMismatchItem(
                        sku_id=sku.sku_id,
                        sku_name=sku.name,
                        mismatch_type="LIFECYCLE_CLEARANCE_TARGET_TOO_LOOSE",
                        role=category.role,
                        lifecycle=sku.lifecycle,
                        target_turnover_days=_round(target_days),
                        actual_turnover_days=_round(actual_days),
                        explanation="生命周期已进入清退/衰退，但实际周转慢于目标周转。",
                    )
                )
            if sku.is_core and daily_sales_qty > 0 and sku.safety_stock < daily_sales_qty:
                rows.append(
                    L2RoleLifecycleMismatchItem(
                        sku_id=sku.sku_id,
                        sku_name=sku.name,
                        mismatch_type="CORE_SAFETY_STOCK_TOO_LOW",
                        role=category.role,
                        lifecycle=sku.lifecycle,
                        target_turnover_days=_round(target_days),
                        actual_turnover_days=_round(actual_days),
                        explanation="核心 SKU 安全库存低于日均动销，补货参数可能偏紧。",
                    )
                )
        return rows

    @staticmethod
    def _risk_event(
        snapshot: str,
        category: Category,
        summary: CategorySummary,
        root_causes: list[L2RootCauseItem],
    ) -> RiskEvent:
        """把品类根因诊断映射为标准 RiskEvent，供统一报告和动作建议引用。"""
        return RiskEvent(
            risk_event_id=f"RISK-L2-{category.category_id}-{snapshot}",
            severity=summary.severity,
            risk_type="CATEGORY_ROOT_CAUSE",
            target_type="CATEGORY",
            target_id=category.category_id,
            title=f"{category.name} category root-cause diagnosis",
            evidence=[
                EvidenceItem(metric="root_cause_count", value=len(root_causes), explanation="L2 识别出的根因数量。"),
                EvidenceItem(metric="overstock_amount", value=summary.overstock_amount, explanation="品类超储金额。"),
                EvidenceItem(metric="core_sku_shortage_rate", value=summary.core_sku_shortage_rate, explanation="核心 SKU 缺货比例。"),
            ],
            suggested_next_step="DRILL_TO_L3_SKU_WAREHOUSE",
            write_back_required=summary.severity in {Severity.P0, Severity.P1},
        )

    @staticmethod
    def _actions(
        snapshot: str,
        category: Category,
        root_causes: list[L2RootCauseItem],
        risk_event: RiskEvent,
    ) -> list[ActionRecommendation]:
        """根据根因生成建议动作。

        L2 动作仍是建议，不自动执行：长尾和生命周期错配走参数检查，短保恶化走促销/清退包。
        """
        actions: list[ActionRecommendation] = []
        if any(cause.cause_type == "LONGTAIL_CAPITAL_PRESSURE" for cause in root_causes):
            actions.append(
                ActionRecommendation(
                    action_id=f"ACT-L2-LONGTAIL-PARAM-{category.category_id}-{snapshot}",
                    action_type=ActionType.PARAMETER_ADJUST,
                    severity=Severity.P1,
                    title=f"{category.name} longtail replenishment parameter review",
                    target={"category_id": category.category_id, "scope": "LONGTAIL_SKU"},
                    expected_impact={"reduce_longtail_capital_pressure": True},
                    source_risk_event_id=risk_event.risk_event_id,
                )
            )
        if any(cause.cause_type == "PERISHABLE_DETERIORATION" for cause in root_causes):
            actions.append(
                ActionRecommendation(
                    action_id=f"ACT-L2-PERISHABLE-CLEARANCE-{category.category_id}-{snapshot}",
                    action_type=ActionType.PROMO_TASK,
                    severity=Severity.P0,
                    title=f"{category.name} short-life clearance package",
                    target={"category_id": category.category_id, "scope": "SHORT_LIFE_SKU"},
                    expected_impact={"reduce_near_expiry_loss": True},
                    source_risk_event_id=risk_event.risk_event_id,
                )
            )
        if any(cause.cause_type == "ROLE_LIFECYCLE_MISMATCH" for cause in root_causes):
            actions.append(
                ActionRecommendation(
                    action_id=f"ACT-L2-LIFECYCLE-PARAM-{category.category_id}-{snapshot}",
                    action_type=ActionType.PARAMETER_ADJUST,
                    severity=Severity.P1,
                    title=f"{category.name} lifecycle parameter correction",
                    target={"category_id": category.category_id, "scope": "ROLE_LIFECYCLE_POLICY"},
                    expected_impact={"reduce_policy_mismatch": True},
                    source_risk_event_id=risk_event.risk_event_id,
                )
            )
        return actions

    @staticmethod
    def _evidence_chain(summary: CategorySummary, root_causes: list[L2RootCauseItem]) -> list[L1EvidenceChainItem]:
        """组织 L2 证据链，让自然语言报告能逐条引用根因证据。"""
        chain = [
            L1EvidenceChainItem(
                claim=f"品类状态为 {summary.status.value}，风险等级为 {summary.severity.value}。",
                evidence_refs=["structure_breakdown", "root_cause_analysis"],
                metrics=summary.evidence,
                conclusion="L2 通过 SKU 结构、短保批次、长尾资金和参数错配证据解释品类异常。",
            )
        ]
        for index, cause in enumerate(root_causes):
            chain.append(
                L1EvidenceChainItem(
                    claim=cause.description,
                    evidence_refs=[f"root_cause_analysis[{index}]"],
                    metrics=cause.evidence,
                    conclusion=cause.recommended_next_step,
                )
            )
        return chain

    @staticmethod
    def _summary_text(category: Category, summary: CategorySummary, root_causes: list[L2RootCauseItem]) -> str:
        """生成简短机器摘要；完整叙事交给上层报告或 Dify LLM。"""
        cause_names = ", ".join(cause.cause_type for cause in root_causes) or "NO_CONFIRMED_ROOT_CAUSE"
        return f"{category.name} L2 root causes: {cause_names}; status={summary.status.value}, severity={summary.severity.value}."

    @staticmethod
    def _positions_by_sku(positions: list[InventoryPosition]) -> dict[str, list[InventoryPosition]]:
        """将库存位置按 SKU 聚合，减少后续结构分析中的重复过滤。"""
        grouped: dict[str, list[InventoryPosition]] = defaultdict(list)
        for position in positions:
            grouped[position.sku_id].append(position)
        return grouped

    def _batch_lots_by_sku(self, sku_ids: list[str], warehouse_scope: list[str]) -> dict[str, list[BatchLot]]:
        """按 SKU 聚合批次，用于短保恶化分析。"""
        grouped: dict[str, list[BatchLot]] = defaultdict(list)
        for lot in self.repository.batch_lots(sku_ids, warehouse_scope):
            grouped[lot.sku_id].append(lot)
        return grouped

    def _open_po_qty_by_sku(self, sku_ids: list[str], warehouse_scope: list[str]) -> dict[str, float]:
        """按 SKU 汇总未关闭采购数量，衡量品类仍在追加的供给压力。"""
        qty_by_sku: dict[str, float] = defaultdict(float)
        for order in self.repository.purchase_orders(sku_ids, warehouse_scope):
            if order.status.upper() not in {"CANCELLED", "CLOSED"}:
                qty_by_sku[order.sku_id] += order.quantity
        return dict(qty_by_sku)
