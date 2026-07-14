"""库存通 L1-L3 诊断编排服务。

本模块是 inventory_agent 的领域门面：对外暴露 latest_snapshot、diagnose_l1、
diagnose_l2、diagnose_l3；对内把不同层级转交给专门分析器。共享的
`CategorySummary` 仍保留在这里，是因为 L1 全局排序与 L2 品类诊断必须使用同一套
品类汇总口径，否则会出现“L1 认为品类异常、L2 重新计算后结论不同”的漂移。
"""

from __future__ import annotations

from collections import defaultdict
from statistics import mean
from typing import Any

from app.repository import Category, GraphRepository, InventoryPosition, Sku
from app.schemas import (
    ActionRecommendation,
    ActionType,
    CategorySummary,
    DiagnosisStatus,
    EvidenceItem,
    L1DiagnosisResponse,
    L2DiagnosisResponse,
    L3DiagnosisResponse,
    RiskEvent,
    Severity,
)
from app.services.method_provider import (
    calculate_abc_breakdown,
    calculate_dead_stock_amount,
    calculate_dii,
    calculate_near_expiry_amount,
    calculate_target_turnover_days,
    calculate_turnover_days,
    is_short_life,
)
from ontology.rules import RuleResolver

from .l1_global import L1GlobalAnalyzer
from .l2_root_cause import L2RootCauseAnalyzer
from .l3_sku_warehouse import L3SkuWarehouseAnalyzer
from .rule_evidence import rule_evidence


def _round(value: float, digits: int = 2) -> float:
    """统一诊断响应中的浮点数精度，避免前端和 Dify 展示过长小数。"""
    return round(float(value), digits)


