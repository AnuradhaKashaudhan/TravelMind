"""Pure and PostgreSQL-backed Phase 8 replanning tests."""

import asyncio
import json
from collections.abc import AsyncIterator
from datetime import date
from decimal import Decimal
from uuid import UUID, uuid4

import httpx
import pytest
import pytest_asyncio
from langgraph.checkpoint.memory import InMemorySaver
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.agents.itinerary import preserve_replaced_activity
from app.agents.registry import build_default_agent_registry
from app.core.config import Settings
from app.db.session import get_db
from app.llm.fake import FakeLLMClient
from app.llm.router import LLMRouter
from app.main import app
from app.models.enums import (
    AgentRunStatus,
    CollaboratorRole,
    TripStatus,
    VersionChangeType,
)
from app.models.execution import AgentRun
from app.models.sharing import TripCollaborator
from app.models.trip import Trip, TripVersion
from app.orchestration.agent_base import AgentContext, AgentRegistry, BaseAgent
from app.orchestration.events import EventType, InMemoryEventBus
from app.schemas.agent_io import (
    AgentResult,
    BudgetReport,
    ItineraryItemPlan,
    ItineraryPlan,
    SupervisorPlan,
    TaskSpec,
    TripRequirements,
    ValidationReport,
)
from app.services.planning_service import PlanningService
from app.services.replanning_service import (
    ChangeDates,
    ChangeDestination,
    ExcludePlace,
    ReduceBudget,
    ReplaceActivity,
    ReplanningService,
    analyze_impact,
)
from app.tools.fake import build_fake_tool_registry
from app.tools.registry import ToolRegistry


@pytest_asyncio.fixture
async def client(db_session: AsyncSession) -> AsyncIterator[httpx.AsyncClient]:
    """Create an API client using the real PostgreSQL fixture session."""

    async def override_db() -> AsyncIterator[AsyncSession]:
        yield db_session

    app.dependency_overrides[get_db] = override_db
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as api:
        yield api
    app.dependency_overrides.clear()


def test_reduce_budget_impact_reruns_budget_itinerary_validation() -> None:
    impact = analyze_impact(
        ReduceBudget(percent=Decimal("20")),
        current_itinerary={
            "days": [
                {"day_number": 1, "items": []},
                {"day_number": 2, "items": []},
            ]
        },
    )
    assert impact.rerun == ["budget", "itinerary", "validation"]
    assert impact.affected_days == [1, 2]
    assert impact.reused == [
        "accommodation",
        "activity",
        "destination",
        "local_intelligence",
        "transport",
        "weather",
    ]


def test_replace_activity_impact_reruns_activity_itinerary_budget_validation() -> None:
    impact = analyze_impact(
        ReplaceActivity(item_id="activity-1", replacement="Museum")
    )
    assert impact.rerun == ["activity", "budget", "itinerary", "validation"]
    assert "destination" in impact.reused
    assert "transport" in impact.reused


