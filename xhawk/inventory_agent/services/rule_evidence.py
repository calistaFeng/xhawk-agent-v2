"""规则命中证据工具。

库存通 L1-L3 诊断会把关键 `RuleMatch` 写入现有 EvidenceItem，不新增 API 大字段，
这样 Dify contract 保持稳定，同时报告可以解释“本次判断用了哪条规则”。
"""

from __future__ import annotations

from typing import Any

from app.schemas import EvidenceItem
from ontology.rules import RuleMatch, RuleResolver


def rule_match_evidence(match: RuleMatch) -> EvidenceItem:
    """把规则命中结果转换成标准证据项。"""
    target = match.target_id or "GLOBAL"
    rule_type = match.rule_type or "UNCLASSIFIED"
    owner = match.business_owner or "unknown"
    unit = match.unit or "n/a"
    source = match.source or "unknown"
    return EvidenceItem(
        metric=f"rule.{match.key}",
        value=match.value,
        explanation=(
            f"规则命中：scope={match.scope}, target_id={target}, "
            f"version={match.version}, rule_type={rule_type}, unit={unit}, "
            f"business_owner={owner}, calibration_required={match.calibration_required}, source={source}。"
        ),
    )


def rule_evidence(
    rules: RuleResolver,
    keys: list[str] | tuple[str, ...],
    *,
    sku: Any | None = None,
    category: Any | None = None,
) -> list[EvidenceItem]:
    """批量生成规则证据；只记录能命中的规则。

    诊断主流程已经依赖这些规则，若配置缺失应在主计算处暴露错误；证据补充这里不吞掉
    主流程异常，只用于减少各层手写 RuleMatch 转换代码。
    """
    return [rule_match_evidence(match) for match in rules.matches(keys, sku=sku, category=category).values()]
