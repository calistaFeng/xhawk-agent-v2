# 星航者四 Agent 完整 DAG 编排设计

日期：2026-07-14

状态：已完成方案讨论，等待书面规格评审

## 1. 背景

当前 Dify 画布已经验证库存通 Agent 可以通过 `inventory_analyze` 查询图谱事实并直接回答，但正式画布仍存在以下问题：

- 库存通、远见者、采购通、补给通没有按 TaskPlan 动态选择和调度；
- 补给通曾串接在采购通后面，错误地把业务 Agent 固定成串行关系；
- 临时测试线绕过 Trace Finalizer 后，追踪台无法在运行级记录用户问题；
- 用户新导出的 `dify/templates/xHawk Starship + Inventory Agent Registry Enterprise.yml` 含临时直接回答节点，尚不是正式闭环；
- 测试和文档仍指向旧的下划线模板，存在活动模板漂移。

四个专业 Agent 在组织关系上是同级能力单元。星航者负责选择 Agent、定义子任务和声明依赖；没有依赖的已选 Agent 应并行执行，只有 `depends_on` 明确声明的关系才形成串行约束。

## 2. 目标

本设计实现以下目标：

1. 星航者根据 `TaskPlan.subtasks` 只选择与当前问题相关的 Agent。
2. 支持库存通、远见者、采购通、补给通之间任意无环依赖关系。
3. 同一拓扑层级的 Ready Agent 在 Dify 中并行执行。
4. 每个 Agent 在自己的工具白名单内自主感知、规划和调用一个或多个工具。
5. 单个 Agent 失败时，独立分支继续执行，依赖该 Agent 的任务安全阻断。
6. 用户问题在规划开始前写入 Trace，避免 Finalizer 未执行时显示“未记录用户问题”。
7. 正式 DSL、OpenAPI、测试、文档和开发留痕保持一致。

## 3. 非目标

- 本阶段不把多 Agent 调度迁移到 FastAPI 后端。
- 本阶段不把知行者纳入四 Agent DAG；知行者仍属于动作确认与提交阶段。
- 本阶段不允许同一个专业 Agent 在同一轮 TaskPlan 中拥有多个顶层子任务。
- 本阶段不允许专业 Agent 调用 Registry 白名单外工具。
- 本阶段不修改库存计算、诊断规则或事实数据源。

## 4. 核心概念与边界

### 4.1 星航者子任务

`TaskPlan.subtasks[]` 中的一个 `Subtask` 是星航者分派给一个专业 Agent 的顶层调度单元，包含：

- `task_id`
- `assigned_agent`
- `objective`
- `required_tools`
- `routing_reason`
- `depends_on`
- `expected_output`

当前阶段每个专业 Agent 最多对应一个 Subtask，因此一次运行最多包含四个顶层子任务。

### 4.2 Agent 内部工具规划

顶层 Subtask 不等于一次工具调用。专业 Agent 收到 Subtask 后，可以在自己的 `tool_whitelist` 内：

- 根据目标和上游结果制定域内执行计划；
- 调用零个、一个或多个工具；
- 根据工具观察结果决定下一次调用；
- 重复调用同一工具；
- 汇总为一个稳定的 Agent 结果。

`required_tools` 是星航者对任务所需能力的规划提示，不规定调用顺序，也不是排他的运行时白名单。Registry 的 `tool_whitelist` 才是硬权限边界。Agent 实际调用的工具必须写入 `tools_used` 供追踪和审计；需要白名单外能力时返回 `handoff_requests` 或 `missing_evidence`，不得越权调用。

### 4.3 两层规划职责

```text
星航者规划：选择 Agent、定义目标、声明 Agent 间依赖
    ↓
专业 Agent 规划：在域内选择工具、决定顺序、根据观察继续执行
```

星航者不微观编排专业 Agent 内部的每次工具调用；专业 Agent 也不得改变顶层 DAG 或代替其他 Agent 执行业务职责。

## 5. 方案选择

### 5.1 采用方案

采用“Dify 顺序 Iteration 遍历拓扑波次 + 波次内四路静态 Agent 分支”。

