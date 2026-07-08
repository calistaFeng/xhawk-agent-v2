# xhawk新一代泛供应链决策执行平台 — 智能体技术架构设计方案（基于 Dify 实现）

**核心设计决策（TL;DR）**

1. **核心平台**：以 **Dify 1\.9\+** 为智能体编排核心，利用其 **Queue\-based Graph Engine** 实现多智能体并发推理，利用 **Knowledge Pipeline** 构建业务知识上下文。
2. **架构模式**：采用 **“轻量本体\+确定性计算微服务”** 架构。本体结构由NebulaGraph存储承载，所有业务公式计算由独立的 **Method Provider** 微服务提供，避免 LLM 幻觉。
3. **诊断引擎**：实现 **五级分辨率（L1\-L5）** 诊断，通过 Dify Workflow 的串并联节点编排，支持从全局概览到批次执行校验的任意层级下钻与反向修正。
4. **安全沙箱**：设计 **“沙箱分支”** 机制，所有优化方案在独立的数据库分支（`branch_id`）中进行 What\-if 模拟和审批，零拷贝隔离生产数据。
5. **业务闭环**：将“事件→诊断→方案→审批→执行→回写”完整映射到 **Dify Workflow DAG** 中，关键审批环节使用 **Human Input 节点**，实现人机协同。

**当前 MVP 落地状态（2026-06-29）**

- 已落地：FastAPI L1-L5 诊断、Simulation、Actions Submit；Dify Chatflow 参数抽取、路由、Knowledge Retrieval、OpenAPI Tool 调用、Reason Card 和演示验收链路。
- 设计中：6 个核心 Agent 的职责边界、输入输出 Schema、Dify Workflow 多 Agent 编排方式，详见 [多智能体边界与 I/O Schema 设计](../docs/multi-agent-boundaries-and-schemas.md) 和 [Dify 多智能体 Workflow 技术实现方案](../docs/dify-multi-agent-workflow-spec.md)。
- 后续演进：独立 Multi-Agent Runtime、正式 Dify Workflow 并行 Agent、ERP/WMS 正式执行回写、收益兑现闭环仍属于后续阶段。
- 事实边界：工具返回是当前业务事实来源；知识库只解释规则、指标、字段和 SOP；`SUBMITTED` 只代表提交回执，不代表 ERP/WMS 已执行完成。

**三层终极目标能力架构**

xHawk 的长期目标是面向供应链经营决策的多智能体平台。三层能力不是替代 6 个 Agent，而是定义 Agent 的能力分工和演进方向：

| 能力层            | 回答的问题                                         | 主要能力                                                                    | 主责 Agent             |
| ----------------- | -------------------------------------------------- | --------------------------------------------------------------------------- | ---------------------- |
| 认知层（AI 分析） | 发生了什么、为什么发生、未来可能怎样？             | 销售速率计算、需求预测、安全库存计算、多因子需求感知（天气/节日/竞品/促销） | 库存通、远见者         |
| 决策层（AI 推理） | 应该采取什么方案、方案优先级如何、风险如何取舍？   | 智能补货建议、分仓策略优化、滞销品识别、调仓指令生成                        | 星航者、采购通、补给通 |
| 执行层（AI 行动） | 谁审批、怎么提交、执行状态如何回流、收益如何确认？ | 自动提交采购单、预警通知推送、补货计划报告生成、异常事件自动标记            | 知行者                 |

核心设计修正：

- **远见者**从“预测解释维度”升级为认知层核心 Agent，负责需求预测、不确定性量化、外部因素集成、生命周期判断、保供风险评估和证据可追溯。近期优先采用移动平均、趋势、标准差、置信区间、预测偏差等统计预测方法；深度模型属于后续阶段。
- **星航者**不仅做路由和收敛，还负责理解用户目标、规划任务、拆解需求、分派给相应能力 Agent、处理 Agent 之间的证据冲突，并输出最终 ReasonCard。
- **知行者**当前 MVP 仍只实现到 `SUBMITTED` 提交回执；长期负责正式审批系统 / ERP / WMS / TMS / 通知 / 财务回写的 Action Lifecycle 状态机，但每个状态推进必须由外部系统回执或数据回流证据触发，不能由 LLM 主观推进。

