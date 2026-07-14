# xHawk 多智能体边界与 I/O Schema 设计

本文档用于把总设计文档中的 6 个核心 Agent 工程化，明确每个智能体的边界、职责、输入输出 Schema、工具权限和 Dify 落地方式。它是执行层规格文档，不替代总体架构设计。

## 1. 设计原则与当前实现边界

### 1.1 当前状态

当前 MVP 已落地的是：

- FastAPI 诊断服务：L1-L5、Simulation、Actions Submit。
- Dify Chatflow：参数抽取、路由、Knowledge Retrieval、OpenAPI Tool 调用、Reason Card、Answer。
- Repository 数据边界：生产在线查询固定使用 `NebulaGraphRepository` 和 `NebulaGraphQueryRepository`，L1-L5 诊断、计算工具和语义推理均从 NebulaGraph 读取事实；PostgreSQL 只作为 staging/projection 来源，不参与在线诊断。动态图谱推理由 `ontology.query.GraphReasoningService` 通过审计后的模板 nGQL 组装上下文。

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
| 动作提交不等于执行完成 | `SUBMITTED` 只能解释为提交回执或提交到模拟 Action Center，不代表 ERP/WMS/TMS 已执行完成。 |

### 1.3 Agent 与现有 MVP 的关系

| Agent | 当前 MVP 实现 | 后续演进 |
|---|---|---|
| 星航者 | Dify Router + LLM Reason Card | Dify Aggregator Agent / 独立编排 Agent |
| 库存通 | `inventory_analyze` | Dify Agent 节点 + NebulaGraph-backed 分析/诊断服务 |
| 远见者 | Reason Card 中的预测/生命周期解释维度 | 预测偏差与生命周期专用 Agent |
| 采购通 | L3 动作建议中的 PO/采购动作维度 | 采购方案 Agent + PO Method Provider |
| 补给通 | `diagnose_l4` / `diagnose_l5` | 调拨/批次/FEFO Agent |
| 知行者 | ACTION_CONFIRM + `submit_actions` | 审批与回写 Agent |

### 1.4 三层终极目标能力架构

xHawk 的长期目标按“认知层、决策层、执行层”演进。三层能力不是替代 6 个 Agent，而是定义 6 个 Agent 的能力分工和阶段化路线。

| 能力层 | 回答的问题 | 主要能力 | 主责 Agent |
|---|---|---|---|
| 认知层（AI 分析） | 发生了什么、为什么发生、未来可能怎样？ | 销售速率计算、需求预测、安全库存计算、多因子需求感知（天气/节日/竞品/促销） | 库存通、远见者 |
| 决策层（AI 推理） | 应该采取什么方案、方案优先级如何、风险如何取舍？ | 智能补货建议、分仓策略优化、滞销品识别、调仓指令生成 | 星航者、采购通、补给通 |
| 执行层（AI 行动） | 谁审批、怎么提交、执行状态如何回流、收益如何确认？ | 自动提交采购单、预警通知推送、补货计划报告生成、异常事件自动标记 | 知行者 |

能力到 Agent 的映射：

| 能力层 | 能力 | 主责 Agent | 辅助 Agent | 工具 / 数据 |
|---|---|---|---|---|
| 认知层 | 销售速率计算 | 库存通 | 远见者 | Method Provider、销售出库表 |
| 认知层 | 需求预测 | 远见者 | 星航者 | 历史销量、统计预测模型、外部因子 |
| 认知层 | 安全库存计算 | 库存通 | 远见者 | 服务水平、波动率、补货周期 |
| 认知层 | 多因子需求感知 | 远见者 | 星航者 | 天气、节日、促销、竞品、宏观数据 |
| 决策层 | 智能补货建议 | 星航者 | 库存通、远见者、采购通 | Replenishment Policy |
| 决策层 | 分仓策略优化 | 补给通 | 星航者、库存通 | 仓网约束、库存分布 |
| 决策层 | 滞销品识别 | 库存通 | 远见者 | 周转、生命周期、销量趋势 |
| 决策层 | 调仓指令生成 | 补给通 | 知行者 | TransferPlan、FEFO、净收益 |
| 执行层 | 自动提交采购单 | 知行者 | 采购通 | ERP Adapter、审批状态 |
| 执行层 | 预警通知推送 | 知行者 | 星航者 | 飞书/企业微信 Adapter |
| 执行层 | 补货计划报告生成 | 星航者 | 库存通、远见者、采购通 | Report Generator |
| 执行层 | 异常事件自动标记 | 库存通 / 星航者 | 知行者 | RiskEvent、ActionExecutionLog |

