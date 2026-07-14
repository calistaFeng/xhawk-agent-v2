# 星航者 Agent ReAct Planning 路线：先 A 后 C

本文档记录星航者 Agent 的阶段化实现决策：**先采用方案 A 夯实企业级意图识别、目标拆解、任务规划和路由校验；后续再升级到方案 C，引入 Dify Agent 节点的动态 ReAct 工具调用**。

相关文档：

- `docs/星航者Agent设计-Skills化意图识别与目标拆解.md`
- `docs/dify-multi-agent-workflow-spec.md`
- `docs/multi-agent-boundaries-and-schemas.md`
- `starship_agent/README.md`

## 1. 当前决策

### 1.1 阶段路线

| 阶段 | 方案 | 目标 | 是否当前实施 |
|---|---|---|---|
| P1 | 方案 A：Dify LLM 内部 ReAct + 后端强校验 | 把星航者的意图识别、目标拆解、路由和动作闸门做准、做稳、可测试 | 是 |
| P2 | 方案 C：Dify Agent 节点 ReAct + 工具白名单 | 让星航者具备观察工具结果后动态选择下一步工具或专业 Agent 的能力 | 后续 |

### 1.2 为什么先做 A

当前 `starship_agent/` 已经具备以下基础：

- Dify Workflow 中有 `Starship Planning LLM` 和 `Starship Aggregator LLM`。
- `starship_agent/skills/` 已拆分 `intent_recognition`、`goal_decomposition`、`conflict_resolution`、`strategy_ranking`。
- FastAPI 已提供 `/api/v1/agent/validate-skill-output`，用于校验 LLM 输出结构。
- 专业能力仍由稳定工具承载，例如 `diagnose_l1` 到 `diagnose_l5`、`run_simulation`、`submit_actions`、`semantic_query`。

因此第一阶段最重要的不是让星航者自由调用工具，而是先让星航者稳定回答：

1. 用户真正意图是什么。
2. 任务属于库存诊断、预测解释、采购干预、调拨批次、动作执行，还是规则解释。
3. 缺少哪些必要参数，是否需要澄清。
4. 应该调度哪些专业 Agent。
5. 每个专业 Agent 应该使用哪些白名单工具。
6. 是否涉及动作提交，是否必须交给知行者二次确认。

这些能力稳定后，再升级到 Dify Agent 节点的动态 ReAct，风险会小很多。

## 2. 方案 A：Dify LLM 内部 ReAct + 后端强校验

### 2.1 目标

方案 A 的目标是把星航者 Planning 做成企业级“规划大脑”，但不让它自由调用工具。

```text
用户问题
-> Parameter Extractor
-> Context Pack Builder
-> Knowledge Retrieval
-> Starship Planning LLM
   -> 内部执行 ReAct Planning
   -> 输出结构化 PlanningOutput
-> validate_skill_output
-> 固定 Dify Tool / 专业 Agent 节点
-> Starship Aggregator LLM
-> validate_skill_output
-> Final Answer
```

这里的 ReAct 是“规划型 ReAct”，不是自由工具调用：

| ReAct 步骤 | 在方案 A 中的含义 |
|---|---|
| Thought | 分析用户真实目标、业务语境和风险边界。 |
| Observe | 读取参数抽取结果、Context Pack、知识库解释材料和可用工具白名单。 |
| Decide | 判断意图、任务类型、置信度、缺失槽位和是否需要动作。 |
| Route | 选择库存通、远见者、采购通、补给通、知行者等专业 Agent。 |
| Plan | 输出可校验的 `PlanningOutput`，供后续 Workflow 执行。 |

### 2.2 第一阶段要增强的模块

| 文件 / 模块 | 改造方向 |
|---|---|
| `starship_agent/schemas/planning.py` | 扩展 `IntentRecognition`、`Subtask`、`TaskPlan`，加入意图分类、槽位、澄清、路由理由和 ReAct trace。 |
| `starship_agent/api/router.py` | 增强 `validate_skill_output` 的语义校验，检查工具白名单、动作闸门、Agent 分派和缺失参数。 |
| `starship_agent/prompts/planning_system.md` | 写入企业级 ReAct Planning 规则和硬边界。 |
| `starship_agent/skills/planning/intent_recognition.md` | 从简单路由表升级为意图 taxonomy、证据、置信度、缺失槽位和澄清策略。 |
| `starship_agent/skills/planning/goal_decomposition.md` | 从子任务列表升级为可执行 TaskPlan，包括依赖关系、路由理由、工具白名单和输出契约。 |
| `starship_agent/skills/bundles/starvoyager-skills.md` | 由拆分 Skill 重新生成，不手工修改。 |
| `dify_knowledg_retrieval/starvoyager-skills.md` | 同步生成给 Dify 知识库或画布引用。 |
| `tests/test_starship_agent.py` | 增加企业级 golden cases，覆盖意图识别、目标拆解、动作闸门和错误路由防回归。 |
| `tests/test_dify_starship_workflow_dsl.py` | 继续保护 DSL 导入、Tool 参数和 `validate_skill_output` 绑定。 |
| `openapi-tools.yaml` | 如果 schema 字段扩展影响 OpenAPI，必须同步更新。 |

