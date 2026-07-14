
"""API 层 Pydantic schema，语义查询服务外部契约
这是 HTTP 契约 schema，不是 ontology semantic domain model。"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

SemanticIntentName = Literal[
    "category_inventory_drilldown",
    "sku_supply_context",
    "warehouse_inventory_context",
    "risk_action_context",
]

class SemanticQueryRequest(BaseModel):
    """语义层动态查询请求。语义查询 schema
    该请求只表达业务意图和业务范围，不接受 SQL/nGQL。
    """
    user_query: str = Field(..., min_length=1, description="用户自然语言问题或 Agent 任务描述。")
    intent: SemanticIntentName | None = Field(None, description="可选白名单语义意图；为空时由语义层推断。")
    sku_ids: list[str] = Field(default_factory=list, description="SKU 范围。")
    warehouse_ids: list[str] = Field(default_factory=list, description="仓库范围。")
    category_id: str | None = Field(None, description="品类 ID。")
    risk_event_ids: list[str] = Field(default_factory=list, description="风险事件 ID 范围。")
    assumptions: dict[str, Any] = Field(default_factory=dict, description="计划参数，如 horizon_days。")


class SemanticQueryResponse(BaseModel):
    """语义层动态查询响应。"""
    snapshot_id: str
    semantic_plan: dict[str, Any]
    result: dict[str, Any]
    context_pack: dict[str, Any]
    hard_constraints: dict[str, bool]
