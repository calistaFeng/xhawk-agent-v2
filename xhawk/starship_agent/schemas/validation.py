from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

SkillName = Literal[
    "intent_recognition",
    "goal_decomposition",
    "conflict_resolution",
    "strategy_ranking",
]


class ValidateSkillOutputRequest(BaseModel):
    """Dify Tool Node 提交的星航者 Skill 输出校验请求。"""

    trace_id: str | None = None
    skill_name: SkillName
    output: dict[str, Any] = Field(default_factory=dict)


class ValidateSkillOutputResponse(BaseModel):
    """星航者 Skill 输出校验结果。"""

    valid: bool
    errors: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
