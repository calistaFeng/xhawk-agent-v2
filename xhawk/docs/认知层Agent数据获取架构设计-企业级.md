# 认知层 Agent 数据获取架构设计（企业级）

> 本文档描述 xHawk 平台从 MVP 向企业级供应链多 Agent 迭代升级时，认知层诊断分析智能体（库存通）的数据获取架构。基于湖仓（Iceberg）+ NebulaGraph 重本体 + 混合访问模式的技术底座，结合行业落地实践设计。

> 当前生产实现决策（2026-07-09）：FastAPI 在线诊断、计算和语义推理统一只读 NebulaGraph；PostgreSQL 仅作为 seed、staging 和 projection 来源，不再作为运行时事实源。本文中关于 PostgresGraphRepository 作为事实源的早期描述仅代表历史阶段。

---

## 1. 架构总览

### 1.1 设计背景

xHawk MVP0.1 已验证业务闭环可行性（高库存压降场景）。企业级迭代升级的数据底座为湖仓（Iceberg），知识图谱为 NebulaGraph，本体基于两者协同构建。认知层 Agent 需要在这一底座上完成"接到任务 → 理解需要什么数据 → 获取数据 → 分析推理 → 输出洞察"的完整链路。

### 1.2 三项核心设计决策

| 决策项 | 选择 | 理由 |
|---|---|---|
| 数据分工边界 | 主数据双放（湖仓做事实 JOIN，图谱做关系遍历） | 两侧各取所长，湖仓擅长大体量聚合，图谱擅长关系拓扑 |
| Agent 获取事实数据路径 | 混合模式（高频分析走预定义 API，临时探索走语义层动态生成） | 兼顾稳定性与灵活性，与 PDF Skills 体系设计一致 |
| NebulaGraph 本体定位 | 重本体（承担 Context Pack 组装 + 关系遍历 + 沙箱分支 + 规则节点） | 与 PDF 608 版本体动力学设计一致，本体不只是字典而是推理引擎 |

### 1.3 五层架构

```
┌──────────────────────────────────────────────────────┐
│              AI Agent Layer（认知层 Agent）             │
│    库存通 / 远见者 / 品类通 / 采购通 / 补给通 ...        │
├──────────────────────────────────────────────────────┤
│           Semantic Layer（语义层 = 本体服务）           │
│    实体目录 / 指标定义 / 业务规则 / 关系拓扑 / Context Pack│
│    ┌──────────────────────────────────────────────┐   │
│    │        NebulaGraph（重本体知识图谱）           │   │
│    │  Object Type / Property / Link Type /         │   │
│    │  Action Type / OntologyRule / 沙箱分支         │   │
│    └──────────────────────────────────────────────┘   │
├──────────────────────────────────────────────────────┤
│              Gold Layer（湖仓主题域）                   │
│    库存主题 / 销售主题 / 采购主题 / 财务主题 / 计划主题   │
├──────────────────────────────────────────────────────┤
│             Silver Layer（清洗可信层）                  │
├──────────────────────────────────────────────────────┤
│             Bronze Layer（原始接入层）                  │
│    ERP / WMS / 计划BI / POS / 财务系统                 │
└──────────────────────────────────────────────────────┘
```

