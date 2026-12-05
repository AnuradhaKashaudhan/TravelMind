"""Authentication, authorization, and application dependency helpers."""

from __future__ import annotations

import hashlib
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Annotated
from uuid import UUID

import structlog
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from redis.exceptions import RedisError
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.security import decode_token
from app.db.session import get_db
from app.models.enums import CollaboratorRole, UserRole
from app.models.execution import AgentRun
from app.models.sharing import TripCollaborator
from app.models.trip import Trip
from app.models.user import User

logger = structlog.get_logger(__name__)
bearer = HTTPBearer(auto_error=False)
SessionDep = Annotated[AsyncSession, Depends(get_db)]


async def get_current_user(
    request: Request,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
    session: SessionDep,
) -> User:
    """Resolve the bearer access token to an active user."""
    if credentials is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required",
            headers={"WWW-Authenticate": "Bearer"},
        )
    payload = decode_token(
        credentials.credentials,
        expected_type="access",
        settings=get_settings(),
    )
    try:
        user_id = UUID(str(payload["sub"]))
    except (KeyError, ValueError) as error:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired token",
        ) from error
    user = await session.get(User, user_id)
    if user is None or not user.is_active:
        raise HTTPException(status_code=401, detail="Invalid or expired token")
    request.state.user_id = user.id
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]


def require_role(*roles: UserRole) -> Callable[[User], Awaitable[User]]:
    """Create a dependency requiring one of the supplied account roles."""

    async def dependency(user: CurrentUser) -> User:
        if user.role not in roles:
            raise HTTPException(status_code=404, detail="Resource not found")
        return user

    return dependency


@dataclass(frozen=True)
class TripAccess:
    """Visible trip and effective collaboration role."""

    trip: Trip
    role: CollaboratorRole


async def get_trip_access(
    trip_id: UUID,
    user: CurrentUser,
    session: SessionDep,
) -> TripAccess:
    """Load a trip visible to the user, hiding unauthorized resources as 404."""
    result = await session.execute(
        select(Trip, TripCollaborator.role)
        .outerjoin(
            TripCollaborator,
            (TripCollaborator.trip_id == Trip.id)
            & (TripCollaborator.user_id == user.id),
        )
        .where(
            Trip.id == trip_id,
            or_(Trip.user_id == user.id, TripCollaborator.user_id == user.id),
        )
    )
    row = result.first()
    if row is None:
        raise HTTPException(status_code=404, detail="Resource not found")
    trip, collaborator_role = row
    return TripAccess(
        trip=trip,
        role=(
            CollaboratorRole.OWNER
            if trip.user_id == user.id
            else CollaboratorRole(collaborator_role)
        ),
    )


async def get_run_access(
    run_id: UUID,
    user: CurrentUser,
    session: SessionDep,
) -> tuple[AgentRun, TripAccess]:
    """Load a run only when its parent trip is visible."""
    run = await session.get(AgentRun, run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="Resource not found")
    access = await get_trip_access(run.trip_id, user, session)
    return run, access


def require_editor(access: TripAccess) -> TripAccess:
    """Reject viewer mutations while preserving the 404 privacy boundary."""
    if access.role == CollaboratorRole.VIEWER:
        raise HTTPException(status_code=404, detail="Resource not found")
    return access


def require_owner(access: TripAccess) -> TripAccess:
    """Restrict collaborator management to the trip owner."""
    if access.role != CollaboratorRole.OWNER:
        raise HTTPException(status_code=404, detail="Resource not found")
    return access


def token_digest(token: str) -> str:
    """Hash a refresh token before storing it in Redis."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


async def redis_setex(request: Request, key: str, seconds: int, value: str) -> None:
    """Store an ephemeral security value, failing open only for Redis outages."""
    redis = getattr(request.app.state, "redis", None)
    if redis is None:
        return
    try:
        await redis.setex(key, seconds, value)
    except RedisError:
        logger.warning("security_redis_unavailable")


async def redis_exists(request: Request, key: str) -> bool:
    """Check a Redis security key, treating an outage as unavailable."""
    redis = getattr(request.app.state, "redis", None)
    if redis is None:
        return False
    try:
        return bool(await redis.exists(key))
    except RedisError:
        logger.warning("security_redis_unavailable")
        return False


async def enforce_counter(
    request: Request,
    *,
    key: str,
    limit: int,
    window_s: int,
) -> tuple[bool, int]:
    """Increment a Redis counter and return whether the request is allowed."""
    redis = getattr(request.app.state, "redis", None)
    if redis is None:
        return True, window_s
    try:
        count = int(await redis.incr(key))
        if count == 1:
            await redis.expire(key, window_s)
        ttl = max(int(await redis.ttl(key)), 1)
        return count <= limit, ttl
    except RedisError:
        logger.warning("rate_limit_redis_unavailable")
        return True, window_s


def utc_now() -> datetime:
    """Return a timezone-aware current timestamp."""
    return datetime.now(UTC)
