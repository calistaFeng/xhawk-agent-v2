from __future__ import annotations

from typing import TYPE_CHECKING, Any

from fastapi import APIRouter, Query

from ....schemas import SemanticQueryRequest as SemanticQueryPayload
from ....schemas import SemanticQueryResponse
from ....services import SemanticQueryRequest as SemanticServiceQueryRequest

if TYPE_CHECKING:
    from ....services import GraphRelationService, OntologyService, SemanticQueryService


def create_router(
    graph_service: GraphRelationService,
    ontology_service: OntologyService,
    semantic_query_service: SemanticQueryService | None = None,
) -> APIRouter:
    """创建图谱查询 API 路由。图谱/数据查询接口
    该路由面向库存诊断 agent，负责把图谱服务层对象转换为稳定 JSON。
    对外保留 quantity、amount、unit_price 等业务友好字段，内部仍使用 repository 标准模型。
    """
    router = APIRouter(prefix="/api/v1/graph", tags=["graph"])

    @router.post("/semantic/query", response_model=SemanticQueryResponse)
    def run_semantic_query(payload: SemanticQueryPayload) -> dict[str, Any]:
        """执行受控语义查询计划。
        Agent 只能提交自然语言和业务范围；语义层只执行白名单计划，不接收自由 nGQL。
        """
        if semantic_query_service is None:
            raise RuntimeError("SemanticQueryService is not configured.")
        return semantic_query_service.run(
            SemanticServiceQueryRequest(
                user_query=payload.user_query,
                intent=payload.intent,
                sku_ids=payload.sku_ids,
                warehouse_ids=payload.warehouse_ids,
                category_id=payload.category_id,
                risk_event_ids=payload.risk_event_ids,
                assumptions=payload.assumptions,
            )
        )

    @router.get("/transfer-opportunities")
    def get_transfer_opportunities(
        sku_id: str | None = Query(None, description="SKU ID 过滤"),
    ) -> dict[str, Any]:
        """查询跨仓调拨机会，可按 SKU 过滤。"""
        opportunities = graph_service.find_transfer_opportunities(sku_id)
        return {
            "snapshot_id": ontology_service.latest_snapshot_id(),
            "transfer_opportunities": [
                {
                    "source_warehouse": {
                        "warehouse_id": o.source_warehouse_id,
                        "name": o.source_warehouse_name,
                    },
                    "target_warehouse": {
                        "warehouse_id": o.target_warehouse_id,
                        "name": o.target_warehouse_name,
                    },
                    "sku": {
                        "sku_id": o.sku_id,
                        "name": o.sku_name,
                    },
                    "available_qty": o.available_qty,
                    "shortage_qty": o.shortage_qty,
                    "suggested_qty": o.suggested_qty,
                    "unit_cost": o.unit_cost,
                    "transfer_net_benefit": o.transfer_net_benefit,
                }
                for o in opportunities
            ],
            "total_opportunities": len(opportunities),
        }

    @router.get("/warehouse-summary")
    def get_warehouse_summary(
        warehouse_id: str | None = Query(None, description="仓库 ID 过滤"),
    ) -> dict[str, Any]:
        """查询仓库库存摘要，可按仓库过滤。"""
        summaries = graph_service.get_warehouse_inventory_summary(warehouse_id)
        return {
            "snapshot_id": ontology_service.latest_snapshot_id(),
            "warehouse_summaries": [
                {
                    "warehouse_id": s.warehouse_id,
                    "warehouse_name": s.warehouse_name,
                    "region": s.region,
                    "total_inventory_amount": s.total_inventory_amount,
                    "total_qty": s.total_qty,
                    "overstock_count": s.overstock_count,
                    "shortage_count": s.shortage_count,
                }
                for s in summaries
            ],
        }

    @router.get("/supply-chain-path/{sku_id}")
    def get_supply_chain_path(sku_id: str) -> dict[str, Any]:
        """查询指定 SKU 的采购、库存、销售和品类路径。"""
        path = graph_service.get_supply_chain_path(sku_id)
        return {
            "snapshot_id": ontology_service.latest_snapshot_id(),
            "sku_id": sku_id,
            "supply_chain_path": path,
        }

    @router.get("/risk-propagation/{sku_id}")
    def get_risk_propagation(sku_id: str) -> dict[str, Any]:
        """查询指定 SKU 的库存风险传播影响。"""
        risks = graph_service.analyze_inventory_risk_propagation(sku_id)
        return {
            "snapshot_id": ontology_service.latest_snapshot_id(),
            "sku_id": sku_id,
            "risk_propagation": risks,
            "high_risk_count": sum(1 for r in risks if r.get("risk_level") == "high"),
            "medium_risk_count": sum(1 for r in risks if r.get("risk_level") == "medium"),
        }

    @router.get("/cross-region-balance")
    def get_cross_region_balance(
        region_a: str = Query(..., description="区域 A"),
        region_b: str = Query(..., description="区域 B"),
    ) -> dict[str, Any]:
        """查询两个区域之间的库存平衡情况。"""
        balance = graph_service.get_cross_region_balance(region_a, region_b)
        return {
            "snapshot_id": ontology_service.latest_snapshot_id(),
            **balance,
        }

    @router.get("/nebula/category/{category_id}/skus")
    def get_nebula_category_skus(category_id: str) -> dict[str, Any]:
        """从 OntologyService Context Pack 查询品类到 SKU 的一跳关系。"""
        context_pack = ontology_service.build_nebula_context_pack(
            category_id=category_id,
            scenario_type="category_sku_lookup",
        )
        graph = context_pack["graph_context"]["category_sku_graph"] or {}
        return {
            "snapshot_id": context_pack["snapshot_id"],
            "enabled": context_pack["enabled"],
            "category": graph.get("category"),
            "skus": graph.get("skus", []),
            "sku_count": graph.get("sku_count", 0),
            "context_pack": context_pack,
        }

    @router.get("/nebula/sku/{sku_id}/signals")
    def get_nebula_sku_supply_signals(sku_id: str) -> dict[str, Any]:
        """从 OntologyService Context Pack 查询 SKU 关联的预测、采购和调拨在途信号。"""
        context_pack = ontology_service.build_nebula_context_pack(
            sku_id=sku_id,
            scenario_type="sku_supply_signal_lookup",
        )
        signals = context_pack["graph_context"]["sku_supply_signals"] or {}
        return {
            "snapshot_id": context_pack["snapshot_id"],
            "enabled": context_pack["enabled"],
            "sku": signals.get("sku"),
            "demand_forecasts": signals.get("demand_forecasts", []),
            "purchase_orders": signals.get("purchase_orders", []),
            "transfer_in_transits": signals.get("transfer_in_transits", []),
            "context_pack": context_pack,
        }

    @router.get("/nebula/risk/{risk_event_id}/actions")
    def get_nebula_risk_actions(risk_event_id: str) -> dict[str, Any]:
        """从 OntologyService Context Pack 查询风险事件触发的动作建议。"""
        context_pack = ontology_service.build_nebula_context_pack(
            risk_event_id=risk_event_id,
            scenario_type="risk_action_lookup",
        )
        path = context_pack["graph_context"]["risk_action_path"] or {}
        return {
            "snapshot_id": context_pack["snapshot_id"],
            "enabled": context_pack["enabled"],
            "risk_event": path.get("risk_event"),
            "action_recommendations": path.get("action_recommendations", []),
            "action_count": path.get("action_count", 0),
            "context_pack": context_pack,
        }

    @router.get("/ontology/warehouses")
    def get_warehouses() -> dict[str, Any]:
        """查询本体中的仓库目录。"""
        warehouses = ontology_service.warehouses()
        return {
            "snapshot_id": ontology_service.latest_snapshot_id(),
            "warehouses": [
                {
                    "warehouse_id": w.warehouse_id,
                    "name": w.name,
                    "region": w.region,
                }
                for w in warehouses
            ],
        }

    @router.get("/ontology/skus")
    def get_skus(
        category_id: str | None = Query(None, description="品类 ID 过滤"),
    ) -> dict[str, Any]:
        """查询本体中的 SKU 目录，可按品类过滤。"""
        skus = ontology_service.skus()
        if category_id:
            skus = ontology_service.get_category_skus(category_id)
        return {
            "snapshot_id": ontology_service.latest_snapshot_id(),
            "skus": [
                {
                    "sku_id": s.sku_id,
                    "name": s.name,
                    "category_id": s.category_id,
                    "unit_price": s.unit_cost,
                    "safety_stock": s.safety_stock,
                    "reorder_point": s.reorder_point,
                    "shelf_life_days": s.shelf_life_days,
                }
                for s in skus
            ],
        }

    @router.get("/ontology/categories")
    def get_categories() -> dict[str, Any]:
        """查询本体中的品类目录。"""
        categories = ontology_service.categories()
        return {
            "snapshot_id": ontology_service.latest_snapshot_id(),
            "categories": [
                {
                    "category_id": c.category_id,
                    "name": c.name,
                    "role": c.role,
                    "role_coeff": c.role_coeff,
                    "target_turnover_days": c.target_turnover_days,
                    "max_inventory_multiplier": c.max_inventory_multiplier,
                    "sku_count": len(ontology_service.get_category_skus(c.category_id)),
                }
                for c in categories
            ],
        }

    @router.get("/data/purchase-orders")
    def get_purchase_orders(
        sku_id: str | None = Query(None, description="SKU ID 过滤"),
        warehouse_id: str | None = Query(None, description="仓库 ID 过滤"),
    ) -> dict[str, Any]:
        """查询 ERP 采购订单数据。"""
        orders = ontology_service.purchase_orders(
            sku_ids=[sku_id] if sku_id else None,
            warehouse_ids=[warehouse_id] if warehouse_id else None,
        )
        return {
            "snapshot_id": ontology_service.latest_snapshot_id(),
            "purchase_orders": [
                {
                    "po_id": o.po_id,
                    "sku_id": o.sku_id,
                    "warehouse_id": o.warehouse_id,
                    "quantity": o.quantity,
                    "unit_price": o.unit_price,
                    "status": o.status,
                    "delivery_date": o.expected_delivery_date.isoformat() if o.expected_delivery_date else None,
                    "created_at": o.created_at.isoformat() if o.created_at else None,
                }
                for o in orders
            ],
        }

    @router.get("/data/inventory-positions")
    def get_inventory_positions(
        warehouse_id: str | None = Query(None, description="仓库 ID 过滤"),
    ) -> dict[str, Any]:
        """查询当前在手库存位置。"""
        positions = ontology_service.inventory_positions(
            warehouse_ids=[warehouse_id] if warehouse_id else None,
        )
        return {
            "snapshot_id": ontology_service.latest_snapshot_id(),
            "inventory_positions": [
                {
                    "sku_id": item.sku_id,
                    "warehouse_id": item.warehouse_id,
                    "quantity": item.qty,
                    "daily_sales_qty": item.daily_sales_qty,
                    "in_transit_po_qty": item.in_transit_po_qty,
                }
                for item in positions
            ],
        }

    @router.get("/data/batch-lots")
    def get_batch_lots(
        sku_id: str | None = Query(None, description="SKU ID 过滤"),
        warehouse_id: str | None = Query(None, description="仓库 ID 过滤"),
    ) -> dict[str, Any]:
        """查询批次库存数据。"""
        lots = ontology_service.batch_lots(
            sku_ids=[sku_id] if sku_id else None,
            warehouse_ids=[warehouse_id] if warehouse_id else None,
        )
        return {
            "snapshot_id": ontology_service.latest_snapshot_id(),
            "batch_lots": [
                {
                    "batch_id": lot.batch_id,
                    "sku_id": lot.sku_id,
                    "warehouse_id": lot.warehouse_id,
                    "quantity": lot.qty,
                    "remaining_days": lot.remaining_days,
                    "fefo_rank": lot.fefo_rank,
                }
                for lot in lots
            ],
        }

    @router.get("/data/purchase-prices")
    def get_purchase_prices(
        sku_id: str | None = Query(None, description="SKU ID 过滤"),
    ) -> dict[str, Any]:
        """查询 SKU 成本/采购价格数据。"""
        prices = ontology_service.purchase_prices(sku_ids=[sku_id] if sku_id else None)
        return {
            "snapshot_id": ontology_service.latest_snapshot_id(),
            "purchase_prices": [
                {
                    "price_id": price.price_id,
                    "sku_id": price.sku_id,
                    "supplier_id": price.supplier_id,
                    "unit_price": price.unit_price,
                    "currency": price.currency,
                    "effective_from": price.effective_from.isoformat(),
                    "effective_to": price.effective_to.isoformat() if price.effective_to else None,
                }
                for price in prices
            ],
        }

    @router.get("/data/inventory-amounts")
    def get_inventory_amounts(
        warehouse_id: str | None = Query(None, description="仓库 ID 过滤"),
    ) -> dict[str, Any]:
        """查询库存金额数据。"""
        amounts = ontology_service.inventory_amounts(
            warehouse_ids=[warehouse_id] if warehouse_id else None,
        )
        return {
            "snapshot_id": ontology_service.latest_snapshot_id(),
            "inventory_amounts": [
                {
                    "amount_id": amount.amount_id,
                    "sku_id": amount.sku_id,
                    "warehouse_id": amount.warehouse_id,
                    "amount": amount.amount,
                    "currency": amount.currency,
                    "snapshot_date": amount.snapshot_date.isoformat(),
                }
                for amount in amounts
            ],
        }

    @router.get("/data/warehouse-inventories")
    def get_warehouse_inventories(
        warehouse_id: str | None = Query(None, description="仓库 ID 过滤"),
    ) -> dict[str, Any]:
        """查询 WMS 仓库库存明细。"""
        inventories = ontology_service.warehouse_inventories(
            warehouse_ids=[warehouse_id] if warehouse_id else None,
        )
        return {
            "snapshot_id": ontology_service.latest_snapshot_id(),
            "warehouse_inventories": [
                {
                    "inventory_id": item.inventory_id,
                    "warehouse_id": item.warehouse_id,
                    "sku_id": item.sku_id,
                    "quantity": item.qty,
                    "unit_cost": item.unit_cost,
                    "total_value": item.total_value,
                    "last_updated": item.last_updated.isoformat(),
                }
                for item in inventories
            ],
        }

    @router.get("/data/demand-forecasts")
    def get_demand_forecasts(
        sku_id: str | None = Query(None, description="SKU ID 过滤"),
        warehouse_id: str | None = Query(None, description="仓库 ID 过滤"),
    ) -> dict[str, Any]:
        """查询计划/BI 需求预测数据。"""
        forecasts = ontology_service.demand_forecasts(
            sku_ids=[sku_id] if sku_id else None,
            warehouse_ids=[warehouse_id] if warehouse_id else None,
        )
        return {
            "snapshot_id": ontology_service.latest_snapshot_id(),
            "demand_forecasts": [
                {
                    "forecast_id": f.forecast_id,
                    "sku_id": f.sku_id,
                    "warehouse_id": f.warehouse_id,
                    "forecast_date": f.forecast_date.isoformat() if f.forecast_date else None,
                    "period_days": f.horizon_days,
                    "forecast_qty": f.forecast_qty,
                    "confidence": f.confidence_level,
                    "method": f.method,
                }
                for f in forecasts
            ],
        }

    @router.get("/data/sales-signals")
    def get_sales_signals(
        sku_id: str | None = Query(None, description="SKU ID 过滤"),
        warehouse_id: str | None = Query(None, description="仓库 ID 过滤"),
    ) -> dict[str, Any]:
        """查询 POS/订单系统动销信号。"""
        signals = ontology_service.sales_signals(
            sku_ids=[sku_id] if sku_id else None,
            warehouse_ids=[warehouse_id] if warehouse_id else None,
        )
        return {
            "snapshot_id": ontology_service.latest_snapshot_id(),
            "sales_signals": [
                {
                    "signal_id": s.signal_id,
                    "sku_id": s.sku_id,
                    "store_id": s.store_id,
                    "warehouse_id": s.warehouse_id,
                    "date": s.date.isoformat() if s.date else None,
                    "quantity": s.sales_qty,
                    "amount": s.sales_amount,
                    "avg_price": s.avg_price,
                }
                for s in signals
            ],
        }

    @router.get("/data/inventory-budgets")
    def get_inventory_budgets() -> dict[str, Any]:
        """查询财务库存预算数据。"""
        budgets = ontology_service.inventory_budgets()
        return {
            "snapshot_id": ontology_service.latest_snapshot_id(),
            "inventory_budgets": [
                {
                    "budget_id": b.budget_id,
                    "category_id": b.category_id,
                    "warehouse_id": b.warehouse_id,
                    "budget_amount": b.budget_amount,
                    "currency": b.budget_currency,
                    "used_amount": b.actual_amount,
                    "remaining_amount": b.budget_amount - (b.actual_amount or 0),
                    "period_start": b.period_start.isoformat(),
                    "period_end": b.period_end.isoformat(),
                }
                for b in budgets
            ],
        }

    @router.get("/data/capital-occupancies")
    def get_capital_occupancies(
        warehouse_id: str | None = Query(None, description="仓库 ID 过滤"),
    ) -> dict[str, Any]:
        """查询财务资金占用数据。"""
        occupancies = ontology_service.capital_occupancies(
            warehouse_ids=[warehouse_id] if warehouse_id else None,
        )
        return {
            "snapshot_id": ontology_service.latest_snapshot_id(),
            "capital_occupancies": [
                {
                    "occupancy_id": o.occupancy_id,
                    "warehouse_id": o.warehouse_id,
                    "category_id": o.category_id,
                    "amount": o.amount,
                    "currency": o.currency,
                    "interest_rate": o.rate,
                    "calculation_date": o.calculation_date.isoformat(),
                }
                for o in occupancies
            ],
        }

    return router
