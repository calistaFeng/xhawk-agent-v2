"""库存通 报告组装器。

本模块只做“响应拼装”，不重新计算业务指标：

- L1/L2/L3 分析器负责生产事实、风险、证据和建议动作。
- 这里负责把已有诊断结果塞进 `InventoryDiagnosisReport` 的统一信封。
- 这样可以避免汇总层再次解释规则，减少 Dify-facing contract 与底层诊断逻辑漂移。
"""

from __future__ import annotations

from typing import Literal

from app.schemas import (
    L1DiagnosisResponse,
    L2DiagnosisResponse,
    L3DiagnosisResponse,
    ReportScope,
    RiskEvent,
)

from ..schemas import InventoryDiagnosisReport

# Severity 字符串按 "P0" < "P1" < "P2" < "P3" 的字典序恰好等于优先级顺序，
# 可以直接用 min() 取最严重的一个，不需要额外的排序映射表。
_DEFAULT_SEVERITY = "P3"


def _round(value: float, digits: int = 2) -> float:
    """与 DiagnosisService._round 保持一致的精度处理，避免报告里出现过长小数。"""
    return round(float(value), digits)


def _worst_severity(risk_events: list[RiskEvent]) -> str:
    """从风险事件中取最高优先级，供只有 L3 时推导报告严重级别。"""
    if not risk_events:
        return _DEFAULT_SEVERITY
    return min(event.severity.value for event in risk_events)


def _status_from_risk_events(risk_events: list[RiskEvent]) -> str:
    """根据风险事件类型推导报告状态。
    L3 响应本身没有品类级 `status` 字段，因此报告信封需要从风险集合反推一个
    最接近业务语义的状态。这里的优先级遵循处置紧急度：核心缺货 > 超储/异常补货 >
    短保损耗 > 健康。
    """
    risk_types = {event.risk_type for event in risk_events}
    if "CORE_SHORTAGE" in risk_types or "CORE_SKU_WAREHOUSE_SHORTAGE" in risk_types:
        return "ShortageRisk"
    if risk_types & {"SKU_OVERSTOCK", "SKU_WAREHOUSE_OVERSTOCK", "ABNORMAL_REPLENISHMENT"}:
        return "Overstock"
    if "PERISHABLE_SKU_WAREHOUSE_RISK" in risk_types:
        return "PerishabilityRisk"
    return "Healthy"


def _drill_down_targets(
    l1: L1DiagnosisResponse | None,
    l2: L2DiagnosisResponse | None,
    l3: L3DiagnosisResponse | None,
) -> dict:
    """把可继续下钻的目标 ID 暴露给汇聚 Agent。
    - L1 只暴露品类，保持“全局总览不默认展开 SKU”的产品边界。
    - L2 暴露 L3 需要的 SKU 目标，让用户从品类根因继续定位 SKU×仓实例。
    - L3 暴露需要进入 L4 调拨优化的 SKU，避免把所有 SKU 都推到执行层。
    """
    targets: dict = {}
    if l1 is not None:
        targets["l2_category_ids"] = [category.category_id for category in l1.top_categories]
    if l2 is not None:
        targets["l3_sku_ids"] = [
            row["sku_id"] for row in l2.drill_down_targets if isinstance(row, dict) and row.get("sku_id")
        ]
    if l3 is not None:
        targets["l4_sku_ids"] = [
            risk.sku_id for risk in l3.sku_warehouse_risks if risk.suggested_next_step == "DRILL_TO_L4"
        ]
    return targets


def assemble_inventory_report(
    scope: ReportScope,
    l1: L1DiagnosisResponse | None = None,
    l2: L2DiagnosisResponse | None = None,
    l3: L3DiagnosisResponse | None = None,
) -> InventoryDiagnosisReport:
    """把 L1-L3DiagnosisResponse 组装成 InventoryDiagnosisReport 骨架。
    - `diagnosis_level` 取传入响应中最深的一级（L3 > L2 > L1）。
    - `status`/`severity` 优先取更具体的下钻层级（L2 的品类摘要或 L3 的风险事件），
      因为下钻层级比 L1 全局判断更贴近本次诊断范围的真实情况；只有 L1 时才用 L1 自带的判断。
    - `narrative` 恒为 None；当前对外主报告由 `InventoryAnalysisReport` 承载。

    Raises:
        ValueError: l1/l2/l3 均为 None 时，没有可组装的数据。
    """
    if l1 is None and l2 is None and l3 is None:
        raise ValueError("assemble_inventory_report 至少需要 l1/l2/l3 中的一个诊断响应")

    diagnosis_level: Literal["L1", "L2", "L3"]
    if l3 is not None:
        diagnosis_level = "L3"
    elif l2 is not None:
        diagnosis_level = "L2"
    else:
        diagnosis_level = "L1"

    snapshot_id = (l1 or l2 or l3).snapshot_id  # type: ignore[union-attr]

    risk_events: list[RiskEvent] = []
    action_recommendations = []
    # 风险事件和建议动作是跨层汇总字段。这里保持原始对象，不做二次去重或改写，
    # 便于前端/Dify 追溯每条建议来自哪一级诊断。
    for response in (l1, l2, l3):
        if response is not None:
            risk_events.extend(response.risk_events)
            action_recommendations.extend(response.action_recommendations)

    # 报告信封的状态优先取更深层级：L2 是品类范围内的真实状态；L1 是全局状态；
    # 只有单独调用 L3 时，才从 SKU×仓风险事件集合反推出一个状态。
    if l2 is not None:
        status = l2.status.value
        severity = l2.severity.value
    elif l1 is not None:
        status = l1.status.value
        severity = l1.severity.value
    else:
        status = _status_from_risk_events(risk_events)
        severity = _worst_severity(risk_events)

    return InventoryDiagnosisReport(
        report_id=f"INV-REPORT-{snapshot_id}",
        snapshot_id=snapshot_id,
        scope=scope,
        diagnosis_level=diagnosis_level,
        status=status,
        severity=severity,
        total_inventory_value=_round(l1.total_inventory_value) if l1 is not None else 0.0,
        global_dii=_round(l1.global_dii) if l1 is not None else None,
        top_categories=[category.model_dump() for category in l1.top_categories] if l1 is not None else [],
        risk_events=risk_events,
        action_recommendations=action_recommendations,
        drill_down_targets=_drill_down_targets(l1, l2, l3),
    )
