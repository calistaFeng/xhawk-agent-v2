# 认知层 Agent 设计：库存诊断与预测双 Agent 协作

> 本文档定义 xHawk 平台认知层"库存通 + 远见者"双 Agent 协作架构，产出混合形态的库存诊断分析报告。基于 Dify 编排 + FastAPI 计算的运行时架构，以 PostgreSQL（数据湖仓）+ NebulaGraph（本体图谱）为数据底座。

---

## 1. 设计背景与核心决策

### 1.1 设计背景

xHawk MVP0.1 已验证业务闭环可行性（高库存压降场景）。认知层已有库存通（L1-L3 诊断）实现，但远见者（需求预测）仅作为 Reason Card 解释维度存在。本设计将认知层升级为"库存通 + 远见者"双 Agent 协作架构，融合库存诊断与需求预测，产出综合库存诊断分析报告。

### 1.2 五项核心决策

| 决策项 | 选择 | 理由 |
|---|---|---|
| 覆盖范围 | 认知层双 Agent 协作（库存通 + 远见者） | 保持 Agent 职责清晰，各自独立产出子报告 |
| 远见者预测能力 | 统计预测 + ML 算法模型（阶段 2+） | 超出简单统计，结合机器学习做专业预测 |
| 报告形态 | 混合报告（结构化数据 + 自然语言解读） | 结构化供下游 Agent 消费，自然语言供人阅读 |
| 协作方式 | 并行 + 汇聚 | 库存通全范围诊断、远见者全范围预测，各自产出后汇聚 |
| 运行时架构 | Dify 编排 + FastAPI 计算 | Dify 负责 Agent 编排和报告生成，FastAPI 只做计算 |

### 1.3 方案选择：方案 A + 改进

在方案 A（Dify 原生汇聚）基础上增加后端报告 Schema 校验：
- Dify 负责编排和汇聚（并行分支 + LLM 报告生成）
- FastAPI 提供计算服务（诊断 + 预测）并定义/校验报告结构
- 后端提供 Pydantic Schema 定义，Dify 汇聚时按此 Schema 拼接，调用校验端点验证

---

## 2. 整体架构

### 2.1 两层架构

架构分为 **Dify 编排层**（并行调度 + 汇聚 + 报告生成）和 **FastAPI 计算层**（诊断 + 预测 + 报告 Schema 校验）。

```
┌─────────────────────────── Dify Workflow（编排层）───────────────────────────┐
│                                                                              │
│  星航者 Agent（意图识别 + 动态路由）                                           │
│    ├── 判断能力层归属：认知层 / 决策层 / 执行层                                │
│    └── 路由到认知层子工作流                                                   │
│                                                                              │
│  ════════ 认知层子工作流 ════════                                              │
│  Parameter Extractor（抽取 snapshot_id / category_id / sku_ids / horizon_days）│
│    ↓                                                                         │
│  ┌─────────────────────┬──────────────────────┐                              │
│  │  分支1：库存通 Agent  │  分支2：远见者 Agent   │  ← 并行执行                   │
│  │  → diagnose_l1/l2/l3 │  → forecast/demand    │                              │
│  │  输出: InventoryDiag │  输出: DemandForecast  │                              │
│  │       Report         │       Report           │                              │
│  └─────────┬───────────┴──────────┬───────────┘                              │
│            ↓                      ↓                                           │
│       IF/ELSE（分支B状态检查）                                                  │
│            ↓                                                                 │
│       汇聚 Agent（交叉推理 + validate-report校验）                              │
│       → CognitionReport                                                       │
│  ════════ 认知层子工作流结束 ════════                                           │
│            ↓                                                                 │
│  星航者 Agent（接收报告 + 决策下一步）                                          │
│    ├── 升级到决策层？                                                          │
│    └── 组织最终 Answer                                                        │
│                                                                              │
└──────────────────────────────────────────────────────────────────────────────┘
        │                           │                          │
        ↓                           ↓                          ↓
┌─────────────── FastAPI（计算层）─────────────────────────────────────────────┐
│                                                                              │
│  现有端点（零改动）              新增端点                      新增端点           │
│  POST /diagnosis/l1            POST /forecast/demand         POST /cognition  │
│  POST /diagnosis/l2            └─ ForecastService              /validate-report │
│  POST /diagnosis/l3               └─ MethodProvider              └─ 报告Schema │
│  └─ DiagnosisService                  预测函数                     结构校验     │
│     └─ MethodProvider                                                  │
│        计算函数        ┌─────────────────────────────────────────────────────┘
│     └─ RuleResolver    │
│        规则解析         │
│                        │
│              GraphRepository（数据访问抽象，17个读取方法）
│              ├── PostgresGraphRepository（✅已实现，数据湖仓/事实数据）
│              └── NebulaGraphRepository（⬜待实现，本体图谱/关系数据）
│                  ├── sales_signals() → 历史销量时间序列（远见者ML预测输入）
│                  ├── inventory_positions() → 库存持仓（库存通诊断输入）
│                  └── demand_forecasts() → 现有预测基线（偏差对比）
```

### 2.2 核心设计原则