class InventoryDiagnosisService:
    """库存通 L1-L3 分层诊断服务。
    这里是 inventory_agent 的领域入口，负责 L1 全局、L2 品类、L3 SKU
    风险识别。HTTP 路由和旧 `DiagnosisService` 只做兼容委托。
    """

    def __init__(self, repository: GraphRepository, rule_resolver: RuleResolver | None = None) -> None:
        self.repository = repository
        self.rules = rule_resolver or RuleResolver.load_default()
        self._l1_analyzer = L1GlobalAnalyzer(repository, self.rules, self._category_summary)
        self._l2_analyzer = L2RootCauseAnalyzer(repository, self.rules)
        self._l3_analyzer = L3SkuWarehouseAnalyzer(repository, self.rules)

    def latest_snapshot(self) -> dict:
        """返回当前诊断服务可用的最新快照信息。
        `source` 暴露 repository 类名，方便排查当前事实源来自 PostgreSQL、图谱适配器
        还是测试内存仓库。
        """
        return {
            "snapshot_id": self.repository.latest_snapshot_id(),
            "status": "READY",
            "source": self.repository.__class__.__name__,
        }

    def diagnose_l1(
        self, snapshot_id: str | None = None, warehouse_scope: list[str] | None = None
    ) -> L1DiagnosisResponse:
        """执行 L1 企业级全局诊断。
        L1 回答“当前全局库存是否异常、属于哪类异常、哪些品类优先关注、为什么、
        下一步下钻到哪里”，不默认展开 SKU 明细。
        """
        return self._l1_analyzer.analyze(snapshot_id=snapshot_id, warehouse_scope=warehouse_scope)

    def diagnose_l2(
        self,
        category_id: str,
        snapshot_id: str | None = None,
        warehouse_scope: list[str] | None = None,
    ) -> L2DiagnosisResponse:
        """执行 L2 企业级品类根因诊断。
        L2 先复用品类汇总结果，再把单个品类拆成核心 SKU、长尾 SKU、短保批次、
        生命周期参数等结构，用于解释“库存高/缺货”背后的结构性根因。
        """
        category = self._get_category(category_id)
        summary = self._category_summary(category, warehouse_scope or [])
        return self._l2_analyzer.analyze(
            category=category,
            summary=summary,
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
        """执行 L3 企业级 SKU×仓风险诊断。
        L3 面向可执行对象输出风险实例：一个 SKU 在一个仓库的超储、缺货、临期、
        异常补货或参数错配，并映射成标准 `RiskEvent`。
        """
        return self._l3_analyzer.analyze(
            snapshot_id=snapshot_id,
            warehouse_scope=warehouse_scope,
            category_id=category_id,
            sku_ids=sku_ids,
        )

    def _category_summary(self, category: Category, warehouse_scope: list[str]) -> CategorySummary:
        """按品类汇总库存、周转、短保、呆滞和 SKU 风险。
        这是 L1 和 L2 的共享事实层：
        - L1 用它比较所有品类，选择 Top 异常品类和全局风险标签。
        - L2 用同一个 summary 作为品类根因分析的入口，避免重复定义品类口径。
        - 计算函数仍来自 `MethodProvider`，阈值来自 `RuleResolver`，这里只做编排。
        """
        skus = [sku for sku in self.repository.skus() if sku.category_id == category.category_id]
        sku_map = {sku.sku_id: sku for sku in skus}
        positions = [
            position for position in self.repository.inventory_positions(warehouse_scope) if position.sku_id in sku_map
        ]
        by_sku = self._positions_by_sku(positions)
        lots = self.repository.batch_lots(list(sku_map.keys()), warehouse_scope)
        near_expiry_amount = calculate_near_expiry_amount(lots, sku_map, self.rules, category=category)
        dead_stock_amount = calculate_dead_stock_amount(positions, sku_map, self.rules, category=category)
        abc_breakdown = calculate_abc_breakdown(skus, by_sku)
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
            # 目标库存用“目标周转天数 × 日均动销”换算；超过目标的部分视为超储数量。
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
        # 修正目标周转天数同时考虑品类角色和 SKU 生命周期，避免新品、清退品与常规品共用同一库存目标。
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
        # 将品类汇总使用到的规则命中写入证据，便于 L1/L2 报告解释阈值来源和覆盖层级。
        evidence.extend(
            rule_evidence(
                self.rules,
                [
                    "dii.scale_factor",
                    "grade.category.dii_p0",
                    "grade.category.dii_p1",
                    "grade.category.dii_p2",
                    "longtail.abc_class",
                    "dead_stock.max_daily_sales_qty",
                ],
                category=category,
            )
        )
        if any(is_short_life(sku, self.rules, category) for sku in skus):
            evidence.append(
                EvidenceItem(metric="perishable_scope", value=True, explanation="Contains short shelf-life SKUs requiring L5 batch check.")
            )
            evidence.extend(rule_evidence(self.rules, ["shelf.short_life_days", "batch.critical_days"], category=category))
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
            near_expiry_amount=_round(near_expiry_amount),
            dead_stock_amount=_round(dead_stock_amount),
            abc_breakdown={abc_class: _round(share, 4) for abc_class, share in abc_breakdown.items()},
            top_risk_skus=top_risk_skus[:5],
            evidence=evidence,
        )

    def _get_category(self, category_id: str) -> Category:
        """按 ID 读取品类；API 层传入不存在的品类时在这里显式失败。"""
        for category in self.repository.categories():
            if category.category_id == category_id:
                return category
        raise ValueError(f"Unknown category_id: {category_id}")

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
        """将品类 DII、核心缺货和短保属性映射成 P0-P3。
        P0 优先保护供给和短保损耗：核心 SKU 只要低于安全库存就进入最高优先级；
        短保品在高 DII 下也需要立即处理。
        """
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
        """生成核心 SKU 缺货时的 L4 调拨建议。
        这个方法保留在编排服务里，是因为它依赖共享的缺货损失率规则和 SKU 成本；
        真正的调拨净收益计算仍交给 L4/计算工具端点完成。
        """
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
