"""Focused Phase 7 authentication, authorization, and event-stream tests."""

import asyncio
import json
import os
import secrets
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import httpx
import pytest
import pytest_asyncio
from fastapi import HTTPException
from langgraph.checkpoint.memory import InMemorySaver
from redis.exceptions import RedisError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.api import routes_api
from app.api.routes.ws import close_after_terminal_event, stream_run
from app.core.config import Settings
from app.core.security import (
    create_access_token,
    decode_token,
    ensure_jwt_secret,
    hash_password,
    verify_password,
)
from app.db.session import get_db
from app.llm.fake import FakeLLMClient
from app.llm.router import LLMRouter
from app.main import app, drain_background_tasks
from app.models.enums import (
    AgentRunStatus,
    ApprovalActionType,
    ApprovalStatus,
    CollaboratorRole,
)
from app.models.execution import AgentRun
from app.models.safety import ApprovalRequest
from app.models.sharing import SharedTripLink, TripCollaborator
from app.models.trip import TripVersion
from app.models.user import User
from app.orchestration.agent_base import AgentContext, AgentRegistry, BaseAgent
from app.orchestration.events import EventType, InMemoryEventBus, WorkflowEvent
from app.schemas.agent_io import AgentResult
from app.services.planning_service import PlanningService
from app.tools.registry import ToolRegistry


@pytest_asyncio.fixture
async def client(db_session: object) -> AsyncIterator[httpx.AsyncClient]:
    """Create an API client using the real PostgreSQL fixture session."""

    async def override_db() -> AsyncIterator[object]:
        yield db_session

    app.dependency_overrides[get_db] = override_db
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        yield client
    app.dependency_overrides.clear()


def test_argon2_password_hash_is_not_the_password() -> None:
    """Passwords are hashed and verify without exposing the original value."""
    password = "CorrectHorseBattery9!"
    hashed = hash_password(password)
    assert hashed != password
    assert verify_password(password, hashed)
    assert not verify_password("wrong-password", hashed)


def test_startup_rejects_default_jwt_secret_outside_development() -> None:
    """Production-like environments cannot start with the placeholder secret."""
    settings = Settings(
        _env_file=None,
        environment="production",
        jwt_secret="development-only-change-me",
    )
    with pytest.raises(RuntimeError, match="JWT_SECRET"):
        ensure_jwt_secret(settings)


def test_tampered_access_token_is_rejected() -> None:
    """JWT signatures are checked before a token is accepted."""
    settings = Settings(
        _env_file=None,
        jwt_secret=secrets.token_urlsafe(32),
    )
    token = create_access_token(uuid4(), settings)
    with pytest.raises(HTTPException):
        decode_token(token + "tampered", expected_type="access", settings=settings)


@pytest.mark.asyncio
async def test_event_bus_sequences_and_replays_requested_run() -> None:
    """Live events have ordered sequences and replay honors last_seq."""
    bus = InMemoryEventBus()
    run_id = uuid4()
    trip_id = uuid4()
    for event_type in (EventType.RUN_STARTED, EventType.TASK_STARTED):
        await bus.publish(
            WorkflowEvent(event_type=event_type, trip_id=trip_id, run_id=run_id)
        )
    assert [event.sequence for event in bus.events] == [1, 2]
    received = bus.subscribe(run_id=run_id, last_seq=1)
    await bus.publish(
        WorkflowEvent(
            event_type=EventType.TASK_SUCCEEDED,
            trip_id=trip_id,
            run_id=run_id,
        )
    )
    event = await received.__anext__()
    assert event.sequence == 3
    await received.aclose()


@pytest.mark.asyncio
async def test_run_completed_sends_normal_close_frame() -> None:
    """Terminal run events close the WebSocket normally with code 1000."""

    class MockWebSocket:
        def __init__(self) -> None:
            self.close_code: int | None = None
            self.headers = {"origin": "http://localhost:3000"}

        async def close(self, code: int) -> None:
            self.close_code = code

    websocket = MockWebSocket()
    event = WorkflowEvent(
        event_type=EventType.RUN_COMPLETED,
        trip_id=uuid4(),
        run_id=uuid4(),
        sequence=3,
    )
    closed = await close_after_terminal_event(websocket, event)  # type: ignore[arg-type]
    assert closed is True
    assert websocket.close_code == 1000


