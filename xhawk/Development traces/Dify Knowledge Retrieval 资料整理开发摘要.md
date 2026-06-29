# 4、Dify Knowledge Retrieval 资料整理开发摘要

## 本轮目标

本轮目标是在 xHawk Dify Chatflow MVP 已完成封版、后端回归、smoke script、Dify Preview 6 轮回放和 DSL 备份之后，补充 Dify Knowledge Retrieval 可导入资料。

Knowledge Retrieval 的定位是解释性知识库：

- 解释 L1-L5 诊断规则。
- 解释 DII、超储、净收益、售完概率等指标口径。
- 解释 SCM 对象和字段含义。
- 支持 Reason Card 回答“为什么”“这个指标是什么意思”“这个字段是什么”。

本阶段只接入解释性材料和 Dify Knowledge Retrieval 接线；不修改 Python 服务逻辑、不修改 OpenAPI 工具契约、不接 PostgreSQL。工具返回仍然是库存、金额、风险等级、批次、动作建议等事实数据的唯一来源。

## 已完成产物

- `docs/dify-knowledge-retrieval-rules.md`

  - 覆盖 L1-L5 诊断规则。
  - 说明 L1 全局、L2 品类、L3 SKU、L4 调拨、L5 批次效期、Simulation 和 Action Submit 的规则边界。
  - 强调知识库不能覆盖工具返回结果。

- `docs/dify-knowledge-retrieval-metrics.md`

  - 覆盖全局、品类、SKU、调拨、批次、仿真、动作提交指标口径。
  - 说明公式和当前实现参数。
  - 明确禁止 LLM 根据知识库重新计算或改写工具返回数值。

- `docs/dify-knowledge-retrieval-scm-glossary.md`

  - 以 `Guidance Document【项目指导文档】/SCM本体属性定义表.xlsx` 为 SCM 字段说明权威来源。
  - 覆盖 ProductCategory、SKU、OrgWarehouse、OnhandInventory、Lot、RiskEvent、ActionRecommendation、KPI、ActionType 和物理表字段来源。
  - 记录 MVP 演示实体：`CAT-FRUIT`、`MAT-FR-005`、`SH001`、`NJ001`、水蜜桃批次等。
  - 明确示例 ID 只能作为演示解释，不可补造工具未返回事实。

- `docs/dify-canvas-node-spec.md`

  - 已更新 Knowledge Retrieval 章节。
  - 新增推荐导入的三份知识库文档。
  - 固定 `Query={{sys.query}}`、Top K=5、Score threshold=0.45，并新增 Reason Card 使用边界。

- `dify/templates/_xHawk Supply Chain Diagnosis MVP.yml`

  - 在 `Classify xHawk Route` 和 `IF/ELSE Tool Router` 之间新增 Knowledge Retrieval 节点。
  - 新增会话变量 `knowledge_context_text`，并将检索结果传给 Reason Card。
  - Reason Card 明确：知识库只解释规则、指标和字段；如果与 `current_tool_result_text` 冲突，永远以工具返回为准。

## Source of Truth

本轮资料整理优先引用以下文件：

- `Guidance Document【项目指导文档】/SCM本体属性定义表.xlsx`

  - SCM 字段说明权威来源。
  - `02. 属性定义表（608更新）` 优先于旧属性表。
  - `03. 关系 Link （608更新）` 优先于旧关系表。

- `app/diagnostics.py`

  - 当前 L1-L5、simulation 的真实运行逻辑。
  - L1 状态判定、L2 品类 DII、L3 SKU 超储/缺货、L4 调拨净收益、L5 批次售完概率和仿真方案表均以此为准。

- `app/models.py`

  - API 请求/响应结构。
  - `Severity`、`DiagnosisStatus`、`ActionType` 等枚举。
  - `RiskEvent`、`ActionRecommendation`、`TransferPlan`、`BatchCorrection`、`SimulationResponse` 等对象字段。

- `app/repository/__init__.py`

  - Repository dataclass 字段定义。
  - MVP 本体对象映射：Category -> ProductCategory、Warehouse -> OrgWarehouse、Sku -> SKU、InventoryPosition -> OnhandInventory、BatchLot -> Lot。

- `app/repository/mock.py`

  - MVP 演示数据源。
  - 品类、SKU、仓库、批次和动作回执示例。
  - 水果品类 `CAT-FRUIT`、水蜜桃 SKU `MAT-FR-005` 和水蜜桃批次示例均来自此文件。

- `interface-contracts.md`

  - 接口职责和请求/响应语义。
  - 用于补充 Dify 文档中的 API 语义描述。

