# Dify Starship 画布节点配置清单

本文档记录当前可落地的 Dify 画布基线。旧诊断 Chatflow 模板已删除，不再保留 L1/L2/L3 直连工具路由；库存域任务统一交给库存通 Agent 节点，并由该节点内部唯一事实工具 `inventory_analyze` 获取事实。

## 当前模板

- 模板文件：`dify/templates/_xHawk Starship Workflow MVP.yml`
- OpenAPI 工具文件：`openapi-tools.yaml`
- 库存通 Agent 节点配置：`docs/dify-inventory-agent-node-config.md`

## 主链路

```text
Start
-> Parameter Extractor
-> Context Pack Builder
-> Knowledge Retrieval
-> Starship Planning LLM
-> validate_skill_output(goal_decomposition)
-> TaskPlan Parser
-> Inventory Agent Node - inventory_analyze
-> Forecast / Procurement / Replenishment 分支
-> Specialist Result Pack
-> Starship Aggregator LLM
-> validate_skill_output(strategy_ranking)
-> Final Answer
```

## 工具白名单

| 节点 | 可用工具 | 说明 |
|---|---|---|
| 星航者校验 | `validate_skill_output` | 校验 Planning 和 Aggregation 的结构化输出 |
| 库存通 Agent | `inventory_analyze` | 库存事实查询、分布、对比、趋势、根因和 L1-L3 内部诊断 |
| 补给通/批次通 | `diagnose_l4`, `diagnose_l5` | 调拨、批次和 FEFO 相关诊断 |
| 沙箱 | `run_simulation` | 仿真评估，不直接提交执行 |

边界：星航者不直接拼接 SQL/nGQL，不直接计算确定性指标，不直接提交执行动作。库存通不在 Dify 层暴露固定 L1/L2/L3 工具；所有库存事实以 `inventory_analyze` 返回为准。

## 导入后检查

1. 只导入 `dify/templates/_xHawk Starship Workflow MVP.yml`。
2. 从 `openapi-tools.yaml` 导入工具，确认存在 `validate_skill_output` 和 `inventory_analyze`。
3. 在 Dify UI 中把库存通配置为 Agent 节点，内部工具白名单只保留 `inventory_analyze`。
4. 确认 `Inventory Agent Node - inventory_analyze` 不再指向任何旧库存诊断直连工具。
5. 用 `docs/dify-demo-acceptance-checklist.md` 中的库存域验收问题做 Preview 回放。
