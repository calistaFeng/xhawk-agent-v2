# xHawk 全流程执行追踪与可视化设计

日期：2026-07-13

## 1. 背景与目标

xHawk 当前已经具备 Dify Workflow 编排、星航者规划与聚合、专业 Agent 调用、FastAPI 业务服务、受控语义查询和 NebulaGraph 只读查询能力。部分接口已经返回 `semantic_plan`、`generated_queries`、图查询结果和 `context_pack`，但这些信息分散在 Dify 运行日志、FastAPI 响应和服务日志中，无法按一次业务请求完整串联。

本设计增加面向开发和测试人员的全流程执行追踪能力，使一次运行结束后可以回放：

- 意图识别结果和参数抽取结果；
- 星航者任务规划、Agent 路由和规划校验结果；
- 专业 Agent 的结构化输入、输出、证据和证据缺口；
- 本体语义计划、审计后的 nGQL、图谱查询结果摘要；
- 工具、规则和计算方法的调用参数、结果、耗时和错误；
- 聚合结果、最终回答和从结论到证据的引用关系。

采用“完整运行追踪台 + 最终回答过程摘要”的双入口：追踪台保存开发调试所需的完整脱敏信息，最终回答只展示过程摘要和详情链接。

## 2. 已确认决策

| 决策项 | 结论 |
| --- | --- |
| 主要使用者 | 第一版面向开发和测试人员。 |
| 查看时机 | 运行完成后回放，不做实时 SSE/WebSocket 推送。 |
| 实现路线 | xHawk 自有结构化 Trace；事件模型预留 OpenTelemetry 兼容字段。 |
| 系统关联 | 使用同一个 `trace_id` 串联 Dify、FastAPI 和 NebulaGraph 查询。 |
| 数据存储 | PostgreSQL 独立 `telemetry` schema；不改变 NebulaGraph 在线业务事实主链路。 |
| 页面技术 | FastAPI 直接托管轻量管理页和 REST API，不新增 React/Vite 工程。 |
| 默认保留期 | 30 天，可通过环境变量配置。 |
| 业务影响 | Trace 写入失败不得阻断意图识别、Agent、工具或最终回答。 |
| 推理边界 | 记录结构化结果、决策依据和证据，不采集或展示模型隐藏思维链。 |

## 3. 范围

### 3.1 第一版包含

1. Trace 运行和阶段事件的统一数据模型。
2. Trace 创建、事件写入、完成、列表、详情和导出 API。
3. Dify 关键里程碑事件写入和 `trace_id` 透传。
4. FastAPI 中间件、Service 和 Repository 的结构化埋点。
5. nGQL 审计语句、查询耗时、行数和结果预览。
6. 开发追踪台的运行列表与单次运行三栏回放页。
7. Dify 最终回答中的过程摘要和追踪详情链接。
8. 强制脱敏、结果截断、状态归并、保留期清理和失败隔离。

### 3.2 第一版不包含

- 不做运行中的实时进度推送。
- 不记录模型隐藏思维链或内部 token 级推理过程。
- 不提供自由 SQL/nGQL 执行入口。
- 不让 Trace 数据参与诊断、计算、规则判定或业务事实查询。
- 不引入 Langfuse、Jaeger、Phoenix 等外部可观测平台作为主存储或主界面。
- 不新增独立前端工程和 Node.js 生产构建链。
- 不把追踪台作为业务人员的正式操作后台。

## 4. 总体架构

```text
Dify Workflow
  Start 创建 trace_id
  -> 意图识别/规划/校验/Agent/聚合里程碑事件
  -> OpenAPI Tool 请求携带 X-Trace-ID
                  |
                  v
xHawk FastAPI Trace Context
  Middleware -> Service -> Method Provider -> Repository
                  |
                  +-> 语义计划、规则、计算、工具事件
                  +-> 审计 nGQL、图查询和结果摘要事件
                  |
                  v
Trace Collector / Redactor
  -> PostgreSQL telemetry.trace_runs
  -> PostgreSQL telemetry.trace_events
                  |
                  +-> /internal/traces 运行追踪台
                  +-> Dify 最终回答过程摘要与详情链接
```

### 4.1 边界原则