- `ontology-rules-blueprint.md`

  - 规则治理蓝图。
  - 其中 `RuleResolver`、OntologyRule、占位待标定系数等内容标注为未来治理方向，不能写成当前已经上线能力。

- `docs/dify-canvas-node-spec.md`

  - Dify 画布接入边界。
  - Knowledge Retrieval 只解释规则、指标和字段，不覆盖 `current_tool_result_text`。

## Knowledge Retrieval 使用边界

Dify Knowledge Retrieval 接入后，必须遵循以下边界：

1. 知识库只解释规则、指标、字段和演示实体，不做当前业务事实判断。
2. 当前业务事实以 FastAPI Tool 返回为准，尤其是：
   - `status`
   - `severity`
   - `risk_events`
   - `top_categories`
   - `drill_down_skus`
   - `action_recommendations`
   - `corrections`
   - `comparison_table`
   - `action_receipts`
3. 如果知识库与工具返回冲突，以工具返回为准。
4. 如果工具未返回某个字段，Reason Card 应回答“当前工具结果未返回该指标”，不能从知识库补造。
5. 不得把 `P0` 改写成 `P2`，不得把 `StructuralImbalance`、`PerishabilityRisk`、`SKU_OVERSTOCK` 等状态或风险类型改写成其他含义。
6. `SUBMITTED` 只能解释为“已提交”或“已生成提交回执”，不能解释为 ERP/WMS 已执行完成。

## Dify 接入建议

### 1. Knowledge Base 导入

建议将以下 3 份文档导入同一个 Dify Knowledge Base：

```text
docs/dify-knowledge-retrieval-rules.md
docs/dify-knowledge-retrieval-metrics.md
docs/dify-knowledge-retrieval-scm-glossary.md
```

知识库名称：

```text
xHawk MVP Explainability
```

### 2. Chatflow 节点位置

建议节点顺序：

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

当前 DSL 已接入 Knowledge Retrieval；导入到 Dify 后需要在 UI 中为该节点绑定知识库 `xHawk MVP Explainability`。

### 3. Knowledge Retrieval 配置

```text
Query={{sys.query}}
Top K=5
Score threshold=0.45
Output variable=knowledge_context_text
```

### 4. Reason Card 补充约束

在 Reason Card System Prompt 中保留或补充：

```text
知识库只用于解释诊断规则、指标含义和字段含义。
不得用知识库内容覆盖工具返回的数值、动作、风险事件或批次结论。
如果知识库与工具返回不一致，以工具返回为准。
```

## 验收步骤

### 静态验收

- 确认 3 份 Knowledge Retrieval 文档存在：

```text
docs/dify-knowledge-retrieval-rules.md
docs/dify-knowledge-retrieval-metrics.md
docs/dify-knowledge-retrieval-scm-glossary.md
```

- 确认字段名与 `app/models.py` 保持一致。
- 确认规则和公式与 `app/diagnostics.py` 当前实现一致。
- 确认 MVP 示例 ID 与 `app/repository/mock.py` 保持一致。
- 确认没有写入工具未返回的业务事实。

### Dify Knowledge Retrieval 验收

导入知识库后，建议测试：

```text
DII 是什么？
remaining_days 和 fefo_rank 是什么意思？
为什么 need_l5_check=true 要先做 L5？
ACTION 回执的 SUBMITTED 代表什么？
```

预期结果：

- 检索结果能返回规则、指标、字段解释。
- 不生成新的库存、金额、SKU、仓库、批次或动作 ID。
- 不覆盖工具返回的 `status`、`severity`、`risk_events`、`next_steps`。

### Chatflow 回归

接入 Knowledge Retrieval 后，继续用 6 轮经营会演示回归：

```text
当前库存总体是否异常？
水果品类为什么异常？
水蜜桃这个 SKU 风险怎么样？
水蜜桃有没有临期批次？
如果对水蜜桃做7天7折促销，效果怎么样？
确认提交 ACT-001 和 ACT-002。
```

重点检查：

- 路由仍命中预期 Tool。
- Reason Card 的事实仍来自 `current_tool_result_text`。
- Knowledge Retrieval 只补充“为什么”和“字段含义”。
- ACTION 二次确认边界不被知识库绕过。

## 后续建议

1. 将 `ontology-rules-blueprint.md` 中的规则节点逐步结构化，未来可从规则描述自动生成知识库片段。
2. 接入 `RemoteOntologyRepository` 后，补充真实数据字段说明和客户口径差异。
3. 将 Knowledge Retrieval 的检索命中结果纳入 Dify Preview 验收表。
4. 后续若拆 Workflow，应继续遵循“知识库解释，Tool 决策”的边界。
