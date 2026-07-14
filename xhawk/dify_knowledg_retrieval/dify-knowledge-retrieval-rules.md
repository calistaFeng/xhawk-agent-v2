# Dify Knowledge Retrieval: L1-L5 诊断规则说明

本文档用于导入 Dify Knowledge Base，帮助 Chatflow 解释 xHawk L1-L5 诊断规则。它只解释规则口径，不替代 FastAPI 工具返回。

## 使用边界

- 当前库存、金额、DII、SKU、仓库、批次、动作 ID、风险等级和建议动作，必须以工具返回为准。
- 本文档只用于解释 `inventory_analyze` 内部 L1-L3 诊断结果，以及 `diagnose_l4`、`diagnose_l5`、`run_simulation`、`submit_actions` 的字段和规则含义。Dify 库存通 Agent 节点应调用 `inventory_analyze`，不要直连 `diagnose_l1/l2/l3`。
- 如果知识库内容与 `current_tool_result_text` 冲突，以 `current_tool_result_text` 为准。
- 不要用本文档补造工具未返回的数据。例如工具没有返回批次号时，不得自行生成批次号。
- `ontology-rules-blueprint.md` 中的规则节点是治理蓝图；当前库存通运行逻辑以 `inventory_agent/services/` 下的 L1-L3 诊断服务和图谱规则中心为准。

## 枚举和基础对象

### Severity

| 值 | 含义 |
|---|---|
| `P0` | 最高优先级风险，通常需要人工确认或立即下钻。 |
| `P1` | 高优先级风险，需要进入动作建议或仿真。 |
| `P2` | 中等风险。当前工具若没有返回 P2，不得将 P0/P1 改写成 P2。 |
| `P3` | 低风险或健康状态。 |

### DiagnosisStatus

| 值 | 含义 |
|---|---|
| `Healthy` | 当前诊断范围未识别出明显超储或缺货结构问题。 |
| `Overstock` | 存在库存超过修正目标水位的情况。 |
| `StructuralImbalance` | 同时存在超储和核心 SKU 缺货等结构性不平衡。 |
| `PerishabilityRisk` | 包含短保或批次效期风险对象。 |
| `ShortageRisk` | 存在核心 SKU 低于安全库存或补货缺口。 |

### ActionType

| 值 | 含义 |
|---|---|
| `ACT_TRANSFER` | 仓间调拨动作。 |
| `ACT_STOP_PO` | 停止或冻结采购订单动作。 |
| `ACT_REDUCE_PO` | 减少采购订单动作。 |
| `ACT_PROMO_TASK` | 促销或清仓任务。 |
| `ACT_TRANSFER_CORRECT` | 调拨纠偏动作。 |
| `ACT_PARAMETER_ADJUST` | 参数调整动作，例如补货参数、生命周期配置复核。 |

## L1 全局诊断规则

### 工具

`inventory_analyze.diagnosis_result` 中的 L1 诊断结果

### 输入范围

- `snapshot_id` 可为空，后端默认使用最新快照。
- `warehouse_scope` 为空数组时表示全仓群。

### 核心逻辑

L1 汇总所有品类的诊断摘要，计算全局库存价值、全局日均销售成本、全局 DII，并输出 TOP 异常品类。

关键计算：

```text
global_dii = total_inventory_value / global_daily_cost
```

其中：

- `total_inventory_value` 是诊断范围内库存金额汇总。
- `global_daily_cost` 是诊断范围内近似日均销售成本。
- `corrected_max_value` 是按品类目标周转天数、最大库存倍率和日均销售成本估算的修正目标水位。

### 状态判定

当前实现逻辑：

| 条件 | status | severity | tags |
|---|---|---|---|
| 同时存在超储品类和核心 SKU 缺货品类 | `StructuralImbalance` | `P0` | `TOTAL_OVERSTOCK`、`CORE_SHORTAGE`、`LONGTAIL_BACKLOG` |
| 存在短保风险品类 | `PerishabilityRisk` | `P0` | `PERISHABILITY_RISK` |
| 只存在超储品类 | `Overstock` | `P1` | `TOTAL_OVERSTOCK` |
| 只存在核心 SKU 缺货品类 | `ShortageRisk` | `P0` | `CORE_SHORTAGE` |
| 无明显风险 | `Healthy` | `P3` | 空 |

