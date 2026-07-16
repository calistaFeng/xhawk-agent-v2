# Dify-facing API Contract 契约文档

本文档记录 Dify OpenAPI Tool 直接依赖的请求与响应结构。修改这些字段时，必须同步更新 `tests/test_dify_contract.py`、`openapi-tools.yaml` 和 Dify 画布文档。

## 基本约定

- 生产在线事实源固定为 `NebulaGraphRepository`，L1-L5、simulation、calc 和语义查询均从 NebulaGraph 读取事实；PostgreSQL 不参与在线诊断。
- PostgreSQL 只承担 seed、staging 和 projection 来源；业务事实必须先投影到 NebulaGraph 后才能被 FastAPI 在线接口读取。
- 在线规则源固定为 NebulaGraph `OntologyRule`；默认 `RULE_SOURCE=nebula`，图谱无规则会启动失败。
- 语义查询通过 `ontology.semantic`、`ontology.query.GraphReasoningService` 和 `NebulaGraphQueryRepository.execute_audited()` 组装图谱推理上下文。
- Dify 工具事实以 FastAPI 返回为准，知识库只解释字段、规则和指标。
- 数组字段如果没有值，统一传 `[]`，不要传字符串或 `null`。
- `SUBMITTED` 只表示已提交到模拟 Action Center 或获得提交回执，不代表 ERP/WMS/TMS 已执行完成。
- 新代码的 schema 来源是 `app/schemas/`；`app/models.py` 只是历史兼容入口。

## 工具与响应顶层字段

| Tool operationId | HTTP | 响应顶层字段 |
|---|---|---|
| `latest_snapshot` | `GET /api/v1/snapshot/latest` | `snapshot_id`, `status`, `source` |
| `inventory_analyze` | `POST /api/v1/agent/inventory/analyze` | `task_id`, `plan`, `report`, `diagnosis_result` |
| `diagnose_l4` | `POST /api/v1/diagnosis/l4` | `diagnosis_id`, `snapshot_id`, `transfer_plans`, `risk_events`, `action_recommendations`, `next_steps` |
| `diagnose_l5` | `POST /api/v1/diagnosis/l5` | `diagnosis_id`, `snapshot_id`, `corrections`, `action_recommendations`, `next_steps` |
| `run_simulation` | `POST /api/v1/simulation/run` | `simulation_id`, `snapshot_id`, `scenario_type`, `recommendation`, `comparison_table`, `result_json`, `write_back_target`, `status` |
| `submit_actions` | `POST /api/v1/actions/submit` | `submitted_count`, `action_receipts`, `next_step` |
| `calc_*` | `POST /api/v1/calc/*` | `calculation`, `inputs`, `result`, `rule_keys`, `rule_values`, `evidence` |
| `near_expiry_amount` | `POST /api/v1/calc/near_expiry_amount` | 同 `calc_*`，`result.near_expiry_amount` |
| `dead_stock_amount` | `POST /api/v1/calc/dead_stock_amount` | 同 `calc_*`，`result.dead_stock_amount` |
| `abc_breakdown` | `POST /api/v1/calc/abc_breakdown` | 同 `calc_*`，`result.abc_breakdown` |
| `semantic_query` | `POST /api/v1/graph/semantic/query` | `snapshot_id`, `semantic_plan`, `result`, `context_pack`, `hard_constraints` |
| `validate_skill_output` | `POST /api/v1/agent/validate-skill-output` | `valid`, `errors`, `warnings` |
| `initialize_workflow_trace` | `POST /api/v1/traces/runs` | `trace_id`, `user_query`, `status`, `started_at` |
| `complete_workflow_trace` | `POST /api/v1/traces/workflow/complete` | `trace_id`, `status`, `trace_url`, `summary_markdown`, `event_count` |

## Dify 模板入口

