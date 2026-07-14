# 星航者 Agent Registry 与库存通 Agent 节点校验开发摘要

日期：2026-07-10

## 背景

星航者需要从“Prompt 里记住下游 Agent”升级为“读取 Agent Registry 后再规划和校验”。库存通在 Dify 侧必须作为 Agent 节点出现，内部唯一事实工具为 `inventory_analyze`；旧的 `diagnose_l1/l2/l3` 不再作为星航者或 Dify 库存通的外部路由工具兼容。

## 本轮实现

- 新增 `starship_agent/agents/registry.yaml`，登记星航者、库存通、远见者、采购通、补给通、知行者的状态、职责、工具白名单和 handoff 规则。
- 新增 `starship_agent/agents_registry/schemas/registry_schema.py`，定义 `AgentCard`、`AgentRegistry`、`HandoffRule`。
- 新增 `starship_agent/agents_registry/services/registry_service.py`，提供注册表加载、按 ID/名称查询、已知工具集合、Planning Prompt 文本渲染能力。
- 增强 `starship_agent/api/router.py` 中的 `validate_skill_output(goal_decomposition)`：
  - `assigned_agent` 必须存在于 Agent Registry。
  - `required_tools` 必须属于该 Agent 的 `tool_whitelist`。
  - 库存通只能使用 `inventory_analyze`。
  - 自由 SQL/nGQL/raw query 继续直接失败。
  - `handoff_only` Agent 若被当作已执行事实来源，会被拦截或警告。
- 更新星航者 Planning Prompt 和 `goal_decomposition` Skill 源文件，并重建 `starvoyager-skills.md` bundle。
- 新增 `tests/test_agent_registry.py`，并扩展 `tests/test_starship_agent.py` 的越权工具、未知 Agent、handoff_only 事实来源测试。
- 新增 `starship_agent/schemas/task_result.py`，定义 `AgentTaskResult`、`AgentEvidence`、`HandoffRequest`，要求下游 Agent 返回结构化任务结果。
- 增强 `inventory_agent/services/agent_service.py`，新增 `analyze_as_agent_task_result()` 和 `to_agent_task_result()`，可将 `InventoryAnalysisResult` 包装成星航者可聚合的 `AgentTaskResult`。
- 扩展 `tests/test_inventory_agent.py`，验证库存通结果可包装为 `AgentTaskResult`，并能根据“调拨/临期/批次”等语义生成补给通 handoff。
- 更新 `docs/dify-multi-agent-workflow-spec.md`、`docs/multi-agent-boundaries-and-schemas.md`、`docs/认知层诊断智能体数据获取架构设计.md` 和 `dify_knowledg_retrieval/dify-knowledge-retrieval-inventory-agent.md`，统一表述为“库存通是 Dify Agent 节点，唯一事实工具是 `inventory_analyze`”。

## 关键决策

- 不再兼容库存通旧直连工具：`diagnose_l1/l2/l3` 不属于 Agent Registry 的已知工具集合。
- Dify 中库存通必须是 Agent 节点；`inventory_analyze` 是该 Agent 节点内部唯一事实工具。
- 补给通、采购通、知行者当前先以 `handoff_only` 进入 Registry，让星航者知道下一步交给谁，但不能把它们描述成已完成事实来源。

## 验证

已通过：

- `python -m pytest tests/test_agent_registry.py tests/test_starship_agent.py tests/test_inventory_agent.py -q`：26 passed

待继续执行：

- `python -m starship_agent.skills.build_bundle --check`
- `pytest tests/test_dify_contract.py tests/test_dify_starship_workflow_dsl.py`
- `python -m ruff check starship_agent tests/test_agent_registry.py tests/test_starship_agent.py tests/test_inventory_agent.py`
- `python -m mypy starship_agent tests/test_agent_registry.py tests/test_starship_agent.py`

