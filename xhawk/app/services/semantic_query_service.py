from __future__ import annotations

from time import perf_counter
from typing import Any

from app.core.tracing import trace_recorder
from app.schemas.tracing import TraceEventSource, TraceEventStatus, TraceStage
from ontology.query import GraphReasoningService
from ontology.semantic import OntologySemanticService, SemanticIntent, SemanticQueryPlan, SemanticQueryRequest
from ontology.services import OntologyDataService


class SemanticQueryService:
    """受控语义查询 API 编排服务。
    语义层 → 查询层 → 图谱推理上下文 → 事实数据汇总
    企业级链路拆成三层：`ontology.semantic` 做自然语言到业务白名单映射，
    `ontology.query` 做模板化 nGQL 与审计，
    当前服务只负责把图谱推理上下文和事实数据 汇总成 Dify-facing 响应。
    """

    def __init__(
        self,
        ontology_service: OntologyDataService,
        *,
        semantic_service: OntologySemanticService | None = None,
        graph_reasoning_service: GraphReasoningService | None = None,
    ) -> None:
        self._ontology = ontology_service
        self._semantic = semantic_service or OntologySemanticService.load_default()
        self._graph_reasoning = graph_reasoning_service

    def run(self, request: SemanticQueryRequest) -> dict[str, Any]:
        """执行 NL -> 本体语义计划 -> nGQL 模板 -> 图谱推理上下文 -> 事实汇总。"""
        started_at = perf_counter()
        plan = self.plan(request)
        plan_payload = self._plan_payload(plan)
        trace_recorder.record(
            source=TraceEventSource.FASTAPI,
            stage=TraceStage.SEMANTIC,
            event_type="SEMANTIC_PLAN_CREATED",
            name=plan.intent.value,
            input={
                "user_query": request.user_query,
                "intent": request.intent,
                "sku_ids": request.sku_ids,
                "warehouse_ids": request.warehouse_ids,
                "category_id": request.category_id,
                "risk_event_ids": request.risk_event_ids,
            },
            output=plan_payload,
            evidence_refs=[
                f"{entity.entity_type}:{entity.business_id}"
                for entity in plan.entities
                if entity.business_id
            ],
        )
        graph_context = self._build_graph_context(plan)
        result = self.execute(plan)
        response = {
            "snapshot_id": self._ontology.latest_snapshot_id(),
            "semantic_plan": plan_payload,
            "result": result,
            "context_pack": self._context_pack(plan, graph_context),
            "hard_constraints": self._hard_constraints(),
        }
        trace_recorder.record(
            source=TraceEventSource.FASTAPI,
            stage=TraceStage.SEMANTIC,
            event_type="SEMANTIC_QUERY_COMPLETED",
            name=plan.intent.value,
            status=TraceEventStatus.WARNING if graph_context.get("errors") else TraceEventStatus.SUCCESS,
            output={
                "snapshot_id": response["snapshot_id"],
                "summary": result.get("summary", {}),
                "generated_queries": graph_context.get("generated_queries", []),
                "graph_path_count": len(graph_context.get("graph_paths", [])),
                "errors": graph_context.get("errors", []),
            },
            duration_ms=int((perf_counter() - started_at) * 1000),
        )
        return response

    def plan(self, request: SemanticQueryRequest) -> SemanticQueryPlan:
        """委托本体语义层生成白名单语义计划。"""
        return self._semantic.plan(request)

    def execute(self, plan: SemanticQueryPlan) -> dict[str, Any]:
        """按语义计划读取事实数据，计算和规则仍由诊断服务负责。"""
        if plan.intent == SemanticIntent.CATEGORY_INVENTORY_DRILLDOWN:
            return self._category_inventory_context(plan)
        if plan.intent == SemanticIntent.SKU_SUPPLY_CONTEXT:
            return self._sku_supply_context(plan)
        if plan.intent == SemanticIntent.WAREHOUSE_INVENTORY_CONTEXT:
            return self._warehouse_inventory_context(plan)
        if plan.intent == SemanticIntent.RISK_ACTION_CONTEXT:
            return self._risk_action_context(plan)
        raise ValueError(f"Unsupported semantic intent: {plan.intent}")

    def _category_inventory_context(self, plan: SemanticQueryPlan) -> dict[str, Any]:
        category_ids = [plan.category_id] if plan.category_id else [category.category_id for category in self._ontology.categories()]
        sku_ids = [sku.sku_id for category_id in category_ids for sku in self._ontology.get_category_skus(category_id)]
        sku_set = set(sku_ids)
        positions = [item for item in self._ontology.inventory_positions() if item.sku_id in sku_set]
        amounts = [item for item in self._ontology.inventory_amounts() if item.sku_id in sku_set]
        return {
            "intent": plan.intent.value,
            "category_ids": category_ids,
            "sku_ids": sku_ids,
            "inventory_positions": [self._inventory_payload(item) for item in positions],
            "inventory_amounts": [self._amount_payload(item) for item in amounts],
            "summary": {
                "category_count": len(category_ids),
                "sku_count": len(sku_ids),
                "inventory_position_count": len(positions),
                "total_inventory_qty": sum(item.qty for item in positions),
                "total_inventory_amount": sum(item.amount for item in amounts),
            },
        }

    def _sku_supply_context(self, plan: SemanticQueryPlan) -> dict[str, Any]:
        sku_ids = plan.sku_ids or [sku.sku_id for sku in self._ontology.skus()]
        warehouse_scope = plan.warehouse_ids or None
        sku_set = set(sku_ids)
        positions = [item for item in self._ontology.inventory_positions(warehouse_scope) if item.sku_id in sku_set]
        batches = [item for item in self._ontology.batch_lots(sku_ids, warehouse_scope) if item.sku_id in sku_set]
        forecasts = [item for item in self._ontology.demand_forecasts(sku_ids, warehouse_scope) if item.sku_id in sku_set]
        orders = [item for item in self._ontology.purchase_orders(sku_ids, warehouse_scope) if item.sku_id in sku_set]
        return {
            "intent": plan.intent.value,
            "sku_ids": sku_ids,
            "inventory_positions": [self._inventory_payload(item) for item in positions],
            "batch_lots": [self._batch_payload(item) for item in batches],
            "demand_forecasts": [self._forecast_payload(item) for item in forecasts],
            "purchase_orders": [self._purchase_order_payload(item) for item in orders],
            "summary": {
                "sku_count": len(sku_ids),
                "inventory_position_count": len(positions),
                "batch_count": len(batches),
                "forecast_count": len(forecasts),
                "purchase_order_count": len(orders),
                "total_inventory_qty": sum(item.qty for item in positions),
            },
        }

    def _warehouse_inventory_context(self, plan: SemanticQueryPlan) -> dict[str, Any]:
        warehouse_scope = plan.warehouse_ids or None
        positions = self._ontology.inventory_positions(warehouse_scope)
        amounts = self._ontology.inventory_amounts(warehouse_scope)
        occupancies = self._ontology.capital_occupancies(warehouse_scope)
        return {
            "intent": plan.intent.value,
            "warehouse_ids": plan.warehouse_ids,
            "inventory_positions": [self._inventory_payload(item) for item in positions],
            "inventory_amounts": [self._amount_payload(item) for item in amounts],
            "capital_occupancies": [self._capital_payload(item) for item in occupancies],
            "summary": {
                "warehouse_count": len(plan.warehouse_ids) or len(self._ontology.warehouses()),
                "inventory_position_count": len(positions),
                "total_inventory_qty": sum(item.qty for item in positions),
                "total_inventory_amount": sum(item.amount for item in amounts),
                "total_capital_occupied": sum(item.amount for item in occupancies),
            },
        }

    def _risk_action_context(self, plan: SemanticQueryPlan) -> dict[str, Any]:
        return {
            "intent": plan.intent.value,
            "risk_event_ids": plan.risk_event_ids,
            "sku_ids": plan.sku_ids,
            "summary": {
                "risk_event_count": len(plan.risk_event_ids),
                "sku_count": len(plan.sku_ids),
            },
        }

    def _build_graph_context(self, plan: SemanticQueryPlan) -> dict[str, Any]:
        if self._graph_reasoning is None:
            return {
                "enabled": False,
                "intent": plan.intent.value,
                "generated_queries": [],
                "graph_paths": [],
                "errors": [],
                "hard_constraints": self._graph_hard_constraints(),
            }
        return self._graph_reasoning.build_context(plan)

    def _context_pack(self, plan: SemanticQueryPlan, graph_context: dict[str, Any]) -> dict[str, Any]:
        return {
            "snapshot_id": self._ontology.latest_snapshot_id(),
            "context_pack_version": "ontology-semantic-v1",
            "enabled": graph_context.get("enabled", False),
            "graph_backend": "nebula",
            "scenario_type": plan.intent.value,
            "category_id": plan.category_id,
            "sku_ids": plan.sku_ids,
            "warehouse_ids": plan.warehouse_ids,
            "risk_event_ids": plan.risk_event_ids,
            "assumptions": plan.assumptions,
            "hard_constraints": self._graph_hard_constraints(),
            "graph_context": graph_context,
        }

    def _plan_payload(self, plan: SemanticQueryPlan) -> dict[str, Any]:
        return {
            "intent": plan.intent.value,
            "entities": [
                {
                    "entity_type": entity.entity_type,
                    "business_id": entity.business_id,
                    "canonical_name": entity.canonical_name,
                    "matched_term": entity.matched_term,
                    "confidence": entity.confidence,
                }
                for entity in plan.entities
            ],
            "metrics": [
                {
                    "metric_id": metric.metric_id,
                    "canonical_name": metric.canonical_name,
                    "matched_term": metric.matched_term,
                    "unit": metric.unit,
                    "confidence": metric.confidence,
                }
                for metric in plan.metrics
            ],
            "sku_ids": plan.sku_ids,
            "warehouse_ids": plan.warehouse_ids,
            "category_id": plan.category_id,
            "risk_event_ids": plan.risk_event_ids,
            "assumptions": plan.assumptions,
            "planner_notes": plan.planner_notes,
            "allowed_execution_surface": [
                "ontology.semantic.OntologySemanticService",
                "ontology.query.GraphQueryBuilder",
                "ontology.query.NqlAuditGuard",
                "app.repository.NebulaGraphQueryRepository.execute_audited",
            ],
        }

    @staticmethod
    def _hard_constraints() -> dict[str, bool]:
        return {
            "read_only": True,
            "agent_must_not_execute_ngql": True,
            "semantic_plan_whitelist_only": True,
            "template_generated_ngql_only": True,
            "audited_ngql_only": True,
            "no_freeform_query_text_execution": True,
        }

    @staticmethod
    def _graph_hard_constraints() -> dict[str, bool]:
        return {
            "read_only_graph": True,
            "template_generated_ngql": True,
            "audited_ngql_only": True,
            "agent_must_not_execute_ngql": True,
        }

    @staticmethod
    def _inventory_payload(item: Any) -> dict[str, Any]:
        return {
            "sku_id": item.sku_id,
            "warehouse_id": item.warehouse_id,
            "quantity": item.qty,
            "daily_sales_qty": item.daily_sales_qty,
            "in_transit_po_qty": item.in_transit_po_qty,
        }

    @staticmethod
    def _batch_payload(item: Any) -> dict[str, Any]:
        return {
            "batch_id": item.batch_id,
            "sku_id": item.sku_id,
            "warehouse_id": item.warehouse_id,
            "quantity": item.qty,
            "remaining_days": item.remaining_days,
            "fefo_rank": item.fefo_rank,
        }

    @staticmethod
    def _amount_payload(item: Any) -> dict[str, Any]:
        return {
            "amount_id": item.amount_id,
            "sku_id": item.sku_id,
            "warehouse_id": item.warehouse_id,
            "amount": item.amount,
            "currency": item.currency,
            "snapshot_date": item.snapshot_date.isoformat(),
        }

    @staticmethod
    def _forecast_payload(item: Any) -> dict[str, Any]:
        return {
            "forecast_id": item.forecast_id,
            "sku_id": item.sku_id,
            "warehouse_id": item.warehouse_id,
            "forecast_date": item.forecast_date.isoformat(),
            "horizon_days": item.horizon_days,
            "forecast_qty": item.forecast_qty,
            "confidence": item.confidence_level,
            "method": item.method,
        }

    @staticmethod
    def _purchase_order_payload(item: Any) -> dict[str, Any]:
        return {
            "po_id": item.po_id,
            "sku_id": item.sku_id,
            "warehouse_id": item.warehouse_id,
            "quantity": item.quantity,
            "unit_price": item.unit_price,
            "status": item.status,
            "expected_delivery_date": item.expected_delivery_date.isoformat() if item.expected_delivery_date else None,
        }

    @staticmethod
    def _capital_payload(item: Any) -> dict[str, Any]:
        return {
            "occupancy_id": item.occupancy_id,
            "sku_id": item.sku_id,
            "warehouse_id": item.warehouse_id,
            "category_id": item.category_id,
            "amount": item.amount,
            "currency": item.currency,
            "rate": item.rate,
            "calculation_date": item.calculation_date.isoformat(),
        }
