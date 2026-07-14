# Dify 库存通 Agent 节点配置

本文档是新版库存通在 Dify 画布中的配置基线。库存通不再在 Dify 层暴露 `diagnose_l1`、`diagnose_l2`、`diagnose_l3` 三个直连工具，而是统一暴露一个 Agent 工具：`inventory_analyze`。

## 1. 节点定位

| 项 | 配置 |
|---|---|
| 节点名称 | 库存通 Inventory Agent |
| 节点形态 | Dify Agent 节点 |
| 上游 | 星航者完成意图识别、任务拆解和 Agent 路由 |
| 下游 | 星航者聚合、补给通、采购通、知行者 |
| 唯一事实工具 | `inventory_analyze` |
| 知识库 | 可选绑定 `xHawk MVP Explainability`，只解释字段、规则和指标 |

库存通的职责是把库存域自然语言任务转成后端可执行的分析任务。后端会根据问题类型自动规划分布、对比、事实查询、趋势基线、根因分析或 L1-L3 诊断下钻。

## 2. 工具白名单

库存通 Agent 节点只允许调用：

| operationId | HTTP | 用途 |
|---|---|---|
| `inventory_analyze` | `POST /api/v1/agent/inventory/analyze` | 库存域统一分析和 L1-L3 内部诊断 |

禁止在库存通 Agent 节点中配置：

| operationId | 原因 |
|---|---|
| `diagnose_l1` / `diagnose_l2` / `diagnose_l3` | 已降为后端内部技能，避免 Dify 层僵硬路由 |
| `diagnose_l4` / `diagnose_l5` | 属于补给通或批次效期可行性链路 |
| `submit_actions` | 属于知行者，必须经过人工确认 |
| 任意 SQL/nGQL 执行工具 | 查询必须走后端语义层和审计白名单 |

## 3. 推荐画布链路

```text
Start
-> 星航者 Planning LLM
-> validate_skill_output(goal_decomposition)
-> 库存通 Agent 节点
   -> inventory_analyze
-> 星航者 Aggregator LLM
-> validate_skill_output(strategy_ranking)
-> Answer
```

如果暂时不用完整星航者画布，也必须单独以 Dify Agent 节点验证库存通：

```text
Start
-> Knowledge Retrieval（可选）
-> 库存通 Inventory Agent 节点
   -> inventory_analyze
-> Answer
```

约束：新版库存通不采用 `Tool Node inventory_analyze + Inventory Reason Card LLM` 的过渡形态。Dify 画布中的库存通必须是 Agent 节点；`inventory_analyze` 只是该 Agent 节点内部唯一事实工具。

## 4. 输入映射

`inventory_analyze` 请求体建议保持稳定，尽量把用户原话原样传给后端：

```json
{
  "task_id": "TASK-INV-ANALYSIS-001",
  "user_query": "{{sys.query}}",
  "task_type": "auto",
  "analysis_goal": "",
  "subjects": [],
  "metrics": [],
  "dimensions": [],
  "time_window": {
    "granularity": "snapshot"
  },
  "filters": {},
  "need_diagnosis": null,
  "constraints": {}
}
```

如果星航者已经抽取出结构化上下文，可以按以下方式增强请求体：

| 字段 | 建议写入 |
|---|---|
| `analysis_goal` | 星航者拆解出的库存任务目标 |
| `subjects` | 品类、SKU、仓库、批次等业务对象，不能编造 ID |
| `metrics` | 用户明确要求的指标，如库存金额、DII、超储率、在途数量 |
| `dimensions` | 用户要求的维度，如品类、仓库、SKU、日期 |
| `time_window` | 用户明确给出的日期、区间或 `snapshot` |
| `filters` | 仓库范围、品类范围、SKU 范围等过滤条件 |
| `need_diagnosis` | 用户明确问异常、风险、原因、建议时可传 `true` |

## 5. Agent System Prompt

库存通 Agent 节点使用：

```text
inventory_agent/prompts/analysis_agent_system.md
```

核心规则：

