from __future__ import annotations

import re
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

from .ontology_service import OntologyService


# TODO: 语义层
class SemanticIntent(StrEnum):
    """语义查询白名单意图。"""

    SKU_SUPPLY_CONTEXT = "sku_supply_context"
    WAREHOUSE_INVENTORY_CONTEXT = "warehouse_inventory_context"
    RISK_ACTION_CONTEXT = "risk_action_context"


@dataclass(frozen=True)
class SemanticQueryRequest:
    """语义查询请求。

    Agent 只能传入自然语言、业务 ID 和候选意图，不能传入 SQL/nGQL。
    """

    user_query: str
    intent: str | None = None
    sku_ids: list[str] = field(default_factory=list)
    warehouse_ids: list[str] = field(default_factory=list)
    category_id: str | None = None
    risk_event_ids: list[str] = field(default_factory=list)
    assumptions: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class SemanticQueryPlan:
    """语义查询计划，后续执行只允许走白名单 service/repository 方法。"""

    intent: SemanticIntent
    sku_ids: list[str]
    warehouse_ids: list[str]
    category_id: str | None
    risk_event_ids: list[str]
    assumptions: dict[str, Any]
    planner_notes: list[str]


class SemanticQueryService:
    """受控语义查询服务。
    支持 sku_supply_context、 warehouse_inventory_context 和 risk_action_context
    自然语言只用于识别业务 ID 和选择白名单 intent
    返回 semantic_plan/result/context_pack/hard_constraints
    它负责把 Agent 的自然语言和业务 ID 转成白名单查询计划，再由 OntologyService 执行。
    本服务不接受、不生成、不返回自由 nGQL。
    """

    SKU_PATTERN = re.compile(r"\b(?:MAT|SKU)-[A-Z]{2,}-\d{3}\b", re.IGNORECASE)
    WAREHOUSE_PATTERN = re.compile(r"\b[A-Z]{2}\d{3}\b")
    CATEGORY_PATTERN = re.compile(r"\bCAT-[A-Z0-9-]+\b", re.IGNORECASE)
    RISK_PATTERN = re.compile(r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b", re.IGNORECASE)

    def __init__(self, ontology_service: OntologyService) -> None:
        self._ontology = ontology_service

    def run(self, request: SemanticQueryRequest) -> dict[str, Any]:
        """规划并执行语义查询。"""
        plan = self.plan(request)
        result = self.execute(plan)
        return {
            "snapshot_id": self._ontology.latest_snapshot_id(),
            "semantic_plan": self._plan_payload(plan),
            "result": result,
            "context_pack": self._context_pack(plan),
            "hard_constraints": self._hard_constraints(),
        }

    def plan(self, request: SemanticQueryRequest) -> SemanticQueryPlan:
        """把自然语言请求收敛为白名单语义计划。"""
        user_query = request.user_query.strip()
        notes: list[str] = []
        sku_ids = self._merge_ids(request.sku_ids, self.SKU_PATTERN.findall(user_query))
        warehouse_ids = self._merge_ids(request.warehouse_ids, self.WAREHOUSE_PATTERN.findall(user_query))
        category_id = request.category_id or self._first_or_none(self.CATEGORY_PATTERN.findall(user_query))
        risk_event_ids = self._merge_ids(request.risk_event_ids, self.RISK_PATTERN.findall(user_query))

        if not request.sku_ids and sku_ids:
            notes.append("从 user_query 中识别出 SKU ID。")
        if not request.warehouse_ids and warehouse_ids:
            notes.append("从 user_query 中识别出仓库 ID。")
        if not request.category_id and category_id:
            notes.append("从 user_query 中识别出品类 ID。")
        if not request.risk_event_ids and risk_event_ids:
            notes.append("从 user_query 中识别出风险事件 ID。")

        intent = self._resolve_intent(request.intent, user_query, bool(sku_ids), bool(warehouse_ids), bool(risk_event_ids))
        if not notes:
            notes.append("使用请求中的结构化参数生成语义查询计划。")

        return SemanticQueryPlan(
            intent=intent,
            sku_ids=sku_ids,
            warehouse_ids=warehouse_ids,
            category_id=category_id,
            risk_event_ids=risk_event_ids,
            assumptions=dict(request.assumptions),
            planner_notes=notes,
        )

    def execute(self, plan: SemanticQueryPlan) -> dict[str, Any]:
        """执行白名单语义计划。"""
        if plan.intent == SemanticIntent.SKU_SUPPLY_CONTEXT:
            return self._sku_supply_context(plan)
        if plan.intent == SemanticIntent.WAREHOUSE_INVENTORY_CONTEXT:
            return self._warehouse_inventory_context(plan)
        if plan.intent == SemanticIntent.RISK_ACTION_CONTEXT:
            return self._risk_action_context(plan)
        raise ValueError(f"Unsupported semantic intent: {plan.intent}")

    def _sku_supply_context(self, plan: SemanticQueryPlan) -> dict[str, Any]:
        sku_ids = plan.sku_ids or [sku.sku_id for sku in self._ontology.skus()]
        warehouse_scope = plan.warehouse_ids or None
        sku_set = set(sku_ids)
        skus = [sku for sku in self._ontology.skus() if sku.sku_id in sku_set]
        positions = self._filter_by_sku(self._ontology.inventory_positions(warehouse_scope), sku_set)
        batches = self._filter_by_sku(self._ontology.batch_lots(sku_ids, warehouse_scope), sku_set)
        prices = self._filter_by_sku(self._ontology.purchase_prices(sku_ids), sku_set)
        amounts = self._filter_by_sku(self._ontology.inventory_amounts(warehouse_scope), sku_set)
        forecasts = self._filter_by_sku(self._ontology.demand_forecasts(sku_ids, warehouse_scope), sku_set)
        orders = self._filter_by_sku(self._ontology.purchase_orders(sku_ids, warehouse_scope), sku_set)
        sales = self._filter_by_sku(self._ontology.sales_signals(sku_ids, warehouse_scope), sku_set)
        return {
            "intent": plan.intent.value,
            "skus": [self._sku_payload(sku) for sku in skus],
            "inventory_positions": [self._inventory_payload(item) for item in positions],
            "batch_lots": [self._batch_payload(item) for item in batches],
            "purchase_prices": [self._price_payload(item) for item in prices],
            "inventory_amounts": [self._amount_payload(item) for item in amounts],
            "demand_forecasts": [self._forecast_payload(item) for item in forecasts],
            "purchase_orders": [self._purchase_order_payload(item) for item in orders],
            "sales_signals": [self._sales_signal_payload(item) for item in sales],
            "summary": {
                "sku_count": len(skus),
                "inventory_position_count": len(positions),
                "batch_count": len(batches),
                "total_inventory_qty": sum(item.qty for item in positions),
                "total_inventory_amount": sum(item.amount for item in amounts),
            },
        }

    def _warehouse_inventory_context(self, plan: SemanticQueryPlan) -> dict[str, Any]:
        warehouse_scope = plan.warehouse_ids or None
        warehouse_set = set(plan.warehouse_ids)
        warehouses = self._ontology.warehouses()
        if warehouse_set:
            warehouses = [item for item in warehouses if item.warehouse_id in warehouse_set]
        positions = self._ontology.inventory_positions(warehouse_scope)
        amounts = self._ontology.inventory_amounts(warehouse_scope)
        batches = self._ontology.batch_lots(warehouse_ids=warehouse_scope)
        occupancies = self._ontology.capital_occupancies(warehouse_scope)
        return {
            "intent": plan.intent.value,
            "warehouses": [self._warehouse_payload(item) for item in warehouses],
            "inventory_positions": [self._inventory_payload(item) for item in positions],
            "batch_lots": [self._batch_payload(item) for item in batches],
            "inventory_amounts": [self._amount_payload(item) for item in amounts],
            "capital_occupancies": [self._capital_payload(item) for item in occupancies],
            "summary": {
                "warehouse_count": len(warehouses),
                "inventory_position_count": len(positions),
                "batch_count": len(batches),
                "total_inventory_qty": sum(item.qty for item in positions),
                "total_inventory_amount": sum(item.amount for item in amounts),
                "total_capital_occupied": sum(item.amount for item in occupancies),
            },
        }

    def _risk_action_context(self, plan: SemanticQueryPlan) -> dict[str, Any]:
        sku_id = self._first_or_none(plan.sku_ids)
        risk_context = self._context_pack(plan).get("graph_context", {}).get("risk_action_path")
        propagation = self._risk_propagation_payload(sku_id) if sku_id else []
        return {
            "intent": plan.intent.value,
            "risk_event_ids": plan.risk_event_ids,
            "sku_id": sku_id,
            "risk_action_path": risk_context,
            "risk_propagation": propagation,
            "summary": {
                "risk_event_count": len(plan.risk_event_ids) or (1 if risk_context else 0),
                "action_count": len((risk_context or {}).get("action_recommendations", [])),
                "propagated_risk_count": len(propagation),
            },
        }

    def _context_pack(self, plan: SemanticQueryPlan) -> dict[str, Any]:
        try:
            return self._ontology.build_nebula_context_pack(
                category_id=plan.category_id,
                sku_id=self._first_or_none(plan.sku_ids),
                risk_event_id=self._first_or_none(plan.risk_event_ids),
                scenario_type=plan.intent.value,
                assumptions=plan.assumptions,
            )
        except RuntimeError as exc:
            return {
                "snapshot_id": self._ontology.latest_snapshot_id(),
                "context_pack_version": "nebula-p0",
                "enabled": False,
                "graph_backend": "nebula",
                "scenario_type": plan.intent.value,
                "category_id": plan.category_id,
                "sku_ids": plan.sku_ids,
                "risk_event_ids": plan.risk_event_ids,
                "action_ids": [],
                "assumptions": plan.assumptions,
                "error": str(exc)[:300],
                "hard_constraints": {
                    "read_only_graph": True,
                    "fixed_query_templates": True,
                    "agent_must_not_execute_ngql": True,
                },
                "graph_context": {
                    "category_sku_graph": None,
                    "sku_supply_signals": None,
                    "risk_action_path": None,
                },
            }

    def _risk_propagation_payload(self, sku_id: str) -> list[dict[str, Any]]:
        sku = self._ontology.get_sku(sku_id)
        positions = self._ontology.inventory_positions()
        return [
            {
                "risk_type": "inventory_pressure",
                "risk_level": "medium" if position.qty > (sku.reorder_point if sku else 0) else "low",
                "sku_id": position.sku_id,
                "warehouse_id": position.warehouse_id,
                "evidence": {
                    "quantity": position.qty,
                    "reorder_point": sku.reorder_point if sku else 0.0,
                },
            }
            for position in positions
            if position.sku_id == sku_id
        ]

    def _resolve_intent(
        self,
        requested_intent: str | None,
        user_query: str,
        has_sku: bool,
        has_warehouse: bool,
        has_risk: bool,
    ) -> SemanticIntent:
        if requested_intent:
            try:
                return SemanticIntent(requested_intent)
            except ValueError as exc:
                allowed = ", ".join(item.value for item in SemanticIntent)
                raise ValueError(f"Unsupported semantic intent: {requested_intent}. Allowed: {allowed}") from exc

        lowered = user_query.lower()
        if has_risk or any(keyword in lowered for keyword in ["risk", "风险", "action", "动作", "建议"]):
            return SemanticIntent.RISK_ACTION_CONTEXT
        if has_warehouse or any(keyword in lowered for keyword in ["warehouse", "仓", "库存金额", "资金占用"]):
            return SemanticIntent.WAREHOUSE_INVENTORY_CONTEXT
        if has_sku or any(keyword in lowered for keyword in ["sku", "预测", "采购", "批次", "供应"]):
            return SemanticIntent.SKU_SUPPLY_CONTEXT
        return SemanticIntent.WAREHOUSE_INVENTORY_CONTEXT

    def _plan_payload(self, plan: SemanticQueryPlan) -> dict[str, Any]:
        return {
            "intent": plan.intent.value,
            "sku_ids": plan.sku_ids,
            "warehouse_ids": plan.warehouse_ids,
            "category_id": plan.category_id,
            "risk_event_ids": plan.risk_event_ids,
            "assumptions": plan.assumptions,
            "planner_notes": plan.planner_notes,
            "allowed_execution_surface": [
                "OntologyService",
                "GraphRepository",
                "NebulaGraphQueryRepository.fixed_templates",
            ],
        }

    @staticmethod
    def _hard_constraints() -> dict[str, bool]:
        return {
            "read_only": True,
            "agent_must_not_execute_ngql": True,
            "semantic_plan_whitelist_only": True,
            "no_freeform_query_text_execution": True,
        }

    @staticmethod
    def _merge_ids(explicit_ids: list[str], detected_ids: list[str]) -> list[str]:
        values: list[str] = []
        seen: set[str] = set()
        for item in [*explicit_ids, *detected_ids]:
            normalized = item.upper()
            if normalized in seen:
                continue
            seen.add(normalized)
            values.append(normalized)
        return values

    @staticmethod
    def _first_or_none(values: list[str]) -> str | None:
        return values[0] if values else None

    @staticmethod
    def _filter_by_sku(items: list[Any], sku_ids: set[str]) -> list[Any]:
        return [item for item in items if getattr(item, "sku_id", "") in sku_ids]

    @staticmethod
    def _sku_payload(item: Any) -> dict[str, Any]:
        return {
            "sku_id": item.sku_id,
            "name": item.name,
            "category_id": item.category_id,
            "unit_cost": item.unit_cost,
            "safety_stock": item.safety_stock,
            "reorder_point": item.reorder_point,
            "shelf_life_days": item.shelf_life_days,
        }

    @staticmethod
    def _warehouse_payload(item: Any) -> dict[str, Any]:
        return {"warehouse_id": item.warehouse_id, "name": item.name, "region": item.region}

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
    def _price_payload(item: Any) -> dict[str, Any]:
        return {
            "price_id": item.price_id,
            "sku_id": item.sku_id,
            "supplier_id": item.supplier_id,
            "unit_price": item.unit_price,
            "currency": item.currency,
            "effective_from": item.effective_from.isoformat(),
            "effective_to": item.effective_to.isoformat() if item.effective_to else None,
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
    def _sales_signal_payload(item: Any) -> dict[str, Any]:
        return {
            "signal_id": item.signal_id,
            "sku_id": item.sku_id,
            "store_id": item.store_id,
            "warehouse_id": item.warehouse_id,
            "date": item.date.isoformat(),
            "sales_qty": item.sales_qty,
            "sales_amount": item.sales_amount,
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
