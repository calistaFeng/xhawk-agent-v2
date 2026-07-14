"""执行追踪存储边界：生产 PostgreSQL 与测试内存实现。"""
from __future__ import annotations

import uuid
from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Protocol

from sqlalchemy import delete, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from ..orm.tracing import TraceEventModel, TraceRunModel
from ..schemas.tracing import (
    TraceEventCreate,
    TraceEventResponse,
    TraceEventSource,
    TraceEventStatus,
    TraceRunCreate,
    TraceRunResponse,
    TraceRunStatus,
    TraceStage,
)


class TraceRepository(Protocol):
    """TraceService 依赖的异步存储协议。"""

    async def create_run(self, payload: TraceRunCreate) -> TraceRunResponse: ...

    async def append_events(self, trace_id: str, events: Sequence[TraceEventCreate]) -> list[TraceEventResponse]: ...

    async def update_run(
        self,
        trace_id: str,
        *,
        status: TraceRunStatus,
        intent: str | None,
        summary: dict,
        completed_at: datetime,
    ) -> TraceRunResponse | None: ...

    async def get_run(self, trace_id: str) -> TraceRunResponse | None: ...

    async def get_events(self, trace_id: str) -> list[TraceEventResponse]: ...

    async def list_runs(
        self,
        *,
        status: TraceRunStatus | None,
        query: str | None,
        limit: int,
        offset: int,
    ) -> tuple[list[TraceRunResponse], int]: ...

    async def delete_before(self, cutoff: datetime) -> int: ...


class InMemoryTraceRepository:
    """不依赖 PostgreSQL的单元测试实现。"""

    def __init__(self) -> None:
        self.runs: dict[str, TraceRunResponse] = {}
        self.events: dict[str, list[TraceEventResponse]] = {}

    async def create_run(self, payload: TraceRunCreate) -> TraceRunResponse:
        existing = self.runs.get(payload.trace_id)
        if existing is not None:
            updated = existing.model_copy(
                update={
                    "dify_workflow_run_id": payload.dify_workflow_run_id or existing.dify_workflow_run_id,
                    "tenant_id": payload.tenant_id or existing.tenant_id,
                    "user_query": payload.user_query or existing.user_query,
                    "attributes": {**existing.attributes, **payload.attributes},
                }
            )
            self.runs[payload.trace_id] = updated
            return updated
        run = TraceRunResponse(
            trace_id=payload.trace_id,
            dify_workflow_run_id=payload.dify_workflow_run_id,
            tenant_id=payload.tenant_id,
            user_query=payload.user_query,
            status=TraceRunStatus.RUNNING,
            started_at=payload.started_at or datetime.now(UTC),
            attributes=payload.attributes,
        )
        self.runs[payload.trace_id] = run
        self.events[payload.trace_id] = []
        return run

    async def append_events(self, trace_id: str, events: Sequence[TraceEventCreate]) -> list[TraceEventResponse]:
        existing = self.events.setdefault(trace_id, [])
        known = {event.client_event_id for event in existing}
        inserted: list[TraceEventResponse] = []
        for event in events:
            if event.client_event_id in known:
                continue
            response = TraceEventResponse(
                **event.model_dump(exclude={"occurred_at"}),
                event_id=f"evt_{uuid.uuid4().hex}",
                trace_id=trace_id,
                sequence=len(existing) + 1,
                occurred_at=event.occurred_at or datetime.now(UTC),
                is_truncated=bool(event.attributes.get("trace_payload_truncated")),
            )
            existing.append(response)
            inserted.append(response)
            known.add(event.client_event_id)
        run = self.runs.get(trace_id)
        if run is not None:
            self.runs[trace_id] = run.model_copy(
                update={
                    "event_count": len(existing),
                    "has_truncated_payload": any(event.is_truncated for event in existing),
                }
            )
        return inserted

    async def update_run(
        self,
        trace_id: str,
        *,
        status: TraceRunStatus,
        intent: str | None,
        summary: dict,
        completed_at: datetime,
    ) -> TraceRunResponse | None:
        run = self.runs.get(trace_id)
        if run is None:
            return None
        duration_ms = max(0, int((completed_at - run.started_at).total_seconds() * 1000))
        updated = run.model_copy(
            update={
                "status": status,
                "intent": intent,
                "summary": summary,
                "completed_at": completed_at,
                "duration_ms": duration_ms,
            }
        )
        self.runs[trace_id] = updated
        return updated

    async def get_run(self, trace_id: str) -> TraceRunResponse | None:
        return self.runs.get(trace_id)

    async def get_events(self, trace_id: str) -> list[TraceEventResponse]:
        return list(self.events.get(trace_id, []))

    async def list_runs(
        self,
        *,
        status: TraceRunStatus | None,
        query: str | None,
        limit: int,
        offset: int,
    ) -> tuple[list[TraceRunResponse], int]:
        runs = list(self.runs.values())
        if status is not None:
            runs = [run for run in runs if run.status == status]
        if query:
            normalized = query.casefold()
            runs = [
                run
                for run in runs
                if normalized in run.trace_id.casefold() or normalized in run.user_query.casefold()
            ]
        runs.sort(key=lambda item: item.started_at, reverse=True)
        return runs[offset : offset + limit], len(runs)

    async def delete_before(self, cutoff: datetime) -> int:
        trace_ids = [trace_id for trace_id, run in self.runs.items() if run.started_at < cutoff]
        for trace_id in trace_ids:
            self.runs.pop(trace_id, None)
            self.events.pop(trace_id, None)
        return len(trace_ids)


