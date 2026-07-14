# Dify Knowledge Retrieval: SCM 字段说明词典

本文档用于导入 Dify Knowledge Base，帮助解释 xHawk MVP 中的 SCM 对象、字段和演示实体。它只解释字段含义，不替代工具返回事实。

## 使用边界

- 本文档中的实体和字段说明用于解释，不用于生成新的业务事实。
- 当前演示样例默认来自 `PostgresGraphRepository` 读取的 PostgreSQL realistic ontology mirror；知识库只解释字段含义，诊断事实仍以工具返回为准。NebulaGraph 是后续知识图谱/关系图谱层。
- 如果工具返回的 SKU、仓库、批次、动作 ID 与本文示例不同，以工具返回或 `current_tool_result_text` 为准。
- 如果知识库内容与 `current_tool_result_text` 冲突，以 `current_tool_result_text` 为准。
- 不要用本文档中的示例 ID、示例批次、示例日期或示例金额补造工具未返回的数据。

## 权威来源

SCM 字段说明的权威来源是：

```text
D:\documents\csv-cleaner-cli\xhawk\Guidance Document【项目指导文档】\SCM本体属性定义表.xlsx
```

该 Excel 是从外部表格工具导出的 xlsx，部分工作表使用 inline string 写入，`openpyxl` 可能只读到 `max_row=1`。如果需要程序化抽取，应直接读取 xlsx 内部 `xl/worksheets/*.xml`。

本知识库优先使用以下工作表：

| 工作表 | 用途 |
|---|---|
| `01. 对象Object` | SCM 本体对象定义。 |
| `02. 属性定义表（608更新）` | 字段/属性定义，优先于旧版 `02. 属性定义表`。 |
| `03. 关系 Link （608更新）` | 对象关系定义，优先于旧版 `03. 关系Link`。 |
| `04. 库存诊断的KPI列表` | 库存诊断 KPI 解释。 |
| `04. ActionType动作类型` | 动作类型和外部接口说明。 |
| `05. 数据物理表的定义` | ERP/WMS/SCM 物理字段来源。 |

## 本体对象映射

当前 MVP Repository 与本体对象类型的映射如下：

| Repository 对象 | 本体对象类型 | 说明 |
|---|---|---|
| `Category` | `ProductCategory` | 商品品类。 |
| `Warehouse` | `OrgWarehouse` | 组织仓库或履约仓。 |
| `Sku` | `SKU` | SKU / 物料。 |
| `InventoryPosition` | `OnhandInventory` | SKU 在仓库存水位。 |
| `BatchLot` | `Lot` | SKU 批次或批号库存。 |

Excel 中的对象定义摘录：

| 本体对象 | 主键属性 | 业务分类 | 说明 |
|---|---|---|---|
| `OrgWarehouse` | `org_wh_id` | 组织实体 | 定义集团、区域、分公司、门店、工厂和仓库等组织单元，用于区域-仓库-门店多层级库存分析。 |
| `SKU` | `sku_id` | 资产实体 | 基于 Ingredient / MDM 归一后的最小库存管理单元，是超储诊断的核心分析粒度。 |
| `ProductCategory` | `category_id` | 分类实体 | 定义 SKU 所属品类、子品类和层级结构，用于 L2 品类级超储诊断和异常品类 TOP 分析。 |
| `OnhandInventory` | `onhand_id` | 状态实体 | 表示在仓库的库存数量，即现货库存。 |
| `Lot` | `Lot_id` | 资产实体 | 记录 SKU 批次、生产日期、到期日期、剩余效期、批次库存数量和金额，用于识别超储叠加临期/过期风险。 |
| `ActionRecommendation` | `action_id` | 动作实体 | 动作建议对象，不等同于外部执行单据。 |
| `RiskEvent` | `evt_id` | 诊断实体 | 系统生成的业务异常记录。 |

> 命名注意：当前 Python 代码中的 `Warehouse` 映射到 MVP 本体对象 `OrgWarehouse`；Excel 属性表中部分字段仍以 `Warehouse` 表述仓库属性。Reason Card 可解释两者是同一仓库语义层，不要把它们写成两个已同时返回的对象。

