"""验证图结构与业务路径"""
from __future__ import annotations

import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.core.config import settings
from app.repository import NebulaGraphQueryRepository
from ontology.rules import GraphRuleSource
from scripts.seed_demo_ontology import DEMO_ACTION_ID, DEMO_RISK_EVENT_ID

GRAPH_SPACE = "xhawk_ontology"

EXPECTED_TAGS = {
    "Organization",
    "Region",
    "Warehouse",
    "ProductCategory",
    "SKU",
    "ReplenishmentPolicy",
    "OnhandInventory",
    "BatchLot",
    "SKUCost",
    "CostFinance",
    "DemandForecast",
    "PurchaseOrder",
    "TransferInTransit",
    "RiskEvent",
    "ActionRecommendation",
    "RulePolicy",
    "OntologyRule",
}

EXPECTED_EDGES = {
    "ORG_HAS_REGION",
    "REGION_HAS_WAREHOUSE",
    "CAT_HAS_SKU",
    "INV_BELONGS_TO_SKU",
    "INV_LOCATED_AT_WH",
    "INV_GOVERNED_BY_POLICY",
    "INV_CONSISTS_OF_BATCH",
    "BATCH_BELONGS_TO_SKU",
    "BATCH_LOCATED_AT_WH",
    "FORECAST_PREDICTS_SKU",
    "FORECAST_SCOPED_TO_WH",
    "INV_PREDICTED_BY_FORECAST",
    "PO_BELONGS_TO_SKU",
    "PO_SHIPS_TO_WAREHOUSE",
    "INV_AFFECTED_BY_PO",
    "TRANSFER_INTRANSIT_FOR_SKU",
    "TRANSFER_TO_WH",
    "RISK_OCCURS_ON_CATEGORY",
    "RISK_OCCURS_ON_SKU",
    "RISK_OCCURS_ON_WAREHOUSE",
    "RISK_RECOMMENDS_ACTION",
    "OVERRIDES_RULE",
}

FORBIDDEN_TAGS = {"OrgWarehouse", "Lot"}


@dataclass(frozen=True)
class SmokeCheck:
    """一条 NebulaGraph 投影 smoke 检查。"""

    name: str
    statement: str
    expected_snippets: tuple[str, ...]


