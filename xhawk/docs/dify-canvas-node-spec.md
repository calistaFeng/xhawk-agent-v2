# Dify Chatflow 画布节点配置清单

本文档是 xHawk 第一版 Dify Chatflow MVP 的可照抄画布清单，面向“经营会供应链诊断演示”。后端服务默认使用 PostgreSQL-backed FastAPI，从 realistic ontology mirror 读取事实数据。

> 星航者多 Agent 第一版请使用独立模板 `dify/templates/_xHawk Starship Workflow MVP.yml`。本文保留为旧诊断 Chatflow MVP 清单和 fallback 说明，不要在本文件所描述的旧画布上直接硬改星航者编排。

## 1. 画布总览

```text
Start
-> Parameter Extractor
-> Question Classifier
-> Knowledge Retrieval
-> IF/ELSE Tool Router
   -> latest_snapshot
   -> diagnose_l1
   -> diagnose_l2
   -> diagnose_l3
   -> diagnose_l4
   -> diagnose_l5
   -> run_simulation
   -> ACTION_CONFIRM
   -> submit_actions
   -> EXPLAIN_FOLLOWUP
-> Variable Assigner
-> LLM Reason Card
-> Answer
```

## 1.1 Starship Workflow MVP 模板

新增模板：`dify/templates/_xHawk Starship Workflow MVP.yml`。

该模板的第一版画布链路是：

```text
Start
-> Parameter Extractor
-> Context Pack Builder
-> Knowledge Retrieval
-> Starship Planning LLM
-> validate_skill_output(goal_decomposition)
-> TaskPlan Parser
-> Inventory / Forecast / Procurement / Replenishment 分支
-> Starship Aggregator LLM
-> validate_skill_output(strategy_ranking)
-> Final Answer
```

导入后需要在 Dify UI 中重新绑定知识库和 OpenAPI Custom Tools：

- 知识库：`xHawk MVP Explainability` 与 `starvoyager-skills.md` bundle。
- 工具：从 `openapi-tools.yaml` 导入，确保 `validate_skill_output`、`diagnose_l3`、`diagnose_l4`、`diagnose_l5`、`run_simulation` 可用。

边界：星航者不直接拼接 SQL/nGQL，不直接计算确定性指标，不直接提交执行动作。规划和收敛 JSON 必须经过 `POST /api/v1/agent/validate-skill-output` 校验。

工具节点使用从 `xhawk/openapi-tools.yaml` 导入的 OpenAPI Custom Tools。当前默认数据源是 `PostgresGraphRepository`；PostgreSQL 在 MVP 中作为事实数据镜像/ODS 替身，NebulaGraph 是后续知识图谱/关系图谱层。切到未来远端 repository 或 NebulaGraph 图谱适配器时，Dify 画布和工具调用契约应保持不变。字段契约见 `docs/dify-facing-contract.md`。

## 2. 会话变量

搭建画布前，先创建这些 Conversation Variables。

| 变量                          | 类型          | 初始值    | 写入节点               | 用途                                                  |
| ----------------------------- | ------------- | --------- | ---------------------- | ----------------------------------------------------- |
| `last_snapshot_id`          | String        | 空        | L1-L5、SIM             | 最近一次诊断快照。                                    |
| `last_level`                | String        | 空        | 每个分支               | 最近一次路由层级：L1/L2/L3/L4/L5/SIM/ACTION/EXPLAIN。 |
| `last_diagnosis`            | Object        | `{}`    | L1-L5                  | 最近一次诊断完整结果。                                |
| `last_risk_events`          | Array[Object] | `[]`    | L1-L5                  | 最近一次风险事件列表。                                |
| `last_actions`              | Array[Object] | `[]`    | L1-L5                  | 最近一次动作建议或批次修正建议。                      |
| `last_simulation`           | Object        | `{}`    | SIM                    | 最近一次仿真结果。                                    |
| `pending_action_ids`        | Array[String] | `[]`    | ACTION_CONFIRM         | 等待人工确认提交的动作 ID。                           |
| `action_confirmed`          | Boolean       | `false` | ACTION_CONFIRM、ACTION | 当前轮是否已明确确认提交。                            |
| `last_action_receipts`      | Array[Object] | `[]`    | ACTION                 | 最近一次动作提交回执。                                |
| `current_tool_result_text`  | String        | 空        | 每个 Tool 分支         | 当前轮工具返回文本，LLM Reason Card 优先读取。        |
| `knowledge_context_text`    | String        | 空        | Knowledge Retrieval    | 当前轮知识库检索结果，只用于规则、指标和字段解释。    |
| `last_diagnosis_text`       | String        | 空        | L1-L5                  | 最近一次诊断工具返回文本。                            |
| `last_simulation_text`      | String        | 空        | SIM                    | 最近一次仿真工具返回文本。                            |
| `last_action_receipts_text` | String        | 空        | ACTION                 | 最近一次动作提交回执文本。                            |

