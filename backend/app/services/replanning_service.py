"""Partial replanning impact analysis and version execution."""

from __future__ import annotations

import asyncio
from copy import deepcopy
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import TYPE_CHECKING, Any, Literal
from uuid import UUID

import structlog
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.db.repositories.versions import TripVersionRepository
from app.models.enums import AgentRunStatus, TripStatus, VersionChangeType
from app.models.execution import AgentRun
from app.models.trip import Trip, TripVersion
from app.orchestration.events import EventBus, EventType, WorkflowEvent
from app.orchestration.state import PlanningState, TaskExecutionState
from app.orchestration.task_graph import affected_downstream
from app.schemas.agent_io import (
    AgentResult,
    ItineraryPlan,
    SupervisorPlan,
    TaskSpec,
    TripRequirements,
)

if TYPE_CHECKING:
    from app.services.planning_service import PlanningService

logger = structlog.get_logger(__name__)

NINE_TASKS = {
    "destination",
    "transport",
    "accommodation",
    "weather",
    "activity",
    "local_intelligence",
    "budget",
    "itinerary",
    "validation",
}


class ReduceBudget(BaseModel):
    """Reduce a trip budget by percent or an absolute amount."""

    model_config = ConfigDict(extra="forbid")
    kind: Literal["reduce_budget"] = "reduce_budget"
    percent: Decimal | None = Field(default=None, gt=0, lt=100)
    amount: Decimal | None = Field(default=None, gt=0)

    @model_validator(mode="after")
    def exactly_one_amount(self) -> ReduceBudget:
        """Require exactly one of percent or absolute amount."""
        if (self.percent is None) == (self.amount is None):
            raise ValueError("Specify exactly one of percent or amount")
        return self


class ChangeDates(BaseModel):
    """Date-window change."""

    model_config = ConfigDict(extra="forbid")
    kind: Literal["change_dates"] = "change_dates"
    start_date: date
    end_date: date

    @model_validator(mode="after")
    def ordered(self) -> ChangeDates:
        """Ensure date ordering."""
        if self.end_date < self.start_date:
            raise ValueError("end_date must be on or after start_date")
        return self


class ChangeDestination(BaseModel):
    """Destination replacement change."""

    model_config = ConfigDict(extra="forbid")
    kind: Literal["change_destination"] = "change_destination"
    destination: str = Field(min_length=1, max_length=255)


class ReplaceActivity(BaseModel):
    """Replace one itinerary item with another candidate."""

    model_config = ConfigDict(extra="forbid")
    kind: Literal["replace_activity"] = "replace_activity"
    item_id: str = Field(min_length=1)
    replacement: str = Field(min_length=1)


class ExcludePlace(BaseModel):
    """Exclude a place by stable place ID."""

    model_config = ConfigDict(extra="forbid")
    kind: Literal["exclude_place"] = "exclude_place"
    place_id: str = Field(min_length=1)


class ChangePreferences(BaseModel):
    """User preference update change."""

    model_config = ConfigDict(extra="forbid")
    kind: Literal["change_preferences"] = "change_preferences"
    preferences: dict[str, Any] = Field(default_factory=dict)


class WeatherRisk(BaseModel):
    """Proposed weather-risk replan for one day."""

    model_config = ConfigDict(extra="forbid")
    kind: Literal["weather_risk"] = "weather_risk"
    day: date


ReplanChange = (
    ReduceBudget
    | ChangeDates
    | ChangeDestination
    | ReplaceActivity
    | ExcludePlace
    | ChangePreferences
    | WeatherRisk
)


class ReplanImpact(BaseModel):
    """Minimal task rerun and reuse sets."""

    rerun: list[str]
    reused: list[str]
    affected_roots: list[str]
    affected_days: list[int] = Field(default_factory=list)


class ReplanRunInfo(BaseModel):
    """Public replan execution result."""

    run_id: UUID
    trip_id: UUID
    status: str
    impact: ReplanImpact


