# 星航者 Agent 开发摘要汇总

本文档压缩整理原四份星航者开发摘要，作为后续查看星航者 Agent 演进过程的单一入口。

被合并的原摘要：

- `星航者Agent独立运行时目录开发摘要.md`
- `星航者Skills拆分与DifyBundle同步开发摘要.md`
- `星航者Agent-Dify双LLM与Skill校验开发摘要.md`
- `星航者DifyWorkflow画布DSL开发摘要.md`

## 1. 演进脉络

星航者最初被整理到独立 `starship_agent/` 目录，曾短暂提供后端规则式规划与收敛端点：

- `POST /api/v1/starship/plan`
- `POST /api/v1/starship/synthesize`

随后根据星航者 A 路线调整为：

- 真正的智能执行发生在 Dify Workflow 的双 LLM 节点中。
- `Starship Planning LLM` 负责 `intent_recognition` 和 `goal_decomposition`。
- `Starship Aggregator LLM` 负责 `conflict_resolution` 和 `strategy_ranking`。
- FastAPI 不再做后端 planner，只保留 `POST /api/v1/agent/validate-skill-output` 作为结构和语义校验。
- `/api/v1/starship/plan` 不作为后备路径保留。

当前路线记录在：

- `docs/starship-agent-react-planning-roadmap.md`
- `docs/星航者Agent设计-Skills化意图识别与目标拆解.md`
- `docs/dify-multi-agent-workflow-spec.md`

## 2. 当前模块结构

`starship_agent/` 是星航者契约、Prompt、Skill 和校验接口的集中目录。

```text
starship_agent/
  api/
    router.py
  schemas/
    planning.py
    synthesis.py
    validation.py
  prompts/
    planning_system.md
    synthesis_system.md
  skills/
    registry.yaml
    build_bundle.py
    planning/
      intent_recognition.md
      goal_decomposition.md
    aggregation/
      conflict_resolution.md
      strategy_ranking.md
    bundles/
      starvoyager-skills.md
  README.md
```

职责边界：

- `api/`：只暴露 Skill 输出校验。
- `schemas/`：定义 Dify LLM 输出契约。
- `prompts/`：维护 Planning / Aggregation LLM 的系统提示。
- `skills/`：维护星航者 Skill 源文件，并生成 Dify 使用的 bundle。
- `services/`：A 路线不放后端执行器，避免恢复后端 planner。

## 3. Skill 拆分与 Bundle 维护

星航者 Skill 从单个 `dify_knowledg_retrieval/starvoyager-skills.md` 拆为独立源文件，`starship_agent/skills/` 是唯一维护源。

四个核心 Skill：

| Skill                   | 阶段        | 作用                                               |
| ----------------------- | ----------- | -------------------------------------------------- |
| `intent_recognition`  | Planning    | 识别受控意图、任务类型、证据、缺失槽位和澄清需求。 |
| `goal_decomposition`  | Planning    | 拆解目标，生成可路由给专业 Agent 的 TaskPlan。     |
| `conflict_resolution` | Aggregation | 收敛专业 Agent 之间的冲突、事实和缺失证据。        |
| `strategy_ranking`    | Aggregation | 排序方案并生成 ReasonCard。                        |

Bundle 生成规则：

```powershell
python -m starship_agent.skills.build_bundle
python -m starship_agent.skills.build_bundle --check
```

生成目标：

- `starship_agent/skills/bundles/starvoyager-skills.md`
- `dify_knowledg_retrieval/starvoyager-skills.md`

维护规则：

- 后续只修改 `starship_agent/skills/` 下的拆分文件。
- 不直接手改两个生成 bundle。
- 修改 Skill 后必须运行 bundle 生成和校验。

## 4. FastAPI 校验层

当前只保留：

```text
POST /api/v1/agent/validate-skill-output
```

请求体：

```json
{
  "skill_name": "goal_decomposition",
  "output": {}
}
```

返回体：

```json
{
  "valid": true,
  "errors": [],
  "warnings": []
}
```

校验边界：

- `errors` 阻断后续 Workflow。
- `warnings` 不阻断，但应写入调试变量或日志。
- `valid=false` 时，Dify 应让 LLM 根据 `errors` 修正后重试。
- FastAPI 只校验，不替 LLM 做规划或收敛。

## 5. 方案 A 企业级 Planning Core

2026-07-08 按方案 A 开始夯实企业级 Planning：

- `IntentRecognition` 新增：
  - `primary_intent`
  - `secondary_intents`
  - `evidence`
  - `missing_slots`
  - `requires_clarification`
  - `clarification_question`
- `TaskPlan` 新增：
  - `react_trace`
- `Subtask` 新增：
  - `routing_reason`
  - `depends_on`
- 新增 `ReactTraceStep`，用于记录规划型 ReAct 审计摘要。

受控 `primary_intent` 枚举：

```text
global_inventory_health
category_inventory_risk
sku_inventory_risk
demand_forecast_explanation
procurement_intervention
replenishment_decision
batch_fefo_check
simulation_what_if
action_submission
ontology_or_rule_explanation
```

增强校验规则：

- 未登记工具进入 `errors`。
- 自由 SQL / nGQL / raw query 类工具进入 `errors`。
- 校验动作闸门、解释类路由、L4/L5/SIM/ACTION 缺失槽位。
- 校验 `primary_intent` 与 `intent_level` 一致性。
- 缺失 `react_trace` 或 `routing_reason` 给出 warning，保持旧 payload 向后兼容。

