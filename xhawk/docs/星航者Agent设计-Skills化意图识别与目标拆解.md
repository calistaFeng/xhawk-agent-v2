# 星航者 Agent 设计：Skills 化意图识别与目标拆解

> 本文档定义 xHawk 平台星航者 Agent 的 Skills 化实现方案。将星航者的 Planning（意图识别+目标拆解）和 Aggregation（冲突收敛+方案排序）能力沉淀为 4 个可复用 Skill，通过 skills.md 技能手册驱动星航者 LLM 内嵌执行，FastAPI 提供输出校验。

> 后续企业级路线参见：`docs/starship-agent-react-planning-roadmap.md`。当前决策是先做方案 A（Dify LLM 内部 ReAct + 后端强校验），后续再升级方案 C（Dify Agent 节点 ReAct + 工具白名单）。

---

## 1. 设计背景与核心决策

### 1.1 设计背景

星航者是 xHawk 平台的全局编排 Agent，负责意图识别、任务分解、Agent 调度、冲突收敛和最终回答组织。当前处于阶段1（MVP），能力分散在 Dify Chatflow 的 Question Classifier + IF/ELSE Tool Router + LLM Reason Card 中，尚未显式化为独立 Agent。

本设计将星航者升级为阶段2（多 Agent Workflow），核心改造是把 Planning 和 Aggregation 能力做成 Skills，通过 skills.md 技能手册驱动 LLM 执行。

### 1.2 五项核心决策

| 决策项 | 选择 | 理由 |
|---|---|---|
| Skills 化范围 | Planning + Aggregation | 星航者两个核心阶段都做成 Skills，星航者变成 Skills 的编排者 |
| Skill 实现形态 | Prompt 模板 + Schema 为主，FastAPI 校验为辅 | MVP 阶段最务实，skills.md 驱动 LLM 内嵌执行 |
| 实现层次 | MVP + 预留接口 | 先验证闭环，设计上不堵死向阶段3演进路径 |
| Skill 粒度 | 4 个中粒度 Skill | 意图识别、目标拆解、冲突收敛、方案排序+ReasonCard |
| Skill 调用方式 | LLM 内嵌执行 | 星航者 LLM 读取 skills.md 后在同一个推理过程中执行 |

### 1.3 方案选择：方案 A（双节点 + skills.md 分层）

- skills.md 按 Planning/Aggregation 分组，两个 LLM 节点各自读取对应分组
- Planning LLM 和 Aggregator LLM 分离，中间天然有"等待 Agent 结果"的断点
- 演进性好——未来每个 Skill 可独立拆为 FastAPI 端点，skills.md 格式不变

### 1.4 与企业级方案的差距

本设计是阶段2 MVP，与企业级方案的差距通过预留接口处理：

| 企业级方案 | 本设计 | 预留方式 |
|---|---|---|
| Skill Registry（注册中心） | skills.md 静态文件 | skills.md 格式兼容未来注册表 |
| Skill 独立执行器 | LLM 内嵌执行 | Pydantic Schema 作为契约，未来可拆为 FastAPI 端点 |
| DAG 编排引擎 | 星航者 LLM 自行决定 | Code 节点解析 TaskPlan，未来可替换为 DAG 引擎 |
| Skill 可观测性 | LLM 输出 + 校验日志 | 预留 trace 字段 |
| Skill 版本管理 | 无 | skills.md 中预留 version 字段 |

---

## 2. 整体架构

### 2.1 三层架构

架构由**技能手册（skills.md）+ 两个 LLM 节点 + FastAPI 校验层**三部分组成，在 Dify Workflow 中编排。