## 2. 6 个核心 Agent 边界矩阵

| Agent | 核心问题 | 负责层级 | 职责 | 非职责 | MVP 实现方式 |
|---|---|---|---|---|---|
| 星航者 | “用户目标如何拆解、应调度哪些 Agent、最终如何收敛？” | 全局编排、任务规划、Explain、Reason Card | 理解目标、任务分解、Agent 调度、冲突收敛、方案排序、最终回答组织 | 不重算 DII/净收益/FEFO；不编造工具未返回事实；不越过知行者直接执行动作 | Chatflow Router + LLM Reason Card；后续升级为 Planning/Aggregator Agent |
| 库存通 | “库存异常在哪里，严重程度如何？” | 认知层、L1-L3 | 全局、品类、SKU 级库存诊断；库存事实查询、分布、对比、趋势和根因分析；输出 RiskEvent 和 ActionRecommendation 候选 | 不做批次效期穿透；不提交动作；不判断 ERP/WMS 执行状态 | Dify Agent 节点，唯一事实工具 `inventory_analyze` |
| 远见者 | “未来需求、预测偏差、生命周期和外部因素是否解释了风险？” | 认知层、预测/需求解释，辅助 L1-L3/SIM | 需求预测、不确定性量化、外部因子感知、生命周期判断、保供风险评估、证据链解释 | 不生成库存事实；不替代诊断工具；无预测/外部因子数据时必须输出 `missing_evidence` | MVP 先作为 Reason Card 维度；近期接统计预测 Method Provider |
| 采购通 | “采购侧还能做什么干预？” | 决策层、L3 动作空间、采购方案 | 在途 PO 检查、停采/减采/采购参数调整建议、采购执行风险提示 | 不直接改采购单；不绕过审批；不声称 PO 已冻结或已执行 | MVP 复用 L3 动作建议 |
| 补给通 | “能不能调拨、调拨是否值得、批次是否可执行？” | 决策层、L4-L5 | 仓间水位、调拨净收益、FEFO、批次效期、L5 反向修正 L4、调仓指令候选生成 | 不提交动作；不宣称调拨已执行；不绕过批次校验 | L4/L5 Tool Node |
| 知行者 | “哪些动作已确认提交，下一步状态是什么？” | 执行层、ACTION / Human Input | 二次确认、动作提交、回执解释、审批/ERP/WMS/TMS 状态机设计、等待执行系统回流 | 不生成新的业务方案；不把 `SUBMITTED` 解释成执行完成；不绕过人工确认或外部系统证据 | ACTION_CONFIRM + `submit_actions`；后续接审批与回写 Adapter |

## 3. 通用输入输出 Schema

本节用 JSON Schema 风格描述 Agent 协议。当前不要求立即转为 Pydantic 代码，但字段应尽量映射现有 `app/schemas/`；`app/models.py` 只是历史兼容入口。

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
  "snapshot_id": "SNAP-20260702-POSTGRES-REALISTIC",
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
    "inventory_analyze",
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

### 3.3 `AgentTaskResult`

所有专业 Agent 返回给星航者的统一结果输出。星航者 Aggregator 只聚合该结构，不消费散文回答、不重算专业指标。

```json
{
  "task_id": "T1",
  "agent_id": "inventory",
  "agent_name": "库存通",
  "status": "OK",
  "summary": "水果品类存在库存超储和短保风险，需要下钻 SKU 与批次。",
  "result": {},
  "evidence": [
    {
      "source": "inventory_analyze",
      "claim": "工具返回显示水果品类存在库存风险。",
      "refs": ["Tool inventory_analyze.text"],
      "data": {"row_count": 3}
    }
  ],
  "missing_evidence": [],
  "risk_events": [],
  "action_recommendations": [],
  "handoff_requests": [
    {
      "target_agent": "replenishment",
      "reason": "需要校验批次效期和调拨可行性",
      "required_inputs": ["sku_ids", "warehouse_ids", "batch_ids"]
    }
  ],
  "next_steps": ["DRILL_TO_L3"]
}
```

| 字段 | 类型 | 说明 |
|---|---|---|
| `task_id` | string | 星航者 TaskPlan 中的任务 ID。 |
| `agent_id` | string | Agent Registry 中的 Agent ID。 |
| `agent_name` | string | Agent 名称。 |
| `status` | enum | `OK / PARTIAL / NEEDS_CLARIFICATION / FAILED / SKIPPED`。 |
| `summary` | string | Agent 局部结论。 |
| `result` | object | 专业 Agent 原始结构化结果，例如 `InventoryAnalysisResult`。 |
| `evidence` | array | 证据项，只能引用工具返回、会话变量或明确上下文。 |
| `missing_evidence` | array | 缺失证据，必须进入星航者最终回答。 |
| `risk_events` | array | 映射 `RiskEvent`。 |
| `action_recommendations` | array | 映射 `ActionRecommendation`。 |
| `handoff_requests` | array | 下游转交请求，目标必须在 Agent Registry 中存在。 |
| `next_steps` | array | 专业 Agent 建议的下一步。 |