class SqlTraceRepository:
    """PostgreSQL `telemetry` schema 的异步实现。"""

    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._session_factory = session_factory

    async def create_run(self, payload: TraceRunCreate) -> TraceRunResponse:
        async with self._session_factory() as session, session.begin():
            model = await session.get(TraceRunModel, payload.trace_id)
            if model is None:
                model = TraceRunModel(
                    trace_id=payload.trace_id,
                    dify_workflow_run_id=payload.dify_workflow_run_id,
                    tenant_id=payload.tenant_id,
                    user_query=payload.user_query,
                    status=TraceRunStatus.RUNNING.value,
                    summary={},
                    attributes=payload.attributes,
                    started_at=payload.started_at or datetime.now(UTC),
                )
                session.add(model)
                await session.flush()
            else:
                model.dify_workflow_run_id = payload.dify_workflow_run_id or model.dify_workflow_run_id
                model.tenant_id = payload.tenant_id or model.tenant_id
                model.user_query = payload.user_query or model.user_query
                model.attributes = {**model.attributes, **payload.attributes}
                await session.flush()
            return self._run_response(model)

    async def append_events(self, trace_id: str, events: Sequence[TraceEventCreate]) -> list[TraceEventResponse]:
        if not events:
            return []
        async with self._session_factory() as session, session.begin():
            run_result = await session.execute(
                select(TraceRunModel).where(TraceRunModel.trace_id == trace_id).with_for_update()
            )
            run = run_result.scalar_one_or_none()
            if run is None:
                raise KeyError(f"Trace run not found: {trace_id}")
            client_ids = [event.client_event_id for event in events]
            existing_result = await session.execute(
                select(TraceEventModel.client_event_id).where(
                    TraceEventModel.trace_id == trace_id,
                    TraceEventModel.client_event_id.in_(client_ids),
                )
            )
            known = set(existing_result.scalars())
            max_result = await session.execute(
                select(func.max(TraceEventModel.sequence)).where(TraceEventModel.trace_id == trace_id)
            )
            sequence = int(max_result.scalar_one_or_none() or 0)
            inserted_models: list[TraceEventModel] = []
            for event in events:
                if event.client_event_id in known:
                    continue
                sequence += 1
                model = TraceEventModel(
                    event_id=f"evt_{uuid.uuid4().hex}",
                    trace_id=trace_id,
                    client_event_id=event.client_event_id,
                    parent_event_id=event.parent_event_id,
                    sequence=sequence,
                    source=event.source.value,
                    stage=event.stage.value,
                    event_type=event.event_type,
                    name=event.name,
                    status=event.status.value,
                    input_payload=event.input,
                    output_payload=event.output,
                    evidence_refs=event.evidence_refs,
                    error=event.error,
                    attributes=event.attributes,
                    occurred_at=event.occurred_at or datetime.now(UTC),
                    duration_ms=event.duration_ms,
                    is_truncated=bool(event.attributes.get("trace_payload_truncated")),
                )
                session.add(model)
                inserted_models.append(model)
            run.event_count = sequence
            if any(model.is_truncated for model in inserted_models):
                run.has_truncated_payload = True
            await session.flush()
            return [self._event_response(model) for model in inserted_models]

    async def update_run(
        self,
        trace_id: str,
        *,
        status: TraceRunStatus,
        intent: str | None,
        summary: dict,
        completed_at: datetime,
    ) -> TraceRunResponse | None:
        async with self._session_factory() as session, session.begin():
            model = await session.get(TraceRunModel, trace_id)
            if model is None:
                return None
            model.status = status.value
            model.intent = intent
            model.summary = summary
            model.completed_at = completed_at
            model.duration_ms = max(0, int((completed_at - model.started_at).total_seconds() * 1000))
            await session.flush()
            return self._run_response(model)

    async def get_run(self, trace_id: str) -> TraceRunResponse | None:
        async with self._session_factory() as session:
            model = await session.get(TraceRunModel, trace_id)
            return self._run_response(model) if model else None

    async def get_events(self, trace_id: str) -> list[TraceEventResponse]:
        async with self._session_factory() as session:
            result = await session.execute(
                select(TraceEventModel)
                .where(TraceEventModel.trace_id == trace_id)
                .order_by(TraceEventModel.sequence)
            )
            return [self._event_response(model) for model in result.scalars()]

    async def list_runs(
        self,
        *,
        status: TraceRunStatus | None,
        query: str | None,
        limit: int,
        offset: int,
    ) -> tuple[list[TraceRunResponse], int]:
        filters = []
        if status is not None:
            filters.append(TraceRunModel.status == status.value)
        if query:
            pattern = f"%{query}%"
            filters.append(or_(TraceRunModel.trace_id.ilike(pattern), TraceRunModel.user_query.ilike(pattern)))
        async with self._session_factory() as session:
            count_result = await session.execute(select(func.count()).select_from(TraceRunModel).where(*filters))
            rows_result = await session.execute(
                select(TraceRunModel)
                .where(*filters)
                .order_by(TraceRunModel.started_at.desc())
                .limit(limit)
                .offset(offset)
            )
            return [self._run_response(model) for model in rows_result.scalars()], int(count_result.scalar_one())

    async def delete_before(self, cutoff: datetime) -> int:
        async with self._session_factory() as session, session.begin():
            trace_ids_result = await session.execute(
                select(TraceRunModel.trace_id).where(TraceRunModel.started_at < cutoff)
            )
            trace_ids = list(trace_ids_result.scalars())
            if not trace_ids:
                return 0
            await session.execute(delete(TraceEventModel).where(TraceEventModel.trace_id.in_(trace_ids)))
            await session.execute(delete(TraceRunModel).where(TraceRunModel.trace_id.in_(trace_ids)))
            return len(trace_ids)

    @staticmethod
    def _run_response(model: TraceRunModel) -> TraceRunResponse:
        return TraceRunResponse(
            trace_id=model.trace_id,
            dify_workflow_run_id=model.dify_workflow_run_id,
            tenant_id=model.tenant_id,
            user_query=model.user_query,
            status=TraceRunStatus(model.status),
            intent=model.intent,
            summary=model.summary,
            started_at=model.started_at,
            completed_at=model.completed_at,
            duration_ms=model.duration_ms,
            event_count=model.event_count,
            has_truncated_payload=model.has_truncated_payload,
            attributes=model.attributes,
        )

    @staticmethod
    def _event_response(model: TraceEventModel) -> TraceEventResponse:
        return TraceEventResponse(
            event_id=model.event_id,
            trace_id=model.trace_id,
            client_event_id=model.client_event_id,
            parent_event_id=model.parent_event_id,
            sequence=model.sequence,
            source=TraceEventSource(model.source),
            stage=TraceStage(model.stage),
            event_type=model.event_type,
            name=model.name,
            status=TraceEventStatus(model.status),
            input=model.input_payload,
            output=model.output_payload,
            evidence_refs=model.evidence_refs,
            error=model.error,
            occurred_at=model.occurred_at,
            duration_ms=model.duration_ms,
            is_truncated=model.is_truncated,
            attributes=model.attributes,
        )
