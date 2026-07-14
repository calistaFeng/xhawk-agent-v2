"""库存通 诊断 DAG 执行器。

Executor 负责消费 Planner 生成的计划，调用现有 L1/L2/L3 诊断服务，
并将多层结果组装成库存通报告信封。
"""

from __future__ import annotations

from app.schemas import L2DiagnosisResponse, L3DiagnosisResponse, ReportScope
from inventory_agent.schemas import DiagnosisPlan, DiagnosisRunResult, InventoryDiagnosisTask

from .assemble import assemble_inventory_report
from .diagnosis_service import InventoryDiagnosisService

_DEFAULT_TOP_N = 3


class DiagnosisExecutor:
    """同步诊断计划执行器。

    第一版保留 DAG 和 parallel_groups 语义，但执行方式是确定性的同步循环；
    后续如果要接 async 或任务队列，可以替换本类而不改 Planner 和 API schema。
    """

    def __init__(self, diagnosis_service: InventoryDiagnosisService) -> None:
        self.diagnosis_service = diagnosis_service

    def execute(self, task: InventoryDiagnosisTask, plan: DiagnosisPlan) -> DiagnosisRunResult:
        """执行诊断计划并返回统一运行结果。"""
        warnings: list[str] = []
        l1 = None
        l2_results: dict[str, L2DiagnosisResponse] = {}
        l3_results: dict[str, L3DiagnosisResponse] = {}

        if plan.strategy in {"l1_only", "progressive_drilldown", "full_diagnosis"}:
            l1 = self.diagnosis_service.diagnose_l1(warehouse_scope=task.warehouse_ids)

        if plan.strategy == "l2_direct":
            l1 = self.diagnosis_service.diagnose_l1(warehouse_scope=task.warehouse_ids)
            l2_results.update(self._run_l2(task.category_ids, task.warehouse_ids))
            l3_results.update(self._run_l3_from_l2(task, l2_results, warnings))
        elif plan.strategy == "l3_direct":
            l3_results["direct"] = self.diagnosis_service.diagnose_l3(
                warehouse_scope=task.warehouse_ids,
                category_id=task.category_ids[0] if task.category_ids else None,
                sku_ids=task.sku_ids,
            )
            if task.category_ids:
                l2_results.update(self._run_l2(task.category_ids, task.warehouse_ids))
            l1 = self.diagnosis_service.diagnose_l1(warehouse_scope=task.warehouse_ids)
        elif plan.strategy in {"progressive_drilldown", "full_diagnosis"}:
            if l1 is None:
                l1 = self.diagnosis_service.diagnose_l1(warehouse_scope=task.warehouse_ids)
            category_ids = self._category_ids_from_l1(l1, task)
            if category_ids:
                l2_results.update(self._run_l2(category_ids, task.warehouse_ids))
            else:
                warnings.append("L1 未生成可下钻品类，跳过 L2/L3。")
            l3_results.update(self._run_l3_from_l2(task, l2_results, warnings))

        primary_l2 = self._primary_l2(l2_results)
        merged_l3 = self._merge_l3_results(l3_results)
        report = assemble_inventory_report(
            self._report_scope(task, primary_l2, merged_l3),
            l1=l1,
            l2=primary_l2,
            l3=merged_l3,
        )
        missing_evidence = self._missing_evidence(l1, l2_results, l3_results)
        return DiagnosisRunResult(
            task_id=task.task_id,
            plan=plan,
            l1=l1,
            l2_results=l2_results,
            l3_results=l3_results,
            report=report,
            warnings=warnings,
            missing_evidence=missing_evidence,
        )

    def _run_l2(self, category_ids: list[str], warehouse_ids: list[str]) -> dict[str, L2DiagnosisResponse]:
        """并行语义下的 L2 批量执行；当前同步逐个调用。"""
        return {
            category_id: self.diagnosis_service.diagnose_l2(category_id, warehouse_scope=warehouse_ids)
            for category_id in category_ids
        }

    def _run_l3_from_l2(
        self,
        task: InventoryDiagnosisTask,
        l2_results: dict[str, L2DiagnosisResponse],
        warnings: list[str],
    ) -> dict[str, L3DiagnosisResponse]:
        """从 L2 下钻目标生成 L3 诊断。"""
        results: dict[str, L3DiagnosisResponse] = {}
        for category_id, l2 in l2_results.items():
            sku_ids, warehouse_ids = self._l3_targets_from_l2(l2)
            if not sku_ids:
                warnings.append(f"L2({category_id}) 未生成 L3 SKU 下钻目标。")
                continue
            scope_warehouses = sorted(set(task.warehouse_ids or warehouse_ids))
            results[category_id] = self.diagnosis_service.diagnose_l3(
                warehouse_scope=scope_warehouses,
                category_id=category_id,
                sku_ids=sku_ids,
            )
        return results

    def _category_ids_from_l1(self, l1: object, task: InventoryDiagnosisTask) -> list[str]:
        """从 L1 priority_categories 中选出需要进入 L2 的品类。"""
        top_n = self._top_n(task)
        categories = getattr(l1, "priority_categories", [])
        category_ids = [item.category_id for item in categories[:top_n] if getattr(item, "category_id", "")]
        if category_ids:
            return category_ids
        top_categories = getattr(l1, "top_categories", [])
        return [item.category_id for item in top_categories[:top_n] if getattr(item, "category_id", "")]

    @staticmethod
    def _l3_targets_from_l2(l2: L2DiagnosisResponse) -> tuple[list[str], list[str]]:
        """从 L2 drill_down_targets 中解析 L3 的 SKU 和仓库目标。"""
        sku_ids: list[str] = []
        warehouse_ids: list[str] = []
        for target in l2.drill_down_targets:
            if not isinstance(target, dict):
                continue
            sku_id = target.get("sku_id")
            warehouse_id = target.get("warehouse_id")
            if sku_id and str(sku_id) not in sku_ids:
                sku_ids.append(str(sku_id))
            if warehouse_id and str(warehouse_id) not in warehouse_ids:
                warehouse_ids.append(str(warehouse_id))
        return sku_ids, warehouse_ids

    @staticmethod
    def _primary_l2(l2_results: dict[str, L2DiagnosisResponse]) -> L2DiagnosisResponse | None:
        """选择报告信封使用的主 L2 结果，优先级按 P0-P3。"""
        if not l2_results:
            return None
        return sorted(l2_results.values(), key=lambda item: item.severity.value)[0]

    @staticmethod
    def _merge_l3_results(l3_results: dict[str, L3DiagnosisResponse]) -> L3DiagnosisResponse | None:
        """合并多个 L3 响应，避免最终报告只带一个 SKU 风险集合。"""
        if not l3_results:
            return None
        responses = list(l3_results.values())
        first = responses[0]
        scan_scope = {
            "merged_keys": list(l3_results),
            "source_count": len(responses),
        }
        return L3DiagnosisResponse(
            diagnosis_id=f"DIAG-L3-MERGED-{first.snapshot_id}",
            snapshot_id=first.snapshot_id,
            scan_scope=scan_scope,
            sku_warehouse_risks=[risk for response in responses for risk in response.sku_warehouse_risks],
            risk_events=[event for response in responses for event in response.risk_events],
            action_recommendations=[
                action for response in responses for action in response.action_recommendations
            ],
            root_cause_trace=[trace for response in responses for trace in response.root_cause_trace],
            next_steps=sorted({step for response in responses for step in response.next_steps}),
            missing_evidence=sorted({item for response in responses for item in response.missing_evidence}),
        )

    @staticmethod
    def _report_scope(
        task: InventoryDiagnosisTask,
        primary_l2: L2DiagnosisResponse | None,
        merged_l3: L3DiagnosisResponse | None,
    ) -> ReportScope:
        """生成报告统一范围。"""
        category_id = task.category_ids[0] if task.category_ids else primary_l2.category_id if primary_l2 else None
        sku_ids = list(task.sku_ids)
        if not sku_ids and merged_l3 is not None:
            sku_ids = sorted({risk.sku_id for risk in merged_l3.sku_warehouse_risks})
        return ReportScope(
            category_id=category_id,
            warehouse_scope=task.warehouse_ids,
            sku_ids=sku_ids,
            horizon_days=task.time_horizon_days,
        )

    @staticmethod
    def _missing_evidence(
        l1: object | None,
        l2_results: dict[str, L2DiagnosisResponse],
        l3_results: dict[str, L3DiagnosisResponse],
    ) -> list[str]:
        """汇总各层诊断声明的缺失证据。"""
        missing: set[str] = set()
        if l1 is not None:
            trend_summary = getattr(l1, "trend_summary", None)
            if trend_summary is not None:
                missing.update(getattr(trend_summary, "missing_evidence", []))
        for l2 in l2_results.values():
            missing.update(l2.missing_evidence)
        for l3 in l3_results.values():
            missing.update(l3.missing_evidence)
        return sorted(missing)

    @staticmethod
    def _top_n(task: InventoryDiagnosisTask) -> int:
        """读取下钻 Top N 限制，避免默认全量扫描 SKU×仓。"""
        raw = task.constraints.get("top_n", _DEFAULT_TOP_N)
        try:
            return max(1, int(raw))
        except (TypeError, ValueError):
            return _DEFAULT_TOP_N
