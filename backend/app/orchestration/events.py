"""Transport-neutral, sequenced event streams for planning runs."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from enum import StrEnum
from typing import Protocol
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.models.events import RunEvent


class EventType(StrEnum):
    """Public lifecycle event names emitted by the orchestration engine."""

    RUN_STARTED = "run_started"
    TASK_STARTED = "task_started"
    TASK_SUCCEEDED = "task_succeeded"
    TASK_FAILED = "task_failed"
    TASK_RETRYING = "task_retrying"
    TASK_SKIPPED = "task_skipped"
    CLARIFICATION_NEEDED = "clarification_needed"
    APPROVAL_NEEDED = "approval_needed"
    RUN_COMPLETED = "run_completed"
    RUN_FAILED = "run_failed"
    VALIDATION_STARTED = "validation_started"
    VALIDATION_FAILED = "validation_failed"
    REPAIR_STARTED = "repair_started"
    REPAIR_COMPLETED = "repair_completed"
    VALIDATION_PASSED = "validation_passed"
    REPLAN_STARTED = "replan_started"
    REPLAN_IMPACT_COMPUTED = "replan_impact_computed"
    REPLAN_COMPLETED = "replan_completed"


class WorkflowEvent(BaseModel):
    """Typed event with stable run identity and per-run sequence."""

    model_config = ConfigDict(frozen=True)

    event_type: EventType
    trip_id: UUID
    run_id: UUID
    sequence: int = 0
    timestamp: datetime = Field(default_factory=lambda: datetime.now(UTC))
    task_key: str | None = None
    payload: dict[
        str, str | int | float | bool | list[str] | None
    ] = Field(default_factory=dict)


class EventBus(Protocol):
    """Asynchronous event publication and subscription interface."""

    async def publish(self, event: WorkflowEvent) -> None:
        """Publish one event to active subscribers."""

    async def flush(self) -> None:
        """Wait for pending event publications to finish."""

    def subscribe(
        self,
        *,
        run_id: UUID | None = None,
        last_seq: int = 0,
    ) -> AsyncIterator[WorkflowEvent]:
        """Yield matching events published after the subscription starts."""


class InMemoryEventBus:
    """Fan out events to independent asynchronous subscriber queues."""

    def __init__(self) -> None:
        """Create an event bus with no subscribers."""
        self._subscribers: set[asyncio.Queue[WorkflowEvent | None]] = set()
        self.events: list[WorkflowEvent] = []

    async def publish(self, event: WorkflowEvent) -> None:
        """Publish an event with a deterministic per-run sequence."""
        sequence = sum(item.run_id == event.run_id for item in self.events) + 1
        emitted = event.model_copy(update={"sequence": sequence})
        self.events.append(emitted)
        for subscriber in tuple(self._subscribers):
            try:
                subscriber.put_nowait(emitted)
            except asyncio.QueueFull:
                try:
                    subscriber.get_nowait()
                except asyncio.QueueEmpty:
                    pass
                subscriber.put_nowait(emitted)

    async def flush(self) -> None:
        """Return after synchronous in-memory publications have completed."""

    async def _subscribe_queue(
        self,
        queue: asyncio.Queue[WorkflowEvent | None],
        *,
        run_id: UUID | None,
        last_seq: int,
    ) -> AsyncIterator[WorkflowEvent]:
        """Yield filtered queue values and unregister on disconnect."""
        try:
            while (event := await queue.get()) is not None:
                if (
                    run_id is None or event.run_id == run_id
                ) and event.sequence > last_seq:
                    yield event
        finally:
            self._subscribers.discard(queue)

    def subscribe(
        self,
        *,
        run_id: UUID | None = None,
        last_seq: int = 0,
    ) -> AsyncIterator[WorkflowEvent]:
        """Create a filtered live subscription."""
        queue: asyncio.Queue[WorkflowEvent | None] = asyncio.Queue(maxsize=100)
        self._subscribers.add(queue)
        return self._subscribe_queue(queue, run_id=run_id, last_seq=last_seq)


class PersistentEventBus(InMemoryEventBus):
    """Persist events while retaining low-latency fan-out subscriptions."""

    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        """Bind the bus to the application-owned session factory."""
        super().__init__()
        self.session_factory = session_factory
        self._publish_lock = asyncio.Lock()

    async def publish(self, event: WorkflowEvent) -> None:
        """Allocate a sequence, persist, and broadcast an event."""
        async with self._publish_lock:
            async with self.session_factory() as session:
                async with session.begin():
                    current = await session.scalar(
                        select(func.max(RunEvent.sequence)).where(
                            RunEvent.run_id == event.run_id
                        )
                    )
                    sequence = int(current or 0) + 1
                    emitted = event.model_copy(update={"sequence": sequence})
                    session.add(
                        RunEvent(
                            run_id=emitted.run_id,
                            trip_id=emitted.trip_id,
                            sequence=sequence,
                            event_type=emitted.event_type.value,
                            task_key=emitted.task_key,
                            occurred_at=emitted.timestamp,
                            payload=emitted.payload,
                        )
                    )
            self.events.append(emitted)
            for subscriber in tuple(self._subscribers):
                try:
                    subscriber.put_nowait(emitted)
                except asyncio.QueueFull:
                    try:
                        subscriber.get_nowait()
                    except asyncio.QueueEmpty:
                        pass
                    subscriber.put_nowait(emitted)

    async def flush(self) -> None:
        """Wait for any in-flight database-backed publication to commit."""
        async with self._publish_lock:
            pass

    async def replay(
        self,
        run_id: UUID,
        *,
        last_seq: int = 0,
    ) -> list[WorkflowEvent]:
        """Load persisted events after a client-provided sequence."""
        async with self.session_factory() as session:
            rows = await session.scalars(
                select(RunEvent)
                .where(RunEvent.run_id == run_id, RunEvent.sequence > last_seq)
                .order_by(RunEvent.sequence)
            )
            return [
                WorkflowEvent(
                    event_type=EventType(row.event_type),
                    trip_id=row.trip_id,
                    run_id=row.run_id,
                    sequence=row.sequence,
                    timestamp=row.occurred_at,
                    task_key=row.task_key,
                    payload=row.payload,
                )
                for row in rows
            ]
