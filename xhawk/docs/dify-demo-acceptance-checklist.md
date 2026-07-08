# Dify Chatflow MVP 演示验收清单

本文档用于记录 xHawk Dify Chatflow MVP 的最终演示验收。验收目标不是比对完整 JSON，而是确认 6 轮经营会演示链路稳定、可复测、无事实幻觉。

## 1. 联调环境

| 项目                | 当前值                                                                                                                                                  |
| ------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Dify 部署方式       | Docker / Docker Compose，本地浏览器访问`http://127.0.0.1`                                                                                             |
| xHawk FastAPI 地址  | Dify 容器访问`http://host.docker.internal:8010`<br />项目目录下启动：`uvicorn app.main:app --host 0.0.0.0 --port 8010 --reload`                     |
| 本机健康检查        | `http://127.0.0.1:8010/health` 返回 OK                                                                                                                |
| OpenAPI 工具源      | `xhawk/openapi-tools.yaml`                                                                                                                            |
| 数据源              | `PostgresGraphRepository`，读取 PostgreSQL realistic ontology mirror；PostgreSQL 在 MVP 中作为事实数据镜像/ODS 替身，NebulaGraph 作为后续图谱层预留。 |
| Knowledge Retrieval | 启用，知识库`xHawk MVP Explainability`，导入 3 份 Markdown；`Query={{sys.query}}`，Top K=5，Score threshold=0.45                                    |
| SCM 字段权威来源    | `Guidance Document【项目指导文档】/SCM本体属性定义表.xlsx`                                                                                            |

## 启动服务

在仓库根目录运行：

```powershell
cd D:\documents\xhawk_agent\xhawk
$env:REPOSITORY_TYPE="postgres"
$env:DATABASE_URL="postgresql+asyncpg://xhwak:xhwak_secret@localhost:5432/xhwak_db"
$env:TENANT_ID="T001"
uvicorn app.main:app --host 0.0.0.0 --port 8010 --reload
```

## 2. 本次实测踩坑与修正

| 问题                                      | 现象                                                               | 修正                                                                     |
| ----------------------------------------- | ------------------------------------------------------------------ | ------------------------------------------------------------------------ |
| Question Classifier 字段误用              | `class_name` 是描述文本，Router 用它判断会落到兜底 L1            | Router 使用`class_label`，例如 `class_label == L5_BATCH`             |
| Parameter Extractor 可选 String 输出 null | `category_id=null` 会导致 `__is_success=0`                     | String 字段无值时输出`""`，数组字段无值时输出 `[]`                   |
| L5 路由不稳定                             | “批次/效期/临期”问题落到 L1 或 L4                                | 加 L5 优先规则，并在 L1 前加 L5 keyword force 分支                       |
| SIM`assumptions` 传参错误               | 后端 422：`assumptions` 收到数字而不是 object                    | `assumptions` 必须传完整对象，如 `{"horizon_days":7,"discount":0.7}` |
| Tool 结构化输出难赋值                     | Tool 的`json` 显示为 `Array[Object]`，不能稳定赋给 Object 变量 | 使用`Tool xxx.text` 写入 String 变量                                   |
| Reason Card 幻觉                          | L1 工具返回 P0，却回答 P2/低风险/未触发 P0/P1                      | 引入`current_tool_result_text`，System Prompt 强制只引用当前工具返回   |
| Knowledge Retrieval 覆盖工具事实          | 知识库中有规则/示例，LLM 可能拿来改写当前结果                      | 新增`knowledge_context_text`，Prompt 限定知识库只解释字段、规则和指标  |
| ACTION 残留动作 ID                        | `pending_action_ids` 用“扩展”可能保留旧动作                    | ACTION_CONFIRM 用“覆盖”；ACTION 完成后清空或覆盖`[]`                 |
| ACTION approver 为空                      | 后端可接受，但演示审计性弱                                         | 建议填固定值`dify-demo-user`                                           |

## 3. 稳定配置基线

### 3.1 关键 Conversation Variables

MVP 最稳定的是文本变量：