行业实践表明，Gold 层解决了"数据可用"，但不是 AI-ready 的。AI 真正需要的是"业务可理解、规则可推理、动作可执行"，这正是语义层（本体服务）的职责 [$TRAE_REF](http://m.toutiao.com/group/7655922806646932014/)。

---

## 2. 数据分工边界：湖仓与 NebulaGraph

### 2.1 双放原则

主数据（品类、仓库、SKU）同时在湖仓 Gold 层和 NebulaGraph 中存储，但用途不同：

| 数据类别 | 湖仓（Iceberg Gold） | NebulaGraph（重本体） | 同步机制 |
|---|---|---|---|
| 主数据（品类/仓库/SKU） | 维度表，供事实 JOIN | Tag 节点，供关系遍历 | 湖仓 CDC → 图谱增量写入 |
| 事实数据（库存/销售/采购） | 事实表，大体量聚合 | **不存原始事实**，通过对象属性引用湖仓 | 单向，不回流 |
| 关系数据（供应链拓扑） | 不存 | Edge 类型（BELONGS_TO / AT_WAREHOUSE / SUPPLIED_BY） | 图谱独有 |
| 业务规则 | 可选存（审计追溯） | OntologyRule tag 节点，三级覆盖 | 图谱为权威源 |
| 风险事件 / 动作建议 | 持久化存储 | RiskEvent / ActionRecommendation 节点 | 双向同步 |
| 沙箱分支 | 临时表或只读副本 | branch_id 边属性隔离 | 图谱为主，湖仓配合 |

### 2.2 为什么不把事实数据放 NebulaGraph

1. **图库不擅长存亿级流水**：库存快照、销售明细、采购订单是高频写入的大体量数据，Iceberg 列式存储 + 分区裁剪远优于图库
2. **聚合计算不在图里算**：行业实践和项目设计都明确"不用 nGQL 写 SUM/GROUP BY"，聚合在 Python 服务层完成
3. **图库的核心价值是关系遍历**：供应链路径、风险传播、跨仓调拨机会——这些是多跳关系推理，是图库的强项

### 2.3 数据水合路径

参考 PDF 608 版第 22-23 页的设计，从源表到本体对象有四条典型水合路径：

```
ERP/WMS 源表 → Bronze（原始接入）→ Silver（清洗可信）→ Gold（主题域聚合）
                                                        ↓
                                                    数据水合
                                                        ↓
                                              NebulaGraph 本体对象
                                              ├── Object Type（实体）
                                              ├── Property（属性）
                                              ├── Link Type（关系）
                                              └── Action Type（动作）
```

水合过程的核心逻辑是"业务系统负责事实，本体负责语义"。湖仓 Gold 层提供高质量事实数据，水合服务将事实数据映射为本体对象的属性值，同时构建实体间的关系边。

---

## 3. NebulaGraph 重本体 Schema 设计

### 3.1 重本体的职责

基于 PDF 608 版的设计，重本体不只是元数据字典，而是承担四项核心职责：

| 职责 | 说明 | 对应 PDF 设计 |
|---|---|---|
| 实体关系遍历 | 供应链路径、风险传播、跨仓调拨拓扑 | S009-S016 关系展开 Skills |
| Context Pack 组装 | 拉取 focus_scope 下的对象拓扑、关键信号、候选动作 | PDF 第 13 页 Context Pack 机制 |
| 沙箱分支隔离 | Action 作用于独立 branch，零拷贝隔离 | PDF 第 18 页本体动力学 |
| 规则节点存储 | OntologyRule tag，GLOBAL/CATEGORY/SKU 三级覆盖 | ontology-rules-blueprint.md |

### 3.2 Tag（节点类型）设计

```
── 主数据实体 ──
ProductCategory    品类（category_id, name, role, role_coeff, target_turnover_days, max_inventory_multiplier）
OrgWarehouse       仓库（warehouse_id, name, region, type, capacity）
SKU                商品（sku_id, category_id, unit_cost, lifecycle_coeff, shelf_life_days, is_core, safety_stock, abc_class）

── 库存对象 ──
OnhandInventory    库存持仓（sku_id, warehouse_id, qty, daily_sales_qty, in_transit_po_qty, snapshot_id）
Lot                批次（lot_id, sku_id, warehouse_id, production_date, expiry_date, qty, fefo_priority）

── 交易对象 ──
PurchaseOrder      采购订单（po_id, sku_id, supplier_id, warehouse_id, qty, unit_price, status, expected_arrival_date）
SalesSignal        销售信号（sku_id, warehouse_id, daily_qty, date）
DemandForecast     需求预测（sku_id, warehouse_id, forecast_qty, forecast_date, method, confidence）

── 财务对象 ──
InventoryBudget    库存预算（warehouse_id, category_id, budget_amount, period）
CapitalOccupancy   资金占用（sku_id, warehouse_id, occupied_amount, date）

── 推理对象 ──
RiskEvent          风险事件（risk_id, risk_type, severity, sku_id, warehouse_id, evidence, status, created_at）
ActionRecommendation 动作建议（action_id, action_type, sku_id, warehouse_id, target_qty, expected_benefit, status）
ReasonCard         推理卡片（card_id, risk_id, evidence_chain, root_cause, recommended_actions, confidence）

── 规则对象 ──
OntologyRule       业务规则（rule_key, value_json, scope, scope_id, version, description）
```

### 3.3 Edge（关系类型）设计

```
── 归属关系 ──
(:SKU)-[:BELONGS_TO]->(:ProductCategory)           SKU 归属品类
(:OnhandInventory)-[:OF_SKU]->(:SKU)                库存持仓关联 SKU
(:OnhandInventory)-[:AT_WAREHOUSE]->(:OrgWarehouse) 库存持仓关联仓库
(:Lot)-[:BELONGS_TO_LOT]->(:OnhandInventory)        批次关联库存持仓

── 供应链关系 ──
(:PurchaseOrder)-[:SUPPLIES]->(:SKU)                采购订单供应 SKU
(:PurchaseOrder)-[:TO_WAREHOUSE]->(:OrgWarehouse)   采购订单到货仓库
(:OrgWarehouse)-[:TRANSFER_PATH_TO]->(:OrgWarehouse) 仓间调拨路径（带 cost, lead_time 边属性）

── 预测关系 ──
(:DemandForecast)-[:FORECAST_FOR]->(:SKU)           预测关联 SKU
(:DemandForecast)-[:FORECAST_AT]->(:OrgWarehouse)   预测关联仓库

── 风险传播关系 ──
(:RiskEvent)-[:PROPAGATES_TO]->(:RiskEvent)         风险传播链路
(:RiskEvent)-[:EVIDENCED_BY]->(:ReasonCard)         风险事件证据
(:ActionRecommendation)-[:ADDRESSES]->(:RiskEvent)  动作建议关联风险

── 规则覆盖关系 ──
(:ProductCategory)-[:OVERRIDES_RULE]->(:OntologyRule)  品类级规则覆盖
(:SKU)-[:OVERRIDES_RULE]->(:OntologyRule)               SKU 级规则覆盖

── 快照隔离 ──
(:OnhandInventory)-[:SNAPSHOT_REF]->(:Snapshot)     快照引用（snapshot_id, timestamp）
```

### 3.4 沙箱分支机制

PDF 第 18 页设计了"Action 只修改原生属性，在沙箱模式下作用于独立的对象分支（Branch），实现零拷贝隔离"。在 NebulaGraph 中的实现方式：

```
── 沙箱分支实现 ──
每个节点和边携带 branch_id 属性：
  branch_id = 0    → 生产主线（只读）
  branch_id = N    → 沙箱分支 N（模拟方案）

查询时强制注入 branch_id 过滤：
  MATCH (p:OnhandInventory)-[:OF_SKU]->(s:SKU)
  WHERE p.branch_id == $branch_id
    AND p.tenant_id == $tenant_id
    AND p.snapshot_id == $snapshot_id
  RETURN ...

Action 提交后：
  1. 在 branch_id = N 下创建修改后的节点副本
  2. MethodProvider 在副本上重算指标
  3. 对比 branch_id = 0 和 branch_id = N 的差异
  4. 审批通过后合并到主线或丢弃
```

### 3.5 租户隔离

所有查询强制带 `WHERE tenant_id == $tenant_id`，由 `GraphRepository` 基类统一注入，防止跨租户串数据。

---

## 4. 混合访问模式设计

### 4.1 两种路径的分工

| 维度 | 预定义 API 路径 | 语义层动态生成路径 |
|---|---|---|
| 适用场景 | 高频标准化分析（L1/L2/L3 诊断） | 临时探索性分析（跨仓对比、根因追问） |
| 对应 PDF Skills | S008-S016 关系展开 + S019-S031 诊断 Skills | S017 动态聚合路径选择 + S018 多维切片聚合 |
| 数据获取方式 | API 内部封装 nGQL 模板 + SQL 查询 | 语义层将用户意图转为查询计划 |
| 响应速度 | 快（预编译、缓存优化） | 较慢（动态生成、实时计算） |
| 结果稳定性 | 高（固定口径、测试覆盖） | 中（依赖语义层准确性） |
| Agent 侧复杂度 | 低（直接调用） | 中（需要意图理解 + 路径规划） |

### 4.2 预定义 API 路径

预定义 API 封装了高频分析的标准数据获取逻辑。Agent 直接调用，不参与查询生成。

```
Agent → HTTP Tool Node → FastAPI Endpoint → DiagnosisService
                                                ├── GraphRepository（nGQL 模板查询 NebulaGraph）
                                                ├── LakehouseRepository（SQL 查询 Iceberg Gold）
                                                ├── MethodProvider（纯函数计算）
                                                └── RuleResolver（规则匹配）
```

预定义 API 清单（与现有代码库对齐）：

| API | 对应 Agent | 数据来源 | 计算逻辑 |
|---|---|---|---|
| `diagnose_l1` | 库存通 | 图谱（品类拓扑）+ 湖仓（库存金额） | DII、周转、超储判定 |
| `diagnose_l2` | 库存通 | 图谱（仓库拓扑）+ 湖仓（仓级库存） | 仓级风险摘要 |
| `diagnose_l3` | 库存通 | 图谱（SKU×仓拓扑）+ 湖仓（明细） | SKU×仓级风险 + 调拨建议 |
| `GET /graph/transfer-opportunities` | 补给通 | 图谱（跨仓路径遍历） | 调拨净收益计算 |
| `GET /graph/risk-propagation/{sku_id}` | 库存通 | 图谱（风险传播链路） | 风险传播分析 |
| `GET /graph/ontology/*` | 所有 Agent | 图谱（元数据目录） | 返回品类/仓库/SKU 列表 |

### 4.3 语义层动态生成路径

当用户提出非标准化问题时，Agent 通过语义层动态生成查询计划。行业实践表明，直接 NL2SQL 在生产环境失败率超过 70%，根因是语义对齐失败 [$TRAE_REF](http://m.toutiao.com/group/7656868299036181032/)。正确做法是 NL2Semantic2SQL：Agent 先将意图转为语义表示（指标 + 维度 + 业务限定），再由系统生成查询 [$TRAE_REF](https://xie.infoq.cn/article/bcfb968ffcf43e5f57399f37a)。

```
Agent（意图理解）
  → SearchAround Skill（沿图谱关系遍历，确定需要哪些实体和属性）
  → Dynamic Aggregation Skill（确定聚合维度和路径）
  → 语义查询计划（Semantic Query Plan）
      ├── 图谱查询子计划 → nGQL（关系遍历、子图获取）
      └── 湖仓查询子计划 → SQL（事实数据聚合）
  → 双路执行 → 结果合并
  → MethodProvider 计算 → RuleResolver 规则匹配
```

**语义层管理的对象**（参考行业 Semantic Layer 设计 [$TRAE_REF](http://m.toutiao.com/group/7655922806646932014/)）：

| 语义对象 | 本体中的对应 | 说明 |
|---|---|---|
| Business Entities | Tag 节点 | 品类、仓库、SKU、批次、采购订单等 |
| Metrics | MethodProvider 函数 + OntologyRule | DII、周转天数、超储金额、调拨净收益 |
| Dimensions | Tag 节点属性 | 时间、区域、渠道、品类、ABC 分类 |
| Relationships | Edge 类型 | SKU→品类、库存→仓库、采购→SKU→供应商 |
| Business Rules | OntologyRule tag | 销售额 = 数量 × 单价、超储 = 库存 > 安全库存 × 系数 |
| Knowledge | ReasonCard + Dify KB | 行业经验、分析框架、异常判断习惯 |

### 4.4 路径选择决策逻辑

Agent 收到任务后，如何决定走哪条路径？

```
Agent 收到任务
  ↓
意图分类器判定：
  ├── 标准诊断意图（L1/L2/L3/品类概况/仓级摘要）
  │     → 走预定义 API 路径
  │
  ├── 探索性意图（跨仓对比/根因追问/假设分析）
  │     → 走语义层动态生成路径
  │
  └── 混合意图（先概况后追问）
        → 先走预定义 API 获取基线数据
        → 再走语义层动态生成做深度探索
```

---

## 5. Context Pack 机制

### 5.1 设计依据

PDF 第 13 页明确设计：**"智能体不直接裸读全图，而是读取由本体和规则服务整理出来的 Context Pack"**。

Context Pack 是 Agent 推理前的共享上下文，由本体服务从 NebulaGraph 中组装，避免 Agent 直接面对海量图谱数据。

### 5.2 Context Pack 结构

```json
{
  "task_type": "inventory_reduction",
  "trigger_event": "CAPITAL_OVERRUN",
  "focus_scope": "上海仓 / 肉类 / 猪肉",
  "top_risk_objects": ["P001@SH", "P002@SH"],
  "key_signals": [
    "需求预测高估",
    "未交PO继续到货",
    "下架品参数未调整"
  ],
  "candidate_actions": [
    "减采",
    "调参",
    "上海到山东调拨"
  ],
  "hard_checks_required": [
    "批次效期",
    "FEFO",
    "调拨净收益",
    "审批权限"
  ],
  "entity_topology": {
    "categories": [{"category_id": "C001", "name": "猪肉", "role": "core"}],
    "warehouses": [{"warehouse_id": "WH001", "name": "上海仓", "region": "华东"}],
    "skus": [{"sku_id": "P001", "category_id": "C001", "abc_class": "A"}],
    "inventory_positions": [{"sku_id": "P001", "warehouse_id": "WH001", "qty": 5000}]
  },
  "applicable_rules": [
    {"rule_key": "overstock_threshold", "scope": "CATEGORY", "value": {"multiplier": 1.5}}
  ]
}
```

### 5.3 Context Pack 组装流程

```
事件触发（如：预算超限告警）
  ↓
本体服务接收 focus_scope（仓/品类/SKU）
  ↓
NebulaGraph 关系遍历（nGQL 模板）：
  1. 从 focus_scope 实体出发，沿 BELONGS_TO / AT_WAREHOUSE 边拉取对象拓扑
  2. 沿 PROPAGATES_TO 边拉取风险传播链路
  3. 沿 OVERRIDES_RULE 边拉取适用规则
  ↓
湖仓查询（SQL）：
  4. 根据拓扑中的 SKU×仓列表，查询 Gold 层事实数据（库存、销售、采购）
  ↓
MethodProvider 预计算：
  5. 计算 DII、周转天数、超储判定
  ↓
组装 Context Pack → 推送给 Agent
```

---

## 6. 端到端示例

### 6.1 示例一："当前整体库存分析"

```
① 任务接收
   用户："当前整体库存分析"
   ↓
② 意图理解
   分析层级：L1（企业全局）
   范围：全品类、全仓库
   路径选择：高频标准化分析 → 走预定义 API（diagnose_l1）
   ↓
③ 本体查询（NebulaGraph）
   调用 GET /graph/ontology/categories → 获取全部品类目录
   调用 GET /graph/ontology/warehouses → 获取全部仓库目录
   ↓
④ 数据获取（双路）
   图谱路径（nGQL 模板）：
     MATCH (c:ProductCategory) WHERE c.tenant_id == $tenant_id
     RETURN c.category_id, c.name, c.role, c.target_turnover_days
     
     MATCH (p:OnhandInventory)-[:OF_SKU]->(s:SKU)-[:BELONGS_TO]->(c:ProductCategory)
     WHERE p.tenant_id == $tenant_id AND p.snapshot_id == $snapshot_id
     RETURN c.category_id, sum(p.qty) AS total_qty, sum(p.daily_sales_qty) AS total_sales
     
   湖仓路径（SQL）：
     SELECT category_id, SUM(qty * unit_cost) AS inventory_amount
     FROM gold.dws_inventory_amount
     WHERE snapshot_id = $snapshot_id
     GROUP BY category_id
     
     SELECT category_id, budget_amount
     FROM gold.dim_inventory_budget
     WHERE period = $current_period
   ↓
⑤ 计算与分析
   MethodProvider.calculate_dii(inventory_amount, daily_sales_amount) → DII
   MethodProvider.calculate_turnover_days(inventory_amount, daily_sales_amount) → 周转天数
   RuleResolver.get("overstock_threshold", scope="GLOBAL") → 超储判定系数
   MethodProvider.is_severe_overstock(dii, target_turnover_days, multiplier) → 超储判定
   ↓
⑥ 推理与输出
   - 整体库存健康度：预算执行率 155%（超预算 110.6 万）
   - 风险清单：肉类品类严重超储（DII 45 天，目标 30 天）
   - 根因解释：需求预测高估 + 未交 PO 继续到货
   - 推荐动作：减采 P001、上海→山东调拨、补货参数调参
```

### 6.2 示例二："当前水果品类情况分析"

```
① 任务接收
   用户："当前水果品类情况分析"
   ↓
② 意图理解
   分析层级：L2（品类级 + 仓级）
   范围：水果品类、全仓库
   路径选择：高频标准化分析 → 走预定义 API（diagnose_l2 + category 过滤）
   ↓
③ 本体查询（NebulaGraph）
   调用 GET /graph/ontology/skus?category_id=水果 → 获取水果品类下全部 SKU
   Context Pack 组装：
     - focus_scope: 全仓库 / 水果品类
     - entity_topology: 水果品类 → SKU 列表 → 各仓库存持仓
     - applicable_rules: 水果品类的 CATEGORY 级规则（如短保阈值、周转目标）
   ↓
④ 数据获取（双路）
   图谱路径（nGQL 模板）：
     MATCH (s:SKU)-[:BELONGS_TO]->(c:ProductCategory)
     WHERE c.category_id == '水果' AND s.tenant_id == $tenant_id
     RETURN s.sku_id, s.shelf_life_days, s.lifecycle_coeff, s.abc_class
     
     MATCH (p:OnhandInventory)-[:OF_SKU]->(s:SKU)-[:BELONGS_TO]->(c:ProductCategory)
     WHERE c.category_id == '水果' AND p.snapshot_id == $snapshot_id
     RETURN p.sku_id, p.warehouse_id, p.qty, p.daily_sales_qty
     
     MATCH (l:Lot)-[:BELONGS_TO_LOT]->(p:OnhandInventory)-[:OF_SKU]->(s:SKU)-[:BELONGS_TO]->(c:ProductCategory)
     WHERE c.category_id == '水果'
     RETURN l.lot_id, l.sku_id, l.warehouse_id, l.expiry_date, l.qty
     
   湖仓路径（SQL）：
     SELECT sku_id, warehouse_id, SUM(qty * unit_cost) AS amount
     FROM gold.dws_inventory_amount
     WHERE category_id = '水果' AND snapshot_id = $snapshot_id
     GROUP BY sku_id, warehouse_id
   ↓
⑤ 计算与分析
   MethodProvider.calculate_dii() → 各 SKU×仓的 DII
   MethodProvider.is_short_life(shelf_life_days, expiry_date) → 短保判定
   MethodProvider.is_severe_overstock() → 超储判定
   RuleResolver.get("short_life_threshold", scope="CATEGORY", scope_id="水果") → 水果短保阈值
   ↓
⑥ 推理与输出
   - 水果品类整体：库存金额 XX 万，DII XX 天，预算执行率 XX%
   - 仓级分布：上海仓 XX 万（超储）、武汉仓 XX 万（正常）、广州仓 XX 万（缺货）
   - 风险清单：
     - 短保风险：P001@上海仓 批次 L001 距过期 3 天
     - 超储风险：P002@上海仓 DII 45 天
     - 缺货风险：P003@广州仓 库存可售 2 天
   - 推荐动作：
     - P001@上海仓 → 紧急调拨至广州仓（FEFO 优先）
     - P002@上海仓 → 减采 + 促销清仓
     - P003@广州仓 → 紧急补货
```

### 6.3 示例三：探索性分析（语义层动态生成路径）

```
① 任务接收
   用户："为什么上海仓猪肉超储但武汉仓缺货？"
   ↓
② 意图理解
   分析类型：跨仓对比 + 根因追问
   路径选择：探索性分析 → 走语义层动态生成
   ↓
③ 语义层处理
   Agent 调用 SearchAround Skill：
     - 沿图谱遍历：猪肉品类 → SKU 列表 → 上海仓库存 → 武汉仓库存
     - 沿 SUPPLIES 边拉取：两个仓的采购在途情况
     - 沿 FORECAST_FOR 边拉取：两个仓的需求预测
     - 沿 TRANSFER_PATH_TO 边拉取：上海→武汉调拨路径
   
   Agent 调用 Dynamic Aggregation Skill：
     - 聚合维度：仓库 × SKU
     - 对比指标：DII、库存金额、预测准确率、采购在途量
   
   生成语义查询计划：
     图谱子计划：拉取上海仓和武汉仓猪肉品类的完整拓扑
     湖仓子计划：查询两个仓的历史销售趋势、采购到货记录
   ↓
④ 双路执行 + 结果合并
   图谱返回：供应链拓扑、调拨路径、风险传播链路
   湖仓返回：历史销售数据、采购到货明细、预测偏差数据
   ↓
⑤ 计算与分析
   - 上海仓猪肉 DII = 45 天（超储），预测准确率 = 65%（严重高估）
   - 武汉仓猪肉 DII = 2 天（缺货），采购在途 = 0（无未交 PO）
   - 调拨路径：上海→武汉，lead_time = 1 天，运输成本 = XX 元
   - 调拨净收益 = 释放上海仓占资 + 解决武汉仓缺货 - 运输成本
   ↓
⑥ 推理与输出
   根因分析：
   - 上海仓超储根因：需求预测高估 35% + 未交 PO 5000kg 继续到货
   - 武汉仓缺货根因：预测低估 + 未及时补货 + 无安全库存
   
   推荐动作：
   - 上海→武汉调拨 3000kg（净收益 XX 元，FEFO 优先 L001 批次）
   - 上海仓减采 P001 未交 PO 2000kg
   - 武汉仓补货参数调整：安全库存从 500kg 调至 800kg
```

---

## 7. 与现有代码库的衔接

### 7.1 架构演进路径

现有 MVP 代码库已建立了良好的分层架构，企业级升级是在此基础上的增量演进：

| 现有组件 | 企业级升级方向 | 变化范围 |
|---|---|---|
| `GraphRepository` ABC | 保持接口不变，新增 `NebulaGraphRepository` 实现 | 新增类，不改现有代码 |
| `PostgresGraphRepository` | 保留，作为事实数据源和图谱投影源 | 不变 |
| `NebulaGraphQueryRepository` | 保留，作为只读图谱关系查询 adapter | 增量增强 |
| `DiagnosisService` | 保持不变，仍通过 `GraphRepository` 接口访问 | 不变 |
| `MethodProvider` | 扩展计算函数，支持企业级指标 | 增量添加函数 |
| `RuleResolver` | 规则源从 JSON 扩展为 NebulaGraph OntologyRule | 适配器模式扩展 |
| `OntologyService` | 扩展为 Context Pack 组装器 | 增量增强 |
| `GraphRelationService` | nGQL 模板查询替代 Python 遍历 | 内部重构，接口不变 |
| API 端点 | 保持不变，新增语义层动态查询端点 | 增量添加 |

### 7.2 新增组件

| 新增组件 | 职责 | 位置 |
|---|---|---|
| `NebulaGraphRepository` | 实现 `GraphRepository` 接口，封装 nGQL 模板查询 | `app/repository/nebula.py` |
| `LakehouseRepository` | 湖仓事实数据访问层，SQL 查询 Iceberg Gold | `app/repository/lakehouse.py` |
| `SemanticQueryPlanner` | 语义层动态查询计划生成器 | `app/services/semantic_planner.py` |
| `ContextPackAssembler` | Context Pack 组装服务 | `app/services/context_pack.py` |
| `SearchAroundSkill` | 图谱关系遍历 Skill | `app/skills/search_around.py` |
| `DynamicAggregationSkill` | 多维切片聚合 Skill | `app/skills/dynamic_aggregation.py` |
| `OntologySyncService` | 湖仓→图谱数据水合与同步服务 | `app/services/ontology_sync.py` |

### 7.3 关键设计原则（来自 AGENTS.md）

以下原则在企业级升级中继续生效：

- 计算函数必须放入 `MethodProvider`，不在 `DiagnosisService` 中直接实现
- 业务规则必须通过 `RuleResolver` 读取，不在代码中硬编码
- API 层只做 HTTP 适配，业务逻辑在 Service 层
- `repository_type=nebula` 是唯一在线事实数据源路径，PostgreSQL 只作为 seed、staging 和 projection 来源
- NebulaGraph 接入时新增独立 adapter，不把图数据库查询逻辑写入诊断服务
- 不做无关重构，保持变更小而可验证

---

## 8. 行业实践参考

### 8.1 企业数据架构演进

行业已形成清晰共识：BI 时代（服务于人）→ Lakehouse 时代（统一数据）→ AI Native Data Stack 时代（服务于 AI）。对应架构从三层扩展为五层：Data Source → Bronze → Silver → Gold → Semantic Layer → AI Agent Layer [$TRAE_REF](http://m.toutiao.com/group/7655922806646932014/)。

xHawk 的架构与此完全吻合：湖仓（Bronze/Silver/Gold）+ NebulaGraph 重本体（Semantic Layer）+ 认知层 Agent（AI Agent Layer）。

### 8.2 语义层是 Agent 与数据之间的必需层

行业研究表明，Agent 直接生成 SQL/nGQL 在生产环境失败率超过 70%，根因是语义对齐失败 [$TRAE_REF](http://m.toutiao.com/group/7656868299036181032/)。正确做法是 NL2Semantic2SQL：Agent 先将意图转为语义表示，再由系统生成查询 [$TRAE_REF](https://xie.infoq.cn/article/bcfb968ffcf43e5f57399f37a)。

xHawk 的混合模式设计与此一致：高频分析走预定义 API（避免动态生成的不可控性），探索分析走语义层动态生成（通过本体语义约束保证准确性）。

### 8.3 Graph RAG 与知识图谱增强

NebulaGraph 在 LlamaIndex 和 LangChain 中已引入知识图谱和图存储工具，支持编排、图谱与大模型间的交互 [$TRAE_REF](http://m.toutiao.com/group/7309365195883971099/)。Graph RAG 通过结构化知识图谱与非结构化文本检索结合，增强 Agent 的智能推理能力 [$TRAE_REF](https://blog.csdn.net/2501_91930600/article/details/162176210)。

xHawk 的重本体设计可以在此基础上进一步演进：将 ReasonCard 中的证据链和推理路径存储为图谱节点，形成可追溯的推理知识库。

---

## 9. 附录

### 附录 A：PDF 608 版关键设计引用

| PDF 章节 | 关键内容 | 本文档对应章节 |
|---|---|---|
| 第 2.1 节 | "基于供应链本体的智能运营决策中枢" | 第 1 节架构总览 |
| 第 2.4 节 | "不把本体做成概念图谱，而是让 AI 能读、能算、能推理、能行动" | 第 3 节重本体设计 |
| 第 8.1 节 | "事实对象结构化，风险和动作对象化" | 第 3.2 节 Tag 设计 |
| 第 8.1 节 | "智能体不直接裸读全图，而是读取 Context Pack" | 第 5 节 Context Pack |
| 第 8.4 节 | Link Type 边关系定义 | 第 3.3 节 Edge 设计 |
| 第 9 节 | "本体动力学与统一响应式重算，Action 作用于沙箱分支" | 第 3.4 节沙箱分支 |
| 第 10 节 | "ERP/WMS 外部数据源物理表，待接入 Iceberg 湖仓" | 第 2 节数据分工 |
| 第 12 节 | Skills 体系（S008-S090） | 第 4 节混合访问模式 |
| 第 12.1 节 | "确定性计算不应由大模型 Prompt 完成，而应由 Rule/Method Provider 完成" | 第 4.2 节预定义 API |

### 附录 B：行业参考资料

| 资料 | 关键观点 | 引用 |
|---|---|---|
| 从 Medallion 到 AI Native Data Stack | Gold 层不是 AI 终点，需要 Semantic Layer + Agent Layer | [$TRAE_REF](http://m.toutiao.com/group/7655922806646932014/) |
| NL2SQL vs NL2Semantic2SQL | 语义层解耦物理表与业务逻辑，是智能问数的核心 | [$TRAE_REF](https://xie.infoq.cn/article/bcfb968ffcf43e5f57399f37a) |
| AI Agent 读不了数据库 | 语义对齐是核心问题，不是 SQL 能力 | [$TRAE_REF](http://m.toutiao.com/group/7657751856432628233/) |
| 智能问数失败 case 复盘 | 70% 失败根因是语义对齐，不是 SQL 语法 | [$TRAE_REF](http://m.toutiao.com/group/7656868299036181032/) |
| Graph RAG 与 Agent 融合 | 结构化知识图谱 + 非结构化文本检索增强推理 | [$TRAE_REF](https://blog.csdn.net/2501_91930600/article/details/162176210) |
| NebulaGraph + LlamaIndex/LangChain | 图存储工具支持编排、图谱与大模型交互 | [$TRAE_REF](http://m.toutiao.com/group/7309365195883971099/) |

### 附录 C：术语表

| 术语 | 说明 |
|---|---|
| 重本体 | 本体不只是元数据字典，而是承担关系遍历、Context Pack 组装、沙箱分支、规则存储的推理引擎 |
| 数据水合 | 从湖仓源表到本体对象、属性、风险与动作的映射过程 |
| Context Pack | Agent 推理前的共享上下文，由本体服务从 NebulaGraph 组装 |
| SearchAround | 沿图谱关系遍历，从焦点实体出发穿透到关联实体的 Skill |
| Dynamic Aggregation | 动态确定聚合维度和路径的 Skill |
| 沙箱分支 | Action 作用于独立 branch_id，实现零拷贝隔离的模拟机制 |
| NL2Semantic2SQL | 自然语言先转语义表示（指标+维度+限定），再生成 SQL 的技术路线 |
| 双路获取 | Agent 同时从湖仓（事实数据）和图谱（关系拓扑）获取数据 |