def main() -> int:
    """验证 NebulaGraph DDL、投影写入和关键业务路径。"""
    _configure_console()
    print("NebulaGraph 投影 smoke test")

    tags = _show_names("SHOW TAGS;")
    edges = _show_names("SHOW EDGES;")
    _assert_contains("Tag", tags, EXPECTED_TAGS)
    _assert_absent("Tag", tags, FORBIDDEN_TAGS)
    _assert_contains("Edge", edges, EXPECTED_EDGES)

    tenant_id = settings.tenant_id
    risk_vid = f"{tenant_id}:RiskEvent:{DEMO_RISK_EVENT_ID}"
    action_vid = f"{tenant_id}:ActionRecommendation:{DEMO_ACTION_ID}"

    checks = [
        SmokeCheck(
            "ProductCategory -> SKU",
            f'GO FROM "{tenant_id}:ProductCategory:CAT-FRUIT" OVER CAT_HAS_SKU YIELD dst(edge);',
            (f"{tenant_id}:SKU:MAT-FR-005",),
        ),
        SmokeCheck(
            "OnhandInventory vertex",
            f'FETCH PROP ON OnhandInventory "{tenant_id}:OnhandInventory:MAT-FR-005@SH001" YIELD properties(vertex);',
            ("MAT-FR-005", "SH001", "7600", "2026-07-02"),
        ),
        SmokeCheck(
            "BatchLot vertex",
            f'FETCH PROP ON BatchLot "{tenant_id}:BatchLot:BATCH-PEACH-001" YIELD properties(vertex);',
            ("MAT-FR-005", "SH001", "BATCH-PEACH-001"),
        ),
        SmokeCheck(
            "SKUCost vertex",
            f'FETCH PROP ON SKUCost "{tenant_id}:SKUCost:PP-006" YIELD properties(vertex);',
            ("MAT-FR-005", "10"),
        ),
        SmokeCheck(
            "CostFinance vertex",
            f'FETCH PROP ON CostFinance "{tenant_id}:CostFinance:IA-003" YIELD properties(vertex);',
            ("MAT-FR-005", "SH001", "76000"),
        ),
        SmokeCheck(
            "RiskEvent vertex",
            f'FETCH PROP ON RiskEvent "{risk_vid}" YIELD properties(vertex);',
            ("SKU_OVERSTOCK", "MAT-FR-005", "SH001"),
        ),
        SmokeCheck(
            "RiskEvent -> ActionRecommendation",
            f'GO FROM "{risk_vid}" OVER RISK_RECOMMENDS_ACTION YIELD dst(edge);',
            (action_vid,),
        ),
        SmokeCheck(
            "OntologyRule vertex",
            f'FETCH PROP ON OntologyRule "{tenant_id}:OntologyRule:GLOBAL:GLOBAL:grade.category.dii_p0" YIELD properties(vertex);',
            ("grade.category.dii_p0", "THRESHOLD", "inventory_planning"),
        ),
    ]
    for check in checks:
        _run_check(check)

    repository = NebulaGraphQueryRepository.from_settings(settings)
    category_graph = repository.get_category_sku_graph("CAT-FRUIT")
    if "MAT-FR-005" not in {sku.object_id for sku in category_graph.skus}:
        raise RuntimeError("Nebula adapter 未查到 CAT-FRUIT -> MAT-FR-005")
    risk_path = repository.get_risk_action_path(str(DEMO_RISK_EVENT_ID))
    if str(DEMO_ACTION_ID) not in {action.object_id for action in risk_path.action_recommendations}:
        raise RuntimeError("Nebula adapter 未查到 RiskEvent -> ActionRecommendation")
    print("✓ Nebula read-only adapter")

    # 规则中心必须能通过真实 NebulaGraph 读取 OntologyRule，避免生产配置切到 RULE_SOURCE=nebula 后空跑。
    rules = GraphRuleSource(repository).load_rules()
    if "grade.category.dii_p0" not in {rule.key for rule in rules}:
        raise RuntimeError("GraphRuleSource 未查到 grade.category.dii_p0")
    print(f"✓ GraphRuleSource -> {len(rules)} rules")

    print("✓ NebulaGraph 投影 smoke test 通过")
    return 0


def _show_names(statement: str) -> set[str]:
    output = _run_nebula(statement)
    names = set(re.findall(r'"([^"]+)"', output))
    print(f"✓ {statement.rstrip(';')} -> {len(names)}")
    return names


def _run_check(check: SmokeCheck) -> None:
    output = _run_nebula(check.statement)
    missing = [snippet for snippet in check.expected_snippets if snippet not in output]
    if missing:
        raise RuntimeError(f"{check.name} 缺少期望输出: {missing}\n{output[:1000]}")
    print(f"✓ {check.name}")


def _assert_contains(label: str, actual: set[str], expected: set[str]) -> None:
    missing = sorted(expected - actual)
    if missing:
        raise RuntimeError(f"{label} 缺失: {missing}")
    print(f"✓ {label} 命名校验通过")


def _assert_absent(label: str, actual: set[str], forbidden: set[str]) -> None:
    present = sorted(forbidden & actual)
    if present:
        raise RuntimeError(f"{label} 中出现旧 alias: {present}")
    print(f"✓ {label} 旧 alias 校验通过")


def _run_nebula(statement: str) -> str:
    full_statement = f"USE {GRAPH_SPACE}; {statement}"
    cmd = [
        "docker",
        "exec",
        "-i",
        "xhawk-nebula-console",
        "nebula-console",
        "-addr",
        "nebula-graphd",
        "-port",
        "9669",
        "-u",
        "root",
        "-p",
        "nebula",
        "-e",
        full_statement,
    ]
    result = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30)
    output = (result.stdout or "") + (result.stderr or "")
    if result.returncode != 0 or "ERROR" in output:
        raise RuntimeError(f"NebulaGraph 语句执行失败: {statement}\n{output[:1000]}")
    return output


def _configure_console() -> None:
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if callable(reconfigure):
            reconfigure(encoding="utf-8", errors="replace")


if __name__ == "__main__":
    raise SystemExit(main())
