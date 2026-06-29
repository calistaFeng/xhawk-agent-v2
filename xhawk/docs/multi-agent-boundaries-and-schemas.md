# xHawk 多智能体边界与 I/O Schema 设计

本文档用于把总设计文档中的 6 个核心 Agent 工程化，明确每个智能体的边界、职责、输入输出 Schema、工具权限和 Dify 落地方式。它是执行层规格文档，不替代总体架构设计。

## 1. 设计原则与当前实现边界

### 1.1 当前状态

当前 MVP 已落地的是：

- FastAPI 诊断服务：L1-L5、Simulation、Actions Submit。
- Dify Chatflow：参数抽取、路由、Knowledge Retrieval、OpenAPI Tool 调用、Reason Card、Answer。
- Repository 数据边界：默认 `MockGraphRepository`，后续通过 `RemoteOntologyRepository` 接入远端本体数据。

尚未落地的是：

- 6 个独立运行时 Agent。
- Dify Workflow 中真正并行的多 Agent DAG。
- 正式审批系统、ERP/WMS 写回和执行状态回流。
- 独立 Multi-Agent Runtime。

因此，本设计采用“**先定义 Agent 契约，再逐步实现运行时**”的策略。

### 1.2 三条硬边界

| 边界 | 说明 |
|---|---|
| 工具事实优先 | 当前库存、金额、DII、SKU、仓库、批次、风险等级、动作建议必须来自 FastAPI Tool 返回或会话变量。 |
| 知识库只解释 | Dify Knowledge Base 只解释规则、指标、字段和 SOP，不生成当前业务事实。 |
| 动作提交不等于执行完成 | `SUBMITTED` 只能解释为提交回执或提交到模拟 Action Center，不代表 ERP/WMS/WMS/TMS 已执行完成。 |

### 1.3 Agent 与现有 MVP 的关系

| Agent | 当前 MVP 实现 | 后续演进 |
|---|---|---|
| 星航者 | Dify Router + LLM Reason Card | Dify Aggregator Agent / 独立编排 Agent |
| 库存通 | `diagnose_l1` / `diagnose_l2` / `diagnose_l3` | Dify Agent 节点 + Method Provider |
| 远见者 | Reason Card 中的预测/生命周期解释维度 | 预测偏差与生命周期专用 Agent |
| 采购通 | L3 动作建议中的 PO/采购动作维度 | 采购方案 Agent + PO Method Provider |
| 补给通 | `diagnose_l4` / `diagnose_l5` | 调拨/批次/FEFO Agent |
| 知行者 | ACTION_CONFIRM + `submit_actions` | 审批与回写 Agent |

## 2. 6 个核心 Agent 边界矩阵

| Agent | 核心问题 | 负责层级 | 职责 | 非职责 | MVP 实现方式 |
|---|---|---|---|---|---|
| 星航者 | “现在应该走哪条诊断/方案路径，最终如何收敛？” | 全局编排、Explain、Reason Card | 任务分解、路由判断、冲突收敛、方案排序、最终回答组织 | 不重算 DII/净收益/FEFO；不编造工具未返回事实；不直接执行动作 | Chatflow Router + LLM Reason Card |
| 库存通 | “库存异常在哪里，严重程度如何？” | L1-L3 | 全局、品类、SKU 级库存诊断；输出 RiskEvent 和 ActionRecommendation 候选 | 不做批次效期穿透；不提交动作；不判断 ERP/WMS 执行状态 | L1/L2/L3 Tool Node |
| 远见者 | “需求、预测偏差、生命周期是否解释了风险？” | 预测/需求解释，辅助 L1-L3/SIM | 解释预测偏差、需求趋势、生命周期、保供风险 | 不生成库存事实；不替代诊断工具；无预测工具时必须说明证据不足 | MVP 先作为 Reason Card 维度 |
| 采购通 | “采购侧还能做什么干预？” | L3 动作空间、采购方案 | 在途 PO 检查、停采/减采/采购参数调整建议 | 不直接改采购单；不绕过审批；不声称 PO 已冻结 | MVP 复用 L3 动作建议 |
| 补给通 | “能不能调拨、调拨是否值得、批次是否可执行？” | L4-L5 | 仓间水位、调拨净收益、FEFO、批次效期、L5 反向修正 L4 | 不提交动作；不宣称调拨已执行；不绕过批次校验 | L4/L5 Tool Node |
| 知行者 | “哪些动作已确认提交，下一步是什么？” | ACTION / Human Input | 二次确认、动作提交、回执解释、等待执行系统回流 | 不生成新的业务方案；不把 `SUBMITTED` 解释成执行完成；不绕过人工确认 | ACTION_CONFIRM + `submit_actions` |