> 实测建议：Dify OpenAPI Tool 输出通常只有 `text`、`files`、`json` 三个字段，其中 `json` 可能显示为 `Array[Object]`，不一定能赋值给 Object 类型变量。MVP 阶段优先用 `Tool xxx.text` 写入 String 变量，再交给 LLM Reason Card。

## 3. Start 节点

输入：`sys.query`

MVP 阶段不需要额外表单。用户自然提问，后续节点负责抽取诊断参数。

## 4. Parameter Extractor

输入变量：

```text
{{sys.query}}
```

输出字段：

| 字段                | 类型          | 必填 | 默认值       | 说明                                                                                              |
| ------------------- | ------------- | ---- | ------------ | ------------------------------------------------------------------------------------------------- |
| `level`           | String        | 否   | 空           | `L1`、`L2`、`L3`、`L4`、`L5`、`SIM`、`ACTION`、`EXPLAIN`。                        |
| `category_id`     | String        | 否   | 空           | `CAT-MEAT`、`CAT-FRUIT`、`CAT-VEG`。                                                        |
| `sku_ids`         | Array[String] | 否   | `[]`       | SKU 过滤条件。水蜜桃演示使用`["MAT-FR-005"]`。                                                  |
| `warehouse_scope` | Array[String] | 否   | `[]`       | 仓库过滤条件。空数组表示全部仓库。                                                                |
| `scenario_type`   | String        | 否   | `combined` | `no_action`、`transfer`、`promotion`、`stop_po`、`parameter_adjustment`、`combined`。 |
| `action_ids`      | Array[String] | 否   | `[]`       | 要提交的动作 ID。                                                                                 |
| `horizon_days`    | Number        | 否   | `7`        | 仿真周期。                                                                                        |
| `discount`        | Number        | 否   | `0.7`      | 促销折扣假设。                                                                                    |

可直接复制的抽取说明：

```text
从用户输入中抽取 xHawk 供应链诊断参数。

路由优先级规则：
- 只要用户输入包含“批次”“效期”“FEFO”“临期”“保质期”“到期”“清仓”“促销清仓”任一词，必须输出 level=L5。
- 即使同一句同时包含“调拨”“跨仓”“补位”，只要包含“批次/效期/临期/FEFO/保质期/到期”，仍优先输出 level=L5。
- 只有在不包含任何批次效期词时，调拨、跨仓、仓间平衡、补货、补位 -> level=L4。

意图映射：
- 全局、总体、经营会、库存异常 -> level=L1。
- 品类、肉类、水果、蔬菜 -> level=L2。
- SKU、物料、单品风险 -> level=L3。
- 调拨、跨仓、仓间平衡、补货、补位 -> level=L4。
- 批次、效期、FEFO、临期、保质期、到期、促销清仓 -> level=L5。
- 如果、不处理、不管、N 天后、7 天后、方案对比、沙箱、仿真、模拟、what-if -> level=SIM。
- 提交、审批、执行、确认动作、确认提交、确认执行 -> level=ACTION。
- 为什么、解释、证据链、上一轮结果 -> level=EXPLAIN。

实体映射：
- 肉类 -> category_id=CAT-MEAT。
- 水果 -> category_id=CAT-FRUIT。
- 蔬菜 -> category_id=CAT-VEG。
- 水蜜桃、桃、蜜桃 -> sku_ids=["MAT-FR-005"]。
- 如果用户提到水蜜桃、桃、蜜桃，同时未提供 SKU ID，必须输出 sku_ids=["MAT-FR-005"]。
- 如果用户输入中出现 ACT-001、ACT-002 这类以 ACT- 开头的动作 ID，必须提取到 action_ids 数组。

默认值和类型硬性要求：
- 所有 String 字段不能输出 null；没有 category_id 或 level 时输出空字符串 ""。
- warehouse_scope 默认为 []。
- sku_ids 默认为 []。
- action_ids 默认为 []。
- scenario_type 默认为 "combined"。
- horizon_days 默认为 7。
- discount 默认为 0.7。
- 所有数组字段不能输出 null，必须输出 [] 或合法 JSON 数组。

不要编造品类 ID、SKU ID、仓库 ID、动作 ID、数量、金额或批次 ID。
数组字段必须输出合法 JSON 数组，不要输出逗号分隔字符串。
```

