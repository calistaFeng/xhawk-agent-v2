"""本体规则中心内存解析器。"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Final, Self

from .models import OntologyRule, RuleMatch
from .sources import JsonRuleSource, RuleSource

_MISSING: Final = object()
_DEFAULT_RULE_PATH = Path(__file__).resolve().parents[2] / "app" / "rules" / "default_ontology_rules.json"


class RuleResolver:
    """受控本体规则的内存解析中心。
    规则中心负责三件事：
    - 统一收口 JSON、图谱、数据库 等不同规则来源。
    - 固定 SKU > CATEGORY > GLOBAL > default 的覆盖优先级。
    - 返回可审计的 RuleMatch，让诊断证据知道命中的规则层级和版本。
    """

    def __init__(self, rules: list[OntologyRule]) -> None:
        self._rules: dict[tuple[str, str | None, str], OntologyRule] = {}
        for rule in rules:
            normalized = self._normalize_rule(rule)
            self._rules[(normalized.scope, normalized.target_id, normalized.key)] = normalized

    @classmethod
    def from_source(cls, source: RuleSource) -> Self:
        """从可插拔规则源创建规则中心。"""
        return cls(source.load_rules())

    @classmethod
    def load(cls, path: str | Path) -> Self:
        """从 JSON 文件加载规则。"""
        return cls.from_source(JsonRuleSource(path))

    @classmethod
    def load_default(cls) -> Self:
        """加载项目默认规则文件。"""
        return cls.load(_DEFAULT_RULE_PATH)

    def get(
        self,
        key: str,
        sku: Any | None = None,
        category: Any | None = None,
        default: Any = _MISSING,
    ) -> Any:
        """获取规则值。"""
        match = self.resolve(key, sku=sku, category=category, default=default)
        return match.value

    def resolve(
        self,
        key: str,
        sku: Any | None = None,
        category: Any | None = None,
        default: Any = _MISSING,
    ) -> RuleMatch:
        """解析规则并返回命中详情。

        覆盖顺序固定为 SKU > CATEGORY > GLOBAL > default。
        """
        sku_id = self._id_from(sku, "sku_id")
        category_id = self._id_from(category, "category_id")
        if category_id is None and sku is not None:
            category_id = self._id_from(sku, "category_id")

        candidates = (
            ("SKU", sku_id),
            ("CATEGORY", category_id),
            ("GLOBAL", None),
        )
        for scope, target_id in candidates:
            if scope != "GLOBAL" and target_id is None:
                continue
            rule = self._rules.get((scope, target_id, key))
            if rule is not None:
                return RuleMatch(
                    key=rule.key,
                    value=rule.value,
                    scope=rule.scope,
                    target_id=rule.target_id,
                    version=rule.version,
                    rule_type=rule.rule_type,
                    unit=rule.unit,
                    business_owner=rule.business_owner,
                    calibration_required=rule.calibration_required,
                    source=rule.source,
                )

        if default is not _MISSING:
            return RuleMatch(key=key, value=default, scope="DEFAULT", target_id=None, version=0)
        raise KeyError(f"Rule not found: {key}")

    def values(
        self,
        keys: list[str] | tuple[str, ...],
        sku: Any | None = None,
        category: Any | None = None,
    ) -> dict[str, Any]:
        """批量获取多个规则值。"""
        return {key: self.get(key, sku=sku, category=category) for key in keys}

    def matches(
        self,
        keys: list[str] | tuple[str, ...],
        sku: Any | None = None,
        category: Any | None = None,
    ) -> dict[str, RuleMatch]:
        """批量获取多个规则的命中详情。"""
        return {key: self.resolve(key, sku=sku, category=category) for key in keys}

    def rules(self) -> list[OntologyRule]:
        """返回规则快照，供规则目录、审计页面或测试使用。"""
        return list(self._rules.values())

    @staticmethod
    def _normalize_rule(rule: OntologyRule) -> OntologyRule:
        """规范化 scope 和 GLOBAL target_id。"""
        scope = rule.scope.upper()
        target_id = rule.target_id if scope != "GLOBAL" else None
        return OntologyRule(
            key=rule.key,
            value=rule.value,
            scope=scope,
            target_id=target_id,
            value_type=rule.value_type,
            description=rule.description,
            version=rule.version,
            unit=rule.unit,
            rule_type=rule.rule_type,
            business_owner=rule.business_owner,
            configurable=rule.configurable,
            calibration_required=rule.calibration_required,
            effective_from=rule.effective_from,
            updated_by=rule.updated_by,
            source=rule.source,
        )

    @staticmethod
    def _id_from(value: Any | None, attr: str) -> str | None:
        """从对象、字典或字符串中提取规则匹配 ID。"""
        if value is None:
            return None
        if isinstance(value, str):
            return value
        if isinstance(value, dict):
            raw = value.get(attr)
            return str(raw) if raw is not None else None
        raw = getattr(value, attr, None)
        return str(raw) if raw is not None else None