## 3. 通用输入输出 Schema

本节用 JSON Schema 风格描述 Agent 协议。当前不要求立即转为 Pydantic 代码，但字段应尽量映射现有 `app/models.py`。

### 3.1 `AgentTaskEnvelope`

所有 Agent 的统一任务输入。

```json
{
  "task_id": "TASK-20260629-001",
  "tenant_id": "T001",
  "conversation_id": "dify-conversation-id",
  "user_query": "水蜜桃有没有临期批次？",
  "intent_level": "L5",
  "context_pack": {},
  "tool_results": {},
  "knowledge_context_text": "只用于解释规则、指标和字段",
  "constraints": {
    "tool_result_is_source_of_truth": true,
    "knowledge_is_explanatory_only": true,
    "requires_human_approval_for_actions": true,
    "submitted_is_not_executed": true
  },
  "trace": {
    "workflow_run_id": "",
    "upstream_agent": "星航者"
  }
}
```

字段说明：

| 字段 | 类型 | 说明 |
|---|---|---|
| `task_id` | string | 当前 Agent 任务 ID。 |
| `tenant_id` | string | 租户 ID。 |
| `conversation_id` | string | Dify 会话 ID。 |
| `user_query` | string | 用户原始问题。 |
| `intent_level` | enum | `L1/L2/L3/L4/L5/SIM/ACTION/EXPLAIN`。 |
| `context_pack` | object | 共享上下文，见 3.2。 |
| `tool_results` | object | 已经产生的工具结果，事实优先。 |
| `knowledge_context_text` | string | 知识库检索上下文，只用于解释。 |
| `constraints` | object | 当前任务的事实、动作、审批和权限边界。 |
| `trace` | object | 用于审计和回放的追踪字段。 |

### 3.2 `ContextPack`

所有 Agent 共享的业务上下文。

```json
{
  "snapshot_id": "SNAP-20260608-MOCK",
  "warehouse_scope": [],
  "category_id": "CAT-FRUIT",
  "sku_ids": ["MAT-FR-005"],
  "risk_event_ids": [],
  "action_ids": ["ACT-001", "ACT-002"],
  "scenario_type": "combined",
  "assumptions": {
    "horizon_days": 7,
    "discount": 0.7
  },
  "hard_constraints": {
    "fefo_required": true,
    "l5_required_for_short_shelf_life": true,
    "no_external_write_without_approval": true
  },
  "available_tools": [
    "diagnose_l1",
    "diagnose_l2",
    "diagnose_l3",
    "diagnose_l4",
    "diagnose_l5",
    "run_simulation",
    "submit_actions"
  ]
}
```

字段映射：