def test_replace_activity_preserves_untouched_days_and_unrelated_items() -> None:
    original = ItineraryPlan.model_validate(
        {
            "days": [
                {
                    "day_number": 1,
                    "date": "2027-01-01",
                    "items": [
                        {
                            "id": "00000000-0000-0000-0000-000000000001",
                            "item_type": "activity",
                            "title": "Old Activity",
                            "start_time": "10:00:00",
                            "end_time": "11:00:00",
                            "metadata": {"duration_minutes": 60},
                        },
                        {
                            "id": "00000000-0000-0000-0000-000000000002",
                            "item_type": "activity",
                            "title": "Unrelated Activity",
                            "start_time": "11:15:00",
                            "end_time": "12:15:00",
                            "place_id": "00000000-0000-0000-0000-000000000012",
                        },
                        {
                            "id": "00000000-0000-0000-0000-000000000003",
                            "item_type": "activity",
                            "title": "Later Activity",
                            "start_time": "12:30:00",
                            "end_time": "13:30:00",
                        },
                    ],
                },
                {
                    "day_number": 2,
                    "date": "2027-01-02",
                    "items": [
                        {
                            "id": "00000000-0000-0000-0000-000000000004",
                            "item_type": "activity",
                            "title": "Day Two Activity",
                            "start_time": "10:00:00",
                            "end_time": "11:00:00",
                        }
                    ],
                },
                {
                    "day_number": 3,
                    "date": "2027-01-03",
                    "items": [
                        {
                            "id": "00000000-0000-0000-0000-000000000005",
                            "item_type": "activity",
                            "title": "Day Three Activity",
                            "start_time": "10:00:00",
                            "end_time": "11:00:00",
                        }
                    ],
                },
            ]
        }
    )
    replacement = ItineraryItemPlan(
        item_type="activity",
        title="Replacement Activity",
        start_time="09:00",
        end_time="10:30",
        estimated_cost=Decimal("25.00"),
        verified=True,
        metadata={"duration_minutes": 90},
    )
    regenerated = ItineraryPlan(
        days=[
            original.days[0].model_copy(update={"items": [replacement]}),
            original.days[1].model_copy(update={"items": []}),
            original.days[2].model_copy(update={"items": []}),
        ]
    )

    updated = preserve_replaced_activity(
        original,
        regenerated,
        [replacement],
        remove_title="Old Activity",
        replacement="Replacement Activity",
    )

    assert updated.days[1:] == original.days[1:]
    first_day = updated.days[0]
    assert [item.title for item in first_day.items] == [
        "Replacement Activity",
        "Unrelated Activity",
        "Later Activity",
    ]
    assert first_day.items[0].id == original.days[0].items[0].id
    assert first_day.items[0].estimated_cost == Decimal("25.00")
    assert str(first_day.items[1].place_id) == "00000000-0000-0000-0000-000000000012"
    assert first_day.items[1].start_time.isoformat() == "11:30:00"
    assert first_day.items[2].start_time.isoformat() == "12:30:00"


_TASK_DEPENDENCIES = {
    "destination": [],
    "transport": ["destination"],
    "accommodation": ["destination"],
    "weather": ["destination"],
    "activity": ["destination"],
    "local_intelligence": ["destination"],
    "budget": ["transport", "accommodation", "activity"],
    "itinerary": [
        "destination",
        "transport",
        "accommodation",
        "weather",
        "activity",
        "local_intelligence",
    ],
    "validation": ["itinerary", "budget"],
}


def _initial_itinerary() -> ItineraryPlan:
    """Build a stable three-day saved itinerary for service integration tests."""
    return ItineraryPlan.model_validate(
        {
            "days": [
                {
                    "day_number": index,
                    "date": f"2027-01-0{index}",
                    "summary": f"Day {index}",
                    "items": [
                        {
                            "item_type": "activity",
                            "title": f"Activity {index}",
                            "start_time": "10:00:00",
                            "end_time": "11:00:00",
                            "place_id": f"place-{index}",
                            "verified": True,
                        }
                    ],
                }
                for index in range(1, 4)
            ]
        }
    )


def _budget_report(total_budget: Decimal) -> BudgetReport:
    """Build a valid deterministic budget for replan task results."""
    return BudgetReport(
        currency="USD",
        total_budget=total_budget,
        total_allocated=total_budget,
        total_estimated=Decimal("700.00"),
        over_budget=False,
    )


