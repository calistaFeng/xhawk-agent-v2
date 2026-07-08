# 星航者 Agent 独立运行时目录开发摘要

## 背景

本次实现星航者 Agent 运行时模块。目标是把星航者相关 API、Schema、Service、Prompt 和说明文档集中到独立目录，避免继续堆在 `app/` 通用业务层中。

## 实现内容

- 新增 `starship_agent/` 独立模块：
  - `api/router.py`：提供 `/api/v1/starship/plan` 与 `/api/v1/starship/synthesize`。
  - `schemas/planning.py`：定义 `IntentRecognition`、`TaskPlan`、`Subtask`、`AgentTaskEnvelope`、`PlanningRequest`、`PlanningResponse`。
  - `schemas/synthesis.py`：定义 `AgentResultEnvelope`、`ConflictResolution`、`DecisionSynthesis`、`OrchestratedReasonCard`、`SynthesisRequest`、`SynthesisResponse`。
  - `services/planner.py`：第一版确定性意图识别和任务拆解，不直接调用诊断工具或 LLM。
  - `services/synthesizer.py`：第一版确定性证据收敛和 Reason Card 组织，不重算 DII、FEFO、调拨净收益或预测指标。
  - `prompts/`：沉淀 Planning 与 Synthesis System Prompt。
- 在 `app/main.py` 挂载星航者路由，保持现有诊断、图谱、语义查询、Repository 和 Method Provider 不搬迁。
- 更新 `pyproject.toml`，纳入 `xhawk.starship_agent` 包和 prompt markdown 包数据。
- 更新 `openapi-tools.yaml` 和 `docs/dify-facing-contract.md`，让 Dify 可显式调用星航者规划和收敛工具。
- 更新 `docs/project-structure.md`，明确后续独立 Agent 的目录模板。
- 新增 `tests/test_starship_agent.py`，覆盖规划和收敛端点的 smoke/contract。

## 关键边界

- 星航者只做任务规划和多 Agent 结果收敛。
- 当前业务事实仍来自 FastAPI Tool、Repository 或专业 Agent 输出。
- 知识库只解释规则、指标、字段和 SOP。
- 动作建议必须交给知行者确认；`SUBMITTED` 不代表 ERP/WMS/TMS 已执行完成。
- 图谱探索必须走语义层白名单或固定 adapter，不允许 Agent 自由拼接 nGQL。

## 验证建议

```powershell
pytest tests/test_starship_agent.py tests/test_dify_contract.py tests/test_graph_contract.py
ruff check starship_agent app/main.py tests/test_starship_agent.py
```