| 字段 | 来源 / 映射 |
|---|---|
| `snapshot_id` | `WarehouseScopeRequest.snapshot_id`、各诊断响应。 |
| `warehouse_scope` | `WarehouseScopeRequest.warehouse_scope`。空数组表示全仓群。 |
| `category_id` | `L2Request.category_id`、`L3Request.category_id`。 |
| `sku_ids` | `L3Request.sku_ids`、`L4Request.sku_ids`、`L5Request.sku_ids`、`SimulationRequest.sku_ids`。 |
| `risk_event_ids` | `L4Request.risk_event_ids`。 |
| `action_ids` | `L5Request.action_ids`、`SubmitActionRequest.action_ids`。 |
| `scenario_type` | `SimulationRequest.scenario_type`。 |
| `assumptions` | `SimulationRequest.assumptions`，必须是 JSON Object。 |
| `available_tools` | Dify OpenAPI Tool 白名单。 |

### 3.3 `AgentResultEnvelope`

所有 Agent 的统一结果输出。

```json
{
  "agent_name": "库存通",
  "status": "OK",
  "summary": "水果品类存在库存超储和短保风险，需要下钻 SKU 与批次。",
  "evidence": [
    {
      "source": "diagnose_l2",
      "metric": "dii",
      "value": 1099.22,
      "explanation": "以工具返回为准"
    }
  ],
  "risk_events": [],
  "action_recommendations": [],
  "next_steps": ["DRILL_TO_L3"],
  "requires_human_approval": false,
  "handoff_to": "星航者",
  "guardrail_notes": ["知识库只解释，不覆盖工具事实"],
  "source_refs": ["Tool diagnose_l2.text", "knowledge_context_text"]
}
```

| 字段 | 类型 | 说明 |
|---|---|---|
| `agent_name` | string | Agent 名称。 |
| `status` | enum | `OK / NEED_MORE_INPUT / BLOCKED / ERROR`。 |
| `summary` | string | Agent 局部结论。 |
| `evidence` | array | 证据项，只能引用工具返回、会话变量或明确上下文。 |
| `risk_events` | array | 映射 `RiskEvent`。 |
| `action_recommendations` | array | 映射 `ActionRecommendation`。 |
| `next_steps` | array | 下一步。 |
| `requires_human_approval` | boolean | 是否需要人工确认。 |
| `handoff_to` | string | 下游 Agent 或 Workflow 节点。 |
| `guardrail_notes` | array | 无法判断项、事实边界、审批边界。 |
| `source_refs` | array | 工具、知识库、会话变量引用。 |

## 4. 各 Agent 详细规格

### 4.1 星航者 Agent

| 项 | 规格 |
|---|---|
| 定位 | 总调度、收敛者、最终 Reason Card 组织者。 |
| 核心问题 | “当前问题应该走哪个层级？多个专业 Agent 的结论如何收敛？” |
| 输入 | 用户问题、Parameter Extractor 输出、Question Classifier 结果、Context Pack、专业 Agent 输出、当前工具结果。 |
| 输出 | `OrchestratedReasonCard`、最终建议、下一步路由、待确认动作包。 |
| 可调用工具 | MVP 中不直接调用计算工具；后续可调用 `ontology_query`、`risk_event_create`，但必须引用专业 Agent 或 Method Provider 证据。 |
| 可用知识 | 规则、指标、字段解释；不得生成事实。 |
| 非职责 | 不直接重算库存金额、DII、调拨净收益、FEFO；不绕过专业 Agent；不提交动作。 |
| MVP 实现 | Dify Router + LLM Reason Card。 |

#### `OrchestratedReasonCard`

```json
{
  "title": "库存结构性风险诊断",
  "conclusion": "当前存在 P0 结构性库存风险。",
  "evidence_chain": [
    {
      "agent": "库存通",
      "source": "diagnose_l1",
      "claim": "全局状态为 StructuralImbalance",
      "evidence_refs": ["risk_events[0]", "top_categories[0]"]
    }
  ],
  "conflicts": [],
  "recommended_path": ["L1", "L2", "L3", "L5", "SIM", "ACTION_CONFIRM"],
  "final_next_step": "先下钻水蜜桃 SKU 并做批次效期校验"
}
```

### 4.2 库存通 Agent

