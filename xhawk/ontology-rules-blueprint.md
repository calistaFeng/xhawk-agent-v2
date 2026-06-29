# 本体规则节点清单（ontology_rules 蓝图）

> 把 `app/diagnostics.py` 里硬编码的阈值/系数,搬进本体作为可治理的规则节点。
> 目标:改阈值、改折扣、改短保线,**改数据不改代码、不发版**。
> 规则的「执行逻辑」(遍历、求和、FEFO 排序、寻优)仍留在 Method Provider,**不抽**。

## 1. 原则

- **抽什么**:判定阈值、分级线、经济系数、策略参数、口径常量。
- **不抽什么**:算法过程(子图遍历、聚合、排序、概率模型的结构本身)。
- **一条规则一个事实源**:同一阈值在代码里出现多次的(如短保线 `<=10` 出现 6 处),收敛成 **1 个规则节点**,所有诊断函数引用它。

## 2. 在 NebulaGraph 里的表示

建议建一个 `OntologyRule` tag,字段:`rule_key`(主键)、`value`(JSON 字符串,兼容标量/数组/对象)、`value_type`、`scope`、`unit`、`description`、`version`、`effective_from`、`updated_by`。

- **作用域与覆盖**:默认挂 `GLOBAL` 策略节点;允许对特定 `Category` / `Sku` 建覆盖边 `(:Category)-[:OVERRIDES_RULE]->(:OntologyRule)`,Method Provider 取值时「Sku 覆盖 > Category 覆盖 > GLOBAL 默认」。
- **加载方式**:Method Provider 启动时全量加载进内存 `RuleResolver`,带 TTL 热刷新;每次诊断从 `RuleResolver.get(key, scope)` 取,**不在 nGQL 里写死**。
- **版本与审计**:`version` + `effective_from` 支持口径变更走 Runbook,可回溯「这张 ReasonCard 用的是哪版规则」。

## 3. 类型图例

`T`=阈值 · `C`=经济系数 · `K`=口径常量(结构性,通常无需业务标定) · `P`=占位待标定(当前是估算值,**上线前必须和客户口径对齐**)

---

## 4. 规则清单

### A. 品类风险分级 (Category Risk Grading)

| 规则键 | 当前值 | 类型 | 口径说明 | 归属对象 | 代码位置 |
|---|---|---|---|---|---|
| `grade.category.dii_p0` | 500 | T | DII≥此值且含短保 → P0 | Category | `diagnostics.py:601` |
| `grade.category.dii_p1` | 300 | T | DII≥此值 → P1 | Category | `diagnostics.py:603` |
| `grade.category.dii_p2` | 130 | T | DII≥此值 → P2,否则 P3 | Category | `diagnostics.py:605` |

### B. 短保与效期 (Shelf-life / Perishability)

| 规则键 | 当前值 | 类型 | 口径说明 | 归属对象 | 代码位置 |
|---|---|---|---|---|---|
| `shelf.short_life_days` | 10 | T | 短保判定线。**一处定义,6 处引用**:品类升级/动作选型/下钻方向/证据标注 | Sku | `227,244,247,522,549,601` |
| `shelf.l5_check_max_days` | 90 | T | 调拨方案是否需 L5 批次校验的门槛 | Sku | `diagnostics.py:334` |
| `batch.critical_days` | 3 | T | 批次剩余天数≤此值 → P0 促销/核销 | BatchLot | `diagnostics.py:389` |
| `batch.sellthrough_min_prob` | 0.5 | T | 售完概率<此值 → 需促销 | BatchLot | `diagnostics.py:389` |
| `batch.prob_base_turnover` | 12 | K | 售完概率估算:日均销量=qty/此值 | BatchLot | `diagnostics.py:627` |

### C. 超储与周转 (Overstock / Turnover)

| 规则键 | 当前值 | 类型 | 口径说明 | 归属对象 | 代码位置 |
|---|---|---|---|---|---|
| `overstock.severe_multiplier` | 8.0 | T | 周转天数 > target_days×此值 → P0(重度超储) | Sku | `diagnostics.py:227` |
| `turnover.no_sales_sentinel` | 999.0 | K | 日均销量=0 时的兜底周转值(结构性常量) | Sku | `205,502` |
| `dii.scale_factor` | 100 | K | DII=(实际/目标)×此值,固定比例尺 | Category | `diagnostics.py:536` |
| `longtail.abc_class` | "C" | T | ABC 分类何为长尾 | Sku | `diagnostics.py:513` |

