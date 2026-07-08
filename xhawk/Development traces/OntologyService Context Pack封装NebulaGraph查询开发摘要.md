# 7、OntologyService Context Pack 封装 NebulaGraph 查询开发摘要

## 背景

上一阶段已经完成 `NebulaGraphQueryRepository` 只读查询 adapter，但 graph API 仍能直接消费 adapter 返回对象。本阶段目标是把 NebulaGraph 固定查询收口到 `OntologyService`，让上层 Agent 和 API 消费稳定的 Context Pack，而不是直接接触图数据库查询结果或 nGQL 模板。

## 实现内容

1. 扩展 `app/services/ontology_service.py`。
   - `OntologyService` 支持注入可选 `NebulaGraphQueryRepository`。
   - 新增 `build_nebula_context_pack()`，按 `category_id`、`sku_id`、`risk_event_id` 组装 P0 Context Pack。
   - Context Pack 包含 `snapshot_id`、`context_pack_version`、`enabled`、`graph_backend`、`scenario_type`、`category_id`、`sku_ids`、`risk_event_ids`、`action_ids`、`assumptions`、`hard_constraints`、`graph_context`。
   - `hard_constraints` 明确保留只读边界：`read_only_graph`、`fixed_query_templates`、`agent_must_not_execute_ngql`。
2. 更新 `app/api/v1/endpoints/graph.py`。
   - NebulaGraph 查询端点不再直接依赖 `NebulaGraphQueryRepository`。
   - 原有顶层响应字段保持兼容，并新增 `context_pack` 给后续 Agent 使用。
3. 更新 `app/main.py`。
   - 应用启动时先创建 `NebulaGraphQueryRepository`，再注入 `OntologyService`。
   - graph router 只接收 `GraphRelationService` 和 `OntologyService`。
4. 更新 `tests/test_nebula_adapter.py`。
   - 增加 `OntologyService.build_nebula_context_pack()` 启用 Nebula adapter 的测试。
   - 增加未注入 Nebula adapter 时 `enabled=false` 的降级测试。
   - 调整 graph API fake service，验证 API 从 Context Pack 读取兼容字段。

## 设计约束

- Agent/API 不直接拼接或执行 nGQL。
- `NebulaGraphQueryRepository` 仍只封装固定查询模板。
- `DiagnosisService`、`GraphRepository`、PostgreSQL 诊断路径保持不变。
- 当前 P0 Context Pack 只承载固定图查询结果，不引入语义层动态查询 planner。

## 验证

已执行：

```powershell
ruff check app/services/ontology_service.py app/api/v1/endpoints/graph.py app/main.py tests/test_nebula_adapter.py
pytest tests/test_nebula_adapter.py tests/test_graph_contract.py
```

结果：

- ruff：通过。
- pytest：11 passed。

## 下一步

1. 为 Dify / Agent 增加明确的 Context Pack 获取入口，或将现有 Nebula graph API 纳入多 Agent workflow。
2. 继续补充固定查询模板，例如按 SKU 拉取补货策略、风险事件传播链路和候选动作上下文。
3. 在固定 Context Pack 稳定后，再进入语义层动态查询规划。
