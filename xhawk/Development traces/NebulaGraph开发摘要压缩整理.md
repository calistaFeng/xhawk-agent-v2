# 6、NebulaGraph 开发摘要压缩汇总整理

本文档压缩整理 `Development traces` 下与 NebulaGraph、本体投影、图查询和语义白名单相关的阶段性开发摘要，作为后续继续开发、验收和对外说明的统一入口。

## 来源文档

- `本体目录与图谱投影设计表开发摘要.md`
- `NebulaGraph标准端点DDL重写开发摘要.md`
- `NebulaGraph投影脚本ApproachA开发摘要.md`
- `NebulaGraph只读查询Adapter开发摘要.md`
- `OntologyService Context Pack封装NebulaGraph查询开发摘要.md`
- `NebulaGraphRepository主读路径P0开发摘要.md`
- `NebulaGraph库存批次成本财务投影补齐开发摘要.md`
- `本体服务层与语义层动态查询白名单计划开发摘要.md`

## 一句话结论

NebulaGraph 已完成从本体设计、标准 DDL、PostgreSQL 镜像投影、固定模板只读查询、Context Pack 封装，到可选主读路径和 API smoke 的 P0 闭环；当前默认事实源仍是 PostgreSQL，NebulaGraph 可通过 `repository_type=nebula` 作为受控主读路径验证，不允许 Agent、Dify 或 API 执行自由 nGQL。

## 阶段压缩时间线

### 1. 本体工作区与投影设计

为避免在可执行 DDL 中直接叠加设计复杂度，先建立 `ontology/` 工作区，明确 `ontology/` 负责设计资产，`db/init/` 负责运行初始化。

关键决策：

- 以 `ontology/schema/tag_edge_endpoint_standard.md` 作为 Tag/Edge 命名和端点标准。
- 以 `ontology/projection/graph_projection_design.md` 作为 PostgreSQL 物理表到图谱对象的投影设计入口。
- 将 `OrgWarehouse` 拆分为 `Organization`、`Region`、`Warehouse`、`Store`。
- `branch_id` 在图谱中统一按 `string` 处理。
- P0 图谱只承载当前态、活动态、在途、风险链路和核心主数据，不承载全量历史事实明细。

### 2. 标准端点 DDL 重写

基于端点标准重写 `db/init/nebula_ontology_schema.ngql`，从历史 Excel 对齐版收敛为标准 Tag/Edge 端点版。

主要结果：

- 图空间 VID 从 `FIXED_STRING(128)` 提升为 `FIXED_STRING(256)`。
- 业务 Tag 和 Edge 的 `branch_id` 统一为 `string`。
- 旧别名只保留在导入说明中，不作为正式 Tag 创建，例如 `Lot -> BatchLot`、`SKU_Cost -> SKUCost`、`OrgWarehouse -> Warehouse`。
- DDL 保留轻量图谱边界，面向当前态、活动态、聚合态和推理链路。
- 通过 `scripts/execute_nebula_ddl.py` 执行验证：138 条 DDL 语句成功，0 失败。
- Live schema 校验结果：29 个 Tag、59 条 Edge，DDL 与线上 schema 无缺失、无额外项。

### 3. PostgreSQL 到 NebulaGraph 投影脚本

采用 Approach A：先从 PostgreSQL 本体镜像生成 NebulaGraph nGQL 文件，再执行写入。

核心入口：

- `scripts/project_postgres_to_nebula.py`
- 输出文件：`db/generated/nebula_p0_projection.ngql`

第一批 P0 对象覆盖：

- `Organization`
- `ProductCategory`
- `SKU`
- `ReplenishmentPolicy`
- `DemandForecast`
- `PurchaseOrder`
- `TransferInTransit`
- `RiskEvent`
- `ActionRecommendation`

关键处理：

- `expected_delivery_date` 投影为 DDL 中的 `expected_arrival_date`。
- `Warehouse` 不再映射为 `OrgWarehouse`。
- `BatchLot` 不再映射为 `Lot`。
- `RiskEvent -> ActionRecommendation` 投影为 `RISK_RECOMMENDS_ACTION`。

初始真实 smoke 结果：

- 投影生成 45 个 Vertex、50 条 Edge。
- 95 条写入语句成功，0 失败。
- `ProductCategory -> SKU` 和 `RiskEvent -> ActionRecommendation` 关键路径可查。

### 4. 只读查询 Adapter

新增 `app/repository/nebula.py`，提供 `NebulaGraphQueryRepository` 作为只读图查询适配器。

能力范围：

