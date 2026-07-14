# 星航者 Agent Registry 与库存通 Agent 节点企业级设计

日期：2026-07-10

## Context

当前阶段目标是把星航者 Agent 和库存通 Agent 从 MVP 工具链升级为企业级 Agent 编排能力。库存通在 Dify 画布中必须作为专业 Agent 节点出现，不使用 `Tool Node inventory_analyze + Inventory Reason Card LLM` 的过渡形态。库存通 Agent 节点内部唯一事实工具是 `inventory_analyze`，L1/L2/L3 诊断、分布、对比、事实查询、趋势基线和根因下钻都属于库存通后端内部技能。

星航者负责意图识别、任务拆解、Agent 路由、结果聚合、冲突收敛、策略排序和最终经营语言表达。星航者不重算库存指标，不越过库存通获取库存事实，不直接执行动作。

## Verified Current State

| 组件 | 当前状态 | 结论 |
|---|---|---|
| `inventory_agent` | 已有 `agent_service.py`、`analysis_planner.py`、`analysis_executor.py`、`diagnosis_service.py` 和 L1/L2/L3 服务 | 库存通后端统一入口和内部技能基础已具备 |
| `inventory_analyze` | 已在 `openapi-tools.yaml` 和 `docs/dify-facing-contract.md` 中作为库存通统一入口 | 可作为 Dify 库存通 Agent 的唯一事实工具 |
| `starship_agent` | 已有 `validate_skill_output`、Planning/Synthesis schema、skills bundle | 星航者已有校验入口，但工具白名单仍是代码内常量，缺少 Agent Registry |
| Dify 文档 | 已新增库存通 Agent 节点配置文档和知识库说明 | 需要锁定“必须是 Agent 节点”，不能回退到 Tool Node 过渡形态 |

## Recommended Approach

采用“Agent Registry + Validator Gate + Dify Agent Node”的企业级最小闭环：

```text
用户问题
 -> 星航者 Planning LLM
 -> Agent Registry Context
 -> validate_skill_output(goal_decomposition)
 -> 库存通 Inventory Agent 节点
    -> inventory_analyze
 -> 星航者 Aggregator LLM
 -> validate_skill_output(strategy_ranking)
 -> Answer
```

关键原则：

- 星航者只能从 Agent Registry 中选择下游 Agent。
- Agent Registry 是 Agent 能力、状态、工具白名单和 handoff 边界的真相源。
- 库存通状态为 `active`，工具白名单只包含 `inventory_analyze`。
- 补给通、采购通、知行者可先进入注册表，但状态为 `handoff_only` 或 `planned`。
- Dify 库存通必须是 Agent 节点；禁止使用 Tool Node + Reason Card 的过渡方案。

## Scope

### 本阶段要做

1. 新增 Agent Registry，定义库存通、补给通、采购通、知行者等 Agent 的能力、状态、工具白名单、输入输出契约和 handoff 规则。
2. 新增 Agent Registry Service，把注册表渲染为 `available_agents_text` 和 `agent_tool_policy_text`，供星航者 Planning LLM 使用。
3. 增强 `validate_skill_output(goal_decomposition)`，基于注册表校验 `assigned_agent`、`required_tools`、Agent 状态和越权工具。
4. 锁定库存通 Dify Agent 节点：节点形态必须为 Dify Agent，唯一事实工具为 `inventory_analyze`。
5. 增加测试，覆盖 Agent Registry 解析、工具白名单、planned/handoff_only Agent 边界、库存通越权工具失败。

### 本阶段不做

- 不引入 A2A 协议。
- 不封装 MCP tools 作为当前主链路。
- 不做独立多 Agent Runtime。
- 不在库存通 Agent 节点里配置 `diagnose_l1/l2/l3`、`diagnose_l4/l5` 或 `submit_actions`。
- 不让星航者或库存通 LLM 直接生成 SQL/nGQL。

## Data Models

### Agent Registry

```yaml
version: 1
agents:
  - id: inventory
    name: 库存通
    dify_node: 库存通 Inventory Agent
    layer: cognitive
    status: active
    responsibilities:
      - 库存事实查询
      - 库存分布分析
      - 库存对比分析
      - 库存趋势证据判断
      - L1-L3 内部诊断下钻
    non_responsibilities:
      - L4/L5 批次和调拨可行性
      - 采购变更
      - 动作提交
    intent_patterns:
      - 库存异常
      - 库存分布
      - 品类风险
      - SKU 风险
      - 在途库存
      - 根因分析
    tool_whitelist:
      - inventory_analyze
    input_contract: InventoryAnalysisTask
    output_contract: InventoryAnalysisResult
    handoff_rules:
      - condition: 需要调拨、批次效期、FEFO
        target_agent: replenishment
      - condition: 需要采购调整、PO 变更
        target_agent: procurement
      - condition: 需要提交或执行动作
        target_agent: execution

  - id: replenishment
    name: 补给通
    layer: decision
    status: handoff_only
    tool_whitelist:
      - diagnose_l4
      - diagnose_l5

  - id: procurement
    name: 采购通
    layer: decision
    status: handoff_only
    tool_whitelist: []

  - id: execution
    name: 知行者
    layer: execution
    status: handoff_only
    tool_whitelist:
      - submit_actions
```

### AgentTaskResult

