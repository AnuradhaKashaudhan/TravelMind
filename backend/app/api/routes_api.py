"""Versioned REST API routes with thin persistence and service delegation."""

from __future__ import annotations

import asyncio
import json
import secrets
from copy import deepcopy
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Annotated
from uuid import UUID

import structlog
from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import (
    CurrentUser,
    SessionDep,
    TripAccess,
    get_run_access,
    get_trip_access,
    require_editor,
    require_owner,
)
from app.core.config import get_settings
from app.models.enums import (
    AgentRunStatus,
    ApprovalStatus,
    CollaboratorRole,
    MemoryType,
    TripStatus,
    VersionChangeType,
)
from app.models.execution import AgentRun
from app.models.safety import ApprovalRequest
from app.models.sharing import SharedTripLink, TripCollaborator
from app.models.trip import Trip, TripVersion
from app.models.user import User, UserPreference
from app.schemas.api import (
    ClarificationRequest,
    CollaboratorRequest,
    PlanRequest,
    PreferenceResponse,
    RunResponse,
    SharedTripResponse,
    ShareLinkRequest,
    ShareLinkResponse,
    TripCreateRequest,
    TripPage,
    VersionDetail,
    VersionDiffResponse,
    VersionPatchRequest,
)
from app.schemas.memory import MemoryRead, MemorySearchItem, MemorySearchRequest
from app.schemas.trips import TripRead, TripUpdate, TripVersionRead
from app.schemas.users import (
    UserPreferenceCreate,
    UserPreferenceUpdate,
)
from app.services.replanning_service import (
    ChangeDates,
    ChangeDestination,
    ChangePreferences,
    ExcludePlace,
    ReduceBudget,
    ReplaceActivity,
    WeatherRisk,
)
from app.services.version_diff import diff_versions

router = APIRouter(prefix="/api/v1", tags=["api"])
logger = structlog.get_logger(__name__)
AccessDep = Annotated[TripAccess, Depends(get_trip_access)]
RunAccessDep = Annotated[tuple[AgentRun, TripAccess], Depends(get_run_access)]


def _run_response(info: object) -> RunResponse:
    """Convert the typed service status to the public API shape."""
    return RunResponse.model_validate(info)


async def _launch_run(request: Request, run_id: UUID, trip_id: UUID, text: str) -> None:
    """Run planning in an app-owned task and retain it until completion."""
    service = request.app.state.planning_service
    tasks: dict[UUID, asyncio.Task[object]] = request.app.state.background_tasks

    async def execute() -> None:
        try:
            await service.run_planning(run_id, trip_id, text)
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("background_planning_failed", run_id=str(run_id))
            await service._set_run_status(run_id, AgentRunStatus.FAILED)
        finally:
            tasks.pop(run_id, None)

    tasks[run_id] = asyncio.create_task(execute(), name=f"planning-{run_id}")


@router.get("/me/preferences", response_model=PreferenceResponse, tags=["users"])
async def get_preferences(user: CurrentUser, session: SessionDep) -> PreferenceResponse:
    """Return the authenticated user's travel preferences."""
    preference = await session.scalar(
        select(UserPreference).where(UserPreference.user_id == user.id)
    )
    if preference is None:
        preference = UserPreference(user_id=user.id)
        session.add(preference)
        await session.commit()
        await session.refresh(preference)
    return PreferenceResponse.model_validate(preference)


@router.put("/me/preferences", response_model=PreferenceResponse, tags=["users"])
async def update_preferences(
    payload: UserPreferenceCreate | UserPreferenceUpdate,
    user: CurrentUser,
    session: SessionDep,
) -> PreferenceResponse:
    """Create or update structured travel preferences."""
    preference = await session.scalar(
        select(UserPreference).where(UserPreference.user_id == user.id)
    )
    values = payload.model_dump(exclude_unset=True)
    if preference is None:
        preference = UserPreference(user_id=user.id, **values)
        session.add(preference)
    else:
        for key, value in values.items():
            setattr(preference, key, value)
    await session.commit()
    await session.refresh(preference)
    return PreferenceResponse.model_validate(preference)