- **库存通零改动**：现有 `diagnose_l1/l2/l3` 端点、`DiagnosisService`、`MethodProvider` 计算函数全部保持不变
- **远见者独立新增**：新增预测端点 + MethodProvider 预测函数，不侵入诊断服务
- **报告 Schema 后端定义**：FastAPI 用 Pydantic 定义混合报告的结构化 Schema，Dify 汇聚时按此 Schema 拼接，调用 `/cognition/validate-report` 校验
- **数据来源统一抽象**：两个 Agent 都通过 `GraphRepository` 读数据，未来切换 NebulaGraph 时 Agent 侧零感知
- **不做无关重构**：遵循 AGENTS.md 约束，保持变更小而可验证

---

## 3. 远见者预测服务设计

远见者是认知层第二个 Agent，负责需求预测和不确定性量化。遵循库存通已建立的分层原则：API 层 → Schema 层 → Service 层 → MethodProvider → RuleResolver → Repository。

### 3.1 FastAPI 端点

```
POST /api/v1/forecast/demand
```

**请求 Schema**：

```python
class ForecastRequest(BaseModel):
    snapshot_id: str | None = None
    sku_ids: list[str] = []           # 空数组=全范围
    category_id: str | None = None    # 可选品类过滤
    warehouse_scope: list[str] = []   # 空数组=全仓库
    horizon_days: int = 7             # 预测未来N天
    method: str = "auto"              # auto / moving_average / exponential_smoothing / seasonal_baseline
```

**响应 Schema**：

```python
class ForecastResponse(BaseModel):
    forecast_id: str
    snapshot_id: str
    horizon_days: int
    sku_forecasts: list[SkuForecast]   # 每个SKU的预测结果
    summary: ForecastSummary           # 全局预测摘要
    missing_evidence: list[str]         # 缺失数据声明

class SkuForecast(BaseModel):
    sku_id: str
    sku_name: str
    warehouse_id: str
    demand_direction: Literal["declining","stable","growing","unknown"]
    demand_risk_level: Literal["low","medium","high","unknown"]
    lifecycle_stage: str
    forecast_bias_direction: Literal["over_forecast","under_forecast","balanced","unknown"]
    forecast_bias_magnitude: float | None
    statistical_forecast: StatisticalForecastResult | None
    external_signals: ExternalSignals
    supply_risk: SupplyRiskAssessment

class StatisticalForecastResult(BaseModel):
    method: str                        # 实际使用的方法名
    horizon_days: int
    mean_daily_demand: float
    std_daily_demand: float | None
    confidence_interval: ConfidenceInterval | None
    mape: float | None
    wape: float | None
    bias: float | None
    training_data_points: int
    model_version: str

class ConfidenceInterval(BaseModel):
    lower: float | None
    upper: float | None
    confidence_level: float = 0.8

class ExternalSignals(BaseModel):
    weather: Literal["missing","available","not_applicable"] = "missing"
    holiday: Literal["missing","available","not_applicable"] = "missing"
    promotion: Literal["missing","available","not_applicable"] = "missing"
    competitor: Literal["missing","available","not_applicable"] = "missing"

class SupplyRiskAssessment(BaseModel):
    in_transit_po_qty: float
    lead_time_risk_level: Literal["low","medium","high","unknown"]

class ForecastSummary(BaseModel):
    overall_demand_direction: Literal["declining","stable","growing","unknown"]
    high_risk_skus: list[str]           # 预测需求下降+当前超储的SKU
    forecast_bias_summary: dict         # 预测偏差汇总
```

### 3.2 Service 层

新增 `ForecastService`（`app/services/forecast.py`），遵循 `DiagnosisService` 的模式：

```python
class ForecastService:
    """需求预测服务。
    遵循与 DiagnosisService 相同的分层原则：
    - 通过 GraphRepository 读数据
    - 通过 MethodProvider 预测函数计算
    - 通过 RuleResolver 获取阈值
    """

    def __init__(self, repository: GraphRepository, rule_resolver: RuleResolver | None = None):
        self.repository = repository
        self.rules = rule_resolver or RuleResolver.load_default()

    def forecast_demand(self, request: ForecastRequest) -> ForecastResponse:
        """核心预测方法。"""
        # 1. 从 Repository 获取数据
        skus = self.repository.skus()
        # 按 category_id / sku_ids 过滤
        positions = self.repository.inventory_positions(request.warehouse_scope)
        sales_signals = self.repository.sales_signals(sku_ids, warehouse_ids)
        forecasts = self.repository.demand_forecasts(sku_ids, warehouse_ids)

        # 2. 对每个 SKU×仓组合调用 MethodProvider 预测函数
        for sku in skus:
            for warehouse_id in warehouse_ids:
                history = self._get_sales_history(sales_signals, sku, warehouse_id)
                result = forecast_demand_statistical(
                    history=history,
                    horizon_days=request.horizon_days,
                    method=request.method,
                    rules=self.rules,
                    sku=sku,
                    category=category,
                )
                bias_result = calculate_forecast_bias(result, forecasts, rules)

        # 3. 组装响应，缺失数据填入 missing_evidence
        return ForecastResponse(...)
```

### 3.3 MethodProvider 预测函数