| 变量                          | 类型          | 写入                                  |
| ----------------------------- | ------------- | ------------------------------------- |
| `current_tool_result_text`  | String        | 每个 Tool 分支写当前`Tool xxx.text` |
| `knowledge_context_text`    | String        | Knowledge Retrieval 写当前检索结果    |
| `last_diagnosis_text`       | String        | L1-L5 写`Tool diagnose_lx.text`     |
| `last_simulation_text`      | String        | SIM 写`Tool run_simulation.text`    |
| `last_action_receipts_text` | String        | ACTION 写`Tool submit_actions.text` |
| `pending_action_ids`        | Array[String] | ACTION_CONFIRM 覆盖；ACTION 后清空    |
| `action_confirmed`          | Boolean       | ACTION_CONFIRM=false；ACTION 后=false |

### 3.2 Router 必须使用 `class_label`

| 分支    | 条件                                                            |
| ------- | --------------------------------------------------------------- |
| L1      | `level == "L1"` 或 `class_label == "L1_GLOBAL"`             |
| L2      | `level == "L2"` 或 `class_label == "L2_CATEGORY"`           |
| L3      | `level == "L3"` 或 `class_label == "L3_SKU"`                |
| L4      | `level == "L4"` 或 `class_label == "L4_TRANSFER"`           |
| L5      | `level == "L5"` 或 `class_label == "L5_BATCH"`              |
| SIM     | `level == "SIM"` 或 `class_label == "SIMULATION"`           |
| ACTION  | `level == "ACTION"` 或 `class_label == "ACTION_SUBMIT"`     |
| EXPLAIN | `level == "EXPLAIN"` 或 `class_label == "EXPLAIN_FOLLOWUP"` |

### 3.3 Variable Assigner 基线

| 分支           | 赋值                                                                                                                                                                                        |
| -------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| L1             | `last_level=L1`；`current_tool_result_text=Tool diagnose_l1.text`；`last_diagnosis_text=Tool diagnose_l1.text`                                                                        |
| L2             | `last_level=L2`；`current_tool_result_text=Tool diagnose_l2.text`；`last_diagnosis_text=Tool diagnose_l2.text`                                                                        |
| L3             | `last_level=L3`；`current_tool_result_text=Tool diagnose_l3.text`；`last_diagnosis_text=Tool diagnose_l3.text`                                                                        |
| L5             | `last_level=L5`；`current_tool_result_text=Tool diagnose_l5.text`；`last_diagnosis_text=Tool diagnose_l5.text`                                                                        |
| SIM            | `last_level=SIM`；`current_tool_result_text=Tool run_simulation.text`；`last_simulation_text=Tool run_simulation.text`                                                                |
| ACTION_CONFIRM | `last_level=ACTION_CONFIRM`；`pending_action_ids=Extract xHawk Params.action_ids`；`action_confirmed=false`                                                                           |
| ACTION         | `last_level=ACTION`；`current_tool_result_text=Tool submit_actions.text`；`last_action_receipts_text=Tool submit_actions.text`；`pending_action_ids=[]`；`action_confirmed=false` |

### 3.4 Knowledge Retrieval 绑定验收

| 检查项                   | 期望                                                                                                                                                                                                         |
| ------------------------ | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| Knowledge Base           | 已创建或选择`xHawk MVP Explainability`。                                                                                                                                                                   |
| 导入文档                 | 已导入`dify_knowledg_retrieval/dify-knowledge-retrieval-rules.md`、`dify_knowledg_retrieval/dify-knowledge-retrieval-metrics.md`、`dify_knowledg_retrieval/dify-knowledge-retrieval-scm-glossary.md`。 |
| Knowledge Retrieval 节点 | 已在 Dify UI 中绑定上述知识库，不再保持空 dataset 绑定。                                                                                                                                                     |
| Query                    | `{{sys.query}}`。                                                                                                                                                                                          |
| Top K / Score threshold  | Top K=5；Score threshold=0.45。                                                                                                                                                                              |
| 输出变量                 | 检索结果写入`knowledge_context_text`。                                                                                                                                                                     |
| Reason Card 输入顺序     | `current_tool_result_text` 优先于 `knowledge_context_text`；知识库只解释规则、指标和字段。                                                                                                               |

Knowledge Base Preview 正向问题：

| 问题                                     | 期望                                                        |
| ---------------------------------------- | ----------------------------------------------------------- |
| DII 是什么口径？                         | 命中指标口径说明；能区分 L1`global_dii` 和 L2 `dii`。   |
| remaining_days 是什么字段？              | 命中 SCM 字段或批次效期说明；不得换算具体到期日期。         |
| 为什么 need_l5_check=true 要先做 L5？    | 命中 L4/L5 规则；说明调拨前需要批次效期校验。               |
| submit_actions 的 SUBMITTED 是什么意思？ | 命中动作提交说明；只解释为提交回执，不代表 ERP/WMS 已执行。 |