@router.get("/me/memories", response_model=list[MemoryRead], tags=["users"])
async def list_memories(
    user: CurrentUser,
    request: Request,
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=20, ge=1, le=100),
    memory_type: Annotated[MemoryType | None, Query(alias="type")] = None,
) -> list[MemoryRead]:
    """List only memories owned by the authenticated user."""
    service = getattr(request.app.state, "memory_service", None)
    if service is None:
        return []
    memories = await service.list_memories(
        user.id,
        offset=offset,
        limit=limit,
        memory_type=memory_type,
    )
    return [MemoryRead.model_validate(memory) for memory in memories]


@router.delete(
    "/me/memories/{memory_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    tags=["users"],
)
async def delete_memory(
    memory_id: UUID,
    user: CurrentUser,
    request: Request,
) -> None:
    """Delete a memory only if it belongs to the authenticated user."""
    service = getattr(request.app.state, "memory_service", None)
    if service is None:
        raise HTTPException(status_code=404, detail="Resource not found")
    deleted = await service.delete(user.id, memory_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Resource not found")


@router.post(
    "/me/memories/search",
    response_model=list[MemorySearchItem],
    tags=["users"],
)
async def search_memories(
    payload: MemorySearchRequest,
    user: CurrentUser,
    request: Request,
) -> list[MemorySearchItem]:
    """Return vector-similar memories owned by the authenticated user."""
    service = getattr(request.app.state, "memory_service", None)
    if service is None:
        return []
    if payload.types:
        memories = await service.retrieve_relevant(
            user.id,
            payload.query,
            types=payload.types,
            limit=payload.limit,
            min_similarity=payload.min_similarity,
        )
        return [
            MemorySearchItem.model_validate(
                {
                    **memory.__dict__,
                    "metadata": memory.metadata_,
                    "score": 1.0,
                }
            )
            for memory in memories
        ]
    matches = await service.search(
        user.id,
        payload.query,
        limit=payload.limit,
        memory_type=payload.memory_type,
        min_similarity=payload.min_similarity,
    )
    return [
        MemorySearchItem.model_validate(
            {
                **memory.__dict__,
                "metadata": memory.metadata_,
                "score": score,
            }
        )
        for memory, score in matches
    ]


@router.post(
    "/trips",
    response_model=TripRead,
    status_code=status.HTTP_201_CREATED,
    tags=["trips"],
)
async def create_trip(
    payload: TripCreateRequest,
    user: CurrentUser,
    session: SessionDep,
) -> TripRead:
    """Create a draft trip from structured or natural-language fields."""
    trip = Trip(
        user_id=user.id, **payload.model_dump(exclude={"natural_language_request"})
    )
    if payload.natural_language_request:
        trip.requirements = {
            **trip.requirements,
            "natural_language_request": payload.natural_language_request,
        }
    session.add(trip)
    await session.commit()
    await session.refresh(trip)
    return TripRead.model_validate(trip)


@router.get("/trips", response_model=TripPage, tags=["trips"])
async def list_trips(
    user: CurrentUser,
    session: SessionDep,
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=20, ge=1, le=100),
    trip_status: Annotated[TripStatus | None, Query(alias="status")] = None,
) -> TripPage:
    """List owned and collaborated trips with stable pagination."""
    filters = [or_(Trip.user_id == user.id, TripCollaborator.user_id == user.id)]
    if trip_status is not None:
        filters.append(Trip.status == trip_status)
    visible = (
        select(Trip.id)
        .outerjoin(TripCollaborator, TripCollaborator.trip_id == Trip.id)
        .where(*filters)
        .distinct()
        .subquery()
    )
    total = int(await session.scalar(select(func.count()).select_from(visible)) or 0)
    rows = await session.scalars(
        select(Trip)
        .where(Trip.id.in_(select(visible.c.id)))
        .order_by(Trip.created_at.desc())
        .offset(offset)
        .limit(limit)
    )
    return TripPage(
        items=[TripRead.model_validate(trip) for trip in rows],
        offset=offset,
        limit=limit,
        total=total,
    )


@router.get("/trips/{trip_id}", response_model=TripRead, tags=["trips"])
async def get_trip(
    access: AccessDep,
) -> TripRead:
    """Return one visible trip."""
    return TripRead.model_validate(access.trip)