- Dify 记录编排层事实：分类结果、规划结果、路由、校验、Agent 输出和聚合结果。
- FastAPI 记录业务执行事实：语义计划、工具调用、规则、计算、nGQL、图结果和错误。
- Trace Collector 负责标准化、幂等、排序、脱敏、截断、状态归并和持久化。
- Trace Store 属于运行遥测数据，不属于供应链在线事实数据。在线诊断仍只读 NebulaGraph。

## 5. Trace 标识和上下文传播

### 5.1 标识生成

Dify Start 后增加 Code 节点生成不可预测的 ULID 或 UUID，写入本轮 Workflow 变量 `trace_id`。如果 FastAPI 收到未携带 Trace ID 的独立开发请求，中间件可以生成新的 Trace ID，并通过响应头 `X-Trace-ID` 返回。

### 5.2 传播规则

- Dify 调用所有 xHawk OpenAPI Tool 时携带请求头 `X-Trace-ID`。
- Trace 写入 API 的请求体同时包含 `trace_id`，服务端校验请求头与请求体一致。
- FastAPI 使用 request-scoped context 保存 `trace_id`、当前 `event_id` 和调用来源。
- Service 与 Repository 通过 Trace Recorder 接口发事件，不直接访问数据库会话。
- 每个 Dify 里程碑提供稳定的 `client_event_id`，数据库使用 `(trace_id, client_event_id)` 唯一约束实现重试幂等。

## 6. 数据模型

### 6.1 TraceRun

`telemetry.trace_runs` 保存一次完整运行的索引和摘要。

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `trace_id` | string / PK | 全链路标识。 |
| `dify_workflow_run_id` | string，可空 | Dify 运行标识。 |
| `tenant_id` | string | 租户范围。 |
| `user_query` | text | 脱敏后的原始问题。 |
| `status` | enum | `RUNNING/COMPLETED/PARTIAL/FAILED/TRACE_INCOMPLETE`。 |
| `intent` | string，可空 | 归一化意图。 |
| `summary` | JSONB | Agent、工具、关键证据、证据缺口等摘要。 |
| `started_at` | timestamp | 运行开始时间。 |
| `completed_at` | timestamp，可空 | 运行完成时间。 |
| `duration_ms` | integer，可空 | 总耗时。 |
| `event_count` | integer | 已保存事件数。 |
| `has_truncated_payload` | boolean | 是否存在截断事件。 |
| `created_at/updated_at` | timestamp | 审计时间。 |

### 6.2 TraceEvent

`telemetry.trace_events` 保存可排序、可关联的阶段事件。

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `event_id` | string / PK | 服务端事件标识。 |
| `trace_id` | string / FK | 所属运行。 |
| `client_event_id` | string | 来源侧稳定幂等键。 |
| `parent_event_id` | string，可空 | 父阶段或调用方事件。 |
| `sequence` | integer | 同一运行内的服务端顺序号。 |
| `source` | enum | `dify/fastapi/agent/tool/nebula/system`。 |
| `stage` | enum | `request/intent/plan/validate/agent/semantic/graph_query/tool/rule/method/aggregate/answer`。 |
| `event_type` | string | 具体事件，如 `PLAN_CREATED`、`NQL_EXECUTED`。 |
| `name` | string | 节点、Agent、工具、规则、模板或方法名称。 |
| `status` | enum | `started/success/warning/error/skipped`。 |
| `input` | JSONB | 脱敏和截断后的输入。 |
| `output` | JSONB | 脱敏和截断后的输出。 |
| `evidence_refs` | JSONB | SKU、仓库、规则、快照等证据引用。 |
| `error` | JSONB，可空 | 错误类型、消息、可展示堆栈和重试信息。 |
| `occurred_at` | timestamp | 来源事件时间。 |
| `duration_ms` | integer，可空 | 阶段耗时。 |
| `is_truncated` | boolean | 输入或输出是否被截断。 |
| `attributes` | JSONB | OpenTelemetry 兼容标签和扩展字段。 |

### 6.3 事件内容原则

允许记录：

- 分类标签、置信度、参数抽取结果；
- `PlanningOutput`、校验错误、Agent Registry 路由依据；
- Agent 结构化输入输出、`missing_evidence`、handoff；
- 语义意图、实体/指标匹配、允许的查询模板；
- 通过 `NqlAuditGuard` 的实际 nGQL、耗时、行数和结果预览；
- 工具名、脱敏参数、响应摘要、HTTP 状态和重试；
- 命中规则、Method Provider 名称、计算输入和输出；
- 最终聚合结果及其证据引用。