### 输出字段解释

- `status`：全局诊断状态。
- `severity`：全局风险等级。
- `summary`：工具生成的一句话总结。
- `total_inventory_value`：库存金额汇总。
- `corrected_max_value`：修正后的最大库存金额参考。
- `global_dii`：全局库存金额 / 近似日均销售成本。
- `top_categories`：TOP 异常品类，最多 3 个。
- `risk_events`：全局风险事件，目标对象通常是 `GLOBAL`。
- `action_recommendations`：下钻或动作建议。
- `next_steps`：建议下一步，例如 `DRILL_TO_L2`、`RUN_SIMULATION`、`SUBMIT_ACTION_AFTER_APPROVAL`。

### 解释注意

- 如果工具返回 `severity=P0`，不得回答成 P2 或低风险。
- 如果工具返回 `StructuralImbalance`，不得改写成“健康”或“低风险”。
- L1 只做全局和品类总览，不解释具体批次处置细节。

## L2 品类诊断规则

### 工具

`inventory_analyze.diagnosis_result` 中的 L2 诊断结果

### 输入范围

- 必须提供 `category_id`，例如 `CAT-FRUIT`。
- `warehouse_scope` 为空数组时表示全仓群。

### 核心逻辑

L2 对单一品类做结构诊断，输出品类 DII、实际周转天数、目标周转天数、超储金额、核心 SKU 缺货率、长尾积压价值和风险 SKU。

关键计算：

```text
actual_turnover_days = inventory_value / daily_cost
corrected_target_days = category.target_turnover_days * category.role_coeff * lifecycle_coeff
dii = actual_turnover_days / corrected_target_days * 100
overstock_amount = max(inventory_value - corrected_target_days * daily_cost, 0)
core_sku_shortage_rate = core_shortage / core_total
```

### 严重等级

当前实现逻辑：

| 条件 | severity |
|---|---|
| 核心 SKU 缺货率大于 0 | `P0` |
| DII ≥ 500 且包含短保 SKU | `P0` |
| DII ≥ 300 | `P1` |
| DII ≥ 130 | `P2` |
| 其他 | `P3` |

### 状态判定

| 条件 | status |
|---|---|
| 同时存在超储金额和核心 SKU 缺货 | `StructuralImbalance` |
| 包含短保 SKU 且有超储金额 | `PerishabilityRisk` |
| 有超储金额 | `Overstock` |
| 核心 SKU 缺货率大于 0 | `ShortageRisk` |
| 其他 | `Healthy` |

### 输出字段解释

- `category`：品类摘要对象。
- `category.category_id`：品类 ID，例如 `CAT-FRUIT`。
- `category.dii`：品类层 DII，口径为实际周转天数 / 修正目标周转天数 * 100。
- `category.top_risk_skus`：品类下 TOP 风险 SKU。
- `drill_down_skus`：建议下钻的 SKU 列表。
- `risk_events`：品类结构风险事件。
- `action_recommendations`：品类参数复核或动作建议。
- `next_steps`：例如 `DRILL_TO_L3`、`RUN_CATEGORY_WHAT_IF`、`SUBMIT_PARAMETER_ACTION`。

### 解释注意

- L2 只解释品类结构，不生成新的 SKU ID。
- “水果品类为什么异常”应优先解释工具返回的 `CAT-FRUIT`、`dii`、`overstock_amount`、`drill_down_skus`、`risk_events`。

## L3 SKU 风险诊断规则

### 工具

`inventory_analyze.diagnosis_result` 中的 L3 诊断结果

### 输入范围

- 可按 `category_id` 过滤。
- 可按 `sku_ids` 过滤，例如水蜜桃演示使用 `MAT-FR-005`。
- `scan_mode` MVP 默认使用 `focused`。

### 核心逻辑

L3 识别 SKU 级风险，包括核心 SKU 缺货、SKU 超储和在途 PO 检查。

关键计算：