class _ReplanAgent(BaseAgent):
    """Record actual task execution and return stable fake result payloads."""

    def __init__(
        self,
        name: str,
        calls: list[str],
        *,
        itinerary: ItineraryPlan,
        wait_for: asyncio.Event | None = None,
    ) -> None:
        self.name = name
        self.description = f"Test {name} agent"
        self.calls = calls
        self.itinerary = itinerary
        self.wait_for = wait_for

    async def run(self, context: AgentContext) -> AgentResult:
        self.calls.append(self.name)
        if self.wait_for is not None and self.name == "budget":
            await self.wait_for.wait()
        if self.name == "budget":
            budget = context.state["requirements"].budget or Decimal("800")
            data = _budget_report(budget)
            payload = data.model_dump(mode="json")
        elif self.name == "itinerary":
            payload = self.itinerary.model_dump(mode="json")
        elif self.name == "validation":
            payload = ValidationReport(passed=True).model_dump(mode="json")
        else:
            payload = {"name": self.name}
        return AgentResult(
            agent_name=self.name,
            status=AgentRunStatus.SUCCEEDED,
            data=payload,
        )


async def _install_replan_service(
    client: httpx.AsyncClient,
    db_session: AsyncSession,
    *,
    block_budget: asyncio.Event | None = None,
) -> tuple[UUID, str, ReplanningService, InMemoryEventBus, list[str], UUID]:
    """Seed a real trip history and attach fake-provider service components."""
    registered = await client.post(
        "/api/v1/auth/register",
        json={
            "email": f"{uuid4().hex}@example.com",
            "password": "CorrectHorseBattery9!",
            "full_name": "Replan Test",
        },
    )
    assert registered.status_code == 201
    user_id = UUID(registered.json()["user"]["id"])
    token = registered.json()["tokens"]["access_token"]
    headers = {"Authorization": f"Bearer {token}"}
    trip_response = await client.post(
        "/api/v1/trips",
        headers=headers,
        json={
            "title": "Replan integration trip",
            "origin": "Delhi",
            "destination": "Manali",
            "start_date": "2027-01-01",
            "end_date": "2027-01-03",
            "traveler_count": 1,
            "total_budget": "1000.00",
            "currency": "USD",
        },
    )
    assert trip_response.status_code == 201
    trip_id = UUID(trip_response.json()["id"])
    itinerary = _initial_itinerary()
    requirements = TripRequirements(
        origin="Delhi",
        destination="Manali",
        start_date=date(2027, 1, 1),
        end_date=date(2027, 1, 3),
        traveler_count=1,
        budget=Decimal("1000.00"),
        currency="USD",
    )
    plan = SupervisorPlan(
        tasks=[
            TaskSpec(
                task_key=key,
                agent_name=key,
                depends_on=dependencies,
            )
            for key, dependencies in _TASK_DEPENDENCIES.items()
        ]
    )
    previous_results = {
        task.task_key: AgentResult(
            agent_name=task.agent_name,
            status=AgentRunStatus.SUCCEEDED,
            data=(
                _budget_report(Decimal("1000.00")).model_dump(mode="json")
                if task.task_key == "budget"
                else itinerary.model_dump(mode="json")
                if task.task_key == "itinerary"
                else ValidationReport(passed=True).model_dump(mode="json")
                if task.task_key == "validation"
                else {"name": task.task_key}
            ),
        ).model_dump(mode="json")
        for task in plan.tasks
    }
    root = AgentRun(
        trip_id=trip_id,
        agent_name="supervisor",
        status=AgentRunStatus.SUCCEEDED,
        input={"user_request": "Plan a three-day trip"},
        output={
            "state": {
                "plan": plan.model_dump(mode="json"),
                "requirements": requirements.model_dump(mode="json"),
                "results": previous_results,
            }
        },
    )
    db_session.add(root)
    await db_session.flush()
    db_session.add(
        TripVersion(
            trip_id=trip_id,
            version_number=1,
            itinerary=itinerary.model_dump(mode="json"),
            budget_snapshot={
                "budget": _budget_report(Decimal("1000.00")).model_dump(mode="json"),
                "validation": ValidationReport(passed=True).model_dump(mode="json"),
            },
            change_reason="Initial plan",
            created_by="test",
            source_run_id=root.id,
            change_type=VersionChangeType.INITIAL,
        )
    )
    trip = await db_session.get(Trip, trip_id)
    assert trip is not None
    trip.status = TripStatus.PLANNED
    await db_session.commit()

    assert db_session.bind is not None
    session_factory = async_sessionmaker(db_session.bind, expire_on_commit=False)
    settings = Settings(_env_file=None, use_fake_providers=True)
    router = LLMRouter(
        {"fake": FakeLLMClient()},
        primary_provider="fake",
        settings=settings,
    )
    calls: list[str] = []
    agents = AgentRegistry()
    for name in _TASK_DEPENDENCIES:
        agents.register(
            _ReplanAgent(
                name,
                calls,
                itinerary=itinerary,
                wait_for=block_budget if name == "budget" else None,
            )
        )
    events = InMemoryEventBus()
    planning = PlanningService(
        session_factory,
        router,
        ToolRegistry(),
        agents,
        InMemorySaver(),
        event_bus=events,
        settings=settings,
    )
    replanning = ReplanningService(session_factory, events, planning)
    app.state.planning_service = planning
    app.state.replanning_service = replanning
    app.state.background_tasks = {}
    return trip_id, token, replanning, events, calls, user_id