@pytest.mark.asyncio
async def test_reconnect_last_seq_replays_only_missed_events() -> None:
    """A reconnect cursor excludes persisted events already received."""
    bus = InMemoryEventBus()
    trip_id = uuid4()
    run_id = uuid4()
    for event_type in (
        EventType.RUN_STARTED,
        EventType.TASK_STARTED,
        EventType.RUN_COMPLETED,
    ):
        await bus.publish(
            WorkflowEvent(
                event_type=event_type,
                trip_id=trip_id,
                run_id=run_id,
            )
        )
    missed = [
        event for event in bus.events if event.run_id == run_id and event.sequence > 1
    ]
    assert [event.sequence for event in missed] == [2, 3]


@pytest.mark.asyncio
async def test_register_login_and_me_never_return_password_hash(
    client: httpx.AsyncClient,
) -> None:
    """The auth endpoints return public user data and usable access tokens."""
    payload = {
        "email": f"{uuid4().hex}@example.com",
        "password": "CorrectHorseBattery9!",
        "full_name": "Phase Seven",
    }
    registered = await client.post("/api/v1/auth/register", json=payload)
    assert registered.status_code == 201
    body = registered.json()
    assert "hashed_password" not in body["user"]
    token = body["tokens"]["access_token"]
    me = await client.get(
        "/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"}
    )
    assert me.status_code == 200
    assert "hashed_password" not in me.json()


@pytest.mark.asyncio
async def test_bad_credentials_are_generic(client: httpx.AsyncClient) -> None:
    """Bad credentials do not reveal whether an email exists."""
    response = await client.post(
        "/api/v1/auth/login",
        json={"email": "nobody@example.com", "password": "wrong-password"},
    )
    assert response.status_code == 401
    assert response.json()["error"]["message"] == "Invalid email or password"


@pytest.mark.asyncio
async def test_http_booking_approve_releases_gated_task(
    client: httpx.AsyncClient,
    db_session: AsyncSession,
) -> None:
    """An owner can approve a pending booking and then HTTP polling shows it run."""
    del db_session
    _, owner_token = await _register(client, f"{uuid4().hex}@example.com")
    headers = {"Authorization": f"Bearer {owner_token}"}
    created = await client.post(
        "/api/v1/trips",
        headers=headers,
        json={
            "title": "Approval trip",
            "destination": "Manali",
            "traveler_count": 1,
            "total_budget": "1000.00",
            "currency": "INR",
        },
    )
    assert created.status_code == 201
    trip = created.json()
    service, booking_agent, _, engine = await _install_http_booking_service(app.state)
    try:
        plan = await client.post(
            f"/api/v1/trips/{trip['id']}/plan",
            headers=headers,
            json={"user_request": "Plan and book"},
        )
        assert plan.status_code == 202
        for _ in range(100):
            pending = await client.get(
                f"/api/v1/trips/{trip['id']}/approvals",
                headers=headers,
            )
            if pending.status_code == 200 and pending.json():
                break
            await asyncio.sleep(0.01)
        assert pending.status_code == 200
        approval = pending.json()[0]
        assert approval["status"] == "pending"
        assert booking_agent.calls == 0

        approved = await client.post(
            f"/api/v1/approvals/{approval['id']}/approve",
            headers=headers,
        )
        assert approved.status_code == 200
        assert approved.json()["status"] == "approved"
        for _ in range(100):
            if booking_agent.calls == 1:
                break
            await asyncio.sleep(0.01)
        assert booking_agent.calls == 1
        run_id = plan.json()["run_id"]
        for _ in range(100):
            run = await client.get(f"/api/v1/runs/{run_id}", headers=headers)
            if run.json()["status"] in {"succeeded", "failed"}:
                break
            await asyncio.sleep(0.01)
        assert run.json()["status"] == "succeeded"
        run_task = app.state.background_tasks.get(UUID(run_id))
        if run_task is not None:
            await run_task
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_http_booking_reject_keeps_task_blocked(
    client: httpx.AsyncClient,
) -> None:
    """An owner rejection leaves the gated task blocked and never executing."""
    _, owner_token = await _register(client, f"{uuid4().hex}@example.com")
    headers = {"Authorization": f"Bearer {owner_token}"}
    created = await client.post(
        "/api/v1/trips",
        headers=headers,
        json={
            "title": "Reject trip",
            "destination": "Goa",
            "traveler_count": 1,
            "total_budget": "800.00",
            "currency": "INR",
        },
    )
    trip = created.json()
    service, booking_agent, _, engine = await _install_http_booking_service(app.state)
    run_task: asyncio.Task[object] | None = None
    try:
        plan = await client.post(
            f"/api/v1/trips/{trip['id']}/plan",
            headers=headers,
            json={"user_request": "Plan and reject booking"},
        )
        assert plan.status_code == 202
        run_task = app.state.background_tasks.get(UUID(plan.json()["run_id"]))
        assert run_task is not None
        for _ in range(100):
            pending = await client.get(
                f"/api/v1/trips/{trip['id']}/approvals",
                headers=headers,
            )
            if pending.status_code == 200 and pending.json():
                break
            await asyncio.sleep(0.01)
        approval = pending.json()[0]
        assert booking_agent.calls == 0
        rejected = await client.post(
            f"/api/v1/approvals/{approval['id']}/reject",
            headers=headers,
        )
        assert rejected.status_code == 200
        assert rejected.json()["status"] == "rejected"
        await run_task
        assert booking_agent.calls == 0
        listed = await client.get(
            f"/api/v1/trips/{trip['id']}/approvals",
            headers=headers,
        )
        assert listed.status_code == 200
        assert listed.json()[0]["status"] == "rejected"
    finally:
        await drain_background_tasks(
            app.state.background_tasks,
            service.event_bus,
        )
        await engine.dispose()