## Category / ProductCategory

品类对象描述一组 SKU 的业务角色和库存控制参数。

| 字段 | 含义 |
|---|---|
| `category_id` | 品类 ID，例如 `CAT-FRUIT`。 |
| `name` | 品类名称，例如“水果”。 |
| `role` | 品类角色，例如 `Star`、`Watch`、`Normal`。 |
| `role_coeff` | 品类角色系数，用于修正目标周转天数。 |
| `target_turnover_days` | 品类基础目标周转天数。 |
| `max_inventory_multiplier` | 最大库存倍率，用于估算修正目标库存水位。 |

MVP 示例：

| category_id | name | role | role_coeff | target_turnover_days | max_inventory_multiplier |
|---|---|---|---:|---:|---:|
| `CAT-MEAT` | 肉类原料 | `Star` | 1.3 | 5.0 | 8.0 |
| `CAT-FRUIT` | 水果 | `Watch` | 0.8 | 4.0 | 7.0 |
| `CAT-VEG` | 蔬菜 | `Normal` | 1.0 | 3.0 | 6.0 |

Excel 字段摘录：

| 属性编码 | 属性名称 | 属性性质 | 示例 | 用途 |
|---|---|---|---|---|
| `CAT_CODE` | 品类编码 | 原生 | `CAT_FRUIT` | 对应 MVP 的 `category_id`。 |
| `CAT_NAME` | 品类名称 | 原生 | 水果 | 对应 MVP 的 `category_name` / `name`。 |
| `CAT_LEVEL` | 品类层级 | 原生 | `1` | 用于品类层级解释。 |
| `CAT_PARENT_CODE` | 父级品类编码 | 原生 | `CAT_FRESH` | 用于解释品类树，不代表当前工具一定返回。 |
| `CAT_ROLE` | 品类角色 | 原生 | `Watch` | 对应 MVP 的 `role`。 |
| `CAT_TARGET_TURNOVER_DAYS` | 品类目标周转天数 | 原生 | `4` | 对应 MVP 的 `target_turnover_days`。 |
| `CAT_INVENTORY_AMOUNT` | 品类库存金额 | 衍生 | `401237` | 与 L2 `inventory_value` 语义接近，具体值以工具返回为准。 |
| `CAT_EXCESS_AMOUNT` | 品类超储金额 | 衍生 | `170150` | 与 L2 `overstock_amount` 语义接近，具体值以工具返回为准。 |
| `CAT_DII_RATIO` | 品类 DII 指数 | 衍生 | `152.8` | 与 L2 `dii` 语义接近，工具当前口径见指标文档。 |

## Sku / SKU

SKU 对象描述具体物料或商品。

| 字段 | 含义 |
|---|---|
| `sku_id` | SKU ID，例如 `MAT-FR-005`。 |
| `name` | SKU 名称，例如“水蜜桃”。 |
| `category_id` | 所属品类 ID。 |
| `lifecycle` | 生命周期阶段，例如 `Growth`、`Maturity`、`Decline`。 |
| `lifecycle_coeff` | 生命周期系数，用于修正目标周转天数。 |
| `abc_class` | ABC 分类，A 通常为重点 SKU，C 常用于长尾识别。 |
| `is_core` | 是否核心 SKU。核心 SKU 低于安全库存会触发缺货风险。 |
| `safety_stock` | 安全库存阈值。 |
| `reorder_point` | 再订货点或补货点。 |
| `unit_cost` | 单位成本，用于估算库存金额、超储金额、调拨收益等。 |
| `shelf_life_days` | 货架期天数；短保 SKU 会引导到 L5 批次效期检查。 |

MVP 演示 SKU：

| sku_id | name | category_id | lifecycle | abc_class | is_core | unit_cost | shelf_life_days |
|---|---|---|---|---|---|---:|---:|
| `MAT-FR-005` | 水蜜桃 | `CAT-FRUIT` | `Decline` | `C` | false | 10 | 7 |

