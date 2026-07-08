from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any, cast

import yaml  # type: ignore[import-untyped]

REPO_ROOT = Path(__file__).resolve().parents[2]
SKILL_ROOT = Path(__file__).resolve().parent
REGISTRY_PATH = SKILL_ROOT / "registry.yaml"

HEADER = """# 星航者 Skills 手册

> 该文件由 `starship_agent/skills/` 下的拆分 Skill 生成。
> 维护源是 `starship_agent/skills/registry.yaml` 和各 Skill markdown；不要直接手改 bundle。

本文档供 Dify Workflow 中的星航者 Planning LLM 和 Aggregator LLM 内嵌读取。星航者负责规划与收敛，不替专业 Agent 计算 DII、FEFO、调拨净收益、库存金额或预测指标。

## 全局硬约束

- 工具事实优先：当前库存、金额、DII、SKU、仓库、批次、风险等级、动作建议必须来自 FastAPI Tool、Repository 或专业 Agent 输出。
- 知识库只解释：Knowledge Retrieval 只解释规则、指标、字段和 SOP，不生成当前业务事实。
- 动作需确认：调拨、促销、停采、减采、参数调整必须交给知行者二次确认或审批。
- 状态边界：`SUBMITTED` 只表示已提交或已生成回执，不代表 ERP/WMS/TMS 已执行完成。
- 图谱边界：Agent 不得拼接 SQL 或自由 nGQL；图谱探索只能走语义层白名单或固定 adapter。
"""


def load_registry() -> dict[str, Any]:
    raw = yaml.safe_load(REGISTRY_PATH.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError("registry.yaml must contain a mapping at the top level.")
    return cast(dict[str, Any], raw)


def render_bundle(registry: dict[str, Any]) -> str:
    parts = [HEADER.rstrip(), ""]
    for section in registry["sections"]:
        parts.append(f"## {section['title']}")
        parts.append("")
        for skill in section["skills"]:
            skill_path = REPO_ROOT / skill["file"]
            parts.append(skill_path.read_text(encoding="utf-8").strip())
            parts.append("")
    return "\n".join(parts).rstrip() + "\n"


def output_paths(registry: dict[str, Any]) -> list[Path]:
    return [REPO_ROOT / output for output in registry["bundle_outputs"]]


def write_bundle(content: str, paths: list[Path]) -> None:
    for path in paths:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")


def check_bundle(content: str, paths: list[Path]) -> list[str]:
    mismatches: list[str] = []
    for path in paths:
        if not path.exists():
            mismatches.append(f"missing: {path.relative_to(REPO_ROOT)}")
            continue
        if path.read_text(encoding="utf-8") != content:
            mismatches.append(f"out of sync: {path.relative_to(REPO_ROOT)}")
    return mismatches


def main() -> int:
    parser = argparse.ArgumentParser(description="Build Starship Agent Dify skill bundle.")
    parser.add_argument("--check", action="store_true", help="Check bundle outputs without writing files.")
    args = parser.parse_args()

    registry = load_registry()
    content = render_bundle(registry)
    paths = output_paths(registry)

    if args.check:
        mismatches = check_bundle(content, paths)
        if mismatches:
            for mismatch in mismatches:
                print(mismatch, file=sys.stderr)
            return 1
        print("starvoyager skills bundle ok")
        return 0

    write_bundle(content, paths)
    for path in paths:
        print(f"wrote {path.relative_to(REPO_ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