## 6. Dify Workflow DSL

新增并维护独立模板：

```text
dify/templates/_xHawk Starship Workflow MVP.yml
```

主链路：

```text
Start
-> Parameter Extractor
-> Context Pack Builder
-> Knowledge Retrieval
-> Knowledge Context Formatter
-> Assign Context Pack
-> Starship Planning LLM
-> validate_skill_output(goal_decomposition)
-> TaskPlan Parser
-> Inventory / Forecast / Procurement / Replenishment / Batch / Sandbox 分支
-> Specialist Result Pack
-> Assign Specialist Results
-> Starship Aggregator LLM
-> validate_skill_output(strategy_ranking)
-> Final Answer
```

关键会话变量：

- `context_pack_text`
- `task_plan_text`
- `task_plan_valid`
- `task_plan_errors_text`
- `agent_inventory_result_text`
- `agent_forecast_result_text`
- `agent_procurement_result_text`
- `agent_replenishment_result_text`
- `agent_orchestrator_result_text`
- `aggregation_valid`
- `aggregation_errors_text`
- `knowledge_context_text`
- `current_tool_result_text`

### Dify 1.14 Tool 参数修正

Dify 1.14 的 Tool 参数结构要求：

- `type: variable` 的 `value` 必须是变量选择器数组，例如 `["starship_extract_params", "sku_ids"]`。
- `type: mixed` 的 `value` 必须是字符串。
- `type: constant` 可承载数组、对象或标量。

因此 `risk_event_ids: []` 必须使用：

```yaml
type: constant
value: []
```

### PlanningOutput 契约同步

方案 A 升级后，DSL 中 `Starship Planning LLM` 的 System Prompt 已同步要求：

- `primary_intent` 必须使用受控枚举。
- 输出必须严格是 `{"intent": ..., "task_plan": ...}`。
- `task_plan` 必须包含 `react_trace` 和 `subtasks`。
- 子任务必须包含 `routing_reason`、`depends_on`、`expected_output`。
- 不允许输出 `steps`、`tool_calls`、`ranked_strategies` 等非 PlanningOutput 字段。

## 7. 关键边界

- 星航者不直接计算 DII、FEFO、调拨净收益、库存金额或预测指标。
- 星航者不直接提交动作。
- FastAPI 不替 Dify LLM 执行规划或收敛。
- 知识库只解释 Skill、规则、字段、本体语义和 SOP，不覆盖工具事实。
- 工具事实优先，当前业务事实必须来自 FastAPI Tool、Repository 或专业 Agent 输出。
- `SUBMITTED` 只表示已提交或已生成回执，不代表 ERP/WMS/TMS 已执行完成。
- 不允许 Agent 拼接自由 SQL 或自由 nGQL；图谱查询必须走语义层白名单或固定 adapter。
- 旧诊断 MVP Chatflow 可作为 fallback，但不恢复 `/api/v1/starship/plan`。

## 8. 测试与验证

关键测试文件：

- `tests/test_starship_agent.py`
- `tests/test_dify_starship_workflow_dsl.py`
- `tests/test_dify_contract.py`

覆盖内容：

- 合法 `goal_decomposition` 和 `strategy_ranking` 契约。
- 非法 intent schema 返回 `valid=false`。
- 动作场景缺少知行者时返回 warning。
- 自由 nGQL / SQL 工具被拒绝。
- L4 缺少 `sku_ids` 时提示澄清。
- EXPLAIN 意图误路由到诊断工具时给出 warning。
- `/api/v1/starship/plan` 不作为后备路径保留。
- 拆分 Skill 与 bundle 同步。
- Starship DSL 可解析、图拓扑闭合、Tool 参数符合 Dify 1.14。
- Planning LLM Prompt 与企业级 Planning schema 对齐。

常用验证命令：

```powershell
python -m starship_agent.skills.build_bundle --check
python -m pytest tests/test_starship_agent.py tests/test_dify_starship_workflow_dsl.py tests/test_dify_contract.py
ruff check starship_agent tests/test_starship_agent.py tests/test_dify_starship_workflow_dsl.py
mypy starship_agent
python -c "import yaml, pathlib; yaml.safe_load(pathlib.Path('openapi-tools.yaml').read_text(encoding='utf-8')); print('openapi yaml ok')"
python -m pytest
```

最近一次相关验证结果：

- `python -m pytest tests/test_dify_starship_workflow_dsl.py tests/test_starship_agent.py`：`17 passed`
- `ruff check tests/test_dify_starship_workflow_dsl.py`：通过
- `python -m pytest`：`72 passed`

## 9. 后续维护提醒

1. 修改 Planning schema 时，同步更新：
   - `starship_agent/prompts/planning_system.md`
   - `starship_agent/skills/planning/*.md`
   - `dify/templates/_xHawk Starship Workflow MVP.yml`
   - `openapi-tools.yaml`
   - `tests/test_starship_agent.py`
   - `tests/test_dify_starship_workflow_dsl.py`
2. 修改 Skill 后运行 bundle 生成，不手工编辑生成文件。
3. Dify 已导入的画布不会自动读取本地 DSL 更新，必须重新导入或手动同步节点 Prompt。
4. 后续升级方案 C 时，先保留 A 的强契约和强校验，再小范围试点 Dify Agent 节点 ReAct 工具调用。