## 4. 各 Agent 详细规格

### 4.1 星航者 Agent

| 项 | 规格 |
|---|---|
| 定位 | 总规划 Agent / 任务分解 Agent / 调度 Agent / 决策收敛 Agent。 |
| 核心问题 | “用户目标如何拆解？应调度哪些专业 Agent？多个 Agent 的证据冲突如何收敛？” |
| 输入 | 用户问题、Parameter Extractor 输出、Question Classifier 结果、Context Pack、专业 Agent 输出、当前工具结果。 |
| 输出 | `TaskPlan`、`DecisionSynthesis`、`OrchestratedReasonCard`、最终建议、下一步路由、待确认动作包。 |
| 可调用工具 | MVP 中不直接调用计算工具；后续可调用 `ontology_query`、`risk_event_create`，但必须引用专业 Agent 或 Method Provider 证据。 |
| 可用知识 | 规则、指标、字段解释；不得生成事实。 |
| 非职责 | 不直接重算库存金额、DII、调拨净收益、FEFO；不绕过专业 Agent；不提交动作。 |
| MVP 实现 | Dify Router + LLM Reason Card。 |

#### `TaskPlan`

星航者首先输出任务规划，用于说明如何拆解用户目标、选择哪些 Agent、每个 Agent 需要回答什么问题。

```json
{
  "goal": "降低水果品类高库存风险",
  "planning_rationale": "用户问题涉及库存异常、需求趋势、采购动作和批次调拨可行性，需要先认知诊断，再决策收敛，最后进入执行确认。",
  "subtasks": [
    {
      "task_id": "T1",
      "assigned_agent": "库存通",
      "objective": "识别当前库存异常和风险 SKU",
      "required_tools": ["inventory_analyze"],
      "expected_output": "InventoryAnalysisResult"
    },
    {
      "task_id": "T2",
      "assigned_agent": "远见者",
      "objective": "判断未来需求趋势、预测偏差和生命周期风险",
      "required_tools": ["method_statistical_forecast"],
      "expected_output": "ForecastInsight"
    },
    {
      "task_id": "T3",
      "assigned_agent": "采购通",
      "objective": "判断停采、减采或采购参数调整空间",
      "required_tools": ["method_po_in_transit", "method_po_adjustable"],
      "expected_output": "ProcurementActionProposal"
    },
    {
      "task_id": "T4",
      "assigned_agent": "补给通",
      "objective": "判断调拨、FEFO 和批次效期可执行性",
      "required_tools": ["diagnose_l4", "diagnose_l5"],
      "expected_output": "ReplenishmentFeasibilityResult"
    }
  ],
  "execution_gate": "所有动作建议必须交给知行者二次确认或审批"
}
```

#### `DecisionSynthesis`

```json
{
  "recommended_strategy": "先批次校验，再组合促销、调拨和停采动作",
  "alternatives": [
    {
      "strategy_id": "ALT-001",
      "summary": "只做促销，不做调拨",
      "tradeoff": "执行简单，但可能无法解决仓间不均衡"
    }
  ],
  "conflicts": [
    {
      "agents": ["库存通", "远见者"],
      "conflict": "当前库存超储，但远见者认为未来需求可能回升",
      "resolution": "保留补货或停采前置审批，优先使用可逆动作"
    }
  ],
  "risk_tradeoffs": ["现金占用下降 vs 缺货风险上升"],
  "handoff_to": "知行者"
}
```

#### `OrchestratedReasonCard`

