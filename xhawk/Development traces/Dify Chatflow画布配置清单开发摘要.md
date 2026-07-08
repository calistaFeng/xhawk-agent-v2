# 2、Dify Chatflow 画布配置清单开发摘要

## 本轮目标

本轮开发目标是把 xHawk MVP 演示服务整理成 Dify Chatflow 可直接照抄配置的画布清单，覆盖节点职责、输入输出变量、路由条件、工具 body、变量回写和 LLM Reason Card prompt。

## Chatflow 主链路决策

第一版采用 Chatflow，而不是 Agent 或定时 Workflow：

```text
Start
-> Parameter Extractor
-> Question Classifier
-> Knowledge Retrieval
-> IF/ELSE Tool Router
-> Tool Node
-> Variable Assigner
-> LLM Reason Card
-> Answer
```

## 会话变量约定

本轮定义的核心会话变量：

- `last_snapshot_id`
- `last_level`
- `last_diagnosis`
- `last_risk_events`
- `last_actions`
- `last_simulation`
- `pending_action_ids`
- `action_confirmed`
- `last_action_receipts`

这些变量用于支持追问解释、方案仿真和动作提交确认。EXPLAIN 分支优先读会话变量，不重复调用诊断工具。

## 参数抽取约定

Parameter Extractor 输出字段：

- `level`
- `category_id`
- `sku_ids`
- `warehouse_scope`
- `scenario_type`
- `action_ids`
- `horizon_days`
- `discount`

MVP 演示实体映射：

- 肉类 -> `CAT-MEAT`
- 水果 -> `CAT-FRUIT`
- 蔬菜 -> `CAT-VEG`
- 水蜜桃/桃 -> `MAT-FR-005`

## 路由约定

- `L1_GLOBAL` -> `diagnose_l1`
- `L2_CATEGORY` -> `diagnose_l2`
- `L3_SKU` -> `diagnose_l3`
- `L4_TRANSFER` -> `diagnose_l4`
- `L5_BATCH` -> `diagnose_l5`
- `SIMULATION` -> `run_simulation`
- `ACTION_SUBMIT` -> `ACTION_CONFIRM` -> `submit_actions`
- `EXPLAIN_FOLLOWUP` -> 不调工具，直接用 `last_diagnosis` 或 `last_simulation` 解释

ACTION 分支默认采用两步确认，避免用户随口提到动作 ID 时直接提交。

## Reason Card 约束

LLM Reason Card 的核心约束：

- 事实只来自工具返回、会话变量和知识库检索。
- 不编造库存、金额、SKU、仓库、批次、PO、预测、DII、净收益、售完概率、超储金额。
- L1-L5 职责边界明确。
- 涉及执行动作必须人工确认。
- 输出固定为：结论、证据、风险、建议动作、下一步。

## 验收话术

Dify Preview 中按顺序测试：

1. 当前库存总体是否异常？
2. 下钻水果品类，为什么说它风险高？
3. 看一下水蜜桃的 SKU 风险。
4. 水蜜桃批次还来得及调拨吗？
5. 如果不处理，7 天后会怎样？给我方案对比。
6. 确认提交 ACT-001 和 ACT-002。

## 后续建议

1. 搭建第一版 Chatflow。
2. 完成工具导入后先逐个 Tool Node 调试，再接完整画布。
3. 如果 Dify 模板变量导致数组变字符串，增加 Template/Code 节点做参数归一化。
4. 演示稳定后，再考虑把 ACTION 提交流程拆成正式审批 Workflow。
