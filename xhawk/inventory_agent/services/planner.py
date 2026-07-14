"""库存通诊断计划生成器。

Planner 只负责把星航者传入的任务信封拆成 L1-L3 诊断 DAG，
不读取图谱、不计算指标，便于单元测试和后续替换规划策略。
"""

from __future__ import annotations

from inventory_agent.schemas import (
    DiagnosisPlan,
    DiagnosisPlanEdge,
    DiagnosisPlanNode,
    InventoryDiagnosisTask,
)


class InventoryDiagnosisPlanner:
    """库存通 L1-L3 DAG 规划器。"""

    def plan(self, task: InventoryDiagnosisTask) -> DiagnosisPlan:
        """根据任务范围和诊断深度生成诊断计划。"""
        if task.diagnosis_depth == "l1":
            return self._l1_only(task, "用户明确要求 L1 全局诊断。")
        if task.diagnosis_depth == "l2":
            return self._l2_direct(task, "用户明确要求 L2 品类诊断。")
        if task.diagnosis_depth == "l3":
            return self._l3_direct(task, "用户明确要求 L3 SKU 诊断。")
        if task.diagnosis_depth == "full":
            return self._full_diagnosis(task, "用户要求完整 L1-L3 诊断报告。")

        # auto 模式按目标粒度选择最短有效路径：SKU > 品类 > 全局。
        if task.sku_ids:
            return self._l3_direct(task, "任务已指定 SKU，直接进入 L3，并补充上层上下文。")
        if task.category_ids:
            return self._l2_direct(task, "任务已指定品类，直接进入 L2，并由 L2 生成 L3 下钻目标。")
        if self._looks_like_full_report(task.user_query):
            return self._full_diagnosis(task, "用户问题表达了完整报告诉求。")
        return self._progressive_drilldown(task, "任务未指定目标，先由 L1 发现异常品类，再逐层下钻。")

    def _l1_only(self, task: InventoryDiagnosisTask, reason: str) -> DiagnosisPlan:
        node = DiagnosisPlanNode(node_id="l1_global", level="L1", target_type="GLOBAL")
        return DiagnosisPlan(
            plan_id=self._plan_id(task),
            task_id=task.task_id,
            strategy="l1_only",
            nodes=[node],
            parallel_groups=[[node.node_id]],
            reason=reason,
        )

    def _l2_direct(self, task: InventoryDiagnosisTask, reason: str) -> DiagnosisPlan:
        if not task.category_ids:
            return self._progressive_drilldown(task, "未提供品类 ID，L2 需要先由 L1 发现下钻目标。")
        l1 = DiagnosisPlanNode(
            node_id="l1_context",
            level="L1",
            target_type="GLOBAL",
            execution_policy="optional_context",
        )
        l2_nodes = [
            DiagnosisPlanNode(
                node_id=f"l2_category_{category_id}",
                level="L2",
                target_type="CATEGORY",
                target_ids=[category_id],
            )
            for category_id in task.category_ids
        ]
        l3 = DiagnosisPlanNode(
            node_id="l3_from_l2",
            level="L3",
            target_type="SKU_WAREHOUSE",
            depends_on=[node.node_id for node in l2_nodes],
            execution_policy="downstream_generated",
        )
        return DiagnosisPlan(
            plan_id=self._plan_id(task),
            task_id=task.task_id,
            strategy="l2_direct",
            nodes=[l1, *l2_nodes, l3],
            edges=[
                DiagnosisPlanEdge(source=node.node_id, target=l3.node_id, reason="L2 drill_down_targets 生成 L3 目标")
                for node in l2_nodes
            ],
            parallel_groups=[[l1.node_id, *(node.node_id for node in l2_nodes)], [l3.node_id]],
            reason=reason,
        )

    def _l3_direct(self, task: InventoryDiagnosisTask, reason: str) -> DiagnosisPlan:
        l3 = DiagnosisPlanNode(
            node_id="l3_direct",
            level="L3",
            target_type="SKU" if task.sku_ids else "SKU_WAREHOUSE",
            target_ids=task.sku_ids,
        )
        nodes = [l3]
        if task.category_ids:
            nodes.append(
                DiagnosisPlanNode(
                    node_id="l2_context",
                    level="L2",
                    target_type="CATEGORY",
                    target_ids=task.category_ids,
                    execution_policy="optional_context",
                )
            )
        nodes.append(
            DiagnosisPlanNode(
                node_id="l1_context",
                level="L1",
                target_type="GLOBAL",
                execution_policy="optional_context",
            )
        )
        return DiagnosisPlan(
            plan_id=self._plan_id(task),
            task_id=task.task_id,
            strategy="l3_direct",
            nodes=nodes,
            parallel_groups=[[node.node_id for node in nodes]],
            reason=reason,
        )

    def _progressive_drilldown(self, task: InventoryDiagnosisTask, reason: str) -> DiagnosisPlan:
        l1 = DiagnosisPlanNode(node_id="l1_global", level="L1", target_type="GLOBAL")
        l2 = DiagnosisPlanNode(
            node_id="l2_from_l1",
            level="L2",
            target_type="CATEGORY",
            depends_on=[l1.node_id],
            execution_policy="downstream_generated",
        )
        l3 = DiagnosisPlanNode(
            node_id="l3_from_l2",
            level="L3",
            target_type="SKU_WAREHOUSE",
            depends_on=[l2.node_id],
            execution_policy="downstream_generated",
        )
        return DiagnosisPlan(
            plan_id=self._plan_id(task),
            task_id=task.task_id,
            strategy="progressive_drilldown",
            nodes=[l1, l2, l3],
            edges=[
                DiagnosisPlanEdge(source=l1.node_id, target=l2.node_id, reason="L1 priority_categories 生成 L2 目标"),
                DiagnosisPlanEdge(source=l2.node_id, target=l3.node_id, reason="L2 drill_down_targets 生成 L3 目标"),
            ],
            parallel_groups=[[l1.node_id], [l2.node_id], [l3.node_id]],
            reason=reason,
        )

    def _full_diagnosis(self, task: InventoryDiagnosisTask, reason: str) -> DiagnosisPlan:
        plan = self._progressive_drilldown(task, reason)
        return plan.model_copy(update={"strategy": "full_diagnosis"})

    @staticmethod
    def _looks_like_full_report(user_query: str) -> bool:
        """用稳定关键词识别完整报告诉求，LLM 意图已由星航者前置完成。"""
        normalized = user_query.lower()
        return any(keyword in normalized for keyword in ("完整", "报告", "全链路", "从全局", "full", "complete"))

    @staticmethod
    def _plan_id(task: InventoryDiagnosisTask) -> str:
        """生成稳定计划 ID，方便日志、测试和上游追踪。"""
        return f"PLAN-{task.task_id}"