```json
{
  "title": "库存结构性风险诊断",
  "conclusion": "当前存在 P0 结构性库存风险。",
  "task_plan_ref": "TASK-20260629-001",
  "evidence_chain": [
    {
      "agent": "库存通",
      "source": "inventory_analyze",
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
| 输入 | `InventoryAnalysisTask`、用户原始问题、Context Pack、可选结构化范围。 |
| 输出 | `InventoryAnalysisResult`，包含 `plan`、`report` 和可选 `diagnosis_result`；后端内部复用 `L1DiagnosisResponse` / `L2DiagnosisResponse` / `L3DiagnosisResponse`。 |
| 可调用工具 | `inventory_analyze`。Dify 层不再拆 `diagnose_l1/l2/l3`。 |
| 可用知识 | DII、超储、长尾、核心 SKU 缺货等指标解释。 |
| 非职责 | 不判断批次效期；不生成最终调拨方案；不提交动作。 |
| MVP 实现 | FastAPI `inventory_analyze` 统一入口。 |

#### `InventoryDiagnosisInsight`

```json
{
  "diagnosis_level": "L2",
  "status": "StructuralImbalance",
  "severity": "P0",
  "scope": {
    "snapshot_id": "SNAP-20260702-POSTGRES-REALISTIC",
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
| 定位 | 认知层核心 Agent：需求预测、不确定性量化、外部因子感知、生命周期和保供风险解释。 |
| 核心问题 | “当前库存风险是否由需求变化、预测偏差、生命周期变化、外部因素或供应风险导致？” |
| 输入 | L1-L3 工具结果、SKU 生命周期字段、历史销量、预测基线、外部因子、供应商交期和在途信号。 |
| 输出 | `ForecastInsight`、`StatisticalForecastSummary`、`missing_evidence`。 |
| 可调用工具 | MVP 阶段不新增后端工具；近期接 `method_statistical_forecast`、`method_forecast_bias`、`method_lifecycle`。 |
| 可用知识 | 生命周期、预测偏差、统计预测口径、保供风险、外部因子解释。 |
| 非职责 | 不生成当前库存事实；不替代 L1-L5 诊断；不把缺失外部因素编造成预测结论；证据不足时必须输出 `missing_evidence`。 |
| MVP 实现 | Reason Card 中的解释维度，引用当前工具返回字段；统计预测作为近期 Method Provider 能力。 |

#### 远见者分阶段能力

| 阶段 | 能力边界 | 数据要求 | 输出要求 |
|---|---|---|---|
| 阶段 1：MVP 可解释预测维度 | 只解释生命周期、`daily_sales_qty`、`in_transit_po_qty` 等当前工具已有字段 | L1-L3 工具结果、SKU 生命周期字段 | 缺少历史预测序列、外部因子或供应商交期时，必须输出 `missing_evidence` |
| 阶段 2：统计预测能力（近期目标） | 移动平均、趋势、标准差、置信区间、MAPE/WAPE/Bias、预测偏差方向 | 历史销量、历史预测、仓库/SKU 粒度时间序列 | 输出可解释统计预测摘要，不输出深度模型结论 |
| 阶段 3：深度预测模型（长期目标） | LSTM + Transformer 集成、分位数预测 P50/P80/P95、多因子特征融合、供应商交期概率模型 | 外部因子、促销日历、天气、节假日、竞品、供应商履约数据 | 输出模型版本、特征来源、置信区间和漂移监控结果 |

#### `ForecastInsight`

```json
{
  "demand_direction": "declining | stable | growing | unknown",
  "demand_risk_level": "low | medium | high | unknown",
  "lifecycle_stage": "Decline",
  "forecast_bias_direction": "over_forecast | under_forecast | balanced | unknown",
  "forecast_bias_magnitude": null,
  "uncertainty_level": "low | medium | high | unknown",
  "statistical_forecast": {
    "method": "moving_average | exponential_smoothing | seasonal_baseline | unavailable",
    "horizon_days": 7,
    "mean_daily_demand": null,
    "std_daily_demand": null,
    "confidence_interval": {
      "lower": null,
      "upper": null,
      "confidence_level": 0.8
    },
    "mape": null,
    "wape": null,
    "bias": null
  },
  "external_signals": {
    "weather": "missing",
    "holiday": "missing",
    "promotion": "missing",
    "competitor": "missing"
  },
  "supply_risk": {
    "in_transit_po_qty": 0,
    "lead_time_risk_level": "unknown"
  },
  "claims": [
    {
      "claim": "当前工具返回显示 SKU 生命周期为 Decline，可作为滞销风险解释线索。",
      "source": "Tool inventory_analyze.text"
    }
  ],
  "missing_evidence": [
    "当前工具未返回历史预测序列",
    "当前未接入天气/节日/促销/竞品信号",
    "当前未接入供应商交期分布"
  ],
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
| 可调用工具 | MVP 复用 `inventory_analyze` 诊断结果中的 `action_recommendations`；未来接 `method_po_in_transit`、`method_po_adjustable`。 |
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

#### Action Lifecycle 状态机

当前 MVP 中，知行者只实现到 `SUBMITTED`。长期设计中，知行者负责审批、提交、目标系统接收、执行、校验和收益确认的状态机，但每一步状态推进必须来自审批系统、ERP/WMS/TMS、通知系统、财务系统或数据回流证据，不能由 LLM 主观推进。

```text
DRAFT
-> RECOMMENDED
-> PENDING_APPROVAL
-> APPROVED / REJECTED
-> SUBMITTED
-> ACCEPTED_BY_TARGET_SYSTEM / REJECTED_BY_TARGET_SYSTEM
-> EXECUTING
-> EXECUTED
-> VERIFIED
-> BENEFIT_CONFIRMED
-> CLOSED
```

异常状态：

```text
FAILED
CANCELLED
EXPIRED
PARTIAL_EXECUTED
ROLLBACK_REQUIRED
```

| 状态 | 含义 | 触发证据 | 是否代表业务已执行 |
|---|---|---|---|
| `DRAFT` | 动作草案 | Agent 输出或规则生成草案 | 否 |
| `RECOMMENDED` | 系统建议动作 | `ActionRecommendation` 或 ReasonCard | 否 |
| `PENDING_APPROVAL` | 等待人工审批 | 审批单创建成功 | 否 |
| `APPROVED` | 审批通过 | 审批系统返回 `approved_by`、`approved_at` | 否 |
| `REJECTED` | 审批拒绝 | 审批系统返回拒绝原因 | 否 |
| `SUBMITTED` | 已提交到目标系统或模拟 Action Center | `submit_actions` 回执或目标系统提交回执 | 否 |
| `ACCEPTED_BY_TARGET_SYSTEM` | 目标系统已接收 | ERP/WMS/TMS 返回受理编号 | 否 |
| `REJECTED_BY_TARGET_SYSTEM` | 目标系统拒收 | ERP/WMS/TMS 返回错误码和拒绝原因 | 否 |
| `EXECUTING` | 目标系统执行中 | 目标系统任务状态为处理中 | 否 |
| `EXECUTED` | 目标系统返回执行完成 | 目标系统执行完成回执 | 是，但仍需校验 |
| `VERIFIED` | xHawk 已通过数据回流验证 | 库存、采购、调拨或财务数据回流校验通过 | 是 |
| `BENEFIT_CONFIRMED` | 财务/经营指标确认收益 | 释放现金流、减少损耗、服务水平改善等指标确认 | 是，且进入收益闭环 |
| `CLOSED` | 动作闭环关闭 | 审计归档完成 | 是 |

未来外部系统映射：

| 外部系统 | 知行者动作 | 返回证据 |
|---|---|---|
| 审批系统 | 创建审批包、查询审批状态 | `approval_id`、`approved_by`、`approved_at`、`reject_reason` |
| ERP | 提交采购变更、停采、减采 | `erp_doc_id`、`accepted/rejected`、错误码 |
| WMS | 提交调拨、批次修正 | `wms_task_id`、`execution_status`、批次执行结果 |
| TMS | 运输调度 | `shipment_id`、`eta`、运输状态 |
| 飞书/企业微信 | 预警通知、审批提醒 | `message_id`、`read_status`、回执时间 |
| 财务/BI | 收益确认 | `released_cash`、`loss_avoided`、`verified_at` |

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
- 库存通 Dify Agent 节点承担库存通，节点内部唯一事实工具为 `inventory_analyze`。
- L4-L5 Tool Node 承担补给通。
- ACTION_CONFIRM + submit_actions 承担知行者。
- 远见者、采购通先作为 Reason Card 的解释维度和未来扩展位。

### 5.2 目标多 Agent Workflow 链路

目标链路按三层能力组织：星航者先做任务规划，再按认知层、决策层、执行层推进。

```text
事件/用户问题
-> 参数抽取
-> Context Pack 构建
-> Knowledge Retrieval
-> 星航者：理解目标、任务规划、Agent 分派
-> 认知层 Agent
   -> 库存通：库存事实查询、分布、对比、趋势、根因分析和 L1-L3 内部诊断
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

### 5.3 handoff 规则

| 上游 | 下游 | handoff 条件 | Payload |
|---|---|---|---|
| 星航者 | 库存通 | 需要库存事实查询、分布、对比、趋势、根因分析或 L1-L3 诊断 | `InventoryAnalysisTask` / `AgentTaskEnvelope.context_pack` |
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
| 库存统一分析 | `POST /api/v1/agent/inventory/analyze` | 库存通 |
| 全局/品类/SKU 诊断 | 库存通后端内部 L1/L2/L3 技能 | 库存通 |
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
| Schema 可映射 | 通用 Schema 能映射到现有 `app/schemas/` 或明确标记为未来扩展。 |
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