本机 Dify 支持 Loop、Iteration 和并行分支，但不支持在 Loop/Iteration 中继续嵌套 Loop/Iteration。DAG Compiler 先完成拓扑排序并输出 `execution_waves`；外层使用顺序 Iteration 逐波执行，在每个波次内固定放置四个条件分支。每轮由当前 wave 决定 Gate，被选中的 Agent 分支同时放行。该结构不需要在运行中重新计算拓扑，失败传播仍由波次汇合节点根据上游状态处理。

### 5.2 未采用方案

1. 静态展开所有依赖组合：会复制大量 Agent、条件和汇总节点，维护成本过高。
2. FastAPI DAG 调度器：实现和测试更直接，但会破坏“Dify 负责编排、FastAPI 提供校验和业务工具”的既有边界，并降低 Dify 运行追踪的可见性。

## 6. 总体架构

```text
User Input
  -> Parameter Extractor
  -> Context Pack Builder
  -> Trace Initializer
  -> Knowledge Retrieval
  -> Starship Planning LLM
  -> Validate Task Plan
  -> DAG Compiler
  -> DAG Wave Iteration (sequential, max 4 waves)
       -> Current Wave Router
       -> Inventory Gate     -> Inventory Agent       --+
       -> Forecast Gate      -> Forecast Agent          | parallel in one wave
       -> Procurement Gate   -> Procurement Agent       |
       -> Replenishment Gate -> Replenishment Agent   --+
       -> Wave Join / Failure Propagation
  -> Specialist Result Pack
  -> Starship Aggregator LLM
  -> Validate Aggregation
  -> Final Answer
  -> Trace Finalizer (parallel with Final Answer)
```

四个 Agent 分支是顶层同级能力。某个 Agent 是否在当前波次执行，只由以下条件决定：

1. 它出现在 TaskPlan 中；
2. 它尚未完成；
3. 它的所有 `depends_on` 已达到 `SUCCESS` 或 `PARTIAL`；
4. 它没有因上游失败而被标记为 `BLOCKED`。

## 7. DAG 编译与调度

### 7.1 DAG Compiler

DAG Compiler 接收 Planning LLM 输出和规划校验结果，生成规范化调度状态。进入 Loop 前必须完成以下校验：

- PlanningOutput 是合法 JSON；
- `task_plan_valid=true`；
- `task_id` 非空且唯一；
- `assigned_agent` 仅限库存通、远见者、采购通、补给通；
- 每个 Agent 最多一个 Subtask；
- `depends_on` 引用的任务存在；
- 不允许自依赖；
- 使用拓扑排序检测循环依赖；
- `required_tools` 全部属于对应 Agent 的 Registry 白名单。

校验通过后初始化：

```json
{
  "tasks": {},
  "pending_task_ids": [],
  "completed_task_ids": [],
  "blocked_task_ids": [],
  "agent_results": {},
  "wave_index": 0,
  "scheduler_status": "RUNNING",
  "scheduler_errors": []
}
```

校验失败时不调用任何专业 Agent。调度状态设为 `INVALID_PLAN`，错误内容进入统一聚合和最终回答，Trace Finalizer 仍然执行。

### 7.2 拓扑波次与 Current Wave Router

DAG Compiler 使用拓扑排序生成 `execution_waves`。每个 wave 只包含依赖位于更早 wave 的任务；无依赖任务位于首个 wave，同一 wave 的任务可以并行。

每轮开始时：

1. 将依赖 `FAILED` 或 `BLOCKED` 任务的下游任务递归标记为 `BLOCKED`；
2. 读取当前 Iteration wave 中的任务；
3. 按 `assigned_agent` 生成四个布尔 Gate 和对应任务信封；
4. 同一 Ready Set 中的 Agent 分支并行执行。

拓扑排序无法覆盖全部任务时，DAG Compiler 在 Iteration 前将状态设为 `DEADLOCK`，不得生成可执行 wave，也不得默认放行全部 Agent。

### 7.3 Iteration 终止

一次运行最多选择四个 Agent，Iteration wave 数不超过选中任务数，且绝不超过四轮。满足任一条件时终止：

- 所有任务进入终态；
- 调度状态为 `INVALID_PLAN`；
- 调度状态为 `DEADLOCK`；
- 达到最大轮数。

Iteration 完成后仍有非终态任务时，状态设为 `DEADLOCK`，并输出明确错误，不静默生成成功结果。

