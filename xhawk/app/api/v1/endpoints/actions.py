from __future__ import annotations

from time import perf_counter

from fastapi import APIRouter

from ....core.tracing import trace_recorder
from ....repository import GraphRepository
from ....schemas import SubmitActionRequest, SubmitActionResponse
from ....schemas.tracing import TraceEventSource, TraceEventStatus, TraceStage


def create_router(repository: GraphRepository) -> APIRouter:
    """创建动作提交路由，当前 MVP 直接通过 repository 写入回执。"""
    router = APIRouter()

    @router.post("/api/v1/actions/submit", response_model=SubmitActionResponse)
    def submit_actions(payload: SubmitActionRequest) -> SubmitActionResponse:
        """提交动作建议到动作中心。

        当前 MVP 支持两种输入：只提交 action_ids，或提交完整 actions payload。
        """
        started_at = perf_counter()
        try:
            # 如果调用方传完整动作载荷，则优先使用；否则由 action_ids 构造最小动作对象。
            action_payloads = payload.actions or [{"action_id": action_id} for action_id in payload.action_ids]
            receipts = repository.write_action_receipts(action_payloads)
            result = SubmitActionResponse(
                submitted_count=len(receipts),
                action_receipts=receipts,
                next_step="WAIT_FOR_ACTION_CENTER_RECEIPT",
            )
            trace_recorder.record(
                source=TraceEventSource.TOOL,
                stage=TraceStage.TOOL,
                event_type="TOOL_COMPLETED",
                name="submit_actions",
                input=payload.model_dump(mode="json"),
                output=result.model_dump(mode="json"),
                duration_ms=int((perf_counter() - started_at) * 1000),
            )
            return result
        except Exception as exc:
            trace_recorder.record(
                source=TraceEventSource.TOOL,
                stage=TraceStage.TOOL,
                event_type="TOOL_FAILED",
                name="submit_actions",
                status=TraceEventStatus.ERROR,
                input=payload.model_dump(mode="json"),
                error={"type": type(exc).__name__, "message": str(exc)},
                duration_ms=int((perf_counter() - started_at) * 1000),
            )
            raise

    return router
