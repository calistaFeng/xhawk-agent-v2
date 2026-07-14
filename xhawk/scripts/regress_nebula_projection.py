"""NebulaGraph 投影回归入口。

该脚本用于后续图谱投影回归检查：
1. 回填 object_link 关系边（CAT_HAS_SKU 等 7 种边的数据来源）。
2. 刷新 PostgreSQL -> NebulaGraph 投影写入。
3. 校验 NebulaGraph Tag/Edge 和关键图路径。
4. 校验 FastAPI 在 repository_type=nebula 下能读取主读路径数据。
"""
from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent


def main() -> int:
    """按固定顺序执行 NebulaGraph 投影回归检查。"""
    _configure_console()
    args = _parse_args()

    print("NebulaGraph 投影回归检查")
    if args.seed:
        _run_step("PostgreSQL seed 数据刷新", "seed_demo_ontology.py")
    if args.ddl:
        _run_step("NebulaGraph DDL 创建/刷新", "execute_nebula_ddl.py")
        _run_step("NebulaGraph 规则 Schema 创建/刷新", "execute_nebula_ddl.py", "ontology\\schema\\ontology_rule_schema.ngql")

    _run_step("object_link 关系边回填", "backfill_object_links.py")
    _run_step("PostgreSQL -> NebulaGraph 投影写入", "project_postgres_to_nebula.py", "--execute")
    _run_step("规则中心 -> NebulaGraph 投影写入", "project_rules_to_nebula.py", "--execute")
    _run_step("NebulaGraph 图结构和路径 smoke", "smoke_nebula_projection.py")
    _run_step("repository_type=nebula API 主读路径 smoke", "smoke_nebula_api.py")

    print("✓ NebulaGraph 投影回归检查通过")
    return 0


def _run_step(label: str, script_name: str, *args: str) -> None:
    print(f"\n==> {label}")
    cmd = [sys.executable, str(PROJECT_ROOT / "scripts" / script_name), *args]
    result = subprocess.run(cmd, cwd=PROJECT_ROOT, text=True, encoding="utf-8", errors="replace")
    if result.returncode != 0:
        raise SystemExit(result.returncode)


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run NebulaGraph projection regression checks.")
    parser.add_argument("--seed", action="store_true", help="先刷新 PostgreSQL realistic ontology mirror。")
    parser.add_argument("--ddl", action="store_true", help="先执行 NebulaGraph DDL。")
    return parser.parse_args()


def _configure_console() -> None:
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if callable(reconfigure):
            reconfigure(encoding="utf-8", errors="replace")


if __name__ == "__main__":
    raise SystemExit(main())