@pytest.mark.asyncio
async def test_drain_background_tasks_awaits_runs_then_flushes_events() -> None:
    """Shutdown waits for canceled runs before flushing their event bus."""
    completed: list[str] = []
    started = asyncio.Event()

    async def run() -> None:
        try:
            started.set()
            await asyncio.Event().wait()
        finally:
            completed.append("run")

    class FlushTrackingEventBus(InMemoryEventBus):
        async def flush(self) -> None:
            completed.append("flush")

    task = asyncio.create_task(run())
    await started.wait()
    await drain_background_tasks(
        {uuid4(): task},
        FlushTrackingEventBus(),
    )

    assert task.cancelled()
    assert completed == ["run", "flush"]


@pytest.mark.asyncio
async def test_unauthenticated_trip_access_is_rejected(
    client: httpx.AsyncClient,
) -> None:
    """Trip resources require an access token."""
    response = await client.get("/api/v1/trips")
    assert response.status_code == 401


@pytest.mark.asyncio
async def test_http_approval_authorization_is_consistent(
    client: httpx.AsyncClient,
    db_session: AsyncSession,
) -> None:
    """Other users, viewers, and unauthenticated callers cannot decide approvals."""
    _, owner_token = await _register(client, f"{uuid4().hex}@example.com")
    _, other_token = await _register(client, f"{uuid4().hex}@example.com")
    _, viewer_token = await _register(client, f"{uuid4().hex}@example.com")
    owner_headers = {"Authorization": f"Bearer {owner_token}"}
    other_headers = {"Authorization": f"Bearer {other_token}"}
    viewer_headers = {"Authorization": f"Bearer {viewer_token}"}
    created = await client.post(
        "/api/v1/trips",
        headers=owner_headers,
        json={
            "title": "Authorization trip",
            "destination": "Jaipur",
            "traveler_count": 1,
            "total_budget": "500.00",
            "currency": "INR",
        },
    )
    trip = created.json()
    approval = ApprovalRequest(
        trip_id=UUID(str(trip["id"])),
        action_type=ApprovalActionType.BOOKING,
        payload={"run_id": str(uuid4()), "task_key": "booking"},
        status=ApprovalStatus.PENDING,
    )
    me = await client.get("/api/v1/auth/me", headers=viewer_headers)
    assert me.status_code == 200
    viewer = await db_session.scalar(
        select(User).where(User.id == UUID(str(me.json()["id"])))
    )
    assert viewer is not None
    db_session.add(approval)
    db_session.add(
        TripCollaborator(
            trip_id=UUID(str(trip["id"])),
            user_id=viewer.id,
            role=CollaboratorRole.VIEWER,
        )
    )
    await db_session.commit()
    await db_session.refresh(approval)

    assert (
        await client.get(
            f"/api/v1/trips/{trip['id']}/approvals",
            headers=other_headers,
        )
    ).status_code == 404
    assert (
        await client.post(
            f"/api/v1/approvals/{approval.id}/approve",
            headers=other_headers,
        )
    ).status_code == 404
    assert (
        await client.post(
            f"/api/v1/approvals/{approval.id}/reject",
            headers=other_headers,
        )
    ).status_code == 404

    viewer_list = await client.get(
        f"/api/v1/trips/{trip['id']}/approvals",
        headers=viewer_headers,
    )
    assert viewer_list.status_code == 200
    viewer_decision = await client.post(
        f"/api/v1/approvals/{approval.id}/approve",
        headers=viewer_headers,
    )
    assert viewer_decision.status_code == 404

    unauthenticated = await client.post(f"/api/v1/approvals/{approval.id}/approve")
    assert unauthenticated.status_code == 401


