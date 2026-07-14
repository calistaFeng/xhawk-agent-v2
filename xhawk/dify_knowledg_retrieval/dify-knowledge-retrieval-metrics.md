# Dify Knowledge Retrieval: 指标口径说明

本文档用于导入 Dify Knowledge Base，帮助解释 xHawk 诊断和仿真指标。它只解释指标含义和当前实现口径，不替代工具返回的实际数值。

## 使用边界

- 回答中的数值必须以工具返回或 `current_tool_result_text` 为准。
- 本文档可解释公式、字段含义和计算口径，但不得让 LLM 重新计算不同结果。
- 如果知识库内容与 `current_tool_result_text` 冲突，以 `current_tool_result_text` 为准。
- 如果工具未返回某个指标，应回答“当前工具结果未返回该指标”，不要从知识库推断。
- 不要用本文档补造工具未返回的 SKU、仓库、批次、金额、日期或动作 ID。
- 当前若涉及占位系数或待标定系数，应说明是 MVP 当前实现参数，不是客户最终业务口径。

## 全局指标

### `total_inventory_value`

全局诊断范围内库存金额汇总。

当前实现中，库存金额来自库存数量乘以 SKU 单位成本后按诊断范围聚合。L1 会用它描述全局资金占用。

### `corrected_max_value`

修正后的最大库存金额参考值。

当前实现按库存位置的日均销量、SKU 单位成本、品类目标周转天数和品类最大库存倍率估算：

```text
corrected_max_value += daily_sales_qty * unit_cost * category.target_turnover_days * category.max_inventory_multiplier
```

它用于解释当前库存水位相对目标水位的偏离，但具体值以工具返回为准。

### `global_dii`

L1 全局 DII，口径是：

```text
global_dii = total_inventory_value / global_daily_cost
```

其中 `global_daily_cost` 是诊断范围内 SKU 日均销售成本之和。

注意：L1 的 `global_dii` 不等同于 L2 的品类 `dii`。不要混用。

## 品类指标

### `inventory_value`

品类内库存金额。当前实现按品类内所有 SKU 的库存数量和单位成本聚合：

```text
inventory_value += qty * unit_cost
```

### `daily_cost`

品类内近似日均销售成本。当前实现按 SKU 日均销量和单位成本聚合：

```text
daily_cost += daily_sales_qty * unit_cost
```

该字段通常不直接返回，但用于计算 `actual_turnover_days`。

### `actual_turnover_days`

品类实际周转天数：

```text
actual_turnover_days = inventory_value / daily_cost
```

如果工具返回该字段，回答必须引用工具返回值，不要重新计算。

### `target_turnover_days`

修正目标周转天数。当前实现用品类目标周转天数、品类角色系数和 SKU 生命周期系数均值修正：

```text
corrected_target_days = category.target_turnover_days * category.role_coeff * lifecycle_coeff
```

### `dii`

L2 品类 DII，口径为：

```text
dii = actual_turnover_days / corrected_target_days * 100
```

L2 `dii` 是品类层指标，不应与 L1 `global_dii` 混用。

### `overstock_amount`

品类超储金额，表示库存金额超过修正目标水位的部分：

```text
target_value = corrected_target_days * daily_cost
overstock_amount = max(inventory_value - target_value, 0)
```

### `core_sku_shortage_rate`

核心 SKU 缺货率：

```text
core_sku_shortage_rate = core_shortage / core_total
```

其中 `core_shortage` 是库存低于安全库存的核心 SKU 数量，`core_total` 是核心 SKU 总数。

### `longtail_backlog_value`

长尾积压价值。当前实现将 ABC 分类为 `C` 且存在超储金额的 SKU 计入长尾积压：

```text
if sku.abc_class == "C" and overstock_value > 0:
    longtail_backlog_value += overstock_value
```

### `near_expiry_amount`

近效期金额。当前实现复用批次处置阈值 `batch.critical_days`（默认 3 天），按品类内所有批次汇总：