| 项 | 规格 |
|---|---|
| 定位 | L1-L3 库存诊断 Agent。 |
| 核心问题 | “库存异常在哪里？严重程度是什么？需要下钻到哪一层？” |
| 输入 | `WarehouseScopeRequest`、`L2Request`、`L3Request`、Context Pack。 |
| 输出 | `InventoryDiagnosisInsight`，并复用 `L1DiagnosisResponse` / `L2DiagnosisResponse` / `L3DiagnosisResponse`。 |
| 可调用工具 | `diagnose_l1`、`diagnose_l2`、`diagnose_l3`；后续可接 `method_inventory`、`method_turnover`。 |
| 可用知识 | DII、超储、长尾、核心 SKU 缺货等指标解释。 |
| 非职责 | 不判断批次效期；不生成最终调拨方案；不提交动作。 |
| MVP 实现 | FastAPI L1/L2/L3 Tool Node。 |

#### `InventoryDiagnosisInsight`

```json
{
  "diagnosis_level": "L2",
  "status": "StructuralImbalance",
  "severity": "P0",
  "scope": {
    "snapshot_id": "SNAP-20260608-MOCK",
    "category_id": "CAT-FRUIT",
    "warehouse_scope": []
  },
  "risk_events": [],
  "action_recommendations": [],
  "drill_down_targets": {
    "sku_ids": ["MAT-FR-005"],
    "next_level": "L3"
  },
  "guardrail_notes": ["批次效期需交给补给通/L5 校验"]
}
```

### 4.3 远见者 Agent

| 项 | 规格 |
|---|---|
| 定位 | 预测偏差、需求趋势、生命周期风险解释 Agent。 |
| 核心问题 | “当前库存风险是否由需求下滑、预测偏差或生命周期变化导致？” |
| 输入 | L1-L3 工具结果、SKU 生命周期字段、未来预测或需求信号。 |
| 输出 | `ForecastInsight`。 |
| 可调用工具 | MVP 阶段不新增后端工具；未来接 `method_forecast_bias`、`method_lifecycle`。 |
| 可用知识 | 生命周期、预测偏差、保供风险解释。 |
| 非职责 | 不生成当前库存事实；不替代 L1-L5 诊断；证据不足时必须说明不能判断。 |
| MVP 实现 | Reason Card 中的解释维度，引用当前工具返回字段。 |

#### `ForecastInsight`

```json
{
  "demand_risk_level": "UNKNOWN",
  "lifecycle_stage": "Decline",
  "forecast_bias": null,
  "claims": [
    {
      "claim": "当前工具返回显示 SKU 生命周期为 Decline，可作为滞销风险解释线索。",
      "source": "Tool diagnose_l3.text"
    }
  ],
  "missing_evidence": ["当前工具未返回预测偏差或未来需求曲线"],
  "handoff_to": "星航者"
}
```

### 4.4 采购通 Agent

| 项 | 规格 |
|---|---|
| 定位 | 采购动作和 PO 干预 Agent。 |
| 核心问题 | “采购侧是否需要停采、减采或调整参数？” |
| 输入 | L3 风险、在途 PO 字段、ActionRecommendation 候选。 |
| 输出 | `ProcurementActionProposal`。 |
| 可调用工具 | MVP 复用 `diagnose_l3` 中的 `action_recommendations`；未来接 `method_po_in_transit`、`method_po_adjustable`。 |
| 可用知识 | PO、停采、减采、采购参数动作解释。 |
| 非职责 | 不直接修改 PO；不绕过审批；不宣称采购动作已执行。 |
| MVP 实现 | 文档定义 + L3 动作建议解释。 |

#### `ProcurementActionProposal`

```json
{
  "proposal_type": "ACT_STOP_PO",
  "target": {
    "sku_id": "MAT-FR-005",
    "po_ids": []
  },
  "rationale": "当前工具返回存在在途 PO 检查建议或采购动作建议。",
  "expected_impact": {},
  "requires_human_approval": true,
  "execution_boundary": "仅生成建议或提交回执，不直接冻结采购单"
}
```

