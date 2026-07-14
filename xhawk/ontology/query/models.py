from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class GraphQuery:
    """由后端模板生成的只读 nGQL 查询。"""
    name: str
    statement: str
    intent: str
    expected_columns: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class GraphQueryAuditResult:
    """nGQL 审计结果。"""
    allowed: bool
    reason: str
    normalized_statement: str


@dataclass(frozen=True)
class GraphReasoningNode:
    """图谱推理路径中的节点。"""
    vid: str
    tag: str
    object_id: str
    role: str
    properties: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class GraphReasoningPath:
    """结构化图谱推理路径。"""
    path_type: str
    nodes: list[GraphReasoningNode]
    evidence: dict[str, Any] = field(default_factory=dict)

    def to_payload(self) -> dict[str, Any]:
        return {
            "path_type": self.path_type,
            "nodes": [
                {
                    "vid": node.vid,
                    "tag": node.tag,
                    "object_id": node.object_id,
                    "role": node.role,
                    "properties": node.properties,
                }
                for node in self.nodes
            ],
            "evidence": self.evidence,
        }
