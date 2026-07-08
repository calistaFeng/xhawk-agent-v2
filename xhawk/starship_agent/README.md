# 星航者 Agent 运行时模块

`starship_agent/` 是 xHawk 顶层编排 Agent 的契约与校验模块。真正的星航者智能执行发生在 Dify Workflow 的双 LLM 节点中：Planning LLM 负责意图识别和目标拆解，Aggregator LLM 负责冲突收敛和方案排序。

## 模块边界

- `api/`：星航者 Skill 输出校验 API，目前提供 `/api/v1/agent/validate-skill-output`。
- `schemas/`：`PlanningOutput`、`AggregationOutput`、`IntentRecognition`、`TaskPlan`、`DecisionSynthesis`、`ReasonCard` 等 Pydantic 契约。
- `services/`：A 路线不放后端执行器。FastAPI 只校验，不替 Dify LLM 做规划或收敛。
- `prompts/`：Planning LLM 与 Aggregator LLM 的 System Prompt。
- `skills/`：星航者 Skill 的唯一维护源，按 Planning / Aggregation 拆分。
- `skills/bundles/starvoyager-skills.md`：由拆分 Skill 生成的本地 bundle。
- `../dify_knowledg_retrieval/starvoyager-skills.md`：同步生成的 Dify 导入/粘贴 bundle。

## Skill 维护流程

```powershell
python -m starship_agent.skills.build_bundle
python -m starship_agent.skills.build_bundle --check
```

新增或修改 Skill 时，先改 `starship_agent/skills/` 下的拆分文件，再运行同步命令。不要直接手改 Dify bundle。

## 非职责

- 不实现 L1-L5 库存诊断。
- 不实现 Method Provider 计算。
- 不访问 PostgreSQL 或 NebulaGraph。
- 不直接提交调拨、促销、采购变更等动作。
- 不提供 `/api/v1/starship/plan` 作为后端兜底规划工具。
- 不允许 Agent 直接拼接自由 nGQL；图谱查询必须走语义层白名单或固定 adapter。

## 后续 Agent 模板

新增 Agent 时优先采用同样结构：

```text
<agent_name>/
  api/
  schemas/
  services/
  prompts/
  README.md
```

共享事实源、计算能力、Repository 和本体服务仍放在 `app/`，各 Agent 通过稳定 API 或 service 契约调用。