# 背景、目标与约束

## 业务背景

本方案源自《Aquilair 新一代泛供应链决策执行平台 MVP0\.1 业务闭环设计（608版）》，旨在构建一个 **基于供应链本体的智能运营决策中枢**。核心痛点在于：财务（资金占用）、供应链（高库存/缺货）、计划（预测偏差）、采购（PO）等各部门语言不通，经营会议高度依赖人工查数与归因，效率低下且不可复用；库存优化方案在报表层看似正确，但落到批次层常因 FEFO、效期、调拨净收益等硬约束而无法执行。

## MVP0\.1 业务目标

聚焦 **“高库存压降”** 单一场景，在客户真实经营会上，实现 **10分钟内** 完成一次全链路诊断。输出可解释的 **ReasonCard**、3套可比较的 **动作方案**，并打通 **“审批→执行→收益回写”** 的完整闭环，量化释放的现金流。技术实现上，使用最少数据源（ERP \+ WMS \+ 计划/BI \+ POS）跑通验证。

## 功能、非功能需求与约束

### 功能需求（F\-001 至 F\-010）

| 编号   | 需求描述                                                                                                          | 优先级     | 业务来源                  |
| ------ | ----------------------------------------------------------------------------------------------------------------- | ---------- | ------------------------- |
| F\-001 | 经营告警卡：自动生成 CapitalOverrunEvent，展示预算偏离、L1\-L3进度、建议动作                                      | P0         | 4\.1、界面草图1           |
| F\-002 | 诊断 ReasonCard：展示证据链、AI根因、推荐动作、支持追问                                                           | P0         | 4\.1、界面草图2           |
| F\-003 | 动作方案沙箱：3套方案对比（A/B/C）、推荐组合、保留替代方案                                                        | P0         | 4\.1、界面草图3           |
| F\-004 | 审批执行与回写：审批包（责任人/动作对象/金额/风险）→ 执行 → ActionExecutionLog → 收益回写                      | P0         | 11\.2、闭环大图           |
| F\-005 | 本体 Context Pack：智能体共享“对象\+ 范围 \+ 信号 \+ 候选动作 \+ 硬约束”                                        | P0         | 8\.1（Context Pack 示例） |
| F\-006 | L1\-L5 五级分辨率：可任意层级切入/跳出，L5校验反向修正L4方案                                                      | P0`<br>` | 13\.1                     |
| F\-007 | 多智能体并发推理：库存通、远见者、采购通、补给通并行 → 星航者收敛 → 知行者推动执行                              | P0         | 11\.2                     |
| F\-008 | 30个核心 Skills：覆盖意图识别、本体遍历、周转诊断、品类诊断、采购干预、仓网调拨、批次效期、策略参数、沙箱、证据链 | P0         | 12\.3 MVP0\.1 Skills      |
| F\-009 | 知识库/规则服务：确定性计算交给 Rule/Method，不走大模型                                                           | P0         | 12\.1、12\.2              |
| F\-010 | 经营会现场对话交互：支持CFO/CSO连续追问“高在哪/为什么/有什么方案/能不能执行”                                    | P0         | 4\.2                      |

### 非功能需求

- **响应性能**：单次智能体调用 P95 \< **8s**；端到端“对话到方案” P95 \< **30s**。
- **可用性**：核心诊断服务 SLA ≥ **99\.5%**；智能体服务 SLA ≥ **99\.9%**。
- **可观测性**：每个 ReasonCard、ActionRecommendation、ActionExecutionLog 全程留痕。
- **可解释性**：每个结论必须挂载 **“证据链 \+ 计算口径 \+ 反证”**。
- **可复用性**：Skill 与 Agent 解耦，同一 Skill 可被多个 Agent 组合调用。
- **可治理性**：权限控制到工作空间、知识库、工具、Agent 级别。
- **可扩展性**：未来可平滑接入 4 个非 MVP 智能体（品类通、策略通、鲜度通、明算者）。