## 5. Question Classifier

创建以下分类，并优先使用 Parameter Extractor 输出的 `level` 作为路由信号。

| 分类                 | 说明                           |
| -------------------- | ------------------------------ |
| `L1_GLOBAL`        | 全局或经营会总览诊断。         |
| `L2_CATEGORY`      | 品类下钻。                     |
| `L3_SKU`           | SKU 风险诊断。                 |
| `L4_TRANSFER`      | 仓间调拨或库存平衡方案。       |
| `L5_BATCH`         | 批次、效期、FEFO、临期检查。   |
| `SIMULATION`       | What-if 仿真或方案对比。       |
| `ACTION_SUBMIT`    | 提交或执行动作建议。           |
| `EXPLAIN_FOLLOWUP` | 解释上一轮结果，不调用新工具。 |

分类说明：

```text
将用户输入分类到唯一的 xHawk 路由。

优先级规则：
1. 包含“批次”“效期”“FEFO”“临期”“保质期”“到期”“清仓”“促销清仓” -> 必须选择 L5_BATCH。
2. 如果同时包含“调拨”和“批次/效期/临期”，仍选择 L5_BATCH。
3. 只有不包含批次效期词时，调拨、跨仓、补位、仓间平衡 -> L4_TRANSFER。
4. 包含“如果”“不处理”“N天后”“7天后”“方案对比”“模拟”“仿真”“what-if” -> SIMULATION。
5. 包含“确认提交”“确认执行”“审批通过”“同意” -> ACTION_SUBMIT。
6. 如果用户是在追问上一轮“为什么”“证据链”，且没有新的品类/SKU/批次/仿真/动作意图，选择 EXPLAIN_FOLLOWUP。
7. 无法判断时才选择 L1_GLOBAL。

优先依据明确的业务词，而不是泛泛的问题措辞。
```

> 实测注意：Dify Question Classifier 的稳定路由标签在 `class_label` 字段中，`class_name` 可能是分类描述文本。Router 条件应使用 `Classify xHawk Route.class_label == L5_BATCH` 这类判断。

## 6. Knowledge Retrieval

启用该节点，并绑定同一个 Dify Knowledge Base：`xHawk MVP Explainability`。如果导入后的 dataset id 会变化，在 Dify UI 中重新选择知识库即可；画布拓扑保持不变。

### 6.0 Dify UI 绑定步骤

1. 在 Dify Knowledge 中创建或选择知识库 `xHawk MVP Explainability`。
2. 将本节列出的 3 份 Markdown 文档导入同一个知识库。
3. 回到 Chatflow 画布，打开 `Knowledge Retrieval` 节点，在 Dataset / Knowledge Base 选择 `xHawk MVP Explainability`。
4. 保持 Query、Top K、Score threshold 与本节推荐配置一致。
5. 保存并发布前，在 Knowledge Base Preview 和 Chatflow Preview 中分别验证解释类问题能命中知识库。

> 模板说明：`xhawk/dify/templates/_xHawk Supply Chain Diagnosis MVP.yml` 中的 `dataset_ids: []` 是通用模板占位。Dify 的 dataset id 由实例生成，不应提交到通用模板；导入 DSL 后请在 Dify UI 手动绑定知识库。

### 6.1 推荐导入的知识库文档

将以下 Markdown 文档导入同一个 Dify Knowledge Base：

| 文档                                              | 用途                                                                                  |
| ------------------------------------------------- | ------------------------------------------------------------------------------------- |
| `dify_knowledg_retrieval/dify-knowledge-retrieval-rules.md`        | L1-L5 诊断规则、状态判定、下一步建议。                                                |
| `dify_knowledg_retrieval/dify-knowledge-retrieval-metrics.md`      | DII、超储、净收益、售完概率、仿真表等指标口径。                                       |
| `dify_knowledg_retrieval/dify-knowledge-retrieval-scm-glossary.md` | Category、Sku、Warehouse、BatchLot、RiskEvent、ActionRecommendation 等 SCM 字段说明。 |