- 固定模板查询品类到 SKU：`CategorySkuGraph`
- 固定模板查询 SKU 供应信号：`SkuSupplySignals`
- 固定模板查询风险到动作建议：`RiskActionPath`
- 返回统一节点引用：`GraphNodeRef`

新增 Graph API：

- `GET /api/v1/graph/nebula/category/{category_id}/skus`
- `GET /api/v1/graph/nebula/sku/{sku_id}/signals`
- `GET /api/v1/graph/nebula/risk/{risk_event_id}/actions`

边界：

- Adapter 只封装固定 nGQL 模板。
- API 层不接收、不拼接、不执行任意 nGQL。
- 此阶段不修改 `DiagnosisService`，也不切换默认 `repository_type`。

验证结果：

- `ruff` 通过。
- 聚焦 pytest 通过，相关测试 10 passed。
- 真实 Nebula smoke 通过，包含 adapter 级查询校验。

### 5. OntologyService Context Pack 封装

为避免上层直接消费图数据库查询结果，`NebulaGraphQueryRepository` 被收口到 `OntologyService`。

核心能力：

- `OntologyService` 支持注入可选 `NebulaGraphQueryRepository`。
- 新增 `build_nebula_context_pack()`。
- Context Pack 包含 `snapshot_id`、`context_pack_version`、`enabled`、`graph_backend`、`scenario_type`、`category_id`、`sku_ids`、`risk_event_ids`、`action_ids`、`assumptions`、`hard_constraints`、`graph_context`。
- `hard_constraints` 明确返回 `read_only_graph`、`fixed_query_templates`、`agent_must_not_execute_ngql`。

设计边界：

- Agent/API 不直接拼接或执行 nGQL。
- 当前 P0 Context Pack 只承载固定图查询结果。
- 不引入语义层动态查询 planner。

验证结果：

- `ruff` 通过。
- `pytest tests/test_nebula_adapter.py tests/test_graph_contract.py` 通过，11 passed。

### 6. NebulaGraphRepository 主读路径 P0

新增 `NebulaGraphRepository(GraphRepository)`，让业务服务可以通过统一 repository 接口验证 NebulaGraph 主读路径。

已映射 P0 Tag：

- `ProductCategory -> Category`
- `Warehouse -> Warehouse`
- `SKU + ReplenishmentPolicy -> Sku`
- `ReplenishmentPolicy -> ReplenishmentParam`
- `PurchaseOrder -> PurchaseOrder`
- `DemandForecast -> DemandForecast`

配置接入：

- `repository_type` 支持 `postgres` / `nebula`。
- `app/main.py` 可根据配置构建 `NebulaGraphRepository`。
- 默认仍为 `postgres`，避免未投影事实对象影响现有诊断链路。

验证结果：

- `ruff` 通过。
- 聚焦 pytest 19 passed。
- 完整 pytest 38 passed。

### 7. 库存、批次、成本和财务投影补齐

为让 NebulaGraph 主读路径不只停留在 P0 骨架数据，本阶段补齐库存、批次、成本、财务和门店信号相关对象。

新增或补齐投影对象：

- `OnhandInventory`
- `BatchLot`
- `SKUCost`
- `CostFinance`
- `InventoryTransaction`
- `StoreSales`
- `StoreDemandSignal`

新增库存相关关系：

- `INV_BELONGS_TO_SKU`
- `INV_LOCATED_AT_WH`
- `INV_GOVERNED_BY_POLICY`
- `INV_CONSISTS_OF_BATCH`
- `BATCH_BELONGS_TO_SKU`
- `BATCH_LOCATED_AT_WH`
- `INV_UPDATED_BY_TXN`
- `INV_PREDICTED_BY_FORECAST`
- `INV_AFFECTED_BY_PO`

当前真实投影结果：

- Vertex：115
- Edge：165
- `OnhandInventory`：21
- `BatchLot`：9
- `SKUCost`：10
- `CostFinance`：15
- `InventoryTransaction`：5
- `StoreSales`：5
- `StoreDemandSignal`：5
- NebulaGraph 写入：280 条成功，0 失败。

API 主读路径 smoke 已确认：

- `/health` 可走 `NebulaGraphRepository`。
- 可读取 `OnhandInventory`、`BatchLot`、`SKUCost`、`CostFinance`。
- L1/L5 诊断和仓库摘要可在 Nebula 主读路径下运行。
- `OnhandInventory.snapshot_time` 已修正为优先使用源 payload 时间，缺失时从 `SNAP-YYYYMMDD-*` 派生，不再保留旧 `NULL`。

### 8. 语义层动态查询白名单计划

在 DDL、投影、主读路径和 API smoke 完成后，进入本体服务层和语义查询计划阶段。该阶段仍坚持受控查询边界。