常见解释：

- `MAT-FR-005` 是当前 Dify 演示链路中用于 SKU 风险、批次效期和仿真的水蜜桃 SKU。
- `shelf_life_days=7` 表示它是短保对象，容易触发 L5 批次效期穿透。
- `abc_class=C` 表示它在当前 mock 数据中可被视为长尾或非核心对象；解释时仍应以工具返回风险为准。

Excel 字段摘录：

| 属性编码 | 属性名称 | 属性性质 | 示例 | 用途 |
|---|---|---|---|---|
| `SKU_CODE` | 物料编码 | 原生 | `500000001` | 对应 MVP 的 `sku_id`。 |
| `SKU_NAME` | 物料名称 | 原生 | 猪软骨 | 对应 MVP 的 `name`。 |
| `SKU_CATEGORY_L1` | 物料一级分类 | 原生 | 生鲜肉类 | 用于解释品类归属，不等同于当前工具已返回的 `category_id`。 |
| `SKU_CATEGORY_L2` | 物料二级分类 | 原生 | 猪副产品 | 用于解释品类层级。 |
| `SKU_SHELF_LIFE_DAYS` | 保质期天数 | 原生 | `180` | 对应 MVP 的 `shelf_life_days`。 |
| `SKU_ABC_CLASS` | ABC 分类 | 衍生 | `A` | 对应 MVP 的 `abc_class`。 |
| `SKU_LIFECYCLE_STATUS` | 物料生命周期状态 | 状态属性 | 成熟 | 对应 MVP 的 `lifecycle`。Excel 建议将其作为 SKU 属性，而不是独立生命周期对象。 |

## Warehouse / OrgWarehouse

仓库对象描述库存所在地。

| 字段 | 含义 |
|---|---|
| `warehouse_id` | 仓库 ID。 |
| `name` | 仓库名称。 |
| `region` | 区域。 |

MVP 示例：

| warehouse_id | name | region |
|---|---|---|
| `SH001` | 上海仓 | 华东 |
| `NJ001` | 南京仓 | 华东 |
| `HZ001` | 杭州仓 | 华东 |
| `SZ001` | 苏州仓 | 华东 |

Excel 字段摘录：

| 属性编码 | 属性名称 | 属性性质 | 示例 | 用途 |
|---|---|---|---|---|
| `WH_CODE` | 仓库编码 | 原生 | `1001` | 对应 MVP 的 `warehouse_id`。 |
| `WH_NAME` | 仓库名称 | 原生 | 上海浦东冷链仓库 | 对应 MVP 的 `name`。 |
| `WH_REGION_TAG` | 所属业务区域 | 原生 | 华东 | 对应 MVP 的 `region`。 |
| `WH_TEMP_TYPE` | 仓库支持温层 | 原生 | 冷链 | 用于解释温层约束；当前工具未返回时不得补造。 |

## InventoryPosition / OnhandInventory

库存位置对象描述某个 SKU 在某个仓的库存、销量和在途量。

| 字段 | 含义 |
|---|---|
| `sku_id` | SKU ID。 |
| `warehouse_id` | 仓库 ID。 |
| `qty` | 当前库存数量。 |
| `daily_sales_qty` | 日均销量。 |
| `in_transit_po_qty` | 在途采购数量，默认为 0。 |

用途：

- L2 用它聚合品类库存金额和日均销售成本。
- L3 用它计算 SKU 周转、超储和缺货。
- L4 用它比较高水位仓与低水位仓。

Excel 字段摘录：