禁止记录：

- 模型隐藏思维链；
- 密钥、Token、密码、Cookie、Authorization、连接串；
- 未经脱敏的个人信息或客户明确禁止落库的业务字段；
- 任意自由 SQL/nGQL 输入；
- 超过配置上限的完整大结果集。

## 7. API 设计

Trace API 位于独立端点模块，业务逻辑位于 Service，数据访问位于 telemetry Repository。

| 方法与路径 | 用途 |
| --- | --- |
| `POST /api/v1/traces/runs` | 创建或幂等获取 TraceRun。 |
| `POST /api/v1/traces/{trace_id}/events` | 写入单条或小批量 TraceEvent。 |
| `POST /api/v1/traces/{trace_id}/complete` | 完成运行并生成状态与摘要。 |
| `GET /api/v1/traces` | 按时间、状态、意图、Agent、工具或关键字查询运行。 |
| `GET /api/v1/traces/{trace_id}` | 获取运行摘要。 |
| `GET /api/v1/traces/{trace_id}/events` | 获取排序后的完整事件。 |
| `GET /api/v1/traces/{trace_id}/export` | 导出脱敏后的运行 JSON。 |

写入接口使用独立 `X-Trace-Token`，Token 只从环境变量读取且永不写入 Trace。读取接口和 `/internal/traces` 第一版仅在显式启用 Trace UI 时注册；非 loopback 部署必须配置读取鉴权。

建议配置：

```text
TRACE_ENABLED=false
TRACE_DATABASE_URL=
TRACE_WRITE_TOKEN=
TRACE_READ_TOKEN=
TRACE_RETENTION_DAYS=30
TRACE_MAX_PAYLOAD_BYTES=262144
TRACE_PREVIEW_ROWS=100
TRACE_UI_ENABLED=false
```

## 8. Dify 埋点

在 Starship Workflow 中增加以下关键里程碑，不为每个 Variable Assigner 产生噪声事件：

1. Start 后创建 TraceRun。
2. Question Classifier 后记录 `INTENT_RECOGNIZED`。
3. Planning LLM 后记录 `PLAN_CREATED`。
4. `validate_skill_output(goal_decomposition)` 后记录 `PLAN_VALIDATED`。
5. Agent 路由后记录 `AGENT_ROUTED`。
6. 专业 Agent 返回后记录 `AGENT_COMPLETED` 或 `AGENT_FAILED`。
7. Aggregator 后记录 `AGGREGATION_COMPLETED`。
8. 聚合校验后记录 `AGGREGATION_VALIDATED`。
9. Answer 前调用 complete API，记录最终状态、摘要和回答引用。

每个记录节点配置失败继续策略。业务 Tool 请求统一透传 `X-Trace-ID`，避免 Dify 和 FastAPI 形成两条无法关联的轨迹。

Knowledge Retrieval 只记录数据集、文档 ID、标题、分数和有限摘录，不复制整份知识文档；知识上下文仍只用于解释，不覆盖工具事实。

## 9. FastAPI 埋点

### 9.1 通用层

- Middleware：读取或创建 Trace ID，记录请求路径、状态码和总耗时。
- Trace Recorder：提供 `record_event()` 和阶段上下文管理器；业务模块不感知持久化细节。
- Redactor：事件进入队列或 Repository 前完成递归字段脱敏和大小限制。
- Collector：执行幂等写入、顺序分配、运行状态更新和非阻断错误处理。

### 9.2 业务采集点

- 星航者 Skill Validator：规划/聚合校验结果、越权 Agent 或工具错误。
- 库存通统一入口：任务类型、内部计划、执行技能、证据和缺口。
- `SemanticQueryService`：语义计划、实体与指标匹配、Context Pack 摘要。
- `GraphReasoningService`：查询模板选择和图推理上下文摘要。
- `NqlAuditGuard`：审计通过或拒绝及拒绝原因。
- `NebulaGraphQueryRepository.execute_audited`：实际执行语句、耗时、行数、预览和错误。
- Method Provider 与 Rule Resolver：方法名、规则 ID、规则层级、输入和结果。
- Dify-facing Tool endpoints：工具请求、响应模型、HTTP 状态和耗时。