- 当前活动模板：`dify/templates/xHawk Starship + Inventory Agent Registry Enterprise.yml`，用于星航者双 LLM、Agent Registry 和完整 DAG 波次编排。该模板依赖 `validate_skill_output` 校验 `goal_decomposition` 和 `strategy_ranking`，不依赖 `/api/v1/starship/plan` 后端 planner。
- `TaskPlan DAG Compiler` 每个 Agent 最多接受一个顶层 Subtask；无依赖 Agent 同波并行，`depends_on` 只负责跨 Agent 串行关系。Agent 内部仍可在 Registry 白名单内自主调用多个工具。
- 旧诊断 Chatflow 模板已删除，不再提供 `diagnose_l1`、`diagnose_l2`、`diagnose_l3` 直连 fallback。库存域统一由库存通 Agent 节点承接，并通过 `inventory_analyze` 获取事实。

## 库存通 Agent 统一入口

`inventory_analyze` 面向星航者和 Dify Agent 节点：星航者只负责判断任务应交给库存通，库存通内部再根据自然语言任务生成通用分析计划。计划可以执行分布、对比、事实查询、趋势基线、根因分析或 L1-L3 诊断下钻。生产事实和规则仍固定来自 NebulaGraph；图谱不可用时接口直接失败，不降级到 PostgreSQL。

请求示例：

```json
{
  "task_id": "TASK-INV-ANALYSIS-001",
  "user_query": "各品类在不同仓库的分布情况",
  "task_type": "auto",
  "analysis_goal": "",
  "subjects": [],
  "metrics": [],
  "dimensions": [],
  "time_window": {
    "granularity": "snapshot"
  },
  "filters": {},
  "need_diagnosis": null,
  "constraints": {}
}
```

`task_type=auto` 时规划规则为：分布类问题走 `distribution`，对比类问题走 `comparison`，事实数量类问题走 `fact_query`，时间段变化走 `trend`，异常/风险/根因/建议类问题走 `diagnosis` 或在分析后触发诊断下钻。响应中的 `report.rows` 是结构化分析表，`report.insights` 是可展示结论，`diagnosis_result` 是按需生成的 L1-L3 诊断结果。

## 关键嵌套结构

### `RiskEvent`

```json
{
  "risk_event_id": "RISK-L3-MAT-FR-005-SH001-SNAP-20260702-POSTGRES-REALISTIC",
  "severity": "P0",
  "risk_type": "PERISHABLE_SKU_WAREHOUSE_RISK",
  "target_type": "SKU_WAREHOUSE",
  "target_id": "MAT-FR-005@SH001",
  "title": "水蜜桃 at SH001: PERISHABLE_SKU_WAREHOUSE_RISK",
  "evidence": [],
  "suggested_next_step": "DRILL_TO_L5",
  "write_back_required": true
}
```

### `ActionRecommendation`

```json
{
  "action_id": "ACT-L3-ACT_PROMO_TASK-MAT-FR-005-SNAP-20260702-POSTGRES-REALISTIC",
  "action_type": "ACT_PROMO_TASK",
  "severity": "P0",
  "title": "水蜜桃 promotion clearance recommendation",
  "target": {},
  "expected_impact": {},
  "requires_human_approval": true,
  "source_risk_event_id": "RISK-L3-OVERSTOCK-MAT-FR-005-SNAP-20260702-POSTGRES-REALISTIC",
  "status": "GENERATED"
}
```

### `CategorySummary`

`top_categories[]` 使用该结构。L2 已升级为企业级根因诊断，不再返回旧的 `category` 顶层字段。

```json
{
  "category_id": "CAT-FRUIT",
  "category_name": "水果",
  "status": "PerishabilityRisk",
  "severity": "P0",
  "dii": 1099.22,
  "actual_turnover_days": 28.14,
  "target_turnover_days": 2.56,
  "overstock_amount": 223532.0,
  "inventory_value": 228880.0,
  "core_sku_shortage_rate": 0.0,
  "longtail_backlog_value": 223532.0,
  "near_expiry_amount": 14220.0,
  "dead_stock_amount": 0.0,
  "abc_breakdown": {"A": 0.2541, "C": 0.7459},
  "top_risk_skus": [],
  "evidence": [],
  "next_step": "DRILL_TO_L3"
}
```

### `L2DiagnosisResponse` 企业级根因字段

L2 负责把“品类异常”解释成结构性根因，不默认展开所有 SKU 原始明细，只输出可治理的结构和下钻目标。

