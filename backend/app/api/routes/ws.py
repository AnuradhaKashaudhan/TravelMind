"""Authenticated live planning-run WebSocket stream."""

from __future__ import annotations

import asyncio
from uuid import UUID

import structlog
from fastapi import APIRouter, HTTPException, WebSocket, WebSocketDisconnect
from sqlalchemy import select

from app.api.dependencies import get_trip_access
from app.core.config import get_settings
from app.core.security import decode_token
from app.db.session import SessionFactory
from app.models.execution import AgentRun
from app.models.user import User
from app.orchestration.events import PersistentEventBus, WorkflowEvent

router = APIRouter(prefix="/api/v1/ws", tags=["streaming"])
logger = structlog.get_logger(__name__)


def is_allowed_origin(origin: str | None) -> bool:
    """Require browser WebSocket origins to match the configured allowlist."""
    return origin is not None and origin in get_settings().cors_origin_list


def is_terminal_event(event: WorkflowEvent) -> bool:
    """Return whether a workflow event ends a WebSocket stream."""
    return event.event_type.value in {
        "run_completed",
        "run_failed",
        "replan_completed",
    }


async def close_after_terminal_event(
    websocket: WebSocket,
    event: WorkflowEvent,
) -> bool:
    """Send a normal close frame after a terminal workflow event."""
    if not is_terminal_event(event):
        return False
    await websocket.close(code=1000)
    return True


async def _authenticate(websocket: WebSocket, token: str | None) -> User | None:
    """Authenticate a query-parameter access token without logging it."""
    if not token:
        return None
    try:
        claims = decode_token(
            token,
            expected_type="access",
            settings=get_settings(),
        )
        user_id = UUID(str(claims["sub"]))
    except (HTTPException, KeyError, TypeError, ValueError):
        return None
    async with SessionFactory() as session:
        user = await session.get(User, user_id)
        return user if user is not None and user.is_active else None


@router.websocket("/trips/{trip_id}/runs/{run_id}")
async def stream_run(
    websocket: WebSocket,
    trip_id: UUID,
    run_id: UUID,
    access_token: str | None = None,
    last_seq: int = 0,
) -> None:
    """Replay persisted events and stream new typed events in order."""
    if not is_allowed_origin(websocket.headers.get("origin")):
        await websocket.close(code=1008)
        return
    user = await _authenticate(websocket, access_token)
    if user is None:
        await websocket.close(code=1008)
        return
    async with SessionFactory() as session:
        run = await session.scalar(
            select(AgentRun).where(AgentRun.id == run_id, AgentRun.trip_id == trip_id)
        )
        if run is None:
            await websocket.close(code=1008)
            return
        try:
            await get_trip_access(trip_id, user, session)
        except HTTPException:
            await websocket.close(code=1008)
            return
    await websocket.accept()
    connections: dict[UUID, int] = getattr(
        websocket.app.state, "websocket_connections", {}
    )
    max_connections = get_settings().max_websocket_connections_per_user
    if connections.get(user.id, 0) >= max_connections:
        await websocket.close(code=1013)
        return
    connections[user.id] = connections.get(user.id, 0) + 1
    bus = websocket.app.state.event_bus
    try:
        subscription = bus.subscribe(run_id=run_id, last_seq=last_seq)
        if isinstance(bus, PersistentEventBus):
            replay = await bus.replay(run_id, last_seq=last_seq)
        else:
            replay = [
                event
                for event in bus.events
                if event.run_id == run_id and event.sequence > last_seq
            ]
        replay_sequences = {event.sequence for event in replay}
        for replay_event in replay:
            await websocket.send_json(replay_event.model_dump(mode="json"))
            if await close_after_terminal_event(websocket, replay_event):
                return
        while True:
            try:
                live_event: WorkflowEvent = await asyncio.wait_for(
                    subscription.__anext__(), timeout=20
                )
                if live_event.sequence in replay_sequences:
                    continue
                await websocket.send_json(live_event.model_dump(mode="json"))
                if await close_after_terminal_event(websocket, live_event):
                    return
            except TimeoutError:
                await websocket.send_json({"type": "ping"})
    except (WebSocketDisconnect, StopAsyncIteration):
        return
    except Exception as error:
        logger.exception(
            "websocket_stream_failed",
            trip_id=str(trip_id),
            run_id=str(run_id),
            error_type=type(error).__name__,
        )
        try:
            await websocket.close(code=1011)
        except Exception as close_error:
            logger.debug(
                "websocket_error_close_failed",
                error_type=type(close_error).__name__,
            )
    finally:
        connections[user.id] = max(connections.get(user.id, 1) - 1, 0)
        if connections[user.id] == 0:
            connections.pop(user.id, None)
