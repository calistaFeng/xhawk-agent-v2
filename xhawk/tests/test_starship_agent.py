from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from app.main import app
from starship_agent.skills.build_bundle import load_registry, output_paths, render_bundle

client = TestClient(app)


def _assert_keys(payload: Mapping[str, Any], expected: set[str]) -> None:
    assert expected.issubset(payload)


def test_validate_goal_decomposition_output_contract() -> None:
    response = client.post(
        "/api/v1/agent/validate-skill-output",
        json={
            "skill_name": "goal_decomposition",
            "output": {
                "intent": {
                    "primary_intent": "sku_inventory_risk",
                    "secondary_intents": [],
                    "intent_level": "L3",
                    "task_type": "cognition",
                    "user_goal": "水蜜桃库存高，先确认 SKU 风险。",
                    "confidence": "high",
                    "evidence": ["用户提到库存高", "用户提到水蜜桃"],
                    "missing_slots": [],
                    "requires_clarification": False,
                    "clarification_question": "",
                    "requires_forecast": False,
                    "requires_action": False,
                },
                "task_plan": {
                    "goal": "识别水蜜桃 SKU 库存风险",
                    "planning_rationale": "用户问题属于库存域，应交给库存通 Agent 读取事实。",
                    "react_trace": [
                        {
                            "thought": "用户要确认 SKU 库存风险。",
                            "observation": "问题包含库存高和水蜜桃。",
                            "decision": "由库存通通过 inventory_analyze 获取事实。",
                        }
                    ],
                    "subtasks": [
                        {
                            "task_id": "T1",
                            "assigned_agent": "库存通",
                            "objective": "识别当前库存异常和风险 SKU。",
                            "required_tools": ["inventory_analyze"],
                            "routing_reason": "用户问题包含库存高，需要库存通先给出风险事实。",
                            "depends_on": [],
                            "expected_output": "InventoryAnalysisResult",
                        },
                    ],
                    "execution_gate": "所有动作建议必须交给知行者二次确认",
                },
            },
        },
    )

    assert response.status_code == 200
    body = response.json()
    _assert_keys(body, {"valid", "errors", "warnings"})
    assert body["valid"] is True
    assert body["errors"] == []
    assert body["warnings"] == []


def test_validate_goal_decomposition_rejects_free_query_tool() -> None:
    response = client.post(
        "/api/v1/agent/validate-skill-output",
        json={
            "skill_name": "goal_decomposition",
            "output": {
                "intent": {
                    "primary_intent": "sku_inventory_risk",
                    "intent_level": "L3",
                    "task_type": "cognition",
                    "user_goal": "查看 MAT-FR-005 库存风险",
                    "confidence": "high",
                    "evidence": ["用户指定 SKU 库存风险"],
                    "missing_slots": [],
                    "requires_clarification": False,
                    "clarification_question": "",
                    "requires_forecast": False,
                    "requires_action": False,
                },
                "task_plan": {
                    "goal": "查看 MAT-FR-005 库存风险",
                    "planning_rationale": "用户指定 SKU 库存风险，应走 L3。",
                    "react_trace": [
                        {
                            "thought": "用户需要 SKU 级库存诊断。",
                            "observation": "用户给出 SKU。",
                            "decision": "分派库存通。",
                        }
                    ],
                    "subtasks": [
                        {
                            "task_id": "T1",
                            "assigned_agent": "库存通",
                            "objective": "识别 SKU 库存风险。",
                            "required_tools": ["free_ngql_query"],
                            "routing_reason": "错误示例：不应使用自由 nGQL。",
                            "depends_on": [],
                            "expected_output": "InventoryDiagnosisInsight",
                        }
                    ],
                    "execution_gate": "所有动作建议必须交给知行者二次确认",
                },
            },
        },
    )

    assert response.status_code == 200
    body = response.json()
    assert body["valid"] is False
    assert any("未登记工具" in error for error in body["errors"])
    assert any("自由查询工具" in error for error in body["errors"])


