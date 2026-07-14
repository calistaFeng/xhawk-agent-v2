"""把规则中心 JSON 投影到 NebulaGraph。

本脚本负责把 `app/rules/default_ontology_rules.json` 中的企业级治理字段写入
`OntologyRule` Tag，并用 `OVERRIDES_RULE` Edge 表达规则覆盖关系。
默认只生成 nGQL 文件；追加 `--execute` 才会真实写入 NebulaGraph。
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.core.config import settings

GRAPH_SPACE = "xhawk_ontology"
DEFAULT_POLICY_ID = "DEFAULT_INVENTORY_RULE_POLICY"
DEFAULT_POLICY_NAME = "默认库存诊断规则策略"


def main() -> int:
    """脚本入口：生成规则投影 nGQL，并按需写入 NebulaGraph。"""
    _configure_console()
    args = _parse_args()
    rules = _load_rules(Path(args.input))
    statements = render_rule_projection(
        rules,
        tenant_id=args.tenant_id,
        policy_id=args.policy_id,
        policy_name=args.policy_name,
    )

    output_path = Path(args.output)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text("\n".join(statements) + "\n", encoding="utf-8")
    print(f"生成规则投影文件: {output_path}")
    print(f"OntologyRule: {len(rules)}")
    print(f"OVERRIDES_RULE: {len(rules)}")

    if args.execute:
        return execute_statements(statements)
    print("未执行 NebulaGraph 写入；如需执行请追加 --execute。")
    return 0


def render_rule_projection(
    rules: list[dict[str, Any]],
    *,
    tenant_id: str,
    policy_id: str,
    policy_name: str,
) -> list[str]:
    """把规则 JSON 渲染为可重复执行的 nGQL 语句。"""
    now = datetime.now()
    statements = [f"USE {GRAPH_SPACE};"]
    policy_vid = _vid(tenant_id, "RulePolicy", policy_id)
    statements.append(
        "INSERT VERTEX RulePolicy("
        "policy_id, policy_name, tenant_id, description, version, effective_from, updated_by"
        f") VALUES {_ngql_string(policy_vid)}:("
        f"{_ngql_string(policy_id)}, {_ngql_string(policy_name)}, {_ngql_string(tenant_id)}, "
        f"{_ngql_string('Inventory agent default governed rule policy')}, 1, {_ngql_datetime(now)}, "
        f"{_ngql_string('project_rules_to_nebula')});"
    )

    for rule in rules:
        normalized = _normalize_rule(rule)
        rule_vid = _rule_vid(tenant_id, normalized)
        fields = [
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
        values = [_ngql_value(normalized.get(field)) for field in fields]
        statements.append(
            f"INSERT VERTEX OntologyRule({', '.join(fields)}) "
            f"VALUES {_ngql_string(rule_vid)}:({', '.join(values)});"
        )

        source_vid = _override_source_vid(tenant_id, normalized, policy_vid)
        edge_props = {
            "scope": normalized["scope"],
            "target_id": normalized["target_id"],
            "priority": _scope_priority(str(normalized["scope"])),
            "effective_from": normalized.get("effective_from"),
            "reason": "default rule projection",
            "updated_by": normalized.get("updated_by") or "project_rules_to_nebula",
            "tenant_id": tenant_id,
        }
        statements.append(_render_edge("OVERRIDES_RULE", source_vid, rule_vid, edge_props))

    return statements


def execute_statements(statements: list[str]) -> int:
    """通过 nebula-console 执行规则投影语句。"""
    success_count = 0
    fail_count = 0
    for index, statement in enumerate(statements, start=1):
        if statement == f"USE {GRAPH_SPACE};":
            continue
        result = _run_nebula(f"USE {GRAPH_SPACE}; {statement}")
        output = (result.stdout or "") + (result.stderr or "")
        if result.returncode != 0 or "ERROR" in output:
            fail_count += 1
            print(f"✗ 规则投影语句 {index}: 执行失败")
            print(output[:800])
        else:
            success_count += 1
    print(f"规则投影执行结果: {success_count} 成功, {fail_count} 失败")
    return 0 if fail_count == 0 else 1


def _load_rules(path: Path) -> list[dict[str, Any]]:
    """读取规则 JSON，要求至少包含一条规则，避免空规则误入图谱。"""
    raw = json.loads(path.read_text(encoding="utf-8"))
    rows = raw["rules"] if isinstance(raw, dict) and "rules" in raw else raw
    if not isinstance(rows, list) or not rows:
        raise ValueError("Rule file must contain a non-empty rules list.")
    return [row for row in rows if isinstance(row, dict)]


def _normalize_rule(rule: dict[str, Any]) -> dict[str, Any]:
    """规范化规则字段；GLOBAL 规则的 target_id 固定为空字符串。"""
    scope = str(rule.get("scope") or "GLOBAL").upper()
    target_id = "" if scope == "GLOBAL" else str(rule.get("target_id") or "")
    value = rule.get("value")
    return {
        "rule_key": str(rule["key"]),
        "value_json": json.dumps(value, ensure_ascii=False),
        "value_type": str(rule.get("value_type") or _infer_value_type(value)),
        "scope": scope,
        "target_id": target_id,
        "unit": _optional_string(rule.get("unit")),
        "rule_type": _optional_string(rule.get("rule_type")),
        "business_owner": _optional_string(rule.get("business_owner")),
        "configurable": _coerce_bool(rule.get("configurable", True)),
        "calibration_required": _coerce_bool(rule.get("calibration_required", False)),
        "description": _optional_string(rule.get("description")),
        "version": int(rule.get("version") or 1),
        "effective_from": _optional_string(rule.get("effective_from")),
        "updated_by": _optional_string(rule.get("updated_by")) or "xhawk_rule_center",
        "source": "nebula",
    }


def _override_source_vid(tenant_id: str, rule: dict[str, Any], policy_vid: str) -> str:
    """根据规则作用域确定覆盖边起点。

    GLOBAL 规则从 RulePolicy 指向 OntologyRule；CATEGORY/SKU 规则从对应业务实体指向规则。
    """
    scope = str(rule["scope"])
    target_id = str(rule.get("target_id") or "")
    if scope == "CATEGORY" and target_id:
        return _vid(tenant_id, "ProductCategory", target_id)
    if scope == "SKU" and target_id:
        return _vid(tenant_id, "SKU", target_id)
    return policy_vid


def _render_edge(edge_type: str, src_vid: str, dst_vid: str, props: dict[str, Any]) -> str:
    """渲染单条 Edge 写入语句。"""
    fields = list(props)
    values = [_ngql_value(props[field]) for field in fields]
    return (
        f"INSERT EDGE {edge_type}({', '.join(fields)}) "
        f"VALUES {_ngql_string(src_vid)}->{_ngql_string(dst_vid)}:({', '.join(values)});"
    )


def _rule_vid(tenant_id: str, rule: dict[str, Any]) -> str:
    """生成稳定规则 VID，便于重复投影覆盖同一规则节点。"""
    scope = str(rule["scope"])
    target_id = str(rule.get("target_id") or "GLOBAL")
    rule_key = str(rule["rule_key"])
    return _vid(tenant_id, "OntologyRule", f"{scope}:{target_id}:{rule_key}")


def _vid(tenant_id: str, tag: str, natural_key: str) -> str:
    return f"{tenant_id}:{tag}:{natural_key}"


def _scope_priority(scope: str) -> int:
    """规则覆盖优先级与 RuleResolver 保持一致：SKU > CATEGORY > GLOBAL。"""
    return {"SKU": 300, "CATEGORY": 200, "GLOBAL": 100}.get(scope.upper(), 0)


def _infer_value_type(value: Any) -> str:
    """缺省值类型推断，仅用于规则治理元数据兜底。"""
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, int):
        return "integer"
    if isinstance(value, float):
        return "number"
    if isinstance(value, list):
        return "array"
    if isinstance(value, dict):
        return "object"
    return "string"


def _coerce_bool(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        return value.strip().lower() in {"true", "1", "yes", "y"}
    return bool(value)


def _optional_string(value: Any) -> str | None:
    if value in {None, ""}:
        return None
    return str(value)


def _ngql_value(value: Any) -> str:
    """把 Python 值转换为 NebulaGraph 属性字面量。"""
    if value is None:
        return "NULL"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int | float):
        return str(value)
    if isinstance(value, datetime):
        return _ngql_datetime(value)
    if _looks_like_date(str(value)):
        return _ngql_datetime(datetime.fromisoformat(str(value)))
    return _ngql_string(str(value))


def _ngql_datetime(value: datetime) -> str:
    return f'datetime("{value.replace(tzinfo=None).isoformat(timespec="seconds")}")'


def _ngql_string(value: str) -> str:
    return json.dumps(value, ensure_ascii=False)


def _looks_like_date(value: str) -> bool:
    try:
        datetime.fromisoformat(value)
    except ValueError:
        return False
    return "-" in value[:10]


def _run_nebula(statement: str) -> subprocess.CompletedProcess[str]:
    cmd = [
        "docker",
        "exec",
        "-i",
        settings.nebula_console_container,
        "nebula-console",
        "-addr",
        settings.nebula_graph_addr,
        "-port",
        str(settings.nebula_graph_port),
        "-u",
        settings.nebula_user,
        "-p",
        settings.nebula_password,
        "-e",
        statement,
    ]
    return subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30)


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Project ontology rules JSON into NebulaGraph.")
    parser.add_argument("--input", default="app/rules/default_ontology_rules.json")
    parser.add_argument("--output", default="db/generated/nebula_rule_projection.ngql")
    parser.add_argument("--tenant-id", default=settings.tenant_id)
    parser.add_argument("--policy-id", default=DEFAULT_POLICY_ID)
    parser.add_argument("--policy-name", default=DEFAULT_POLICY_NAME)
    parser.add_argument("--execute", action="store_true", help="执行生成的 nGQL；默认只生成文件。")
    return parser.parse_args()


def _configure_console() -> None:
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if callable(reconfigure):
            reconfigure(encoding="utf-8", errors="replace")


if __name__ == "__main__":
    raise SystemExit(main())
