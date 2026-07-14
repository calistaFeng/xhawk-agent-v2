# NebulaGraph 生产主链路收敛开发摘要

日期：2026-07-09

## 背景

库存通 L1-L3 的企业级目标是基于图谱事实和规则进行分层诊断。此前 FastAPI 在线路径仍允许 PostgreSQL 和 NebulaGraph 两条事实链路，容易造成诊断口径、规则解释和语义推理不一致。

## 本次决策

- 生产在线事实源统一为 NebulaGraph。
- `REPOSITORY_TYPE` 默认值改为 `nebula`，并且只允许 `nebula`。
- `RULE_SOURCE` 默认值改为 `nebula`，在线规则只允许从 NebulaGraph `OntologyRule` 读取。
- PostgreSQL 只保留为 seed、staging 和 projection 工具链，不参与在线诊断。
- L1-L5、simulation、calc、语义查询和 inventory_agent 均通过 NebulaGraph 在线读事实与规则。

## 主要改动

1. `app/main.py`

   - 删除 PostgreSQL / NebulaGraph 运行时分支。
   - 直接装配 `NebulaGraphQueryRepository`、`NebulaGraphRepository` 和 `GraphRuleSource`。
2. `app/core/config.py`

   - `repository_type` 默认 `nebula`，仅允许 `nebula`。
   - `rule_source` 默认 `nebula`，仅允许 `nebula` / `graph`。
3. `app/repository/__init__.py`

   - 不再导出 `PostgresGraphRepository`，避免被在线业务误用。
   - `PostgresGraphRepository` 类保留在 `app/repository/postgres.py`，仅供投影脚本和 staging 测试直接引用。
4. NebulaGraph 库存事实增强

   - `OnhandInventory` 增加 `daily_sales_qty` 字段。
   - `project_postgres_to_nebula.py` 将 staging 中的日均动销投影到 NebulaGraph。
   - `NebulaGraphRepository.inventory_positions()` 从图谱读取 `daily_sales_qty`，修复呆滞库存和周转口径。
5. 库存关系分析增强

   - `InventoryGraphRelationService` 调拨、风险传播和仓库摘要使用企业库存水位：
     `max(ROP, safety_stock * daily_sales_qty, safety_stock)`。
   - 解决图谱中 `safety_stock` 表示安全库存天数时，跨仓调拨机会被漏判的问题。
6. 代码瘦身

   - 删除旧转发门面 `app/method_provider.py`。
   - 测试改为直接引用 `app.services.method_provider`。
7. 文档更新

   - `.env.example`
   - `docs/dify-facing-contract.md`
   - `docs/project-structure.md`
   - `docs/multi-agent-boundaries-and-schemas.md`
   - `docs/dify-demo-acceptance-checklist.md`
   - `docs/dify-canvas-node-spec.md`
   - `docs/service-startup-cheatsheet.md`
   - 认知层历史设计文档增加当前生产实现决策提示。

## 已执行真实图谱操作

- 对当前 NebulaGraph `xhawk_ontology` 执行：
  - `ALTER TAG OnhandInventory ADD (daily_sales_qty double);`
- 重新执行：
  - `python scripts/project_postgres_to_nebula.py --execute`

当前真实图谱已写入 21 条 `OnhandInventory.daily_sales_qty`。

## 验证结果

- `python scripts/smoke_nebula_projection.py`：通过。
- `python -m ruff check .`：通过。
- `python -m mypy .`：通过。
- `pytest`：94 passed。