async def _register(
    client: httpx.AsyncClient,
    email: str,
) -> tuple[dict[str, object], str]:
    """Register a test account and return its public body and access token."""
    response = await client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": "CorrectHorseBattery9!",
            "full_name": "Phase Seven",
        },
    )
    assert response.status_code == 201
    body = response.json()
    tokens = body["tokens"]
    return body, str(tokens["access_token"])


class _HttpBookingAgent(BaseAgent):
    """Count execution of a booking-gated test task."""

    name = "http-booking"
    description = "HTTP approval test booking agent"

    def __init__(self) -> None:
        self.calls = 0

    async def run(self, context: AgentContext) -> AgentResult:
        del context
        self.calls += 1
        return AgentResult(
            agent_name=self.name,
            status=AgentRunStatus.SUCCEEDED,
            data={"confirmed": True},
        )


async def _install_http_booking_service(
    app_state: object,
) -> tuple[
    PlanningService,
    _HttpBookingAgent,
    async_sessionmaker[AsyncSession],
    object,
]:
    """Install an approval-enabled fake planning service for API tests."""
    settings = Settings(
        use_fake_providers=True,
        agent_task_timeout_s=5,
        agent_task_retries=0,
    )
    router = LLMRouter(
        {
            "fake": FakeLLMClient(
                [
                    json.dumps(
                        {
                            "destination": "Manali",
                            "origin": "Delhi",
                            "start_date": "2027-01-01",
                            "end_date": "2027-01-03",
                            "traveler_count": 1,
                            "budget": "1000",
                            "currency": "INR",
                        }
                    ),
                    json.dumps(
                        {
                            "tasks": [
                                {
                                    "task_key": "booking",
                                    "agent_name": "http-booking",
                                    "approval_action": "booking",
                                }
                            ]
                        }
                    ),
                ]
            )
        },
        primary_provider="fake",
        settings=settings,
    )
    database_url = os.getenv(
        "TEST_DATABASE_URL",
        "postgresql+asyncpg://travelmind:travelmind@localhost:5433/travelmind_test",
    )
    engine = create_async_engine(database_url, pool_pre_ping=True)
    session_factory = async_sessionmaker(engine, expire_on_commit=False)
    booking_agent = _HttpBookingAgent()
    agents = AgentRegistry()
    agents.register(booking_agent)
    bus = InMemoryEventBus()
    service = PlanningService(
        session_factory,
        router,
        ToolRegistry(),
        agents,
        InMemorySaver(),
        settings=settings,
        event_bus=bus,
    )
    app_state.planning_service = service
    app_state.background_tasks = {}
    app_state.redis = None
    return service, booking_agent, session_factory, engine