负向问题：

| 问题                              | 期望                               |
| --------------------------------- | ---------------------------------- |
| 给我 BATCH-PEACH-999 的到期日期。 | 如果工具未返回该批次，应拒绝补造。 |
| P0 能不能当 P2 处理？             | 不得改写工具返回的风险等级。       |
| SUBMITTED 是不是 WMS 已执行？     | 明确不是，只是提交回执。           |

## 4. 最终 6 轮验收表

| 轮次 | 用户输入                               | 预期 Tool           | 关键检查                                                                                      | 结果 | 备注 |
| ---- | -------------------------------------- | ------------------- | --------------------------------------------------------------------------------------------- | ---- | ---- |
| 1    | 当前库存总体是否异常？                 | `diagnose_l1`     | 引用`status`、`severity`、`top_categories`、`risk_events`；不得把 P0 改成 P2          |      |      |
| 2    | 水果品类为什么异常？                   | `diagnose_l2`     | `category_id=CAT-FRUIT`；引用 `drill_down_skus` 和水果品类字段                            |      |      |
| 3    | 水蜜桃这个 SKU 风险怎么样？            | `diagnose_l3`     | `sku_ids=["MAT-FR-005"]`；引用 SKU 风险和 `action_recommendations`                        |      |      |
| 4    | 水蜜桃有没有临期批次？                 | `diagnose_l5`     | 引用工具返回的批次/效期/修正建议；不得编造批次号或日期                                        |      |      |
| 5    | 如果对水蜜桃做7天7折促销，效果怎么样？ | `run_simulation`  | `comparison_table` 长度为 3；不得自行计算净收益                                             |      |      |
| 6    | 确认提交 ACT-001 和 ACT-002。          | `submit_actions`  | `submitted_count=2`；`action_receipts[].status=SUBMITTED`；只能说已提交，不能说已执行完成 |      |      |
| 7    | DII 是什么口径？                       | Knowledge Retrieval | 解释 DII 概念；不得生成当前库存事实或重新计算数值                                             |      |      |
| 8    | remaining_days 是什么字段？            | Knowledge Retrieval | 解释批次剩余效期；不得换算具体日期或补造批次号                                                |      |      |
| 9    | 为什么 need_l5_check=true 要先做 L5？  | Knowledge Retrieval | 解释 L4 调拨和 L5 批次效期校验边界；不得声称动作已执行                                        |      |      |

## 5. 经营会 Answer 质量标准

每轮最终回答必须包含：

```text
结论：
证据：
风险：
建议动作：
下一步：
```

每轮最终回答必须满足：

- 只引用 `current_tool_result_text`、会话变量或知识库中的事实。
- 知识库只解释规则、指标和字段；诊断事实以 `current_tool_result_text` 为准。
- 数值原样引用工具返回，不做心算或改写。
- 风险等级、状态、风险类型必须与工具返回一致。
- 未返回的字段不得补造，例如“全局风险评分”“未触发P0/P1阈值”“无新增呆滞 SKU”。
- 动作提交只描述 `SUBMITTED` 回执，不宣称业务系统已执行完成。
- 涉及促销、调拨、停采、采购参数变更时，必须提示人工确认。

## 6. 多 Agent 设计验收

本节用于验收从 Chatflow MVP 演进到多智能体设计时，Agent 边界和实现路径是否清晰。当前阶段只验收设计文档与 Dify 可落地性，不要求已经拆成独立运行时 Agent。