```text
if lot.remaining_days <= batch.critical_days:
    near_expiry_amount += lot.qty * sku.unit_cost
```

L1 的 `total_near_expiry_amount` 是各品类 `near_expiry_amount` 之和，口径相同。

### `dead_stock_amount`

呆滞库存金额。当前实现按规则键 `dead_stock.max_daily_sales_qty`（默认 0）判断：

```text
if position.qty > 0 and daily_sales_qty <= dead_stock.max_daily_sales_qty:
    dead_stock_amount += position.qty * sku.unit_cost
```

L1 的 `total_dead_stock_amount` 是各品类 `dead_stock_amount` 之和，口径相同。当前默认阈值为 0，即“完全无日均动销”才判定为呆滞。

### `abc_breakdown`

ABC 分类库存金额占比（0-1 之间），按品类内 SKU 的 `abc_class` 汇总库存金额后归一化：

```text
abc_breakdown[abc_class] = sum(qty * unit_cost for sku in abc_class) / total_inventory_value
```

无库存时各分级占比为 0。L1 的 `abc_class_a_share`/`abc_class_b_share`/`abc_class_c_share` 是基于全量 SKU 计算的同口径全局占比。

## SKU 指标

### `qty`

SKU 当前库存数量，通常按仓库库存位置聚合。

### `daily_sales_qty`

SKU 日均销量，来自库存位置数据。用于计算周转天数、目标库存水位和超储数量。

### `in_transit_po_qty`

在途采购数量。L3 会在有在途 PO 时生成 `IN_TRANSIT_PO_CHECK` 调查建议。

### `turnover_days`

SKU 周转天数：

```text
turnover_days = qty / daily_sales_qty
```

如果 `daily_sales_qty` 为 0，当前实现使用兜底值 `999.0`。

### `target_days`

SKU 修正目标天数：

```text
target_days = category.target_turnover_days * category.role_coeff * sku.lifecycle_coeff
```

### `overstock_qty`

SKU 超储数量：

```text
overstock_qty = max(qty - target_days * daily_sales_qty, 0)
```

### `overstock_value`

SKU 超储金额：

```text
overstock_value = overstock_qty * sku.unit_cost
```

L3 风险事件中常作为 `evidence.metric="overstock_value"` 返回。

### `shortage_qty`

核心 SKU 缺货数量：

```text
shortage_qty = max(sku.safety_stock - qty, 0)
```

仅核心 SKU 生效。

### `safety_stock`

安全库存阈值。核心 SKU 若当前库存低于安全库存，会触发 `CORE_SKU_SHORTAGE` 风险。

### `reorder_point`

补货点或再订货点。L4 会用它计算低水位仓的缺口：

```text
low_gap = max(sku.reorder_point - low.qty, 0)
```

## 调拨指标

### `high_excess`

高水位仓可调出冗余：

```text
high_excess = high.qty - max(sku.safety_stock, target_days * high.daily_sales_qty)
```

### `low_gap`

低水位仓补位缺口：

```text
low_gap = max(sku.reorder_point - low.qty, 0)
```

### `quantity`

建议调拨数量：

```text
quantity = min(high_excess, low_gap)
```

### `transport_cost`

调拨运输成本估算：

```text
transport_cost = quantity * sku.unit_cost * 0.04
```

`0.04` 是 MVP 当前实现参数，后续应按真实物流成本标定。

### `avoided_shortage_loss`

避免缺货损失估算：

```text
avoided_shortage_loss = quantity * sku.unit_cost * 0.22
```

`0.22` 是 MVP 当前实现参数，后续应与财务机会成本口径对齐。

### `net_benefit`

调拨净收益：

```text
net_benefit = avoided_shortage_loss - transport_cost
```

当前实现仅当 `net_benefit > 0` 时生成调拨方案。回答中不要自行计算新的净收益。

### `hours_to_complete`

预计完成小时数。当前实现中：

- 调出仓为 `SH001` 或 `NJ001` 时为 8 小时。
- 其他仓为 12 小时。

