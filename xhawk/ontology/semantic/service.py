from __future__ import annotations

import json
import re
from pathlib import Path

from .models import (
    BusinessEntity,
    BusinessMetric,
    SemanticIntent,
    SemanticQueryPlan,
    SemanticQueryRequest,
    TermDictionaryEntry,
)


class OntologySemanticService:
    """本体语义层。

    负责把自然语言词汇映射到本体白名单实体、指标和意图。
    这里可以接入 LLM 做模糊匹配，
    但最终输出必须仍然是词典内的实体和指标，不能把自由文本下传给图查询层。
    """

    SKU_PATTERN = re.compile(r"\b(?:MAT|SKU)-[A-Z]{2,}-\d{3}\b", re.IGNORECASE)
    WAREHOUSE_PATTERN = re.compile(r"\b[A-Z]{2}\d{3}\b")
    CATEGORY_PATTERN = re.compile(r"\bCAT-[A-Z0-9-]+\b", re.IGNORECASE)
    RISK_PATTERN = re.compile(
        r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b",
        re.IGNORECASE,
    )

    def __init__(
        self,
        *,
        entity_entries: list[TermDictionaryEntry],
        metric_entries: list[TermDictionaryEntry],
        intent_aliases: dict[SemanticIntent, list[str]],
    ) -> None:
        self._entity_entries = entity_entries
        self._metric_entries = metric_entries
        self._intent_aliases = intent_aliases

    @classmethod
    def load_default(cls) -> OntologySemanticService:
        path = Path(__file__).with_name("business_terms.json")
        return cls.from_json(path)

    @classmethod
    def from_json(cls, path: Path) -> OntologySemanticService:
        data = json.loads(path.read_text(encoding="utf-8"))
        entity_entries = [
            TermDictionaryEntry(
                kind="entity",
                identifier=str(item["business_id"]),
                canonical_name=str(item["canonical_name"]),
                aliases=[str(alias) for alias in item.get("aliases", [])],
                entity_type=str(item["entity_type"]),
            )
            for item in data.get("entities", [])
        ]
        metric_entries = [
            TermDictionaryEntry(
                kind="metric",
                identifier=str(item["metric_id"]),
                canonical_name=str(item["canonical_name"]),
                aliases=[str(alias) for alias in item.get("aliases", [])],
                unit=item.get("unit"),
            )
            for item in data.get("metrics", [])
        ]
        intent_aliases = {
            SemanticIntent(str(item["intent"])): [str(alias) for alias in item.get("aliases", [])]
            for item in data.get("intents", [])
        }
        return cls(entity_entries=entity_entries, metric_entries=metric_entries, intent_aliases=intent_aliases)

    def resolve_term(self, natural_language_term: str) -> BusinessEntity | BusinessMetric | None:
        """解析单个自然语言术语，返回白名单实体或指标。"""
        term = natural_language_term.strip()
        if not term:
            return None
        entity_match = self._best_match(term, self._entity_entries)
        if entity_match:
            entry, matched = entity_match
            return BusinessEntity(
                entity_type=entry.entity_type or "",
                business_id=entry.identifier,
                canonical_name=entry.canonical_name,
                matched_term=matched,
            )
        metric_match = self._best_match(term, self._metric_entries)
        if metric_match:
            entry, matched = metric_match
            return BusinessMetric(
                metric_id=entry.identifier,
                canonical_name=entry.canonical_name,
                matched_term=matched,
                unit=entry.unit,
            )
        return None

    def plan(self, request: SemanticQueryRequest) -> SemanticQueryPlan:
        """把自然语言请求解析为受控语义计划。"""
        user_query = request.user_query.strip()
        entities = self._resolve_entities(user_query)
        metrics = self._resolve_metrics(user_query)
        sku_ids = self._merge_ids(
            request.sku_ids,
            self.SKU_PATTERN.findall(user_query),
            [entity.business_id for entity in entities if entity.entity_type == "SKU"],
        )
        warehouse_ids = self._merge_ids(
            request.warehouse_ids,
            self.WAREHOUSE_PATTERN.findall(user_query),
            [entity.business_id for entity in entities if entity.entity_type == "Warehouse"],
        )
        category_id = (
            request.category_id
            or self._first_or_none(self.CATEGORY_PATTERN.findall(user_query))
            or self._first_or_none([entity.business_id for entity in entities if entity.entity_type == "ProductCategory"])
        )
        risk_event_ids = self._merge_ids(request.risk_event_ids, self.RISK_PATTERN.findall(user_query))
        intent = self._resolve_intent(request.intent, user_query, sku_ids, warehouse_ids, category_id, risk_event_ids)
        notes = self._planner_notes(request, entities, metrics, sku_ids, warehouse_ids, category_id, risk_event_ids)
        return SemanticQueryPlan(
            intent=intent,
            entities=entities,
            metrics=metrics,
            sku_ids=sku_ids,
            warehouse_ids=warehouse_ids,
            category_id=category_id,
            risk_event_ids=risk_event_ids,
            assumptions=dict(request.assumptions),
            planner_notes=notes,
        )

    def _resolve_entities(self, text: str) -> list[BusinessEntity]:
        entities: list[BusinessEntity] = []
        seen: set[tuple[str, str]] = set()
        for entry in self._entity_entries:
            matched = self._match_entry(text, entry)
            if matched and entry.entity_type:
                key = (entry.entity_type, entry.identifier)
                if key in seen:
                    continue
                seen.add(key)
                entities.append(
                    BusinessEntity(
                        entity_type=entry.entity_type,
                        business_id=entry.identifier,
                        canonical_name=entry.canonical_name,
                        matched_term=matched,
                    )
                )
        return entities

    def _resolve_metrics(self, text: str) -> list[BusinessMetric]:
        metrics: list[BusinessMetric] = []
        seen: set[str] = set()
        for entry in self._metric_entries:
            matched = self._match_entry(text, entry)
            if matched and entry.identifier not in seen:
                seen.add(entry.identifier)
                metrics.append(
                    BusinessMetric(
                        metric_id=entry.identifier,
                        canonical_name=entry.canonical_name,
                        matched_term=matched,
                        unit=entry.unit,
                    )
                )
        return metrics

    def _resolve_intent(
        self,
        requested_intent: str | None,
        user_query: str,
        sku_ids: list[str],
        warehouse_ids: list[str],
        category_id: str | None,
        risk_event_ids: list[str],
    ) -> SemanticIntent:
        if requested_intent:
            try:
                return SemanticIntent(requested_intent)
            except ValueError as exc:
                allowed = ", ".join(item.value for item in SemanticIntent)
                raise ValueError(f"Unsupported semantic intent: {requested_intent}. Allowed: {allowed}") from exc
        lowered = user_query.lower()
        for intent, aliases in self._intent_aliases.items():
            if any(alias.lower() in lowered for alias in aliases):
                return intent
        if risk_event_ids or any(keyword in lowered for keyword in ["risk", "风险", "action", "动作", "建议"]):
            return SemanticIntent.RISK_ACTION_CONTEXT
        if category_id:
            return SemanticIntent.CATEGORY_INVENTORY_DRILLDOWN
        if warehouse_ids or any(keyword in lowered for keyword in ["warehouse", "仓", "库存金额", "资金占用"]):
            return SemanticIntent.WAREHOUSE_INVENTORY_CONTEXT
        if sku_ids or any(keyword in lowered for keyword in ["sku", "预测", "采购", "批次", "供应"]):
            return SemanticIntent.SKU_SUPPLY_CONTEXT
        return SemanticIntent.WAREHOUSE_INVENTORY_CONTEXT

    def _planner_notes(
        self,
        request: SemanticQueryRequest,
        entities: list[BusinessEntity],
        metrics: list[BusinessMetric],
        sku_ids: list[str],
        warehouse_ids: list[str],
        category_id: str | None,
        risk_event_ids: list[str],
    ) -> list[str]:
        notes: list[str] = []
        if entities:
            notes.append(f"本体语义层命中 {len(entities)} 个业务实体。")
        if metrics:
            notes.append(f"本体语义层命中 {len(metrics)} 个业务指标。")
        if not request.sku_ids and sku_ids:
            notes.append("从自然语言或术语词典识别出 SKU 范围。")
        if not request.warehouse_ids and warehouse_ids:
            notes.append("从自然语言或术语词典识别出仓库范围。")
        if not request.category_id and category_id:
            notes.append("从自然语言或术语词典识别出品类范围。")
        if not request.risk_event_ids and risk_event_ids:
            notes.append("从自然语言识别出风险事件 ID。")
        return notes or ["未命中具体实体，使用白名单默认语义计划。"]

    @staticmethod
    def _match_entry(text: str, entry: TermDictionaryEntry) -> str | None:
        lowered = text.lower()
        for alias in [entry.identifier, entry.canonical_name, *entry.aliases]:
            if alias and alias.lower() in lowered:
                return alias
        return None

    @classmethod
    def _best_match(cls, text: str, entries: list[TermDictionaryEntry]) -> tuple[TermDictionaryEntry, str] | None:
        matches: list[tuple[int, TermDictionaryEntry, str]] = []
        for entry in entries:
            matched = cls._match_entry(text, entry)
            if matched:
                matches.append((len(matched), entry, matched))
        if not matches:
            return None
        _, entry, matched = max(matches, key=lambda item: item[0])
        return entry, matched

    @staticmethod
    def _merge_ids(*groups: list[str]) -> list[str]:
        values: list[str] = []
        seen: set[str] = set()
        for group in groups:
            for item in group:
                normalized = item.upper()
                if normalized in seen:
                    continue
                seen.add(normalized)
                values.append(normalized)
        return values

    @staticmethod
    def _first_or_none(values: list[str]) -> str | None:
        return values[0].upper() if values else None