def _session_factory_for(
    db_session: AsyncSession,
) -> async_sessionmaker[AsyncSession]:
    """Create independent service/test sessions over the fixture engine."""
    assert db_session.bind is not None
    return async_sessionmaker(db_session.bind, expire_on_commit=False)


@pytest.mark.asyncio
async def test_fake_planning_api_returns_rich_grounded_itinerary(
    client: httpx.AsyncClient,
    db_session: AsyncSession,
) -> None:
    """The public planning API returns grounded fake places and trip logistics."""
    registered = await client.post(
        "/api/v1/auth/register",
        json={
            "email": f"{uuid4().hex}@example.com",
            "password": "CorrectHorseBattery9!",
            "full_name": "Fake Planning Test",
        },
    )
    token = registered.json()["tokens"]["access_token"]
    headers = {"Authorization": f"Bearer {token}"}
    trip_response = await client.post(
        "/api/v1/trips",
        headers=headers,
        json={
            "title": "Fake itinerary",
            "origin": "Delhi",
            "destination": "Manali",
            "start_date": "2027-01-01",
            "end_date": "2027-01-03",
            "traveler_count": 1,
            "total_budget": "1000.00",
            "currency": "INR",
        },
    )
    assert trip_response.status_code == 201
    trip_id = UUID(trip_response.json()["id"])
    dependencies = _TASK_DEPENDENCIES
    responses = [
        json.dumps(
            {
                "destination": "Manali",
                "origin": "Delhi",
                "start_date": "2027-01-01",
                "end_date": "2027-01-03",
                "traveler_count": 1,
                "budget": "1000.00",
                "currency": "INR",
            }
        ),
        json.dumps(
            {
                "rationale": "Run research before deterministic planning.",
                "tasks": [
                    {
                        "task_key": key,
                        "agent_name": key,
                        "depends_on": parents,
                    }
                    for key, parents in dependencies.items()
                ],
            }
        ),
    ]
    settings = Settings(
        _env_file=None,
        use_fake_providers=True,
        agent_task_timeout_s=20,
        agent_task_retries=0,
    )
    router = LLMRouter(
        {"fake": FakeLLMClient(responses)},
        primary_provider="fake",
        settings=settings,
    )
    tools = build_fake_tool_registry(settings)
    events = InMemoryEventBus()
    assert db_session.bind is not None
    session_factory = async_sessionmaker(db_session.bind, expire_on_commit=False)
    planning = PlanningService(
        session_factory,
        router,
        tools,
        build_default_agent_registry(settings, router, tools),
        InMemorySaver(),
        event_bus=events,
        settings=settings,
    )
    app.state.planning_service = planning
    app.state.memory_service = planning.memory_service
    app.state.event_bus = events
    app.state.background_tasks = {}
    app.state.redis = None

    started = await client.post(
        f"/api/v1/trips/{trip_id}/plan",
        headers=headers,
        json={"user_request": "Plan a grounded three-day Manali trip."},
    )
    assert started.status_code == 202
    run_id = UUID(started.json()["run_id"])
    await app.state.background_tasks[run_id]
    run = await client.get(f"/api/v1/runs/{run_id}", headers=headers)
    assert run.status_code == 200
    assert run.json()["status"] == "succeeded"
    destination_data = run.json()["task_states"]["destination"]["result"]["data"]
    assert destination_data["latitude"] == pytest.approx(32.2396)
    assert destination_data["longitude"] == pytest.approx(77.1887)
    assert any(
        place["verified"]
        for place in destination_data["popular_attractions"]
    )
    accommodation_data = run.json()["task_states"]["accommodation"]["result"]["data"]
    assert accommodation_data["options"][0]["is_estimate"] is True

    version_response = await client.get(
        f"/api/v1/trips/{trip_id}/versions/1",
        headers=headers,
    )
    assert version_response.status_code == 200
    itinerary = version_response.json()["itinerary"]
    assert len(itinerary["days"]) == 3
    items = [item for day in itinerary["days"] for item in day["items"]]
    activities = [item for item in items if item["item_type"] == "activity"]
    assert activities
    assert any(item["verified"] and item["place_id"] for item in activities)
    assert any(item["latitude"] is not None for item in activities)
    titles = {item["title"] for item in items}
    assert {
        "Arrival transport",
        "Departure transport",
    } <= titles
    assert any(title.startswith("Check-in: ") for title in titles)
    assert any(title.startswith("Check-out: ") for title in titles)
    assert any(event.event_type == EventType.RUN_COMPLETED for event in events.events)


