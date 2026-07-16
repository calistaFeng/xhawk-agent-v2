"""执行追踪 API 与内部事件模型。"""
from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field


class TraceRunStatus(StrEnum):
    """一次运行的归并状态。"""

    RUNNING = "RUNNING"
    COMPLETED = "COMPLETED"
    PARTIAL = "PARTIAL"
    FAILED = "FAILED"
    TRACE_INCOMPLETE = "TRACE_INCOMPLETE"


class TraceEventStatus(StrEnum):
    """单个阶段事件状态。"""

    STARTED = "started"
    SUCCESS = "success"
    WARNING = "warning"
    ERROR = "error"
    SKIPPED = "skipped"


class TraceEventSource(StrEnum):
    """事件来源系统。"""

    DIFY = "dify"
    FASTAPI = "fastapi"
    AGENT = "agent"
    TOOL = "tool"
    NEBULA = "nebula"
    SYSTEM = "system"


class TraceStage(StrEnum):
    """追踪台使用的稳定业务阶段。"""

    REQUEST = "request"
    INTENT = "intent"
    PLAN = "plan"
    VALIDATE = "validate"
    AGENT = "agent"
    SEMANTIC = "semantic"
    GRAPH_QUERY = "graph_query"
    TOOL = "tool"
    RULE = "rule"
    METHOD = "method"
    AGGREGATE = "aggregate"
    ANSWER = "answer"


class TraceRunCreate(BaseModel):
    """创建或幂等获取一次运行。"""

    trace_id: str = Field(..., min_length=8, max_length=128)
    dify_workflow_run_id: str | None = Field(None, max_length=128)
    tenant_id: str = Field(default="T001", min_length=1, max_length=64)
    user_query: str = Field(default="", max_length=10000)
    started_at: datetime | None = None
    attributes: dict[str, Any] = Field(default_factory=dict)


class TraceEventCreate(BaseModel):
    """来源侧提交的结构化阶段事件。"""

    client_event_id: str = Field(..., min_length=1, max_length=160)
    parent_event_id: str | None = Field(None, max_length=128)
    source: TraceEventSource
    stage: TraceStage
    event_type: str = Field(..., min_length=1, max_length=96)
    name: str = Field(..., min_length=1, max_length=256)
    status: TraceEventStatus
    input: dict[str, Any] = Field(default_factory=dict)
    output: dict[str, Any] = Field(default_factory=dict)
    evidence_refs: list[Any] = Field(default_factory=list)
    error: dict[str, Any] | None = None
    occurred_at: datetime | None = None
    duration_ms: int | None = Field(None, ge=0)
    attributes: dict[str, Any] = Field(default_factory=dict)


class TraceEventBatchCreate(BaseModel):
    """小批量事件写入请求。"""

    events: list[TraceEventCreate] = Field(..., min_length=1, max_length=100)


class TraceCompleteRequest(BaseModel):
    """完成运行并提交最终摘要。"""

    status: TraceRunStatus | None = None
    intent: str | None = Field(None, max_length=128)
    summary: dict[str, Any] = Field(default_factory=dict)
    completed_at: datetime | None = None


class WorkflowTraceCompleteRequest(BaseModel):
    """Dify 在 Answer 前批量提交的编排里程碑。"""

    trace_id: str = Field(..., min_length=8, max_length=128)
    dify_workflow_run_id: str | None = Field(None, max_length=128)
    tenant_id: str = Field(default="T001", min_length=1, max_length=64)
    user_query: str = Field(default="", max_length=10000)
    planning_output: Any = ""
    planning_validation: Any = ""
    inventory_output: Any = ""
    forecast_output: Any = ""
    procurement_output: Any = ""
    replenishment_output: Any = ""
    batch_output: Any = ""
    simulation_output: Any = ""
    aggregation_output: Any = ""
    aggregation_validation: Any = ""
    scheduler_status: str = Field(default="", max_length=64)
    scheduler_waves: Any = ""
    agent_task_results: Any = ""
    blocked_tasks: Any = ""
    scheduler_errors: Any = ""


class WorkflowTraceCompleteResponse(BaseModel):
    """Dify Final Answer 可直接使用的追踪摘要。"""

    trace_id: str
    status: TraceRunStatus
    trace_url: str
    summary_markdown: str
    event_count: int


class TraceEventResponse(TraceEventCreate):
    """追踪台读取的已持久化事件。"""

    event_id: str
    trace_id: str
    sequence: int
    occurred_at: datetime
    is_truncated: bool = False


class TraceRunResponse(BaseModel):
    """运行列表和详情共用的摘要。"""

    trace_id: str
    dify_workflow_run_id: str | None = None
    tenant_id: str
    user_query: str
    status: TraceRunStatus
    intent: str | None = None
    summary: dict[str, Any] = Field(default_factory=dict)
    started_at: datetime
    completed_at: datetime | None = None
    duration_ms: int | None = None
    event_count: int = 0
    has_truncated_payload: bool = False
    attributes: dict[str, Any] = Field(default_factory=dict)


class TraceRunDetailResponse(BaseModel):
    """单次运行及其有序事件。"""

    run: TraceRunResponse
    events: list[TraceEventResponse]


class TraceRunListResponse(BaseModel):
    """运行列表分页结果。"""

    items: list[TraceRunResponse]
    total: int
    limit: int
    offset: int