### 核心约束

- **技术栈**：核心平台必须使用 **Dify 1\.9\+**（用户指定）。
- **部署形态**：客户现场 **私有化部署**，数据不出内网。
- **数据源**：ERP/WMS/计划/BI/POS/财务 6 个外部系统，**只读接入**。
- **业务边界**：MVP0\.1 不做完整本体深度对象化，聚焦 **“事实结构化、风险和动作对象化、复杂推理放进 ReasonCard”**。
- **不做事项**：不替代 ERP/WMS 核心系统；不直接执行写入外部系统（仅通过写适配器回写 ActionExecutionLog 和本体库）。

# 总体架构设计

## 架构总览

系统采用十层架构设计，自上而下分别为：

1. **接入层**：Web / API / 飞书机器人 / 移动端。
2. **对话编排层**：Dify Chatflow（多智能体协同对话入口）。
3. **智能体层**：6 个核心 Agent（星航者\(总调度react\+反思\)、库存通（L1\-L3库存诊断\+分析）、远见者（预测）、采购通（方案生成）、补给通（测试验证对比方案）、知行者（人工审核\+回写））。
4. **工作流层**：Dify Workflow（事件→诊断→方案→审批→回写端到端 DAG）。
5. **Skills 层**：30 个核心 Skill（按 10 大类编排的 Dify Workflow 或 Prompt 模板）。
6. **工具/方法层**：Method Provider（确定性计算微服务）\+ 外部 API 工具。
7. **知识层**：Dify Knowledge Pipeline（本体/规则/历史/SOP 知识化）。
8. **本体服务层**：NebulaGraph（承载 Object/Property/Link/RiskEvent/Action/ReasonCard）。
9. **数据源适配层**：ERP/WMS/计划/POS/财务只读 API/CDC。
10. **基础设施层**：K8s \+ Helm \+ PostgreSQL HA \+ Redis \+ Qdrant \+ Sandbox。

## 核心组件清单

| 组件                                             | 职责                                                  | Dify 形态                        | 部署方式            |
| ------------------------------------------------ | ----------------------------------------------------- | -------------------------------- | ------------------- |
| Aquilair Chatflow                                | 对话入口，经营会现场多轮追问                          | Dify Chatflow                    | Dify Web/API        |
| 星航者 Agent                                     | 统筹调度，收敛其他Agent结论                           | Dify Agent 节点                  | Dify API            |
| 库存通 / 远见者 / 采购通 / 补给通 / 知行者 Agent | 5个专业领域智能体                                     | Dify Agent 节点                  | Dify API            |
| 事件巡检 Workflow                                | 定时扫描 CapitalOverrunEvent                          | Dify Workflow\+ Trigger          | Dify Worker         |
| 诊断 Workflow\(L1\-L5\)                          | 五级分辨率诊断                                        | Dify Workflow（含并行分支）      | Dify Worker`<br>` |
| 方案沙箱 Workflow                                | 调拨/减采/促销/参数多方案对比                         | Dify Workflow（带 Sandbox 节点） | Dify Worker`<br>` |
| 审批 Workflow                                    | RiskEvent→ActionRec→审批→执行                      | Dify Workflow\+ Human Input      | Dify Worker         |
| 回写 Workflow                                    | 收益兑现 → 预算/资金口径                             | Dify Workflow\+ HTTP             | Dify Worker         |
| Knowledge Pipeline                               | 本体/规则/SOP 知识化                                  | Dify Knowledge Pipeline          | Dify Worker         |
| Method Provider                                  | 库存金额/周转/FEFO/净收益等确定性计算                 | 独立 Python 微服务               | K8s Deployment      |
| 本体服务                                         | Object/Property/Link/RiskEvent/Action/ReasonCard 存储 | NebulaGraph`<br>`              | StatefulSet         |
| Qdrant                                           | 向量检索（ReasonCard 历史/规则）                      | 独立集群                         | StatefulSet         |
| Redis                                            | 会话/上下文/消息（Redis Streams）                     | 独立集群                         | StatefulSet         |

