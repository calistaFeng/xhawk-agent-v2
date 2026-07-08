from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final

_MISSING: Final = object()
_DEFAULT_RULE_PATH = Path(__file__).resolve().parent / "rules" / "default_ontology_rules.json"


@dataclass(frozen=True)
class OntologyRule:
    """单条本体规则配置。

    scope 支持 GLOBAL/CATEGORY/SKU，target_id 在 GLOBAL 规则中固定为空。
    """

    key: str
    value: Any
    scope: str = "GLOBAL"
    target_id: str | None = None
    value_type: str | None = None
    description: str | None = None
    version: int = 1


@dataclass(frozen=True)
class RuleMatch:
    """规则解析结果。

    记录最终命中的规则值、命中层级和版本，用于诊断证据或调试。
    """

    key: str
    value: Any
    scope: str
    target_id: str | None
    version: int


class RuleResolver:
    """受控本体规则的内存解析器。
    读取优先级为 SKU 覆盖、CATEGORY 覆盖、GLOBAL 默认值；该顺序是诊断
    和计算服务共享的规则治理边界。
    """

    def __init__(self, rules: list[OntologyRule]) -> None:
        """初始化规则解析器。

        Args:
            rules (list[OntologyRule]): 已解析的规则列表。
        """
        self._rules: dict[tuple[str, str | None, str], OntologyRule] = {}
        for rule in rules:
            # GLOBAL 规则不绑定 target_id，CATEGORY/SKU 规则保留目标 ID。
            scope = rule.scope.upper()
            target_id = rule.target_id if scope != "GLOBAL" else None
            self._rules[(scope, target_id, rule.key)] = OntologyRule(
                key=rule.key,
                value=rule.value,
                scope=scope,
                target_id=target_id,
                value_type=rule.value_type,
                description=rule.description,
                version=rule.version,
            )

    @classmethod
    def load(cls, path: str | Path) -> RuleResolver:
        """从 JSON 文件加载规则。

        Args:
            path (str | Path): 规则文件路径，支持列表或 {"rules": [...]} 两种结构。

        Returns:
            RuleResolver: 已构建索引的规则解析器。
        """
        raw = json.loads(Path(path).read_text(encoding="utf-8"))
        rows = raw["rules"] if isinstance(raw, dict) and "rules" in raw else raw
        if not isinstance(rows, list):
            raise ValueError("Rule file must contain a list of rules or a {'rules': [...]} object.")
        rules = [
            OntologyRule(
                key=str(row["key"]),
                value=row.get("value"),
                scope=str(row.get("scope", "GLOBAL")),
                target_id=str(row["target_id"]) if row.get("target_id") is not None else None,
                value_type=str(row["value_type"]) if row.get("value_type") is not None else None,
                description=str(row["description"]) if row.get("description") is not None else None,
                version=int(row.get("version", 1)),
            )
            for row in rows
        ]
        return cls(rules)

    @classmethod
    def load_default(cls) -> RuleResolver:
        """加载项目默认规则文件。"""
        return cls.load(_DEFAULT_RULE_PATH)

    def get(
        self,
        key: str,
        sku: Any | None = None,
        category: Any | None = None,
        default: Any = _MISSING,
    ) -> Any:
        """获取规则值。

        Args:
            key (str): 规则键。
            sku (Any | None): SKU 对象、字典或 SKU ID，用于 SKU 级覆盖。
            category (Any | None): 品类对象、字典或品类 ID，用于品类级覆盖。
            default (Any): 未命中时返回的默认值；不传则抛出 KeyError。

        Returns:
            Any: 命中的规则值。
        """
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

        解析优先级固定为 SKU > CATEGORY > GLOBAL > default。
        """
        sku_id = self._id_from(sku, "sku_id")
        category_id = self._id_from(category, "category_id")
        if category_id is None and sku is not None:
            category_id = self._id_from(sku, "category_id")

        # 按覆盖优先级逐层查找，先命中即返回。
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
