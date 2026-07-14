# 库存通 Agent 运行时模块

`inventory_agent/` 是库存诊断分析专家 Agent 的运行时模块，结构镜像 `starship_agent/`。库存通不再只是 L1/L2/L3 三个接口的集合，而是一个“通用分析计划器 + 图谱取数 + 分析算子 + L1-L3 诊断技能 + 报告输出”的 Agent 包。星航者把库存相关任务交给库存通后，库存通会自己判断要做分布、对比、事实查询、趋势还是诊断下钻。

## 模块边界

- `api/`：库存通 API，主入口是 `/api/v1/agent/inventory/analyze`；Dify 和星航者只调用这个统一入口，L1-L3 诊断作为后端内部技能由服务层编排。
- `schemas/`：`InventoryAnalysisTask`、`InventoryAnalysisPlan`、`InventoryAnalysisReport`、`InventoryAnalysisResult` 是新主契约；`InventoryDiagnosisTask`、`DiagnosisPlan`、`DiagnosisRunResult` 是内部诊断技能契约。
- `services/`：`InventoryAgentService` 负责星航者任务入口；`analysis_planner.py` 负责把自然语言任务归一成通用分析计划；`analysis_executor.py` 负责从图谱取数、执行分布/对比/事实查询/趋势/诊断算子；`diagnosis_service.py`、`l1_global.py`、`l2_root_cause.py`、`l3_sku_warehouse.py` 负责 L1-L3 企业级诊断技能。
- `prompts/`：库存通叙事生成 LLM 节点的 System Prompt。

## 通用分析流程

1. 星航者完成跨 Agent 路由后，把 `InventoryAnalysisTask` 交给 `POST /api/v1/agent/inventory/analyze`。
2. `InventoryAnalysisPlanner` 识别任务类型：`diagnosis`、`fact_query`、`comparison`、`distribution`、`trend`、`root_cause` 或 `recommendation`。
3. Planner 生成 `GraphDataRequirement` 和 `AnalysisOperator`，声明要从图谱读取什么、要执行哪些分析算子。
4. `InventoryAnalysisExecutor` 从 `NebulaGraphRepository` 读取品类、SKU、仓库、库存位置等事实，执行分布矩阵、对象对比、事实汇总、趋势基线或诊断下钻。
5. 执行结果返回 `InventoryAnalysisResult`：包含分析计划、结构化分析报告，以及可选的 L1-L3 `diagnosis_result`。

## 可覆盖的问题类型

- 分布：如“各品类在不同仓库的分布情况”，输出品类 × 仓库矩阵、库存金额占比和异常集中点。
- 对比：如“对比水果和蔬菜品类库存风险”，输出多对象指标对比、差异解释和下钻建议。
- 事实查询：如“水蜜桃现在有多少在途库存”，输出当前事实汇总。
- 趋势：如“水果过去 7 天有没有恶化”，如果图谱缺少历史快照，会在 `missing_evidence` 中说明，不编造趋势。
- 诊断：如“为什么水果库存异常”，触发 L1-L3 诊断技能并把结果并入分析报告。

## 非职责

- 不实现 L4-L5 执行动作编排；L4/L5 暂时仍由既有诊断/执行链路承接。
- 不把 Dify 知识库当事实源；生产事实和规则来自 NebulaGraph，本地知识库只解释指标、字段和操作口径。
- 不让 LLM 自由拼 nGQL；自然语言必须先进入后端语义计划和白名单图谱读取接口。
- 不做跨 Agent 任务拆解或冲突消解（那是星航者的职责）；库存通只做库存域内部分析计划和诊断下钻。
- 不直接提交调拨、促销、采购变更等动作。
- 不恢复 PostgreSQL 在线诊断链路；生产运行由 `NebulaGraphRepository` 和图谱 `OntologyRule` 提供事实与规则。

## 后续 Agent 模板

沿用 `starship_agent/README.md` 里定义的模板：

```text
<agent_name>/
  api/
  schemas/
  services/
    agent_service.py
    analysis_planner.py
    analysis_executor.py
    diagnosis_service.py
    planner.py
    executor.py
    l1_global.py
    l2_root_cause.py
    l3_sku_warehouse.py
    assemble.py
  prompts/
  README.md
```

远见者、汇聚 Agent 的对应包（`forecast_agent/`、`cognition_agent/`）后续按同样结构新增。
