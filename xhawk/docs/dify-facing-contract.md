# Dify-facing API Contract 契约文档

本文档记录 Dify OpenAPI Tool 直接依赖的请求与响应结构。修改这些字段时，必须同步更新 `tests/test_dify_contract.py`、`openapi-tools.yaml` 和 Dify 画布文档。

## 基本约定

- 默认事实数据源是 `PostgresGraphRepository`，从 PostgreSQL 本体镜像读取 realistic ontology 数据；已可通过 `repository_type=nebula` 验证 NebulaGraph 主读路径。
- PostgreSQL 在当前阶段仍承担 seed 和投影源；NebulaGraph 已具备 P0 投影 Tag 的结构化读取能力，并继续通过 `OntologyService` 组装 Context Pack。
- Dify 工具事实以 FastAPI 返回为准，知识库只解释字段、规则和指标。
- 数组字段如果没有值，统一传 `[]`，不要传字符串或 `null`。
- `SUBMITTED` 只表示已提交到模拟 Action Center 或获得提交回执，不代表 ERP/WMS/TMS 已执行完成。
- 新代码的 schema 来源是 `app/schemas/`；`app/models.py` 只是历史兼容入口。

## 工具与响应顶层字段

| Tool operationId | HTTP | 响应顶层字段 |
|---|---|---|
| `latest_snapshot` | `GET /api/v1/snapshot/latest` | `snapshot_id`, `status`, `source` |
| `diagnose_l1` | `POST /api/v1/diagnosis/l1` | `diagnosis_id`, `snapshot_id`, `status`, `severity`, `tags`, `summary`, `total_inventory_value`, `corrected_max_value`, `global_dii`, `top_categories`, `risk_events`, `action_recommendations`, `next_steps` |
| `diagnose_l2` | `POST /api/v1/diagnosis/l2` | `diagnosis_id`, `snapshot_id`, `category`, `drill_down_skus`, `risk_events`, `action_recommendations`, `next_steps` |
| `diagnose_l3` | `POST /api/v1/diagnosis/l3` | `diagnosis_id`, `snapshot_id`, `risk_events`, `action_recommendations`, `investigations`, `next_steps` |
| `diagnose_l4` | `POST /api/v1/diagnosis/l4` | `diagnosis_id`, `snapshot_id`, `transfer_plans`, `risk_events`, `action_recommendations`, `next_steps` |
| `diagnose_l5` | `POST /api/v1/diagnosis/l5` | `diagnosis_id`, `snapshot_id`, `corrections`, `action_recommendations`, `next_steps` |
| `run_simulation` | `POST /api/v1/simulation/run` | `simulation_id`, `snapshot_id`, `scenario_type`, `recommendation`, `comparison_table`, `result_json`, `write_back_target`, `status` |
| `submit_actions` | `POST /api/v1/actions/submit` | `submitted_count`, `action_receipts`, `next_step` |
| `calc_*` | `POST /api/v1/calc/*` | `calculation`, `inputs`, `result`, `rule_keys`, `rule_values`, `evidence` |
| `semantic_query` | `POST /api/v1/graph/semantic/query` | `snapshot_id`, `semantic_plan`, `result`, `context_pack`, `hard_constraints` |
| `validate_skill_output` | `POST /api/v1/agent/validate-skill-output` | `valid`, `errors`, `warnings` |

## Dify 模板入口

- 旧诊断 MVP 模板：`dify/templates/_xHawk Supply Chain Diagnosis MVP .yml`，用于 L1-L5 诊断、仿真、动作提交和 calc 演示 fallback。
- 星航者 Workflow MVP 模板：`dify/templates/_xHawk Starship Workflow MVP.yml`，用于真正的星航者双 LLM 编排。该模板依赖 `validate_skill_output` 校验 `goal_decomposition` 和 `strategy_ranking` 两类 Skill 输出，不依赖 `/api/v1/starship/plan` 后端 planner。

## 关键嵌套结构

### `RiskEvent`

```json
{
  "risk_event_id": "RISK-L3-OVERSTOCK-MAT-FR-005-SNAP-20260702-POSTGRES-REALISTIC",
  "severity": "P0",
  "risk_type": "SKU_OVERSTOCK",
  "target_type": "SKU",
  "target_id": "MAT-FR-005",
  "title": "水蜜桃 SKU overstock",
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

`top_categories[]` 和 `category` 使用同一结构：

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
  "top_risk_skus": [],
  "evidence": [],
  "next_step": "DRILL_TO_L3"
}
```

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
          "required_tools": ["diagnose_l3"],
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