### D. 调拨经济性 (Transfer Economics)

| 规则键 | 当前值 | 类型 | 口径说明 | 归属对象 | 代码位置 |
|---|---|---|---|---|---|
| `transfer.transport_cost_rate` | 0.04 | C+P | 运输成本 = qty × unit_cost × 此率。**需客户标定** | TransferPlan | `diagnostics.py:315` |
| `transfer.shortage_loss_rate` | 0.22 | C+P | 避免缺货损失 = qty × unit_cost × 此率。**需客户标定** | TransferPlan | `316,653` |
| `transfer.hours_nearby` | 8.0 | T | 近邻仓调拨工时(仓白名单:SH001,NJ001) | TransferPlan | `diagnostics.py:328` |
| `transfer.hours_distant` | 12.0 | T | 远程仓调拨工时 | TransferPlan | `diagnostics.py:328` |
| `transfer.nearby_warehouse_list` | ["SH001","NJ001"] | T | 近邻仓白名单 | Global | `diagnostics.py:328` |

### E. 批次处置策略 (Batch Disposition)

| 规则键 | 当前值 | 类型 | 口径说明 | 归属对象 | 代码位置 |
|---|---|---|---|---|
| `batch.clearance_days` | 2 | T | 剩余≤此天数 → 5 折清仓 | BatchLot | `diagnostics.py:634` |
| `batch.clearance_discount` | 0.5 | C | 清仓折扣 | BatchLot | `diagnostics.py:634` |
| `batch.promo_prob_threshold` | 0.3 | T | 售完概率<此值 → 7 折促销 | BatchLot | `diagnostics.py:636` |
| `batch.promo_moderate_discount` | 0.7 | C | 中度促销折扣 | BatchLot | `diagnostics.py:636` |
| `batch.promo_light_discount` | 0.9 | C | 轻度促销折扣(>0.3 概率时) | BatchLot | `diagnostics.py:638` |
| `batch.fefo_transfer_min_rank` | 2 | T | FEFO 排序>此值 → 可作调拨白名单批次 | BatchLot | `diagnostics.py:419` |

### F. 收益/损失预估系数 (Expected Impact Coefficients)

| 规则键 | 当前值 | 类型 | 口径说明 | 归属对象 | 代码位置 |
|---|---|---|---|---|---|
| `benefit.l1_drill_cash_release_rate` | 0.35 | C+P | L1 预估释放现金流 = 超储×此率。**占位待标定** | L1 | `diagnostics.py:110` |
| `benefit.l3_risk_reduction_rate` | 0.45 | C+P | L3 超储风险削减值 = 超储×此率 | L3 | `diagnostics.py:255` |
| `benefit.l5_promo_loss_reduction` | 0.4 | C+P | L5 促销后预期损耗量×此值(削减 60%) | L5 | `diagnostics.py:413` |
| `benefit.l5_recovered_value_rate` | 0.6 | C | L5 促销回收价值率 | L5 | `diagnostics.py:414` |

### G. 仿真参数 (Simulation Defaults)

| 规则键 | 当前值 | 类型 | 口径说明 | 归属对象 | 代码位置 |
|---|---|---|---|---|---|
| `sim.default_horizon_days` | 7 | T | 仿真默认时间窗口 | Simulation | `diagnostics.py:449` |
| `sim.default_discount` | 0.7 | C | 仿真默认促销折扣 | Simulation | `diagnostics.py:450` |
| `sim.loss_normalization_days` | 14 | K | 损失归一化天数(min(horizon/此值,1)) | Simulation | `diagnostics.py:456` |
| `sim.promo_recovery_max_rate` | 1.2 | K | 促销回收率上界系数 | Simulation | `diagnostics.py:457` |
| `sim.promo_recovery_cap` | 0.8 | K | 促销回收率封顶 | Simulation | `diagnostics.py:457` |
| `sim.promo_recovery_floor` | 0.1 | K | 促销回收率下限 | Simulation | `diagnostics.py:457` |
| `sim.transfer_unit_benefit` | 3200 | C+P | 单个调拨方案净收益估算(平均值)。**占位** | Simulation | `diagnostics.py:458` |