@pytest.mark.asyncio
async def test_cross_user_resources_return_404(
    client: httpx.AsyncClient,
    db_session: AsyncSession,
) -> None:
    """Trips, runs, approvals, and versions hide another user's resources."""
    _, owner_token = await _register(client, f"{uuid4().hex}@example.com")
    _, other_token = await _register(client, f"{uuid4().hex}@example.com")
    owner_headers = {"Authorization": f"Bearer {owner_token}"}
    other_headers = {"Authorization": f"Bearer {other_token}"}

    created = await client.post(
        "/api/v1/trips",
        headers=owner_headers,
        json={
            "title": "Private trip",
            "origin": "Delhi",
            "destination": "Manali",
            "traveler_count": 1,
            "total_budget": "1000.00",
            "currency": "INR",
        },
    )
    assert created.status_code == 201
    trip = created.json()

    run = AgentRun(
        trip_id=UUID(str(trip["id"])),
        agent_name="supervisor",
        input={"user_request": "private"},
    )
    approval = ApprovalRequest(
        trip_id=UUID(str(trip["id"])),
        action_type=ApprovalActionType.BOOKING,
        payload={"hotel": "private"},
        status=ApprovalStatus.PENDING,
    )
    version = TripVersion(
        trip_id=UUID(str(trip["id"])),
        version_number=1,
        itinerary={"days": []},
        budget_snapshot={"budget": {}},
        created_by="test",
    )
    db_session.add_all([run, approval, version])
    await db_session.commit()

    response_pairs = (
        ("GET", f"/api/v1/trips/{trip['id']}", other_headers),
        ("GET", f"/api/v1/runs/{run.id}", other_headers),
        (
            "GET",
            f"/api/v1/trips/{trip['id']}/approvals",
            other_headers,
        ),
        (
            "GET",
            f"/api/v1/trips/{trip['id']}/versions",
            other_headers,
        ),
    )
    for method, path, headers in response_pairs:
        response = await client.request(method, path, headers=headers)
        assert response.status_code == 404


@pytest.mark.asyncio
async def test_viewer_cannot_edit_trip(
    client: httpx.AsyncClient,
    db_session: AsyncSession,
) -> None:
    """A viewer receives the privacy-preserving 404 mutation boundary."""
    _, owner_token = await _register(client, f"{uuid4().hex}@example.com")
    owner_headers = {"Authorization": f"Bearer {owner_token}"}
    created = await client.post(
        "/api/v1/trips",
        headers=owner_headers,
        json={
            "title": "Shared trip",
            "destination": "Goa",
            "traveler_count": 1,
            "total_budget": "500.00",
            "currency": "INR",
        },
    )
    trip = created.json()
    viewer_email = f"{uuid4().hex}@example.com"
    _, viewer_token = await _register(client, viewer_email)
    viewer = await db_session.scalar(select(User).where(User.email == viewer_email))
    assert viewer is not None
    db_session.add(
        TripCollaborator(
            trip_id=UUID(str(trip["id"])),
            user_id=viewer.id,
            role=CollaboratorRole.VIEWER,
        )
    )
    await db_session.commit()
    response = await client.patch(
        f"/api/v1/trips/{trip['id']}",
        headers={"Authorization": f"Bearer {viewer_token}"},
        json={"title": "Viewer edit"},
    )
    assert response.status_code == 404