## 端到端数据流（10步主链路）

11. **触发**：Trigger 节点 cron 每天 08:00 巡检 ERP\+WMS 数据，生成 CapitalOverrunEvent 入本体库。
12. **上下文构建**：Knowledge Retrieval \+ SQL 工具，组装 Context Pack（任务类型/触发事件/范围/Top风险/信号/候选动作/硬约束）。
13. **多 Agent 并发**：Workflow 并行分支同时拉起库存通、远见者、采购通、补给通四个 Agent。
14. **批次元数据校验**：5 个 Agent 共享 Method Provider 工具，调用 FEFO、调拨净收益、批次剩余效期等计算。
15. **星航者收敛**：串行分支，星航者综合 4 个 Agent 结论，输出推荐动作组合与替代方案。
16. **方案沙箱**：Workflow 进入沙箱分支，调用 Sandbox 节点进行 what\-if 模拟，输出 A/B/C 三套方案。
17. **ReasonCard 生成**：LLM 节点结合证据链生成结构化 ReasonCard（风险摘要/证据/根因/推荐）。
18. **审批**：Human Input 节点暂停，等待 CFO/CSO 审批动作包。
19. **执行**：审批通过后，调用 ERP/WMS API（仅写明文/调拨单/参数调整），写入 ActionExecutionLog。
20. **收益回写**：定时 Workflow 拉取执行结果，调用财务视图，量化“释放现金流”，回写至预算口径。

# 关键模块详细设计

**模块概览**

- **A 本体服务**：基于 PostgreSQL 的轻量本体存储与沙箱分支机制。
- **B 智能体实现**：6个核心 Dify Agent 的职责与工具配置。
- **C Skills 体系**：30个 MVP 核心 Skill 的 Dify Workflow 实现。
- **D Method Provider**：承载确定性计算的独立微服务。
- **E 知识库**：基于 Dify Knowledge Pipeline 的知识化流水线。
- **F 触发与执行**：事件触发、人机审批与回写适配器。

**关键技术/组件**

- **NebulaGraph** \(`aquilair_object`, `branch_id`\)
- **Dify Agent 节点** \(ReAct/Function Calling\)
- **Dify Workflow** / **Prompt 模板**
- **Python 微服务** \(9个核心 HTTP 接口\)
- **Dify Knowledge Pipeline** \(Extract→Load\)
- **Dify Trigger** / **Human Input 节点** / **HTTP 工具**

## 模块 A：本体服务

承载业务对象的结构化定义与关系，实现沙箱隔离。

### 核心表结构

```SQL
-- 对象主表（通用）
CREATE TABLE aquilair_object (
  object_id    UUID PRIMARY KEY,
  object_type  VARCHAR(64) NOT NULL,        -- 如 OnhandInventory
  tenant_id    VARCHAR(64) NOT NULL,
  pk_biz       VARCHAR(128) NOT NULL,       -- 业务主键，如 P001@SH
  payload      JSONB NOT NULL,              -- 属性数据
  version      INT DEFAULT 1,
  is_branch    BOOLEAN DEFAULT FALSE,       -- 是否为沙箱分支
  branch_id    UUID,                        -- 关联的沙箱分支ID
  created_at   TIMESTAMPTZ DEFAULT now(),
  updated_at   TIMESTAMPTZ DEFAULT now(),
  UNIQUE(tenant_id, object_type, pk_biz, COALESCE(branch_id, '00000000-0000-0000-0000-000000000000'))
);

-- 风险事件表
CREATE TABLE risk_event (
  event_id     UUID PRIMARY KEY,
  tenant_id    VARCHAR(64),
  event_type   VARCHAR(64),                 -- CAPITAL_OVERRUN, OVERSTOCK
  severity     VARCHAR(16),                 -- P0/P1/P2
  status       VARCHAR(16),                 -- OPEN/CLOSED/CANCELLED
  object_refs  JSONB,                       -- 关联对象列表
  reason_card  JSONB,                       -- 关联的ReasonCard快照
  opened_at    TIMESTAMPTZ,
  closed_at    TIMESTAMPTZ
);
```