---

## 5. 关键识别

### 5.1 高频重复 → 单一事实源
- `shelf.short_life_days=10` 在代码里 **6 处**:L1 品类状态判定 / L2 证据 / L3 动作选型 / L3 下钻方向 / L3 证据 / L2 分级。目前全是硬编码 `<= 10`,抽进本体后统一引用,「改生鲜定义改一处」。

### 5.2 占位待标定(`P` 标记)
以下系数当前为拍脑袋估算,**上线前必须和客户财务/计划对齐口径**:
- `transfer.transport_cost_rate=0.04`:运输成本率,应按仓间距离分层 or 接物流系统。
- `transfer.shortage_loss_rate=0.22`:缺货损失率,应对齐财务机会成本口径。
- `benefit.*_rate`:所有收益预估系数,需历史数据拟合。
- `sim.transfer_unit_benefit=3200`:调拨平均收益,需真实执行数据回测。

### 5.3 可分层覆盖的候选
- `shelf.short_life_days`:常温/冷藏/冷冻品类可能不同,建议允许 Category 覆盖。
- `overstock.severe_multiplier`:战略品类(烟酒)容忍度高,可 Category 覆盖。
- `transfer.transport_cost_rate / hours_*`:可按「仓对」建覆盖边 `(:Warehouse)-[:ROUTE_TO {cost_rate, hours}]->(:Warehouse)`,比全局系数精准。

---

## 6. 覆盖层级(Override Hierarchy)示例

```cypher
// 默认规则(挂 GLOBAL 策略节点)
(:OntologyRule {rule_key:"shelf.short_life_days", value:"10", scope:"GLOBAL"})

// 品类覆盖
(:Category {category_id:"C001", name:"水果"})-[:OVERRIDES_RULE]->
  (:OntologyRule {rule_key:"shelf.short_life_days", value:"7", scope:"CATEGORY"})

// SKU 覆盖
(:Sku {sku_id:"SKU9001", name:"草莓"})-[:OVERRIDES_RULE]->
  (:OntologyRule {rule_key:"shelf.short_life_days", value:"3", scope:"SKU"})
```

Method Provider 查询伪代码:
```python
def get_rule(key: str, sku: Sku, category: Category) -> Any:
    if (val := rules.get_override(key, sku.sku_id, "SKU")):
        return val
    if (val := rules.get_override(key, category.category_id, "CATEGORY")):
        return val
    return rules.get_default(key, "GLOBAL")
```

---

## 7. 下一步

1. **建图空间规则 tag**:`CREATE TAG IF NOT EXISTS OntologyRule(rule_key string, value string, value_type string, scope string, unit string, description string, version int, effective_from timestamp, updated_by string);`
2. **初始化数据**:把表里所有规则导成 CSV `INSERT VERTEX OntologyRule` 批量写入,version=1。
3. **Method Provider 适配**:
   - 新增 `RuleResolver` 模块(启动加载、热刷新、作用域覆盖逻辑)。
   - 全局搜索替换:`0.04` → `rule_resolver.get("transfer.transport_cost_rate", sku, category)`。
   - 单元测试:mock `RuleResolver`,确保取值正确+作用域覆盖正确。
4. **标定占位规则**:拉客户财务/计划一起对齐 `P` 标记的系数,写进初始化 CSV。
5. **知识库注册**:每条规则的 `description` 字段拼成「计算口径」文档,灌进 Dify Knowledge Pipeline,ReasonCard 引用时可查。

---

## 8. 本文档版本

- **生成时间**:2026-06-17
- **数据源**:d:/documents/csv-cleaner-cli/xhawk/app/diagnostics.py (HEAD)
- **覆盖范围**:L1~L5 诊断 + 仿真 + 批次处置,共 **32 条规则**。
- **所有权**:Method Provider 团队 + 本体服务团队联合维护。