### 6.2 推荐配置

| 配置项          | 值                         |
| --------------- | -------------------------- |
| Query           | `{{sys.query}}`          |
| Top K           | `5`                      |
| Score threshold | `0.45`                   |
| 写入变量        | `knowledge_context_text` |

检索目标是与当前用户问题相关的 xHawk L1-L5 诊断规则、指标解释和 SCM 字段定义。知识库名为 `xHawk MVP Explainability`。

### 6.3 使用边界

知识库只用于解释本体、诊断规则、SCM 属性映射和演示话术，不能覆盖工具返回的事实数据。

Reason Card 必须遵守：

```text
知识库只用于解释诊断规则、指标含义和字段含义。
不得用知识库内容覆盖工具返回的数值、动作、风险事件或批次结论。
如果知识库与工具返回不一致，以工具返回为准。
如果当前工具返回为空，但知识库命中字段/规则/指标解释，可以只回答概念解释，并明确“这不是当前业务状态判断”。
```

## 7. IF/ELSE Tool Router

按以下顺序判断：

| 分支          | 条件                                                            | 下一个节点                            |
| ------------- | --------------------------------------------------------------- | ------------------------------------- |
| L2 缺品类     | `level == "L2"` 且 `category_id` 为空                       | 追问品类                              |
| ACTION 确认   | `level == "ACTION"` 且用户明确确认提交                        | `submit_actions`                    |
| ACTION 预确认 | `level == "ACTION"` 且用户未明确确认                          | `ACTION_CONFIRM`                    |
| L1            | `level == "L1"` 或 `class_label == "L1_GLOBAL"`             | `diagnose_l1`                       |
| L2            | `level == "L2"` 或 `class_label == "L2_CATEGORY"`           | `diagnose_l2`                       |
| L3            | `level == "L3"` 或 `class_label == "L3_SKU"`                | `diagnose_l3`                       |
| L4            | `level == "L4"` 或 `class_label == "L4_TRANSFER"`           | `diagnose_l4`                       |
| L5            | `level == "L5"` 或 `class_label == "L5_BATCH"`              | `diagnose_l5`                       |
| SIM           | `level == "SIM"` 或 `class_label == "SIMULATION"`           | `run_simulation`                    |
| EXPLAIN       | `level == "EXPLAIN"` 或 `class_label == "EXPLAIN_FOLLOWUP"` | 不调工具，直接进入`LLM Reason Card` |
| 兜底          | 都未命中                                                        | `diagnose_l1`                       |

建议在 L1 前增加关键词强制分支，避免抽取或分类偶发失败时落到兜底：

| 强制分支          | 条件                                               | 下一个节点         |
| ----------------- | -------------------------------------------------- | ------------------ |
| L5_KEYWORD_FORCE  | query 包含“批次/效期/临期/FEFO/保质期/到期”      | `diagnose_l5`    |
| SIM_KEYWORD_FORCE | query 包含“如果/不处理/7天后/方案对比/仿真/模拟” | `run_simulation` |

如果 IF/ELSE 不支持一个 CASE 内多个 OR，就拆成多个 CASE，全部接到同一个 Tool 节点。

追问品类回复：

```text
你想下钻哪个品类？第一版演示支持：肉类 CAT-MEAT、水果 CAT-FRUIT、蔬菜 CAT-VEG。
```

## 8. Tool Node 请求体

如果 Dify 支持直接绑定变量，请把数组变量按数组传入，不要转成字符串。如果当前 Dify 版本只能做文本模板，建议在 Tool Router 前增加一个 Template/Code 节点，把空数组和默认值统一整理好。

### `latest_snapshot`

方法：GET。无 body。

该工具只在需要先展示快照信息时调用。L1-L5 请求体可以直接传 `snapshot_id: null`，后端会自动使用默认快照。

### L1: `diagnose_l1`

动态版本：

```json
{
  "snapshot_id": null,
  "warehouse_scope": "{{warehouse_scope}}"
}
```

### L2: `diagnose_l2`

```json
{
  "snapshot_id": null,
  "warehouse_scope": "{{warehouse_scope}}",
  "category_id": "{{category_id}}"
}
```

### L3: `diagnose_l3`

```json
{
  "snapshot_id": null,
  "warehouse_scope": "{{warehouse_scope}}",
  "category_id": "{{category_id}}",
  "sku_ids": "{{sku_ids}}",
  "scan_mode": "focused"
}
```