| 属性编码 | 属性名称 | 属性性质 | 示例 | 用途 |
|---|---|---|---|---|
| `INV_EFFECTIVE_QTY` | 有效库存量 | 原生 | `43` | 与 MVP `qty` 的可用库存语义接近，具体口径以后端工具为准。 |
| `INV_ONHAND_QTY` | 账面在库量 | 原生 | `43` | 账面库存数量。 |
| `INV_AVAIL_QTY` | 可用库存量 | 衍生 | `43` | 有效库存量 - 分配锁定量。 |
| `INV_TRANSIT_AMOUNT` | 在途库存金额 | 原生 | `30000` | 在途库存数量 * 单位成本；MVP 目前只返回 `in_transit_po_qty`。 |
| `ONHAND_UNIT_COST` | 单位库存成本 | 原生 | `12.5` | 对应 MVP `unit_cost` 的金额计算语义。 |
| `ONHAND_TOTAL_COST` | 库存总成本 | 原生 | `125000` | 库存总数量 * 单位库存成本。 |

## BatchLot / Lot

批次对象描述某个 SKU 在某个仓中的批次库存和效期状态。

| 字段 | 含义 |
|---|---|
| `batch_id` | 批次 ID。 |
| `sku_id` | SKU ID。 |
| `warehouse_id` | 仓库 ID。 |
| `qty` | 批次数量。 |
| `remaining_days` | 剩余效期天数。 |
| `fefo_rank` | FEFO 排序。数字越小，通常越应优先出库。 |

MVP 水蜜桃批次示例：

| batch_id | sku_id | warehouse_id | qty | remaining_days | fefo_rank |
|---|---|---|---:|---:|---:|
| `BATCH-PEACH-001` | `MAT-FR-005` | `SH001` | 230 | 2 | 1 |
| `BATCH-PEACH-002` | `MAT-FR-005` | `SH001` | 580 | 4 | 2 |
| `BATCH-PEACH-003` | `MAT-FR-005` | `NJ001` | 250 | 3 | 1 |

解释注意：

- 如果工具只返回 `remaining_days`，不要换算成具体到期日期。
- 如果工具没有返回某个 `batch_id`，不要从示例中补造。

Excel 批次语义摘录：

| 关系或字段 | 含义 | 使用边界 |
|---|---|---|
| `Lot` / `BatchLot` | 批次效期对象，记录生产日期、到期日期、剩余效期、批次库存数量和金额。 | 当前 MVP 工具只稳定返回 `batch_id`、`remaining_days`、`fefo_rank` 等字段时，不要补造生产日期或到期日期。 |
| `BATCH_BELONGS_TO_SKU` | 批次归属于 SKU。 | 用于解释 L5 为什么以 SKU 过滤批次。 |
| `BATCH_LOCATED_AT_WH` | 批次位于仓库。 | 用于解释 L5 为什么可按仓库过滤。 |

## RiskEvent

风险事件对象描述诊断发现的问题。

| 字段 | 含义 |
|---|---|
| `risk_event_id` | 风险事件 ID。 |
| `severity` | 风险等级：`P0`、`P1`、`P2`、`P3`。 |
| `risk_type` | 风险类型，例如 `StructuralImbalance`、`SKU_OVERSTOCK`。 |
| `target_type` | 风险对象类型：`GLOBAL`、`CATEGORY`、`SKU`、`WAREHOUSE`、`BATCH`。 |
| `target_id` | 风险对象 ID。 |
| `title` | 风险标题。 |
| `evidence` | 证据项列表。 |
| `suggested_next_step` | 建议下一步。 |
| `write_back_required` | 是否需要回写或进入动作流程。 |

解释注意：

- 风险等级和风险类型必须引用工具返回原值。
- 不要把 `P0` 改写成 `P2`，也不要把 `SKU_OVERSTOCK` 改写成缺货风险。

## EvidenceItem

证据项解释风险判断的指标和口径。

| 字段 | 含义 |
|---|---|
| `metric` | 指标名，例如 `global_dii`、`overstock_value`。 |
| `value` | 指标值。 |
| `explanation` | 指标解释。 |

如果工具返回 `evidence`，Reason Card 应优先引用其中的 `metric`、`value` 和 `explanation`。

## ActionRecommendation

动作建议对象描述系统建议执行或审批的动作。