```text
qty = sum(inventory_positions.qty)
daily_sales_qty = sum(inventory_positions.daily_sales_qty)
turnover_days = qty / daily_sales_qty，如果 daily_sales_qty 为 0，则使用 999.0
target_days = category.target_turnover_days * category.role_coeff * sku.lifecycle_coeff
overstock_qty = max(qty - target_days * daily_sales_qty, 0)
shortage_qty = max(sku.safety_stock - qty, 0)，仅核心 SKU 生效
overstock_value = overstock_qty * sku.unit_cost
```

### 风险识别

| 条件 | risk_type | severity | suggested_next_step |
|---|---|---|---|
| 核心 SKU 库存低于安全库存 | `CORE_SKU_SHORTAGE` | `P0` | `DRILL_TO_L4` |
| SKU 超储且 shelf_life_days ≤ 10 | `SKU_OVERSTOCK` | `P0` | `DRILL_TO_L5` |
| SKU 超储且 turnover_days > target_days * 8 | `SKU_OVERSTOCK` | `P0` | 视短保情况决定 L4/L5 |
| 其他 SKU 超储 | `SKU_OVERSTOCK` | `P1` | `DRILL_TO_L4` 或 `DRILL_TO_L5` |

### 动作建议

- 短保 SKU 超储时，动作类型倾向 `ACT_PROMO_TASK`。
- 非短保超储时，动作类型倾向 `ACT_STOP_PO`。
- 缺货时，动作类型可为调拨建议 `ACT_TRANSFER`。
- `risk_reduction_value` 是当前实现中的风险削减估算值，不应由 LLM 自行重算。

### 输出字段解释

- `risk_events`：SKU 风险事件列表。
- `action_recommendations`：SKU 级动作建议。
- `investigations`：在途 PO 检查等进一步调查建议。
- `next_steps`：例如 `DRILL_TO_L4_FOR_TRANSFER`、`DRILL_TO_L5_FOR_BATCH`、`RUN_SKU_SIMULATION`。

### 解释注意

- 水蜜桃演示 SKU 为 `MAT-FR-005`。
- 如果工具返回 `SKU_OVERSTOCK`，不得改写成“缺货风险”。
- 如果工具返回 `requires_human_approval=true`，必须提示人工确认。

## L4 仓间调拨规则

### 工具

`diagnose_l4`

### 输入范围

- 可按 `sku_ids` 过滤。
- 可按 `warehouse_scope` 限制仓库范围。

### 核心逻辑

L4 寻找同一 SKU 在不同仓之间的库存水位不平衡，生成净收益为正的调拨方案。

关键计算：

```text
target_days = category.target_turnover_days * category.role_coeff * sku.lifecycle_coeff
high_excess = high.qty - max(sku.safety_stock, target_days * high.daily_sales_qty)
low_gap = max(sku.reorder_point - low.qty, 0)
quantity = min(high_excess, low_gap)
transport_cost = quantity * sku.unit_cost * 0.04
avoided_shortage_loss = quantity * sku.unit_cost * 0.22
net_benefit = avoided_shortage_loss - transport_cost
```

仅当 `net_benefit > 0` 时生成调拨计划。

### 调拨计划字段

- `plan_id`：调拨方案 ID。
- `sku_id`、`sku_name`：调拨对象。
- `from_warehouse_id`：调出仓。
- `to_warehouse_id`：调入仓。
- `quantity`：建议调拨数量。
- `net_benefit`：调拨净收益。
- `hours_to_complete`：预计完成小时数；`SH001`、`NJ001` 作为近邻仓时为 8 小时，否则为 12 小时。
- `checks`：调拨前置检查项。
- `need_l5_check`：短保或效期相关对象是否需要 L5 批次校验。

### 输出字段解释

- `transfer_plans`：调拨方案列表。
- `risk_events`：仓间不平衡风险事件。
- `action_recommendations`：调拨动作建议，通常需要人工审批。
- `next_steps`：例如 `RUN_TRANSFER_SIMULATION`、`DRILL_TO_L5_IF_SHORT_SHELF_LIFE`、`SUBMIT_ACTION`。

### 解释注意

- `transport_cost`、`avoided_shortage_loss` 的系数是当前 MVP 实现参数，后续需客户标定。
- L4 只解释仓间调拨，不替代 L5 批次效期判断。
- 若 `need_l5_check=true`，应建议先做 L5 批次校验。

## L5 批次效期规则

### 工具