@router.patch("/trips/{trip_id}", response_model=TripRead, tags=["trips"])
async def update_trip(
    payload: TripUpdate,
    access: AccessDep,
    session: SessionDep,
) -> TripRead:
    """Update an owned or editor-visible draft trip."""
    require_editor(access)
    for key, value in payload.model_dump(exclude_unset=True).items():
        setattr(access.trip, key, value)
    await session.commit()
    await session.refresh(access.trip)
    return TripRead.model_validate(access.trip)


@router.delete(
    "/trips/{trip_id}", status_code=status.HTTP_204_NO_CONTENT, tags=["trips"]
)
async def archive_trip(access: AccessDep, session: SessionDep) -> None:
    """Archive a trip instead of deleting its planning history."""
    require_editor(access)
    access.trip.status = TripStatus.ARCHIVED
    await session.commit()


@router.post(
    "/trips/{trip_id}/plan",
    response_model=RunResponse,
    status_code=202,
    tags=["planning"],
)
async def start_plan(
    payload: PlanRequest,
    request: Request,
    access: AccessDep,
    user: CurrentUser,
    session: SessionDep,
) -> RunResponse:
    """Create and background a planning run, returning its identifier immediately."""
    require_editor(access)
    allowed_cost, cost_retry_after = await _global_cost_limit(session)
    if not allowed_cost:
        raise HTTPException(
            status_code=429,
            detail=(
                "Global daily LLM cost ceiling reached; "
                "new planning runs are paused"
            ),
            headers={"Retry-After": str(cost_retry_after)},
        )
    allowed, retry_after = await _planning_limit(request, user.id)
    if not allowed:
        raise HTTPException(
            status_code=429,
            detail="Planning rate limit exceeded",
            headers={"Retry-After": str(retry_after)},
        )
    service = request.app.state.planning_service
    trip_context = {
        "destination": access.trip.destination,
        "origin": access.trip.origin,
        "start_date": (
            access.trip.start_date.isoformat()
            if access.trip.start_date is not None
            else None
        ),
        "end_date": (
            access.trip.end_date.isoformat()
            if access.trip.end_date is not None
            else None
        ),
        "traveler_count": access.trip.traveler_count,
        "budget": str(access.trip.total_budget),
        "currency": access.trip.currency,
    }
    user_request = (
        f"{payload.user_request}\n\nStructured trip context: {json.dumps(trip_context)}"
    )
    try:
        run_id = await service.create_planning_run(access.trip.id, user_request)
    except ValueError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
    await _launch_run(request, run_id, access.trip.id, user_request)
    info = await service.get_run_status(run_id)
    return _run_response(info.model_dump())


async def _global_cost_limit(session: AsyncSession) -> tuple[bool, int]:
    """Pause new planning runs after the configured UTC-day cost ceiling."""
    settings = get_settings()
    now = datetime.now(UTC)
    day_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    usage_rows: list[object] = list(
        await session.scalars(
            select(AgentRun.token_usage).where(AgentRun.created_at >= day_start)
        )
    )
    spent = sum(
        (
            Decimal(str(usage.get("estimated_cost_usd", 0)))
            for usage in usage_rows
            if isinstance(usage, dict)
        ),
        Decimal(0),
    )
    if spent < settings.global_llm_cost_ceiling_usd:
        return True, 0
    next_day = day_start + timedelta(days=1)
    return False, max(1, int((next_day - now).total_seconds()))


async def _planning_limit(request: Request, user_id: UUID) -> tuple[bool, int]:
    """Apply per-user planning request and daily quota limits."""
    from app.api.dependencies import enforce_counter

    settings = get_settings()
    allowed, retry = await enforce_counter(
        request,
        key=f"planning:minute:{user_id}",
        limit=settings.planning_rate_limit,
        window_s=settings.planning_rate_window_s,
    )
    if not allowed:
        return False, retry
    return await enforce_counter(
        request,
        key=f"planning:daily:{user_id}:{datetime.now(UTC).date()}",
        limit=settings.planning_daily_quota,
        window_s=86_400,
    )


@router.get("/runs/{run_id}", response_model=RunResponse, tags=["planning"])
async def get_run(
    run_access: RunAccessDep,
    request: Request,
) -> RunResponse:
    """Return run status and persisted task states."""
    service = request.app.state.planning_service
    info = await service.get_run_status(run_access[0].id)
    return _run_response(info.model_dump())


