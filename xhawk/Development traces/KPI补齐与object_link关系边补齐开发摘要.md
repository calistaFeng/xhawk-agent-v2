# KPI 补齐与 object_link 关系边补齐开发摘要

## 背景

`CategorySummary`/`L1KeyMetric` 中长期存在三个已标注但从未实现的指标缺口：近效期金额（`near_expiry_amount`）、呆滞库存金额（`dead_stock_amount`）、ABC 分类占比（`abc_breakdown`）。三者所需的 `batch_lots`/`inventory_positions`/`skus` 数据均已存在于 `GraphRepository` 中，属于纯计算缺口，不涉及新数据源。

同时，`object_link` 关系边表在 `db/init/001_create_tables.sql` 中已建表（含索引和唯一约束），但缺少 ORM 模型、`GraphRepository` 读方法和回填数据。现有 `/api/v1/graph/*`（`GraphRelationService`/`OntologyService`/`SemanticQueryService`）已实现的调拨机会、供应链路径、风险传播等关系类查询，全部通过内存中的 Python 字典 join 计算得出，不依赖 `object_link` 表。本次补齐是**纯增量、不替代**现有关系查询逻辑，为后续 NebulaGraph 关系投影和更通用的图查询打基础。

两部分范围均由用户确认（均取推荐项）：
1. KPI 范围：仅补 `near_expiry_amount`、`dead_stock_amount`、ABC 分类占比。
2. KPI 暴露方式：同时嵌入 `CategorySummary`/`L1KeyMetric`，并新增独立 `/api/v1/calc/*` 端点。
3. object_link 范围：ORM 模型 + `GraphRepository` 读方法 + 回填脚本，不含实时写入/双向同步。

## 实现内容

### Part A：KPI 补齐

- `app/services/method_provider.py`（及 `app/method_provider.py` 兼容 re-export 层）新增 3 个纯计算函数：`calculate_near_expiry_amount`、`calculate_dead_stock_amount`、`calculate_abc_breakdown`。均为无 I/O 纯函数，签名风格对齐既有 `calculate_dii`/`calculate_transfer_net_benefit`。
- `app/rules/default_ontology_rules.json` 新增规则键 `dead_stock.max_daily_sales_qty`；`near_expiry_amount` 复用已存在的 `batch.critical_days`，未新增规则键。
- `app/schemas/diagnosis.py`：`CategorySummary` 新增 `near_expiry_amount`、`dead_stock_amount`、`abc_breakdown` 三个字段。
- `app/services/diagnostics.py`：`_category_summary()` 接入三个新计算；`_l1_key_metrics()` 新增 `total_near_expiry_amount`、`total_dead_stock_amount` 及全局 ABC 占比指标（`abc_class_a_share`/`abc_class_b_share`/`abc_class_c_share`）。
- 新增 `/api/v1/calc/near_expiry_amount`、`/api/v1/calc/dead_stock_amount`、`/api/v1/calc/abc_breakdown` 三个端点：`app/schemas/calculations.py`（请求模型）、`app/services/calculations.py`（`CalcService` 方法）、`app/api/v1/endpoints/calc.py`（路由）、`app/schemas/__init__.py`（导出）、`openapi-tools.yaml`（Dify 工具契约）均已同步。
- 测试：`tests/unit/test_method_provider.py` 补充三个纯函数的正/边界用例；`tests/test_diagnostics.py`、`tests/test_inventory_agent.py`、`tests/test_dify_contract.py` 同步验证新字段。
- 文档：`dify_knowledg_retrieval/dify-knowledge-retrieval-metrics.md`、`dify_knowledg_retrieval/dify-knowledge-retrieval-scm-glossary.md`、`docs/dify-facing-contract.md` 已补充新字段说明。

### Part B：object_link 关系边补齐