`diagnose_l5`

### 输入范围

- 可按 `sku_ids` 过滤。
- 可按 `warehouse_ids` 过滤。
- MVP 演示中水蜜桃批次使用 `MAT-FR-005`。

### 核心逻辑

L5 对批次做 FEFO 和效期穿透，输出促销、清仓、核销风险或调拨白名单建议。

关键计算：

```text
expected_sales = max(remaining_days, 0) * max(qty / 12, 1)
sell_through_probability = clamp(1 - exp(-expected_sales / qty), 0, 1)
expected_loss_qty = max(qty * (1 - sell_through_probability), 0)
```

### 处置规则

| 条件 | action | recommendation |
|---|---|---|
| `remaining_days <= 3` | `PROMOTION` 或 `WRITE_OFF_RISK` | 触发促销/清仓/核销风险建议 |
| `sell_through_probability < 0.5` | `PROMOTION` | 触发促销建议 |
| `fefo_rank > 1` 且未触发促销 | `TRANSFER_WHITELIST` | 可作为调拨白名单批次，保留更老批次在本仓优先 FEFO 出库 |

推荐文案来自 `_batch_recommendation`：

| 条件 | recommendation |
|---|---|
| `remaining_days <= 2` | `5折清仓并禁止跨仓调拨` |
| `sell_through_probability < 0.3` | `7折促销，优先本仓消化` |
| 其他促销场景 | `9折促销并持续监控售完概率` |

### 输出字段解释

- `corrections`：批次修正建议列表。
- `batch_id`：批次 ID。
- `remaining_days`：剩余效期天数。
- `sell_through_probability`：售完概率。
- `expected_loss_qty`：预计损耗数量。
- `recommendation`：促销、清仓、调拨白名单等建议。
- `action_recommendations`：批次级动作建议。
- `next_steps`：例如 `RUN_BATCH_SIMULATION`、`SUBMIT_PROMOTION_ACTION`、`SEND_CORRECTION_BACK_TO_L4`。

### 解释注意

- 不得编造批次号、效期日期或仓库。
- 如果工具只返回剩余天数，不要换算成具体日期。
- 涉及促销、清仓、调拨、核销风险时，需要人工确认。

## Simulation 仿真规则

### 工具

`run_simulation`

### 输入范围

- `scenario_type` 支持 `no_action`、`transfer`、`promotion`、`stop_po`、`parameter_adjustment`、`combined`。
- `assumptions` 必须是 JSON Object，例如 `{"horizon_days":7,"discount":0.7}`。
- `sku_ids` 可为空，也可指定水蜜桃 `MAT-FR-005`。

### 核心逻辑

当前实现会基于 L3 风险事件中的 `overstock_value` 计算不处理损失，并比较 A/B/C 三种方案：

```text
no_action_loss = risk_value * min(horizon_days / 14, 1)
promo_recovery = no_action_loss * clamp(1.2 - discount, 0.1, 0.8)
transfer_benefit = transfer_plan_count * 3200
```

输出 `comparison_table`：

- `A-不处理`
- `B-促销清仓`
- `C-调拨补位`

推荐方案取 `净收益` 最大的方案。

### 解释注意

- 仿真里的收益、损失和推荐方案必须引用工具返回的 `comparison_table` 和 `recommendation`。
- 不要自行重算净收益。
- `transfer_unit_benefit=3200` 是 MVP 当前实现参数，后续需要真实数据回测标定。

## Action Submit 规则

### 工具

`submit_actions`

### 输入范围

- 可提交 `action_ids`，例如 `ACT-001`、`ACT-002`。
- 也可提交完整 `actions` 对象。
- `approver` 可为空，但演示建议使用 `dify-demo-user`。

### 输出字段解释

- `submitted_count`：提交动作数量。
- `action_receipts`：动作提交回执。
- `action_receipts[].status=SUBMITTED` 表示已提交到模拟 Action Center。
- `next_step`：通常是等待执行系统回执。

### 解释注意

- `SUBMITTED` 只能解释为“已提交”或“已生成提交回执”。
- 不得解释为“ERP/WMS 已执行完成”。
- 动作提交前必须有明确确认。用户只说“提交 ACT-001”时，应先进入 ACTION_CONFIRM。