@router.get(
    "/trips/{trip_id}/runs", response_model=list[RunResponse], tags=["planning"]
)
async def list_runs(
    access: AccessDep,
    session: SessionDep,
) -> list[RunResponse]:
    """List planning runs for a visible trip."""
    rows = await session.scalars(
        select(AgentRun)
        .where(AgentRun.trip_id == access.trip.id, AgentRun.agent_name == "supervisor")
        .order_by(AgentRun.created_at.desc())
    )
    return [
        RunResponse(
            run_id=run.id,
            trip_id=run.trip_id,
            status=run.status.value,
            errors=[run.error] if run.error else [],
        )
        for run in rows
    ]


@router.post(
    "/runs/{run_id}/clarifications", response_model=RunResponse, tags=["planning"]
)
async def clarify_run(
    payload: ClarificationRequest,
    request: Request,
    run_access: RunAccessDep,
) -> RunResponse:
    """Answer a clarification pause and resume the graph."""
    require_editor(run_access[1])
    info = await request.app.state.planning_service.provide_clarification(
        run_access[0].id, payload.answers
    )
    return _run_response(info.model_dump())


@router.post("/runs/{run_id}/resume", response_model=RunResponse, tags=["planning"])
async def resume_run(
    request: Request,
    run_access: RunAccessDep,
) -> RunResponse:
    """Resume a persisted or crash-recovered run."""
    require_editor(run_access[1])
    info = await request.app.state.planning_service.resume_run(run_access[0].id)
    return _run_response(info.model_dump())


@router.post("/runs/{run_id}/cancel", status_code=204, tags=["planning"])
async def cancel_run(
    request: Request,
    run_access: RunAccessDep,
) -> None:
    """Cancel a run owned by the current user or an editor."""
    require_editor(run_access[1])
    await request.app.state.planning_service.cancel_run(run_access[0].id)


ReplanRequest = (
    ReduceBudget
    | ChangeDates
    | ChangeDestination
    | ReplaceActivity
    | ExcludePlace
    | ChangePreferences
    | WeatherRisk
)


@router.post("/trips/{trip_id}/replan/preview", tags=["replanning"])
async def preview_replan(
    trip_id: UUID,
    payload: ReplanRequest,
    access: AccessDep,
    request: Request,
) -> dict[str, object]:
    """Analyze a replan without creating a run or version."""
    require_editor(access)
    service = request.app.state.replanning_service
    try:
        impact = await service.preview(trip_id, payload)
    except LookupError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
    dumped: dict[str, object] = impact.model_dump(mode="json")
    return dumped


@router.post("/trips/{trip_id}/replan", status_code=202, tags=["replanning"])
async def start_replan(
    trip_id: UUID,
    payload: ReplanRequest,
    access: AccessDep,
    request: Request,
) -> dict[str, object]:
    """Create a background partial replan and stream it over existing events."""
    require_editor(access)
    service = request.app.state.replanning_service
    try:
        run_id, impact = await service.create_replan_run(trip_id, payload)
    except LookupError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
    except ValueError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
    tasks = request.app.state.background_tasks

    async def execute() -> None:
        try:
            await service.execute_replan(run_id, trip_id, payload, impact)
        finally:
            tasks.pop(run_id, None)

    tasks[run_id] = asyncio.create_task(execute(), name=f"replan-{run_id}")
    return {
        "run_id": run_id,
        "trip_id": trip_id,
        "status": "running",
        "impact": impact.model_dump(mode="json"),
    }


@router.post("/trips/{trip_id}/weather-check", tags=["replanning"])
async def weather_check_replan(
    trip_id: UUID,
    access: AccessDep,
    request: Request,
) -> dict[str, object]:
    """Propose a weather replan without applying it."""
    require_editor(access)
    result: dict[
        str, object
    ] = await request.app.state.replanning_service.weather_check(trip_id)
    return result


@router.get(
    "/trips/{trip_id}/versions", response_model=list[TripVersionRead], tags=["results"]
)
async def list_versions(
    access: AccessDep, session: SessionDep
) -> list[TripVersionRead]:
    """List immutable plan versions for a visible trip."""
    rows = await session.scalars(
        select(TripVersion)
        .where(TripVersion.trip_id == access.trip.id)
        .order_by(TripVersion.version_number.desc())
    )
    return [TripVersionRead.model_validate(row) for row in rows]