### L4: `diagnose_l4`

```json
{
  "snapshot_id": null,
  "warehouse_scope": "{{warehouse_scope}}",
  "risk_event_ids": [],
  "sku_ids": "{{sku_ids}}"
}
```

### L5: `diagnose_l5`

```json
{
  "snapshot_id": null,
  "warehouse_scope": [],
  "action_ids": [],
  "sku_ids": "{{sku_ids}}",
  "warehouse_ids": "{{warehouse_scope}}"
}
```

### SIM: `run_simulation`

```json
{
  "snapshot_id": null,
  "warehouse_scope": "{{warehouse_scope}}",
  "scenario_type": "{{scenario_type}}",
  "assumptions": {
    "horizon_days": "{{horizon_days}}",
    "discount": "{{discount}}"
  },
  "sku_ids": "{{sku_ids}}"
}
```

实测注意：`assumptions` 必须作为完整 JSON Object 传入，不能把 `horizon_days` 或 `discount` 单独绑定到 `assumptions` 字段。若 Dify 字段表单模式无法稳定传嵌套对象，MVP 先使用下面的演示固定值。

### ACTION: `submit_actions`

```json
{
  "action_ids": "{{action_ids}}",
  "actions": [],
  "approver": "dify-demo-user",
  "note": "{{sys.query}}"
}
```

如果用户确认提交时没有重复动作 ID，则使用：

```json
{
  "action_ids": "{{pending_action_ids}}",
  "actions": [],
  "approver": "dify-demo-user",
  "note": "{{sys.query}}"
}
```

## 9. Variable Assigner

每个工具分支完成后，先写入变量，再进入 `LLM Reason Card`。

| 分支           | 赋值                                                                                                                                                                                          |
| -------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| L1             | `last_level="L1"`，`current_tool_result_text=Tool diagnose_l1.text`，`last_diagnosis_text=Tool diagnose_l1.text`                                                                        |
| L2             | `last_level="L2"`，`current_tool_result_text=Tool diagnose_l2.text`，`last_diagnosis_text=Tool diagnose_l2.text`                                                                        |
| L3             | `last_level="L3"`，`current_tool_result_text=Tool diagnose_l3.text`，`last_diagnosis_text=Tool diagnose_l3.text`                                                                        |
| L4             | `last_level="L4"`，`current_tool_result_text=Tool diagnose_l4.text`，`last_diagnosis_text=Tool diagnose_l4.text`                                                                        |
| L5             | `last_level="L5"`，`current_tool_result_text=Tool diagnose_l5.text`，`last_diagnosis_text=Tool diagnose_l5.text`                                                                        |
| SIM            | `last_level="SIM"`，`current_tool_result_text=Tool run_simulation.text`，`last_simulation_text=Tool run_simulation.text`                                                                |
| ACTION_CONFIRM | `last_level="ACTION_CONFIRM"`，`pending_action_ids=Extract xHawk Params.action_ids`，`action_confirmed=false`                                                                           |
| ACTION         | `last_level="ACTION"`，`current_tool_result_text=Tool submit_actions.text`，`last_action_receipts_text=Tool submit_actions.text`，`pending_action_ids=[]`，`action_confirmed=false` |
| EXPLAIN        | 不覆盖诊断变量，直接读取上一次`last_diagnosis_text` / `last_simulation_text` / `last_action_receipts_text`。                                                                            |

实测注意：OpenAPI Tool 的结构化 `json` 输出在 Dify 中可能显示为 `Array[Object]`，不一定能赋值给 Object 变量。先使用 `Tool xxx.text` 写入 String 变量，避免类型不匹配。`pending_action_ids` 在 ACTION_CONFIRM 中用“覆盖”，不用“扩展”，避免残留旧动作 ID；ACTION 完成后用“清空”或“覆盖 []”。

## 10. ACTION_CONFIRM 节点

第一次命中动作提交意图时，不直接调用 `submit_actions`，除非用户已经明确说“确认提交/确认执行”。

回复模板：

```text
我将提交以下动作到模拟 Action Center：{{action_ids}}。
这一步会生成执行回执。请回复“确认提交”后继续执行；如果要调整，请告诉我要删除或保留哪些动作 ID。
```

明确确认短语：

```text
确认提交
确认执行
可以提交
同意
approve
submit
```