### 4.5 补给通 Agent

| 项 | 规格 |
|---|---|
| 定位 | L4/L5 仓间调拨、批次效期、FEFO 校验 Agent。 |
| 核心问题 | “调拨是否可行？净收益是否为正？批次是否允许调拨或促销？” |
| 输入 | `L4Request`、`L5Request`、L3 风险、候选动作。 |
| 输出 | `ReplenishmentFeasibilityResult`，并复用 `TransferPlan`、`BatchCorrection`。 |
| 可调用工具 | `diagnose_l4`、`diagnose_l5`；未来接 `method_warehouse_balance`、`method_transfer_net_benefit`。 |
| 可用知识 | 调拨净收益、FEFO、remaining_days、sell_through_probability。 |
| 非职责 | 不提交动作；不声称调拨已执行；不跳过 L5 批次校验。 |
| MVP 实现 | FastAPI L4/L5 Tool Node。 |

#### `ReplenishmentFeasibilityResult`

```json
{
  "transfer_plans": [],
  "batch_corrections": [],
  "need_l5_check": true,
  "fefo_guardrail": "短保 SKU 调拨前必须先做批次效期校验",
  "handoff_to": "星航者"
}
```

### 4.6 知行者 Agent

| 项 | 规格 |
|---|---|
| 定位 | 审批、动作提交、回执解释 Agent。 |
| 核心问题 | “用户是否已确认？动作是否已提交？下一步等待什么？” |
| 输入 | `SubmitActionRequest`、`pending_action_ids`、`action_confirmed`、完整 actions payload。 |
| 输出 | `ActionSubmissionInterpretation`，并复用 `SubmitActionResponse`。 |
| 可调用工具 | `submit_actions`；未来接 `approval_router`、`erp_write_adapter`、`wms_write_adapter`。 |
| 可用知识 | ActionType、SUBMITTED 状态、审批与执行边界说明。 |
| 非职责 | 不生成新动作；不绕过人工确认；不声称 ERP/WMS 已执行完成。 |
| MVP 实现 | ACTION_CONFIRM + `submit_actions` Tool Node。 |

#### `ActionSubmissionInterpretation`

```json
{
  "submitted_count": 2,
  "receipts": [],
  "status_interpretation": "SUBMITTED 只代表已提交或已生成提交回执，不代表 ERP/WMS 已执行完成。",
  "next_step": "等待执行系统回执或人工复核",
  "requires_human_approval": false
}
```

## 5. Agent 协作链路与 handoff 协议

### 5.1 MVP Chatflow 链路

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

在 MVP 中：

- Tool Router + LLM Reason Card 共同承担星航者的一部分能力。
- L1-L3 Tool Node 承担库存通。
- L4-L5 Tool Node 承担补给通。
- ACTION_CONFIRM + submit_actions 承担知行者。
- 远见者、采购通先作为 Reason Card 的解释维度和未来扩展位。

### 5.2 目标多 Agent Workflow 链路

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

### 5.3 handoff 规则

| 上游 | 下游 | handoff 条件 | Payload |
|---|---|---|---|
| 星航者 | 库存通 | 需要 L1-L3 诊断 | `AgentTaskEnvelope.context_pack` |
| 库存通 | 补给通 | `next_steps` 包含 L4/L5 或短保/调拨风险 | `risk_events`、`action_recommendations`、`sku_ids` |
| 库存通 | 远见者 | 需要解释预测/生命周期原因 | SKU、生命周期、风险事件 |
| 库存通 | 采购通 | 存在 PO/在途/停采/减采建议 | L3 风险、采购动作候选 |
| 补给通 | 星航者 | 输出调拨/批次校验结果 | `TransferPlan`、`BatchCorrection` |
| 星航者 | 知行者 | 用户明确确认动作 | `action_ids` 或完整 `actions` |
| 知行者 | 星航者 | 返回提交回执 | `SubmitActionResponse` |