**沙箱分支机制**：所有 `ActionRecommendation` 在沙箱模式下作用于独立的“对象分支”（通过 `branch_id` 标识），实现零拷贝隔离。审批通过后，由回写 Workflow 将分支数据合并至主线。

## 模块 B：智能体实现（Dify Agent 节点）

| 智能体                   | 核心职责                              | 策略             | 关键工具（HTTP）                                                  |
| ------------------------ | ------------------------------------- | ---------------- | ----------------------------------------------------------------- |
| **星航者**         | 统筹调度，收敛结论，输出方案          | ReAct            | `method_provider`, `ontology_query`, `risk_event_create`    |
| **库存通**         | L1/L2/L3库存金额、周转、超储诊断      | ReAct            | `method_inventory`, `method_turnover`, `ontology_query`     |
| **远见者**         | 需求预测偏差、生命周期、保供风险      | ReAct            | `method_forecast_bias`, `method_lifecycle`                    |
| **采购通**         | 在途冲击、PO调整性、减采/停采`<br>` | ReAct            | `method_po_in_transit`, `method_po_adjustable`                |
| **补给通**`<br>` | 仓间水位、调拨可行性、调拨净收益      | ReAct            | `method_warehouse_balance`, `method_transfer_net_benefit`     |
| **知行者**         | 生成动作推荐，推动审批与回写          | Function Calling | `erp_write_adapter`, `wms_write_adapter`, `approval_router` |

## 模块 C：Skills 体系

**实现思路**：每个 Skill 实现为一个 **Dify Workflow**（稳定骨架）或一个 **Prompt 模板 \+ 工具组合**（灵活推理）。30个 MVP Skills 注册到“Skills 目录”知识库，供 Agent 通过 Knowledge Retrieval 动态发现与调用。

**MVP0\.1 核心 Skills 示例**：

- **意图与任务规划 \(5\)**: S001 意图识别、S003 范围识别、S004 L1\-L5穿透深度选择。
- **周转与资金 \(3\)**: S019 周转异常诊断、S022 消化能力评估、S024 超储贡献拆解。
- **采购干预 \(3\)**: S035 在途冲击分析、S037 PO调整性判断、S039 减采机会识别。
- **仓网调拨 \(3\)**: S044 仓间水位分析、S046 调拨可解性判断、S049 调拨净收益计算。

## 模块 D：Method Provider（确定性计算微服务）

承载所有业务公式计算，由 Dify Agent 通过 HTTP 工具调用，**确保计算准确性，避免 LLM 幻觉**。

### 关键接口示例

```YAML
POST /api/v1/calc/inventory_amount
请求体: { "tenant_id": "T001", "warehouse_ids": ["WH01"], "as_of": "2024-12-01T00:00:00Z" }
响应: { "total_amount": 1500000.00, "by_warehouse": { "WH01": 1500000.00 } }

POST /api/v1/calc/transfer_net_benefit
请求体: { "tenant_id": "T001", "from_wh": "WH01", "to_wh": "WH02", "sku": "SKU1001", "qty": 100, "transport_cost": 500 }
响应: { "net_benefit": 3200.00, "payback_days": 15.2, "side_effect_risk": "LOW" }

POST /api/v1/calc/fefo_compliance
请求体: { "tenant_id": "T001", "warehouse_id": "WH01", "sku": "SKU1001" }
响应: { "violations": [...], "earliest_expiry": "2024-12-25", "days_to_clear": 30 }
```

