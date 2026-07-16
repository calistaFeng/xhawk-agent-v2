# Dify 多智能体 Workflow 技术实现方案

本文档描述 xHawk Dify 多智能体正式编排基线。当前实现以 TaskPlan 完整 DAG、拓扑波次和波次内并行为准。

## 0. 当前落地状态

当前活动模板：`dify/templates/xHawk Starship + Inventory Agent Registry Enterprise.yml`。

这份模板是星航者正式画布入口。旧诊断 Chatflow 和旧下划线 Enterprise 模板已删除；库存域任务统一交给库存通 Agent 节点，由节点内部唯一事实工具 `inventory_analyze` 获取事实。正式模板采用双 LLM、DAG Compiler 和顺序波次 Iteration：

- `Starship Planning LLM`：读取 `starvoyager-skills.md`，执行 `intent_recognition` 和 `goal_decomposition`，输出 `PlanningOutput` JSON。
- `Validate Task Plan`：调用 FastAPI `validate_skill_output`，使用 `skill_name=goal_decomposition` 校验规划输出。
- `TaskPlan DAG Compiler`：校验唯一任务、每 Agent 一个顶层子任务、依赖存在性和循环依赖，生成拓扑波次。
- `Inventory / Forecast / Procurement / Replenishment` 分支：库存通以 Agent 节点语义承接库存域任务，内部只使用 `inventory_analyze`；其他专业分支继续按白名单调用对应工具。
- `DAG Wave Iteration`：顺序遍历拓扑波次，同一波次的已选 Agent 通过四个 Gate 并行执行；未被选中的 Agent 不消耗模型调用。
- `Starship Aggregator LLM`：执行 `conflict_resolution` 和 `strategy_ranking`，收敛专业 Agent 证据。
- `Validate Aggregation`：调用 FastAPI `validate_skill_output`，使用 `skill_name=strategy_ranking` 校验收敛输出。

FastAPI 不承载后端 planner，也不恢复 `/api/v1/starship/plan` 作为兜底。星航者智能执行发生在 Dify 画布中，FastAPI 只提供 Skill 输出校验和既有业务工具。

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
| 库存通 Dify Agent 节点（内部工具 `inventory_analyze`） | 库存通 |
| L4-L5 Tool Node | 补给通 |
| run_simulation Tool Node | 星航者/补给通/远见者的方案对比能力 |
| ACTION_CONFIRM + submit_actions | 知行者 |
| LLM Reason Card | 星航者的最终收敛和表达 |

当前基线以 Starship Workflow 为准，不再保留旧诊断 Chatflow 回退方案。

## 2. 多 Agent 目标 DAG

目标 DAG 按 xHawk 长期三层能力架构组织：星航者先做任务规划，再调度认知层、决策层和执行层 Agent。

```text
事件/用户问题
-> 参数抽取
-> Context Pack 构建
-> Knowledge Retrieval
-> 星航者：理解目标、任务规划、Agent 分派
-> 认知层 Agent
   -> 库存通：L1-L3 库存诊断、销售速率/安全库存解释
   -> 远见者：统计预测、需求趋势、生命周期、外部因子缺口识别
-> 决策层 Agent
   -> 采购通：PO/采购动作空间
   -> 补给通：调拨/批次/FEFO 可行性
   -> 星航者：冲突收敛、方案排序、风险取舍
-> Simulation / Sandbox
-> ReasonCard 生成
-> ACTION_CONFIRM / Human Input
-> 执行层知行者：提交动作、解释回执、记录状态
-> 状态回流与收益闭环
```

### 2.1 编排原则

| 原则 | 说明 |
|---|---|
| Workflow 管状态 | 路由、并行、暂停、审批、重试、回写由 Workflow 控制。 |
| Agent 做局部推理 | 每个 Agent 只处理自己的业务域。 |
| Method Provider 做计算 | 库存金额、DII、FEFO、净收益等确定性计算不交给 LLM。 |
| Knowledge Retrieval 只解释 | 知识库不生成事实，不覆盖 Tool 返回。 |
| 星航者先规划再收敛 | 星航者先理解用户目标、拆解任务、分派 Agent，再收敛专业 Agent 的证据和冲突；不重算专业 Agent 的数值结论。 |
| 三层能力分阶段推进 | Workflow 按认知层（分析）→ 决策层（推理）→ 执行层（行动）推进，避免直接从诊断跳到执行。 |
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