@pytest.mark.asyncio
async def test_reduce_budget_api_runs_only_affected_tasks_and_preserves_days(
    client: httpx.AsyncClient,
    db_session: AsyncSession,
) -> None:
    """Budget replans execute only affected tasks and persist immutable v2."""
    trip_id, token, _, events, calls, _ = await _install_replan_service(
        client, db_session
    )
    headers = {"Authorization": f"Bearer {token}"}

    preview = await client.post(
        f"/api/v1/trips/{trip_id}/replan/preview",
        headers=headers,
        json={"kind": "reduce_budget", "percent": "20"},
    )
    assert preview.status_code == 200
    assert preview.json()["rerun"] == ["budget", "itinerary", "validation"]
    async with _session_factory_for(db_session)() as session:
        run_count_before = await session.scalar(
            select(func.count()).select_from(AgentRun).where(
                AgentRun.trip_id == trip_id
            )
        )
        version_count_before = await session.scalar(
            select(func.count()).select_from(TripVersion).where(
                TripVersion.trip_id == trip_id
            )
        )
    assert run_count_before == 1
    assert version_count_before == 1

    response = await client.post(
        f"/api/v1/trips/{trip_id}/replan",
        headers=headers,
        json={"kind": "reduce_budget", "percent": "20"},
    )
    assert response.status_code == 202
    run_id = UUID(response.json()["run_id"])
    await app.state.background_tasks[run_id]
    assert set(calls) == {"budget", "itinerary", "validation"}
    started = {
        event.task_key
        for event in events.events
        if event.event_type == EventType.TASK_STARTED
    }
    assert started == {"budget", "itinerary", "validation"}
    for task_key in started:
        assert sum(
            event.event_type == EventType.TASK_STARTED
            and event.task_key == task_key
            for event in events.events
        ) == 1
        assert sum(
            event.event_type == EventType.TASK_SUCCEEDED
            and event.task_key == task_key
            for event in events.events
        ) == 1
    assert any(
        event.event_type == EventType.REPLAN_IMPACT_COMPUTED
        and event.payload["rerun"] == ["budget", "itinerary", "validation"]
        and event.payload["reused"]
        for event in events.events
    )

    async with _session_factory_for(db_session)() as session:
        children = (
            await session.execute(
                select(AgentRun.agent_name, AgentRun.status).where(
                    AgentRun.supervisor_run_id == run_id
                )
            )
        ).all()
        versions = list(
            await session.scalars(
                select(TripVersion)
                .where(TripVersion.trip_id == trip_id)
                .order_by(TripVersion.version_number)
            )
        )
    assert {name for name, _status in children} == {
        "budget",
        "itinerary",
        "validation",
    }
    assert all(status == AgentRunStatus.SUCCEEDED for _name, status in children)
    assert len(versions) == 2
    assert versions[1].change_reason == "replan: reduce_budget"
    assert versions[1].itinerary["days"] == versions[0].itinerary["days"]