def analyze_impact(
    change: ReplanChange,
    original_plan: SupervisorPlan | None = None,
    current_itinerary: dict[str, Any] | None = None,
) -> ReplanImpact:
    """Map a typed change to the minimal deterministic task set."""
    roots: set[str]
    if isinstance(change, ChangeDestination):
        roots = set(NINE_TASKS)
    elif isinstance(change, ReduceBudget):
        roots = {"budget", "itinerary"}
    elif isinstance(change, (ReplaceActivity, ExcludePlace)):
        roots = {"activity"}
    elif isinstance(change, ChangeDates):
        roots = {"destination", "transport", "weather"}
    elif isinstance(change, ChangePreferences):
        roots = {"activity", "accommodation"}
    else:
        roots = {"weather"}

    plan = original_plan or SupervisorPlan(
        tasks=[
            TaskSpec(task_key="destination", agent_name="destination"),
            TaskSpec(
                task_key="transport", agent_name="transport", depends_on=["destination"]
            ),
            TaskSpec(
                task_key="accommodation",
                agent_name="accommodation",
                depends_on=["destination"],
            ),
            TaskSpec(
                task_key="weather", agent_name="weather", depends_on=["destination"]
            ),
            TaskSpec(
                task_key="activity", agent_name="activity", depends_on=["destination"]
            ),
            TaskSpec(
                task_key="local_intelligence",
                agent_name="local_intelligence",
                depends_on=["destination"],
            ),
            TaskSpec(
                task_key="budget",
                agent_name="budget",
                depends_on=["transport", "accommodation", "activity"],
            ),
            TaskSpec(
                task_key="itinerary",
                agent_name="itinerary",
                depends_on=[
                    "destination",
                    "transport",
                    "accommodation",
                    "weather",
                    "activity",
                    "local_intelligence",
                ],
            ),
            TaskSpec(
                task_key="validation",
                agent_name="validation",
                depends_on=["itinerary", "budget"],
            ),
        ]
    )
    roots.update(affected_downstream(plan, roots))

    rerun = sorted(roots)
    reused = sorted(NINE_TASKS - roots)
    affected_days: set[int] = set()
    if current_itinerary is not None:
        for day in current_itinerary.get("days", []):
            if not isinstance(day, dict):
                continue
            if isinstance(change, ReduceBudget) and isinstance(
                day.get("day_number"), int
            ):
                affected_days.add(day["day_number"])
            for item in day.get("items", []) or []:
                if not isinstance(item, dict):
                    continue
                if isinstance(change, ReplaceActivity) and (
                    str(item.get("id")) == change.item_id
                    or item.get("title") == change.item_id
                ):
                    affected_days.add(int(day["day_number"]))
                elif isinstance(change, ExcludePlace) and str(
                    item.get("place_id")
                ) == change.place_id:
                    affected_days.add(int(day["day_number"]))
    return ReplanImpact(
        rerun=rerun,
        reused=reused,
        affected_roots=sorted(roots),
        affected_days=sorted(affected_days),
    )