### `need_l5_check`

是否需要 L5 批次效期校验。当前实现中，`shelf_life_days <= 90` 的 SKU 调拨方案会标记需要 L5 检查。

## 批次指标

### `remaining_days`

批次剩余效期天数。L5 会按剩余天数判断促销、清仓和核销风险。

注意：如果工具只返回 `remaining_days`，不要把它换算成具体日期。

### `fefo_rank`

FEFO 顺序。FEFO 是 First Expired, First Out，表示先到期批次优先出库。

当前实现中，若批次未触发促销/清仓风险且 `fefo_rank > 1`，可生成 `TRANSFER_WHITELIST` 修正建议。

### `sell_through_probability`

售完概率。当前实现根据剩余天数和批次数量估算并限制在 0 到 1 之间：

```text
expected_sales = max(remaining_days, 0) * max(qty / 12, 1)
sell_through_probability = clamp(1 - exp(-expected_sales / qty), 0, 1)
```

该概率只作为当前 MVP 估算，不应由 LLM 重新计算。

### `expected_loss_qty`

预计损耗数量：

```text
expected_loss_qty = max(qty * (1 - sell_through_probability), 0)
```

### `recommendation`

批次处置建议。当前实现：

| 条件 | recommendation |
|---|---|
| `remaining_days <= 2` | `5折清仓并禁止跨仓调拨` |
| `sell_through_probability < 0.3` | `7折促销，优先本仓消化` |
| 其他促销场景 | `9折促销并持续监控售完概率` |

## 仿真指标

### `scenario_type`

仿真场景类型，支持：

- `no_action`
- `transfer`
- `promotion`
- `stop_po`
- `parameter_adjustment`
- `combined`

### `assumptions`

仿真假设，必须是 JSON Object。常用字段：

```json
{"horizon_days": 7, "discount": 0.7}
```

### `horizon_days`

仿真时间窗口。当前默认值为 7。

### `discount`

促销折扣假设。当前默认值为 0.7。

### `risk_value`

当前实现基于 L3 风险事件中的 `overstock_value` 聚合。该值通常不直接返回。

### `no_action_loss`

不处理损失估算：

```text
no_action_loss = risk_value * min(horizon_days / 14, 1)
```

### `promo_recovery`

促销回收估算：

```text
promo_recovery = no_action_loss * clamp(1.2 - discount, 0.1, 0.8)
```

### `transfer_benefit`

调拨收益估算：

```text
transfer_benefit = transfer_plan_count * 3200
```

`3200` 是 MVP 当前实现参数，后续需要真实执行数据回测标定。

### `comparison_table`

仿真比较表，当前输出三类方案：

- `A-不处理`
- `B-促销清仓`
- `C-调拨补位`

字段通常包括：

- `预计损失`
- `净收益`
- `风险`

回答中必须引用工具返回的 `comparison_table`，不得自行计算不同净收益。

### `recommendation`

工具根据 `comparison_table` 中 `净收益` 最大的方案生成推荐文案。

## 动作提交指标

### `submitted_count`

提交动作数量。

### `action_receipts`

动作提交回执列表。

### `action_receipts[].status`

若为 `SUBMITTED`，只能解释为“已提交到模拟 Action Center”或“已生成提交回执”。不得解释为 ERP/WMS 已执行完成。

### `submitted_at`

提交时间戳。以工具返回为准。

### `target_system`

目标系统。MVP mock 中通常是 `ActionCenter`。

### `next_step`

动作提交后的下一步，例如等待执行系统回执。

## 表达建议

- 可以解释“为什么这个指标重要”，但不要重算工具返回值。
- 可以说明公式，但最终判断必须引用工具返回。
- 可以说“当前工具返回的 `dii=1099.22` 表示实际周转显著高于修正目标周转”，不能说“我重新计算后 DII 是另一数值”。
- 如果用户问“为什么要促销”，优先引用工具返回的 `remaining_days`、`sell_through_probability`、`expected_loss_qty` 和 `recommendation`。