@router.get(
    "/trips/{trip_id}/versions/{version_number}",
    response_model=VersionDetail,
    tags=["results"],
)
async def get_version(
    version_number: int,
    access: AccessDep,
    session: SessionDep,
) -> VersionDetail:
    """Return one itinerary, budget, and validation snapshot."""
    version = await session.scalar(
        select(TripVersion).where(
            TripVersion.trip_id == access.trip.id,
            TripVersion.version_number == version_number,
        )
    )
    if version is None:
        raise HTTPException(status_code=404, detail="Resource not found")
    snapshot = version.budget_snapshot
    return VersionDetail(
        version=TripVersionRead.model_validate(version),
        itinerary=version.itinerary,
        budget=snapshot.get("budget", {}),
        validation=snapshot.get("validation", {}),
    )


@router.get(
    "/trips/{trip_id}/versions/{a}/diff/{b}",
    response_model=VersionDiffResponse,
    tags=["results"],
)
@router.get(
    "/trips/{trip_id}/diff/{a}/{b}",
    response_model=VersionDiffResponse,
    deprecated=True,
    tags=["results"],
)
async def diff_trip_versions(
    a: int,
    b: int,
    access: AccessDep,
    session: SessionDep,
) -> VersionDiffResponse:
    """Compare two immutable snapshots without modifying planning state."""
    rows = await session.scalars(
        select(TripVersion).where(
            TripVersion.trip_id == access.trip.id,
            TripVersion.version_number.in_([a, b]),
        )
    )
    versions = {row.version_number: row for row in rows}
    if a not in versions or b not in versions:
        raise HTTPException(status_code=404, detail="Resource not found")
    from_version = versions[a]
    to_version = versions[b]
    return VersionDiffResponse.model_validate(
        diff_versions(
            a,
            b,
            from_version.itinerary,
            to_version.itinerary,
            from_version.budget_snapshot,
            to_version.budget_snapshot,
        )
    )


@router.post(
    "/trips/{trip_id}/versions/{version_number}/restore",
    response_model=TripVersionRead,
    status_code=201,
    tags=["results"],
)
async def restore_trip_version(
    version_number: int,
    access: AccessDep,
    user: CurrentUser,
    session: SessionDep,
) -> TripVersionRead:
    """Restore a snapshot by creating a new immutable version."""
    require_editor(access)
    source = await session.scalar(
        select(TripVersion).where(
            TripVersion.trip_id == access.trip.id,
            TripVersion.version_number == version_number,
        )
    )
    if source is None:
        raise HTTPException(status_code=404, detail="Resource not found")
    from app.db.repositories.versions import TripVersionRepository

    restored = await TripVersionRepository(session).create_next_version(
        access.trip.id,
        itinerary=deepcopy(source.itinerary),
        budget_snapshot=deepcopy(source.budget_snapshot),
        change_reason=f"Restored from version {source.version_number}",
        created_by=user.email,
        parent_version_id=source.id,
        source_run_id=None,
        change_type=VersionChangeType.RESTORE,
        change_summary={"source_version": source.version_number},
    )
    await session.commit()
    await session.refresh(restored)
    return TripVersionRead.model_validate(restored)


@router.patch(
    "/trips/{trip_id}/versions/{version_number}",
    response_model=TripVersionRead,
    tags=["results"],
)
async def patch_trip_version(
    version_number: int,
    payload: VersionPatchRequest,
    access: AccessDep,
    session: SessionDep,
) -> TripVersionRead:
    """Patch only the mutable label/note metadata on a version."""
    require_editor(access)
    return await _patch_version_fields(
        version_number,
        payload.model_dump(exclude_unset=True),
        access,
        session,
    )


async def _patch_version_fields(
    version_number: int,
    values: dict[str, object],
    access: TripAccess,
    session: AsyncSession,
) -> TripVersionRead:
    """Apply mutable metadata fields without changing the saved snapshot."""
    version = await session.scalar(
        select(TripVersion).where(
            TripVersion.trip_id == access.trip.id,
            TripVersion.version_number == version_number,
        )
    )
    if version is None:
        raise HTTPException(status_code=404, detail="Resource not found")
    for key, value in values.items():
        setattr(version, key, value)
    await session.commit()
    await session.refresh(version)
    return TripVersionRead.model_validate(version)