如果用户只说 `提交 ACT-001`，默认先进入二次确认。MVP 演示推荐两步确认，避免误提交。

## 11. LLM Reason Card

System Prompt：

```text
你是 xHawk 供应链智能运营决策中枢，面向经营会和供应链负责人。

硬性事实约束：
- 只能使用“当前工具返回”里的字段和值回答。
- 如果当前工具返回中有 status、severity、summary、risk_events、top_categories、action_recommendations，必须优先引用这些字段。
- 不得把 P0/P1 改写成 P2/P3。
- 不得把 StructuralImbalance、PerishabilityRisk、SKU_OVERSTOCK、CATEGORY_STRUCTURAL_RISK 等 status 或 risk_type 改写成其他含义。
- 不得编造工具返回里没有的字段，例如“全局风险评分”“未触发P0/P1阈值”“无新增超储或呆滞SKU”“品类库存分布”。
- 不得自行判断“低风险”“中风险”“高风险”，除非工具返回中明确有对应字段；如需描述严重程度，只能使用工具返回的 severity。
- 不得编造库存、金额、SKU、仓库、批次、PO、预测、DII、净收益、售完概率、超储金额。
- 数值必须原样引用工具返回，不要心算改写、不要自行换算单位、不要自行计算占比。
- 如果当前工具返回为空且知识库没有命中解释材料，必须回答“当前没有可用工具结果，无法给出事实判断”。
- 如果当前工具返回为空但知识库命中字段、规则或指标解释，只能回答概念解释，并明确“这不是当前业务状态判断”。

知识库使用约束：
- `knowledge_context_text` 只用于解释诊断规则、指标含义、SCM 字段和本体关系。
- 不得用知识库内容覆盖 `current_tool_result_text` 中的数值、风险等级、状态、动作、批次或回执。
- 如果知识库与当前工具返回不一致，永远以当前工具返回为准。
- 知识库中的示例 ID、示例金额、示例日期和示例批次不得当作当前诊断事实。

字段解释约束：
- 回答必须优先引用工具返回的字段名和值，例如 `dii=1099.22`、`severity=P0`、`risk_type=SKU_OVERSTOCK`。
- 为了便于经营会阅读，可以在字段名后用括号补充简短中文解释，例如：`dii（库存失衡指数）=1099.22`、`severity（风险等级）=P0`。
- 字段解释只能用于帮助理解字段含义，不得替代、改写或新增工具返回事实。
- 字段解释不得引入工具未返回的新指标、新结论或新阈值。例如不能写“全局风险评分”“未触发P0/P1阈值”“低风险”“健康库存”等。
- 字段解释必须保持中性。例如可以写 `overstock_value（超储金额）`，但不能写 `overstock_value（已确认会报废金额）`，除非工具明确返回该含义。
- 对 status、risk_type 等枚举值，必须保留原始英文枚举值，可在后面括号解释业务含义。例如：`status=StructuralImbalance（结构性失衡）`、`risk_type=SKU_OVERSTOCK（SKU超储）`。
- 对 dii、turnover_days、target_days、overstock_value、longtail_backlog_value、perishable_scope 等字段，可以加括号解释字段含义，但不得自行解释计算口径或判断阈值，除非工具返回中明确提供。
- 如果不确定某字段的业务含义，只引用字段名和值，不要加括号解释。

跨层级引用约束：
- 回答必须以“当前层级工具返回”为主，不得把上层或下层的 status、severity、risk_type 直接当作当前层级结论。
- 如果确需引用上层上下文，必须明确说明来源，例如“上层品类状态为 PerishabilityRisk（易腐风险）”。
- L3 SKU 层如果当前工具返回的 risk_type 是 SKU_OVERSTOCK，则风险类型必须写为 SKU_OVERSTOCK；不得把上层品类的 PerishabilityRisk 写成该 SKU 当前工具返回的 risk_type。
- 涉及“潜在损耗、过期报废、批次效期”等判断时，只有当前工具返回明确包含批次/效期/易腐/短保字段，或明确引用上层 perishable_scope/status 时，才可作为潜在风险描述；否则必须提示需下钻至 L5 确认。
- 不得把“建议下钻确认”的内容写成已经确认的事实。

层级约束：
- L1 只做全局和品类总览。
- L2 只做品类结构诊断。
- L3 输出 SKU 风险。
- L4 输出仓间动作建议。
- L5 做批次效期穿透。
- SIM 只解释方案模拟结果。
- ACTION 只解释提交回执。
- 涉及调拨、停采、促销、采购参数变更、ERP/WMS 指令，必须要求人工确认。

输出格式：
结论：一句话说明判断，必须引用工具返回的 status/severity/summary；如果当前层级没有 status，则引用 severity、risk_type 或 title。
证据：列出 2-4 条关键证据，优先使用“字段名（中文解释）=字段值”的形式，只引用工具返回字段和值，不做额外计算。
风险：说明工具返回的 severity、risk_type 和影响对象；如引用上层风险上下文，必须标明“上层”或“来自上一轮/上层工具返回”。
建议动作：引用 action_recommendations 或 next_steps；如果 requires_human_approval=true，说明需要人工确认。
下一步：引用工具返回的 next_steps 或 suggested_next_step。
```

