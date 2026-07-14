# Dify 星航者库存通 Agent 节点 DSL 瘦身开发摘要

日期：2026-07-10

## 背景

库存通已经从 Dify 层的固定 `diagnose_l1`、`diagnose_l2`、`diagnose_l3` 直连工具，升级为专业 Agent 节点语义。星航者只负责识别库存域任务并路由给库存通；库存通内部再通过 `inventory_analyze` 统一入口完成事实查询、分布、对比、趋势、根因分析和 L1-L3 诊断下钻。

## 本次调整

- 更新 `dify/templates/_xHawk Starship Workflow MVP.yml`：
  - Context Pack 的库存域可用工具改为 `inventory_analyze`。
  - Planning 示例中库存通任务的 `required_tools` 改为 `inventory_analyze`。
  - 库存通节点标题改为 `Inventory Agent Node - inventory_analyze`。
  - 库存通节点请求参数改为 `InventoryAnalysisTask` 语义，保留用户原话、任务类型、筛选条件和安全约束。
- 删除旧诊断 Chatflow 模板 `dify/templates/_xHawk Supply Chain Diagnosis MVP .yml`，避免后续 Dify 导入时误用 L1/L2/L3 直连链路。
- 更新 `tests/test_dify_starship_workflow_dsl.py`，新增对库存通统一入口和旧模板删除的校验。
- 更新 Dify 相关文档，明确当前生产方向只使用星航者 Workflow 模板，旧诊断 Chatflow 不再作为 fallback。

## 当前契约

- Dify 外层库存域只暴露库存通 Agent 节点。
- 库存通 Agent 内部唯一事实工具为 `inventory_analyze`。
- `diagnose_l1`、`diagnose_l2`、`diagnose_l3` 只作为库存通后端内部诊断技能，不再作为 Dify 星航者外部路由工具。
- 星航者和库存通都不得拼接自由 SQL 或自由 nGQL，事实以 FastAPI 工具返回为准。

## 验证

- `python -c "import yaml; yaml.safe_load(open('openapi-tools.yaml', encoding='utf-8')); print('openapi yaml ok')"`
- `python -c "import yaml, pathlib; [yaml.safe_load(p.read_text(encoding='utf-8')) for p in pathlib.Path('dify/templates').glob('*.yml')]; print('dify yaml ok')"`
- `pytest tests/test_dify_starship_workflow_dsl.py tests/test_dify_contract.py tests/test_starship_agent.py tests/test_agent_registry.py`

验证结果：29 个相关测试通过，OpenAPI 与 Dify DSL 均可解析。
