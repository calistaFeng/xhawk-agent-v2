from __future__ import annotations

from typing import Any, Protocol

from ontology.semantic import SemanticQueryPlan

from .builder import GraphQueryBuilder
from .models import GraphQuery, GraphReasoningNode, GraphReasoningPath


class AuditedGraphExecutor(Protocol):
    """GraphReasoningService 依赖的最小图查询执行协议。"""

    def execute_audited(self, query: GraphQuery) -> dict[str, Any]:
        raise NotImplementedError


class GraphReasoningService:
    """图谱推理上下文服务。

    它负责把语义计划生成的只读 nGQL 执行结果组装成结构化关系路径。计算、规则判定仍留在
    MethodProvider / RuleResolver / L1-L3 诊断服务中完成。
    """

    def __init__(self, *, query_builder: GraphQueryBuilder, graph_executor: AuditedGraphExecutor | None = None) -> None:
        self._query_builder = query_builder
        self._graph_executor = graph_executor

    def build_context(self, plan: SemanticQueryPlan) -> dict[str, Any]:
        queries = self._query_builder.build(plan)
        context: dict[str, Any] = {
            "enabled": self._graph_executor is not None,
            "intent": plan.intent.value,
            "generated_queries": [self._query_payload(query) for query in queries],
            "graph_paths": [],
            "errors": [],
            "hard_constraints": {
                "read_only_graph": True,
                "template_generated_ngql": True,
                "audited_ngql_only": True,
                "agent_must_not_execute_ngql": True,
            },
        }
        if self._graph_executor is None or not queries:
            return context
        for query in queries:
            try:
                execution = self._graph_executor.execute_audited(query)
            except RuntimeError as exc:
                context["enabled"] = False
                context["errors"].append({"query": query.name, "message": str(exc)[:300]})
                continue
            except OSError as exc:
                context["enabled"] = False
                context["errors"].append({"query": query.name, "message": str(exc)[:300]})
                continue
            except ValueError as exc:
                context["enabled"] = False
                context["errors"].append({"query": query.name, "message": str(exc)})
                continue
            context["graph_paths"].extend(path.to_payload() for path in self._rows_to_paths(query, execution["rows"]))
        return context

    def _rows_to_paths(self, query: GraphQuery, rows: list[dict[str, Any]]) -> list[GraphReasoningPath]:
        paths: list[GraphReasoningPath] = []
        for row in rows:
            nodes = [
                node
                for key, value in row.items()
                if key.endswith("_vid") and isinstance(value, str)
                if (node := self._node_from_vid(value, role=key.removesuffix("_vid"))) is not None
            ]
            if nodes:
                paths.append(
                    GraphReasoningPath(
                        path_type=query.name,
                        nodes=nodes,
                        evidence={
                            "source_query": query.name,
                            "expected_columns": query.expected_columns,
                            "row": row,
                            "relation_path_text": self._relation_text(nodes),
                        },
                    )
                )
        return paths

    @staticmethod
    def _query_payload(query: GraphQuery) -> dict[str, Any]:
        return {
            "name": query.name,
            "intent": query.intent,
            "statement": query.statement,
            "expected_columns": query.expected_columns,
        }

    @staticmethod
    def _node_from_vid(vid: str, *, role: str) -> GraphReasoningNode | None:
        parts = vid.split(":", 2)
        if len(parts) != 3:
            return None
        return GraphReasoningNode(vid=vid, tag=parts[1], object_id=parts[2], role=role)

    @staticmethod
    def _relation_text(nodes: list[GraphReasoningNode]) -> str:
        return " -> ".join(f"{node.tag}:{node.object_id}" for node in nodes)
