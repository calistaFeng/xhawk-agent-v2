# 库存通 DAG 诊断编排设计

日期：2026-07-09

## 背景

星航者负责识别用户意图和跨 Agent 路由。当星航者判断任务需要库存诊断时，应把结构化任务交给 `inventory_agent`。库存通不应只是暴露 L1/L2/L3 三个接口，而应具备自己的诊断规划能力：理解任务范围、判断需要哪些层级、生成依赖关系、执行诊断并汇总报告。

当前数据层已经收敛为 NebulaGraph 生产主链路：

- 在线事实源：`NebulaGraphRepository`
- 在线规则源：`GraphRuleSource -> OntologyRule`
- PostgreSQL：仅作为 seed、staging、projection 来源，不参与在线诊断

因此，本设计只考虑 NebulaGraph 在线事实和规则，不设计 PostgreSQL 运行时降级路径。

## 目标

新增库存通智能体编排层，把星航者传入的任务转换为可执行诊断计划：

```text
InventoryDiagnosisTask
-> InventoryDiagnosisPlanner
-> DiagnosisPlan
-> DiagnosisExecutor
-> DiagnosisRunResult
-> assemble_inventory_report
```

实现后，库存通能够判断：

- 是否需要 L1 全局诊断
- 是否需要 L2 品类根因诊断
- 是否需要 L3 SKU×仓风险识别
- 哪些层级可以并行
- 哪些层级必须等待上游输出
- 如何把多层诊断结果汇总给星航者

## 非目标

- 不在本轮实现 L4/L5 动作决策编排。
- 不引入独立异步任务队列。
- 不让 LLM 直接生成 nGQL 或直接访问数据库。
- 不恢复 PostgreSQL 在线诊断链路。

## 核心模型

### InventoryDiagnosisTask

星航者交给库存通的任务信封。

字段建议：

- `task_id`: 任务 ID
- `user_query`: 原始用户问题
- `intent`: 星航者识别出的库存诊断意图
- `diagnosis_depth`: `auto | l1 | l2 | l3 | full`
- `category_ids`: 可选品类范围
- `sku_ids`: 可选 SKU 范围
- `warehouse_ids`: 可选仓库范围
- `time_horizon_days`: 可选分析周期
- `constraints`: 其他业务约束

### DiagnosisPlan

库存通内部生成的诊断 DAG。

字段建议：

- `plan_id`
- `task_id`
- `strategy`: `l1_only | l2_direct | l3_direct | progressive_drilldown | full_diagnosis`
- `nodes`: 诊断节点列表
- `edges`: 依赖边列表
- `parallel_groups`: 可并行执行的节点分组
- `reason`: 规划原因

### DiagnosisPlanNode

单个诊断节点。

字段建议：

- `node_id`
- `level`: `L1 | L2 | L3`
- `target_type`: `GLOBAL | CATEGORY | SKU | SKU_WAREHOUSE`
- `target_ids`
- `depends_on`
- `execution_policy`: `required | optional_context | downstream_generated`

### DiagnosisRunResult

执行后的统一结果。

字段建议：

- `task_id`
- `plan`
- `l1`: 可选 `L1DiagnosisResponse`
- `l2_results`: `dict[category_id, L2DiagnosisResponse]`
- `l3_results`: `dict[target_key, L3DiagnosisResponse]`
- `report`: `InventoryDiagnosisReport`
- `warnings`
- `missing_evidence`

## 规划策略

### 1. 全局问题

用户问“整体库存怎么样”“当前库存是否异常”“给我库存健康总览”。

计划：

```text
L1
-> L2(top_categories from L1, 并行)
-> L3(drill_down_targets from L2, 并行)
```

策略名：`progressive_drilldown`

L1 必须先跑，因为 L2 的品类目标来自 L1 的优先品类。

### 2. 指定品类问题

用户问“水果为什么库存高”“肉类品类异常原因是什么”。

计划：

```text
L2(category_ids, 并行)
L1(optional_context, 可并行)
-> L3(drill_down_targets from L2, 并行)
```

策略名：`l2_direct`

L2 是主诊断，L1 只作为全局背景，不阻塞 L2。

### 3. 指定 SKU 或 SKU×仓问题

用户问“MAT-FR-005 为什么超储”“水蜜桃 SH001 仓风险是什么”。

