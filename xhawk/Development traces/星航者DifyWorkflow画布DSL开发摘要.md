# 星航者 Dify Workflow 画布 DSL 开发摘要

## 背景

本阶段目标是把星航者 Agent 从“后端本地规划接口”转为真正由 Dify 画布承载的双 LLM 编排：

- Planning LLM 负责意图识别和目标拆解。
- Aggregator LLM 负责冲突收敛和方案排序。
- FastAPI 只提供 `validate_skill_output` 校验接口和既有业务工具。
- 不恢复 `/api/v1/starship/plan` 作为后备 planner。

旧诊断 MVP Chatflow 保留为 fallback，不在本轮改造中修改。

## 本次变更

新增 Dify 模板：

```text
dify/templates/_xHawk Starship Workflow MVP.yml
```

模板链路：

```text
Start
-> Parameter Extractor
-> Context Pack Builder
-> Knowledge Retrieval
-> Starship Planning LLM
-> validate_skill_output(goal_decomposition)
-> TaskPlan Parser
-> Inventory / Forecast / Procurement / Replenishment 分支
-> Starship Aggregator LLM
-> validate_skill_output(strategy_ranking)
-> Final Answer
```

关键变量：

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

## 设计边界

- 星航者不直接拼接 SQL 或 nGQL。
- 星航者不直接计算 DII、FEFO、调拨净收益、库存金额或预测指标。
- 知识库只解释 Skill、规则、字段和本体语义，不覆盖工具事实。
- `SUBMITTED` 不代表 ERP/WMS/TMS 已完成执行。
- 第一版专业 Agent 分支采用串行模拟，后续可在 Dify 画布内升级为更细粒度分支或并行。

## 验证

新增测试：

```text
tests/test_dify_starship_workflow_dsl.py
```

覆盖内容：

- 新 Starship DSL 和旧诊断 DSL 均可解析。
- 新 DSL 图拓扑闭合，所有边的 source/target 都存在。
- 存在 `Starship Planning LLM`、`Validate Task Plan`、`TaskPlan Parser`、`Starship Aggregator LLM`、`Validate Aggregation`。
- `validate_skill_output` 出现两次，并分别校验 `goal_decomposition` 与 `strategy_ranking`。
- 模板不包含 `/api/v1/starship/plan` 或 `starship/plan`。

## 2026-07-07 Tool 参数绑定修正

Dify 1.14 的 Tool 节点参数结构要求：

- `type: variable` 的 `value` 必须是变量选择器数组，例如 `["starship_extract_params", "sku_ids"]`。
- `type: mixed` 的 `value` 必须是字符串，适合固定文本或 `{{#node.field#}}` 模板。
- `type: constant` 可承载数组、对象或标量，适合 `risk_event_ids: []` 这类空数组常量。

本次修正 `dify/templates/_xHawk Starship Workflow MVP.yml` 中 Tool 节点的 `tool_parameters`，避免 Dify 导入或保存时报：

```text
ToolNodeData tool_parameters.risk_event_ids.type Value error, value must be a list
```

并在 `tests/test_dify_starship_workflow_dsl.py` 增加回归测试，锁定 `mixed / variable / constant` 的 Dify 1.14 兼容形状。

## 2026-07-08 PlanningOutput 企业级契约同步

方案 A 企业级 Planning Core 升级后，后端 `PlanningOutput` 增加了 `primary_intent`、`evidence`、`missing_slots`、`requires_clarification`、`react_trace`、`routing_reason` 和 `depends_on` 等字段。

本次同步 `dify/templates/_xHawk Starship Workflow MVP.yml` 中 `Starship Planning LLM` 的 System Prompt，明确要求：

- `primary_intent` 必须使用受控枚举。
- 输出必须严格是 `{"intent": ..., "task_plan": ...}` 的 PlanningOutput。
- `task_plan` 必须包含 `react_trace` 和 `subtasks`。
- 子任务必须包含 `routing_reason`、`depends_on`、`expected_output`。
- 不允许输出 `steps`、`tool_calls`、`ranked_strategies` 等非 PlanningOutput 字段。

新增 `tests/test_dify_starship_workflow_dsl.py` 回归测试，保护 Planning LLM prompt 与企业级 Planning schema 对齐。
