"""本体规则中心领域模型定义。"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class OntologyRule:
    """单条本体规则配置。
    scope 支持 GLOBAL/CATEGORY/SKU，target_id 在 GLOBAL 规则中固定为空。
    新增治理字段用于企业级规则中心：
    单位、规则类型、业务 owner、是否可运营配置、是否需要客户标定、生效时间和更新人。
    """
    key: str
    value: Any
    scope: str = "GLOBAL"
    target_id: str | None = None
    value_type: str | None = None
    description: str | None = None
    version: int = 1
    unit: str | None = None
    rule_type: str | None = None
    business_owner: str | None = None
    configurable: bool = True
    calibration_required: bool = False
    effective_from: str | None = None
    updated_by: str | None = None
    source: str | None = None


@dataclass(frozen=True)
class RuleMatch:
    """规则解析结果。
    记录最终命中的规则值、命中层级和版本，
    用于诊断证据、调试和后续审计。
    """
    key: str
    value: Any
    scope: str
    target_id: str | None
    version: int
    rule_type: str | None = None
    unit: str | None = None
    business_owner: str | None = None
    calibration_required: bool = False
    source: str | None = None
