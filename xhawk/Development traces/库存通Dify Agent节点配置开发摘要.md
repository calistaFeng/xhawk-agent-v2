# 库存通 Dify Agent 节点配置开发摘要

日期：2026-07-10

## 背景

库存通已从 Dify 层的 L1/L2/L3 直连工具，升级为后端统一分析入口 `inventory_analyze`。星航者负责识别库存域任务并路由给库存通，库存通内部再根据自然语言任务做分布、对比、事实查询、趋势、根因分析或 L1-L3 诊断下钻。

## 本轮调整

- 新增 `inventory_agent/prompts/analysis_agent_system.md`，作为 Dify 库存通 Agent 节点的 System Prompt。
- 新增 `docs/dify-inventory-agent-node-config.md`，沉淀 Dify 画布配置、工具白名单、请求映射、知识库绑定和验收用例。
- 新增 `dify_knowledg_retrieval/dify-knowledge-retrieval-inventory-agent.md`，用于导入 Dify Knowledge Base，解释库存通统一入口和响应字段。
- 同步更新核心 Dify 契约和多 Agent 说明，避免继续把 `diagnose_l1/l2/l3` 配成库存通 Agent 的外部工具。

## 关键决策

- Dify 库存通 Agent 节点只允许调用 `inventory_analyze`。
- L1/L2/L3 是库存通后端内部技能，不再由 Dify 画布做固定分支路由。
- NebulaGraph 仍是生产事实和规则来源；Dify Knowledge Retrieval 只做字段、指标、规则和 SOP 解释。
- 对比、分布、时间范围、多对象分析都保留在自然语言任务中，由后端 Planner 和 Executor 生成分析计划。

## 验收重点

- “当前库存总体是否异常？”、“各品类在不同仓库的分布情况”、“对比水果和蔬菜品类库存风险”、“看一下 MAT-FR-005 的 SKU 风险”等问题都应命中 `inventory_analyze`。
- 趋势或历史对比缺少时序证据时，最终回答必须保留 `missing_evidence`。
- 知识库不得覆盖工具返回事实，不得补造 SKU、仓库、批次、金额、日期或风险等级。