```
┌─────────────────────────────────────────────────────────────────────────┐
│                         skills.md（技能手册）                             │
│                                                                         │
│  # Planning Skills                                                      │
│  ## intent_recognition（意图识别）                                       │
│  ## goal_decomposition（目标拆解）                                       │
│                                                                         │
│  # Aggregation Skills                                                   │
│  ## conflict_resolution（冲突收敛）                                      │
│  ## strategy_ranking（方案排序+ReasonCard）                              │
└─────────────────────────────────────────────────────────────────────────┘
          │                                    │
          ↓ Planning Skills                    ↓ Aggregation Skills
┌─────────────────────┐              ┌─────────────────────┐
│ 星航者 Planning LLM  │              │ 星航者 Aggregator LLM│
│                     │              │                     │
│ 内嵌执行：           │              │ 内嵌执行：           │
│ 1. intent_recognition│              │ 1. conflict_resolution│
│ 2. goal_decomposition│              │ 2. strategy_ranking  │
│                     │              │                     │
│ 输出：PlanningOutput │              │ 输出：AggregationOutput│
│      JSON            │              │      JSON            │
└─────────┬───────────┘              └──────────▲──────────┘
          │                                     │
          ↓ TaskPlan                            │ Agent结果
┌─────────────────────────────────────────────┐ │
│         Dify Workflow 并行分支               │ │
│  ┌──────────┬──────────┬──────────┐         │ │
│  │ 库存通    │ 远见者    │ 采购通/   │         │ │
│  │ diagnose │ forecast │ 补给通    │         │ │
│  └──────────┴──────────┴──────────┘         │ │
└─────────────────────────────────────────────┘ │
          │                                     │
    ↓                                            │
┌─────────────────────────────────────────────────────────────────────────┐
│                      FastAPI 校验层（预留接口）                            │
│                                                                         │
│  POST /api/v1/agent/validate-skill-output                               │
│  Pydantic Schema：PlanningOutput / AggregationOutput                     │
└─────────────────────────────────────────────────────────────────────────┘
```

### 2.2 核心设计原则

- **skills.md 是唯一技能定义源**：星航者 LLM 通过 System Prompt 内嵌读取技能手册
- **LLM 内嵌执行**：星航者 LLM 在一次推理中按 Skill 描述依次执行
- **双节点分离**：Planning LLM 和 Aggregator LLM 分离，中间有并行分支断点
- **FastAPI 只校验不执行**：后端校验 Skill 输出是否符合 Schema（预留演进接口）
- **Skill 与 Agent 解耦**：每个 Skill 有明确输入/输出 Schema，未来可独立为 FastAPI 端点
- **不做无关重构**：现有 Tool Node（L1-L5/SIM/ACTION）保留，只替换 Router 和 Reason Card

---

## 3. skills.md 技能手册设计

### 3.1 文件位置

```text
xhawk/starship_agent/skills/
  registry.yaml
  planning/
    intent_recognition.md
    goal_decomposition.md
  aggregation/
    conflict_resolution.md
    strategy_ranking.md
  bundles/
    starvoyager-skills.md
```

`starship_agent/skills/` 是唯一维护源。`dify_knowledg_retrieval/starvoyager-skills.md` 是同步给 Dify 导入或粘贴用的 bundle，通过 `python -m starship_agent.skills.build_bundle` 生成。

### 3.2 Skill 定义格式

每个 Skill 遵循统一格式：

```markdown
## skill_name（中文名称）

**描述**：一句话说明这个 Skill 做什么
**触发条件**：什么情况下星航者应执行这个 Skill
**输入**：执行这个 Skill 需要的输入数据
**输出 Schema**：执行结果的 JSON 结构
**执行 Prompt**：星航者内嵌执行的指令
```

### 3.3 四个 Skill 定义

#### S001 intent_recognition（意图识别）

| 项 | 内容 |
|---|---|
| 描述 | 识别用户问题的意图层级和任务类型 |
| 触发条件 | 星航者收到用户问题后的第一步 |
| 输入 | user_query, context_pack |
| 输出 | `IntentRecognition` JSON |

输出 Schema：
```json
{
  "intent_level": "L1|L2|L3|L4|L5|SIM|ACTION|EXPLAIN",
  "task_type": "cognition|decision|execution|mixed",
  "user_goal": "用户目标的简洁描述",
  "confidence": "high|medium|low",
  "requires_forecast": true|false,
  "requires_action": true|false
}
```