@pytest.mark.asyncio
async def test_demo_replan_payloads_work_through_api_for_planned_trip(
    client: httpx.AsyncClient,
    db_session: AsyncSession,
) -> None:
    """The demo's preview, replan, replacement, diff, and restore requests work."""
    trip_id, token, _, _, _, _ = await _install_replan_service(client, db_session)
    headers = {"Authorization": f"Bearer {token}"}
    reduce_payload = {"kind": "reduce_budget", "percent": "20"}
    preview = await client.post(
        f"/api/v1/trips/{trip_id}/replan/preview",
        headers=headers,
        json=reduce_payload,
    )
    assert preview.status_code == 200
    assert preview.json()["rerun"] == ["budget", "itinerary", "validation"]
    assert preview.json()["reused"]

    reduced = await client.post(
        f"/api/v1/trips/{trip_id}/replan",
        headers=headers,
        json=reduce_payload,
    )
    assert reduced.status_code == 202
    assert {"run_id", "trip_id", "status", "impact"} <= reduced.json().keys()
    reduce_run_id = UUID(reduced.json()["run_id"])
    reduce_task = app.state.background_tasks.get(reduce_run_id)
    if reduce_task is not None:
        await reduce_task

    v1_response = await client.get(
        f"/api/v1/trips/{trip_id}/versions/1",
        headers=headers,
    )
    v2_response = await client.get(
        f"/api/v1/trips/{trip_id}/versions/2",
        headers=headers,
    )
    diff_v1_v2 = await client.get(
        f"/api/v1/trips/{trip_id}/versions/1/diff/2",
        headers=headers,
    )
    assert v1_response.status_code == v2_response.status_code == 200
    assert diff_v1_v2.status_code == 200
    assert diff_v1_v2.json()["from_version"] == 1
    assert diff_v1_v2.json()["to_version"] == 2
    assert "cost_delta" in diff_v1_v2.json()

    replace_payload = {
        "kind": "replace_activity",
        "item_id": "Activity 1",
        "replacement": "Manali Nature Park",
    }
    replace_preview = await client.post(
        f"/api/v1/trips/{trip_id}/replan/preview",
        headers=headers,
        json=replace_payload,
    )
    assert replace_preview.status_code == 200
    assert replace_preview.json()["rerun"] == [
        "activity",
        "budget",
        "itinerary",
        "validation",
    ]
    assert replace_preview.json()["reused"]
    assert replace_preview.json()["affected_days"] == [1]

    replaced = await client.post(
        f"/api/v1/trips/{trip_id}/replan",
        headers=headers,
        json=replace_payload,
    )
    assert replaced.status_code == 202
    replace_run_id = UUID(replaced.json()["run_id"])
    replace_task = app.state.background_tasks.get(replace_run_id)
    if replace_task is not None:
        await replace_task

    diff_v2_v3 = await client.get(
        f"/api/v1/trips/{trip_id}/versions/2/diff/3",
        headers=headers,
    )
    assert diff_v2_v3.status_code == 200
    assert diff_v2_v3.json()["from_version"] == 2
    assert diff_v2_v3.json()["to_version"] == 3

    restored = await client.post(
        f"/api/v1/trips/{trip_id}/versions/1/restore",
        headers=headers,
    )
    assert restored.status_code == 201
    assert restored.json()["version_number"] == 4
    assert restored.json()["change_reason"] == "Restored from version 1"
    v1_after_restore = await client.get(
        f"/api/v1/trips/{trip_id}/versions/1",
        headers=headers,
    )
    v2_after_restore = await client.get(
        f"/api/v1/trips/{trip_id}/versions/2",
        headers=headers,
    )
    assert v1_after_restore.status_code == v2_after_restore.status_code == 200
    for key in ("itinerary", "budget", "validation"):
        assert v1_after_restore.json()[key] == v1_response.json()[key]
        assert v2_after_restore.json()[key] == v2_response.json()[key]