在 `app/services/method_provider.py` 中新增以下纯函数，遵循现有风格——无状态、可独立测试、通过 rules 参数获取阈值：

| 函数 | 输入 | 输出 | 说明 |
|---|---|---|---|
| `forecast_demand_statistical` | history(list[float]), horizon_days, method, rules, sku, category | `StatisticalForecastResult` | 主预测函数，根据 method 参数选择算法 |
| `moving_average_forecast` | history, window_size | mean, std | 移动平均预测 |
| `exponential_smoothing_forecast` | history, alpha, beta | mean, std, trend | 指数平滑预测 |
| `seasonal_baseline_forecast` | history, season_length | mean, std, seasonal_factors | 季节基线预测 |
| `calculate_forecast_bias` | forecast_result, demand_forecasts, rules | bias_direction, bias_magnitude, mape, wape | 预测偏差分析 |
| `assess_demand_risk` | demand_direction, forecast_bias, lifecycle, rules | demand_risk_level | 需求风险评估 |

### 3.4 ML 模型集成方式

采用 **MethodProvider + 可插拔模型后端** 方式：

```
MethodProvider 预测函数（纯函数接口）
    ├── moving_average_forecast        ← 内置 Python 实现
    ├── exponential_smoothing_forecast ← 内置 Python 实现
    ├── seasonal_baseline_forecast     ← 内置 Python 实现
    └── [未来] ml_model_forecast       ← 调用外部模型服务（如 Xinference 上部署的模型）
```

- 阶段 2 先用内置统计方法（移动平均/指数平滑/季节基线），确保闭环可运行
- ML 模型作为 MethodProvider 的另一个方法实现，内部通过 HTTP 调用模型服务
- `ForecastResponse.statistical_forecast.method` 字段标识实际使用的方法，ML 方法也通过此字段暴露
- MethodProvider 接口不变，Dify 和 ForecastService 代码不变，只新增一个预测方法

### 3.5 降级机制

在 Dify Workflow 中，远见者分支失败时通过 IF/ELSE 节点检测：

- forecast 工具 HTTP 成功 → 正常汇聚
- forecast 工具 HTTP 失败 → 输出空 ForecastResponse + `missing_evidence`，报告仍包含库存通诊断结果，自然语言中标注"预测服务暂不可用"
- 历史销量数据不足（<14 天） → forecast 工具返回 200 但 `statistical_forecast=None`，`missing_evidence` 标注数据不足

---

## 4. 混合报告 Schema 设计

混合报告是认知层双 Agent 协作的最终产出物。三层报告架构：库存通子报告、远见者子报告、汇聚总报告。

### 4.1 三层报告层级关系

| 报告 | 产出者 | 结构化来源 | 自然语言来源 | 面向 |
|---|---|---|---|---|
| `InventoryDiagnosisReport` | 库存通 Agent | L1-L3Response 提取 | 库存通 LLM 解读诊断结果 | 汇聚 Agent + 可独立展示 |
| `DemandForecastReport` | 远见者 Agent | ForecastResponse 提取 | 远见者 LLM 解读预测结果 | 汇聚 Agent + 可独立展示 |
| `CognitionReport` | 汇聚 Agent | 交叉计算 risk_synthesis | 汇聚 LLM 融合两者生成总叙事 | 下游决策层 Agent + 人阅读 |

每个子报告是自包含的——有自己的结构化数据和自然语言解读，可以独立展示（如用户只问"库存诊断"时直接返回库存通报告，不需要汇聚）。

### 4.2 报告 Schema 定义

在 `app/schemas/cognition.py` 中新增以下 Pydantic 模型：