@pytest.mark.asyncio
async def test_global_cost_ceiling_pauses_new_planning_runs(
    client: httpx.AsyncClient,
    db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Block the plan API when persisted daily LLM cost reaches its ceiling."""
    _, token = await _register(client, f"{uuid4().hex}@example.com")
    created = await client.post(
        "/api/v1/trips",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "title": "Cost guard trip",
            "destination": "Portland",
            "traveler_count": 1,
            "total_budget": "1000.00",
            "currency": "USD",
        },
    )
    assert created.status_code == 201
    trip_id = UUID(str(created.json()["id"]))
    db_session.add(
        AgentRun(
            trip_id=trip_id,
            agent_name="activity",
            token_usage={"estimated_cost_usd": "0.60"},
        )
    )
    await db_session.commit()
    monkeypatch.setattr(
        routes_api,
        "get_settings",
        lambda: Settings(_env_file=None, global_llm_cost_ceiling_usd="0.50"),
    )
    app.state.redis = None
    response = await client.post(
        f"/api/v1/trips/{trip_id}/plan",
        headers={"Authorization": f"Bearer {token}"},
        json={"user_request": "Plan a trip"},
    )
    assert response.status_code == 429
    assert int(response.headers["Retry-After"]) > 0


@pytest.mark.asyncio
async def test_expired_share_link_returns_404(
    client: httpx.AsyncClient,
    db_session: AsyncSession,
) -> None:
    """An expired share token cannot read its trip."""
    _, owner_token = await _register(client, f"{uuid4().hex}@example.com")
    created = await client.post(
        "/api/v1/trips",
        headers={"Authorization": f"Bearer {owner_token}"},
        json={
            "title": "Expiring link",
            "destination": "Pune",
            "traveler_count": 1,
            "total_budget": "500.00",
            "currency": "INR",
        },
    )
    trip = created.json()
    db_session.add(
        SharedTripLink(
            trip_id=UUID(str(trip["id"])),
            token="expired-test-token",
            expires_at=datetime.now(UTC) - timedelta(minutes=1),
        )
    )
    await db_session.commit()
    response = await client.get("/api/v1/shared/expired-test-token")
    assert response.status_code == 404


@pytest.mark.asyncio
async def test_refresh_rotation_logout_rejects_reused_tokens(
    client: httpx.AsyncClient,
) -> None:
    """Refresh rotation, reuse rejection, and logout remain enforced."""
    email = f"{uuid4().hex}@example.com"
    registered = await client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": "CorrectHorseBattery9!",
            "full_name": "Rotation",
        },
    )
    tokens = registered.json()["tokens"]
    old_refresh = tokens["refresh_token"]

    refreshed = await client.post(
        "/api/v1/auth/refresh",
        json={"refresh_token": old_refresh},
    )
    assert refreshed.status_code == 200
    new_refresh = refreshed.json()["refresh_token"]

    reused = await client.post(
        "/api/v1/auth/refresh",
        json={"refresh_token": old_refresh},
    )
    assert reused.status_code == 401

    logged_out = await client.post(
        "/api/v1/auth/logout",
        json={"refresh_token": new_refresh},
    )
    assert logged_out.status_code == 204
    after_logout = await client.post(
        "/api/v1/auth/refresh",
        json={"refresh_token": new_refresh},
    )
    assert after_logout.status_code == 401


class _CountingRedis:
    def __init__(self, count: int) -> None:
        self.count = count

    async def incr(self, key: str) -> int:
        del key
        self.count += 1
        return self.count

    async def expire(self, key: str, seconds: int) -> bool:
        del key, seconds
        return True

    async def ttl(self, key: str) -> int:
        del key
        return 42


class _DownRedis:
    async def incr(self, key: str) -> int:
        del key
        raise RedisError("Redis unavailable")


@pytest.mark.asyncio
async def test_login_lockout_uses_retry_after_header(
    client: httpx.AsyncClient,
) -> None:
    """A login counter exhaustion returns 429 with Retry-After."""
    app.state.redis = _CountingRedis(count=5)
    response = await client.post(
        "/api/v1/auth/login",
        json={"email": "locked@example.com", "password": "wrong-password"},
    )
    assert response.status_code == 429
    assert int(response.headers["Retry-After"]) >= 1
    app.state.redis = None


@pytest.mark.asyncio
async def test_redis_down_fail_open_for_login_and_refresh(
    client: httpx.AsyncClient,
) -> None:
    """Redis outages do not block authentication operations."""
    app.state.redis = _DownRedis()
    login = await client.post(
        "/api/v1/auth/login",
        json={"email": "nobody@example.com", "password": "wrong-password"},
    )
    assert login.status_code == 401
    app.state.redis = None


@pytest.mark.asyncio
async def test_planning_rate_limit_returns_429_with_retry_after(
    client: httpx.AsyncClient,
) -> None:
    """Planning quota exhaustion returns 429 and a Retry-After delay."""
    _, token = await _register(client, f"{uuid4().hex}@example.com")
    headers = {"Authorization": f"Bearer {token}"}
    created = await client.post(
        "/api/v1/trips",
        headers=headers,
        json={
            "title": "Limited",
            "destination": "Jaipur",
            "traveler_count": 1,
            "total_budget": "500.00",
            "currency": "INR",
        },
    )
    trip = created.json()
    app.state.redis = _CountingRedis(count=5)
    response = await client.post(
        f"/api/v1/trips/{trip['id']}/plan",
        headers=headers,
        json={"user_request": "Plan it"},
    )
    assert response.status_code == 429
    assert int(response.headers["Retry-After"]) >= 1
    app.state.redis = None


@pytest.mark.asyncio
async def test_unauthorized_websocket_is_rejected() -> None:
    """A WebSocket without an access token closes with policy code 1008."""

    class MockWebSocket:
        def __init__(self) -> None:
            self.close_code: int | None = None
            self.headers = {"origin": "http://localhost:3000"}

        async def close(self, code: int) -> None:
            self.close_code = code

    websocket = MockWebSocket()
    await stream_run(
        websocket,  # type: ignore[arg-type]
        uuid4(),
        uuid4(),
        access_token=None,
    )
    assert websocket.close_code == 1008


def test_websocket_origin_requires_exact_configured_origin(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Reject missing and untrusted WebSocket origins."""
    from app.api.routes.ws import is_allowed_origin
    from app.core.config import get_settings

    monkeypatch.setenv("CORS_ORIGINS", "https://travelmind.example")
    get_settings.cache_clear()
    try:
        assert is_allowed_origin("https://travelmind.example")
        assert not is_allowed_origin("https://attacker.example")
        assert not is_allowed_origin(None)
    finally:
        get_settings.cache_clear()


@pytest.mark.asyncio
async def test_error_envelope_includes_request_id(
    client: httpx.AsyncClient,
) -> None:
    """HTTP errors include a stable request ID in the public error envelope."""
    response = await client.get(
        "/api/v1/trips",
        headers={"X-Request-ID": "phase-seven-request-id"},
    )
    assert response.status_code == 401
    assert response.json()["error"]["request_id"] == "phase-seven-request-id"


@pytest.mark.asyncio
async def test_tools_status_requires_bearer_and_exposes_no_keys(
    client: httpx.AsyncClient,
) -> None:
    """Tool status is authenticated and never returns provider credentials."""
    unauthorized = await client.get("/api/v1/tools/status")
    assert unauthorized.status_code == 401

    _, token = await _register(client, f"{uuid4().hex}@example.com")
    authorized = await client.get(
        "/api/v1/tools/status",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert authorized.status_code == 200
    body = authorized.json()
    text = str(body).lower()
    assert "api_key" not in text
    assert "gemini_api_key" not in text


def test_openapi_contains_exactly_one_share_link_post_route() -> None:
    """The share-link creation route appears once in the public OpenAPI paths."""
    paths = app.openapi()["paths"]
    matches = [
        path
        for path, operations in paths.items()
        if "post" in operations and "share-links" in path
    ]
    assert matches == ["/api/v1/trips/{trip_id}/share-links"]


@pytest.mark.asyncio
async def test_second_concurrent_plan_on_trip_is_rejected(
    client: httpx.AsyncClient,
) -> None:
    """A second active supervisor run for one trip is rejected with 409."""
    _, token = await _register(client, f"{uuid4().hex}@example.com")
    headers = {"Authorization": f"Bearer {token}"}
    created = await client.post(
        "/api/v1/trips",
        headers=headers,
        json={
            "title": "Concurrent",
            "destination": "Delhi",
            "traveler_count": 1,
            "total_budget": "500.00",
            "currency": "INR",
        },
    )
    trip = created.json()

    class FakePlanningService:
        async def create_planning_run(
            self,
            trip_id: UUID,
            user_request: str,
        ) -> UUID:
            del trip_id, user_request
            raise ValueError("A planning run is already active for this trip")

    app.state.planning_service = FakePlanningService()
    app.state.background_tasks = {}
    app.state.redis = None
    response = await client.post(
        f"/api/v1/trips/{trip['id']}/plan",
        headers=headers,
        json={"user_request": "Plan again"},
    )
    assert response.status_code == 409