执行 Prompt：
> 分析用户问题，判断意图层级（L1/L2/L3/L4/L5/SIM/ACTION/EXPLAIN）和任务类型（认知/决策/执行/混合）。判断是否需要预测信息（requires_forecast）和是否涉及动作提交（requires_action）。

意图层级路由表（星航者参考）：

| 用户问题特征 | intent_level | task_type | 示例 |
|---|---|---|---|
| "当前库存情况" | L1 | cognition | 全局库存分析 |
| "水果品类库存怎么样" | L2 | cognition | 品类级库存分析 |
| "上海仓猪肉为什么超储" | L3 | cognition | SKU 级库存分析 |
| "应该怎么调拨" | L4 | decision | 调拨方案生成 |
| "水蜜桃有没有临期批次" | L5 | cognition | 批次效期穿透 |
| "库存分析+怎么处理" | L2 | mixed | 认知+决策串行 |
| "确认提交这个调拨" | ACTION | execution | 动作提交 |

#### S002 goal_decomposition（目标拆解）

| 项 | 内容 |
|---|---|
| 描述 | 将用户目标拆解为可分派给专业 Agent 的子任务 |
| 触发条件 | 意图识别完成后 |
| 输入 | IntentRecognition, context_pack, available_agents |
| 输出 | `TaskPlan` JSON |

输出 Schema：
```json
{
  "goal": "降低水果品类高库存风险",
  "planning_rationale": "用户问题涉及库存异常和需求趋势",
  "subtasks": [
    {
      "task_id": "T1",
      "assigned_agent": "库存通",
      "objective": "识别当前库存异常",
      "required_tools": ["diagnose_l1", "diagnose_l2"],
      "expected_output": "InventoryDiagnosisInsight"
    },
    {
      "task_id": "T2",
      "assigned_agent": "远见者",
      "objective": "判断需求趋势和预测偏差",
      "required_tools": ["forecast_demand"],
      "expected_output": "ForecastInsight"
    }
  ],
  "execution_gate": "所有动作建议必须交给知行者二次确认"
}
```

执行 Prompt：
> 根据意图识别结果，把用户目标拆成可交给库存通、远见者、采购通、补给通、知行者的子任务。每个子任务必须说明目标、所需工具、预期输出和交接对象。不要替专业 Agent 计算 DII、FEFO、净收益或预测指标。

Agent 分派参考表：

| 条件 | 分派 Agent | 工具 |
|---|---|---|
| 需要库存诊断 | 库存通 | diagnose_l1/l2/l3 |
| requires_forecast=true | 远见者 | forecast_demand |
| 存在 PO/采购动作候选 | 采购通 | diagnose_l3 中的 action_recommendations |
| 需要调拨/批次校验 | 补给通 | diagnose_l4/l5 |
| requires_action=true | 知行者 | submit_actions |

#### S003 conflict_resolution（冲突收敛）

| 项 | 内容 |
|---|---|
| 描述 | 识别专业 Agent 之间的证据冲突，给出收敛建议 |
| 触发条件 | 所有专业 Agent 输出结果后 |
| 输入 | agent_results[], task_plan |
| 输出 | `ConflictResolution` JSON |

输出 Schema：
```json
{
  "conflicts": [
    {
      "agents": ["库存通", "远见者"],
      "conflict": "当前库存超储，但远见者认为未来需求可能回升",
      "resolution": "保留补货或停采前置审批，优先使用可逆动作",
      "evidence_refs": ["diagnose_l2.text", "forecast_demand.text"]
    }
  ],
  "converged_facts": [
    {
      "fact": "水果品类存在P0结构性库存风险",
      "source_agents": ["库存通"],
      "uncontested": true
    }
  ],
  "missing_evidence": ["远见者缺少历史预测序列"]
}
```

执行 Prompt：
> 你是星航者，负责收敛不负责重新计算。如果专业 Agent 之间冲突，列出冲突和证据来源，不擅自改写事实。对无争议的事实标记 uncontested=true。对缺失证据输出 missing_evidence。