| 字段 | 含义 |
|---|---|
| `action_id` | 动作 ID。 |
| `action_type` | 动作类型，例如 `ACT_TRANSFER`、`ACT_PROMO_TASK`。 |
| `severity` | 动作关联风险等级。 |
| `title` | 动作标题。 |
| `target` | 动作目标对象和参数。 |
| `expected_impact` | 预期影响，例如风险削减值、净收益、回收价值。 |
| `requires_human_approval` | 是否需要人工审批。 |
| `source_risk_event_id` | 来源风险事件 ID。 |
| `status` | 动作状态，默认 `GENERATED`。 |

解释注意：

- `requires_human_approval=true` 时，必须提示人工确认。
- 未经确认不得直接提交动作。

## TransferPlan

调拨方案对象描述仓间补位建议。

| 字段 | 含义 |
|---|---|
| `plan_id` | 调拨计划 ID。 |
| `sku_id` | SKU ID。 |
| `sku_name` | SKU 名称。 |
| `from_warehouse_id` | 调出仓。 |
| `to_warehouse_id` | 调入仓。 |
| `quantity` | 建议调拨数量。 |
| `net_benefit` | 调拨净收益。 |
| `hours_to_complete` | 预计完成小时数。 |
| `checks` | 调拨前置检查项。 |
| `need_l5_check` | 是否需要 L5 批次效期检查。 |

## BatchCorrection

批次修正建议对象描述 L5 输出的批次级建议。

| 字段 | 含义 |
|---|---|
| `correction_id` | 修正建议 ID。 |
| `sku_id` | SKU ID。 |
| `warehouse_id` | 仓库 ID。 |
| `batch_id` | 批次 ID。 |
| `action` | 批次动作：`TRANSFER_WHITELIST`、`PROMOTION`、`WRITE_OFF_RISK`、`FEFO_WARNING`。 |
| `remaining_days` | 剩余效期天数。 |
| `sell_through_probability` | 售完概率。 |
| `expected_loss_qty` | 预计损耗数量。 |
| `recommendation` | 具体处置建议。 |

## SimulationResponse

仿真响应对象描述方案对比结果。

| 字段 | 含义 |
|---|---|
| `simulation_id` | 仿真 ID。 |
| `snapshot_id` | 快照 ID。 |
| `scenario_type` | 仿真类型。 |
| `recommendation` | 工具生成的推荐方案。 |
| `comparison_table` | 方案对比表。 |
| `result_json` | 仿真中间结果和假设。 |
| `write_back_target` | 回写目标，默认 `ds_simulation_run`。 |
| `status` | 仿真状态，默认 `DRAFT`。 |

## SubmitActionResponse

动作提交响应对象描述提交结果。

| 字段 | 含义 |
|---|---|
| `submitted_count` | 已提交动作数量。 |
| `action_receipts` | 动作回执列表。 |
| `next_step` | 后续步骤。 |

`action_receipts[].status=SUBMITTED` 表示动作已经提交到模拟 Action Center，不代表业务系统已执行完成。

## SCM 关系定义摘录

以下关系来自 `03. 关系 Link （608更新）`，只用于解释本体拓扑，不代表当前工具一定返回关系边。

| 关系编码 | 源对象 | 目标对象 | 谓词 | 说明 |
|---|---|---|---|---|
| `CAT_HAS_CHILD_CAT` | `ProductCategory` | `ProductCategory` | `hasChildCategory` | 品类层级关系，用于 L1 全局品类机会和 L2 仓内品类结构分析。 |
| `CAT_HAS_SKU` | `ProductCategory` | `SKU` | `hasSKU` | 品类包含 SKU，是品类机会排序和品类结构分析基础关系。 |
| `INV_BELONGS_TO_SKU` | `OnhandInventory` | `SKU` | `belongsTo` | 库存状态对象归属于 SKU，是 SKU 库存水位、超储、缺货、DII 计算基础关系。 |
| `INV_LOCATED_AT_WH` | `OnhandInventory` | `Warehouse` | `locatedAt` | 库存状态对象位于某仓库，是仓级货盘、仓间分布和调拨候选分析基础关系。 |
| `INV_CONSISTS_OF_BATCH` | `OnhandInventory` | `BatchLot` | `consistsOf` | SKU×仓库存由一个或多个批次构成，用于从账面库存下钻到批次真实可用性。 |
| `BATCH_BELONGS_TO_SKU` | `BatchLot` | `SKU` | `belongsTo` | 批次归属于 SKU，是 L5 批次效期穿透、FEFO 和报损预测基础关系。 |
| `BATCH_LOCATED_AT_WH` | `BatchLot` | `Warehouse` | `locatedAt` | 批次当前位于某仓，用于仓内批次、调拨前效期校验和 FEFO 出库检查。 |
| `BATCH_AVAIL_ADJUSTS_INV` | `BatchAvailability` | `OnhandInventory` | `adjustsInventory` | 批次真实可用性修正 SKU×仓库存的账面可用量。 |
| `PO_BELONGS_TO_SKU` | `PurchaseOrder` | `SKU` | `ordersSKU` | 采购订单行订购某 SKU，是在途供应和采购调整分析基础关系。 |