**性能目标**：单次计算 P95 \< **300ms**。部署 3 实例，支持 HPA 2\-6。

## 模块 E：知识库与 Knowledge Pipeline

| Dify 的可视化 RAG ETL 流水线，支持节点化编排与可观测性。 |
| -------------------------------------------------------- |

**数据源**：本体属性定义表、业务规则文档、行业 SOP、历史 ReasonCard、ERP/WMS 数据字典。**Pipeline 节点编排**：

21. **Extract**：从 ERP/WMS 元数据库、规则库、Confluence/飞书拉取。
22. **Parse**：使用 Unstructured/LlamaParse 处理 PDF/Word，专用解析器处理 Excel。
23. **Enrich**：LLM 节点抽取实体（SKU/仓/品类）并生成摘要。
24. **Chunk**：按文档类型选择 General / Parent\-Child / Q\&A 分块策略。
25. **Embed**：使用 bge\-large\-zh\-v1\.5 或 text\-embedding\-3\-large 生成向量。
26. **Load**：写入 Qdrant 向量库，元数据写入 PostgreSQL。

## 模块 F：触发与执行

- **触发器**：定时触发（每天08:00）、事件触发（ERP库存超阈值）、手动触发（经营会对话）。
- **审批（Human\-in\-the\-Loop）**：Dify Workflow 在生成 `ActionRecommendation` 后挂起 **Human Input 节点**，审批包包含负责人、动作对象、金额、风险、预期收益。支持飞书/企微审批集成。
- **执行回写**：通过独立的 **write\-adapter** 调用 ERP/WMS/计划系统 API，执行减采、调拨、参数调整等动作，并记录 `ActionExecutionLog`。Method Provider 不参与任何写入操作。

# 五级分辨率（L1\-L5）与Dify工作流映射

| 级别         | 回答的问题                       | 主体 Agent           | 数据范围           | Dify Workflow 阶段                |
| ------------ | -------------------------------- | -------------------- | ------------------ | --------------------------------- |
| **L1** | 企业整体是否健康？值不值得处理？ | 库存通\+ 远见者      | 全公司聚合         | 第一段，并行调用2个Agent          |
| **L2** | 哪个仓不健康？结构如何？         | 库存通               | 仓级聚合           | 第二段，下钻到仓                  |
| **L3** | 哪个 SKU×仓 有问题？            | 库存通\+ 远见者      | SKU×WH 明细       | 第三段                            |
| **L4** | 怎么组合动作最优？               | 采购通\+ 补给通      | SKU×WH\+ 候选动作 | 第四段，并行2个Agent              |
| **L5** | 具体批次能否执行？               | 补给通（兼FEFO校验） | SKU×WH×批次      | 第五段，Method Provider硬约束校验 |

**跳转与反馈机制**：支持从 L1 到 L5 任意层级下钻，或从下层反向上跳。**L5 批次校验失败时，通过 Workflow 的反馈循环节点反向修正 L4 的动作方案**，确保方案的执行可行性。

# 技术选型、性能容量与安全合规

## 技术选型评估

| 组件               | 选型决策                | 核心理由                                                                                                                  | 备选方案                                     |
| ------------------ | ----------------------- | ------------------------------------------------------------------------------------------------------------------------- | -------------------------------------------- |
| **核心平台** | **Dify 1\.9\+**   | 用户指定；具备 Queue\-based Graph Engine、Knowledge Pipeline、Agent节点、Human Input 等必需能力；社区活跃，Helm部署成熟。 | 自研 Multi\-Agent 框架（成本高，不符合约束） |
| **向量库**   | **Qdrant**        | 性能优异，部署复杂度低，HA支持成熟，与 Dify 有官方插件集成。                                                              | Weaviate, Milvus                             |
| **关系存储** | **PostgreSQL**    | 强关系与边属性支持，jsonb 存储灵活，与 Dify 元数据库可共用 namespace。                                                    | MySQL, Oracle                                |
| **LLM 路由** | **豆包 为主**     | 推理与解释能力强。Claude Sonnet 4 为长上下文备选，Qwen2\.5\-72B 为私有化兜底。                                            | 单一模型                                     |
| **消息总线** | **Redis Streams** | 轻量，与 Dify Worker 解耦成本低，满足 MVP0\.1 并发需求。                                                                  | Kafka（后续扩展）                            |