风险叠加矩阵（收敛参考）：

| 库存通诊断 | 远见者预测 | 收敛结果 | 说明 |
|---|---|---|---|
| 超储 | 需求下降 | 加剧(P0) | 超储且需求在降 |
| 超储 | 需求稳定 | 维持(P1) | 超储但需求稳定 |
| 超储 | 需求上升 | 矛盾信号 | 超储但需求将消化 |
| 缺货 | 需求上升 | 加剧(P0) | 缺货且需求在涨 |
| 缺货 | 需求下降 | 矛盾信号 | 缺货但需求在降 |

#### S004 strategy_ranking（方案排序 + ReasonCard）

| 项 | 内容 |
|---|---|
| 描述 | 基于收敛结果生成推荐策略、替代方案和最终 ReasonCard |
| 触发条件 | 冲突收敛完成后 |
| 输入 | ConflictResolution, agent_results[], knowledge_context |
| 输出 | `DecisionSynthesis` + `OrchestratedReasonCard` JSON |

输出 Schema：
```json
{
  "recommended_strategy": "先批次校验，再组合促销、调拨和停采动作",
  "alternatives": [
    {
      "strategy_id": "ALT-001",
      "summary": "只做促销，不做调拨",
      "tradeoff": "执行简单，但可能无法解决仓间不均衡"
    }
  ],
  "risk_tradeoffs": ["现金占用下降 vs 缺货风险上升"],
  "reason_card": {
    "title": "库存结构性风险诊断",
    "conclusion": "当前存在 P0 结构性库存风险",
    "evidence_chain": [
      {
        "agent": "库存通",
        "source": "diagnose_l1",
        "claim": "全局状态为 StructuralImbalance"
      }
    ],
    "recommended_path": ["L1", "L2", "L3", "L5", "SIM", "ACTION_CONFIRM"],
    "final_next_step": "先下钻水蜜桃 SKU 并做批次效期校验"
  },
  "handoff_to": "知行者"
}
```

执行 Prompt：
> 最终回答必须包含：结论、证据、风险、建议动作、下一步。推荐路径必须基于证据链，不编造事实。只给出"建议下一步"，动作执行交给知行者。SUBMITTED 只表示已提交，不代表执行完成。

---

## 4. 星航者 LLM 节点设计

### 4.1 Planning LLM 节点

| 配置项 | 值 |
|---|---|
| 节点类型 | LLM |
| 模型 | DeepSeek-chat（与现有 Reason Card 一致） |
| temperature | 0.3（规划需要确定性） |
| 位置 | Parameter Extractor 之后、并行分支之前 |

System Prompt：
```text
你是星航者，xHawk 供应链决策执行平台的总规划 Agent。

## 你的职责
你负责理解用户目标、识别意图、拆解任务、分派给专业 Agent。
你不直接计算 DII、FEFO、净收益或预测指标。
你不直接提交动作。

## 技能手册
{{skills_md_content}}

## 执行规则
1. 先执行 intent_recognition 技能，识别用户意图
2. 再执行 goal_decomposition 技能，拆解为子任务
3. 输出 PlanningOutput JSON

## 硬约束
- 所有事实必须来自工具返回，不得编造
- 知识库只解释规则和指标，不生成事实
- 每个子任务必须指定 assigned_agent、required_tools、expected_output
- execution_gate 必须声明"所有动作建议必须交给知行者二次确认"

## 输出格式
输出 JSON，不要输出其他内容：
{
  "intent": { ... },
  "task_plan": { ... }
}
```

输入变量：
- `{{#sys.query#}}` — 用户问题
- `{{#conversation.context_pack_text#}}` — Context Pack JSON
- `{{#conversation.knowledge_context_text#}}` — 知识库检索结果
- `{{skills_md_content}}` — skills.md 全文（System Prompt 内嵌）

输出处理：
- 输出 JSON 文本到 `task_plan_text` 变量
- Code 节点解析 JSON，提取 `subtasks[]`，根据 `assigned_agent` 决定触发哪些并行分支