## 10. 运行追踪台

### 10.1 运行列表

列表支持按以下条件过滤：

- 时间范围、运行状态；
- Trace ID、Dify run ID；
- 用户问题关键字、识别意图；
- Agent、工具和事件来源；
- 是否包含错误、证据缺口或截断结果。

列表显示开始时间、问题摘要、状态、意图、Agent、工具数、总耗时、事件数和错误阶段。

### 10.2 单次运行详情

采用三栏布局：

- 左栏：阶段时间线，展示状态、来源和耗时；默认定位首个错误或告警。
- 中栏：当前事件的概览、输入、输出、证据、错误和原始脱敏 JSON。图查询事件额外展示 nGQL、审计结果、行数和表格预览。
- 右栏：整次运行摘要，展示意图、规划、Agent、工具、关键证据、证据缺口、快照和关联标识。

支持复制 Trace ID、复制 nGQL 和导出脱敏 JSON。第一版不支持在追踪台重放工具、修改参数或执行 nGQL，避免调试界面成为旁路执行入口。

## 11. 最终回答过程摘要

Dify Answer 使用 Markdown 过程摘要，不依赖自定义前端卡片。摘要包含：

- 识别意图；
- 运行状态；
- 参与 Agent；
- 调用的业务工具和图谱语义查询；
- 关键证据与证据缺口；
- Trace ID、总耗时和“查看运行详情”链接。

摘要不得包含完整 Prompt、nGQL、原始 JSON、错误堆栈或大结果集。业务结论仍以 Tool 和图谱事实为准。

## 12. 状态与异常处理

| 状态 | 判定 |
| --- | --- |
| `COMPLETED` | 必需阶段全部成功，最终回答和证据链完整。 |
| `PARTIAL` | 有可用结论，但存在 Agent/工具降级、非关键失败或明确证据缺口。 |
| `FAILED` | 关键阶段失败，未生成可信业务结论。 |
| `TRACE_INCOMPLETE` | 业务流程可能成功，但部分 Trace 事件缺失、写入失败或无完成标记。 |

异常规则：

- Trace 写入异常只写本地结构化日志，不抛回业务调用方。
- 工具或图查询失败保存脱敏参数摘要、错误类型、消息和受控堆栈。
- 大列表只保存总行数、前 `TRACE_PREVIEW_ROWS` 行和截断标记。
- 超过运行超时仍无完成事件时，清理任务按现有关键事件判定 `FAILED` 或 `TRACE_INCOMPLETE`。
- 已成功的历史事件不因后续失败而覆盖或删除。

## 13. 数据保留与安全

- 默认保留 30 天；清理 Service 和 `scripts/cleanup_traces.py` 支持手动、计划任务或部署平台定时调用。
- 脱敏发生在持久化前，数据库中不保留未脱敏副本。
- 字段名和内容模式双重检测敏感数据；默认覆盖 authorization、token、secret、password、cookie、dsn、connection string。
- Trace 写入和读取 Token 使用不同环境变量。
- UI 默认关闭；启用时记录读取审计日志。
- JSON 导出遵循与页面相同的脱敏和截断规则。

## 14. 实施分期

### Phase 1：Trace 核心与 FastAPI 埋点

1. 新增 Trace schema、Repository、Service、API 和配置。
2. 新增 Trace Context、Recorder、Redactor 和状态归并。
3. 覆盖语义计划、nGQL、库存通、规则、计算和工具错误。
4. 提供 Trace 查询 API 和脱敏 JSON 导出。

Phase 1 完成后，即使尚未修改 Dify，也能通过直接调用 FastAPI 验证后端内部链路。

### Phase 2：Dify 链路和最终摘要

1. Start 创建 TraceRun 和 `trace_id`。
2. 增加关键里程碑记录节点与失败继续策略。
3. 所有 OpenAPI Tool 透传 `X-Trace-ID`。
4. Answer 前完成 Trace 并组装过程摘要和详情链接。
5. 更新 DSL 静态测试、Dify-facing contract 和相关文档。

### Phase 3：追踪台

1. FastAPI 托管运行列表和单次运行详情页。
2. 实现筛选、三栏回放、nGQL/结果预览和 JSON 导出。
3. 覆盖完整、部分、失败、轨迹不完整和截断状态。
4. 使用浏览器测试桌面布局；第一版不承诺移动端开发调试体验。

