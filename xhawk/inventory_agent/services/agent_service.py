"""库存通 Agent 任务入口。

本模块承接星航者路由过来的库存分析任务：
先由通用 Analysis Planner 判断
要做分布、对比、事实查询还是诊断，再按计划调用图谱事实读取、分析算子和 L1-L3
诊断技能。事实和规则仍通过 NebulaGraph 生产链路读取。
"""

from __future__ import annotations

from typing import Any

from app.repository import GraphRepository
from inventory_agent.schemas import InventoryAnalysisResult, InventoryAnalysisTask
from starship_agent.schemas import AgentEvidence, AgentTaskResult, AgentTaskStatus, HandoffRequest

from .analysis_executor import InventoryAnalysisExecutor
from .analysis_planner import InventoryAnalysisPlanner
from .diagnosis_service import InventoryDiagnosisService


class InventoryAgentService:
    """库存通智能体编排服务。

    Analysis Planner 负责“这是什么分析任务”，
    Analysis Executor 负责“怎么取数、怎么执行分析算子、是否下钻 L1-L3”。旧的 L1-L3 DAG 诊断仍作为内部技能保留。
    """

    def __init__(self, repository: GraphRepository, diagnosis_service: InventoryDiagnosisService) -> None:
        self.analysis_planner = InventoryAnalysisPlanner(repository)
        self.analysis_executor = InventoryAnalysisExecutor(repository, diagnosis_service)

    def analyze(self, task: InventoryAnalysisTask) -> InventoryAnalysisResult:
        """执行库存通通用分析任务。"""
        plan = self.analysis_planner.plan(task)
        return self.analysis_executor.execute(task, plan)

    def analyze_as_agent_task_result(self, task: InventoryAnalysisTask) -> AgentTaskResult:
        """执行库存通任务，并包装为星航者可聚合的 AgentTaskResult。
        Dify 库存通 Agent 节点仍以 `inventory_analyze` 为唯一事实工具；该方法用于
        星航者侧测试和后续编排，把库存通工具结果收敛为统一 Agent 返回信封。
        """
        result = self.analyze(task)
        return self.to_agent_task_result(result, task.user_query)

    def to_agent_task_result(self, result: InventoryAnalysisResult, user_query: str = "") -> AgentTaskResult:
        """把 InventoryAnalysisResult 转换为星航者统一任务结果。"""
        risk_events, action_recommendations = self._diagnosis_artifacts(result)
        handoff_requests = self._handoff_requests(user_query, result)
        status: AgentTaskStatus = "PARTIAL" if result.report.missing_evidence or result.report.warnings else "OK"
        next_steps = self._next_steps(result, handoff_requests)
        return AgentTaskResult(
            task_id=result.task_id,
            agent_id="inventory",
            agent_name="库存通",
            status=status,
            summary=result.report.summary,
            result=result.model_dump(mode="json"),
            evidence=[
                AgentEvidence(
                    source="inventory_analyze",
                    claim=result.report.summary,
                    refs=result.report.source_refs,
                    data={
                        "task_type": result.plan.task_type,
                        "row_count": len(result.report.rows),
                        "risk_event_count": len(risk_events),
                        "action_recommendation_count": len(action_recommendations),
                    },
                )
            ],
            missing_evidence=result.report.missing_evidence,
            risk_events=risk_events,
            action_recommendations=action_recommendations,
            handoff_requests=handoff_requests,
            next_steps=next_steps,
        )

    @staticmethod
    def _diagnosis_artifacts(result: InventoryAnalysisResult) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        if result.diagnosis_result is None:
            return [], []
        risk_events: list[dict[str, Any]] = []
        action_recommendations: list[dict[str, Any]] = []
        if result.diagnosis_result.l1 is not None:
            risk_events.extend(item.model_dump(mode="json") for item in result.diagnosis_result.l1.risk_events)
        for l2_result in result.diagnosis_result.l2_results.values():
            risk_events.extend(item.model_dump(mode="json") for item in l2_result.risk_events)
            action_recommendations.extend(
                item.model_dump(mode="json") for item in l2_result.action_recommendations
            )
        for l3_result in result.diagnosis_result.l3_results.values():
            risk_events.extend(item.model_dump(mode="json") for item in l3_result.risk_events)
            action_recommendations.extend(
                item.model_dump(mode="json") for item in l3_result.action_recommendations
            )
        return risk_events, action_recommendations

    @staticmethod
    def _handoff_requests(user_query: str, result: InventoryAnalysisResult) -> list[HandoffRequest]:
        text = f"{user_query} {result.report.summary}".lower()
        requests: list[HandoffRequest] = []
        if any(keyword in text for keyword in ("调拨", "fefo", "批次", "临期", "效期")):
            requests.append(
                HandoffRequest(
                    target_agent="replenishment",
                    reason="需要补给通校验调拨可行性、FEFO 或批次效期风险。",
                    required_inputs=["sku_ids", "warehouse_ids", "batch_ids"],
                )
            )
        if any(keyword in text for keyword in ("采购", "po", "停采", "减采", "补货")):
            requests.append(
                HandoffRequest(
                    target_agent="procurement",
                    reason="需要采购通校验 PO、在途、停采、减采或采购参数建议。",
                    required_inputs=["sku_ids", "po_ids"],
                )
            )
        if any(keyword in text for keyword in ("提交", "确认", "执行", "审批")):
            requests.append(
                HandoffRequest(
                    target_agent="execution",
                    reason="动作提交必须交给知行者，并经过人工确认。",
                    required_inputs=["action_ids"],
                )
            )
        return requests

    @staticmethod
    def _next_steps(result: InventoryAnalysisResult, handoff_requests: list[HandoffRequest]) -> list[str]:
        steps = list(result.report.insights[:2])
        if result.report.diagnosis_recommendation.should_diagnose:
            steps.append(result.report.diagnosis_recommendation.reason)
        steps.extend(f"转交{request.target_agent}：{request.reason}" for request in handoff_requests)
        if result.report.missing_evidence:
            steps.append("补齐缺失证据：" + "、".join(result.report.missing_evidence))
        return steps