```python
# ── 通用结构 ──
class ReportScope(BaseModel):
    category_id: str | None
    warehouse_scope: list[str]
    sku_ids: list[str]
    horizon_days: int

# ── 库存通子报告 ──
class InventoryNarrative(BaseModel):
    """库存通 LLM 生成的自然语言解读。"""
    summary: str
    risk_analysis: str
    key_findings: list[str]

class InventoryDiagnosisReport(BaseModel):
    report_id: str
    snapshot_id: str
    scope: ReportScope
    diagnosis_level: Literal["L1","L2","L3"]
    status: str                          # HEALTHY / OVERSTOCK / STRUCTURAL_IMBALANCE ...
    severity: str                        # P0 / P1 / P2 / P3
    # 结构化部分
    total_inventory_value: float
    global_dii: float | None
    top_categories: list[dict]
    risk_events: list[RiskEvent]
    action_recommendations: list[ActionRecommendation]
    drill_down_targets: dict
    # 自然语言部分（库存通 LLM 生成）
    narrative: InventoryNarrative | None

# ── 远见者子报告 ──
class ForecastNarrative(BaseModel):
    """远见者 LLM 生成的自然语言解读。"""
    summary: str
    forecast_interpretation: str
    risk_assessment: str

class DemandForecastReport(BaseModel):
    report_id: str
    snapshot_id: str
    scope: ReportScope
    horizon_days: int
    # 结构化部分
    sku_forecasts: list[SkuForecast]
    overall_demand_direction: Literal["declining","stable","growing","unknown"]
    high_risk_skus: list[str]
    forecast_bias_summary: dict
    # 自然语言部分（远见者 LLM 生成）
    narrative: ForecastNarrative | None
    missing_evidence: list[str]

# ── 汇聚总报告 ──
class CompoundedRisk(BaseModel):
    """诊断风险与预测风险叠加。"""
    sku_id: str
    warehouse_id: str
    diagnosis_risk: str                  # 来自库存通：OVERSTOCK / SHORTAGE
    forecast_risk: str                   # 来自远见者：DECLINING / GROWING
    compounded_severity: str             # 叠加后严重级别
    explanation: str                     # 如"超储+需求下降=加剧风险"

class ConflictingSignal(BaseModel):
    """诊断和预测矛盾的情况。"""
    sku_id: str
    diagnosis_signal: str                # 如"超储"
    forecast_signal: str                 # 如"需求将回升"
    resolution: str                      # 建议的处理方式

class RiskSynthesisSection(BaseModel):
    """交叉引用诊断和预测的风险综合。"""
    compounded_risks: list[CompoundedRisk]
    conflicting_signals: list[ConflictingSignal]

class CognitionNarrative(BaseModel):
    """汇聚 Agent LLM 生成的总叙事。"""
    executive_summary: str
    compounded_risk_analysis: str
    conflicting_signals: str
    recommended_actions: str

class CognitionReport(BaseModel):
    """认知层库存诊断分析报告（混合报告）。"""
    # 报告元数据
    report_id: str
    snapshot_id: str
    generated_at: str                    # ISO 时间戳
    report_version: str = "1.0"
    scope: ReportScope
    # 子报告引用
    diagnosis_report: InventoryDiagnosisReport
    forecast_report: DemandForecastReport | None   # 降级时为 None
    # 汇聚 Agent 的核心产出——交叉推理
    risk_synthesis: RiskSynthesisSection
    # 总叙事（汇聚 Agent LLM 生成）
    narrative: CognitionNarrative | None
    # 边界声明
    missing_evidence: list[str]
    guardrail_notes: list[str]
    next_steps: list[str]                # 汇聚 Agent 决策的下一步
```

### 4.3 风险叠加矩阵

混合报告区别于单纯"诊断+预测拼接"的核心在于 `RiskSynthesisSection`——交叉引用两者的风险：

| 库存通诊断 | 远见者预测 | 叠加结果 | 说明 |
|---|---|---|---|
| 超储(OVERSTOCK) | 需求下降(DECLINING) | 加剧(P0) | 超储且需求在降，风险最严重 |
| 超储(OVERSTOCK) | 需求稳定(STABLE) | 维持(P1) | 超储但需求稳定，可缓处理 |
| 超储(OVERSTOCK) | 需求上升(GROWING) | 缓解(P2) | 超储但需求将消化，矛盾信号 |
| 缺货(SHORTAGE) | 需求上升(GROWING) | 加剧(P0) | 缺货且需求在涨，紧急补货 |
| 缺货(SHORTAGE) | 需求下降(DECLINING) | 缓解(P2) | 缺货但需求在降，矛盾信号 |
| 预测高估(OVER_FORECAST) | - | 根因 | 解释超储原因：预测不准导致采多了 |

### 4.4 校验端点

```
POST /api/v1/cognition/validate-report
```

```python
class ValidateReportRequest(BaseModel):
    report: dict

class ValidateReportResponse(BaseModel):
    valid: bool
    errors: list[str]
    warnings: list[str]
```

校验逻辑：
1. 用 Pydantic `CognitionReport` 模型校验 JSON 结构
2. `forecast_report` 为 None 时加 warning 但不报 error（降级场景）
3. `narrative` 为 None 时加 warning（Dify 侧 LLM 填充前校验）
4. `risk_synthesis.compounded_risks` 中的 `sku_id` 必须在 `diagnosis_report` 和 `forecast_report` 中都出现过

---

## 5. Dify Workflow 编排设计

### 5.1 完整 Workflow 链路

```
Start
  ↓
星航者 Agent（意图识别 + 动态路由）
  ├── 理解用户目标
  ├── 判断能力层归属：认知层 / 决策层 / 执行层 / 混合
  ├── 任务分解：需要调度哪些 Agent
  └── 路由决策
  ↓
  ├── [认知层任务] → 调度认知层子工作流
  ├── [决策层任务] → 调度决策层 Agent（本设计不覆盖）
  └── [执行层任务] → 调度知行者（本设计不覆盖）
  ↓
  ════════ 认知层子工作流 ════════
  Parameter Extractor 节点
    抽取：snapshot_id, category_id, sku_ids, warehouse_scope, horizon_days
  ↓
  Knowledge Retrieval 节点
    检索：DII/超储/预测等指标解释（只解释，不生成事实）
  ↓
  ┌────────────────────────┬──────────────────────────┐
  │ 库存通 Agent（并行分支A） │ 远见者 Agent（并行分支B）   │
  │ LLM + diagnose 工具     │ LLM + forecast 工具       │
  │ → InventoryDiagnosisReport │ → DemandForecastReport │
  └────────┬───────────────┴──────────┬───────────────┘
           ↓                          ↓
       IF/ELSE（分支B状态检查）
         ├── 成功 → 进入汇聚
         └── 失败 → forecast_report=None + missing_evidence
           ↓
       汇聚 Agent
         Code 节点(交叉计算) → LLM(总叙事) → LLM(next_steps)
         → validate-report 校验
         → 输出 CognitionReport
  ════════ 认知层子工作流结束 ════════
  ↓
  回到星航者 Agent（接收 CognitionReport）
  ├── 判断是否需要升级到决策层
  │   ├── 是 → handoff 到采购通/补给通（本设计不覆盖）
  │   └── 否 → 生成最终回答
  └── 组织最终 Answer
  ↓
Answer
```