## 8. Agent 输入与输出契约

### 8.1 AgentTaskEnvelope

每个 Ready Agent 接收统一任务信封：

```json
{
  "task_id": "T1",
  "assigned_agent": "库存通",
  "objective": "识别水蜜桃库存风险",
  "required_tools": ["inventory_analyze"],
  "depends_on": [],
  "upstream_results": {},
  "context_pack": {},
  "user_query": "水蜜桃库存高，能不能调拨并处理临期批次？",
  "trace_id": "tr_xxx"
}
```

`upstream_results` 只包含当前任务显式依赖的 Agent 结果，不把无关分支结果注入 Prompt。

### 8.2 AgentTaskResult

所有专业 Agent 结果规范化为：

```json
{
  "task_id": "T1",
  "agent": "库存通",
  "status": "SUCCESS",
  "summary": "...",
  "result": {},
  "evidence": [],
  "missing_evidence": [],
  "handoff_requests": [],
  "next_steps": [],
  "tools_used": ["inventory_analyze"],
  "error": null
}
```

Agent 内部工具原始结果可以保留在受大小限制的 Trace 事件中；跨 Agent 只传递规范化结果，避免 Prompt 被大对象和内部细节污染。

## 9. 状态与失败传播

任务状态机：

```text
PENDING -> RUNNING -> SUCCESS
                   -> PARTIAL
                   -> FAILED
PENDING ---------------------> BLOCKED
```

规则：

- `SUCCESS`：任务完成且没有阻断性证据缺口；满足下游依赖。
- `PARTIAL`：任务完成但存在 `missing_evidence` 或非阻断警告；满足下游依赖，下游同时收到缺口。
- `FAILED`：Agent 节点或必要工具在重试后仍失败；不满足下游依赖。
- `BLOCKED`：至少一个依赖任务为 `FAILED` 或 `BLOCKED`；不得执行 Agent。
- 独立分支不因其他分支失败而中止。
- Agent 或工具节点采用有限重试；最终失败后由 Scheduler 处理，Loop 不重复执行同一任务，避免重复成本和副作用。
- 聚合器必须接收所有终态，包括失败和阻断状态，不得把未执行任务描述为成功。

只要至少一个专业 Agent 返回 `SUCCESS` 或 `PARTIAL`，最终回答可以生成部分结论并列出失败、阻断和证据缺口。没有任何可用结果时，回答明确说明无法形成业务结论。

## 10. Trace 设计

### 10.1 早期初始化

现有后端已经提供 `POST /api/v1/traces/runs`，但 `openapi-tools.yaml` 尚未暴露该操作。正式设计将其以 `initialize_workflow_trace` 暴露给 Dify，并在 Context Pack Builder 后立即调用，写入：

- `trace_id`
- `sys.query`
- `sys.workflow_run_id`
- `tenant_id`

Trace Initializer 使用有限重试和 default-value 错误策略。Trace 写入失败不得阻断业务回答。

### 10.2 Trace ID 传播

Context Pack Builder 只生成一个 `trace_id`。Planning 校验、四个 Agent、Agent 内部工具、聚合校验和 Finalizer 必须使用同一个 ID。Dify Agent 节点的任务信封和工具参数都必须显式携带该 ID，禁止由工具请求中间件生成孤立的新 Trace。

### 10.3 最终归档

Trace Finalizer 与 Final Answer 从统一聚合校验节点并行执行。Finalizer 归档：

- 原始用户问题；
- PlanningOutput 和校验结果；
- DAG 任务、依赖和每轮 Ready Set；
- 每个 Agent 的状态、结果和 `tools_used`；
- 失败、阻断与缺失证据；
- 最终聚合与回答。

为承载上述信息，`WorkflowTraceCompleteRequest` 和 `openapi-tools.yaml` 中对应 Schema 必须新增规范化字段：

- `scheduler_status`
- `scheduler_waves`
- `agent_task_results`
- `blocked_tasks`
- `scheduler_errors`

这些字段使用稳定的 JSON 文本或结构化数组传输，并继续接受旧调用方缺省为空值，避免破坏已有 Finalizer 调用。

