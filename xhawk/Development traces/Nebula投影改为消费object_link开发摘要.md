# Nebula 投影改为消费 object_link（消除重复推导）开发摘要

## 背景

`scripts/backfill_object_links.py` 已经从 `aquilair_object` 外键推导出 7 种关系边（`CAT_HAS_SKU`、`INV_BELONGS_TO_SKU`、`INV_LOCATED_AT_WH`、`BATCH_BELONGS_TO_SKU`、`BATCH_LOCATED_AT_WH`、`INV_CONSISTS_OF_BATCH`、`PO_BELONGS_TO_SKU`）并写入 PostgreSQL `object_link` 表。但 `scripts/project_postgres_to_nebula.py`（Nebula 投影脚本）此前完全独立地直接从 `aquilair_object` 外键重新推导了同名的 7 种边，从未读取 `object_link` 表——两处逻辑重复实现，违反 DRY：以后关系推导规则变化需要同时改两处，容易漏改。用户发现该问题（"object_link应该要导入图谱的吧？"）后明确要求现在重构。

## 改动范围

仅涉及上述 7 种重叠边类型，其余 20 种边（`ORG_HAS_REGION`、`REGION_HAS_WAREHOUSE`、`INV_GOVERNED_BY_POLICY`、`FORECAST_PREDICTS_SKU`、`FORECAST_SCOPED_TO_WH`、`INV_PREDICTED_BY_FORECAST`、`PO_SHIPS_TO_WAREHOUSE`、`INV_AFFECTED_BY_PO`、`TRANSFER_INTRANSIT_FOR_SKU`、`TRANSFER_FROM_WH`、`TRANSFER_TO_WH`、`RISK_OCCURS_ON_*`、`RISK_RECOMMENDS_ACTION`、`INVTXN_*`、`INV_UPDATED_BY_TXN`、`STORE_SALES_FOR_SKU`、`STORE_SIGNAL_FOR_SKU`）及所有顶点构造逻辑未受影响。

## 实现内容

- `scripts/project_postgres_to_nebula.py`：
  - 新增 `vertex_by_key: dict[tuple[str, str], Vertex]`，在 ProductCategory、SKU、OrgWarehouse、OnhandInventory、Lot、PurchaseOrder 6 类顶点构造循环中，按 `(row.object_type, row.pk_biz)` 业务键（与 `ObjectLinkRef` 语义一致，均为原始字面量 `object_type`，非 `standardize_ontology_tag` 转换后的 Nebula Tag 名）记录已构造的 `Vertex`。
  - 删除 7 种边原有的内联外键推导代码块，改为在全部相关顶点构造完成后，实例化 `PostgresGraphRepository`（复用其已有的 `object_links()` 方法，不新建查询逻辑），按 `link_types=OBJECT_LINK_EDGE_TYPES`（复用 `backfill_object_links.LINK_TYPES`，不重复定义列表）读取 `object_link` 表，通过 `vertex_by_key` 解析出起止顶点后追加边。
  - 新增 `_OBJECT_LINK_EDGE_PROPS` 模块级分发表：由于 `object_link.properties` 始终为空字典，7 种边的属性（如 `INV_BELONGS_TO_SKU` 的 `inventory_type`/`snapshot_time`、`PO_BELONGS_TO_SKU` 的 `po_qty`/`open_qty`/`expected_arrival_date` 等）继续从顶点 `.props` 取值，字段来源与重构前逐字段对齐，未增删字段；`INV_CONSISTS_OF_BATCH` 的属性沿用原逻辑取自 "to" 端（BatchLot 顶点）而非 "from" 端。
  - 模块文档字符串补充依赖说明：运行本脚本前必须先执行 `backfill_object_links.py`，否则这 7 种边不会产出。
- `scripts/regress_nebula_projection.py`：在投影写入步骤前，无条件新增 `backfill_object_links.py` 回填步骤（不受 `--seed`/`--ddl` 开关影响）。
- `tests/test_nebula_projection.py`：
  - 复用 `backfill_object_links._derive_links` 对 fixture 对象计算 `object_link` 行并插入，保证测试数据和真实回填逻辑一致。
  - 新增 `test_project_postgres_to_nebula_skips_object_link_edges_when_table_empty`：`object_link` 表为空时，断言 7 种边类型全部缺失，证明重构后不存在静默 fallback 到旧的外键推导逻辑。

## 关键边界

- `object_link` 表的读取只在这 7 种重叠边类型上生效，不影响其余 20 种边或任何顶点构造逻辑。
- 未新增 Nebula DDL、未新增 `GraphRepository` 抽象方法，`PostgresGraphRepository.object_links()` 原样复用。
- Nebula 侧读路径（`NebulaGraphRepository`/`NebulaQueryRepository`）不感知本次改动，仍按既定 Tag/Edge Schema 读取投影结果。

## 验证结果

```bash
cd xhawk
python -m pytest tests -v          # 85 passed
python -m ruff check app scripts tests   # 无新增问题（execute_nebula_ddl.py 的 1 个既有 I001 与本次改动无关，未处理）
python -m mypy app                 # Success: no issues found in 32 source files
```

实机端到端验证（PostgreSQL + NebulaGraph 均已在本地 Docker 运行）：

```bash
PYTHONIOENCODING=utf-8 python scripts/backfill_object_links.py
PYTHONIOENCODING=utf-8 python scripts/project_postgres_to_nebula.py --execute
PYTHONIOENCODING=utf-8 python scripts/smoke_nebula_projection.py
PYTHONIOENCODING=utf-8 python scripts/smoke_nebula_api.py
```

投影结果 7 种边的数量与 `object_link` 回填数量完全一致（`CAT_HAS_SKU`:10、`INV_BELONGS_TO_SKU`:21、`INV_LOCATED_AT_WH`:21、`BATCH_BELONGS_TO_SKU`:9、`BATCH_LOCATED_AT_WH`:9、`INV_CONSISTS_OF_BATCH`:9、`PO_BELONGS_TO_SKU`:6），投影执行 280 成功/0 失败；`smoke_nebula_projection.py` 中 `ProductCategory -> SKU`（即 `CAT_HAS_SKU` 遍历）等既有断言全部通过；`smoke_nebula_api.py` 验证 `repository_type=nebula` 下 API 主读路径（L1/L5 诊断、仓库摘要）正常。