### 5.2 星航者的两个角色

| 位置 | 角色 | 职责 | 不做 |
|---|---|---|---|
| **入口**（认知层之前） | 意图识别+路由 | 判断用户问题属于哪层、需要调度哪些 Agent、抽取初始参数 | 不直接调诊断/预测工具 |
| **出口**（认知层之后） | 结果接收+收敛 | 接收 CognitionReport，判断是否升级决策层，组织最终回答 | 不重算 DII/预测值，不覆盖工具事实 |

### 5.3 星航者路由决策逻辑

| 用户问题特征 | 路由目标 | 示例 |
|---|---|---|
| "当前库存情况" / "库存分析" | 认知层（库存通+远见者） | "当前整体库存分析" |
| "水果品类库存怎么样" | 认知层（L2 级） | "当前水果品类情况分析" |
| "上海仓猪肉为什么超储" | 认知层（L3 级+预测解释） | "为什么上海仓猪肉超储" |
| "应该怎么调拨" | 决策层（补给通） | "上海到武汉调拨多少" |
| "确认提交这个调拨" | 执行层（知行者） | "提交调拨方案" |
| "库存分析+怎么处理" | 认知层→决策层（串行） | "分析库存并给出处理方案" |

### 5.4 认知层与星航者的接口

**输入**（星航者→认知层）：
```json
{
  "task_id": "TASK-xxx",
  "user_query": "当前整体库存分析",
  "intent_level": "L1",
  "context_pack": {
    "snapshot_id": "SNAP-xxx",
    "category_id": null,
    "sku_ids": [],
    "warehouse_scope": [],
    "horizon_days": 7
  }
}
```

**输出**（认知层→星航者）：
```json
{
  "agent_name": "认知层",
  "status": "OK",
  "cognition_report": { },
  "next_steps": ["DRILL_TO_L4", "HANDOFF_TO_DECISION"],
  "requires_human_approval": false,
  "handoff_to": "星航者",
  "guardrail_notes": ["预测服务正常", "知识库只解释不覆盖工具事实"]
}
```

星航者根据 `next_steps` 和 `status` 决定后续动作：
- `next_steps` 含 `DRILL_TO_L4` → 星航者可决定是否继续调度补给通
- `next_steps` 含 `HANDOFF_TO_DECISION` → 星航者调度决策层 Agent
- `status` 为 `ERROR` → 星航者向用户报告错误
- `next_steps` 仅 `REPORT_ONLY` → 星航者直接组织最终回答

### 5.5 汇聚 Agent 定位

**汇聚 Agent 的职责**（适合 Agent 的）：
- **风险叠加推理**：库存通说超储 + 远见者说需求下降 → 叠加为 P0 加剧风险。需要 LLM 推理，不是简单拼接
- **矛盾信号识别**：库存通说超储 + 远见者说需求将回升 → 矛盾信号，建议观望而非立即行动
- **下一步决策**：根据诊断+预测综合判断，决定是下钻 L4/L5、交给决策层、还是仅出报告
- **降级判断**：远见者失败时，决定报告如何标注缺失

**汇聚 Agent 不需要的**（避免过度设计）：
- 不需要调用诊断/预测工具（那是两个专业 Agent 的职责）
- 不需要自己生成新的业务事实
- 不需要做跨层编排（那是星航者的职责）

**与星航者的边界**：
- 汇聚 Agent：认知层内部汇聚（诊断+预测→认知报告）
- 星航者：跨层编排（认知报告→决策层→执行层）

### 5.6 工具注册

在 `openapi-tools.yaml` 中新增两个工具定义：

```yaml
# 远见者预测工具
forecast_demand:
  operationId: forecast_demand
  description: "需求预测工具，基于历史销量时间序列生成未来N天需求预测，含统计预测和偏差分析"
  method: POST
  path: /api/v1/forecast/demand

# 报告校验工具
validate_report:
  operationId: validate_report
  description: "认知层报告结构校验工具"
  method: POST
  path: /api/v1/cognition/validate-report
```

### 5.7 Agent Prompt 设计要点

**库存通 Agent Prompt 核心约束**：
- 角色：库存诊断专家，负责 L1-L3 库存诊断
- 工具事实优先：所有库存数据必须来自 diagnose 工具返回
- 不做预测：需求预测交给远见者
- 输出 narrative：基于工具返回生成自然语言诊断解读

**远见者 Agent Prompt 核心约束**：
- 角色：需求预测专家，负责需求预测和不确定性量化
- 数据来源：历史销量序列（forecast 工具内部获取）
- 证据不足时必须输出 missing_evidence
- 不生成当前库存事实：库存数据来自库存通