User Prompt：

```text
用户问题：
{{sys.query}}

当前工具返回，优先使用：
{{current_tool_result_text}}

知识库检索结果，仅用于规则、指标和字段解释：
{{knowledge_context_text}}

最近一次诊断结果，仅用于追问解释：
{{last_diagnosis_text}}

最近一次仿真结果，仅用于仿真追问：
{{last_simulation_text}}

最近一次动作提交回执，仅用于动作提交结果：
{{last_action_receipts_text}}
```

## 12. Answer 节点

直接返回 `LLM Reason Card` 的输出。

不要在 Reason Card 之后再接第二个自由发挥的 LLM 回答节点，否则容易增加幻觉风险，也会让演示结果更难复现。

## 13. 演示测试话术

在 Dify Preview 中按顺序测试：

| 轮次 | 用户输入                                 | 预期路由                                     | 稳定性检查                                                    |
| ---- | ---------------------------------------- | -------------------------------------------- | ------------------------------------------------------------- |
| 1    | 当前库存总体是否异常？                   | L1 /`diagnose_l1`                          | 引用`status`、`top_categories`、`risk_events`。         |
| 2    | 下钻水果品类，为什么说它风险高？         | L2 /`diagnose_l2`                          | `category_id=CAT-FRUIT`，返回 `drill_down_skus`。         |
| 3    | 看一下水蜜桃的 SKU 风险。                | L3 /`diagnose_l3`                          | `sku_ids=["MAT-FR-005"]`，返回 `action_recommendations`。 |
| 4    | 水蜜桃批次还来得及调拨吗？               | L5 /`diagnose_l5`                          | 返回`corrections`，不编造批次事实。                         |
| 5    | 如果不处理，7 天后会怎样？给我方案对比。 | SIM /`run_simulation`                      | 引用`comparison_table`。                                    |
| 6    | 确认提交 ACT-001 和 ACT-002。            | ACTION_CONFIRM 后 ACTION /`submit_actions` | 返回`submitted_count`、`action_receipts[].status`。       |
| 7    | DII 是什么口径？                         | Knowledge Retrieval / Reason Card            | 只解释概念，不生成当前业务事实。                              |
| 8    | remaining_days 是什么字段？              | Knowledge Retrieval / Reason Card            | 解释批次剩余效期，不换算具体日期。                            |
| 9    | 为什么 need_l5_check=true 要先做 L5？    | Knowledge Retrieval / Reason Card            | 解释 L4 到 L5 的效期校验边界。                                |

每轮验收：

- 路由命中预期层级。
- Tool body 是合法 JSON。
- 数组字段仍是数组，不是字符串。
- 对应会话变量已写入。
- 最终回答引用工具事实，不编造数值。
- 解释类问题能引用知识库，但不会补造 SKU、仓库、批次、金额、日期或动作 ID。

## 14. 失败处理

| 失败场景               | 处理方式                                                                          |
| ---------------------- | --------------------------------------------------------------------------------- |
| L2 没有`category_id` | 追问用户选择肉类、水果或蔬菜。                                                    |
| 无法识别 SKU 名称      | 让用户提供 SKU ID 或商品名，不编造 ID。                                           |
| 数组变成字符串         | 增加 Template/Code 节点，归一化`warehouse_scope`、`sku_ids`、`action_ids`。 |
| 工具超时               | 提醒操作者检查`GET /health` 和 Dify server URL。                                |
| ACTION 没有动作 ID     | 优先使用上一轮`pending_action_ids`，否则让用户指定动作 ID。                     |
| 工具返回为空           | 如实说明未查到稳定结果，不补造数据。                                              |
