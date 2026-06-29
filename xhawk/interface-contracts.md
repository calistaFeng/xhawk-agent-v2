# Method Provider 接口契约(L1-L5 + Simulation)

> 基于 NebulaGraph (nGQL) 数据访问 + 本体规则节点 + 确定性计算执行。
> 每个接口定义:请求/响应 schema、所需子图、引用规则、计算边界。
---

## 约定与原则

### 数据访问边界
- **图库职责**:遍历关系、取子图(Category → Sku → InventoryPosition → BatchLot、Warehouse 拓扑)。
- **服务职责**:聚合计算(SUM/AVG)、规则判定、证据链组装、动作生成。
- **不在图里算**:不用 nGQL 写 SUM/GROUP BY(性能差且难测试),子图拿回服务后用 Python 算。

### 规则加载
所有接口启动前,`RuleResolver` 已从 `(:OntologyRule)` 全量加载规则到内存,支持 GLOBAL / CATEGORY / SKU 三级覆盖。每次计算通过 `rule_resolver.get(key, sku, category)` 取值,**不在 nGQL 里硬编码阈值**。

### 快照隔离
所有诊断接口接受 `snapshot_id` 参数(可选,默认取 `latest_snapshot_id`)。图库通过 `:SNAPSHOT_REF` 边或时间戳字段实现快照隔离(具体机制由图库适配器决定)。

### 租户隔离
所有 nGQL 查询强制带 `WHERE tenant_id == $tenant_id`,由 `GraphRepository` 基类统一注入(防止跨租户串数据)。

---

## 接口清单
| 接口 | HTTP 方法 | 路径 | 职责概述 |
|---|---|---|
| L1 全局诊断 | POST | `/diagnosis/l1` | 全仓群聚合,输出状态/TOP 品类/全局 DII |
| L2 品类诊断 | POST | `/diagnosis/l2` | 单品类结构分析,输出 DII/超储/缺货率/TOP SKU |
| L3 SKU 风险 | POST | `/diagnosis/l3` | SKU×仓级风险识别,输出超储/缺货/在途 SKU 清单 |
| L4 调拨方案 | POST | `/diagnosis/l4` | 仓间水位匹配,输出净收益为正的调拨方案 |
| L5 批次穿透 | POST | `/diagnosis/l5` | 批次 FEFO/效期校验,输出促销/核销/调拨白名单 |
| 仿真对比 | POST | `/simulation/run` | A/B/C 方案对比(不处理/促销/调拨),输出收益表 |

---

## L1 全局总览诊断

### 请求
```python
# models.WarehouseScopeRequest
{
  "snapshot_id": "snap_20260617_080000",  # 可选,默认取 latest
  "warehouse_scope": ["WH01", "WH02"]     # 可选,空=全仓群
}
```

### 响应
```python
# models.L1DiagnosisResponse
{
  "diagnosis_id": "DIAG-L1-snap_20260617_080000",
  "snapshot_id": "snap_20260617_080000",
  "status": "StructuralImbalance",  # Healthy / Overstock / ...
  "severity": "P0",
  "tags": ["TOTAL_OVERSTOCK", "CORE_SHORTAGE"],
  "summary": "当前为StructuralImbalance,TOP异常品类为水果、乳品、肉禽",
  "total_inventory_value": 15000000.00,
  "corrected_max_value": 9500000.00,  # 修正后的目标水位
  "global_dii": 187.32,
  "top_categories": [CategorySummary, ...],  # TOP3 异常品类
  "risk_events": [RiskEvent, ...],
  "action_recommendations": [ActionRecommendation, ...],
  "next_steps": ["DRILL_TO_L2", "RUN_SIMULATION"]
}
```

### 所需子图(nGQL 伪代码)
```cypher
# 1. 取品类列表
MATCH (c:Category) WHERE c.tenant_id == $tenant_id 
RETURN c.category_id, c.name, c.role, c.role_coeff, 
       c.target_turnover_days, c.max_inventory_multiplier

# 2. 取 SKU(带生命周期系数)
MATCH (s:Sku)-[:BELONGS_TO]->(c:Category) 
WHERE c.tenant_id == $tenant_id
RETURN s.sku_id, s.category_id, s.unit_cost, s.lifecycle_coeff, 
       s.shelf_life_days, s.is_core, s.safety_stock, s.abc_class

# 3. 取库存持仓(可选仓范围过滤)
MATCH (p:InventoryPosition)-[:OF_SKU]->(s:Sku),
      (p)-[:AT_WAREHOUSE]->(w:Warehouse)
WHERE p.tenant_id == $tenant_id 
  AND p.snapshot_id == $snapshot_id
  [AND w.warehouse_id IN $warehouse_scope]  # 可选
RETURN p.sku_id, p.warehouse_id, p.qty, p.daily_sales_qty, 
       p.in_transit_po_qty
```

### 引用规则节点
- `grade.category.dii_p0 / dii_p1 / dii_p2`:品类 DII 分级阈值(诊断状态判定)
- `shelf.short_life_days`:短保判定线(是否触发 PerishabilityRisk)