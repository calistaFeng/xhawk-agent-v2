# 星航者 Skills 拆分与 Dify Bundle 同步开发摘要

## 背景

星航者第一版采用 Dify 双 LLM 节点 + Skill 手册 + FastAPI 校验接口。上一版将 4 个 Skill 放在单个 `dify_knowledg_retrieval/starvoyager-skills.md` 中，便于 Dify 粘贴，但不利于后续按 Skill 独立迭代。

本次按 B 方案调整：`starship_agent/skills/` 作为唯一维护源，Dify 使用的 `starvoyager-skills.md` 作为同步 bundle。

## 实现内容

- 新增 `starship_agent/skills/registry.yaml`：
  - 定义 Skill 顺序、阶段和 bundle 输出路径。
- 新增拆分 Skill 文件：
  - `starship_agent/skills/planning/intent_recognition.md`
  - `starship_agent/skills/planning/goal_decomposition.md`
  - `starship_agent/skills/aggregation/conflict_resolution.md`
  - `starship_agent/skills/aggregation/strategy_ranking.md`
- 新增生成脚本：
  - `starship_agent/skills/build_bundle.py`
  - 支持生成：`python -m starship_agent.skills.build_bundle`
  - 支持校验：`python -m starship_agent.skills.build_bundle --check`
- 新增本地 bundle：
  - `starship_agent/skills/bundles/starvoyager-skills.md`
- 同步 Dify bundle：
  - `dify_knowledg_retrieval/starvoyager-skills.md`
- 更新 `pyproject.toml`，将 `starship_agent.skills` 及 markdown/yaml 资产纳入包数据。
- 更新文档：
  - `starship_agent/README.md`
  - `docs/dify-facing-contract.md`
  - `docs/project-structure.md`
  - `docs/星航者Agent设计-Skills化意图识别与目标拆解.md`
- 更新 `tests/test_starship_agent.py`，新增 bundle 与拆分源一致性测试。

## 维护规则

- 后续修改 Skill 时，只改 `starship_agent/skills/` 下的拆分文件。
- 不直接手改 `starship_agent/skills/bundles/starvoyager-skills.md`。
- 不直接手改 `dify_knowledg_retrieval/starvoyager-skills.md`。
- 修改后运行：

```powershell
python -m starship_agent.skills.build_bundle
python -m starship_agent.skills.build_bundle --check
```

## 验证

```powershell
python -m starship_agent.skills.build_bundle --check
ruff check starship_agent tests\test_starship_agent.py
mypy starship_agent app\main.py
pytest tests\test_starship_agent.py tests\test_dify_contract.py tests\test_graph_contract.py
pytest
```

验证结果：

- bundle 同步校验通过
- `ruff` 通过
- `mypy` 通过
- 局部契约测试 `17 passed`
- 完整测试 `47 passed`