```json
{
  "task_id": "T1",
  "agent_id": "inventory",
  "agent_name": "库存通",
  "status": "OK",
  "summary": "",
  "result": {},
  "evidence": [],
  "missing_evidence": [],
  "risk_events": [],
  "action_recommendations": [],
  "handoff_requests": [],
  "next_steps": []
}
```

## Implementation Plan

### Phase 1：Agent Registry 基础

新增文件：

| 文件 | 变更 |
|---|---|
| `starship_agent/agents_registry/registry.yaml` | 定义下游 Agent 能力、状态、工具白名单和 handoff 规则 |
| `starship_agent/agents_registry/schemas/registry_schema.py` | 定义 `AgentCard`、`AgentRegistry`、`HandoffRule` |
| `starship_agent/agents_registry/services/registry_service.py` | 读取注册表，校验唯一性，渲染 Planning 上下文 |
| `tests/test_agent_registry.py` | 覆盖注册表解析、Agent ID 唯一、handoff 目标存在、工具白名单合法 |

### Phase 2：星航者校验门增强

修改文件：

| 文件 | 变更 |
|---|---|
| `starship_agent/api/router.py` | `validate_skill_output(goal_decomposition)` 从 Registry 校验 Agent 和工具 |
| `starship_agent/schemas/planning.py` | 保持 `assigned_agent` 中文名称，同时通过 Registry 映射到 Agent ID |
| `tests/test_starship_agent.py` | 增加库存通越权工具、未知 Agent、planned/handoff_only 越权执行失败用例 |

必须校验：

- `assigned_agent` 必须存在于 Registry。
- `required_tools` 必须属于该 Agent 的 `tool_whitelist`。
- 库存通只能要求 `inventory_analyze`。
- `diagnose_l1/l2/l3` 不能作为库存通 Dify Agent 工具。
- `handoff_only` Agent 不能被当作已经执行的事实来源。
- 自由 SQL/nGQL 工具仍然强制失败。

### Phase 3：Dify Agent 节点锁定

修改文件：

| 文件 | 变更 |
|---|---|
| `docs/dify-inventory-agent-node-config.md` | 明确库存通必须是 Dify Agent 节点，禁止 Tool Node 过渡形态 |
| `dify_knowledg_retrieval/starvoyager-skills.md` | 加入 Agent Registry 使用规则 |
| `docs/dify-multi-agent-workflow-spec.md` | 明确 Context Pack Builder 注入 `available_agents_text`、`agent_tool_policy_text` |
| `tests/test_dify_starship_workflow_dsl.py` | 后续检查库存通节点使用 Agent 节点和 `inventory_analyze` |

### Phase 4：库存通 AgentTaskResult 包装

修改文件：

| 文件 | 变更 |
|---|---|
| `inventory_agent/schemas/analysis.py` | 确认 `InventoryAnalysisResult` 能被包装为 AgentTaskResult |
| `inventory_agent/services/agent_service.py` | 保留库存通统一入口，必要时补充 handoff/missing_evidence 结构 |
| `tests/test_inventory_agent.py` | 覆盖 8 轮库存通 Agent 验收问题 |

## Acceptance Criteria

1. `starship_agent/agents_registry/registry.yaml` 能被服务层读取并校验通过。
2. Registry 中 `inventory` 为 `active`，且 `tool_whitelist=["inventory_analyze"]`。
3. 星航者规划中库存通任务使用 `inventory_analyze` 时校验通过。
4. 星航者规划中库存通任务使用 `diagnose_l1/l2/l3` 时校验失败。
5. 未登记 Agent 出现在 `assigned_agent` 时校验失败。
6. `handoff_only` Agent 被作为已执行事实来源时校验失败或警告。
7. Dify 库存通配置文档不再出现 Tool Node 过渡方案。
8. 8 个库存域验收问题都走库存通 Agent 节点，并由节点内部调用 `inventory_analyze`。
9. `missing_evidence` 能进入星航者最终回答。
10. 知识库只解释字段、规则和指标，不覆盖工具事实。

## Testing Plan

| 层级 | 测试 | 数量 |
|---|---|---|
| Unit | Agent Registry schema、唯一性、handoff 目标、状态枚举 | +6 |
| Unit | `validate_skill_output(goal_decomposition)` Registry 校验 | +6 |
| Integration | 库存通 8 轮 `inventory_analyze` 验收 | +8 |
| Contract | Dify OpenAPI 和星航者 Workflow 静态检查 | +2 |

建议命令：

```powershell
pytest tests/test_agent_registry.py
pytest tests/test_starship_agent.py
pytest tests/test_inventory_agent.py
pytest tests/test_dify_contract.py
```

## Rollback Plan

- Registry 相关改动可通过回退 `starship_agent/agents_registry/registry.yaml`、`registry_schema.py`、`registry_service.py` 和 validator 增强恢复旧校验逻辑。
- Dify 画布未导入前，文档改动不影响运行时。
- 如果 Registry 校验导致现有测试失败，先保留 schema 和 registry 文件，临时关闭 validator 中的强校验入口，但不得恢复库存通旧工具白名单。

## Out of Scope

- A2A 协议。
- MCP tool 封装。
- 独立 Agent Runtime。
- 补给通、采购通、知行者完整实现。
- ERP/WMS/TMS 真实动作执行。

