# Dify 多智能体 Workflow 技术实现方案

本文档描述 xHawk 从当前 Chatflow MVP 演进到 Dify Workflow 多智能体编排的技术路径。它是技术实现讨论稿，不要求本轮立即修改 Dify DSL 或后端 API。

## 1. 当前 MVP Chatflow 基线

当前 MVP 的稳定链路是：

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

当前职责映射：

| 当前节点 / 能力 | 承担的 Agent 能力 |
|---|---|
| Parameter Extractor | 星航者的参数理解部分 |
| Question Classifier + Router | 星航者的路由部分 |
| Knowledge Retrieval | 所有 Agent 的解释性知识上下文 |
| L1-L3 Tool Node | 库存通 |
| L4-L5 Tool Node | 补给通 |
| run_simulation Tool Node | 星航者/补给通/远见者的方案对比能力 |
| ACTION_CONFIRM + submit_actions | 知行者 |
| LLM Reason Card | 星航者的最终收敛和表达 |

MVP 基线应继续保留，作为多 Agent Workflow 的回退方案。

## 2. 多 Agent 目标 DAG

目标 DAG：

```text
事件/用户问题
-> 参数抽取
-> Context Pack 构建
-> Knowledge Retrieval
-> 库存通：L1-L3 诊断
-> 并行专业 Agent 分支
   -> 远见者：预测/生命周期解释
   -> 采购通：PO/采购动作空间
   -> 补给通：调拨/批次/FEFO 可行性
-> 星航者：冲突收敛与方案排序
-> Simulation / Sandbox
-> ReasonCard 生成
-> ACTION_CONFIRM / Human Input
-> 知行者：提交动作
-> 回执解释
```

### 2.1 编排原则

| 原则 | 说明 |
|---|---|
| Workflow 管状态 | 路由、并行、暂停、审批、重试、回写由 Workflow 控制。 |
| Agent 做局部推理 | 每个 Agent 只处理自己的业务域。 |
| Method Provider 做计算 | 库存金额、DII、FEFO、净收益等确定性计算不交给 LLM。 |
| Knowledge Retrieval 只解释 | 知识库不生成事实，不覆盖 Tool 返回。 |
| 星航者只收敛 | 星航者不重算专业 Agent 的数值结论。 |
| Human Input 是动作门 | 调拨、促销、停采、参数调整必须有人审或二次确认。 |

## 3. Dify 节点设计

### 3.1 参数抽取节点

输出字段建议沿用当前 Chatflow：

| 字段 | 类型 | 默认值 | 说明 |
|---|---|---|---|
| `level` | String | `""` | L1/L2/L3/L4/L5/SIM/ACTION/EXPLAIN。 |
| `category_id` | String | `""` | 品类 ID。 |
| `sku_ids` | Array[String] | `[]` | SKU ID。 |
| `warehouse_scope` | Array[String] | `[]` | 仓库范围，空数组表示全仓群。 |
| `scenario_type` | String | `combined` | 仿真场景。 |
| `action_ids` | Array[String] | `[]` | 待提交动作 ID。 |
| `horizon_days` | Number | `7` | 仿真周期。 |
| `discount` | Number | `0.7` | 促销折扣。 |

硬约束：

- String 字段无值时输出 `""`，不要输出 `null`。
- 数组字段无值时输出 `[]`，不要输出逗号分隔字符串。
- `assumptions` 必须组装为 JSON Object。

### 3.2 Context Pack 构建节点

可以先用 Variable Assigner / Code Node 组装：

```json
{
  "snapshot_id": "{{conversation.last_snapshot_id}}",
  "warehouse_scope": "{{extract.warehouse_scope}}",
  "category_id": "{{extract.category_id}}",
  "sku_ids": "{{extract.sku_ids}}",
  "action_ids": "{{extract.action_ids}}",
  "scenario_type": "{{extract.scenario_type}}",
  "assumptions": {
    "horizon_days": "{{extract.horizon_days}}",
    "discount": "{{extract.discount}}"
  },
  "hard_constraints": {
    "tool_result_is_source_of_truth": true,
    "knowledge_is_explanatory_only": true,
    "submitted_is_not_executed": true,
    "requires_human_approval_for_actions": true
  }
}
```

MVP 阶段如果 Dify Object 变量不稳定，继续使用 `current_tool_result_text` 和 `last_diagnosis_text` 这类 String 变量。

### 3.3 Knowledge Retrieval 节点

推荐配置：

| 配置项 | 值 |
|---|---|
| Knowledge Base | `xHawk MVP Explainability` |
| Query | `{{sys.query}}` |
| Top K | `5` |
| Score threshold | `0.45` |
| 输出变量 | `knowledge_context_text` |

使用边界：

```text
知识库只用于解释规则、指标、字段、本体对象和 SOP。
不得用知识库内容覆盖 current_tool_result_text。
不得补造工具未返回的 SKU、仓库、批次、动作 ID、金额或日期。
```

## 4. Agent 节点设计

### 4.1 库存通节点