- `app/orm/ontology.py` 新增 `ObjectLink` ORM 模型，字段对齐 DDL（`link_id`/`tenant_id`/`link_type`/`from_object_id`/`to_object_id`/`properties`/`created_at`），风格与 `RiskEvent`/`ActionRecommendation` 一致，不声明 `relationship()`。
- `app/repository/__init__.py`：
  - 新增 `ObjectLinkRef` 只读 dataclass，使用业务键（`object_type` + `pk_biz`）而非数据库 UUID，便于跨 repository 消费。
  - `GraphRepository` 基类新增**非抽象**方法 `object_links(link_types=None, from_pk_biz=None, to_pk_biz=None)`，默认 `raise NotImplementedError`。刻意不用 `@abstractmethod`，避免强迫 `NebulaGraphRepository` 立即实现（Nebula 未来应使用原生图边，而非 `object_link` 镜像表）。
- `app/repository/postgres.py`：`PostgresGraphRepository` 覆写 `object_links()`，通过 `aliased(AquilairObject)` 对 `object_link` 做两次 join（`from_object_id`/`to_object_id`）解析出业务键和 `object_type`，按 `tenant_id` 过滤，支持可选的 `link_types`/`from_pk_biz`/`to_pk_biz` 过滤。
- 新增 `scripts/backfill_object_links.py`：读取 `aquilair_object` 中当前租户全部对象，按 `(object_type, pk_biz)` 建立索引，从业务外键（`category_id`/`sku_id`/`warehouse_id`）推导 7 种关系类型，delete-then-insert 幂等回填，运行方式 `python scripts/backfill_object_links.py`（需先运行 `seed_demo_ontology.py`）。
- `scripts/verify_db.py` 新增按 `link_type` 分组统计 `object_link` 行数的验证步骤（原步骤 4 沙箱分支校验顺延为步骤 5）。
- 新增 `tests/test_object_link_backfill.py`：覆盖 `_derive_links` 纯函数的 7 种关系推导、外键缺失时的安全跳过、`SKIPPED_LINK_TYPES` 的显式性，以及 `PostgresGraphRepository.object_links()` 的业务键解析与过滤参数契约测试（复用 sqlite 内存库 + 真实 ORM 插入模式）。

## 已跳过项（不编造数据源）

回填脚本明确跳过以下 2 种关系类型，运行时打印提示，不用推测数据补造：

- `CAT_HAS_CHILD_CAT`：当前 `Category` 本体对象无父子层级字段，无法推导品类树关系。
- `BATCH_AVAIL_ADJUSTS_INV`：当前无独立 `BatchAvailability` 对象类型，无法推导批次可用性修正关系。

## 关键边界

- KPI 部分不改变 L2-L5 状态判定逻辑，不新增 `GraphRepository` 抽象方法（`batch_lots`/`inventory_positions`/`skus` 均已存在）。
- `object_links()` 是纯增量读方法，不替代、不影响 `GraphRelationService`/`OntologyService`/`SemanticQueryService` 现有的内存 join 关系查询逻辑。
- 回填脚本只做只读推导 + 幂等写入，不含实时写入或双向同步；依赖 `aquilair_object` 已有数据，必须在 `seed_demo_ontology.py` 之后运行。
- `object_links()` 未被声明为抽象方法，`NebulaGraphRepository` 未受影响，无需同步实现。

## 验证命令

```powershell
python -m pytest tests -v
python -m ruff check app tests
python -m mypy app
python scripts/verify_db.py
python scripts/backfill_object_links.py
```

Dify 侧：确认新增 3 个 `/api/v1/calc/*` 端点可通过 `scripts/smoke_dify_tools.ps1` 冒烟，并确认 `openapi-tools.yaml` 可被正常解析：

```powershell
python -c "import yaml; yaml.safe_load(open('openapi-tools.yaml', encoding='utf-8'))"
```

截至本次收尾，`pytest`（84 个测试）、`ruff check`、`mypy` 均已验证通过。
