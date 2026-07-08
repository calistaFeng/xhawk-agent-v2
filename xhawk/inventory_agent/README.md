# 库存通 Agent 运行时模块

`inventory_agent/` 是库存诊断专家 Agent 的报告组装与契约校验模块，结构镜像 `starship_agent/`。库存通的诊断计算逻辑保持在 `app/services/diagnostics.py`（`DiagnosisService`）零改动，本包只负责把 L1-L3 诊断结果组装成对外报告信封，以及校验 Dify LLM 填充叙事后的最终报告。

## 模块边界

- `api/`：报告组装与校验 API，提供 `/api/v1/agent/inventory/assemble-report` 和 `/api/v1/agent/inventory/validate-report`。
- `schemas/`：`InventoryDiagnosisReport`、`InventoryNarrative` 等 Pydantic 契约；跨 Agent 共用的 `ReportScope` 放在 `app/schemas/common.py`，避免和未来的 `forecast_agent`/`cognition_agent` 包产生交叉依赖。
- `services/`：`assemble_inventory_report` 纯函数，只做结构化字段搬运（从 `L1-L3DiagnosisResponse` 提取），不重新计算业务规则，也不访问 repository。
- `prompts/`：库存通叙事生成 LLM 节点的 System Prompt。

## 组装 + 校验流程

1. Dify Workflow 调用现有 `diagnose_l1`/`diagnose_l2`/`diagnose_l3` 工具，拿到原始诊断 JSON。
2. 调用 `POST /api/v1/agent/inventory/assemble-report`，传入拿到的 L1/L2/L3 响应（按需其一或多个）+ `scope`，得到 `InventoryDiagnosisReport` 骨架（`narrative=null`）。
3. LLM 节点按 `prompts/narrative_system.md` 的要求生成 `narrative`，合并回骨架。
4. 调用 `POST /api/v1/agent/inventory/validate-report` 校验最终报告形状，`narrative` 缺失或 `status` 与 `risk_events` 不一致时给出 warning。
5. 校验通过的 `InventoryDiagnosisReport` 可以独立展示给用户，也可以交给未来的汇聚 Agent 做跨 Agent 风险叠加。

## 非职责

- 不实现 L1-L5 库存诊断计算（保持在 `DiagnosisService`）。
- 不重新判断风险等级、状态或数值——这些来自 `assemble-report` 组装的原始诊断结果。
- 不做任务拆解或冲突消解（那是星航者的职责，库存通是叶子专家 Agent）。
- 不直接提交调拨、促销、采购变更等动作。
- 不访问 PostgreSQL 或 NebulaGraph（数据访问仍通过 `GraphRepository`/`DiagnosisService`）。

## 后续 Agent 模板

沿用 `starship_agent/README.md` 里定义的模板：

```text
<agent_name>/
  api/
  schemas/
  services/
  prompts/
  README.md
```

远见者、汇聚 Agent 的对应包（`forecast_agent/`、`cognition_agent/`）后续按同样结构新增。