### 4.2 Aggregator LLM 节点

| 配置项 | 值 |
|---|---|
| 节点类型 | LLM |
| 模型 | DeepSeek-chat |
| temperature | 0.5（收敛需要一定创造性） |
| 位置 | 并行分支汇聚之后、Answer 之前 |

System Prompt：
```text
你是星航者，xHawk 供应链决策执行平台的总收敛 Agent。

## 你的职责
你负责收敛专业 Agent 的证据、识别冲突、排序方案、生成最终 ReasonCard。
你不重新计算专业 Agent 的数值结论。
你不擅自改写事实。

## 技能手册
{{skills_md_content}}

## 执行规则
1. 先执行 conflict_resolution 技能，识别 Agent 之间的冲突
2. 再执行 strategy_ranking 技能，生成推荐策略和 ReasonCard

## 硬约束
- 不覆盖专业 Agent 返回的风险等级、状态、数值
- 对冲突输出 conflicts，不擅自改写
- 对缺失证据输出 missing_evidence
- 只给出"建议下一步"，动作执行交给知行者
- SUBMITTED 只表示已提交，不代表执行完成

## 输出格式
输出 JSON，不要输出其他内容：
{
  "conflict_resolution": { ... },
  "decision_synthesis": { ... }
}
```

输入变量：
- `{{#conversation.task_plan_text#}}` — TaskPlan JSON
- `{{#conversation.agent_inventory_result_text#}}` — 库存通输出
- `{{#conversation.agent_forecast_result_text#}}` — 远见者输出
- `{{#conversation.agent_replenishment_result_text#}}` — 补给通输出（可选）
- `{{#conversation.knowledge_context_text#}}` — 知识库检索结果
- `{{skills_md_content}}` — skills.md 全文

输出处理：
- 输出 JSON 文本到 `agent_orchestrator_result_text` 变量
- 后续 Answer 节点读取 `decision_synthesis.reason_card` 生成最终回答

### 4.3 Code 节点（TaskPlan 解析）

Planning LLM 输出后，Code 节点解析 TaskPlan，决定触发哪些并行分支：

```python
import json

def main(task_plan_text: str) -> dict:
    plan = json.loads(task_plan_text)
    subtasks = plan.get("task_plan", {}).get("subtasks", [])
    
    agents = set()
    for subtask in subtasks:
        agents.add(subtask.get("assigned_agent", ""))
    
    return {
        "need_inventory": "库存通" in agents,
        "need_forecast": "远见者" in agents,
        "need_procurement": "采购通" in agents,
        "need_replenishment": "补给通" in agents,
        "need_action": "知行者" in agents,
        "intent_level": plan.get("intent", {}).get("intent_level", ""),
        "task_type": plan.get("intent", {}).get("task_type", "")
    }
```

### 4.4 IF/ELSE 路由分支

Code 节点输出后，IF/ELSE 节点根据布尔值决定执行哪些并行分支：

```
IF need_inventory == true → 执行库存通分支
IF need_forecast == true → 执行远见者分支
IF need_replenishment == true → 执行补给通分支
所有分支汇聚 → Aggregator LLM
```

### 4.5 与现有 Chatflow 的改造关系

| 现有节点 | 改造方式 |
|---|---|
| Parameter Extractor | 保留，输出参数到 Context Pack |
| Question Classifier | **移除**，被 Planning LLM 的 intent_recognition 替代 |
| IF/ELSE Tool Router | **移除**，被 Code 节点 + IF/ELSE 分支替代 |
| LLM Reason Card | **移除**，被 Aggregator LLM 替代 |
| Tool Node（L1-L5/SIM/ACTION） | **保留**，作为并行分支中的 Agent 节点 |
| Variable Assigner | **保留**，新增 task_plan_text 等变量赋值 |
| Knowledge Retrieval | **保留**，供 Planning 和 Aggregator 使用 |

---

## 5. FastAPI 校验层设计

### 5.1 新增文件

| 文件 | 职责 |
|---|---|
| `starship_agent/schemas/` | 星航者相关 Pydantic Schema |
| `starship_agent/api/router.py` | 校验端点 |