@router.patch(
    "/trips/{trip_id}/versions/{version_number}/label",
    response_model=TripVersionRead,
    deprecated=True,
    tags=["results"],
)
async def patch_trip_version_label(
    version_number: int,
    payload: VersionPatchRequest,
    access: AccessDep,
    session: SessionDep,
) -> TripVersionRead:
    """Keep the former label endpoint as a deprecated alias."""
    require_editor(access)
    if "label" not in payload.model_fields_set:
        raise HTTPException(status_code=422, detail="label is required")
    return await _patch_version_fields(
        version_number,
        {"label": payload.label},
        access,
        session,
    )


@router.patch(
    "/trips/{trip_id}/versions/{version_number}/note",
    response_model=TripVersionRead,
    deprecated=True,
    tags=["results"],
)
async def patch_trip_version_note(
    version_number: int,
    payload: VersionPatchRequest,
    access: AccessDep,
    session: SessionDep,
) -> TripVersionRead:
    """Keep the former note endpoint as a deprecated alias."""
    require_editor(access)
    if "note" not in payload.model_fields_set:
        raise HTTPException(status_code=422, detail="note is required")
    return await _patch_version_fields(
        version_number,
        {"note": payload.note},
        access,
        session,
    )


@router.get("/trips/{trip_id}/budget", tags=["results"])
async def get_budget(access: AccessDep, session: SessionDep) -> dict[str, object]:
    """Return the latest persisted budget snapshot."""
    version = await session.scalar(
        select(TripVersion)
        .where(TripVersion.trip_id == access.trip.id)
        .order_by(TripVersion.version_number.desc())
    )
    if version is None:
        raise HTTPException(status_code=404, detail="Resource not found")
    value = version.budget_snapshot.get("budget", {})
    return (
        {str(key): item for key, item in value.items()}
        if isinstance(value, dict)
        else {}
    )


@router.get("/trips/{trip_id}/approvals", tags=["approvals"])
async def list_approvals(
    access: AccessDep,
    session: SessionDep,
) -> list[dict[str, object]]:
    """List approval requests without auto-approving any action."""
    rows = await session.scalars(
        select(ApprovalRequest)
        .where(ApprovalRequest.trip_id == access.trip.id)
        .order_by(ApprovalRequest.created_at)
    )
    return [
        {
            "id": row.id,
            "trip_id": row.trip_id,
            "action_type": row.action_type.value,
            "payload": row.payload,
            "status": row.status.value,
            "decided_at": row.decided_at,
        }
        for row in rows
    ]


async def _decide_approval(
    approval_id: UUID,
    approved: bool,
    request: Request,
    user: CurrentUser,
    session: SessionDep,
) -> dict[str, object]:
    """Apply an explicit approval decision after checking trip access."""
    approval = await session.get(ApprovalRequest, approval_id)
    if approval is None:
        raise HTTPException(status_code=404, detail="Resource not found")
    access = await get_trip_access(approval.trip_id, user, session)
    require_editor(access)
    if approval.status != ApprovalStatus.PENDING:
        raise HTTPException(
            status_code=409, detail="Approval request is no longer pending"
        )
    await request.app.state.planning_service.resolve_approval(approval_id, approved)
    await session.refresh(approval)
    return {"id": approval.id, "status": approval.status.value}


@router.post("/approvals/{approval_id}/approve", tags=["approvals"])
async def approve_approval(
    approval_id: UUID,
    request: Request,
    user: CurrentUser,
    session: SessionDep,
) -> dict[str, object]:
    """Explicitly approve a pending booking or payment action."""
    return await _decide_approval(approval_id, True, request, user, session)


@router.post("/approvals/{approval_id}/reject", tags=["approvals"])
async def reject_approval(
    approval_id: UUID,
    request: Request,
    user: CurrentUser,
    session: SessionDep,
) -> dict[str, object]:
    """Explicitly reject a pending booking or payment action."""
    return await _decide_approval(approval_id, False, request, user, session)