```json
{
  "category_id": "CAT-FRUIT",
  "category_name": "水果",
  "status": "PerishabilityRisk",
  "severity": "P0",
  "summary": "水果 L2 root causes: PERISHABLE_DETERIORATION, LONGTAIL_CAPITAL_PRESSURE",
  "structure_breakdown": {
    "total_sku_count": 5,
    "core_sku_count": 2,
    "longtail_sku_count": 2,
    "short_life_sku_count": 3,
    "total_inventory_value": 228880.0,
    "longtail_overstock_value": 223532.0,
    "near_expiry_amount": 14220.0,
    "open_po_qty": 120.0,
    "abc_breakdown": {"A": 0.2541, "C": 0.7459}
  },
  "root_cause_analysis": [
    {
      "cause_type": "PERISHABLE_DETERIORATION",
      "severity": "P0",
      "confidence": 0.9,
      "description": "短保 SKU 存在近效期风险，恶化速度高于普通超储。",
      "evidence": [],
      "recommended_next_step": "DRILL_TO_L5_BATCH"
    }
  ],
  "drill_down_targets": [
    {
      "next_level": "L3",
      "target_type": "SKU_WAREHOUSE",
      "sku_id": "MAT-FR-005",
      "warehouse_id": "SH001"
    }
  ],
  "missing_evidence": []
}
```

### `L3DiagnosisResponse` SKU×仓风险字段

L3 负责输出 SKU×仓维度的风险实例，并同步映射为标准 `RiskEvent`。`sku_warehouse_risks[]` 是精细治理的主表，`risk_events[]` 是跨 Agent/动作中心识别的标准风险事件。

```json
{
  "scan_scope": {
    "category_id": "CAT-FRUIT",
    "sku_ids": ["MAT-FR-005"],
    "warehouse_scope": ["SH001"],
    "risk_instance_count": 1
  },
  "sku_warehouse_risks": [
    {
      "risk_instance_id": "L3RISK-MAT-FR-005-SH001-SNAP-20260702-POSTGRES-REALISTIC",
      "sku_id": "MAT-FR-005",
      "sku_name": "水蜜桃",
      "warehouse_id": "SH001",
      "category_id": "CAT-FRUIT",
      "severity": "P0",
      "risk_type": "PERISHABLE_SKU_WAREHOUSE_RISK",
      "root_cause": "短保库存与超储叠加，存在快速损耗风险。",
      "atomic_metrics": {
        "qty": 100.0,
        "daily_sales_qty": 3.0,
        "inventory_value": 1000.0,
        "target_days": 10.0,
        "turnover_days": 33.33,
        "dii": 333.33,
        "overstock_qty": 70.0,
        "overstock_value": 700.0,
        "overstock_rate": 2.33,
        "shortage_qty": 0.0,
        "digest_days": 33.33,
        "in_transit_po_qty": 0.0,
        "near_expiry_qty": 20.0,
        "forecast_qty": 175.0,
        "sales_signal_qty": 42.0
      },
      "root_cause_trace": [
        {
          "source_table": "OnhandInventory",
          "signal_type": "INVENTORY_POSITION",
          "evidence": [],
          "conclusion": "库存持仓是 L3 风险判定的主证据。"
        }
      ],
      "suggested_next_step": "DRILL_TO_L5"
    }
  ],
  "missing_evidence": []
}
```

### `L1DiagnosisResponse` 扩展字段

L1 在保留旧字段的基础上追加结构化总览字段，用于回答“总体是否异常、异常类型、优先品类、证据链、趋势和下钻路径”。