@pytest.mark.asyncio
async def test_replan_endpoints_reject_trip_without_successful_plan(
    client: httpx.AsyncClient,
    db_session: AsyncSession,
) -> None:
    """Unfinished trips receive a conflict instead of an internal server error."""
    registered = await client.post(
        "/api/v1/auth/register",
        json={
            "email": f"{uuid4().hex}@example.com",
            "password": "CorrectHorseBattery9!",
            "full_name": "Unplanned Replan Test",
        },
    )
    assert registered.status_code == 201
    token = registered.json()["tokens"]["access_token"]
    headers = {"Authorization": f"Bearer {token}"}
    trip_response = await client.post(
        "/api/v1/trips",
        headers=headers,
        json={
            "title": "Unplanned trip",
            "origin": "Delhi",
            "destination": "Manali",
            "traveler_count": 1,
            "total_budget": "1000.00",
            "currency": "USD",
        },
    )
    assert trip_response.status_code == 201
    trip_id = trip_response.json()["id"]

    session_factory = _session_factory_for(db_session)
    settings = Settings(_env_file=None, use_fake_providers=True)
    event_bus = InMemoryEventBus()
    planning = PlanningService(
        session_factory,
        LLMRouter(
            {"fake": FakeLLMClient()},
            primary_provider="fake",
            settings=settings,
        ),
        ToolRegistry(),
        AgentRegistry(),
        InMemorySaver(),
        settings=settings,
        event_bus=event_bus,
    )
    app.state.replanning_service = ReplanningService(
        session_factory,
        event_bus,
        planning,
    )
    app.state.background_tasks = {}
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app, raise_app_exceptions=False),
        base_url="http://test",
    ) as api:
        preview = await api.post(
            f"/api/v1/trips/{trip_id}/replan/preview",
            headers=headers,
            json={"kind": "reduce_budget", "percent": "20"},
        )
        replan = await api.post(
            f"/api/v1/trips/{trip_id}/replan",
            headers=headers,
            json={"kind": "reduce_budget", "percent": "20"},
        )

    assert preview.status_code == 409
    assert replan.status_code == 409


@pytest.mark.asyncio
async def test_preview_has_no_side_effects_and_weather_check_is_propose_only(
    client: httpx.AsyncClient,
    db_session: AsyncSession,
) -> None:
    """Preview and weather check do not create runs or versions."""
    trip_id, token, _, _, _, _ = await _install_replan_service(client, db_session)
    headers = {"Authorization": f"Bearer {token}"}
    preview = await client.post(
        f"/api/v1/trips/{trip_id}/replan/preview",
        headers=headers,
        json={"kind": "reduce_budget", "percent": "10"},
    )
    weather = await client.post(
        f"/api/v1/trips/{trip_id}/weather-check",
        headers=headers,
    )
    assert preview.status_code == 200
    assert weather.status_code == 200
    assert weather.json()["proposed"] is True
    assert weather.json()["applied"] is False
    async with _session_factory_for(db_session)() as session:
        assert await session.scalar(
            select(func.count()).select_from(AgentRun).where(
                AgentRun.trip_id == trip_id
            )
        ) == 1
        assert await session.scalar(
            select(func.count()).select_from(TripVersion).where(
                TripVersion.trip_id == trip_id
            )
        ) == 1