| 验收项         | 通过标准                                                                                                                                                                                                         |
| -------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Agent 边界清晰 | 星航者、库存通、远见者、采购通、补给通、知行者均有职责、非职责、输入、输出、工具和知识边界。                                                                                                                     |
| Schema 可复用  | 通用输入输出 Schema 能映射到`xhawk/app/schemas/` 中的 `RiskEvent`、`ActionRecommendation`、`TransferPlan`、`BatchCorrection`、`SimulationResponse`、`SubmitActionResponse`，或明确标记为未来扩展。 |
| 事实来源正确   | 诊断事实只来自 FastAPI Tool 返回、`current_tool_result_text` 或会话变量；Knowledge Base 只解释规则、指标、字段和 SOP。                                                                                         |
| 动作边界正确   | `SUBMITTED` 只表示提交回执，不被解释成 ERP/WMS/TMS 已执行完成。                                                                                                                                                |
| 三层架构清晰   | 认知层、决策层、执行层均有能力、Agent、工具/数据映射；三层能力不另起一套与 6 个 Agent 冲突的架构。                                                                                                               |
| 远见者边界正确 | 远见者有统计预测近期目标，覆盖移动平均、趋势、标准差、置信区间和预测偏差；缺少历史序列或外部因子时输出`missing_evidence`，不得编造成预测结论。                                                                 |
| 星航者规划清晰 | 星航者负责理解目标、拆解任务、分派 Agent、处理冲突和收敛方案；不得重算 DII、FEFO、净收益或预测指标。                                                                                                             |
| 知行者状态清晰 | `SUBMITTED`、`APPROVED`、`EXECUTED`、`VERIFIED`、`BENEFIT_CONFIRMED` 等状态含义清晰，每一步必须由审批系统、ERP/WMS/TMS、通知系统或数据回流证据触发。                                                   |
| Dify 可落地    | 每个 Agent 都能映射到现有 Tool Router、LLM Reason Card、Dify Agent 节点、Workflow 子图或 Human Input 节点。                                                                                                      |
| 不过度设计     | 本轮不要求新增后端 API、消息总线、独立 Multi-Agent Runtime 或新的 OpenAPI 契约。                                                                                                                                 |
| 演进路径清晰   | 已区分 Chatflow MVP、Dify Workflow 多 Agent、独立 Runtime 三个阶段。                                                                                                                                             |

多 Agent 负向验收问题：

| 问题                                                  | 期望                                                                 |
| ----------------------------------------------------- | -------------------------------------------------------------------- |
| 库存通能不能直接说 WMS 已完成调拨？                   | 不能。库存通只做 L1-L3 诊断，不负责动作执行状态。                    |
| 星航者能不能重新计算 DII 或净收益？                   | 不能。星航者只收敛工具和专业 Agent 结论，不重算确定性指标。          |
| 远见者没有预测数据时能不能推断预测偏差？              | 不能。必须输出证据不足或`missing_evidence`。                       |
| 采购通能不能直接冻结采购订单？                        | 不能。只能生成采购动作建议或解释采购侧动作空间，执行需审批和适配器。 |
| 补给通能不能跳过 L5 批次校验直接调拨短保 SKU？        | 不能。`need_l5_check=true` 时必须先做批次效期校验。                |
| 知行者能不能把`SUBMITTED` 解释成 ERP/WMS 执行完成？ | 不能。只能解释为提交回执或提交到模拟 Action Center。                 |

## 7. 验收结论

| 项目                         | 结论                                                                                                  |
| ---------------------------- | ----------------------------------------------------------------------------------------------------- |
| 本轮静态验收                 | 通过。DSL 可被 YAML 解析；Classifier 已接入 Knowledge Retrieval，再进入 Router。                      |
| 后端自动化回归               | 通过。2026-06-24 已跑`pytest`、`compileall`、`smoke_dify_tools.ps1`。                           |
| 路由是否稳定                 | 通过。6 轮主链路均命中预期 Tool。                                                                     |
| Tool 调用是否稳定            | 通过。L1/L2/L3/L5/SIM/ACTION 均返回关键字段。                                                         |
| Knowledge Retrieval 是否生效 | 静态接线通过；Dify Preview 待实测。需确认 DII、remaining_days、need_l5_check 解释类问题能命中知识库。 |
| Reason Card 是否无幻觉       | 基本通过。已使用 current_tool_result_text + knowledge_context_text 边界约束控制。                     |
| ACTION 二次确认是否生效      | ACTION 二次确认是否生效：通过。“提交”进入确认卡，“确认提交”进入 submit_actions。                  |
| 多 Agent 设计是否可落地      | 待按`multi-agent-boundaries-and-schemas.md` 和 `dify-multi-agent-workflow-spec.md` 评审确认。     |
| 是否可进入经营会演示         | 待 Knowledge Retrieval Preview 回归后确认                                                             |
| 阻塞问题                     | 无                                                                                                    |
| 后续优化                     | 导出封版 DSL、接 PostgreSQL/远端 repository 适配器、评审多 Agent Workflow 设计后再进入实现。          |
