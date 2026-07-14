"""规则源适配器。
当前 先实现 JSON 规则源，
未来可以在同一个接口下增加 GraphRuleSource 或 DatabaseRuleSource。
规则使用方只依赖 RuleResolver，不直接关心规则从哪里加载。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Protocol

from .models import OntologyRule


class RuleSource(Protocol):
    """规则源协议。
    任意规则来源只要能返回 `OntologyRule` 列表，就可以接入规则中心。
    """
    def load_rules(self) -> list[OntologyRule]:
        """加载规则列表。"""


class JsonRuleSource:
    """从 JSON 文件加载规则。
    支持历史格式 `[{...}]` 和当前格式 `{"rules": [{...}]}`。解析时兼容新增治理字段，
    因此旧规则文件不需要一次性补齐所有企业级元数据。
    """

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)

    def load_rules(self) -> list[OntologyRule]:
        """读取 JSON 并转换为规则中心领域模型。"""
        raw = json.loads(self.path.read_text(encoding="utf-8"))
        rows = raw["rules"] if isinstance(raw, dict) and "rules" in raw else raw
        if not isinstance(rows, list):
            raise ValueError("Rule file must contain a list of rules or a {'rules': [...]} object.")
        return [self._parse_rule(row) for row in rows]

    def _parse_rule(self, row: object) -> OntologyRule:
        """解析单条规则配置。"""
        if not isinstance(row, dict):
            raise ValueError("Each rule row must be a JSON object.")
        return OntologyRule(
            key=str(row["key"]),
            value=_coerce_rule_value(row.get("value"), row.get("value_type")),
            scope=str(row.get("scope", "GLOBAL")),
            target_id=str(row["target_id"]) if row.get("target_id") is not None else None,
            value_type=str(row["value_type"]) if row.get("value_type") is not None else None,
            description=str(row["description"]) if row.get("description") is not None else None,
            version=int(row.get("version", 1)),
            unit=str(row["unit"]) if row.get("unit") is not None else None,
            rule_type=str(row["rule_type"]) if row.get("rule_type") is not None else None,
            business_owner=str(row["business_owner"]) if row.get("business_owner") is not None else None,
            configurable=_coerce_bool(row.get("configurable", True)),
            calibration_required=_coerce_bool(row.get("calibration_required", False)),
            effective_from=str(row["effective_from"]) if row.get("effective_from") is not None else None,
            updated_by=str(row["updated_by"]) if row.get("updated_by") is not None else None,
            source=str(row["source"]) if row.get("source") is not None else "json",
        )


class RuleGraphQuery(Protocol):
    """GraphRuleSource 需要的最小图谱查询接口。

    生产运行时应传入 `NebulaGraphQueryRepository.from_settings()` 创建的真实查询器，
    由 `lookup_tag()` 连接 NebulaGraph 读取 `OntologyRule` Tag。fake query 只用于
    单元测试隔离外部数据库，不能代表生产数据来源。
    """
    def lookup_tag(self, tag: str, fields: list[str]) -> list[dict[str, Any]]:
        """读取指定 Tag 的字段行。"""


class GraphRuleSource:
    """从 NebulaGraph `OntologyRule` Tag 加载规则。
    运行时仍把规则全量加载到内存 `RuleResolver`，避免每个 SKU×仓计算都访问图谱。
    `OVERRIDES_RULE` Edge 用于图谱治理和关系可视化；执行侧依赖规则节点上的
    `scope/target_id` 字段完成三级覆盖解析。
    """
    FIELDS = [
        "rule_key",
        "value_json",
        "value_type",
        "scope",
        "target_id",
        "unit",
        "rule_type",
        "business_owner",
        "configurable",
        "calibration_required",
        "description",
        "version",
        "effective_from",
        "updated_by",
        "source",
        "tenant_id",
    ]

    def __init__(self, query: RuleGraphQuery) -> None:
        self.query = query

    def load_rules(self) -> list[OntologyRule]:
        """从图谱读取规则节点并转换为统一模型。"""
        rows = self.query.lookup_tag("OntologyRule", self.FIELDS)
        if not rows:
            raise RuntimeError("NebulaGraph OntologyRule returned no rows; rule center cannot start with an empty graph rule source.")
        return [self._parse_row(row) for row in rows]

    def _parse_row(self, row: dict[str, Any]) -> OntologyRule:
        """解析单个 OntologyRule 节点。"""
        return OntologyRule(
            key=str(row["rule_key"]),
            value=_coerce_rule_value(row.get("value_json"), row.get("value_type")),
            scope=str(row.get("scope") or "GLOBAL"),
            target_id=str(row["target_id"]) if row.get("target_id") not in {None, ""} else None,
            value_type=str(row["value_type"]) if row.get("value_type") is not None else None,
            description=str(row["description"]) if row.get("description") is not None else None,
            version=int(row.get("version") or 1),
            unit=str(row["unit"]) if row.get("unit") is not None else None,
            rule_type=str(row["rule_type"]) if row.get("rule_type") is not None else None,
            business_owner=str(row["business_owner"]) if row.get("business_owner") is not None else None,
            configurable=_coerce_bool(row.get("configurable", True)),
            calibration_required=_coerce_bool(row.get("calibration_required", False)),
            effective_from=str(row["effective_from"]) if row.get("effective_from") is not None else None,
            updated_by=str(row["updated_by"]) if row.get("updated_by") is not None else None,
            source=str(row["source"]) if row.get("source") is not None else "nebula",
        )


def _coerce_rule_value(value: Any, value_type: Any | None) -> Any:
    """按规则类型解析值，兼容 JSON 文件和 NebulaGraph 字符串属性。

    NebulaGraph 属性中数组/对象通常以 JSON 字符串保存，因此这里统一做一次轻量解析。
    """
    if value is None:
        return None
    normalized_type = str(value_type or "").lower()
    if normalized_type in {"array", "object"} and isinstance(value, str):
        return json.loads(value)
    if normalized_type in {"number", "float"}:
        return float(value)
    if normalized_type == "integer":
        return int(value)
    if normalized_type == "boolean":
        return _coerce_bool(value)
    if isinstance(value, str):
        # 图谱中的 value_json 统一保存 JSON 文本，既可能是数组/对象，也可能是字符串标量。
        try:
            return json.loads(value)
        except json.JSONDecodeError:
            return value
    return value


def _coerce_bool(value: Any) -> bool:
    """解析图谱/JSON 中的布尔值，兼容 true/false 字符串。"""
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        return value.strip().lower() in {"true", "1", "yes", "y"}
    return bool(value)
