# 图谱投影设计表

本文档定义从业务系统、湖仓或 PostgreSQL 镜像层投影到 NebulaGraph 的第一版规则。它用于指导后续 DDL、导入脚本、`OntologyDataService`、`GraphReasoningService` 和库存通关系分析服务的实现。

## 分层边界

| 层 | 保存内容 | 典型数据 | 说明 |
| --- | --- | --- | --- |
| 业务系统 / 湖仓 | 事实明细与历史快照 | 库存快照、销售明细、采购订单、库存流水、财务明细 | 事实数据真相来源 |
| PostgreSQL 镜像 | MVP 可测试对象和对象关系 | `aquilair_object`, `object_link` | 本地开发、接口测试、图谱投影缓冲层 |
| NebulaGraph | 业务对象、关系拓扑、风险链路 | SKU、仓库、库存、采购在途、调拨路径、风险事件 | 支持关系查询和推理 |
| Service / Agent | 数据编排和洞察生成 | 本体查询、诊断、ReasonCard | 不直接拼底层查询 |

## 入图级别

| 级别 | 含义 |
| --- | --- |
| P0 | 第一阶段必须入图，支撑当前整体库存分析、品类分析、跨仓调拨和风险传播 |
| P1 | 第二阶段入图，支撑更细的门店、质量、批次、预测解释 |
| P2 | 暂留湖仓或后续按需入图，避免图谱过重 |

## 物理表到 Tag 投影

| 物理表 / 来源 | 标准 Tag | 入图级别 | 自然键建议 | 主要投影字段 | 主要关系 |
| --- | --- | --- | --- | --- | --- |
| `ds_company_master` | `Organization` | P0 | `COMPANY_CODE` | 公司编码、名称、状态 | `ORG_HAS_REGION` |
| `ds_warehouse_master` | `Warehouse` | P0 | `WAREHOUSE_CODE` | 仓编码、名称、区域、温层、状态 | `REGION_HAS_WAREHOUSE`, `WAREHOUSE_SERVES_STORE` |
| `ds_warehouse_master.WAREHOUSE_REGION` | `Region` | P0 | `WAREHOUSE_REGION` | 区域名称、状态 | `ORG_HAS_REGION`, `REGION_HAS_WAREHOUSE` |
| `ds_sku_master` | `SKU` | P0 | `SKU_CODE` | SKU 名称、规格、单位、品类、生命周期 | `CAT_HAS_SKU`, `SKU_SUPPLIED_BY` |
| `ds_sku_master.SKU_CATEGORY_L1/L2/L3` | `ProductCategory` | P0 | `category_code_or_path` | 品类层级、路径、角色 | `CAT_HAS_CHILD_CAT`, `CAT_HAS_SKU` |
| `ds_replenishment_policy` | `ReplenishmentPolicy` | P0 | `POL_STRATEGY_CODE` | 安全库存、最大库存、ROP、订货周期、提前期 | `INV_GOVERNED_BY_POLICY` |
| `ds_inventory_onhand_rt` | `OnhandInventory` | P0 | `INV_WH_CODE + INV_SKU_CODE + snapshot_id` | 在手、可用、冻结、近效期、DII、超储/缺货指标 | `INV_BELONGS_TO_SKU`, `INV_LOCATED_AT_WH` |
| `ds_demand_forecast` | `DemandForecast` | P0 | `FC_ID` 或 `FC_CODE` | 预测数量、预测周期、版本、置信度 | `FORECAST_PREDICTS_SKU`, `FORECAST_SCOPED_TO_WH` |
| `ds_purchase_order` | `PurchaseOrder` | P0 | `PO_ORDER_NO + PO_ORDER_ITEM` | 订单数量、未收数量、预计到货、单价、状态 | `PO_BELONGS_TO_SKU`, `PO_SHIPS_TO_WAREHOUSE`, `PO_FROM_SUPPLIER` |
| `ds_transfer_intransit` | `TransferInTransit` | P0 | `TRANSFER_NO + SKU_CODE + OUT_WH_CODE + IN_WH_CODE` | 调拨数量、在途数量、发出仓、到达仓、ETA、成本 | `TRANSFER_INTRANSIT_FOR_SKU`, `TRANSFER_FROM_WH`, `TRANSFER_TO_WH` |
| `ds_batch_lot` | `BatchLot` | P1 | `BATCH_NO + SKU_CODE + WH_CODE` | 批次号、生产日期、效期、可用量、锁定量、FEFO 优先级 | `BATCH_BELONGS_TO_SKU`, `BATCH_LOCATED_AT_WH` |
| `ds_quality_lock` | `QualityLock` | P1 | `LOCK_NO` | 锁定原因、锁定数量、锁定状态、处理建议 | `QUALITYLOCK_BELONGS_TO_SKU`, `QUALITYLOCK_LOCATED_AT_WH` |
| `ds_inventory_txn` | `InventoryTransaction` | P1 | `TXN_DOC_NO + TXN_DOC_YEAR + TXN_DOC_ITEM` | 移动类型、方向、数量、金额、来源单据 | `INVTXN_BELONGS_TO_SKU`, `INVTXN_LOCATED_AT_WH` |
| `ds_sales_order` | `SalesOrder` | P1 | `SO_ORDER_NO + SO_ORDER_ITEM` | 销售数量、未发数量、请求到货、承诺发货、状态 | `SO_BELONGS_TO_SKU`, `SO_SHIPS_FROM_WH`, `SO_SERVES_STORE` |
| POS / 订单系统 | `StoreDemandSignal` | P1 | `store_id + sku_id + signal_time` | 门店需求信号、信号强度、置信度 | `STORE_SIGNAL_FOR_STORE`, `STORE_SIGNAL_FOR_SKU` |
| POS / 销售明细 | `StoreSales` | P1 | `store_id + sku_id + sales_date` | 销量、销售金额、日均销售 | `STORE_SALES_FOR_STORE`, `STORE_SALES_FOR_SKU` |
| 门店库存 | `StoreInventory` | P1 | `store_id + sku_id + snapshot_id` | 门店库存、可用量、快照日期 | `STORE_INV_FOR_STORE`, `STORE_INV_FOR_SKU` |
| `ds_sku_cost` | `SKUCost` | P1 | `COST_SKU_CODE + COST_ORG_CODE + COST_EFFECTIVE_DATE` | 标准价、移动平均价、最近采购价、币种、生效期 | 可投影到 `SKU` 或 `CostFinance` |
| 财务系统 / KPI 汇总 | `CostFinance` | P1 | `org_or_wh + sku_or_category + period` | 库存金额、资金占用、预算、预算执行率 | 支撑风险证据，不做大明细存储 |
| `ds_kpi_timeseries` | `KpiTimeSeries` | P2 | `KPI_SNAPSHOT_ID + metric_code` | 周转、DII、超储金额、缺货率等时间序列 | 默认留湖仓，必要时只投影最新摘要 |
| `ds_bom_master` | `BOM` | P2 | `BOM_CODE + BOM_VERSION` | 成品、组件、用量、损耗率、版本 | 后续制造/原料追溯时入图 |
| 诊断服务输出 | `RiskEvent` | P0 | `risk_id` 或 `evt_id` | 风险类型、等级、范围、证据、状态 | `RISK_OCCURS_ON_*`, `RISK_RECOMMENDS_ACTION` |
| Agent 运行日志 | `AgentRunLog` | P1 | `run_id` | Agent 名称、运行时间、输入任务、模型版本 | `RISK_GENERATED_BY_AGENT` |
| 证据链 | `EvidenceChain` | P1 | `evidence_id` | 证据类型、指标值、来源、置信度 | `RISK_SUPPORTED_BY_EVIDENCE` |
| 动作建议 | `ActionRecommendation` | P0 | `action_id` | 动作类型、目标数量、预期收益、状态 | `RISK_RECOMMENDS_ACTION` |