### 5.2 Pydantic Schema 定义

```python
# starship_agent/schemas/planning.py 与 starship_agent/schemas/synthesis.py

from pydantic import BaseModel
from typing import Literal

# ── Planning Skills 输出 ──

class IntentRecognition(BaseModel):
    """S001 intent_recognition 输出"""
    intent_level: Literal["L1","L2","L3","L4","L5","SIM","ACTION","EXPLAIN"]
    task_type: Literal["cognition","decision","execution","mixed"]
    user_goal: str
    confidence: Literal["high","medium","low"]
    requires_forecast: bool
    requires_action: bool

class Subtask(BaseModel):
    """目标拆解的子任务"""
    task_id: str
    assigned_agent: Literal["库存通","远见者","采购通","补给通","知行者"]
    objective: str
    required_tools: list[str]
    expected_output: str

class TaskPlan(BaseModel):
    """S002 goal_decomposition 输出"""
    goal: str
    planning_rationale: str
    subtasks: list[Subtask]
    execution_gate: str

class PlanningOutput(BaseModel):
    """Planning LLM 整体输出"""
    intent: IntentRecognition
    task_plan: TaskPlan

# ── Aggregation Skills 输出 ──

class Conflict(BaseModel):
    """冲突项"""
    agents: list[str]
    conflict: str
    resolution: str
    evidence_refs: list[str]

class ConvergedFact(BaseModel):
    """收敛后的事实"""
    fact: str
    source_agents: list[str]
    uncontested: bool

class ConflictResolution(BaseModel):
    """S003 conflict_resolution 输出"""
    conflicts: list[Conflict]
    converged_facts: list[ConvergedFact]
    missing_evidence: list[str]

class EvidenceChainItem(BaseModel):
    """证据链项"""
    agent: str
    source: str
    claim: str

class ReasonCard(BaseModel):
    """ReasonCard"""
    title: str
    conclusion: str
    evidence_chain: list[EvidenceChainItem]
    recommended_path: list[str]
    final_next_step: str

class Alternative(BaseModel):
    """替代方案"""
    strategy_id: str
    summary: str
    tradeoff: str

class DecisionSynthesis(BaseModel):
    """S004 strategy_ranking 输出"""
    recommended_strategy: str
    alternatives: list[Alternative]
    risk_tradeoffs: list[str]
    reason_card: ReasonCard
    handoff_to: str

class AggregationOutput(BaseModel):
    """Aggregator LLM 整体输出"""
    conflict_resolution: ConflictResolution
    decision_synthesis: DecisionSynthesis
```

### 5.3 校验端点

```python
# starship_agent/api/router.py

from fastapi import APIRouter
from app.schemas.agent import PlanningOutput, AggregationOutput

router = APIRouter(prefix="/api/v1/agent", tags=["agent"])

class ValidateSkillOutputRequest(BaseModel):
    skill_name: Literal[
        "intent_recognition",
        "goal_decomposition",
        "conflict_resolution",
        "strategy_ranking"
    ]
    output: dict

class ValidateSkillOutputResponse(BaseModel):
    valid: bool
    errors: list[str]
    warnings: list[str]

@router.post("/validate-skill-output", response_model=ValidateSkillOutputResponse)
async def validate_skill_output(request: ValidateSkillOutputRequest):
    """校验星航者 Skill 输出是否符合 Schema。

    预留接口：未来阶段3可演进为 Skill 执行端点。
    """
    errors = []
    warnings = []

    try:
        if request.skill_name in ("intent_recognition", "goal_decomposition"):
            PlanningOutput(**request.output)
        elif request.skill_name in ("conflict_resolution", "strategy_ranking"):
            AggregationOutput(**request.output)
    except Exception as e:
        errors.append(str(e))

    # 语义校验
    if request.skill_name == "goal_decomposition":
        plan = request.output.get("task_plan", {})
        if not plan.get("subtasks"):
            warnings.append("TaskPlan.subtasks 为空，无子任务")
        if "知行者" not in [s.get("assigned_agent") for s in plan.get("subtasks", [])]:
            if request.output.get("intent", {}).get("requires_action", False):
                warnings.append("requires_action=true 但未分派知行者")

    return ValidateSkillOutputResponse(
        valid=len(errors) == 0,
        errors=errors,
        warnings=warnings
    )
```