| 项 | 设计 |
|---|---|
| 节点形态 | Dify Agent 节点，或 Tool Node + LLM 解释节点。 |
| 输入 | Context Pack、用户问题、Knowledge Context。 |
| 工具白名单 | `diagnose_l1`、`diagnose_l2`、`diagnose_l3`。 |
| 输出 | `InventoryDiagnosisInsight`、`risk_events`、`action_recommendations`、`next_steps`。 |
| 禁止 | 不调用 L4/L5，不提交动作，不把知识库当事实。 |

Prompt 约束：

```text
你是库存通，只负责 L1-L3 库存诊断。
所有事实必须来自工具返回。
如果需要批次、效期、FEFO 或调拨可行性，handoff_to=补给通。
```

### 4.2 远见者节点

| 项 | 设计 |
|---|---|
| 节点形态 | MVP 先用 LLM 节点；未来接预测 Method Provider。 |
| 输入 | L1-L3 诊断结果、SKU 生命周期字段、预测/需求信号。 |
| 工具白名单 | MVP 无新增工具；未来 `method_forecast_bias`、`method_lifecycle`。 |
| 输出 | `ForecastInsight`。 |
| 禁止 | 无预测数据时不得编造预测偏差。 |

Prompt 约束：

```text
你是远见者，只解释需求、预测偏差和生命周期风险。
如果当前工具未返回预测偏差或未来需求曲线，必须写入 missing_evidence。
不得生成当前库存事实。
```

### 4.3 采购通节点

| 项 | 设计 |
|---|---|
| 节点形态 | MVP 先用 LLM 节点解释 L3 动作建议；未来接 PO Method Provider。 |
| 输入 | L3 风险事件、在途 PO 字段、ActionRecommendation。 |
| 工具白名单 | 未来 `method_po_in_transit`、`method_po_adjustable`。 |
| 输出 | `ProcurementActionProposal`。 |
| 禁止 | 不直接冻结或修改 PO，不绕过审批。 |

Prompt 约束：

```text
你是采购通，只负责采购侧动作空间判断。
只能根据工具返回的 PO、在途或动作建议给出方案。
不得说采购单已冻结、已减少或已执行。
```

### 4.4 补给通节点

| 项 | 设计 |
|---|---|
| 节点形态 | Dify Agent 节点，或 L4/L5 Tool Node + LLM 解释节点。 |
| 输入 | L3 风险、候选 SKU、候选动作、Context Pack。 |
| 工具白名单 | `diagnose_l4`、`diagnose_l5`。 |
| 输出 | `TransferPlan`、`BatchCorrection`、`ReplenishmentFeasibilityResult`。 |
| 禁止 | 不提交动作，不声称调拨执行完成。 |

Prompt 约束：

```text
你是补给通，只负责仓间调拨、批次效期、FEFO、净收益校验。
如果工具返回 need_l5_check=true，必须先提示或触发 L5。
如果工具未返回批次，不得补造批次号或到期日期。
```

### 4.5 星航者收敛节点

| 项 | 设计 |
|---|---|
| 节点形态 | Aggregator LLM / Dify Agent 节点。 |
| 输入 | 各 Agent 输出、当前工具结果、Knowledge Context。 |
| 工具白名单 | MVP 不直接调用计算工具。 |
| 输出 | `OrchestratedReasonCard`、推荐路径、待确认动作包。 |
| 禁止 | 不覆盖专业 Agent 的事实；不重算数值。 |

Prompt 约束：

```text
你是星航者，负责收敛，不负责重新计算。
如果专业 Agent 之间冲突，列出冲突和证据来源，不擅自改写事实。
最终回答必须包含：结论、证据、风险、建议动作、下一步。
```

### 4.6 知行者节点

| 项 | 设计 |
|---|---|
| 节点形态 | Human Input + Tool Node + LLM 回执解释。 |
| 输入 | action_ids、actions、approver、note。 |
| 工具白名单 | `submit_actions`；未来 `approval_router`、`erp_write_adapter`、`wms_write_adapter`。 |
| 输出 | `SubmitActionResponse`、`ActionSubmissionInterpretation`。 |
| 禁止 | 不绕过二次确认；不宣称 ERP/WMS 已执行完成。 |

Prompt 约束：

```text
你是知行者，只负责确认、提交和解释回执。
SUBMITTED 只表示已提交或已生成提交回执，不代表业务系统执行完成。
```

## 5. Workflow 并行与串行关系

### 5.1 串行主链路

```text
Trigger / Chat Entry
-> Parameter Extractor
-> Classifier
-> Context Pack Builder
-> Knowledge Retrieval
-> Inventory Diagnosis
-> Expert Branches
-> Aggregation
-> Simulation
-> Human Input
-> Action Submit
-> Answer
```

### 5.2 并行专家分支

并行条件：库存通已经产生足够的 `risk_events` 或 `action_recommendations`。