def test_validate_goal_decomposition_rejects_inventory_legacy_tools() -> None:
    response = client.post(
        "/api/v1/agent/validate-skill-output",
        json={
            "skill_name": "goal_decomposition",
            "output": {
                "intent": {
                    "primary_intent": "sku_inventory_risk",
                    "intent_level": "L3",
                    "task_type": "cognition",
                    "user_goal": "查看 MAT-FR-005 库存风险",
                    "confidence": "high",
                    "evidence": ["用户指定 SKU 库存风险"],
                    "missing_slots": [],
                    "requires_clarification": False,
                    "clarification_question": "",
                    "requires_forecast": False,
                    "requires_action": False,
                },
                "task_plan": {
                    "goal": "查看 MAT-FR-005 库存风险",
                    "planning_rationale": "旧工具越权示例。",
                    "react_trace": [
                        {
                            "thought": "用户需要 SKU 级库存诊断。",
                            "observation": "用户给出 SKU。",
                            "decision": "错误地尝试调用旧 L3 工具。",
                        }
                    ],
                    "subtasks": [
                        {
                            "task_id": "T1",
                            "assigned_agent": "库存通",
                            "objective": "识别 SKU 库存风险。",
                            "required_tools": ["diagnose_l3"],
                            "routing_reason": "旧版直连工具不再允许。",
                            "depends_on": [],
                            "expected_output": "InventoryDiagnosisInsight",
                        }
                    ],
                    "execution_gate": "所有动作建议必须交给知行者二次确认",
                },
            },
        },
    )

    assert response.status_code == 200
    body = response.json()
    assert body["valid"] is False
    assert any("未登记工具" in error for error in body["errors"])
    assert any("越过 库存通 工具白名单" in error for error in body["errors"])


def test_validate_goal_decomposition_rejects_unknown_agent() -> None:
    response = client.post(
        "/api/v1/agent/validate-skill-output",
        json={
            "skill_name": "goal_decomposition",
            "output": {
                "intent": {
                    "primary_intent": "sku_inventory_risk",
                    "intent_level": "L3",
                    "task_type": "cognition",
                    "user_goal": "查看库存风险",
                    "confidence": "medium",
                    "requires_forecast": False,
                    "requires_action": False,
                },
                "task_plan": {
                    "goal": "查看库存风险",
                    "planning_rationale": "未知 Agent 示例。",
                    "subtasks": [
                        {
                            "task_id": "T1",
                            "assigned_agent": "库存助手",
                            "objective": "识别库存风险。",
                            "required_tools": ["inventory_analyze"],
                            "expected_output": "InventoryAnalysisResult",
                        }
                    ],
                    "execution_gate": "所有动作建议必须交给知行者二次确认",
                },
            },
        },
    )

    assert response.status_code == 200
    body = response.json()
    assert body["valid"] is False
    assert any("assigned_agent 未登记" in error for error in body["errors"])


def test_validate_goal_decomposition_warns_on_clarification_and_missing_slots() -> None:
    response = client.post(
        "/api/v1/agent/validate-skill-output",
        json={
            "skill_name": "goal_decomposition",
            "output": {
                "intent": {
                    "primary_intent": "replenishment_decision",
                    "intent_level": "L4",
                    "task_type": "decision",
                    "user_goal": "帮我看看能不能调拨",
                    "confidence": "medium",
                    "evidence": ["用户提到调拨"],
                    "missing_slots": ["sku_ids"],
                    "requires_clarification": True,
                    "clarification_question": "请提供需要评估调拨的 SKU 或商品范围。",
                    "requires_forecast": False,
                    "requires_action": False,
                },
                "task_plan": {
                    "goal": "澄清调拨对象后评估调拨可行性",
                    "planning_rationale": "L4 调拨必须有 SKU 范围，当前先澄清。",
                    "react_trace": [
                        {
                            "thought": "用户要调拨判断。",
                            "observation": "缺少 sku_ids。",
                            "decision": "先澄清，不直接下发 L4。",
                        }
                    ],
                    "subtasks": [
                        {
                            "task_id": "T1",
                            "assigned_agent": "补给通",
                            "objective": "待 SKU 明确后评估调拨可行性。",
                            "required_tools": ["diagnose_l4"],
                            "routing_reason": "用户意图是调拨决策。",
                            "depends_on": [],
                            "expected_output": "ReplenishmentFeasibilityResult",
                        }
                    ],
                    "execution_gate": "所有动作建议必须交给知行者二次确认",
                },
            },
        },
    )

    assert response.status_code == 200
    body = response.json()
    assert body["valid"] is True
    assert any("缺少 sku_ids" in warning for warning in body["warnings"])


