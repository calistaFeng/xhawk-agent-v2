"""库存通通用分析计划器。

Planner 的职责是把自然语言任务归一成稳定的分析计划。
它不执行计算，也不直接拼接
nGQL；它只声明需要哪些图谱事实、要跑哪些分析算子、是否需要触发 L1-L3 诊断技能。
"""

from __future__ import annotations

import re

from app.repository import GraphRepository
from inventory_agent.schemas import (
    AnalysisOperator,
    GraphDataRequirement,
    InventoryAnalysisPlan,
    InventoryAnalysisSubject,
    InventoryAnalysisTask,
    TimeWindow,
)


class InventoryAnalysisPlanner:
    """库存通 Agent 的通用分析计划器。"""

    _RELATIVE_DAYS_PATTERN = re.compile(r"(?:最近|过去|近)\s*(\d+)\s*天")

    def __init__(self, repository: GraphRepository) -> None:
        self.repository = repository

    def plan(self, task: InventoryAnalysisTask) -> InventoryAnalysisPlan:
        """根据用户问题和显式约束生成通用分析计划。"""
        task_type = self._resolve_task_type(task)
        subjects = self._resolve_subjects(task)
        dimensions = self._resolve_dimensions(task, task_type)
        metrics = self._resolve_metrics(task, task_type)
        time_window = self._resolve_time_window(task)
        need_diagnosis = self._need_diagnosis(task, task_type)
        return InventoryAnalysisPlan(
            plan_id=f"ANALYSIS-PLAN-{task.task_id}",
            task_id=task.task_id,
            task_type=task_type,
            analysis_goal=task.analysis_goal or task.user_query,
            subjects=subjects,
            metrics=metrics,
            dimensions=dimensions,
            time_window=time_window,
            data_requirements=self._data_requirements(task_type, subjects, dimensions, metrics, task.filters),
            operators=self._operators(task_type, need_diagnosis),
            need_diagnosis=need_diagnosis,
            reason=self._reason(task_type, task, subjects, dimensions),
        )

    def _resolve_task_type(self, task: InventoryAnalysisTask) -> str:
        if task.task_type != "auto":
            return task.task_type
        text = task.user_query.lower()
        if any(keyword in text for keyword in ("分布", "分布情况", "按仓库", "不同仓库", "矩阵")):
            return "distribution"
        if any(keyword in text for keyword in ("趋势", "过去", "最近", "近", "变化", "恶化", "改善")):
            return "trend"
        if any(keyword in text for keyword in ("对比", "比较", "相比", "哪个更", "谁更", "差异")):
            return "comparison"
        if any(keyword in text for keyword in ("异常", "风险", "为什么", "根因", "诊断", "建议")):
            return "diagnosis"
        if any(keyword in text for keyword in ("多少", "有多少", "当前", "现在", "在途", "调拨中", "库存量")):
            return "fact_query"
        return "diagnosis"

    def _resolve_subjects(self, task: InventoryAnalysisTask) -> list[InventoryAnalysisSubject]:
        subjects = list(task.subjects)
        seen: set[tuple[str, str]] = {(item.subject_type, item.subject_id) for item in subjects}
        text = task.user_query.lower()
        for category in self.repository.categories():
            if category.category_id.lower() in text or category.name.lower() in text:
                key = ("CATEGORY", category.category_id)
                if key not in seen:
                    seen.add(key)
                    subjects.append(
                        InventoryAnalysisSubject(
                            subject_type="CATEGORY",
                            subject_id=category.category_id,
                            display_name=category.name,
                        )
                    )
        for sku in self.repository.skus():
            if sku.sku_id.lower() in text or sku.name.lower() in text:
                key = ("SKU", sku.sku_id)
                if key not in seen:
                    seen.add(key)
                    subjects.append(
                        InventoryAnalysisSubject(subject_type="SKU", subject_id=sku.sku_id, display_name=sku.name)
                    )
        for warehouse in self.repository.warehouses():
            if warehouse.warehouse_id.lower() in text or warehouse.name.lower() in text:
                key = ("WAREHOUSE", warehouse.warehouse_id)
                if key not in seen:
                    seen.add(key)
                    subjects.append(
                        InventoryAnalysisSubject(
                            subject_type="WAREHOUSE",
                            subject_id=warehouse.warehouse_id,
                            display_name=warehouse.name,
                        )
                    )
        return subjects

    def _resolve_dimensions(self, task: InventoryAnalysisTask, task_type: str) -> list[str]:
        if task.dimensions:
            return task.dimensions
        text = task.user_query.lower()
        dimensions: list[str] = []
        if "品类" in text or task_type in {"distribution", "comparison"}:
            dimensions.append("category")
        if "仓" in text or "仓库" in text or task_type == "distribution":
            dimensions.append("warehouse")
        if "sku" in text or "商品" in text:
            dimensions.append("sku")
        if task_type == "trend":
            dimensions.append("time")
        return dimensions or ["category"]

    @staticmethod
    def _resolve_metrics(task: InventoryAnalysisTask, task_type: str) -> list[str]:
        if task.metrics:
            return task.metrics
        if task_type == "fact_query":
            return ["onhand_qty", "inventory_value", "in_transit_qty"]
        if task_type == "distribution":
            return ["onhand_qty", "inventory_value", "sku_count", "risk_signal_count"]
        if task_type == "comparison":
            return ["inventory_value", "onhand_qty", "dii", "overstock_value", "shortage_signal_count"]
        if task_type == "trend":
            return ["inventory_value", "onhand_qty", "dii"]
        return ["status", "severity", "inventory_value", "dii", "risk_event_count"]

    def _resolve_time_window(self, task: InventoryAnalysisTask) -> TimeWindow:
        if task.time_window.start_date or task.time_window.end_date or task.time_window.relative_days:
            return task.time_window
        match = self._RELATIVE_DAYS_PATTERN.search(task.user_query)
        if match:
            return TimeWindow(relative_days=int(match.group(1)), granularity="day")
        return task.time_window

    @staticmethod
    def _need_diagnosis(task: InventoryAnalysisTask, task_type: str) -> bool:
        if task.need_diagnosis is not None:
            return task.need_diagnosis
        return task_type in {"diagnosis", "root_cause", "recommendation"} or any(
            keyword in task.user_query for keyword in ("异常", "风险", "为什么", "根因", "建议")
        )

    @staticmethod
    def _data_requirements(
        task_type: str,
        subjects: list[InventoryAnalysisSubject],
        dimensions: list[str],
        metrics: list[str],
        filters: dict,
    ) -> list[GraphDataRequirement]:
        traversals = ["ProductCategory->SKU<-OnhandInventory->Warehouse"]
        if any(item.subject_type == "SKU" for item in subjects):
            traversals.append("SKU<-OnhandInventory->Warehouse")
        if "in_transit_qty" in metrics:
            traversals.append("SKU<-TransferInTransit")
        return [
            GraphDataRequirement(
                requirement_id=f"REQ-{task_type.upper()}-FACTS",
                purpose="读取库存分析所需的品类、SKU、仓库和库存事实。",
                start_tags=["ProductCategory", "SKU", "OnhandInventory", "Warehouse"],
                traversals=traversals,
                fields=metrics + dimensions,
                filters=filters,
            )
        ]

    @staticmethod
    def _operators(task_type: str, need_diagnosis: bool) -> list[AnalysisOperator]:
        operators = [
            AnalysisOperator(
                operator_id="semantic_resolve",
                operator_type="semantic_resolve",
                description="把自然语言对象、指标和维度映射到本体白名单。",
                outputs=["subjects", "metrics", "dimensions"],
            ),
            AnalysisOperator(
                operator_id="graph_fetch",
                operator_type="graph_fetch",
                description="按计划从 NebulaGraph repository 读取事实数据。",
                depends_on=["semantic_resolve"],
                outputs=["fact_rows"],
            ),
        ]
        operator_type = "aggregate" if task_type == "fact_query" else task_type
        if operator_type == "comparison":
            operator_type = "compare"
        if operator_type in {"diagnosis", "root_cause", "recommendation"}:
            operator_type = "diagnose"
        operators.append(
            AnalysisOperator(
                operator_id=f"{operator_type}_analysis",
                operator_type=operator_type,  # type: ignore[arg-type]
                description=f"执行 {task_type} 分析算子。",
                depends_on=["graph_fetch"],
                outputs=["analysis_rows", "insights"],
            )
        )
        if need_diagnosis and task_type != "diagnosis":
            operators.append(
                AnalysisOperator(
                    operator_id="diagnosis_drilldown",
                    operator_type="diagnose",
                    description="对高风险对象触发 L1-L3 诊断技能。",
                    depends_on=[f"{operator_type}_analysis"],
                    outputs=["diagnosis_result"],
                )
            )
        operators.append(
            AnalysisOperator(
                operator_id="report",
                operator_type="report",
                description="生成统一库存通分析报告。",
                depends_on=[operators[-1].operator_id],
                outputs=["InventoryAnalysisReport"],
            )
        )
        return operators

    @staticmethod
    def _reason(
        task_type: str,
        task: InventoryAnalysisTask,
        subjects: list[InventoryAnalysisSubject],
        dimensions: list[str],
    ) -> str:
        return (
            f"识别为 {task_type} 分析；命中 {len(subjects)} 个显式对象，"
            f"分析维度为 {', '.join(dimensions)}。原始问题：{task.user_query}"
        )
