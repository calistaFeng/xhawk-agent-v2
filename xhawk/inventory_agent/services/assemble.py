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
    if not risk_events:
        return _DEFAULT_SEVERITY
    return min(event.severity.value for event in risk_events)


def _status_from_risk_events(risk_events: list[RiskEvent]) -> str:
    risk_types = {event.risk_type for event in risk_events}
    if "CORE_SHORTAGE" in risk_types:
        return "ShortageRisk"
    if "SKU_OVERSTOCK" in risk_types:
        return "Overstock"
    return "Healthy"


def _drill_down_targets(
    l1: L1DiagnosisResponse | None,
    l2: L2DiagnosisResponse | None,
    l3: L3DiagnosisResponse | None,
) -> dict:
    """把可以继续下钻的目标 ID 暴露出来，供汇聚 Agent 或用户追问时定位下一步。"""
    targets: dict = {}
    if l1 is not None:
        targets["l2_category_ids"] = [category.category_id for category in l1.top_categories]
    if l2 is not None:
        targets["l3_sku_ids"] = [
            sku["sku_id"] for sku in l2.drill_down_skus if isinstance(sku, dict) and sku.get("sku_id")
        ]
    if l3 is not None:
        targets["l4_sku_ids"] = [
            event.target_id for event in l3.risk_events if event.target_type == "SKU"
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
    - `narrative` 恒为 None，由 Dify LLM 节点填充后调用 validate-report 校验。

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
    for response in (l1, l2, l3):
        if response is not None:
            risk_events.extend(response.risk_events)
            action_recommendations.extend(response.action_recommendations)

    if l2 is not None:
        status = l2.category.status.value
        severity = l2.category.severity.value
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
        narrative=None,
    )