class ReplanningService:
    """Create and execute partial replans with immutable versions."""

    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        event_bus: EventBus,
        planning_service: PlanningService,
    ) -> None:
        """Initialize replan execution with session and event dependencies."""
        self.session_factory = session_factory
        self.event_bus = event_bus
        self.planning_service = planning_service
        self._active_runs: dict[UUID, asyncio.Task[Any]] = {}

    async def preview(self, trip_id: UUID, change: ReplanChange) -> ReplanImpact:
        """Return impact analysis without persisting a run or version."""
        async with self.session_factory() as session:
            trip = await session.get(Trip, trip_id)
            if trip is None:
                raise LookupError("Trip not found")
            plan = await self._latest_plan(session, trip_id)
            version = await self._latest_version(session, trip_id)
        if version is None:
            raise LookupError("No trip version to replan")
        return analyze_impact(change, plan, version.itinerary)

    async def create_replan_run(
        self,
        trip_id: UUID,
        change: ReplanChange,
    ) -> tuple[UUID, ReplanImpact]:
        """Create a single active replan run and return its impact."""
        async with self.session_factory() as session:
            async with session.begin():
                trip = await session.scalar(
                    select(Trip).where(Trip.id == trip_id).with_for_update()
                )
                if trip is None:
                    raise LookupError("Trip not found")
                plan = await self._latest_plan(session, trip_id)
                version = await self._latest_version(session, trip_id)
                if version is None:
                    raise LookupError("No trip version to replan")
                impact = analyze_impact(change, plan, version.itinerary)
                active = await session.scalar(
                    select(AgentRun.id).where(
                        AgentRun.trip_id == trip_id,
                        AgentRun.agent_name == "supervisor",
                        AgentRun.status.in_(
                            [AgentRunStatus.RUNNING, AgentRunStatus.RETRYING]
                        ),
                    )
                )
                if active is not None:
                    raise ValueError("A planning run is already active for this trip")
                trip.status = TripStatus.REPLANNING
                agent_run = AgentRun(
                    trip_id=trip_id,
                    agent_name="supervisor",
                    status=AgentRunStatus.RUNNING,
                    input={
                        "replan": True,
                        "change": change.model_dump(mode="json"),
                        "impact": impact.model_dump(mode="json"),
                    },
                    started_at=datetime.now(UTC),
                )
                session.add(agent_run)
                await session.flush()
                await session.refresh(agent_run)
                return agent_run.id, impact

    async def execute_replan(
        self,
        run_id: UUID,
        trip_id: UUID,
        change: ReplanChange,
        impact: ReplanImpact,
    ) -> ReplanRunInfo:
        """Execute affected tasks through the shared workflow executor."""
        trip_status = TripStatus.PLANNED
        try:
            await self.event_bus.publish(
                WorkflowEvent(
                    event_type=EventType.REPLAN_STARTED,
                    trip_id=trip_id,
                    run_id=run_id,
                    payload={"change": change.kind},
                )
            )
            await self.event_bus.publish(
                WorkflowEvent(
                    event_type=EventType.REPLAN_IMPACT_COMPUTED,
                    trip_id=trip_id,
                    run_id=run_id,
                    payload={"rerun": impact.rerun, "reused": impact.reused},
                )
            )

            async with self.session_factory() as session:
                async with session.begin():
                    trip = await session.get(Trip, trip_id)
                    if trip is None:
                        raise LookupError("Trip not found")
                    root = await self._latest_successful_run(session, trip_id)
                    if root is None:
                        raise LookupError("No successful planning run to replan")
                    previous = await session.scalar(
                        select(TripVersion)
                        .where(TripVersion.trip_id == trip_id)
                        .order_by(TripVersion.version_number.desc())
                    )
                    if previous is None:
                        raise LookupError("No trip version to replan")
                    saved_state = (root.output or {}).get("state")
                    if not isinstance(saved_state, dict):
                        raise LookupError("Planning state is unavailable for replan")
                    raw_plan = saved_state.get("plan")
                    raw_requirements = saved_state.get("requirements")
                    raw_results = saved_state.get("results")
                    if not isinstance(raw_plan, dict) or not isinstance(
                        raw_requirements, dict
                    ):
                        raise LookupError("Planning state is incomplete for replan")
                    if not isinstance(raw_results, dict):
                        raise LookupError("Planning results are unavailable for replan")
                    plan = SupervisorPlan.model_validate(raw_plan)
                    requirements = TripRequirements.model_validate(raw_requirements)
                    prior_results = {
                        key: AgentResult.model_validate(value)
                        for key, value in raw_results.items()
                        if isinstance(key, str)
                        and isinstance(value, dict)
                        and key in {task.task_key for task in plan.tasks}
                    }

                    previous_itinerary = deepcopy(previous.itinerary)
                    affected_days: set[int] = set()
                    replacement_target: str | None = None
                    if isinstance(change, ReduceBudget):
                        affected_days.update(
                            int(day["day_number"])
                            for day in previous_itinerary.get("days", [])
                            if isinstance(day, dict)
                            and isinstance(day.get("day_number"), int)
                        )
                    if isinstance(change, ReplaceActivity):
                        for day in previous_itinerary.get("days", []):
                            if not isinstance(day, dict):
                                continue
                            for item in day.get("items", []) or []:
                                if not isinstance(item, dict):
                                    continue
                                if (
                                    str(item.get("id")) == change.item_id
                                    or item.get("title") == change.item_id
                                ):
                                    replacement_target = str(item.get("title", ""))
                                    affected_days.add(int(day["day_number"]))
                        if replacement_target is None:
                            raise LookupError(
                                "Activity not found in current version: "
                                f"{change.item_id}"
                            )

                    if isinstance(change, ReduceBudget):
                        old_budget = (
                            trip.total_budget or requirements.budget or Decimal(0)
                        )
                        if old_budget <= 0:
                            raise ValueError("Trip budget must be positive to replan")
                        if change.percent is not None:
                            new_budget = old_budget * (
                                Decimal("1") - change.percent / Decimal("100")
                            )
                        else:
                            new_budget = max(
                                Decimal("0"),
                                old_budget - (change.amount or Decimal("0")),
                            )
                        new_budget = new_budget.quantize(Decimal("0.01"))
                        requirements = requirements.model_copy(
                            update={"budget": new_budget}
                        )
                        trip.requirements = {
                            **trip.requirements,
                            "budget": str(new_budget),
                        }
                        trip.total_budget = new_budget

                    if isinstance(change, ChangeDestination):
                        trip.destination = change.destination
                        trip.requirements = {
                            **trip.requirements,
                            "destination": change.destination,
                        }
                        requirements = requirements.model_copy(
                            update={"destination": change.destination}
                        )

                    if isinstance(change, ChangeDates):
                        trip.start_date = change.start_date
                        trip.end_date = change.end_date
                        trip.requirements = {
                            **trip.requirements,
                            "start_date": change.start_date.isoformat(),
                            "end_date": change.end_date.isoformat(),
                        }
                        requirements = requirements.model_copy(
                            update={
                                "start_date": change.start_date,
                                "end_date": change.end_date,
                            }
                        )

                    if isinstance(change, ChangePreferences):
                        trip.requirements = {
                            **trip.requirements,
                            "preferences": deepcopy(change.preferences),
                        }
                        updates = {
                            key: value
                            for key, value in change.preferences.items()
                            if key in TripRequirements.model_fields
                        }
                        requirements = TripRequirements.model_validate(
                            {**requirements.model_dump(), **updates}
                        )

                    if isinstance(change, ExcludePlace):
                        for day in previous_itinerary.get("days", []):
                            if not isinstance(day, dict):
                                continue
                            for item in day.get("items", []) or []:
                                if (
                                    isinstance(item, dict)
                                    and str(item.get("place_id")) == change.place_id
                                ):
                                    affected_days.add(int(day["day_number"]))
                    impact.affected_days = sorted(affected_days)
                    trip.status = TripStatus.REPLANNING

            changed_tasks: list[TaskSpec] = []
            for task in plan.tasks:
                task_inputs = dict(task.inputs)
                if (
                    isinstance(change, ReplaceActivity)
                    and task.agent_name == "activity"
                ):
                    task_inputs["replace_activity"] = {
                        "remove_title": replacement_target,
                        "replacement": change.replacement,
                    }
                if (
                    isinstance(change, ReplaceActivity)
                    and task.task_key == "itinerary"
                ):
                    task_inputs["replace_activity"] = {
                        "remove_title": replacement_target,
                        "replacement": change.replacement,
                    }
                    task_inputs["previous_itinerary"] = previous_itinerary
                if isinstance(change, ExcludePlace) and task.agent_name == "activity":
                    task_inputs["exclude_place_id"] = change.place_id
                changed_tasks.append(task.model_copy(update={"inputs": task_inputs}))
            plan = SupervisorPlan.model_validate(
                {"tasks": changed_tasks, "rationale": plan.rationale}
            )

            task_states: dict[str, TaskExecutionState] = {}
            results: dict[str, AgentResult] = {}
            for task in plan.tasks:
                if task.task_key in impact.rerun:
                    task_states[task.task_key] = {
                        "status": AgentRunStatus.PENDING,
                        "attempts": 0,
                    }
                else:
                    result = prior_results.get(task.task_key)
                    if result is None:
                        raise LookupError(
                            f"Reusable task result is missing: {task.task_key}"
                        )
                    task_states[task.task_key] = {
                        "status": AgentRunStatus.SUCCEEDED,
                        "attempts": 0,
                        "result": result,
                    }
                    results[task.task_key] = result

            state: PlanningState = {
                "trip_id": trip_id,
                "run_id": run_id,
                "user_request": f"Replan request: {change.kind}",
                "requirements": requirements,
                "plan": plan,
                "task_states": task_states,
                "results": results,
                "clarification_questions": [],
                "approval_requests": {},
                "errors": [],
                "event_log": [],
                "memory_context": "",
            }
            final_state = await self.planning_service.execute_replan_tasks(state)
            failures = [
                key
                for key in impact.rerun
                if final_state["task_states"].get(key, {}).get("status")
                != AgentRunStatus.SUCCEEDED
            ]
            if failures:
                raise RuntimeError(
                    "Replan tasks failed: " + ", ".join(sorted(failures))
                )

            itinerary_result = final_state["results"].get("itinerary")
            budget_result = final_state["results"].get("budget")
            validation_result = final_state["results"].get("validation")
            if itinerary_result is None or budget_result is None:
                raise RuntimeError("Replan did not produce itinerary and budget")
            itinerary = ItineraryPlan.model_validate(itinerary_result.data or {})
            budget = budget_result.data or {}
            validation = validation_result.data if validation_result else {}
            async with self.session_factory() as session:
                async with session.begin():
                    trip = await session.get(Trip, trip_id)
                    run = await session.get(AgentRun, run_id)
                    if trip is None or run is None:
                        raise LookupError("Trip or replan run disappeared")
                    previous = await session.scalar(
                        select(TripVersion)
                        .where(TripVersion.trip_id == trip_id)
                        .order_by(TripVersion.version_number.desc())
                    )
                    if previous is None:
                        raise LookupError("No trip version to replan")
                    restored = await TripVersionRepository(session).create_next_version(
                        trip_id,
                        itinerary=itinerary.model_dump(mode="json"),
                        budget_snapshot={
                            "budget": budget,
                            "validation": validation,
                        },
                        change_reason=f"replan: {change.kind}",
                        created_by="user",
                        parent_version_id=previous.id,
                        source_run_id=run_id,
                        change_type=VersionChangeType.REPLAN,
                        change_summary={
                            "kind": change.kind,
                            "rerun": impact.rerun,
                            "reused": impact.reused,
                        },
                    )
                    trip.status = TripStatus.PLANNED
                    run.status = AgentRunStatus.SUCCEEDED
                    run.finished_at = datetime.now(UTC)
                    run.output = {
                        "state": self.planning_service.serialize_state(final_state),
                        "final_version_id": str(restored.id),
                        "interrupted": False,
                    }
            await self.event_bus.publish(
                WorkflowEvent(
                    event_type=EventType.REPLAN_COMPLETED,
                    trip_id=trip_id,
                    run_id=run_id,
                    payload={
                        "status": "planned",
                        "rerun": impact.rerun,
                        "reused": impact.reused,
                    },
                )
            )
            await self.event_bus.publish(
                WorkflowEvent(
                    event_type=EventType.RUN_COMPLETED,
                    trip_id=trip_id,
                    run_id=run_id,
                    payload={"status": "succeeded"},
                )
            )
        except Exception as error:
            trip_status = TripStatus.FAILED
            async with self.session_factory() as session:
                async with session.begin():
                    trip = await session.get(Trip, trip_id)
                    if trip is not None:
                        trip.status = TripStatus.FAILED
                    run = await session.get(AgentRun, run_id)
                    if run is not None:
                        run.status = AgentRunStatus.FAILED
                        run.error = str(error)
                        run.finished_at = datetime.now(UTC)
            await self.event_bus.publish(
                WorkflowEvent(
                    event_type=EventType.RUN_FAILED,
                    trip_id=trip_id,
                    run_id=run_id,
                    payload={"error": str(error)},
                )
            )
        return ReplanRunInfo(
            run_id=run_id,
            trip_id=trip_id,
            status=trip_status.value,
            impact=impact,
        )

    async def _latest_successful_run(
        self,
        session: AsyncSession,
        trip_id: UUID,
    ) -> AgentRun | None:
        """Find the most recent successful supervisor output for a trip."""
        return await session.scalar(
            select(AgentRun)
            .where(
                AgentRun.trip_id == trip_id,
                AgentRun.agent_name == "supervisor",
                AgentRun.status == AgentRunStatus.SUCCEEDED,
                AgentRun.output.is_not(None),
            )
            .order_by(AgentRun.finished_at.desc(), AgentRun.created_at.desc())
            .limit(1)
        )

    async def _latest_plan(
        self,
        session: AsyncSession,
        trip_id: UUID,
    ) -> SupervisorPlan:
        """Load the original successful task graph used to compute dependencies."""
        root = await self._latest_successful_run(session, trip_id)
        if root is None:
            raise LookupError("No successful planning run for this trip")
        saved_state = (root.output or {}).get("state")
        if not isinstance(saved_state, dict) or not isinstance(
            saved_state.get("plan"), dict
        ):
            raise LookupError("Original planning graph is unavailable")
        return SupervisorPlan.model_validate(saved_state["plan"])

    async def _latest_version(
        self,
        session: AsyncSession,
        trip_id: UUID,
    ) -> TripVersion | None:
        """Return the newest immutable itinerary snapshot for a trip."""
        return await session.scalar(
            select(TripVersion)
            .where(TripVersion.trip_id == trip_id)
            .order_by(TripVersion.version_number.desc())
            .limit(1)
        )

    async def weather_check(self, trip_id: UUID) -> dict[str, Any]:
        """Return a proposed weather replan without applying it."""
        async with self.session_factory() as session:
            trip = await session.get(Trip, trip_id)
            if trip is None:
                raise LookupError("Trip not found")
            version = await session.scalar(
                select(TripVersion)
                .where(TripVersion.trip_id == trip_id)
                .order_by(TripVersion.version_number.desc())
            )
        if version is None:
            return {"proposed": False, "changes": [], "message": "No plan to check"}
        return {
            "proposed": True,
            "changes": [
                {
                    "kind": "weather_risk",
                    "day": trip.start_date.isoformat() if trip.start_date else None,
                }
            ],
            "applied": False,
        }
