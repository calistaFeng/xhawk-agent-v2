from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .calculations import CalcService
    from .diagnostics import DiagnosisService
    from .semantic_query_service import SemanticQueryRequest, SemanticQueryService

__all__ = [
    "CalcService",
    "DiagnosisService",
    "SemanticQueryRequest",
    "SemanticQueryService",
]


def __getattr__(name: str) -> object:
    """懒加载服务 re-export，避免子模块导入 method_provider 时触发循环导入。"""
    if name == "CalcService":
        from .calculations import CalcService

        return CalcService
    if name == "DiagnosisService":
        from .diagnostics import DiagnosisService

        return DiagnosisService
    if name in {"SemanticQueryRequest", "SemanticQueryService"}:
        from .semantic_query_service import SemanticQueryRequest, SemanticQueryService

        return {
            "SemanticQueryRequest": SemanticQueryRequest,
            "SemanticQueryService": SemanticQueryService,
        }[name]
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
