from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field, field_validator


class SubmitActionRequest(BaseModel):
    """动作提交请求，支持只传 action_id 或传完整动作载荷。"""

    action_ids: list[str] = Field(default_factory=list)
    actions: list[dict[str, Any]] = Field(default_factory=list)
    approver: str | None = None
    note: str | None = None

    @field_validator("action_ids", "actions", mode="before")
    @classmethod
    def _none_submit_lists_to_empty_list(cls, value: Any) -> Any:
        return [] if value is None else value


class SubmitActionResponse(BaseModel):
    """动作中心提交回执。"""

    submitted_count: int
    action_receipts: list[dict[str, Any]]
    next_step: str