## 性能目标与容量估算

- **智能体单次调用**：P95 \< **8s**。
- **端到端“对话→方案”**：P95 \< **30s**。
- **Method Provider 计算**：P95 \< **300ms**。

| 资源            | 实例数量\(HPA范围\) | 单实例配置     | 总资源估算      | 备注              |
| --------------- | ------------------- | -------------- | --------------- | ----------------- |
| Dify API        | 3\-10               | 4C8G           | 12C24G\~ 40C80G | 处理前端请求      |
| Dify Worker     | 3\-8                | 4C8G           | 12C24G\~ 32C64G | 执行工作流与Agent |
| neograph\(主\)  | 1                   | 8C32G 500G SSD | 8C32G           | 主数据\+本体      |
| Redis           | 3节点               | 4C8G           | 12C24G          | 会话/消息         |
| Qdrant          | 3节点               | 4C16G          | 12C48G          | 向量检索          |
| Method Provider | 2\-6                | 4C8G           | 8C16G\~ 24C48G  | 计算微服务        |

## 安全与合规设计

- **身份与权限**：通过 **OIDC/SAML** 接入企业 AD；利用 Dify **RBAC**（Owner/Admin/Editor/Normal）及工作空间、知识库 ACL 实现细粒度隔离。
- **数据安全**：全链路 TLS 1\.3；敏感字段 AES\-256 加密存储；发往 LLM 的数据由前置工具脱敏。
- **接口防护**：JWT 动态令牌、IP 白名单、限流（令牌桶）、防重放（Nonce \+ Timestamp）。
- **审计**：Dify 内置操作日志 \+ 关键业务事件（如 RiskEvent 状态变更）写入独立审计库，保留 ≥ 365 天。
- **合规**：支持等保三级要求；**数据不出客户内网**；LLM 调用优先使用国内合规模型，私有化部署兜底。

# 实施计划、风险与运维

## 分阶段实施计划

## 风险清单与降级方案

| 风险                     | 概率 | 影响 | 降级方案                                                                         | 监控指标             |
| ------------------------ | ---- | ---- | -------------------------------------------------------------------------------- | -------------------- |
| LLM 幻觉导致错误方案     | 高   | 严重 | 硬约束（Method Provider）卡死；Human Input 强制审批；ReasonCard 强制展示证据链。 | 方案采纳率/拒绝率    |
| Dify 升级导致 API 不兼容 | 中   | 中   | 版本锁\+ 灰度升级 \+ 镜像签名；升级前充分回归测试。                              | 升级前回归测试通过率 |
| ERP/WMS 接口超时         | 高   | 中   | 熔断机制；返回最近数据快照并标记“数据陈旧”。                                   | 接口延迟/错误率      |
| Method Provider 计算错误 | 中   | 严重 | 单元测试覆盖率 ≥ 90%；关键公式采用双实现对照。                                  | 计算对账差异告警     |
| 知识库数据陈旧           | 中   | 中   | Knowledge Pipeline 定时重建\+ 版本管理。                                         | 知识库最后更新时间   |
| 多租户数据串扰           | 低   | 严重 | `tenant_id` 强制传递 \+ SQL 拦截器 \+ 定期合规扫描。                           | 跨租户查询日志告警   |

## 监控与运维

- **核心监控指标**：智能体调用次数/P95延迟/错误率、知识库检索命中率、方案采纳率、Method Provider 计算延迟。
- **链路追踪**：集成 Dify GraphEngineLayer 日志与 **OpenTelemetry**，实现全链路追踪。
- **告警策略**：

  - P95 \> 30s 持续 5分钟 → **P2告警**
  - 错误率 \> 5% → **P1告警**
  - 知识库更新失败 → **P1告警**
  - 检测到跨租户异常查询 → **P0告警**