## 库存诊断 KPI 摘录

以下 KPI 来自 `04. 库存诊断的KPI列表`。当前 MVP 只实现其中一部分近似口径；回答必须以工具返回为准。

| KPI 代码 | 名称 | 依赖对象 | 用途 |
|---|---|---|---|
| `INV-CA-004` | 库存元天 IDD（资金占用） | 在手库存、成本与财务 | 衡量超储 SKU 占用了多少资金、占用了多久。 |
| `INV-TO-008` | SKU 库存周转天数（仅 A 类） | 品类分类、在手库存、销售/耗用数据 | 判断高库存是否危险；库存金额高且周转天数偏大时，可能是超储 SKU。 |
| `INV-ST-001` | ABC 库存分类-产成品 | 在手库存、成本与财务 | 用于识别哪些 SKU 更值得重点分析。 |
| `INV-ST-009` | 厂/仓/店库存结构占比 | 组织与仓库、在手库存、成本与财务、品类分类 | 判断超储是否是局部分布问题。 |
| `INV-DM-001` | 缺货分析 | 在手库存、采购与在途、销售与在途 | 判断是否存在“部分 SKU 超储、另一些 SKU 缺货”的结构性失衡。 |
| `INV-SL-002` | 近效期库存金额 | 在手库存、批次效期、成本与财务 | 识别短保高风险，临期/过期/报废金额需通过批次数据确认。 |

当前实现状态：`INV-SL-002`（近效期库存金额）对应 `near_expiry_amount`/`total_near_expiry_amount`，`INV-ST-001`（ABC 库存分类）对应 `abc_breakdown`/`abc_class_a_share`/`abc_class_b_share`/`abc_class_c_share`，均已在 L1/L2 响应和 `/api/v1/calc/*` 端点中实现；呆滞库存金额（`dead_stock_amount`/`total_dead_stock_amount`）未在原 KPI 列表中单列，但作为同批次补齐的近似口径已实现，具体公式见指标文档。

## ActionType 摘录

以下动作来自 `04. ActionType动作类型`，用于解释动作类型语义。当前工具返回的 `action_type`、`action_id`、状态和回执仍以 FastAPI 结果为准。

| 动作编码 | 动作名称 | 目标对象 | 物理接口 | 说明 |
|---|---|---|---|---|
| `ACT_PROMO_TASK` | 生成促销任务 | `Inventory` | `PROMO_API_CREATE` | 为临期或售完概率不足的库存创建促销清仓任务。 |
| `ACT_STOP_PO` | 停采 | `PurchaseOrder` | `SCM_API_PO_FREEZE` | 将未执行采购订单行冻结；当前 MVP 只生成建议，不直接执行 ERP/SCM。 |
| `ACT_REDUCE_PO` | 减采 | `PurchaseOrder` | `SCM_API_PO_MODIFY` | 调整采购订单行数量；需要人工确认。 |
| `ACT_TRANSFER` | 生成常规调拨 | `TransferOrder` | `TMS_API_TO_CREATE` | 生成仓间调拨方案；当前 MVP 只提交模拟 Action Center 回执。 |
| `ACT_EXPIRY_ADJ` | 临期不可用修正 | `BatchInventory` | `WMS_API_BATCH_UPDATE` | 将临期不可用量修正为不可售或不可调。 |
| `ACT_BATCH_ADJ` | 批次修正回传 | `Inventory` | `INV_API_BATCH_SYNC` | 将批次修正后的可用量回传更新 SKU×仓级可用库存。 |
| `ACT_EXEC_TO` | 确认调拨 | `Inventory` | `WMS_API_TO_CREATE` | 审批通过后向 WMS 写入正式调拨指令；不属于当前第一版演示入口。 |