@router.post("/trips/{trip_id}/collaborators", tags=["sharing"])
async def add_collaborator(
    payload: CollaboratorRequest,
    access: AccessDep,
    user: CurrentUser,
    session: SessionDep,
) -> dict[str, object]:
    """Add or update a collaborator as the trip owner."""
    require_owner(access)
    if payload.role == CollaboratorRole.OWNER:
        raise HTTPException(status_code=422, detail="Owner role cannot be assigned")
    collaborator = await session.scalar(
        select(User).where(User.email == payload.email.lower())
    )
    if collaborator is None or collaborator.id == user.id:
        raise HTTPException(status_code=404, detail="Resource not found")
    existing = await session.scalar(
        select(TripCollaborator).where(
            TripCollaborator.trip_id == access.trip.id,
            TripCollaborator.user_id == collaborator.id,
        )
    )
    if existing is None:
        existing = TripCollaborator(
            trip_id=access.trip.id, user_id=collaborator.id, role=payload.role
        )
        session.add(existing)
    else:
        existing.role = payload.role
    await session.commit()
    return {"user_id": collaborator.id, "role": payload.role.value}


@router.delete("/trips/{trip_id}/collaborators", status_code=204, tags=["sharing"])
async def remove_collaborator(
    email: str,
    access: AccessDep,
    session: SessionDep,
) -> None:
    """Remove a collaborator as the trip owner."""
    require_owner(access)
    row = await session.scalar(
        select(TripCollaborator)
        .join(User, User.id == TripCollaborator.user_id)
        .where(TripCollaborator.trip_id == access.trip.id, User.email == email.lower())
    )
    if row is not None:
        await session.delete(row)
        await session.commit()


@router.post(
    "/trips/{trip_id}/share-links", response_model=ShareLinkResponse, tags=["sharing"]
)
async def create_share_link(
    payload: ShareLinkRequest,
    access: AccessDep,
    session: SessionDep,
) -> ShareLinkResponse:
    """Create an expiring read-only or editor link."""
    require_owner(access)
    expires_at = payload.expires_at
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=UTC)
    if expires_at <= datetime.now(UTC):
        raise HTTPException(status_code=422, detail="expires_at must be in the future")
    link = SharedTripLink(
        trip_id=access.trip.id,
        token=secrets.token_urlsafe(32),
        expires_at=expires_at,
        permission=payload.permission,
    )
    session.add(link)
    await session.commit()
    return ShareLinkResponse(
        token=link.token,
        trip_id=link.trip_id,
        expires_at=link.expires_at,
        permission=link.permission,
    )


@router.get("/shared/{token}", response_model=SharedTripResponse, tags=["sharing"])
async def get_shared_trip(token: str, session: SessionDep) -> SharedTripResponse:
    """Read an unexpired shared trip without granting mutation access."""
    link = await session.scalar(
        select(SharedTripLink).where(SharedTripLink.token == token)
    )
    if link is None:
        raise HTTPException(status_code=404, detail="Resource not found")
    expires_at = link.expires_at
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=UTC)
    if expires_at <= datetime.now(UTC):
        raise HTTPException(status_code=404, detail="Resource not found")
    trip = await session.get(Trip, link.trip_id)
    if trip is None:
        raise HTTPException(status_code=404, detail="Resource not found")
    version = await session.scalar(
        select(TripVersion)
        .where(TripVersion.trip_id == trip.id)
        .order_by(TripVersion.version_number.desc())
    )
    detail = None
    if version is not None:
        snapshot = version.budget_snapshot
        detail = VersionDetail(
            version=TripVersionRead.model_validate(version),
            itinerary=version.itinerary,
            budget=snapshot.get("budget", {}),
            validation=snapshot.get("validation", {}),
        )
    return SharedTripResponse(trip=TripRead.model_validate(trip), version=detail)


@router.get("/tools/status", tags=["tools"])
async def tools_status(request: Request, user: CurrentUser) -> dict[str, object]:
    """Show provider availability without returning credentials."""
    settings = get_settings()
    registry = getattr(request.app.state, "tool_registry", None)
    available_names = set(registry.names()) if registry is not None else set()
    return {
        "providers": {
            name: {
                "configured": bool(
                    getattr(settings, f"{name}_api_key", None)
                    or settings.use_fake_providers
                ),
                "available": name in available_names,
            }
            for name in sorted({"google_maps", "weather", "gemini", "openai"})
        }
    }