- 库存域事实问题全部调用 `inventory_analyze`。
- Dify Knowledge Retrieval 只解释，不给事实。
- 工具返回的 `missing_evidence` 必须进入最终回答。
- 不要把 L1/L2/L3 拆成 Dify 层固定路由。
- 不要替后端计算 DII、超储率、净收益或趋势。

## 6. 会话变量

| 变量 | 类型 | 用途 |
|---|---|---|
| `agent_inventory_result_text` | String | 保存 `inventory_analyze.text` |
| `agent_inventory_result_json` | Object/String | Dify 能稳定赋值时保存结构化 JSON；不稳定时不用 |
| `knowledge_context_text` | String | 保存知识库检索文本，仅用于解释字段和规则 |
| `last_inventory_task_id` | String | 便于追问同一轮任务 |
| `last_inventory_missing_evidence` | String/Array | 保存证据缺口，追问时继续提示 |

Dify 对 OpenAPI Tool 的 Object 赋值不稳定时，优先使用 `Tool inventory_analyze.text` 写入 String 变量。

## 7. Knowledge Retrieval 绑定

推荐知识库名：`xHawk MVP Explainability`。

推荐导入：

| 文档 | 用途 |
|---|---|
| `dify_knowledg_retrieval/dify-knowledge-retrieval-inventory-agent.md` | 库存通统一入口、响应字段、画布边界 |
| `dify_knowledg_retrieval/dify-knowledge-retrieval-metrics.md` | 指标口径 |
| `dify_knowledg_retrieval/dify-knowledge-retrieval-scm-glossary.md` | SCM 字段和本体术语 |
| `dify_knowledg_retrieval/dify-knowledge-retrieval-rules.md` | 旧 L1-L5 规则解释，作为历史补充材料 |

配置建议：

| 配置项 | 值 |
|---|---|
| Query | `{{sys.query}}` |
| Top K | `5` |
| Score threshold | `0.45` |
| 写入变量 | `knowledge_context_text` |

## 8. 验收用例

| 轮次 | 用户问题 | 预期 |
|---|---|---|
| 1 | 当前库存总体是否异常？ | 调用 `inventory_analyze`，返回 L1 总览或诊断结果 |
| 2 | 各品类在不同仓库的分布情况 | 调用 `inventory_analyze`，生成品类 × 仓库分布 |
| 3 | 对比水果和蔬菜品类库存风险 | 调用 `inventory_analyze`，输出多对象对比 |
| 4 | 水蜜桃现在有多少在途库存？ | 调用 `inventory_analyze`，输出事实查询结果或证据缺口 |
| 5 | 水果过去 7 天库存有没有恶化？ | 调用 `inventory_analyze`；缺少历史序列时必须返回 `missing_evidence` |
| 6 | 为什么水果品类风险高？ | 调用 `inventory_analyze`，触发根因或 L2 下钻 |
| 7 | 看一下 MAT-FR-005 的 SKU 风险 | 调用 `inventory_analyze`，触发 L3 SKU×仓风险识别 |
| 8 | 哪些品类最值得优先处理？ | 调用 `inventory_analyze`，返回优先级和下钻建议 |

通过标准：

- 每轮都命中 `inventory_analyze`。
- 最终回答引用工具事实，不用知识库补造数值。
- 趋势、预测、历史对比缺数据时保留 `missing_evidence`。
- 涉及 L4/L5、动作提交或采购变更时，库存通只给 handoff 或建议。

## 9. 失败处理

| 失败场景 | 处理方式 |
|---|---|
| 工具返回图谱不可用 | 直接说明库存通在线事实源不可用，提示检查 NebulaGraph 和 FastAPI |
| 实体无法映射 | 要求用户补充 SKU、品类、仓库或时间范围，不编造 ID |
| 历史序列缺失 | 输出 `missing_evidence`，不得编造趋势 |
| Dify Object 赋值失败 | 改用 `Tool inventory_analyze.text` 写入 String 变量 |
| 用户要求执行动作 | 转交知行者，要求人工确认，不在库存通内提交 |