```json
{
  "key_metrics": [
    {
      "metric": "total_inventory_value",
      "value": 430453.0,
      "unit": "CNY",
      "explanation": "当前诊断范围内库存金额合计。"
    },
    {
      "metric": "total_near_expiry_amount",
      "value": 15890.0,
      "unit": "CNY",
      "explanation": "各品类近效期金额之和，剩余天数不超过 batch.critical_days 的批次库存金额合计。"
    },
    {
      "metric": "total_dead_stock_amount",
      "value": 0.0,
      "unit": "CNY",
      "explanation": "各品类呆滞库存金额之和，日均动销不超过 dead_stock.max_daily_sales_qty 的库存位置金额合计。"
    },
    {
      "metric": "abc_class_a_share",
      "value": 0.2256,
      "unit": "RATIO",
      "explanation": "全量 SKU 按库存金额计算的 A 类占比。"
    }
  ],
  "anomaly_classification": {
    "primary_status": "StructuralImbalance",
    "severity": "P0",
    "anomaly_types": ["TOTAL_OVERSTOCK", "CORE_SHORTAGE", "LONGTAIL_BACKLOG"],
    "reason_codes": ["CATEGORY_OVERSTOCK_AMOUNT_GT_ZERO", "CORE_SKU_BELOW_SAFETY_STOCK"]
  },
  "priority_categories": [
    {
      "rank": 1,
      "category_id": "CAT-FRUIT",
      "category_name": "水果",
      "status": "PerishabilityRisk",
      "severity": "P0",
      "priority_score": 108.8,
      "priority_reason": "status=PerishabilityRisk; severity=P0; overstock_amount=88070.8; dii=540.59",
      "overstock_amount": 88070.8,
      "dii": 540.59,
      "next_step": "DRILL_TO_L2"
    }
  ],
  "trend_summary": {
    "trend_status": "UNKNOWN",
    "direction": "UNKNOWN",
    "basis": "L1 当前只读取当期库存持仓和品类摘要，尚未接入 ds_kpi_timeseries 历史序列。",
    "missing_evidence": ["ds_kpi_timeseries.KPI_DII_TREND", "ds_kpi_timeseries.KPI_WEEKLY_INV_LIST"]
  },
  "evidence_chain": [
    {
      "claim": "当前库存总体状态为 StructuralImbalance，风险等级为 P0。",
      "evidence_refs": ["risk_events[0]", "key_metrics"],
      "metrics": [],
      "conclusion": "全局状态来自超储、核心缺货和短保风险组合判定。"
    }
  ],
  "drill_down_navigation": [
    {
      "next_level": "L2",
      "target_type": "CATEGORY",
      "target_ids": ["CAT-FRUIT"],
      "reason": "水果为 L1 Top 异常品类，status=PerishabilityRisk，severity=P0。",
      "request_payload": {
        "snapshot_id": null,
        "warehouse_scope": [],
        "category_id": "CAT-FRUIT"
      }
    }
  ]
}
```

约束：

- `trend_summary.trend_status=UNKNOWN` 表示当前 L1 没有历史时序证据，Dify 不得自行改写为上升、下降或稳定。
- `priority_categories` 只到品类层，不默认展开 SKU；如果要看 SKU，必须沿 `drill_down_navigation` 调用 L2/L3。
- `evidence_chain[].evidence_refs` 只能引用当前工具返回字段，不得引用知识库补充事实。

### `TransferPlan`

```json
{
  "plan_id": "TR-MAT-FR-005-SH001-NJ001-SNAP-20260702-POSTGRES-REALISTIC",
  "sku_id": "MAT-FR-005",
  "sku_name": "水蜜桃",
  "from_warehouse_id": "SH001",
  "to_warehouse_id": "NJ001",
  "quantity": 100.0,
  "net_benefit": 180.0,
  "hours_to_complete": 8.0,
  "checks": [],
  "need_l5_check": true
}
```

### `BatchCorrection`

```json
{
  "correction_id": "BC-BATCH-PEACH-001-SNAP-20260702-POSTGRES-REALISTIC",
  "sku_id": "MAT-FR-005",
  "warehouse_id": "SH001",
  "batch_id": "BATCH-PEACH-001",
  "action": "PROMOTION",
  "remaining_days": 2,
  "sell_through_probability": 0.1535,
  "expected_loss_qty": 194.7,
  "recommendation": "0.7 discount clearance and block cross-warehouse transfer"
}
```

### `SemanticQuery`

语义查询工具用于探索型数据获取。Dify / Agent 只能传自然语言和业务范围，不能传 SQL/nGQL。当前白名单意图：

- `sku_supply_context`
- `warehouse_inventory_context`
- `risk_action_context`

示例请求：