## 15. 测试策略

### 15.1 单元测试

- TraceRun/TraceEvent schema 校验和枚举约束；
- 事件幂等、顺序号和父子关系；
- 状态归并与超时运行判定；
- 递归脱敏、内容模式脱敏、大小限制和结果截断；
- 30 天保留期清理；
- Trace Recorder 失败不影响业务返回。

### 15.2 契约测试

- Trace 创建、事件、完成、列表、详情和导出 API；
- `X-Trace-ID` 请求和响应透传；
- 写入/读取鉴权及错误响应；
- 空数组使用 `[]`，可空对象不返回错误类型；
- `openapi-tools.yaml`、Dify-facing contract 和 API 响应同步。

### 15.3 集成测试

- 自然语言问题生成语义计划、审计 nGQL、图结果、Agent 证据和最终摘要；
- 同一个 Trace ID 可关联 Dify 模拟事件和 FastAPI 内部事件；
- NebulaGraph 查询失败时仍可查看失败前事件和受控错误；
- Trace Store 不可用时业务接口仍按原契约返回。

### 15.4 Dify DSL 静态测试

- Start 生成并保存 Trace ID；
- 关键里程碑记录节点存在且使用稳定 `client_event_id`；
- 记录节点失败策略不会阻断业务；
- Tool 请求透传 Trace ID；
- Answer 前存在 complete 调用和过程摘要；
- Knowledge Retrieval 仍然只解释，不覆盖工具事实。

### 15.5 UI 测试

- 运行列表过滤和空状态；
- 三栏布局和首个错误自动定位；
- nGQL、结果表格、证据和原始 JSON 展示；
- `COMPLETED/PARTIAL/FAILED/TRACE_INCOMPLETE` 状态；
- 超大结果截断和导出；
- 长问题、长工具名和错误消息不溢出容器。

## 16. 验收标准

1. 任取一次完整 Dify 运行，可用一个 Trace ID 查询到 Dify 和 FastAPI 的全部关键里程碑。
2. 追踪台能够显示意图、规划、路由、Agent、工具、nGQL、图结果、规则/计算、证据和最终回答。
3. 图谱查询展示的是通过审计并实际执行的 nGQL，不是模型猜测或未执行草稿。
4. Trace 中的工具事实与最终回答引用一致，知识库内容不会覆盖工具事实。
5. 任一关键阶段失败时，开发人员可以定位失败阶段、输入摘要、错误和此前成功事件。
6. Trace Store 不可用时，现有业务接口和 Dify 回答链路仍可继续运行。
7. 密钥、Token、密码、Cookie 和连接串不会出现在数据库、页面或 JSON 导出中。
8. 大结果按照配置截断，并明确显示总数、预览数和截断状态。
9. 默认保留 30 天，清理任务不会删除保留期内运行。
10. 第一版不包含实时推送、自由查询或追踪台内重放执行功能。

## 17. 预期代码边界

建议按现有分层新增或修改：

| 层级 | 预期位置 | 职责 |
| --- | --- | --- |
| Schema | `app/schemas/tracing.py` | Trace 请求、响应和内部事件模型。 |
| API | `app/api/v1/endpoints/traces.py` | HTTP 适配、鉴权和查询参数。 |
| Service | `app/services/tracing.py` | Collector、状态归并、摘要、脱敏和清理。 |
| Repository | `app/repository/tracing.py` | PostgreSQL `telemetry` schema 数据访问。 |
| Core | `app/core/tracing.py` | Trace Context、Recorder 和配置装配。 |
| UI | `app/static/traces/` | FastAPI 托管的追踪台 HTML/CSS/JS。 |
| Dify | `dify/templates/_xHawk Starship Workflow MVP.yml` | Trace ID、里程碑、透传和摘要。 |
| Tests | `tests/test_tracing_*.py`、现有 DSL/contract 测试 | 单元、契约、集成和静态校验。 |
| Docs | `docs/`、`openapi-tools.yaml`、`Development traces/` | 使用说明、契约和完成阶段留痕。 |

该边界不把 Trace 逻辑写进诊断计算本身，也不把 PostgreSQL 恢复为在线供应链事实源。