**汇聚 Agent Prompt 核心约束**：
- 角色：认知层协调者，负责交叉推理和报告汇聚
- 不调用诊断/预测工具：只消费两个子报告
- 核心能力：风险叠加推理、矛盾信号识别
- 输出：CognitionReport 总报告 + next_steps 决策

### 5.8 降级与异常处理

| 异常场景 | 处理方式 |
|---|---|
| 远见者 forecast 工具 HTTP 500 | IF/ELSE 检测失败，forecast_report=None，报告标注 missing_evidence |
| 库存通 diagnose 工具 HTTP 500 | 分支 A 失败，整个认知层报告无法生成，返回 ERROR 状态 |
| 历史销量数据不足（<14 天） | forecast 工具返回 200 但 statistical_forecast=None，missing_evidence 标注数据不足 |
| validate-report 校验失败 | LLM 节点根据 errors 修正后重新校验，最多重试 2 次 |
| 两个 Agent 结果矛盾 | 汇聚 Agent 识别为 conflicting_signal，在 narrative 中说明，不强行消除矛盾 |

---

## 6. 数据流设计

### 6.1 双数据源定位

| 数据源 | 定位 | 运行时状态 | 职责 |
|---|---|---|---|
| PostgreSQL | 数据湖仓/事实数据 | ✅ 已实现（PostgresGraphRepository） | 库存、销售、采购等事实数据，SQL 聚合 |
| NebulaGraph | 本体图谱/关系数据 | ⬜ schema 就绪，Repository 待实现 | 供应链拓扑、风险传播、跨仓调拨路径，nGQL 图遍历 |

**数据分工原则**（与现有企业级设计文档一致）：
- PostgreSQL 做事实 JOIN：库存、销售、采购等大体量事实数据
- NebulaGraph 做关系遍历：供应链拓扑、风险传播、跨仓调拨路径
- 主数据双放：品类/仓库/SKU 在两侧都有，PostgreSQL 做维度 JOIN，NebulaGraph 做关系遍历

### 6.2 库存通数据流（已有，零改动）

```
库存通 → diagnose_l1/l2/l3
  → DiagnosisService
    → GraphRepository（当前走 PostgresGraphRepository）
      ├── categories() → 品类列表
      ├── skus() → SKU列表（含 lifecycle_coeff、safety_stock 等）
      ├── inventory_positions() → 库存持仓（含 qty、daily_sales_qty、in_transit_po_qty）
      └── batch_lots() → 批次数据
    → MethodProvider 计算函数（DII、周转、超储判定）
    → RuleResolver 规则解析（三级覆盖）
  → L1-L3DiagnosisResponse
```

### 6.3 远见者数据流（新增）

```
远见者 → forecast/demand
  → ForecastService
    → GraphRepository（走 PostgresGraphRepository）
      ├── skus() → SKU列表（含 lifecycle、abc_class）
      ├── sales_signals(sku_ids, warehouse_ids) → 历史销量时间序列
      │   SalesSignal(signal_id, sku_id, warehouse_id, date, sales_qty, ...)
      │   ↓ 按 sku_id+warehouse_id 分组、按 date 排序
      │   ↓ 转换为 list[float]（每日销量序列）
      ├── demand_forecasts(sku_ids, warehouse_ids) → 已有预测基线（偏差对比用）
      ├── inventory_positions() → 在途 PO 量（供给风险评估）
      └── purchase_orders() → 采购在途（lead_time 风险评估）
    → MethodProvider 预测函数
      ├── forecast_demand_statistical(history, horizon_days, method, rules)
      │   ├── moving_average_forecast
      │   ├── exponential_smoothing_forecast
      │   └── seasonal_baseline_forecast
      ├── calculate_forecast_bias(forecast_result, demand_forecasts, rules)
      │   → MAPE, WAPE, Bias
      └── assess_demand_risk(demand_direction, bias, lifecycle, rules)
    → RuleResolver 规则解析（预测相关阈值）
  → ForecastResponse
```

**历史销量数据要求**：
- ML 预测需要至少 **14 天** 历史日销序列（移动平均最低要求）
- 季节基线预测需要至少 **28 天**（一个完整周期）
- 数据不足时（<14 天），`statistical_forecast` 返回 None，填入 `missing_evidence`
- PostgreSQL 中的 `aquilair_object` 表应包含足够的 `SalesSignal` 历史记录

### 6.4 NebulaGraphRepository 实现范围

NebulaGraph 的 schema 已就绪（`nebula_ontology_schema.ngql`，27 个 Tag、40+ Edge），但 `NebulaGraphRepository` 类待实现。

| 维度 | 说明 |
|---|---|
| **实现位置** | `app/repository/nebula.py`（新增文件） |
| **实现接口** | 继承 `GraphRepository`，实现 17 个读取方法 |
| **查询方式** | nGQL 预写模板，参数注入（非 Agent 生成） |
| **接入方式** | `config.py` 白名单加入 `nebula`，`build_repository()` 新增分支 |
| **与 PostgreSQL 关系** | 不是替代，是补充——NebulaGraph 负责关系遍历，PostgreSQL 负责事实聚合 |

