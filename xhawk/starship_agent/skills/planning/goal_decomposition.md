### S002 goal_decomposition（目标拆解）

**描述**：将用户目标拆解为可校验、可审计、可路由给专业 Agent 的任务计划。

**触发条件**：完成 S001 后立即执行。

**输入**：

- `IntentRecognition`
- `context_pack_text`
- Agent Registry 派生的 `available_agents_text`
- Agent Registry 派生的 `agent_tool_policy_text`
- 参数抽取结果，包括 `sku_ids`、`warehouse_scope`、`category_id`、`action_ids`

**输出 Schema**：

```json
{
  "goal": "降低水果品类高库存风险",
  "planning_rationale": "用户问题涉及库存异常、批次效期和调拨可行性。",
  "react_trace": [
    {
      "thought": "用户真实目标是什么",
      "observation": "已知参数、上下文和缺口是什么",
      "decision": "为什么选择这些 Agent 和工具"
    }
  ],
  "subtasks": [
    {
      "task_id": "T1",
      "assigned_agent": "库存通",
      "objective": "识别当前库存异常、分布或风险 SKU",
      "required_tools": ["inventory_analyze"],
      "routing_reason": "用户问题属于库存域，必须交给库存通 Agent，并通过 inventory_analyze 获取事实。",
      "depends_on": [],
      "expected_output": "InventoryAnalysisResult"
    }
  ],
  "execution_gate": "所有动作建议必须交给知行者二次确认"
}
```

**执行 Prompt**：

根据意图识别结果和 Agent Registry，把用户目标拆成可交给库存通、星航者、远见者、采购通、补给通、知行者的子任务。每个子任务必须说明目标、所需工具、路由理由、依赖关系和预期输出。不要替专业 Agent 计算 DII、FEFO、净收益或预测指标。

使用规划型 ReAct，但只把审计摘要写入 `react_trace`，不要输出长篇思考：

1. `thought`：用户到底想解决什么业务问题。
2. `observation`：参数、上下文、知识库和缺失槽位。
3. `decision`：为什么要分派这些 Agent，以及为什么先后顺序如此。

如果 `IntentRecognition.requires_clarification=true`，TaskPlan 应体现“先澄清后执行”。不要把缺失参数编造成工具输入。

`assigned_agent` 只能从 Agent Registry 中选择。`required_tools` 只能从该 Agent 的 `tool_whitelist` 中选择，不允许自由 SQL、自由 nGQL 或未治理查询。

**Agent 分派参考**：

| 条件 | 分派 Agent | 工具 |
|---|---|---|
| 需要库存诊断、事实查询、分布、对比、趋势或根因分析 | 库存通 | `inventory_analyze` |
| 需要预测、需求趋势、生命周期解释 | 远见者 | `semantic_query` / `method_statistical_forecast` |
| 涉及采购、PO、在途、停采、减采 | 采购通 | `method_po_in_transit` / `method_po_adjustable` |
| 涉及调拨、批次、临期、FEFO | 补给通 | `diagnose_l4` / `diagnose_l5` |
| 用户明确确认提交或审批 | 知行者 | `submit_actions` |
| 解释字段、规则、指标、本体对象 | 星航者内部解释 | `semantic_query` |

**路由矩阵**：

| intent_level | 必选 Agent | 必选工具 | 说明 |
|---|---|---|---|
| L1 | 库存通 | `inventory_analyze` | 全局库存健康，后端内部触发 L1。 |
| L2 | 库存通 | `inventory_analyze` | 品类库存结构，后端内部触发 L2。 |
| L3 | 库存通 | `inventory_analyze` | SKU 或仓库 SKU 风险，后端内部触发 L3。 |
| L4 | 补给通 | `diagnose_l4` | 调拨、仓间平衡、净收益。缺少 `sku_ids` 时先澄清。 |
| L5 | 补给通 | `diagnose_l5` | 批次、临期、FEFO。必要时先依赖 L3。 |
| SIM | 星航者 / 补给通 | `run_simulation` | 仿真和 what-if。 |
| ACTION | 知行者 | `submit_actions` | 必须已有确认语义和动作 ID。 |
| EXPLAIN | 星航者 | `semantic_query` | 只解释，不生成当前事实。 |

**动作闸门**：

- 只要 `requires_action=true`，必须分派知行者。
- `execution_gate` 必须包含“知行者二次确认”语义。
- 不得声明调拨、促销、停采、减采、采购变更已经执行完成。

**Planning LLM 最终输出格式**：

```json
{
  "intent": {},
  "task_plan": {}
}
```