### 2.3 建议的企业级 PlanningOutput

```json
{
  "intent": {
    "primary_intent": "inventory_risk_diagnosis",
    "secondary_intents": ["replenishment_decision", "batch_risk_check"],
    "intent_level": "L5",
    "task_type": "mixed",
    "user_goal": "判断水蜜桃库存高的问题是否可以通过调拨和批次处理降低风险",
    "confidence": "high",
    "evidence": [
      "用户提到库存高",
      "用户提到调拨",
      "用户提到临期或批次处理"
    ],
    "missing_slots": [],
    "requires_clarification": false,
    "clarification_question": "",
    "requires_forecast": false,
    "requires_action": false
  },
  "task_plan": {
    "goal": "降低水蜜桃高库存和临期批次风险",
    "planning_rationale": "用户目标同时涉及库存诊断、调拨决策和批次效期校验，应先由库存通识别 SKU 风险，再由补给通校验调拨和批次可执行性。",
    "react_trace": [
      {
        "thought": "用户不是只问库存现状，而是在寻找处理方案。",
        "observation": "问题包含库存高、调拨、临期批次三个信号。",
        "decision": "需要库存通和补给通，暂不直接进入知行者。"
      }
    ],
    "subtasks": [
      {
        "task_id": "T1",
        "assigned_agent": "库存通",
        "objective": "识别目标 SKU 的库存风险、风险等级和动作候选。",
        "required_tools": ["inventory_analyze"],
        "routing_reason": "用户问题包含 SKU 或商品库存风险。",
        "depends_on": [],
        "expected_output": "InventoryDiagnosisInsight"
      },
      {
        "task_id": "T2",
        "assigned_agent": "补给通",
        "objective": "判断调拨净收益、批次效期和 FEFO 可执行性。",
        "required_tools": ["diagnose_l4", "diagnose_l5"],
        "routing_reason": "用户问题包含调拨和临期批次处理。",
        "depends_on": ["T1"],
        "expected_output": "ReplenishmentFeasibilityResult"
      }
    ],
    "execution_gate": "所有动作建议必须交给知行者二次确认"
  }
}
```

### 2.4 意图 taxonomy

第一阶段建议将 `primary_intent` 固化为受控枚举，避免 LLM 每次生成新名字。

| primary_intent | 典型问题 | 默认 Agent | 常用工具 |
|---|---|---|---|
| `global_inventory_health` | 全局库存健康、整体风险 | 库存通 | `diagnose_l1` |
| `category_inventory_risk` | 品类库存结构、品类超储 | 库存通 | `diagnose_l2` |
| `sku_inventory_risk` | SKU 或仓库 SKU 风险 | 库存通 | `diagnose_l3` |
| `demand_forecast_explanation` | 需求趋势、预测偏差、生命周期 | 远见者 | `semantic_query`、后续预测工具 |
| `procurement_intervention` | PO、停采、减采、采购动作 | 采购通 | `diagnose_l3`、后续 PO 工具 |
| `replenishment_decision` | 调拨、仓间平衡、净收益 | 补给通 | `diagnose_l4` |
| `batch_fefo_check` | 批次、临期、效期、FEFO | 补给通 | `diagnose_l5` |
| `simulation_what_if` | 仿真、模拟、what-if | 星航者 / 补给通 | `run_simulation` |
| `action_submission` | 确认提交、审批、执行动作 | 知行者 | `submit_actions` |
| `ontology_or_rule_explanation` | 字段、规则、指标、本体解释 | 星航者 | `semantic_query` |

### 2.5 路由矩阵