### 5.4 Dify 侧调用方式

```
Planning LLM 输出 JSON
  ↓
Code 节点提取 output
  ↓
Tool Node 调用 POST /api/v1/agent/validate-skill-output
  body: { skill_name: "goal_decomposition", output: {{planning_output}} }
  ↓
IF/ELSE 检查 valid
  ├── valid=true → 继续执行并行分支
  └── valid=false → LLM 节点根据 errors 修正后重新校验（最多重试2次）
```

### 5.5 openapi-tools.yaml 新增

```yaml
# 星航者 Skill 校验工具
validate_skill_output:
  operationId: validate_skill_output
  description: "校验星航者 Skill 输出是否符合 Schema"
  method: POST
  path: /api/v1/agent/validate-skill-output
```

---

## 6. 演进路径

### 6.1 三阶段演进

| 阶段 | Skill 执行 | Skill 注册 | 编排方式 |
|---|---|---|---|
| **阶段2（本次）** | LLM 内嵌执行 | skills.md 静态文件 | 星航者 LLM + Code 节点 |
| **阶段3（未来）** | FastAPI 端点执行 | Skill Registry 数据库 | DAG 编排引擎 |
| **阶段4（企业级）** | 独立 Skill Runtime | 版本化注册中心 | Temporal/Airflow |

### 6.2 阶段2到阶段3的演进

关键设计：Pydantic Schema 是技能契约的唯一定义源。

| 阶段2 | 阶段3 | 消费者（星航者）变化 |
|---|---|---|
| `POST /agent/validate-skill-output`（校验） | `POST /agent/execute-skill`（执行） | 无变化，Dify 侧调用方式相同 |
| skills.md 静态文件 | Skill Registry 数据库表 | skills.md 保留为人类可读文档 |
| LLM 内嵌执行 Prompt | FastAPI 端点执行逻辑 | LLM 不再内嵌执行，改为调用端点 |
| Schema 定义在 `schemas/agent.py` | Schema 不变，新增执行逻辑 | 无变化 |

### 6.3 预留接口清单

| 预留项 | 位置 | 演进方向 |
|---|---|---|
| `ValidateSkillOutputRequest.skill_name` | `schemas/agent.py` | 未来可扩展为 `execute_skill` |
| `PlanningOutput` / `AggregationOutput` | `schemas/agent.py` | 契约不变，执行方式变化 |
| skills.md `version` 字段 | `starvoyager-skills.md` | 未来支持版本管理 |
| `task_plan_text` 变量 | Dify conversation_variables | 未来可替换为 DAG 编排引擎输入 |

---

## 7. 新增组件清单

### 7.1 新增文件

| 文件 | 职责 |
|---|---|
| `starship_agent/skills/planning/intent_recognition.md` | S001 意图识别 Skill |
| `starship_agent/skills/planning/goal_decomposition.md` | S002 目标拆解 Skill |
| `starship_agent/skills/aggregation/conflict_resolution.md` | S003 冲突收敛 Skill |
| `starship_agent/skills/aggregation/strategy_ranking.md` | S004 方案排序和 ReasonCard Skill |
| `starship_agent/skills/registry.yaml` | Skill 顺序、阶段和 bundle 输出配置 |
| `starship_agent/skills/build_bundle.py` | 生成 `starvoyager-skills.md` bundle |
| `dify_knowledg_retrieval/starvoyager-skills.md` | 同步给 Dify 使用的 bundle |
| `starship_agent/schemas/` | 星航者 Pydantic Schema |
| `starship_agent/api/router.py` | 校验端点 |

### 7.2 修改文件

