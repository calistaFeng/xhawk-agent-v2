"""库存通通用分析执行器。

Executor 消费 `InventoryAnalysisPlan`，从 NebulaGraph repository 读取事实对象，
执行分布、对比、事实查询、趋势占位和 L1-L3 诊断下钻。
这里的目标是让用户问题
足够灵活，同时所有事实仍来自受控图谱接口。
"""

from __future__ import annotations

from collections import defaultdict
from typing import Any, Literal

from app.repository import Category, GraphRepository, InventoryPosition, Sku, Warehouse
from inventory_agent.schemas import (
    DiagnosisRecommendation,
    DiagnosisRunResult,
    InventoryAnalysisPlan,
    InventoryAnalysisReport,
    InventoryAnalysisResult,
    InventoryAnalysisSubject,
    InventoryAnalysisTask,
    InventoryDiagnosisTask,
)

from .diagnosis_service import InventoryDiagnosisService
from .executor import DiagnosisExecutor
from .planner import InventoryDiagnosisPlanner


def _round(value: float, digits: int = 2) -> float:
    return round(float(value), digits)


class InventoryAnalysisExecutor:
    """库存通通用分析计划执行器。"""
    def __init__(self, repository: GraphRepository, diagnosis_service: InventoryDiagnosisService) -> None:
        self.repository = repository
        self.diagnosis_service = diagnosis_service
        self._diagnosis_planner = InventoryDiagnosisPlanner()
        self._diagnosis_executor = DiagnosisExecutor(diagnosis_service)

    def execute(self, task: InventoryAnalysisTask, plan: InventoryAnalysisPlan) -> InventoryAnalysisResult:
        """执行分析计划并返回统一分析结果。"""
        fact_rows = self._fact_rows(plan)
        warnings: list[str] = []
        missing_evidence = self._time_missing_evidence(plan)
        diagnosis_result: DiagnosisRunResult | None = None

        if plan.task_type == "distribution":
            rows, insights = self._distribution_rows(plan, fact_rows)
        elif plan.task_type == "comparison":
            rows, insights = self._comparison_rows(plan, fact_rows)
        elif plan.task_type == "fact_query":
            rows, insights = self._fact_query_rows(plan, fact_rows)
        elif plan.task_type == "trend":
            rows, insights = self._trend_rows(plan, fact_rows, missing_evidence)
        elif plan.task_type in {"diagnosis", "root_cause", "recommendation"}:
            diagnosis_result = self._run_diagnosis(task, plan)
            rows = self._rows_from_diagnosis(diagnosis_result)
            insights = [
                f"诊断结果为 {diagnosis_result.report.status}，风险等级 {diagnosis_result.report.severity}。"
            ]
        else:
            rows, insights = self._fact_query_rows(plan, fact_rows)

        recommendation = self._diagnosis_recommendation(plan, rows)
        if plan.need_diagnosis and diagnosis_result is None and recommendation.should_diagnose:
            diagnosis_result = self._run_diagnosis(task, plan, recommendation.targets)
            missing_evidence.extend(diagnosis_result.missing_evidence)
            warnings.extend(diagnosis_result.warnings)

        report = InventoryAnalysisReport(
            report_id=f"INV-ANALYSIS-{self.repository.latest_snapshot_id()}-{task.task_id}",
            snapshot_id=self.repository.latest_snapshot_id(),
            task_type=plan.task_type,
            title=self._title(plan),
            summary=self._summary(plan, rows, insights, recommendation),
            subjects=plan.subjects,
            metrics=plan.metrics,
            dimensions=plan.dimensions,
            rows=rows,
            insights=insights,
            risk_ranking=self._risk_ranking(rows),
            diagnosis_recommendation=recommendation,
            source_refs=self._source_refs(plan),
            warnings=warnings,
            missing_evidence=sorted(set(missing_evidence)),
        )
        return InventoryAnalysisResult(task_id=task.task_id, plan=plan, report=report, diagnosis_result=diagnosis_result)

    def _fact_rows(self, plan: InventoryAnalysisPlan) -> list[dict[str, Any]]:
        categories = {item.category_id: item for item in self.repository.categories()}
        warehouses = {item.warehouse_id: item for item in self.repository.warehouses()}
        skus = {item.sku_id: item for item in self.repository.skus()}
        warehouse_filter = self._warehouse_filter(plan)
        positions = self.repository.inventory_positions(sorted(warehouse_filter) if warehouse_filter else None)
        rows: list[dict[str, Any]] = []
        for position in positions:
            sku = skus.get(position.sku_id)
            if sku is None or not self._matches_subjects(plan.subjects, position, sku):
                continue
            category = categories[sku.category_id]
            warehouse = warehouses.get(position.warehouse_id)
            rows.append(self._fact_row(position, sku, category, warehouse))
        return rows

    def _fact_row(
        self,
        position: InventoryPosition,
        sku: Sku,
        category: Category,
        warehouse: Warehouse | None,
    ) -> dict[str, Any]:
        inventory_value = position.qty * sku.unit_cost
        target_qty = max(position.daily_sales_qty * category.target_turnover_days * sku.lifecycle_coeff, sku.safety_stock)
        overstock_qty = max(position.qty - target_qty, 0.0)
        shortage_qty = max(sku.safety_stock - position.qty, 0.0)
        turnover_days = position.qty / position.daily_sales_qty if position.daily_sales_qty else 0.0
        corrected_target_days = category.target_turnover_days * category.role_coeff * sku.lifecycle_coeff
        dii = turnover_days / corrected_target_days * 100 if corrected_target_days else 0.0
        return {
            "category_id": category.category_id,
            "category_name": category.name,
            "warehouse_id": position.warehouse_id,
            "warehouse_name": warehouse.name if warehouse else position.warehouse_id,
            "region": warehouse.region if warehouse else "",
            "sku_id": sku.sku_id,
            "sku_name": sku.name,
            "onhand_qty": _round(position.qty),
            "daily_sales_qty": _round(position.daily_sales_qty),
            "in_transit_qty": _round(position.in_transit_po_qty),
            "inventory_value": _round(inventory_value),
            "dii": _round(dii),
            "overstock_value": _round(overstock_qty * sku.unit_cost),
            "shortage_qty": _round(shortage_qty),
            "shortage_signal_count": 1 if shortage_qty > 0 else 0,
            "risk_signal_count": 1 if overstock_qty > 0 or shortage_qty > 0 else 0,
        }

    def _distribution_rows(
        self,
        plan: InventoryAnalysisPlan,
        fact_rows: list[dict[str, Any]],
    ) -> tuple[list[dict[str, Any]], list[str]]:
        group_keys = self._group_keys(plan.dimensions)
        rows = self._aggregate(fact_rows, group_keys)
        total_value = sum(float(row["inventory_value"]) for row in rows) or 1.0
        for row in rows:
            row["inventory_value_share"] = _round(float(row["inventory_value"]) / total_value, 4)
        top = max(rows, key=lambda item: float(item["inventory_value"]), default=None)
        insights = []
        if top:
            insights.append(
                f"{self._row_label(top, group_keys)} 库存金额最高，占比 {top['inventory_value_share']}。"
            )
        if len(group_keys) >= 2:
            insights.append("已按 " + "×".join(group_keys) + " 输出库存分布矩阵，可用于发现集中库存和异常仓。")
        return rows, insights

    def _comparison_rows(
        self,
        plan: InventoryAnalysisPlan,
        fact_rows: list[dict[str, Any]],
    ) -> tuple[list[dict[str, Any]], list[str]]:
        if plan.subjects:
            rows = [self._aggregate_subject(subject, fact_rows) for subject in plan.subjects]
        else:
            rows = self._aggregate(fact_rows, self._group_keys(plan.dimensions))
        rows = [row for row in rows if row]
        rows.sort(key=lambda item: float(item.get("inventory_value", 0.0)), reverse=True)
        insights = []
        if len(rows) >= 2:
            leader = rows[0]
            follower = rows[1]
            delta = float(leader.get("inventory_value", 0.0)) - float(follower.get("inventory_value", 0.0))
            insights.append(
                f"{self._row_display_name(leader)} 库存金额最高，比 {self._row_display_name(follower)} 高 {_round(delta)}。"
            )
        elif rows:
            insights.append(f"{self._row_display_name(rows[0])} 是本次对比唯一命中对象。")
        return rows, insights

    def _fact_query_rows(
        self,
        plan: InventoryAnalysisPlan,
        fact_rows: list[dict[str, Any]],
    ) -> tuple[list[dict[str, Any]], list[str]]:
        group_keys = self._group_keys(plan.dimensions) if plan.subjects else []
        rows = self._aggregate(fact_rows, group_keys)
        total_in_transit = sum(float(row.get("in_transit_qty", 0.0)) for row in rows)
        total_onhand = sum(float(row.get("onhand_qty", 0.0)) for row in rows)
        insights = [f"当前范围在手库存 {_round(total_onhand)}，在途数量 {_round(total_in_transit)}。"]
        return rows, insights

    def _trend_rows(
        self,
        plan: InventoryAnalysisPlan,
        fact_rows: list[dict[str, Any]],
        missing_evidence: list[str],
    ) -> tuple[list[dict[str, Any]], list[str]]:
        rows = self._aggregate(fact_rows, self._group_keys(plan.dimensions))
        if missing_evidence:
            insights = ["当前图谱只提供最新快照，无法严肃判断时间趋势；报告仅展示当前快照基线。"]
        else:
            insights = ["已生成当前快照趋势基线。"]
        return rows, insights

    def _aggregate(self, fact_rows: list[dict[str, Any]], group_keys: list[str]) -> list[dict[str, Any]]:
        grouped: dict[tuple[Any, ...], list[dict[str, Any]]] = defaultdict(list)
        if not group_keys:
            grouped[("GLOBAL",)].extend(fact_rows)
        else:
            for row in fact_rows:
                grouped[tuple(row.get(key) for key in group_keys)].append(row)
        output: list[dict[str, Any]] = []
        for key, rows in grouped.items():
            item: dict[str, Any] = {}
            if group_keys:
                for index, group_key in enumerate(group_keys):
                    item[group_key] = key[index]
                self._add_display_names(item, rows)
            else:
                item["subject_type"] = "GLOBAL"
                item["subject_id"] = "GLOBAL"
                item["display_name"] = "全局库存"
            item.update(self._metric_summary(rows))
            output.append(item)
        output.sort(key=lambda item: float(item.get("inventory_value", 0.0)), reverse=True)
        return output

    def _aggregate_subject(self, subject: InventoryAnalysisSubject, fact_rows: list[dict[str, Any]]) -> dict[str, Any]:
        rows = [row for row in fact_rows if self._row_matches_subject(row, subject)]
        if not rows:
            return {}
        item = {
            "subject_type": subject.subject_type,
            "subject_id": subject.subject_id,
            "display_name": subject.display_name or subject.subject_id,
        }
        item.update(self._metric_summary(rows))
        return item

    @staticmethod
    def _metric_summary(rows: list[dict[str, Any]]) -> dict[str, Any]:
        sku_ids = {row["sku_id"] for row in rows}
        inventory_value = sum(float(row["inventory_value"]) for row in rows)
        onhand_qty = sum(float(row["onhand_qty"]) for row in rows)
        daily_sales_qty = sum(float(row["daily_sales_qty"]) for row in rows)
        target_dii = sum(float(row["dii"]) for row in rows) / len(rows) if rows else 0.0
        return {
            "onhand_qty": _round(onhand_qty),
            "inventory_value": _round(inventory_value),
            "in_transit_qty": _round(sum(float(row["in_transit_qty"]) for row in rows)),
            "daily_sales_qty": _round(daily_sales_qty),
            "sku_count": len(sku_ids),
            "dii": _round(target_dii),
            "overstock_value": _round(sum(float(row["overstock_value"]) for row in rows)),
            "shortage_qty": _round(sum(float(row["shortage_qty"]) for row in rows)),
            "shortage_signal_count": int(sum(int(row["shortage_signal_count"]) for row in rows)),
            "risk_signal_count": int(sum(int(row["risk_signal_count"]) for row in rows)),
        }

    def _run_diagnosis(
        self,
        task: InventoryAnalysisTask,
        plan: InventoryAnalysisPlan,
        targets: list[InventoryAnalysisSubject] | None = None,
    ) -> DiagnosisRunResult:
        subjects = targets or plan.subjects
        category_ids = [item.subject_id for item in subjects if item.subject_type == "CATEGORY"]
        sku_ids = [item.subject_id for item in subjects if item.subject_type == "SKU"]
        warehouse_ids = [item.subject_id for item in subjects if item.subject_type == "WAREHOUSE"]
        diagnosis_task = InventoryDiagnosisTask(
            task_id=f"{task.task_id}-DIAG",
            user_query=task.user_query,
            diagnosis_depth="auto",
            category_ids=category_ids,
            sku_ids=sku_ids,
            warehouse_ids=warehouse_ids,
            constraints=task.constraints,
        )
        diagnosis_plan = self._diagnosis_planner.plan(diagnosis_task)
        return self._diagnosis_executor.execute(diagnosis_task, diagnosis_plan)

    @staticmethod
    def _rows_from_diagnosis(result: DiagnosisRunResult) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        if result.l1 is not None:
            for category in result.l1.top_categories:
                rows.append(category.model_dump(mode="json"))
        for key, l2 in result.l2_results.items():
            rows.append(
                {
                    "subject_type": "CATEGORY",
                    "subject_id": key,
                    "display_name": l2.category_name,
                    "status": l2.status.value,
                    "severity": l2.severity.value,
                    "risk_event_count": len(l2.risk_events),
                }
            )
        for l3 in result.l3_results.values():
            for risk in l3.sku_warehouse_risks:
                rows.append(risk.model_dump(mode="json"))
        return rows

    @staticmethod
    def _diagnosis_recommendation(
        plan: InventoryAnalysisPlan,
        rows: list[dict[str, Any]],
    ) -> DiagnosisRecommendation:
        if plan.task_type in {"diagnosis", "root_cause", "recommendation"}:
            return DiagnosisRecommendation(should_diagnose=True, level="L1", targets=plan.subjects, reason="用户直接请求诊断分析。")
        if not rows:
            return DiagnosisRecommendation(reason="没有命中可诊断对象。")
        risky = max(rows, key=lambda item: float(item.get("risk_signal_count", 0)) + float(item.get("overstock_value", 0)) / 10000)
        if float(risky.get("risk_signal_count", 0)) <= 0 and float(risky.get("overstock_value", 0)) <= 0:
            return DiagnosisRecommendation(reason="分析结果未发现明显下钻信号。")
        targets: list[InventoryAnalysisSubject] = []
        if risky.get("category_id"):
            targets.append(
                InventoryAnalysisSubject(
                    subject_type="CATEGORY",
                    subject_id=str(risky["category_id"]),
                    display_name=str(risky.get("category_name", risky["category_id"])),
                )
            )
        elif risky.get("subject_type") == "CATEGORY":
            targets.append(
                InventoryAnalysisSubject(
                    subject_type="CATEGORY",
                    subject_id=str(risky["subject_id"]),
                    display_name=str(risky.get("display_name", risky["subject_id"])),
                )
            )
        level: Literal["L1", "L2", "L3"] = "L2" if targets else "L1"
        return DiagnosisRecommendation(
            should_diagnose=bool(targets),
            level=level,
            targets=targets,
            reason=f"{self_or_static_row_label(risky)} 存在风险信号，建议进入 {level} 下钻。",
        )

    @staticmethod
    def _risk_ranking(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
        ranked = sorted(
            rows,
            key=lambda item: float(item.get("risk_signal_count", 0)) * 10000 + float(item.get("overstock_value", 0)),
            reverse=True,
        )
        return [
            {
                "rank": index + 1,
                "target": self_or_static_row_label(row),
                "risk_signal_count": row.get("risk_signal_count", 0),
                "overstock_value": row.get("overstock_value", 0),
            }
            for index, row in enumerate(ranked[:5])
            if float(row.get("risk_signal_count", 0)) > 0 or float(row.get("overstock_value", 0)) > 0
        ]

    @staticmethod
    def _time_missing_evidence(plan: InventoryAnalysisPlan) -> list[str]:
        if plan.time_window.relative_days or plan.time_window.start_date or plan.time_window.end_date:
            return ["MetricSnapshot.history", "TimeBucket.history"]
        return []

    @staticmethod
    def _source_refs(plan: InventoryAnalysisPlan) -> list[str]:
        refs = ["NebulaGraphRepository.categories", "NebulaGraphRepository.skus", "NebulaGraphRepository.inventory_positions"]
        if any("TransferInTransit" in traversal for req in plan.data_requirements for traversal in req.traversals):
            refs.append("OnhandInventory.in_transit_po_qty")
        return refs

    @staticmethod
    def _title(plan: InventoryAnalysisPlan) -> str:
        return f"库存通{plan.task_type}分析"

    @staticmethod
    def _summary(
        plan: InventoryAnalysisPlan,
        rows: list[dict[str, Any]],
        insights: list[str],
        recommendation: DiagnosisRecommendation,
    ) -> str:
        prefix = insights[0] if insights else f"本次分析生成 {len(rows)} 条结果。"
        if recommendation.should_diagnose:
            return f"{prefix} {recommendation.reason}"
        return prefix

    @staticmethod
    def _group_keys(dimensions: list[str]) -> list[str]:
        mapping = {"category": "category_id", "warehouse": "warehouse_id", "sku": "sku_id", "time": "snapshot_id"}
        return [mapping[item] for item in dimensions if item in mapping and item != "time"]

    @staticmethod
    def _add_display_names(item: dict[str, Any], rows: list[dict[str, Any]]) -> None:
        sample = rows[0] if rows else {}
        for key, name_key in (
            ("category_id", "category_name"),
            ("warehouse_id", "warehouse_name"),
            ("sku_id", "sku_name"),
        ):
            if key in item:
                item[name_key] = sample.get(name_key, item[key])

    @staticmethod
    def _warehouse_filter(plan: InventoryAnalysisPlan) -> set[str]:
        warehouse_ids = {
            item.subject_id for item in plan.subjects if item.subject_type in {"WAREHOUSE", "SKU_WAREHOUSE"}
        }
        raw = plan.data_requirements[0].filters.get("warehouse_ids") if plan.data_requirements else None
        if isinstance(raw, list):
            warehouse_ids.update(str(item) for item in raw)
        return warehouse_ids

    @staticmethod
    def _matches_subjects(
        subjects: list[InventoryAnalysisSubject],
        position: InventoryPosition,
        sku: Sku,
    ) -> bool:
        if not subjects:
            return True
        category_subjects = {item.subject_id for item in subjects if item.subject_type == "CATEGORY"}
        sku_subjects = {item.subject_id for item in subjects if item.subject_type == "SKU"}
        warehouse_subjects = {item.subject_id for item in subjects if item.subject_type == "WAREHOUSE"}
        return (
            (not category_subjects or sku.category_id in category_subjects)
            and (not sku_subjects or position.sku_id in sku_subjects)
            and (not warehouse_subjects or position.warehouse_id in warehouse_subjects)
        )

    @staticmethod
    def _row_matches_subject(row: dict[str, Any], subject: InventoryAnalysisSubject) -> bool:
        if subject.subject_type == "CATEGORY":
            return row.get("category_id") == subject.subject_id
        if subject.subject_type == "SKU":
            return row.get("sku_id") == subject.subject_id
        if subject.subject_type == "WAREHOUSE":
            return row.get("warehouse_id") == subject.subject_id
        return True

    @staticmethod
    def _row_label(row: dict[str, Any], group_keys: list[str]) -> str:
        labels = []
        for key in group_keys:
            name_key = key.replace("_id", "_name")
            labels.append(str(row.get(name_key) or row.get(key)))
        return "×".join(labels) if labels else "全局库存"

    @staticmethod
    def _row_display_name(row: dict[str, Any]) -> str:
        return self_or_static_row_label(row)


def self_or_static_row_label(row: dict[str, Any]) -> str:
    """在静态方法中复用的行标签生成函数。"""
    for key in ("display_name", "category_name", "sku_name", "warehouse_name", "category_id", "sku_id", "warehouse_id"):
        value = row.get(key)
        if value:
            return str(value)
    if row.get("subject_id"):
        return str(row["subject_id"])
    return "全局库存"