| 条件 | 必选 Agent | 可选 Agent | 校验规则 |
|---|---|---|---|
| `intent_level=L1` | 库存通 | 星航者 | 必须包含 `diagnose_l1`。 |
| `intent_level=L2` | 库存通 | 远见者 | 必须包含 `diagnose_l2`。 |
| `intent_level=L3` | 库存通 | 远见者、采购通 | 必须包含 `diagnose_l3`。 |
| `intent_level=L4` | 补给通 | 库存通、星航者 | 必须包含 `diagnose_l4`，若缺少 SKU 应澄清。 |
| `intent_level=L5` | 补给通 | 库存通 | 必须包含 `diagnose_l5`；如前置风险未明，可先跑 L3。 |
| `intent_level=SIM` | 星航者 | 补给通、远见者 | 必须包含 `run_simulation`。 |
| `intent_level=ACTION` | 知行者 | 星航者 | 必须包含 `submit_actions`，且需有动作确认语义。 |
| `intent_level=EXPLAIN` | 星航者 | 无 | 只能走解释和语义查询，不生成当前事实。 |

### 2.6 强校验规则

后端校验不是替 LLM 规划，而是守住企业边界。

| 校验项 | 失败或警告条件 |
|---|---|
| 工具白名单 | `required_tools` 包含未登记工具。 |
| Agent 白名单 | `assigned_agent` 不属于库存通、远见者、采购通、补给通、知行者。 |
| 动作闸门 | `requires_action=true` 但未分派知行者。 |
| 执行边界 | `execution_gate` 未明确“动作建议必须交给知行者二次确认”。 |
| 预测边界 | 分派远见者但 `requires_forecast=false` 时给出 warning。 |
| 澄清策略 | `requires_clarification=true` 但 `clarification_question` 为空。 |
| 槽位缺失 | L4/L5/SIM/ACTION 缺少关键 `sku_ids`、`warehouse_scope`、`action_ids` 时提示补齐或澄清。 |
| 路由一致性 | `primary_intent` 与 `intent_level`、`required_tools` 明显不匹配。 |
| 禁止自由查询 | 不允许 `required_tools` 中出现自由 SQL、自由 nGQL 或未治理图查询。 |

### 2.7 A 方案验收标准

第一阶段完成后，应满足：

- `intent_recognition` 能识别 10 类受控意图，不随意生成新意图名。
- `goal_decomposition` 能输出稳定 TaskPlan，包含子任务、依赖关系、路由理由和工具白名单。
- 对缺少关键槽位的问题，能输出澄清策略，而不是盲目下发工具。
- 对动作类请求，必须分派知行者，并保留二次确认边界。
- 对解释类请求，不调用诊断或执行工具，不生成当前业务事实。
- golden cases 覆盖库存、预测、采购、调拨、批次、仿真、动作、解释和混合任务。
- `python -m starship_agent.skills.build_bundle --check` 通过。
- `python -m pytest tests/test_starship_agent.py tests/test_dify_starship_workflow_dsl.py` 通过。

## 3. 方案 C：Dify Agent 节点 ReAct + 工具白名单

### 3.1 目标

方案 C 是后续升级目标：让星航者在 Dify Agent 节点中根据工具返回动态决定下一步，而不是完全依赖固定 Workflow 路由。

```text
用户问题
-> Context Pack
-> Starship Agent 节点
   -> Thought
   -> Action: 调用白名单工具
   -> Observation: 读取工具返回
   -> Thought
   -> Action: 调用下一步工具或专业 Agent
   -> Final: 生成 TaskPlan / ReasonCard
-> validate_skill_output / safety gate
-> Human approval / 知行者
```

### 3.2 C 方案的工具白名单

第一批只开放低风险只读工具：

| 工具 | 是否首批开放 | 说明 |
|---|---|---|
| `validate_skill_output` | 是 | 校验规划或收敛输出。 |
| `semantic_query` | 是 | 只走语义层白名单，不允许自由 nGQL。 |
| `diagnose_l1` | 是 | 全局库存诊断。 |
| `diagnose_l2` | 是 | 品类库存诊断。 |
| `diagnose_l3` | 是 | SKU 库存诊断。 |
| `diagnose_l4` | 是 | 调拨方案和净收益。 |
| `diagnose_l5` | 是 | 批次、效期、FEFO。 |
| `run_simulation` | 试点后开放 | 涉及方案对比，需确认输入稳定。 |
| `submit_actions` | 不首批开放 | 必须经过 Human Input 和知行者动作确认后再开放。 |

### 3.3 推荐试点场景

不要一开始把所有场景切到 C。建议先试点一个高价值复杂场景：

```text
“某 SKU 库存高，帮我判断是否可以调拨、是否有临期批次、下一步怎么处理。”
```

该场景天然需要多步观察：

1. 先调用 `diagnose_l3` 确认 SKU 库存风险。
2. 如果存在调拨候选，调用 `diagnose_l4`。
3. 如果工具提示需要批次校验或用户提到临期，调用 `diagnose_l5`。
4. 汇总证据，输出 ReasonCard。
5. 如需执行动作，只生成待确认动作包，不直接调用 `submit_actions`。

