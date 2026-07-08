# Tag / Edge 端点与命名标准

本文档定义 NebulaGraph 本体 schema 的命名和端点一致性标准。后续 DDL 应从这里派生，而不是直接照搬 Excel 或物理表字段。

## 命名标准

| 类型 | 规则 | 示例 |
| --- | --- | --- |
| Tag | PascalCase，使用业务实体单数名 | `SKU`, `Warehouse`, `TransferInTransit` |
| Edge | UPPER_SNAKE_CASE，使用稳定业务谓词 | `INV_BELONGS_TO_SKU`, `WAREHOUSE_SERVES_STORE` |
| VID | `{tenant_id}:{Tag}:{natural_key}` | `T001:SKU:SKU_APPLE_001` |
| 物理表 | 保留源系统 snake_case 命名 | `ds_inventory_onhand_rt` |
| 属性 | NebulaGraph 内使用 lower_snake_case | `onhand_qty`, `snapshot_time` |

## 通用属性

所有业务 Tag 和业务 Edge 建议保留以下上下文字段：

| 属性 | 类型 | 说明 |
| --- | --- | --- |
| `tenant_id` | `string` | 租户隔离 |
| `snapshot_id` | `string` | 快照版本 |
| `branch_id` | `string` | 沙箱分支，不使用 `int` |
| `updated_at` | `datetime` | 数据更新时间 |

对于事实类 Tag，例如 `OnhandInventory`、`DemandForecast`、`PurchaseOrder`，必须额外明确 `snapshot_time`、`effective_date`、`valid_from` 或 `valid_to` 中至少一种时间口径。

## 对象别名标准

| Excel / 当前代码名称 | 标准图谱 Tag | 处理方式 |
| --- | --- | --- |
| `OrgWarehouse` | `Organization` / `Region` / `Warehouse` | 拆分为独立组织层级 Tag，不再混成一个大 Tag |
| `Lot` | `BatchLot` | 使用 `BatchLot`，保留 `Lot` 作为导入别名 |
| `OpenPurchaseOrder` | `PurchaseOrder` | 使用标准采购单 Tag，属性中用 `po_status` 表示 open/closed |
| `OpenSalesOrder` | `SalesOrder` | 使用标准销售单 Tag，属性中用 `so_status` 表示 open/closed |
| `QualityFreeze` | `QualityLock` | 使用物理表和关系表更一致的 `QualityLock` |
| `SKU_Cost` | `SKUCost` | 成本主数据独立建模；汇总财务口径进入 `CostFinance` |
| `StoreDemand` / `StoreDemandSignal` | `StoreDemandSignal` | 门店需求信号统一为 `StoreDemandSignal` |

## 端点标准表