@pytest.mark.asyncio
async def test_second_concurrent_replan_is_rejected(
    client: httpx.AsyncClient,
    db_session: AsyncSession,
) -> None:
    """A second replan is rejected while the first run remains active."""
    release_budget = asyncio.Event()
    trip_id, token, _, _, _, _ = await _install_replan_service(
        client,
        db_session,
        block_budget=release_budget,
    )
    headers = {"Authorization": f"Bearer {token}"}
    first = await client.post(
        f"/api/v1/trips/{trip_id}/replan",
        headers=headers,
        json={"kind": "reduce_budget", "percent": "20"},
    )
    assert first.status_code == 202
    run_id = UUID(first.json()["run_id"])
    second = await client.post(
        f"/api/v1/trips/{trip_id}/replan",
        headers=headers,
        json={"kind": "reduce_budget", "percent": "10"},
    )
    release_budget.set()
    await app.state.background_tasks[run_id]
    assert second.status_code == 409


@pytest.mark.asyncio
async def test_replan_cross_user_404_and_viewer_forbidden(
    client: httpx.AsyncClient,
    db_session: AsyncSession,
) -> None:
    """Replan mutations hide foreign trips and reject read-only viewers."""
    trip_id, owner_token, _, _, _, owner_id = await _install_replan_service(
        client, db_session
    )
    viewer_response = await client.post(
        "/api/v1/auth/register",
        json={
            "email": f"{uuid4().hex}@example.com",
            "password": "CorrectHorseBattery9!",
            "full_name": "Viewer",
        },
    )
    outsider_response = await client.post(
        "/api/v1/auth/register",
        json={
            "email": f"{uuid4().hex}@example.com",
            "password": "CorrectHorseBattery9!",
            "full_name": "Outsider",
        },
    )
    viewer_id = UUID(viewer_response.json()["user"]["id"])
    viewer_token = viewer_response.json()["tokens"]["access_token"]
    outsider_token = outsider_response.json()["tokens"]["access_token"]
    db_session.add(
        TripCollaborator(
            trip_id=trip_id,
            user_id=viewer_id,
            role=CollaboratorRole.VIEWER,
        )
    )
    await db_session.commit()
    assert owner_id != viewer_id
    payload = {"kind": "reduce_budget", "percent": "20"}
    viewer = await client.post(
        f"/api/v1/trips/{trip_id}/replan",
        headers={"Authorization": f"Bearer {viewer_token}"},
        json=payload,
    )
    outsider = await client.post(
        f"/api/v1/trips/{trip_id}/replan",
        headers={"Authorization": f"Bearer {outsider_token}"},
        json=payload,
    )
    assert viewer.status_code == 404
    assert outsider.status_code == 404


def test_change_dates_impact_reuses_only_unaffected_research() -> None:
    impact = analyze_impact(
        ChangeDates(start_date=date(2027, 2, 1), end_date=date(2027, 2, 3))
    )
    assert impact.rerun == sorted(
        [
            "destination",
            "transport",
            "accommodation",
            "weather",
            "activity",
            "local_intelligence",
            "budget",
            "itinerary",
            "validation",
        ]
    )
    assert impact.reused == []


def test_change_destination_impact_reruns_every_task() -> None:
    impact = analyze_impact(ChangeDestination(destination="Goa"))
    assert len(impact.rerun) == 9
    assert impact.reused == []


def test_exclude_place_impact_matches_activity_replanning() -> None:
    impact = analyze_impact(ExcludePlace(place_id="place-1"))
    assert impact.rerun == ["activity", "budget", "itinerary", "validation"]