def test_validate_goal_decomposition_rejects_when_explain_routes_to_legacy_diagnosis() -> None:
    response = client.post(
        "/api/v1/agent/validate-skill-output",
        json={
            "skill_name": "goal_decomposition",
            "output": {
                "intent": {
                    "primary_intent": "ontology_or_rule_explanation",
                    "intent_level": "EXPLAIN",
                    "task_type": "cognition",
                    "user_goal": "解释 DII 是什么",
                    "confidence": "high",
                    "evidence": ["用户要求解释指标"],
                    "missing_slots": [],
                    "requires_clarification": False,
                    "clarification_question": "",
                    "requires_forecast": False,
                    "requires_action": False,
                },
                "task_plan": {
                    "goal": "解释 DII 指标口径",
                    "planning_rationale": "用户只问指标解释，不需要生成当前业务事实。",
                    "react_trace": [
                        {
                            "thought": "用户要解释指标。",
                            "observation": "没有请求当前库存事实。",
                            "decision": "应走语义解释，不应诊断。",
                        }
                    ],
                    "subtasks": [
                        {
                            "task_id": "T1",
                            "assigned_agent": "库存通",
                            "objective": "错误示例：解释问题不应做诊断。",
                            "required_tools": ["diagnose_l1"],
                            "routing_reason": "错误路由。",
                            "depends_on": [],
                            "expected_output": "InventoryDiagnosisInsight",
                        }
                    ],
                    "execution_gate": "所有动作建议必须交给知行者二次确认",
                },
            },
        },
    )

    assert response.status_code == 200
    body = response.json()
    assert body["valid"] is False
    assert any("未登记工具" in error for error in body["errors"])
    assert any("EXPLAIN 意图不应调用诊断" in warning for warning in body["warnings"])


def test_validate_goal_decomposition_warns_when_action_has_no_executor() -> None:
    response = client.post(
        "/api/v1/agent/validate-skill-output",
        json={
            "skill_name": "goal_decomposition",
            "output": {
                "intent": {
                    "intent_level": "ACTION",
                    "task_type": "execution",
                    "user_goal": "确认提交这个调拨动作",
                    "confidence": "high",
                    "requires_forecast": False,
                    "requires_action": True,
                },
                "task_plan": {
                    "goal": "提交调拨动作",
                    "planning_rationale": "用户明确确认提交动作。",
                    "subtasks": [
                        {
                            "task_id": "T1",
                            "assigned_agent": "补给通",
                            "objective": "复核调拨动作。",
                            "required_tools": ["diagnose_l4"],
                            "expected_output": "ReplenishmentFeasibilityResult",
                        }
                    ],
                    "execution_gate": "动作需要确认",
                },
            },
        },
    )

    assert response.status_code == 200
    body = response.json()
    assert body["valid"] is True
    assert any("未分派知行者" in warning for warning in body["warnings"])
    assert any("execution_gate" in warning for warning in body["warnings"])