新增能力：

- `app/services/semantic_query_service.py`
- `app/schemas/semantic.py`
- `POST /api/v1/graph/semantic/query`
- `openapi-tools.yaml` 中新增 `semantic_query` operation。

白名单意图：

- `sku_supply_context`
- `warehouse_inventory_context`
- `risk_action_context`

安全约束：

- 请求 schema 不提供 SQL/nGQL 字段。
- 非法 intent 例如 `free_ngql` 会被拒绝。
- 服务端只执行白名单意图和固定模板方法。
- 响应明确返回 `agent_must_not_execute_ngql: true`、`semantic_plan_whitelist_only: true`、`no_freeform_query_text_execution: true`。

## 当前统一能力面

### 设计资产

- `ontology/README.md`：说明本体设计资产与运行初始化资产边界。
- `ontology/schema/tag_edge_endpoint_standard.md`：标准 Tag/Edge 端点来源。
- `ontology/projection/graph_projection_design.md`：物理表到图谱的投影设计入口。
- `ontology/database/postgres_object_model.md`：PostgreSQL 本体镜像边界说明。

### 运行资产

- `db/init/nebula_ontology_schema.ngql`：当前可执行 NebulaGraph DDL。
- `db/generated/nebula_p0_projection.ngql`：由 PostgreSQL 镜像生成的 P0 投影文件。
- `scripts/project_postgres_to_nebula.py`：投影生成和写入入口。
- `scripts/execute_nebula_ddl.py`：DDL 执行入口。
- `scripts/smoke_nebula_projection.py`：图结构和固定路径 smoke。
- `scripts/smoke_nebula_api.py`：API 主读路径 smoke。
- `scripts/regress_nebula_projection.py`：投影回归总入口。

### 服务和 API

- `NebulaGraphQueryRepository`：固定模板只读图关系查询。
- `NebulaGraphRepository`：实现 `GraphRepository` 的可选主读路径。
- `OntologyService.build_nebula_context_pack()`：面向 Agent/API 的 Context Pack 封装。
- `SemanticQueryService`：语义查询白名单计划层。
- Graph API：固定图查询、Context Pack、语义白名单查询。

## 必须保留的架构边界

1. 不允许 Agent、Dify、API 或前端传入自由 nGQL。
2. NebulaGraph 查询只能通过 repository、OntologyService 或 SemanticQueryService 的固定模板和白名单执行。
3. `repository_type=postgres` 仍是默认事实源；`repository_type=nebula` 是可选主读验证路径。
4. `ontology/` 是设计和 schema 资产区，`db/init/` 是运行初始化区，不要混用。
5. 旧对象名只能作为导入 alias，正式图谱 Tag 使用标准命名。
6. 后续新增对象或关系时，先更新端点标准和投影设计，再生成 DDL/投影脚本。
7. 图谱继续保持轻量化边界，不把全量历史事实流水直接塞入 NebulaGraph。

## 推荐验证入口

图谱投影相关改动优先运行：

```powershell
python scripts/regress_nebula_projection.py
```

需要拆开验证时，可按以下顺序执行：

```powershell
python scripts/project_postgres_to_nebula.py
ruff check scripts/project_postgres_to_nebula.py scripts/smoke_nebula_projection.py scripts/smoke_nebula_api.py app/api/v1/endpoints/graph.py tests/test_nebula_projection.py tests/test_graph_contract.py
pytest tests/test_nebula_projection.py tests/test_graph_contract.py tests/test_nebula_adapter.py tests/test_repository_contract.py tests/test_dify_contract.py
python scripts/project_postgres_to_nebula.py --execute
python scripts/smoke_nebula_projection.py
python scripts/smoke_nebula_api.py
python scripts/regress_nebula_projection.py
```

如果只改语义层或 API 合约，至少运行：

```powershell
pytest tests/test_semantic_query_service.py tests/test_graph_contract.py
```

## 后续建议

1. 后续所有 NebulaGraph 投影改动统一以 `scripts/regress_nebula_projection.py` 作为总回归入口。
2. 若要扩展语义查询能力，继续增加白名单 intent，不开放自由 nGQL。
3. 若后续接入 LLM intent parser，只允许 LLM 输出 `SemanticQueryRequest`，由服务端 schema 和白名单校验后执行。
4. 若后续将底层从 Docker `nebula-console` 替换为 Nebula Python client，应保持 repository 方法签名和 API 响应结构稳定。
5. 只有在投影覆盖、API smoke、Dify contract 和诊断结果长期稳定后，再考虑把默认数据源从 `postgres` 切换为 `nebula`。