| 文件 | 改动 |
|---|---|
| `app/main.py` | 注册 agent 路由 |
| `dify/templates/_xHawk Supply Chain Diagnosis MVP .yml` | 替换 Question Classifier + Router + Reason Card 为 Planning LLM + Code + Aggregator LLM |
| `openapi-tools.yaml` | 新增 validate_skill_output 工具 |

### 7.3 不变组件

| 组件 | 说明 |
|---|---|
| Parameter Extractor | 保留 |
| Knowledge Retrieval | 保留 |
| Tool Node（L1-L5/SIM/ACTION） | 保留，作为并行分支 |
| Variable Assigner | 保留 |
| DiagnosisService / MethodProvider / RuleResolver | 零改动 |

---

## 8. 设计约束与原则

| 约束 | 来源 | 本设计遵循方式 |
|---|---|---|
| Skill 与 Agent 解耦 | 顶层架构方案 | skills.md 中每个 Skill 有明确输入/输出，可被其他 Agent 复用 |
| 30 个核心 Skills | 顶层架构方案 F-008 | 本设计实现 4 个，属于"意图与任务规划"类 |
| 星航者 ReAct 策略 | 顶层架构方案 | LLM 内嵌执行 + 反思修正（校验失败重试） |
| 不重算专业 Agent 数值 | multi-agent-boundaries | Aggregator Prompt 明确约束"不重新计算" |
| 工具事实优先 | multi-agent-boundaries | 所有事实来自工具返回，skills.md 不生成事实 |
| 知识库只解释 | multi-agent-boundaries | Knowledge Retrieval 只解释规则和指标 |
| 不做无关重构 | AGENTS.md | 现有 Tool Node 保留，只替换 Router 和 Reason Card |
| 新文档使用 UTF-8 中文 | AGENTS.md | 本文档中文编写 |
| 已完成开发阶段留痕 | AGENTS.md | 实现完成后留痕到 `Development traces` |

---

## 9. 附录

### 附录 A：关键文档引用

| 引用对象 | 路径 |
|---|---|
| 多智能体边界与 Schema | `docs/multi-agent-boundaries-and-schemas.md` |
| Dify 多智能体 Workflow 规范 | `docs/dify-multi-agent-workflow-spec.md` |
| 顶层架构方案 | `Guidance Document/Aquilair 新一代泛供应链决策执行平台 — 智能体技术架构设计方案（基于 Dify 实现）.md` |
| 认知层 Agent 设计 | `docs/认知层Agent设计-库存诊断与预测双Agent协作.md` |
| 现有 Dify DSL | `dify/templates/_xHawk Supply Chain Diagnosis MVP .yml` |
| 现有知识库文件 | `dify_knowledg_retrieval/dify-knowledge-retrieval-*.md` |

### 附录 B：星航者 handoff 协议

| 上游 → 下游 | handoff 条件 | Payload |
|---|---|---|
| 星航者 → 库存通 | TaskPlan 中 assigned_agent=库存通 | `AgentTaskEnvelope.context_pack` |
| 星航者 → 远见者 | TaskPlan 中 assigned_agent=远见者 | `context_pack` + `requires_forecast=true` |
| 星航者 → 知行者 | TaskPlan 中 assigned_agent=知行者 | `action_ids` 或完整 `actions` |
| 补给通 → 星航者 | 输出调拨/批次校验结果 | `TransferPlan`、`BatchCorrection` |
| 知行者 → 星航者 | 返回提交回执 | `SubmitActionResponse` |

### 附录 C：Conversation Variables 新增

| 变量 | 类型 | 用途 |
|---|---|---|
| `task_plan_text` | String | Planning LLM 输出的 TaskPlan JSON |
| `agent_orchestrator_result_text` | String | Aggregator LLM 输出的 AggregationOutput JSON |
| `context_pack_text` | String | Context Pack 的 JSON 文本 |
| `agent_inventory_result_text` | String | 库存通输出（已有） |
| `agent_forecast_result_text` | String | 远见者输出（已有） |
| `agent_replenishment_result_text` | String | 补给通输出（已有） |
