### S001 intent_recognition（意图识别）

**描述**：识别用户问题的受控意图、意图层级、任务类型、证据、缺失槽位和澄清需求。

**触发条件**：星航者收到用户问题后的第一步。

**输入**：

- `user_query`：用户原始问题。
- `context_pack_text`：上下文 JSON 文本，可为空。
- `knowledge_context_text`：知识库解释材料，只能辅助理解规则和字段。

**输出 Schema**：

```json
{
  "primary_intent": "global_inventory_health|category_inventory_risk|sku_inventory_risk|demand_forecast_explanation|procurement_intervention|replenishment_decision|batch_fefo_check|simulation_what_if|action_submission|ontology_or_rule_explanation",
  "secondary_intents": [],
  "intent_level": "L1|L2|L3|L4|L5|SIM|ACTION|EXPLAIN",
  "task_type": "cognition|decision|execution|mixed",
  "user_goal": "用户目标的简洁描述",
  "confidence": "high|medium|low",
  "evidence": ["支持该意图判断的用户原话或上下文信号"],
  "missing_slots": ["sku_ids"],
  "requires_clarification": false,
  "clarification_question": "",
  "requires_forecast": true,
  "requires_action": false
}
```

**执行 Prompt**：

分析用户问题，判断受控意图、意图层级和任务类型。必须写出证据和缺失槽位。判断是否需要预测信息，以及是否涉及动作提交。不要生成任何库存、金额、批次、PO、风险或动作事实。

如果缺少执行下一步的关键字段，不要假装已经知道。设置：

- `requires_clarification=true`
- `missing_slots` 写入缺失字段，例如 `sku_ids`、`warehouse_scope`、`action_ids`
- `clarification_question` 写出面向用户的一句话

如果问题只是解释字段、规则、指标或本体对象，设置 `primary_intent=ontology_or_rule_explanation`、`intent_level=EXPLAIN`，不要路由到诊断或执行工具。

**受控意图参考**：

| primary_intent | 用户问题特征 | intent_level | task_type |
|---|---|---|---|
| `global_inventory_health` | 当前库存情况、整体风险 | L1 | cognition |
| `category_inventory_risk` | 品类库存、类目结构 | L2 | cognition |
| `sku_inventory_risk` | SKU、单品、仓库 SKU 风险 | L3 | cognition |
| `demand_forecast_explanation` | 需求趋势、预测偏差、生命周期 | L3 / EXPLAIN | cognition |
| `procurement_intervention` | PO、采购、在途、停采、减采 | L3 / ACTION | decision |
| `replenishment_decision` | 调拨、仓间平衡、净收益 | L4 | decision |
| `batch_fefo_check` | 批次、临期、效期、FEFO | L5 | cognition |
| `simulation_what_if` | 仿真、模拟、what-if | SIM | decision |
| `action_submission` | 确认提交、审批、执行 | ACTION | execution |
| `ontology_or_rule_explanation` | 解释字段、口径、规则、本体对象 | EXPLAIN | cognition |

**置信度规则**：

| confidence | 条件 |
|---|---|
| `high` | 用户明确给出目标、对象和意图信号，例如“MAT-FR-005 是否能调拨”。 |
| `medium` | 用户目标明确，但对象或范围缺失，例如“水蜜桃库存高怎么办”。 |
| `low` | 用户问题含糊，可能需要澄清，例如“这个风险看一下”。 |