def test_validate_strategy_ranking_output_contract() -> None:
    response = client.post(
        "/api/v1/agent/validate-skill-output",
        json={
            "skill_name": "strategy_ranking",
            "output": {
                "conflict_resolution": {
                    "conflicts": [],
                    "converged_facts": [
                        {
                            "fact": "水蜜桃存在高库存和临期风险。",
                            "source_agents": ["库存通", "补给通"],
                            "uncontested": True,
                        }
                    ],
                    "missing_evidence": [],
                },
                "decision_synthesis": {
                    "recommended_strategy": "先做 L5 批次校验，再决定调拨或促销。",
                    "alternatives": [],
                    "risk_tradeoffs": ["现金占用下降 vs 缺货风险上升"],
                    "reason_card": {
                        "title": "水蜜桃库存风险收敛",
                        "conclusion": "当前建议先完成批次效期校验。",
                        "evidence_chain": [
                            {
                                "agent": "库存通",
                                "source": "inventory_analyze",
                                "claim": "水蜜桃存在高库存风险。",
                            }
                        ],
                        "recommended_path": ["L3", "L5", "ACTION_CONFIRM"],
                        "final_next_step": "先触发补给通 L5 批次效期校验。",
                    },
                    "handoff_to": "知行者",
                },
            },
        },
    )

    assert response.status_code == 200
    body = response.json()
    assert body["valid"] is True
    assert body["errors"] == []
    assert body["warnings"] == []


def test_validate_strategy_ranking_rejects_handoff_only_agent_as_fact_source() -> None:
    response = client.post(
        "/api/v1/agent/validate-skill-output",
        json={
            "skill_name": "strategy_ranking",
            "output": {
                "conflict_resolution": {
                    "conflicts": [],
                    "converged_facts": [],
                    "missing_evidence": [],
                },
                "decision_synthesis": {
                    "recommended_strategy": "需要补给通后续校验。",
                    "alternatives": [],
                    "risk_tradeoffs": [],
                    "reason_card": {
                        "title": "错误事实来源示例",
                        "conclusion": "错误地把补给通当作已执行事实来源。",
                        "evidence_chain": [
                            {
                                "agent": "补给通",
                                "source": "diagnose_l5",
                                "claim": "补给通已经完成批次校验。",
                            }
                        ],
                        "recommended_path": ["L5"],
                        "final_next_step": "等待补给通正式执行。",
                    },
                    "handoff_to": "星航者",
                },
            },
        },
    )

    assert response.status_code == 200
    body = response.json()
    assert body["valid"] is False
    assert any("当作已执行事实来源" in error for error in body["errors"])


def test_validate_skill_output_rejects_invalid_schema() -> None:
    response = client.post(
        "/api/v1/agent/validate-skill-output",
        json={
            "skill_name": "intent_recognition",
            "output": {
                "intent_level": "BAD_LEVEL",
                "task_type": "mixed",
                "user_goal": "坏的意图层级",
                "confidence": "high",
                "requires_forecast": False,
                "requires_action": False,
            },
        },
    )

    assert response.status_code == 200
    body = response.json()
    assert body["valid"] is False
    assert body["errors"]
    assert "intent_level" in body["errors"][0]


def test_starship_plan_endpoint_is_not_kept_as_fallback() -> None:
    response = client.post("/api/v1/starship/plan", json={"user_query": "水蜜桃库存高"})

    assert response.status_code == 404


def test_starvoyager_skill_bundle_is_generated_from_split_sources() -> None:
    registry = load_registry()
    content = render_bundle(registry)
    paths = output_paths(registry)

    assert {path.name for path in paths} == {"starvoyager-skills.md"}
    for path in paths:
        assert path.exists()
        assert path.read_text(encoding="utf-8") == content

    assert Path("starship_agent/skills/planning/intent_recognition.md").read_text(encoding="utf-8").strip() in content
    assert Path("starship_agent/skills/aggregation/strategy_ranking.md").read_text(encoding="utf-8").strip() in content