### 3.4 C 方案 ReAct trace

未来需要将 Agent 节点的 ReAct 过程落成可审计 trace。

```json
{
  "trace": [
    {
      "thought": "用户问题包含调拨收益，需要 L4 能力。",
      "action": "diagnose_l4",
      "action_input": {
        "sku_ids": ["MAT-FR-005"],
        "warehouse_scope": ["SH001"]
      },
      "observation_summary": "存在可调拨方案，但需要批次效期校验。"
    },
    {
      "thought": "工具提示需要 L5，继续调用批次校验。",
      "action": "diagnose_l5",
      "action_input": {
        "sku_ids": ["MAT-FR-005"]
      },
      "observation_summary": "部分批次临期，需要 FEFO 处理。"
    }
  ],
  "final_plan": {}
}
```

### 3.5 C 方案上线前置条件

必须先满足以下条件再升级：

- A 方案 golden cases 稳定通过。
- Tool schema 全部稳定，数组参数统一使用 `[]`，不能出现逗号字符串或 `null`。
- Dify Agent 节点能稳定绑定 OpenAPI Tool。
- 所有工具有明确权限等级：只读、仿真、待确认写入、外部写入。
- `submit_actions` 默认不开放给 Starship Agent 节点，只能由知行者在确认后调用。
- 能记录 Agent trace，至少包含 action、action_input、observation_summary。
- 有 smoke test 或回放机制验证 Agent 没有漏调、乱调、多调关键工具。

## 4. A 到 C 的迁移方式

### 4.1 保留不变的资产

| 资产 | A 阶段用途 | C 阶段用途 |
|---|---|---|
| `IntentRecognition` | Planning LLM 输出契约 | Agent 节点最终规划契约 |
| `TaskPlan` | 固定 Workflow 路由输入 | Agent 动态路由后的审计产物 |
| `validate_skill_output` | 校验 LLM 输出 | 校验 Agent 最终输出 |
| `starvoyager-skills.md` | Planning/Aggregation prompt 依据 | Agent 工具使用和边界手册 |
| golden cases | 规划输出测试 | 动态工具调用回放测试 |

### 4.2 迁移步骤

1. 完成 A 方案 schema、skill、prompt 和 validator 增强。
2. 用真实业务问题补齐 golden cases。
3. 在 Dify 中保留原双 LLM Workflow 作为主线。
4. 新建一个实验性 Starship Agent 节点，只接只读工具。
5. 选择 L3 -> L4 -> L5 的补给复杂场景试点。
6. 记录 Agent trace，并和 A 方案 TaskPlan 做对比。
7. 稳定后再逐步扩大到预测、采购和仿真场景。
8. 最后再评估是否开放知行者动作提交链路。

## 5. 不做的事情

当前阶段明确不做：

- 不恢复 `/api/v1/starship/plan` 作为后端 planner。
- 不让 FastAPI 替 Dify LLM 做自由规划。
- 不让 Agent 直接拼接 SQL 或自由 nGQL。
- 不让知识库生成当前库存、金额、批次、PO 或动作事实。
- 不让星航者直接提交调拨、促销、停采、减采或采购变更。
- 不把 `SUBMITTED` 解释成 ERP/WMS/TMS 已执行完成。

## 6. 第一阶段开发清单

按方案 A 开始时，建议顺序如下：

1. 扩展 `starship_agent/schemas/planning.py`。
2. 增强 `starship_agent/skills/planning/intent_recognition.md`。
3. 增强 `starship_agent/skills/planning/goal_decomposition.md`。
4. 更新 `starship_agent/prompts/planning_system.md`。
5. 增强 `starship_agent/api/router.py` 的语义校验。
6. 运行 `python -m starship_agent.skills.build_bundle` 同步 bundle。
7. 如 OpenAPI schema 变化，更新 `openapi-tools.yaml`。
8. 补齐 `tests/test_starship_agent.py` 的 golden cases。
9. 运行：

```powershell
python -m starship_agent.skills.build_bundle --check
python -m pytest tests/test_starship_agent.py tests/test_dify_starship_workflow_dsl.py
python -m pytest
```

## 7. 设计结论

星航者的企业级化应先解决稳定性，再追求自主性。

- 方案 A 是地基：让星航者识别准、拆解准、路由准、校验准。
- 方案 C 是升级：让星航者能基于工具观察动态决策下一步。
- 当前实施选择 A，后续在补给通复杂场景中试点 C。

最终目标不是在 A 和 C 中二选一，而是形成组合：

```text
A 的强契约、强校验、强回归
+
C 的动态观察、动态工具调用、动态任务推进
=
企业级星航者 Agent
```