Context Pack Builder 需要同时注入 Agent Registry 派生上下文，让星航者不是凭 Prompt 猜下游 Agent，而是基于注册表规划。

新增变量：

| 字段 | 类型 | 说明 |
|---|---|---|
| `available_agents_text` | String | `AgentRegistryService.available_agents_text()` 渲染结果，列出当前 Agent、状态、职责和工具。 |
| `agent_tool_policy_text` | String | `AgentRegistryService.agent_tool_policy_text()` 渲染结果，列出每个 Agent 的工具白名单和禁止项。 |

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

### 4.0 星航者任务规划节点

星航者在专业 Agent 之前先运行一次规划节点，输出本轮任务拆解、Agent 分派和执行门控。

| 项 | 设计 |
|---|---|
| 节点形态 | Planning LLM / Dify Agent 节点。 |
| 输入 | 用户问题、参数抽取结果、Context Pack、Knowledge Context、`available_agents_text`、`agent_tool_policy_text`。 |
| 工具白名单 | Planning LLM 不直接调用业务计算工具；只能基于 Agent Registry 生成 Agent 级 TaskPlan。 |
| 输出 | `TaskPlan`：`goal`、`subtasks`、`assigned_agent`、`required_tools`、`execution_gate`。 |
| 禁止 | 不生成库存事实，不重算指标，不直接提交动作。 |

Prompt 约束：

```text
你是星航者，先做任务规划而不是直接下结论。
请把用户目标拆成可交给库存通、远见者、采购通、补给通、知行者的子任务。
每个子任务必须说明目标、所需工具、预期输出和交接对象。
不要替专业 Agent 计算 DII、FEFO、净收益或预测指标。
```

### 4.1 库存通节点

| 项 | 设计 |
|---|---|
| 节点形态 | Dify Agent 节点；不采用 Tool Node + LLM 解释节点作为新版目标形态。 |
| 输入 | Context Pack、用户问题、Knowledge Context、Agent Registry 派生的库存通任务上下文。 |
| 工具白名单 | `inventory_analyze`。L1/L2/L3 是库存通后端内部诊断技能，不在 Dify 层拆成固定工具路由。 |
| 输出 | `InventoryAnalysisResult`，星航者侧包装为 `AgentTaskResult`，包含 `summary`、`result`、`evidence`、`missing_evidence`、`handoff_requests`、`next_steps`。 |
| 禁止 | 不调用 L4/L5，不提交动作，不把知识库当事实，不自行拼 nGQL。 |

Prompt 约束：

```text
你是库存通，负责库存域事实查询、对比、分布、趋势、根因分析和 L1-L3 内部诊断。
所有事实必须来自 inventory_analyze 工具返回。
如果需要批次、效期、FEFO 或调拨可行性，handoff_to=补给通。
```

### 4.2 远见者节点

| 项 | 设计 |
|---|---|
| 节点形态 | MVP 先用 LLM 节点；近期接统计预测 Method Provider；长期再接深度预测模型服务。 |
| 输入 | L1-L3 诊断结果、SKU 生命周期字段、历史销量、历史预测、外部因子、供应商交期和在途信号。 |
| 工具白名单 | MVP 无新增工具；近期 `method_statistical_forecast`、`method_forecast_bias`、`method_lifecycle`；长期再接深度预测服务。 |
| 输出 | `ForecastInsight`、`StatisticalForecastSummary`、`missing_evidence`。 |
| 禁止 | 无历史序列、预测基线或外部因子时不得编造预测偏差、置信区间或外部影响结论。 |

近期统计预测能力：

| 能力 | 输出 |
|---|---|
| 移动平均 / 指数平滑 | `mean_daily_demand`、`forecast_qty` |
| 趋势判断 | `demand_direction=growing/stable/declining/unknown` |
| 波动率 | `std_daily_demand`、`uncertainty_level` |
| 置信区间 | `confidence_interval.lower/upper` |
| 偏差评估 | `mape`、`wape`、`bias`、`forecast_bias_direction` |
| 证据缺口 | `missing_evidence` |

Prompt 约束：

