from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from app.schemas import ActionRecommendation, ReportScope, RiskEvent


class InventoryNarrative(BaseModel):
    """库存通 LLM 生成的自然语言解读，narrative 字段由 Dify LLM 节点填充。"""

    summary: str
    risk_analysis: str
    key_findings: list[str] = Field(default_factory=list)


class InventoryDiagnosisReport(BaseModel):
    """库存通子报告（混合报告三层架构之一）。

    结构化部分（除 narrative 外）由 `assemble_inventory_report` 从
    L1-L3DiagnosisResponse 组装，narrative 留空占位，等 Dify LLM 节点
    填充后再调用 `validate-report` 校验最终形状。
    """

    report_id: str
    snapshot_id: str
    scope: ReportScope
    diagnosis_level: Literal["L1", "L2", "L3"]
    status: str
    severity: str
    total_inventory_value: float
    global_dii: float | None = None
    top_categories: list[dict] = Field(default_factory=list)
    risk_events: list[RiskEvent] = Field(default_factory=list)
    action_recommendations: list[ActionRecommendation] = Field(default_factory=list)
    drill_down_targets: dict = Field(default_factory=dict)
    narrative: InventoryNarrative | None = None


class AssembleReportRequest(BaseModel):
    """assemble-report 端点入参：L1-L3 原始诊断响应（按需传入其一或多个）+ 范围。"""

    l1: dict | None = None
    l2: dict | None = None
    l3: dict | None = None
    scope: ReportScope


class ValidateReportRequest(BaseModel):
    """validate-report 端点入参：Dify 填完 narrative 后的最终报告 JSON。"""

    report: dict


class ValidateReportResponse(BaseModel):
    """校验结果，与 starship_agent 的 validate-skill-output 保持一致的响应形状。"""

    valid: bool
    errors: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