| 分支 | 输入 | 输出 | 是否必跑 |
|---|---|---|---|
| 远见者 | L1-L3 结果、生命周期/预测字段 | `ForecastInsight` | 可选，缺少预测数据时输出 missing_evidence。 |
| 采购通 | L3 风险、PO/在途字段、采购动作候选 | `ProcurementActionProposal` | 可选，有采购动作候选时运行。 |
| 补给通 | SKU、仓库、风险事件、候选动作 | `ReplenishmentFeasibilityResult` | 有调拨/批次/短保风险时运行。 |

### 5.3 聚合规则

星航者聚合时必须：

1. 保留每个专业 Agent 的证据来源。
2. 不覆盖工具返回的风险等级、状态、数值。
3. 对冲突输出 `conflicts`，而不是擅自改写。
4. 对缺失证据输出 `missing_evidence`。
5. 只给出“建议下一步”，动作执行交给知行者。

## 6. Human Input / ACTION_CONFIRM 边界

动作类操作必须经过确认：

| 动作 | 是否需要确认 | 说明 |
|---|---|---|
| 调拨建议 | 是 | 涉及仓间库存移动。 |
| 促销/清仓 | 是 | 涉及价格和损益。 |
| 停采/减采 | 是 | 涉及采购计划。 |
| 参数调整 | 是 | 涉及系统策略参数。 |
| 解释字段/口径 | 否 | 只解释知识库和工具字段。 |

Dify 实现建议：

```text
ACTION 预确认
-> ACTION_CONFIRM 节点写入 pending_action_ids，action_confirmed=false
-> 用户明确“确认提交”
-> submit_actions
-> 清空 pending_action_ids，action_confirmed=false
```

## 7. Method Provider 工具配置原则

未来 Method Provider 应承载确定性计算：

| 能力 | 建议工具 |
|---|---|
| 库存金额 | `method_inventory` |
| 周转 / DII | `method_turnover` |
| 预测偏差 | `method_forecast_bias` |
| 生命周期 | `method_lifecycle` |
| 在途 PO | `method_po_in_transit` |
| PO 可调性 | `method_po_adjustable` |
| 仓网平衡 | `method_warehouse_balance` |
| 调拨净收益 | `method_transfer_net_benefit` |
| 批次 FEFO | `method_fefo_check` |

原则：

- Method Provider 返回结构化结果。
- LLM 只解释，不重算。
- 每次工具调用保留 `tool_name`、`input`、`output`、`latency_ms`、`error`，便于审计。

## 8. Conversation Variables / Context Pack 传递

MVP 稳定变量继续保留：

| 变量 | 用途 |
|---|---|
| `current_tool_result_text` | 当前轮工具返回文本，事实优先。 |
| `knowledge_context_text` | 当前轮知识库检索结果，只用于解释。 |
| `last_diagnosis_text` | 最近一次 L1-L5 诊断文本。 |
| `last_simulation_text` | 最近一次仿真文本。 |
| `last_action_receipts_text` | 最近一次动作提交回执文本。 |
| `pending_action_ids` | 等待确认提交的动作 ID。 |
| `action_confirmed` | 当前轮是否已明确确认提交。 |

多 Agent 阶段新增建议：

| 变量 | 用途 |
|---|---|
| `context_pack_text` | Context Pack 的 JSON 文本，避免 Dify Object 赋值不稳定。 |
| `agent_inventory_result_text` | 库存通输出。 |
| `agent_forecast_result_text` | 远见者输出。 |
| `agent_procurement_result_text` | 采购通输出。 |
| `agent_replenishment_result_text` | 补给通输出。 |
| `agent_orchestrator_result_text` | 星航者收敛输出。 |

## 9. 降级方案

如果 Dify Agent 节点或 Object 变量在当前版本中不稳定，采用降级实现：

| 目标能力 | 降级方案 |
|---|---|
| Agent 节点 | 用 LLM 节点 + 固定 System Prompt + Tool Node 模拟。 |
| Agent 结构化输出 | 输出 JSON 文本到 String 变量，再由星航者读取。 |
| Context Pack Object | 使用 `context_pack_text` 保存 JSON 字符串。 |
| 并行分支 | 先串行执行，保证可复测，再逐步并行。 |
| 知识库引用 | 统一使用 `knowledge_context_text`，不把知识库写入事实变量。 |

## 10. 阶段化路线

### 阶段一：Chatflow MVP

目标：稳定经营会演示。

- 保持现有 Tool Router。
- 强化知识库和 Reason Card 边界。
- 继续使用 FastAPI L1-L5 / SIM / ACTION 工具。

### 阶段二：Dify Workflow 多 Agent

目标：把 6 个 Agent 显式化。

- 建立 Context Pack Builder。
- 拆分库存通、远见者、采购通、补给通、星航者、知行者节点。
- 引入 Human Input。
- 将 Method Provider 作为确定性计算工具层。

### 阶段三：独立 Runtime

目标：满足更强审计、权限、回放和复杂状态管理。

触发条件：

- Dify Workflow 无法满足并发和回放。
- 需要跨会话持久化 Agent 状态。
- 需要对 Agent 输出做后端强校验。
- 需要更细粒度的工具权限治理。

本阶段再考虑新增运行时数据对象和服务，不在 MVP 文档阶段提前实现。
