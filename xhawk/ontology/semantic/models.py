"""本体语义模型定义，主要用于自然语言语义映射和 nGQL 生成。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any


class SemanticIntent(StrEnum):
    """库存通允许执行的语义查询意图白名单。"""
    CATEGORY_INVENTORY_DRILLDOWN = "category_inventory_drilldown"
    SKU_SUPPLY_CONTEXT = "sku_supply_context"
    WAREHOUSE_INVENTORY_CONTEXT = "warehouse_inventory_context"
    RISK_ACTION_CONTEXT = "risk_action_context"


@dataclass(frozen=True)
class BusinessEntity:
    """自然语言术语命中的本体业务实体。"""
    entity_type: str
    business_id: str
    canonical_name: str
    matched_term: str
    confidence: float = 1.0


@dataclass(frozen=True)
class BusinessMetric:
    """自然语言术语命中的业务指标。"""
    metric_id: str
    canonical_name: str
    matched_term: str
    unit: str | None = None
    confidence: float = 1.0


@dataclass(frozen=True)
class SemanticQueryRequest:
    """Agent 传入的受控语义查询请求，不接受 SQL/nGQL。"""
    user_query: str
    intent: str | None = None
    sku_ids: list[str] = field(default_factory=list)
    warehouse_ids: list[str] = field(default_factory=list)
    category_id: str | None = None
    risk_event_ids: list[str] = field(default_factory=list)
    assumptions: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class SemanticQueryPlan:
    """自然语言收敛后的白名单语义计划。
    后续只能由后端 QueryBuilder 消费该计划生成 nGQL，Agent 不能传入查询语句。
    """

    intent: SemanticIntent
    entities: list[BusinessEntity]
    metrics: list[BusinessMetric]
    sku_ids: list[str]
    warehouse_ids: list[str]
    category_id: str | None
    risk_event_ids: list[str]
    assumptions: dict[str, Any]
    planner_notes: list[str]

    def metric_ids(self) -> list[str]:
        return [metric.metric_id for metric in self.metrics]


@dataclass(frozen=True)
class TermDictionaryEntry:
    """术语词典中的白名单实体定义。"""
    kind: str
    identifier: str
    canonical_name: str
    aliases: list[str]
    entity_type: str | None = None
    unit: str | None = None