| Edge | From Tag | To Tag | 说明 |
| --- | --- | --- | --- |
| `ORG_HAS_REGION` | `Organization` | `Region` | 组织包含区域 |
| `REGION_HAS_WAREHOUSE` | `Region` | `Warehouse` | 区域包含仓库 |
| `WAREHOUSE_SERVES_STORE` | `Warehouse` | `Store` | 仓服务门店 |
| `SERVICE_MAP_FOR_WAREHOUSE` | `WarehouseStoreServiceMap` | `Warehouse` | 服务关系归属仓库 |
| `SERVICE_MAP_FOR_STORE` | `WarehouseStoreServiceMap` | `Store` | 服务关系归属门店 |
| `CAT_HAS_CHILD_CAT` | `ProductCategory` | `ProductCategory` | 品类层级 |
| `CAT_HAS_SKU` | `ProductCategory` | `SKU` | 品类包含 SKU |
| `SKU_SUPPLIED_BY` | `SKU` | `Supplier` | SKU 供应商关系 |
| `INV_BELONGS_TO_SKU` | `OnhandInventory` | `SKU` | 库存归属 SKU |
| `INV_LOCATED_AT_WH` | `OnhandInventory` | `Warehouse` | 库存位于仓库 |
| `INV_GOVERNED_BY_POLICY` | `OnhandInventory` | `ReplenishmentPolicy` | 库存受补货策略约束 |
| `INV_CONSISTS_OF_BATCH` | `OnhandInventory` | `BatchLot` | 库存由批次构成 |
| `INV_UPDATED_BY_TXN` | `OnhandInventory` | `InventoryTransaction` | 库存由流水更新 |
| `INV_AFFECTED_BY_PO` | `OnhandInventory` | `PurchaseOrder` | 库存受采购在途影响 |
| `INV_PREDICTED_BY_FORECAST` | `OnhandInventory` | `DemandForecast` | 库存受预测影响 |
| `INV_AFFECTED_BY_TRANSFER` | `OnhandInventory` | `TransferInTransit` | 库存受调拨在途影响 |
| `BATCH_BELONGS_TO_SKU` | `BatchLot` | `SKU` | 批次归属 SKU |
| `BATCH_LOCATED_AT_WH` | `BatchLot` | `Warehouse` | 批次位于仓库 |
| `BATCH_LOCKED_BY_QUALITY` | `BatchLot` | `QualityLock` | 批次受质量锁定 |
| `QUALITYLOCK_BELONGS_TO_SKU` | `QualityLock` | `SKU` | 质量锁定归属 SKU |
| `QUALITYLOCK_LOCATED_AT_WH` | `QualityLock` | `Warehouse` | 质量锁定位于仓库 |
| `BATCH_AVAIL_FOR_BATCH` | `BatchAvailability` | `BatchLot` | 批次可用性对应批次 |
| `BATCH_AVAIL_ADJUSTS_INV` | `BatchAvailability` | `OnhandInventory` | 批次可用性修正库存 |
| `PO_BELONGS_TO_SKU` | `PurchaseOrder` | `SKU` | 采购单订购 SKU |
| `PO_SHIPS_TO_WAREHOUSE` | `PurchaseOrder` | `Warehouse` | 采购单到货仓库 |
| `PO_FROM_SUPPLIER` | `PurchaseOrder` | `Supplier` | 采购单来源供应商 |
| `PO_CONSTRAINED_BY_CONTRACT` | `PurchaseOrder` | `SupplierContract` | 采购单受合同约束 |
| `PO_ADJUST_FOR_PO` | `POAdjustability` | `PurchaseOrder` | PO 可调整性对应采购单 |
| `PO_ADJUST_CONSTRAINED_BY_CONTRACT` | `POAdjustability` | `SupplierContract` | PO 可调整性受合同约束 |
| `FORECAST_PREDICTS_SKU` | `DemandForecast` | `SKU` | 预测对应 SKU |
| `FORECAST_SCOPED_TO_WH` | `DemandForecast` | `Warehouse` | 预测作用于仓库 |
| `STORE_INV_FOR_STORE` | `StoreInventory` | `Store` | 门店库存归属门店 |
| `STORE_INV_FOR_SKU` | `StoreInventory` | `SKU` | 门店库存对应 SKU |
| `STORE_SALES_FOR_STORE` | `StoreSales` | `Store` | 门店动销归属门店 |
| `STORE_SALES_FOR_SKU` | `StoreSales` | `SKU` | 门店动销对应 SKU |
| `STORE_SIGNAL_FOR_STORE` | `StoreDemandSignal` | `Store` | 门店需求信号归属门店 |
| `STORE_SIGNAL_FOR_SKU` | `StoreDemandSignal` | `SKU` | 门店需求信号对应 SKU |
| `STORE_SIGNAL_EVIDENCES_FORECAST` | `StoreDemandSignal` | `DemandForecast` | 门店信号佐证预测 |
| `SO_BELONGS_TO_SKU` | `SalesOrder` | `SKU` | 销售单对应 SKU |
| `SO_SHIPS_FROM_WH` | `SalesOrder` | `Warehouse` | 销售单从仓履约 |
| `SO_SERVES_STORE` | `SalesOrder` | `Store` | 销售单服务门店 |
| `INVTXN_BELONGS_TO_SKU` | `InventoryTransaction` | `SKU` | 库存流水归属 SKU |
| `INVTXN_LOCATED_AT_WH` | `InventoryTransaction` | `Warehouse` | 库存流水发生在仓库 |
| `INVTXN_AFFECTS_BATCH` | `InventoryTransaction` | `BatchLot` | 库存流水影响批次 |
| `INVTXN_FROM_PO` | `InventoryTransaction` | `PurchaseOrder` | 入库流水来源采购单 |
| `INVTXN_FULFILLS_SO` | `InventoryTransaction` | `SalesOrder` | 出库流水履约销售单 |
| `INVTXN_EXECUTES_TRANSFER` | `InventoryTransaction` | `TransferInTransit` | 流水执行调拨 |
| `TRANSFER_INTRANSIT_FOR_SKU` | `TransferInTransit` | `SKU` | 调拨在途对应 SKU |
| `TRANSFER_FROM_WH` | `TransferInTransit` | `Warehouse` | 调拨调出仓 |
| `TRANSFER_TO_WH` | `TransferInTransit` | `Warehouse` | 调拨调入仓 |
| `RISK_OCCURS_ON_WAREHOUSE` | `RiskEvent` | `Warehouse` | 风险发生在仓库 |
| `RISK_OCCURS_ON_CATEGORY` | `RiskEvent` | `ProductCategory` | 风险发生在品类 |
| `RISK_OCCURS_ON_SKU` | `RiskEvent` | `SKU` | 风险发生在 SKU |
| `RISK_OCCURS_ON_INVENTORY` | `RiskEvent` | `OnhandInventory` | 风险发生在库存 |
| `RISK_OCCURS_ON_BATCH` | `RiskEvent` | `BatchLot` | 风险发生在批次 |
| `RISK_OCCURS_ON_PO` | `RiskEvent` | `PurchaseOrder` | 风险发生在采购单 |
| `RISK_SUPPORTED_BY_EVIDENCE` | `RiskEvent` | `EvidenceChain` | 风险由证据链支撑 |
| `RISK_GENERATED_BY_AGENT` | `RiskEvent` | `AgentRunLog` | 风险由智能体运行生成 |
| `RISK_RECOMMENDS_ACTION` | `RiskEvent` | `ActionRecommendation` | 风险触发动作建议 |

## DDL 修正要求

后续重写 NebulaGraph DDL 时，需要确保：

1. 每一条 Edge 的 From/To Tag 都真实存在。
2. `branch_id` 使用 `string`，与 PostgreSQL 沙箱分支保持一致。
3. `vid_type` 建议从 `FIXED_STRING(128)` 提升到 `FIXED_STRING(256)`，避免长自然键溢出。
4. 不把大体量历史流水全部塞进图谱；图谱只承载当前态、活动态、聚合态和推理链路。
5. 所有从 Excel 迁移来的别名必须有明确 alias，不允许同一对象同时出现多个正式 Tag 名。