即使 Finalizer 未执行，Trace Initializer 已保证追踪台能够展示用户问题和运行标识。

运行追踪验收要求服务以 `TRACE_ENABLED=true` 和 `TRACE_UI_ENABLED=true` 启动。

## 11. 正式模板迁移

用户最新导出的文件作为正式模板来源：

`dify/templates/xHawk Starship + Inventory Agent Registry Enterprise.yml`

实施时：

1. 移除临时 `Agent -> 直接回复 2` 连线和直接回答节点；
2. 增加 Trace Initializer、DAG Compiler、DAG Wave Iteration、四个 Gate 和 Wave Join；
3. 修复库存通导出节点 ID 与模板变量引用不一致；
4. 将远见者、采购通和补给通改为 Loop 内同级条件分支；
5. 保留补给通内部 L4/L5 的自主工具规划，不把 L4/L5 作为顶层 Agent 串行链；
6. 汇总器只读取规范化 AgentTaskResult；
7. 更新测试和文档指向新正式模板；
8. 删除旧活动模板 `dify/templates/_xHawk Starship Inventory Agent Registry Enterprise.yml`，Git 历史作为旧版本留档，避免两个活动模板继续漂移。

## 12. 测试与验收

### 12.1 静态 DSL 契约

- YAML 可以通过 `yaml.safe_load`；
- 所有 Edge 的 source/target 都存在；
- 不存在悬空模板变量引用；
- 正式画布没有临时直接回答节点；
- DAG Wave Iteration 的 wave 数不超过四；
- 四个 Agent Gate 位于同一 Iteration 内；
- Final Answer 与 Trace Finalizer 并行；
- 所有 Agent 和工具引用同一个 Context Pack `trace_id`。

### 12.2 DAG 调度用例

1. 只选库存通：一轮完成，其他 Agent 不执行。
2. 库存通和补给通均无依赖：同一轮并行。
3. 完整链 `库存通 -> 远见者 -> 补给通 -> 采购通`：严格执行四轮。
4. 菱形 DAG：上游完成后两个中间 Agent 并行，最后汇合到下游。
5. 循环依赖：规划阶段拒绝，专业 Agent 调用数为零。
6. 未知依赖、自依赖、重复 Agent：规划阶段拒绝。
7. 单个 Agent 失败：独立分支继续，依赖分支变为 `BLOCKED`。
8. Agent 返回 PARTIAL：下游继续执行并收到 `missing_evidence`。
9. Ready Set 为空但仍有 PENDING：调度状态为 `DEADLOCK`。

### 12.3 Agent 自治用例

- 补给通在一个 Subtask 内可先调用 `diagnose_l4`，再根据观察调用 `diagnose_l5`；
- 远见者、采购通可以在各自 Registry 白名单内调用多个工具；
- Agent 调用白名单外工具时被拒绝并返回 handoff 或缺口；
- `tools_used` 与实际调用一致；
- Agent 内部多次工具调用仍只产生一个顶层 AgentTaskResult。

### 12.4 Trace 用例

- Trace Initializer 在 Planning 前写入用户问题；
- Finalizer 失败时运行列表仍显示用户问题；
- 所有工具事件使用同一个 Trace ID；
- 追踪详情展示 DAG 波次、并行 Agent、失败与阻断关系；
- 当前示例问题只执行库存通和补给通，且二者处于同一波次。

示例问题：

`水蜜桃库存高，能不能调拨并处理临期批次？`

预期 Planning 至少生成：

```json
[
  {
    "task_id": "T1",
    "assigned_agent": "库存通",
    "depends_on": []
  },
  {
    "task_id": "T2",
    "assigned_agent": "补给通",
    "depends_on": []
  }
]
```

库存通和补给通必须在同一 Ready Set 中并行执行；远见者和采购通不应执行。

## 13. 交付范围

实施阶段预计同步修改：

- 正式 Dify DSL；
- `openapi-tools.yaml` 的 Trace Initializer 和扩展 Finalizer 契约；
- Dify DSL、Trace OpenAPI 和调度行为测试；
- 多 Agent 工作流、Trace 和 Dify-facing contract 文档；
- `Development traces` 下的中文开发摘要。

实现不得修改真实密钥、本地私有配置、数据库事实模型或现有诊断规则。
