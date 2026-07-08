# 星航者 Skills 维护说明

`starship_agent/skills/` 是星航者 Skills 的唯一维护源。每个 Skill 独立成文件，便于后续版本化、评审、测试和单点迭代。

## 目录结构

```text
starship_agent/skills/
  registry.yaml
  planning/
    intent_recognition.md
    goal_decomposition.md
  aggregation/
    conflict_resolution.md
    strategy_ranking.md
  bundles/
    starvoyager-skills.md
  build_bundle.py
```

## 维护规则

- 修改 Skill 时，优先改 `planning/` 或 `aggregation/` 下的单个文件。
- `registry.yaml` 定义 Skill 顺序、阶段和 Dify bundle 输出路径。
- `bundles/starvoyager-skills.md` 是由拆分文件拼装出来的本地 bundle。
- `dify_knowledg_retrieval/starvoyager-skills.md` 是给 Dify 导入或粘贴用的同步 bundle。
- 不直接手改 bundle；修改后运行同步脚本。

## 同步命令

```powershell
python -m starship_agent.skills.build_bundle
python -m starship_agent.skills.build_bundle --check
```

