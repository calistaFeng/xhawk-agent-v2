# 库存通 Agent 知识库说明

本文档导入 Dify Knowledge Base，用于帮助 LLM 理解库存通 Agent 的工具边界、字段含义和回答口径。它不是事实数据源，不能替代 `inventory_analyze` 的工具返回。

## 1. 统一入口

库存通在 Dify Agent 节点中只暴露一个工具：

```text
inventory_analyze
POST /api/v1/agent/inventory/analyze
```

`diagnose_l1`、`diagnose_l2`、`diagnose_l3` 是后端内部诊断技能，不应配置成 Dify 库存通 Agent 的独立工具。

## 2. 能力范围

`inventory_analyze` 支持：

- 全局库存健康总览。
- 品类结构诊断和根因分析。
- SKU×仓风险识别。
- 多品类、多 SKU、多仓库对比。
- 品类 × 仓库、SKU × 仓库分布。
- 当前库存、在途、超储、缺货、临期等事实查询。
- 指定时间窗口的趋势基线；证据不足时返回 `missing_evidence`。
- 下一步下钻导航和建议动作。

## 3. 请求字段

| 字段 | 说明 |
|---|---|
| `task_id` | 当前任务 ID，用于追踪。 |
| `user_query` | 用户原始自然语言问题。 |
| `task_type` | 建议传 `auto`，由后端判断分布、对比、事实、趋势或诊断。 |
| `analysis_goal` | 星航者拆解后的库存分析目标，可为空。 |
| `subjects` | 业务对象，如品类、SKU、仓库、批次。 |
| `metrics` | 指标，如库存金额、DII、超储率、在途数量。 |
| `dimensions` | 分析维度，如品类、仓库、SKU、日期。 |
| `time_window` | 时间窗口；没有历史要求时使用 `granularity=snapshot`。 |
| `filters` | 过滤条件，如仓库范围、品类范围、SKU 范围。 |
| `need_diagnosis` | 是否需要诊断；用户问异常、风险、原因、建议时通常为 true 或 null。 |
| `constraints` | 特殊约束，如只看某区域、只看短保品。 |

## 4. 响应字段

`inventory_analyze` 原始工具响应仍是 `InventoryAnalysisResult`：

| 字段 | 说明 |
|---|---|
| `task_id` | 与请求对应的任务 ID。 |
| `plan` | 后端生成的分析计划，说明识别出的任务类型、数据需求和分析算子。 |
| `report` | 结构化报告，通常包含 `summary`、`rows`、`insights`、`risk_ranking`、`missing_evidence`。 |
| `diagnosis_result` | 可选的 L1-L3 诊断结果。 |

星航者聚合侧会把库存通结果包装为 `AgentTaskResult`：

| 字段 | 说明 |
|---|---|
| `agent_id` | 固定为 `inventory`。 |
| `agent_name` | 固定为 `库存通`。 |
| `status` | `OK` 或 `PARTIAL`；存在 `missing_evidence` / `warnings` 时通常为 `PARTIAL`。 |
| `summary` | 来自 `report.summary`。 |
| `result` | 原始 `InventoryAnalysisResult`。 |
| `evidence` | 至少包含一条 `source=inventory_analyze` 的证据。 |
| `missing_evidence` | 原样透传工具缺失证据，最终回答必须说明。 |
| `handoff_requests` | 需要调拨、批次、采购、执行时，给星航者的下游转交请求。 |

## 5. 常见子结构

| 子结构 | 说明 |
|---|---|
| `report.rows` | 表格式分析结果，例如分布矩阵、对比表、事实查询结果。 |
| `report.insights` | 可直接引用的分析结论。 |
| `risk_ranking` | 风险排序，通常用于“优先处理哪些对象”。 |
| `diagnosis_recommendation` | 诊断建议或下一步下钻建议。 |
| `missing_evidence` | 证据缺口。出现该字段时，最终回答必须显式说明缺口。 |
| `diagnosis_result.priority_categories` | L1 的优先品类。 |
| `diagnosis_result.root_cause_analysis` | L2 的结构性根因。 |
| `diagnosis_result.sku_warehouse_risks` | L3 的 SKU×仓风险实例。 |

## 6. 回答口径

最终回答建议使用：

```text
结论：
证据：
风险/缺口：
建议：
下一步：
```

硬性约束：

- 当前事实必须以 `inventory_analyze` 返回为准。
- 知识库只解释字段、指标和规则，不生成当前库存事实。
- 不要把示例 SKU、示例批次、示例金额当作当前事实。
- 不要自行计算工具没有返回的占比、趋势、DII、超储率或净收益。
- 如果工具返回 `missing_evidence`，不能把证据不足的问题回答成确定结论。
- 如果用户要求调拨、促销、停采、采购变更或执行动作，库存通只能给建议或转交，不直接执行。