```json
{
  "user_query": "查看 SH001 仓的库存金额和资金占用",
  "intent": "warehouse_inventory_context",
  "warehouse_ids": ["SH001"],
  "assumptions": {}
}
```

响应中的 `hard_constraints.agent_must_not_execute_ngql` 和 `hard_constraints.semantic_plan_whitelist_only` 类约束用于提醒 Agent：语义层动态选择的是白名单计划，不是自由查询语句。

### `ValidateSkillOutput`

星航者第一版按 Dify 双 LLM 节点实现：Planning LLM 读取 `starvoyager-skills.md` bundle 后输出 `PlanningOutput`，Aggregator LLM 输出 `AggregationOutput`。FastAPI 的职责是校验 LLM 输出，不替 LLM 执行规划或收敛。

Skill 的唯一维护源在 `starship_agent/skills/`，`dify_knowledg_retrieval/starvoyager-skills.md` 是同步给 Dify 使用的 bundle。修改 Skill 后运行：

```powershell
python -m starship_agent.skills.build_bundle
```

示例请求：

```json
{
  "skill_name": "goal_decomposition",
  "output": {
    "intent": {
      "intent_level": "L5",
      "task_type": "mixed",
      "user_goal": "水蜜桃库存高，能不能调拨并处理临期批次？",
      "confidence": "high",
      "requires_forecast": false,
      "requires_action": false
    },
    "task_plan": {
      "goal": "降低水蜜桃高库存和临期风险",
      "planning_rationale": "用户问题涉及库存诊断、调拨和批次效期校验。",
      "subtasks": [
        {
          "task_id": "T1",
          "assigned_agent": "库存通",
          "objective": "识别当前库存异常和风险 SKU。",
          "required_tools": ["inventory_analyze"],
          "expected_output": "InventoryDiagnosisInsight"
        }
      ],
      "execution_gate": "所有动作建议必须交给知行者二次确认"
    }
  }
}
```

响应：

```json
{
  "valid": true,
  "errors": [],
  "warnings": []
}
```

支持的 `skill_name`：

- `intent_recognition`：校验单个 `IntentRecognition`，也支持包在 `{"intent": {...}}` 中。
- `goal_decomposition`：校验完整 `PlanningOutput`。
- `conflict_resolution`：校验单个 `ConflictResolution`，也支持包在 `{"conflict_resolution": {...}}` 中。
- `strategy_ranking`：校验完整 `AggregationOutput`。

校验边界：

- `valid=false` 表示结构错误，Dify 应让 LLM 修正后重试。
- `warnings` 不阻断流程，但应写入调试变量或日志。
- FastAPI 不执行星航者规划或收敛，不保留 `/api/v1/starship/plan` 后备路径。

## 回归测试

本契约由以下测试保护：

```powershell
pytest tests/test_dify_contract.py
```

改动请求或响应字段时，必须同步跑：

```powershell
pytest
ruff check .
mypy .
```
## 执行追踪契约

开发/测试环境可以启用执行追踪。Dify 主链路请求通过可选 `trace_id` 串联，旧调用方不传该字段时保持原行为。

| 操作 | 路径 | 说明 |
| --- | --- | --- |
| Dify Trace Initializer | `POST /api/v1/traces/runs` | Planning 前幂等创建 `TraceRun` 并记录用户原问题。 |
| 写入事件 | `POST /api/v1/traces/{trace_id}/events` | 单条或小批量写入结构化里程碑。 |
| 完成运行 | `POST /api/v1/traces/{trace_id}/complete` | 归并状态和摘要。 |
| Dify Finalizer | `POST /api/v1/traces/workflow/complete` | 批量归档规划、DAG 波次、AgentTaskResult、阻断任务、工具、聚合和最终回答里程碑。 |
| 运行列表 | `GET /api/v1/traces` | 供内部追踪台过滤运行。 |
| 运行详情 | `GET /api/v1/traces/{trace_id}` | 返回运行摘要和有序事件。 |
| 导出 | `GET /api/v1/traces/{trace_id}/export` | 导出同样经过脱敏和截断的 JSON。 |

Trace 写入失败不得改变现有诊断、simulation、action submit、calc、Agent 或语义查询响应。知识库仍然只解释，工具与图谱结果仍是事实源。