```text
你是远见者，负责认知层的需求、预测偏差、生命周期、外部因子和保供风险分析。
近期只能输出可解释统计预测结论；没有数据时必须写入 missing_evidence。
不得生成当前库存事实，不得把天气/节日/促销/竞品等未接入信号当成事实。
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

### 5.1 TaskPlan 完整 DAG 主链路

```text
Trigger / Chat Entry
-> Parameter Extractor
-> Classifier
-> Context Pack Builder
-> Trace Initializer
-> Knowledge Retrieval
-> 星航者 Planning
-> TaskPlan DAG Compiler
-> DAG Wave Iteration
   -> 当前波次已选 Agent 并行执行
   -> Wave Join 传播 SUCCESS / PARTIAL / FAILED / BLOCKED
-> 星航者 Aggregation
-> Human Input
-> 执行层：Action Submit + Lifecycle Status Record
-> Answer
```

### 5.2 Agent 选择、依赖与域内自治

四个专业 Agent 在顶层是同级分支。星航者只选择 Agent、定义目标和声明 `depends_on`；没有依赖的已选 Agent 位于同一拓扑波次并行执行，只有显式依赖才形成串行波次。

| 能力层 | 分支 | 输入 | 输出 | 是否必跑 |
|---|---|---|---|---|
| 认知层 | 库存通 | Context Pack、仓库/品类/SKU 范围 | `InventoryDiagnosisInsight` | 按 TaskPlan 选择。 |
| 认知层 | 远见者 | L1-L3 结果、历史销量、生命周期/预测字段、外部因子 | `ForecastInsight` | 可选；缺少预测数据时输出 `missing_evidence`。 |
| 决策层 | 采购通 | L3 风险、PO/在途字段、采购动作候选 | `ProcurementActionProposal` | 可选，有采购动作候选时运行。 |
| 决策层 | 补给通 | SKU、仓库、风险事件、候选动作 | `ReplenishmentFeasibilityResult` | 有调拨/批次/短保风险时运行。 |
| 决策层 | 星航者收敛 | 所有认知层和决策层输出 | `DecisionSynthesis`、`OrchestratedReasonCard` | 需要生成经营建议时必跑。 |

当前阶段每个 Agent 最多一个顶层 Subtask；Subtask 不是一次工具调用。Agent 可以在 Registry `tool_whitelist` 内自主规划、调用多个工具或重复调用工具，并把实际调用记录到 `tools_used`。白名单外能力必须返回 handoff 或 `missing_evidence`。

正式 DSL 由最新 Dify 导出基线规范化生成：

```powershell
python scripts\build_starship_dag_dsl.py
```

### 5.3 聚合规则

星航者聚合时必须：

1. 保留每个专业 Agent 的证据来源。
2. 不覆盖工具返回的风险等级、状态、数值。
3. 对冲突输出 `conflicts`，而不是擅自改写。
4. 对缺失证据输出 `missing_evidence`。
5. 只给出“建议下一步”，动作执行交给知行者。

## 6. Human Input / ACTION_CONFIRM 与执行状态边界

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

执行状态边界：

| 状态 | Dify / 外部系统来源 | 是否代表业务已执行 |
|---|---|---|
| `SUBMITTED` | `submit_actions` 回执或目标系统提交回执 | 否 |
| `ACCEPTED_BY_TARGET_SYSTEM` | ERP/WMS/TMS 返回受理编号 | 否 |
| `EXECUTING` | 目标系统任务状态为处理中 | 否 |
| `EXECUTED` | 目标系统执行完成回执 | 是，但仍需校验 |
| `VERIFIED` | xHawk 通过库存、采购、调拨或财务数据回流验证 | 是 |
| `BENEFIT_CONFIRMED` | 财务/经营指标确认收益 | 是，且进入收益闭环 |

MVP 阶段只承诺到 `SUBMITTED`；后续状态必须由审批系统、ERP/WMS/TMS、通知系统或财务/BI 回流证据触发，不能由 LLM 主观推进。

## 7. Method Provider 工具配置原则

未来 Method Provider 应承载确定性计算：

| 能力 | 建议工具 |
|---|---|
| 库存金额 | `method_inventory` |
| 周转 / DII | `method_turnover` |
| 销售速率 | `method_sales_velocity` |
| 安全库存 | `method_safety_stock` |
| 统计预测 | `method_statistical_forecast` |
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