## 当前 DDL 修正重点

| 问题 | 修正方式 |
| --- | --- |
| `OrgWarehouse` 混合了承担组织、区域、仓库、门店的语义 | 拆成 `Organization`、`Region`、`Warehouse`、`Store`，必要时保留导入别名 |
| DDL 中有 `BatchLot`，Excel 对象表中有 `Lot` | 标准 Tag 使用 `BatchLot`，导入时把 `Lot` 映射为 `BatchLot` |
| DDL 中有 `PurchaseOrder` / `SalesOrder`，Excel 对象表中有 `OpenPurchaseOrder` / `OpenSalesOrder` | 标准 Tag 使用 `PurchaseOrder` / `SalesOrder`，用状态字段表示 open/closed |
| Edge 引用了不存在的端点对象 | 按 `schema/tag_edge_endpoint_standard.md` 补齐 Tag |
| `branch_id int` 与 PostgreSQL UUID/字符串分支模型不一致 | 改为 `branch_id string` |
| 全量历史流水直接入图会导致图谱过重 | P0 只投影当前态、活动态、打开订单、在途调拨和风险链路 |

## Agent 查询视角

以“当前水果品类库存分析”为例：

1. Agent 查询 `ProductCategory -> SKU`，确定水果品类下的 SKU 范围。
2. 沿 `SKU <- INV_BELONGS_TO_SKU - OnhandInventory - INV_LOCATED_AT_WH -> Warehouse` 获取库存空间分布。
3. 沿 `OnhandInventory -> DemandForecast / PurchaseOrder / TransferInTransit` 补充预测、采购在途和调拨在途。
4. 事实金额、DII、周转等数值仍由湖仓或 MethodProvider 计算。
5. Graph 负责解释“为什么”和“关系路径”，不负责保存所有事实明细。

## 后续开发顺序

1. 根据本文档重写 NebulaGraph DDL。
2. 为 `aquilair_object` 和 `object_link` 增加投影脚本，生成 Vertex / Edge 写入语句。
3. 新增或扩展 `NebulaGraphQueryRepository`，避免把 nGQL 写入 `DiagnosisService`。
4. 将 `InventoryGraphRelationService` 中仍保留的 Python 内存关系分析逐步迁移为 `ontology/query` 图查询模板。
5. 用 smoke test 验证：DDL 创建、样例投影、图查询端点、Dify 工具链路。