**接入优先级**（分阶段）：
1. **第一阶段**（本设计可运行）：认知层双 Agent 走 `PostgresGraphRepository`，NebulaGraph 暂不接入运行时
2. **第二阶段**（NebulaGraph 接入）：实现 `NebulaGraphRepository`，`GraphRelationService` 的跨仓调拨、风险传播等改用 nGQL 图遍历
3. **第三阶段**（混合模式）：PostgreSQL 做事实聚合 + NebulaGraph 做关系遍历，`DiagnosisService`/`ForecastService` 代码不变

**关键约束**（来自 AGENTS.md）：NebulaGraph 接入时新增独立 adapter，不把图数据库查询逻辑写入诊断服务。

### 6.5 数据流全景

```
用户问题
  ↓
星航者（意图识别+路由）
  ↓
  ═══ 认知层子工作流 ═══
  Parameter Extractor
  ↓
  ┌──────────────────────────┬──────────────────────────┐
  │ 库存通                    │ 远见者                    │
  │ ↓                        │ ↓                        │
  │ diagnose_l1/l2/l3         │ forecast/demand          │
  │ ↓                        │ ↓                        │
  │ DiagnosisService          │ ForecastService          │
  │   ↓                      │   ↓                      │
  │   GraphRepository         │   GraphRepository        │
  │   (PostgresGraphRepo)     │   (PostgresGraphRepo)    │
  │   ├── categories()        │   ├── sales_signals()    │
  │   ├── skus()              │   │   → 历史销量序列      │
  │   ├── inventory_positions()│   ├── demand_forecasts() │
  │   └── batch_lots()        │   │   → 预测基线(偏差对比)│
  │   ↓                      │   ├── inventory_positions()│
  │   MethodProvider(计算)    │   │   → 在途PO            │
  │   RuleResolver(规则)      │   └── purchase_orders()   │
  │   ↓                      │   ↓                      │
  │   L1-L3Response           │   MethodProvider(预测)    │
  │                          │   RuleResolver(规则)      │
  │                          │   ↓                      │
  │                          │   ForecastResponse        │
  └────────┬─────────────────┴──────────┬───────────────┘
           ↓                            ↓
         汇聚Agent（交叉推理 + validate-report校验）
           ↓
         CognitionReport
  ═══ 认知层子工作流结束 ═══
  ↓
星航者（接收报告 + 决策下一步）
  ↓
Answer
```

---

## 7. 新增组件清单

### 7.1 FastAPI 后端新增

| 新增组件 | 职责 | 位置 |
|---|---|---|
| `ForecastService` | 需求预测服务，编排预测逻辑 | `app/services/forecast.py` |
| MethodProvider 预测函数 | 统计预测纯函数库（6 个函数） | `app/services/method_provider.py`（增量添加） |
| `ForecastRequest` / `ForecastResponse` | 预测请求/响应 Schema | `app/schemas/forecast.py` |
| `CognitionReport` 等报告 Schema | 混合报告 Pydantic 模型 | `app/schemas/cognition.py` |
| `POST /api/v1/forecast/demand` | 预测 API 端点 | `app/api/v1/endpoints/forecast.py` |
| `POST /api/v1/cognition/validate-report` | 报告校验 API 端点 | `app/api/v1/endpoints/cognition.py` |
| `[未来] NebulaGraphRepository` | NebulaGraph 数据访问层 | `app/repository/nebula.py` |

### 7.2 Dify 侧新增

| 新增组件 | 职责 |
|---|---|
| 星航者 Agent 节点 | 意图识别、动态路由、结果收敛 |
| 认知层子 Workflow | 并行编排库存通+远见者+汇聚 |
| 库存通 Agent 节点 | L1-L3 诊断 + narrative 生成 |
| 远见者 Agent 节点 | 预测 + narrative 生成 |
| 汇聚 Agent 节点 | 交叉推理 + 总报告生成 |
| `forecast_demand` 工具 | openapi-tools.yaml 注册 |
| `validate_report` 工具 | openapi-tools.yaml 注册 |

### 7.3 不变组件

| 组件 | 说明 |
|---|---|
| `DiagnosisService` | 库存通诊断服务，零改动 |
| `MethodProvider` 计算函数 | 现有 DII/周转/超储判定函数，零改动 |
| `RuleResolver` | 规则解析器，零改动（预测阈值增量添加到规则文件） |
| `GraphRepository` 抽象接口 | 17 个读取方法，零改动 |
| `PostgresGraphRepository` | 现有实现，零改动 |
| 现有 `diagnose_l1/l2/l3` 端点 | 零改动 |

---

## 8. 与企业级方案的差距与处理

### 8.1 第一档：本设计已解决

| 差距 | 处理方式 |
|---|---|
| 历史销量数据深度 | PostgreSQL 的 `aquilair_object` 表应包含 14+ 天 `SalesSignal` 历史记录；数据不足时降级返回 `missing_evidence` |
| 预测模型可解释性 | `StatisticalForecastResult` 返回方法名、置信区间、训练数据点数、模型版本 |
| 预测偏差量化 | `calculate_forecast_bias` 计算 MAPE/WAPE/Bias，对比历史预测与实际销量 |
| 报告 Schema 校验 | 必须实现 `/cognition/validate-report` 端点，Pydantic Schema 校验 |
| 预测失败降级 | IF/ELSE 节点检测分支 B 失败，报告仍输出诊断结果 + `missing_evidence` |

