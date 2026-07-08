# 星航者 Agent - Dify 双 LLM 与 Skill 校验开发摘要

## 背景

上一版 `starship_agent/` 实现了后端规则式 `/api/v1/starship/plan` 与 `/api/v1/starship/synthesize`，但这不符合《星航者 Agent 设计：Skills 化意图识别与目标拆解》的 A 路线。A 路线要求真正的星航者智能执行发生在 Dify Workflow 的 Planning LLM 与 Aggregator LLM，FastAPI 只做输出校验。

## 本次调整

- 新增 `dify_knowledg_retrieval/starvoyager-skills.md`：
  - S001 `intent_recognition`
  - S002 `goal_decomposition`
  - S003 `conflict_resolution`
  - S004 `strategy_ranking`
- 将 `starship_agent/api/router.py` 改为只暴露：
  - `POST /api/v1/agent/validate-skill-output`
- 删除后端规则式规划/收敛执行器：
  - `starship_agent/services/planner.py`
  - `starship_agent/services/synthesizer.py`
- 将 `starship_agent/schemas/` 调整为 Dify LLM 输出契约：
  - `PlanningOutput`
  - `AggregationOutput`
  - `ValidateSkillOutputRequest`
  - `ValidateSkillOutputResponse`
- 更新 `app/main.py`，不再实例化 `StarshipPlanner` / `StarshipSynthesizer`。
- 更新 `openapi-tools.yaml`，移除 `starship_plan` / `starship_synthesize`，新增 `validate_skill_output`。
- 更新 `docs/dify-facing-contract.md`、`docs/project-structure.md`、`starship_agent/README.md` 和星航者设计文档中的实现落位说明。
- 重写 `tests/test_starship_agent.py`：
  - 校验合法 `goal_decomposition`
  - 校验动作场景缺少知行者时返回 warning
  - 校验合法 `strategy_ranking`
  - 校验非法 intent schema 返回 `valid=false`
  - 校验 `/api/v1/starship/plan` 不再作为后备路径保留

## 关键边界

- FastAPI 不替 LLM 执行规划或收敛。
- Dify Planning LLM 输出 `PlanningOutput` 后调用校验工具。
- Dify Aggregator LLM 输出 `AggregationOutput` 后调用校验工具。
- 校验接口只返回 `valid`、`errors`、`warnings`。
- `warnings` 不阻断 Workflow，但应写入调试变量或日志。
- `valid=false` 时，Dify 应让 LLM 根据 `errors` 修正并重试。

## 验证

```powershell
ruff check starship_agent app\main.py tests\test_starship_agent.py
mypy starship_agent app\main.py
pytest tests\test_starship_agent.py tests\test_dify_contract.py tests\test_graph_contract.py
python -c "import pathlib, yaml; yaml.safe_load(pathlib.Path('openapi-tools.yaml').read_text(encoding='utf-8')); print('openapi yaml ok')"
pytest
```

验证结果：

- `ruff` 通过
- `mypy` 通过
- 局部契约测试 `16 passed`
- OpenAPI YAML 解析通过
- 完整测试 `46 passed`

## 2026-07-08 方案 A 企业级 Planning Core

本次按 `docs/starship-agent-react-planning-roadmap.md` 的方案 A 开始夯实星航者 Planning：

- 扩展 `starship_agent/schemas/planning.py`：
  - `IntentRecognition` 新增 `primary_intent`、`secondary_intents`、`evidence`、`missing_slots`、`requires_clarification`、`clarification_question`。
  - `TaskPlan` 新增 `react_trace`。
  - `Subtask` 新增 `routing_reason`、`depends_on`。
  - 新增 `ReactTraceStep`，用于记录规划型 ReAct 审计摘要。
- 增强 `starship_agent/api/router.py`：
  - 未登记工具进入 `errors`。
  - 自由 SQL / nGQL / raw query 类工具进入 `errors`。
  - 校验动作闸门、解释类路由、L4/L5/SIM/ACTION 缺失槽位、primary intent 与 level 一致性。
  - 对缺失 `react_trace` 或 `routing_reason` 给出 warning，保持旧 payload 向后兼容。
- 升级 Planning 侧 Skill 和 Prompt：
  - `intent_recognition.md` 增加受控意图 taxonomy、证据、槽位、澄清策略。
  - `goal_decomposition.md` 增加 ReAct trace、路由矩阵、依赖关系、动作闸门。
  - `planning_system.md` 增加企业级 PlanningOutput 示例和硬边界。
- 重新生成：
  - `starship_agent/skills/bundles/starvoyager-skills.md`
  - `dify_knowledg_retrieval/starvoyager-skills.md`
- 同步 `openapi-tools.yaml` 的 Planning schema 和示例。
- 扩展 `tests/test_starship_agent.py` golden cases：
  - 新版合法 `goal_decomposition` 无 warning。
  - 自由 nGQL 工具被拒绝。
  - L4 缺少 `sku_ids` 时提示澄清。
  - EXPLAIN 意图误路由到诊断工具时给出 warning。

验证命令：

```powershell
python -m starship_agent.skills.build_bundle --check
python -m pytest tests/test_starship_agent.py tests/test_dify_starship_workflow_dsl.py tests/test_dify_contract.py
ruff check starship_agent tests/test_starship_agent.py
python -c "import yaml, pathlib; yaml.safe_load(pathlib.Path('openapi-tools.yaml').read_text(encoding='utf-8')); print('openapi yaml ok')"
```

验证结果：

- `starvoyager skills bundle ok`
- 定向测试 `19 passed`
- `ruff` 通过
- OpenAPI YAML 解析通过