- **关键 Runbook**：Dify 版本升级手册、Method Provider 计算公式变更流程、客户现场应急响应手册。

# 业务概念与技术实现对应表

| 业务概念（来自业务文档）                 | 技术实现（本方案）                                                           |
| ---------------------------------------- | ---------------------------------------------------------------------------- |
| 10 个智能体                              | 6 个 MVP 智能体（Dify Agent 节点），剩余4个为扩展位                          |
| 90 个 Skills                             | 30 个 MVP 核心 Skill（Dify Workflow\+ Prompt 模板）                          |
| 本体（Object/Property/Link）             | PostgreSQL`aquilair_object` \+ `object_link` 表，`payload` \(JSONB\)   |
| Context Pack（背景包）                   | Knowledge Retrieval（知识索引） 节点\+ Method Provider HTTP（方法） 调用组装 |
| RiskEvent（风险事件）                    | `risk_event` 表 \+ Dify Workflow 节点                                      |
| ActionRecommendation（行动建议）`<br>` | `action_recommendation` 表 \+ 沙箱分支 \(`branch_id`\)                   |
| ReasonCard（原因卡）                     | LLM 节点生成\+ `risk_event.reason_card` 字段存储快照                       |
| ActionExecutionLog（操作执行日志）       | `action_execution_log` 表 \+ 知行者 Agent 写入                             |
| 沙箱分支（零拷贝隔离）`<br>`           | `aquilair_object.is_branch` 与 `branch_id` 字段                          |
| 五级分辨率（L1\-L5）                     | 5个 Dify Workflow 阶段\+ 反馈循环节点                                        |
| 6 类 Action（减采/调拨等）               | 6个 Method Provider 写适配器（HTTP工具）                                     |
| 多智能体并发推理                         | Dify Queue\-based Graph Engine 并行分支                                      |
| 星航者收敛                               | Workflow 串行节点\+ 共享内存（上下文传递）                                   |
| 经营会现场对话                           | Dify Chatflow\+ Human Input 节点                                             |

# 附录：术语表

| 术语                                 | 说明                                                                                     |
| ------------------------------------ | ---------------------------------------------------------------------------------------- |
| **Dify**                       | 开源 LLM 应用开发平台，1\.9\+ 版本引入 Knowledge Pipeline 与 Queue\-based Graph Engine。 |
| **Knowledge Pipeline**`<br>` | Dify 的可视化 RAG ETL 流水线，支持节点化编排与可观测性。                                 |
| **Queue\-based Graph Engine**  | Dify 的工作流执行引擎，提供统一任务队列和 WorkerPool 自动扩缩。                          |
| **Agent 节点**                 | Dify 工作流中支持 ReAct 或 Function Calling 策略的自主推理节点。                         |
| **Human Input 节点**           | Dify 工作流中可暂停流程、等待人工审批或输入的节点。                                      |
| **Method Provider**            | 本方案中承载所有确定性业务公式计算的独立 Python 微服务。                                 |
| **本体 \(Ontology\)**          | 业务对象的结构化定义，包含 Object（对象）、Property（属性）、Link（关系）。              |
| **Context Pack**               | 智能体推理前组装的共享上下文，包含任务、范围、风险、候选动作、硬约束等信息。             |
| **ReasonCard**                 | 对风险事件进行可解释性归因的结构化输出卡片，包含证据链、根因、推荐动作。                 |
| **沙箱分支**                   | 通过数据库`branch_id` 实现的零拷贝数据隔离机制，用于方案模拟，不污染生产主线。         |
| **五级分辨率 \(L1\-L5\)**      | 从企业全局、仓级、SKU×仓、动作组合到批次执行的五种诊断分析颗粒度。                      |