## 6. 事实源、知识源、动作源三层边界

| 层 | 来源 | 可用于 | 禁止 |
|---|---|---|---|
| 事实源 | FastAPI Tool 返回、会话变量、Repository 数据 | 诊断状态、风险等级、金额、DII、SKU、仓库、批次、动作建议 | 被知识库覆盖，被 LLM 重算 |
| 知识源 | Dify Knowledge Base、规则文档、指标文档、字段词典 | 解释公式、字段含义、规则边界、SOP | 生成当前业务事实、补造 ID/日期/金额 |
| 动作源 | `ActionRecommendation`、`submit_actions` 回执、审批状态 | 提交动作、解释提交状态、等待执行回流 | 绕过确认、宣称 ERP/WMS 已执行完成 |

## 7. 与现有 FastAPI / OpenAPI / Dify Chatflow 的映射

| 能力 | 当前 API / 节点 | 对应 Agent |
|---|---|---|
| 最新快照 | `GET /api/v1/snapshot/latest` | 星航者 / 库存通 |
| 全局诊断 | `POST /api/v1/diagnosis/l1` | 库存通 |
| 品类诊断 | `POST /api/v1/diagnosis/l2` | 库存通 |
| SKU 诊断 | `POST /api/v1/diagnosis/l3` | 库存通 / 采购通 |
| 调拨方案 | `POST /api/v1/diagnosis/l4` | 补给通 |
| 批次效期 | `POST /api/v1/diagnosis/l5` | 补给通 |
| 仿真对比 | `POST /api/v1/simulation/run` | 星航者 / 远见者 / 补给通 |
| 动作提交 | `POST /api/v1/actions/submit` | 知行者 |
| 知识解释 | Knowledge Retrieval | 所有 Agent 只读解释 |
| 最终回答 | LLM Reason Card | 星航者 |

## 8. MVP 验收清单

| 验收项 | 通过标准 |
|---|---|
| Agent 边界清晰 | 每个 Agent 有职责、非职责、输入、输出、工具、知识边界。 |
| Schema 可映射 | 通用 Schema 能映射到现有 `app/models.py` 或明确标记为未来扩展。 |
| 工具事实优先 | 回答中的事实来自 `current_tool_result_text` 或工具返回。 |
| 知识库不越界 | 知识库只解释规则、指标和字段，不补造业务事实。 |
| 动作状态正确 | `SUBMITTED` 不被解释成 ERP/WMS 已执行完成。 |
| Dify 可落地 | 每个 Agent 都能映射到当前 Tool Node、LLM 节点或未来 Dify Agent 节点。 |
| 不过度设计 | 本轮不要求新增后端 API、消息总线或独立 Runtime。 |

## 9. 后续 Runtime 演进路线

### 阶段一：Chatflow MVP

- 使用现有 FastAPI Tools 和 Dify Chatflow。
- 通过 Prompt、Router、变量和验收清单约束 Agent 行为。
- 适合经营会演示和字段/规则验证。

### 阶段二：Dify Workflow 多 Agent

- 将库存通、远见者、采购通、补给通拆成 Dify Agent / LLM 子节点。
- 使用 Workflow 并行分支和聚合节点。
- Human Input 作为审批门控。
- Method Provider 提供确定性计算。

### 阶段三：独立 Multi-Agent Runtime

仅在以下条件满足时启动：

- Dify Workflow 无法满足复杂并发、重试、审计、回放。
- 需要跨会话持久化 Agent 状态。
- 需要更细粒度的工具权限、审批和执行治理。
- Agent 输出需要后端强校验、版本化和长期归档。

进入阶段三后，再考虑新增 `agent_run`、`agent_task`、`agent_message`、`agent_tool_call`、`agent_result`、`agent_handoff` 等运行时对象。