## 物理表字段来源摘录

`05. 数据物理表的定义` 给出了真实数据接入时的物理来源。当前 MVP 不直接读这些物理表；后续由 `RemoteOntologyRepository` 接入。

| 物理表 | 关键字段 | 示例来源 | 本体/工具语义 |
|---|---|---|---|
| 物料主数据 | `SKU_CODE`、`SKU_NAME`、`SKU_STATUS` | SAP `MARA-MATNR`、`MAKT-MAKTX` | 水合为 SKU 主数据。 |
| 仓库/DC 主数据 | 仓库编码、仓库名称、区域、温层 | ERP 或手工维护 | 水合为 Warehouse / OrgWarehouse。 |
| 在手库存（实时） | `SKU_CODE`、仓库、库存数量 | SAP `MARD-MATNR` 等 | 水合为 OnhandInventory。 |
| 批次信息 | `SKU_CODE`、批次、效期字段 | SAP `MCHB-MATNR` 等 | 水合为 Lot / BatchLot。 |
| 采购订单 | `SKU_CODE`、采购数量、预计到货 | SAP `EKPO-MATNR` | 用于在途供应、停采、减采分析。 |
| 销售订单 / 销售出库 | `SKU_CODE`、需求量、出库数量 | SAP `VBAP-MATNR`、`MSEG-MATNR` | 用于日均销量、需求校验和周转口径。 |

## MVP 演示实体速查

| 名称 | ID | 类型 | 用途 |
|---|---|---|---|
| 肉类原料 | `CAT-MEAT` | Category | 品类诊断示例。 |
| 水果 | `CAT-FRUIT` | Category | 主演示品类。 |
| 蔬菜 | `CAT-VEG` | Category | TOP 风险品类示例。 |
| 水蜜桃 | `MAT-FR-005` | SKU | 主演示 SKU，用于 L3、L5、SIM。 |
| 上海仓 | `SH001` | Warehouse | 水蜜桃批次和库存示例仓。 |
| 南京仓 | `NJ001` | Warehouse | 水蜜桃批次和库存示例仓。 |
| 杭州仓 | `HZ001` | Warehouse | 仓库示例。 |
| 苏州仓 | `SZ001` | Warehouse | 仓库示例。 |
| 水蜜桃批次 1 | `BATCH-PEACH-001` | BatchLot | L5 批次效期示例。 |
| 水蜜桃批次 2 | `BATCH-PEACH-002` | BatchLot | L5 批次效期示例。 |
| 水蜜桃批次 3 | `BATCH-PEACH-003` | BatchLot | L5 批次效期示例。 |

## 解释模板

### 用户问“这个字段是什么意思？”

回答时应说明：

1. 字段所属对象。
2. 字段含义。
3. 在 L1-L5 哪个层级中使用。
4. 当前值仍以工具返回为准。

### 用户问“为什么要这样建议？”

回答时应优先引用：

1. 当前工具返回的 `risk_events`。
2. 当前工具返回的 `evidence`。
3. 当前工具返回的 `action_recommendations` 或 `corrections`。
4. 本知识库中的规则解释。

### 用户问“能不能直接执行？”

回答时必须说明：

- 涉及调拨、促销、停采、参数调整、ERP/WMS 指令时需要人工确认。
- `submit_actions` 返回 `SUBMITTED` 只代表提交回执，不代表业务执行完成。