### 8.2 第二档：预留接口暂不实现

| 差距 | 预留方式 |
|---|---|
| 湖仓(Iceberg)接入 | `GraphRepository` 接口不变，预留 `LakehouseRepository` 实现位 |
| NebulaGraph 接入 | schema 就绪，`NebulaGraphRepository` 分阶段实现 |
| 多因子预测 | `ExternalSignals` 字段预留，阶段 1 填 `missing` |
| 预测模型版本管理 | `StatisticalForecastResult.model_version` 字段预留 |
| 报告版本与历史对比 | `CognitionReport.report_id` 和 `generated_at` 预留 |

### 8.3 第三档：超出本设计范围

| 差距 | 说明 |
|---|---|
| 独立 Multi-Agent Runtime | 阶段 3 目标，Dify Workflow 无法满足时启动 |
| 实时数据流 | 当前快照隔离已满足，实时流需消息队列+流处理 |
| 执行闭环 | 需要决策层和执行层完整落地 |
| 多租户行级安全 | 需要数据库层 RLS + API 层权限中间件 |
| 可观测性平台 | Agent 链路追踪、模型性能监控 |

---

## 9. 设计约束与原则

以下约束来自 `AGENTS.md` 和现有架构文档，对本设计具有强制约束力：

| 约束 | 来源 | 本设计遵循方式 |
|---|---|---|
| 计算函数必须放入 `MethodProvider` | AGENTS.md | 预测函数也放入 `MethodProvider`，不在 `ForecastService` 中直接实现 |
| 业务规则必须通过 `RuleResolver` 读取 | AGENTS.md | 预测阈值通过 `RuleResolver` 获取，新增到规则 JSON |
| API 层只做 HTTP 适配 | AGENTS.md | 预测/校验端点只做参数接收和异常转换 |
| `repository_type=mock` 默认必须可独立运行 | AGENTS.md | 本设计以 `postgres` 为默认，但 mock 路径保留 |
| NebulaGraph 接入需独立 adapter | 开发留痕 | `NebulaGraphRepository` 独立文件，不侵入诊断/预测服务 |
| 工具事实优先 | multi-agent-boundaries | 所有库存/预测数据来自 FastAPI 工具返回 |
| 知识库只解释 | multi-agent-boundaries | Knowledge Retrieval 只解释指标/规则，不生成事实 |
| 不做无关重构 | AGENTS.md | 库存通零改动，远见者独立新增 |
| 新文档使用 UTF-8 中文 | AGENTS.md | 本文档中文编写 |
| 已完成开发阶段留痕 | AGENTS.md | 实现完成后留痕到 `Development traces` |

---

## 10. 附录

### 附录 A：关键文档引用

| 引用对象 | 路径 |
|---|---|
| 认知层数据获取架构（企业级） | `docs/认知层Agent数据获取架构设计-企业级.md` |
| 认知层诊断智能体数据获取架构 | `docs/认知层诊断智能体数据获取架构设计.md` |
| 多智能体边界与 Schema | `docs/multi-agent-boundaries-and-schemas.md` |
| Dify-facing 契约 | `docs/dify-facing-contract.md` |
| NebulaGraph schema | `db/init/nebula_ontology_schema.ngql` |
| GraphRepository 抽象 | `app/repository/__init__.py` |
| PostgresGraphRepository | `app/repository/postgres.py` |
| DiagnosisService | `app/services/diagnostics.py` |
| MethodProvider | `app/services/method_provider.py` |
| RuleResolver | `app/rule_resolver.py` |

### 附录 B：SalesSignal 数据结构

```python
@dataclass(frozen=True)
class SalesSignal:
    """POS/订单系统动销信号。"""
    signal_id: str
    sku_id: str
    store_id: str | None
    warehouse_id: str
    date: datetime
    sales_qty: float
    sales_amount: float
    avg_price: float
```

`PostgresGraphRepository.sales_signals()` 已实现，从 `aquilair_object.payload` JSON 读取 `object_type` 为 `SalesSignal` 或 `Sales` 的记录。

### 附录 C：规则文件新增项（预期）

在 `app/rules/default_ontology_rules.json` 中新增预测相关规则：

```json
{
  "forecast.min_history_days": { "scope": "GLOBAL", "value": 14 },
  "forecast.confidence_level": { "scope": "GLOBAL", "value": 0.8 },
  "forecast.moving_average_window": { "scope": "GLOBAL", "value": 7 },
  "forecast.exponential_smoothing_alpha": { "scope": "GLOBAL", "value": 0.3 },
  "forecast.seasonal_period_days": { "scope": "GLOBAL", "value": 7 },
  "forecast.bias_high_threshold": { "scope": "GLOBAL", "value": 0.2 },
  "forecast.demand_decline_threshold": { "scope": "GLOBAL", "value": -0.1 },
  "forecast.demand_growth_threshold": { "scope": "GLOBAL", "value": 0.1 }
}
```
