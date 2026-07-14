"""L1 全局仓网库存健康诊断。

L1 是库存通的“总览层”：它只回答全局是否异常、异常类别、优先品类、证据链和
下钻方向，不默认展开到 SKU。这样 Dify 或前端首页可以先得到稳定的经营判断，
再由用户选择进入 L2/L3。
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable

from app.repository import Category, GraphRepository, InventoryPosition
from app.schemas import (
    ActionRecommendation,
    ActionType,
    CategorySummary,
    DiagnosisStatus,
    EvidenceItem,
    L1AnomalyClassification,
    L1DiagnosisResponse,
    L1DrillDownNavigation,
    L1EvidenceChainItem,
    L1KeyMetric,
    L1PriorityCategory,
    L1TrendSummary,
    RiskEvent,
    Severity,
)
from app.services.method_provider import calculate_abc_breakdown
from ontology.rules import RuleResolver

from .rule_evidence import rule_evidence


def _round(value: float, digits: int = 2) -> float:
    """统一 L1 响应中的数值精度，避免报告展示过长小数。"""
    return round(float(value), digits)


class L1GlobalAnalyzer:
    """库存通 L1 全局仓网健康诊断。
    负责全局仓网健康总览、状态判定、风险标签、关键指标、优先品类、证据链和下钻导航。
    品类摘要口径由上层注入，确保 L1 和 L2 使用同一套 CategorySummary 计算。
    """
    def __init__(
        self,
        repository: GraphRepository,
        rule_resolver: RuleResolver,
        category_summary_provider: Callable[[Category, list[str]], CategorySummary],
    ) -> None:
        self.repository = repository
        self.rules = rule_resolver
        self._category_summary = category_summary_provider

    def analyze(
        self,
        snapshot_id: str | None = None,
        warehouse_scope: list[str] | None = None,
    ) -> L1DiagnosisResponse:
        """执行 L1 企业级全局诊断。
        当前版本读取当期品类摘要、库存持仓和 SKU 基础信息；趋势类判断尚未接入
        历史 KPI 表，因此 `trend_summary` 会明确标注缺失证据，而不是伪造趋势。
        """
        snapshot = snapshot_id or self.repository.latest_snapshot_id()
        scope = warehouse_scope or []
        # L1 的品类排序复用 L2 同口径 summary，先按严重等级，再按超储金额排序。
        categories = [self._category_summary(category, scope) for category in self.repository.categories()]
        categories.sort(key=lambda item: (item.severity.value, -item.overstock_amount))
        top_categories = sorted(categories, key=lambda item: item.overstock_amount, reverse=True)[:3]

        total_inventory_value = sum(category.inventory_value for category in categories)
        corrected_max_value = self._global_corrected_max_value(scope)
        global_daily_cost = self._global_daily_cost(scope)
        global_dii = total_inventory_value / global_daily_cost if global_daily_cost else 0.0

        shortage_categories = [category for category in categories if category.core_sku_shortage_rate > 0]
        overstock_categories = [category for category in categories if category.overstock_amount > 0]
        perishability_categories = [
            category for category in categories if any(evidence.metric == "perishable_scope" for evidence in category.evidence)
        ]

        # L1 主状态采用互斥优先级：结构性失衡 > 短保风险 > 超储 > 缺货 > 健康。
        # 结构性失衡代表“总体高库存与核心短缺并存”，比单一超储更需要优先下钻。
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

        l1_rule_evidence = rule_evidence(
            self.rules,
            [
                "grade.category.dii_p0",
                "grade.category.dii_p1",
                "grade.category.dii_p2",
                "shelf.short_life_days",
                "longtail.abc_class",
            ],
        )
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
                    *l1_rule_evidence,
                ],
                suggested_next_step="DRILL_TO_L2",
                write_back_required=severity in {Severity.P0, Severity.P1},
            )
        ]
        release_rate = float(self.rules.get("benefit.l1_drill_cash_release_rate"))
        risk_events[0].evidence.extend(rule_evidence(self.rules, ["benefit.l1_drill_cash_release_rate"]))
        # L1 只输出“建议下钻/模拟”的动作，不自动执行参数调整或调拨。
        actions = [
            ActionRecommendation(
                action_id=f"ACT-L1-DRILL-{snapshot}",
                action_type=ActionType.PARAMETER_ADJUST,
                severity=severity,
                title="Drill into abnormal categories and generate action package",
                target={"level": "L2", "category_ids": [category.category_id for category in top_categories]},
                expected_impact={
                    "expected_cash_release": _round(sum(category.overstock_amount for category in top_categories) * release_rate)
                },
                requires_human_approval=severity == Severity.P0,
                source_risk_event_id=risk_events[0].risk_event_id,
            )
        ]
        top_names = ", ".join(category.category_name for category in top_categories)
        summary = f"Current global status is {status.value}; top abnormal categories: {top_names}."
        key_metrics = self._key_metrics(
            categories=categories,
            total_inventory_value=total_inventory_value,
            corrected_max_value=corrected_max_value,
            global_dii=global_dii,
            overstock_categories=overstock_categories,
            shortage_categories=shortage_categories,
            perishability_categories=perishability_categories,
            warehouse_scope=scope,
        )
        anomaly_classification = self._anomaly_classification(status, severity, tags)
        priority_categories = self._priority_categories(top_categories)
        trend_summary = L1TrendSummary(
            trend_status="UNKNOWN",
            direction="UNKNOWN",
            basis="L1 当前只读取当期库存持仓和品类摘要，尚未接入 ds_kpi_timeseries 历史序列。",
            missing_evidence=["ds_kpi_timeseries.KPI_DII_TREND", "ds_kpi_timeseries.KPI_WEEKLY_INV_LIST"],
        )
        evidence_chain = self._evidence_chain(
            status=status,
            severity=severity,
            risk_event=risk_events[0],
            top_categories=top_categories,
        )
        drill_down_navigation = self._drill_down_navigation(top_categories, scope)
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
            key_metrics=key_metrics,
            anomaly_classification=anomaly_classification,
            priority_categories=priority_categories,
            trend_summary=trend_summary,
            evidence_chain=evidence_chain,
            drill_down_navigation=drill_down_navigation,
        )

    def _key_metrics(
        self,
        categories: list[CategorySummary],
        total_inventory_value: float,
        corrected_max_value: float,
        global_dii: float,
        overstock_categories: list[CategorySummary],
        shortage_categories: list[CategorySummary],
        perishability_categories: list[CategorySummary],
        warehouse_scope: list[str],
    ) -> list[L1KeyMetric]:
        """生成 L1 经营总览指标，避免 Dify 在回答时自行拼指标。

        指标既包含金额、DII、异常品类数量，也包含 ABC 结构和短保/呆滞金额；
        这些字段是 L1 回答“五个核心问题”的证据池。
        """
        total_overstock_amount = sum(category.overstock_amount for category in categories)
        total_near_expiry_amount = sum(category.near_expiry_amount for category in categories)
        total_dead_stock_amount = sum(category.dead_stock_amount for category in categories)
        all_positions = self.repository.inventory_positions(warehouse_scope)
        global_abc_breakdown = calculate_abc_breakdown(self.repository.skus(), self._positions_by_sku(all_positions))
        # 这里统计的是 L1 品类摘要中暴露出的风险 SKU 数量，不代表全量 SKU×仓实例；
        # 精确实例数量由 L3 的 sku_warehouse_risks 给出。
        core_sku_risk_count = sum(
            1
            for category in categories
            for sku in category.top_risk_skus
            if sku.get("risk_type") == "CORE_SHORTAGE"
        )
        overstock_sku_count = sum(
            1
            for category in categories
            for sku in category.top_risk_skus
            if sku.get("risk_type") != "CORE_SHORTAGE"
        )
        abnormal_category_count = len([category for category in categories if category.status != DiagnosisStatus.HEALTHY])
        return [
            L1KeyMetric(
                metric="total_inventory_value",
                value=_round(total_inventory_value),
                unit="CNY",
                explanation="当前诊断范围内库存金额合计。",
            ),
            L1KeyMetric(
                metric="corrected_max_value",
                value=_round(corrected_max_value),
                unit="CNY",
                explanation="按品类目标周转和最大库存倍率修正后的库存上限。",
            ),
            L1KeyMetric(
                metric="global_dii",
                value=_round(global_dii),
                unit="days",
                explanation="全局库存金额除以估算日销成本。",
            ),
            L1KeyMetric(
                metric="total_overstock_amount",
                value=_round(total_overstock_amount),
                unit="CNY",
                explanation="各品类超过修正目标库存的金额合计。",
            ),
            L1KeyMetric(
                metric="abnormal_category_count",
                value=abnormal_category_count,
                unit="category",
                explanation="状态非 Healthy 的品类数量。",
            ),
            L1KeyMetric(
                metric="overstock_category_count",
                value=len(overstock_categories),
                unit="category",
                explanation="存在超储金额的品类数量。",
            ),
            L1KeyMetric(
                metric="core_shortage_category_count",
                value=len(shortage_categories),
                unit="category",
                explanation="存在核心 SKU 低于安全库存的品类数量。",
            ),
            L1KeyMetric(
                metric="perishability_category_count",
                value=len(perishability_categories),
                unit="category",
                explanation="包含短保 SKU 且需要效期关注的品类数量。",
            ),
            L1KeyMetric(
                metric="core_sku_risk_count",
                value=core_sku_risk_count,
                unit="sku",
                explanation="L1 品类摘要中暴露出的核心 SKU 缺货风险数量。",
            ),
            L1KeyMetric(
                metric="overstock_sku_count",
                value=overstock_sku_count,
                unit="sku",
                explanation="L1 品类摘要中暴露出的超储 SKU 风险数量。",
            ),
            L1KeyMetric(
                metric="total_near_expiry_amount",
                value=_round(total_near_expiry_amount),
                unit="CNY",
                explanation="各品类近效期批次库存金额合计（剩余天数不超过 batch.critical_days 阈值）。",
            ),
            L1KeyMetric(
                metric="total_dead_stock_amount",
                value=_round(total_dead_stock_amount),
                unit="CNY",
                explanation="各品类呆滞库存金额合计（日均动销不超过 dead_stock.max_daily_sales_qty 阈值）。",
            ),
            L1KeyMetric(
                metric="abc_class_a_share",
                value=_round(global_abc_breakdown.get("A", 0.0), 4),
                unit="ratio",
                explanation="全局库存金额中 ABC A 类占比。",
            ),
            L1KeyMetric(
                metric="abc_class_b_share",
                value=_round(global_abc_breakdown.get("B", 0.0), 4),
                unit="ratio",
                explanation="全局库存金额中 ABC B 类占比。",
            ),
            L1KeyMetric(
                metric="abc_class_c_share",
                value=_round(global_abc_breakdown.get("C", 0.0), 4),
                unit="ratio",
                explanation="全局库存金额中 ABC C 类占比。",
            ),
        ]

    @staticmethod
    def _anomaly_classification(
        status: DiagnosisStatus,
        severity: Severity,
        tags: list[str],
    ) -> L1AnomalyClassification:
        """把状态、标签和规则原因码组织成稳定的 L1 异常分类。

        `reason_codes` 使用规则式字符串，方便后续写入审计日志或前端做筛选。
        """
        reason_by_tag = {
            "TOTAL_OVERSTOCK": "CATEGORY_OVERSTOCK_AMOUNT_GT_ZERO",
            "CORE_SHORTAGE": "CORE_SKU_BELOW_SAFETY_STOCK",
            "LONGTAIL_BACKLOG": "LONGTAIL_OVERSTOCK_VALUE_GT_ZERO",
            "PERISHABILITY_RISK": "SHORT_LIFE_SKU_IN_OVERSTOCK_SCOPE",
        }
        return L1AnomalyClassification(
            primary_status=status,
            severity=severity,
            anomaly_types=tags or [status.value],
            reason_codes=[reason_by_tag[tag] for tag in tags if tag in reason_by_tag],
        )

    @staticmethod
    def _priority_categories(categories: list[CategorySummary]) -> list[L1PriorityCategory]:
        """生成不展开 SKU 的品类优先级列表。

        优先级分数由严重等级和超储金额共同决定；L1 到此为止只保留品类粒度，
        具体 SKU 责任归 L2/L3。
        """
        severity_weight = {
            Severity.P0: 100.0,
            Severity.P1: 70.0,
            Severity.P2: 40.0,
            Severity.P3: 0.0,
        }
        priority_rows: list[L1PriorityCategory] = []
        for rank, category in enumerate(categories, start=1):
            priority_score = severity_weight[category.severity] + min(category.overstock_amount / 10000.0, 30.0)
            reason_parts = [
                f"status={category.status.value}",
                f"severity={category.severity.value}",
                f"overstock_amount={category.overstock_amount}",
                f"dii={category.dii}",
            ]
            if category.core_sku_shortage_rate > 0:
                reason_parts.append(f"core_sku_shortage_rate={category.core_sku_shortage_rate}")
            priority_rows.append(
                L1PriorityCategory(
                    rank=rank,
                    category_id=category.category_id,
                    category_name=category.category_name,
                    status=category.status,
                    severity=category.severity,
                    priority_score=_round(priority_score),
                    priority_reason="; ".join(reason_parts),
                    overstock_amount=category.overstock_amount,
                    dii=category.dii,
                )
            )
        return priority_rows

    @staticmethod
    def _evidence_chain(
        status: DiagnosisStatus,
        severity: Severity,
        risk_event: RiskEvent,
        top_categories: list[CategorySummary],
    ) -> list[L1EvidenceChainItem]:
        """把 L1 结论拆成可被 Agent 引用的证据链。

        证据链把“结论、引用位置、指标、下一步判断”拆开，便于 Dify LLM 生成自然语言
        时引用事实，而不是重新推理。
        """
        evidence_chain = [
            L1EvidenceChainItem(
                claim=f"当前库存总体状态为 {status.value}，风险等级为 {severity.value}。",
                evidence_refs=["risk_events[0]", "key_metrics"],
                metrics=risk_event.evidence,
                conclusion="全局状态来自超储、核心缺货和短保风险组合判定。",
            )
        ]
        for index, category in enumerate(top_categories):
            evidence_chain.append(
                L1EvidenceChainItem(
                    claim=f"{category.category_name} 是 L1 优先关注品类。",
                    evidence_refs=[f"top_categories[{index}]", f"priority_categories[{index}]"],
                    metrics=category.evidence,
                    conclusion=(
                        f"{category.category_name} 的 status={category.status.value}，"
                        f"severity={category.severity.value}，建议下钻到 L2/L3。"
                    ),
                )
            )
        return evidence_chain

    @staticmethod
    def _drill_down_navigation(
        top_categories: list[CategorySummary],
        warehouse_scope: list[str],
    ) -> list[L1DrillDownNavigation]:
        """生成 L1 到 L2 的可执行导航参数。

        request_payload 保持接近 API 入参形态，前端或工作流节点可以直接拿来触发下一级。
        """
        navigation: list[L1DrillDownNavigation] = []
        for category in top_categories:
            navigation.append(
                L1DrillDownNavigation(
                    next_level="L2",
                    target_type="CATEGORY",
                    target_ids=[category.category_id],
                    reason=(
                        f"{category.category_name} 为 L1 Top 异常品类，"
                        f"status={category.status.value}，severity={category.severity.value}。"
                    ),
                    request_payload={
                        "snapshot_id": None,
                        "warehouse_scope": warehouse_scope,
                        "category_id": category.category_id,
                    },
                )
            )
        if top_categories:
            navigation.append(
                L1DrillDownNavigation(
                    next_level="SIM",
                    target_type="CATEGORY_SET",
                    target_ids=[category.category_id for category in top_categories],
                    reason="对 L1 Top 异常品类做方案模拟，比较不处理、促销清结和调拨补位。",
                    request_payload={
                        "snapshot_id": None,
                        "warehouse_scope": warehouse_scope,
                        "scenario_type": "combined",
                        "assumptions": {},
                        "sku_ids": [],
                    },
                )
            )
        return navigation

    def _global_corrected_max_value(self, warehouse_scope: list[str]) -> float:
        """按品类目标周转与最大库存倍率计算全局库存上限。

        这个上限不是简单预算值，而是基于每个 SKU 的日销成本、所在品类目标周转天数和
        最大库存倍率逐行折算后汇总。
        """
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
        """按诊断范围汇总每日销售成本，用于估算全局 DII。

        没有日销成本时 L1 会把 DII 置 0，避免除零；证据不足问题应通过后续数据质量
        指标补充，而不是在这里硬造销量。
        """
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