计划：

```text
L3(sku_ids / sku_warehouse targets)
L2(optional_context, 如果能从 SKU 反查品类)
L1(optional_context)
```

策略名：`l3_direct`

L3 是主诊断，不应等待 L1/L2；L1/L2 只补充解释上下文。

### 4. 完整报告

用户要求“生成完整诊断报告”“从全局到 SKU 给我完整分析”。

计划：

```text
L1
-> L2(top N priority categories, 并行)
-> L3(high-risk SKU×warehouse targets, 并行)
-> assemble report
```

策略名：`full_diagnosis`

需要限制 Top N，避免默认全量扫描所有 SKU×仓。

## 执行设计

新增 `DiagnosisExecutor`，按 DAG 执行计划节点：

- 无依赖节点可以并行。
- L1 节点调用 `InventoryDiagnosisService.diagnose_l1()`。
- L2 节点调用 `diagnose_l2(category_id)`。
- L3 节点调用 `diagnose_l3(category_id / sku_ids / warehouse_scope)`。
- downstream 节点目标可以从上游响应中解析：
  - L1 -> `priority_categories`
  - L2 -> `drill_down_targets`
  - L3 -> `sku_warehouse_risks`

第一版可以用同步执行器，内部按 `parallel_groups` 分组循环；接口先保留并行语义，后续可替换为 async 或任务队列。

## API 设计

新增库存通统一入口：

```text
POST /api/v1/agent/inventory/diagnose
```

请求体：

```json
{
  "task_id": "TASK-001",
  "user_query": "帮我看看当前库存有没有异常",
  "intent": "inventory_diagnosis",
  "diagnosis_depth": "auto",
  "category_ids": [],
  "sku_ids": [],
  "warehouse_ids": [],
  "time_horizon_days": 14,
  "constraints": {}
}
```

响应体：

```json
{
  "task_id": "TASK-001",
  "plan": {},
  "l1": {},
  "l2_results": {},
  "l3_results": {},
  "report": {},
  "warnings": [],
  "missing_evidence": []
}
```

现有 `/assemble-report` 和 `/validate-report` 保留：

- `/diagnose` 面向星航者和后端智能体编排。
- `/assemble-report` 面向 Dify 已经拿到 L1/L2/L3 结果后的报告组装。
- `/validate-report` 面向 LLM 叙事后的最终报告校验。

## 错误处理

- 图谱不可用：直接失败，不降级到 PostgreSQL。
- 规则为空：启动或执行失败，不使用 JSON 兜底。
- 任务无法识别层级：默认 `auto`，从 L1 开始。
- 指定品类/SKU 不存在：返回 422 或业务错误，说明无法定位目标。
- 下游目标为空：返回已完成上游结果，并在 `warnings` 中说明没有生成下钻目标。

## 测试策略

新增测试：

- Planner：
  - 全局问题生成 `progressive_drilldown`
  - 指定品类生成 `l2_direct`
  - 指定 SKU 生成 `l3_direct`
  - `full` 生成 L1 -> L2 -> L3 DAG
- Executor：
  - 能执行 L1-only
  - 能用 L1 输出生成 L2 节点
  - 能用 L2 输出生成 L3 节点
  - 下游无目标时给 warning
- API contract：
  - `/api/v1/agent/inventory/diagnose` 返回 `task_id/plan/report/warnings`
- 质量门禁：
  - `ruff`
  - `mypy`
  - `pytest`

## 推荐落地顺序

1. 新增 schema：`InventoryDiagnosisTask`、`DiagnosisPlan`、`DiagnosisRunResult`。
2. 新增 `inventory_agent/services/planner.py`。
3. 新增 `inventory_agent/services/executor.py`。
4. 扩展 `InventoryDiagnosisService` 或新增 `InventoryAgentService` 作为统一入口。
5. 新增 `/api/v1/agent/inventory/diagnose`。
6. 更新 README、Dify/OpenAPI 文档和测试。

## 设计结论

星航者负责“识别是否需要库存通”，库存通负责“判断诊断到哪一层、如何并行、如何下钻、如何汇总”。库存通内部不应无脑并行 L1/L2/L3，而应生成自适应 DAG：在目标明确时直达 L2/L3，在目标未知时由 L1 发现异常并逐层下钻。
