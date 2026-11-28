"""HTTP API request and response contracts for Phase 7."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from pydantic import Field

from app.models.enums import ApprovalStatus, CollaboratorRole, SharedTripPermission
from app.schemas.common import APIModel
from app.schemas.trips import TripCreate, TripRead, TripVersionRead
from app.schemas.users import UserRead


class AuthTokens(APIModel):
    """Access and rotating refresh credentials."""

    access_token: str
    refresh_token: str
    token_type: str = "bearer"


class LoginRequest(APIModel):
    """Credentials used for login."""

    email: str
    password: str


class RefreshRequest(APIModel):
    """Rotating refresh credential."""

    refresh_token: str = Field(min_length=1)


class LogoutRequest(APIModel):
    """Refresh credential to revoke."""

    refresh_token: str = Field(min_length=1)


class AuthResponse(APIModel):
    """Registration response with the public user and credentials."""

    user: UserRead
    tokens: AuthTokens


class TripCreateRequest(TripCreate):
    """Trip creation with an optional natural-language planning request."""

    natural_language_request: str | None = Field(default=None, max_length=10_000)


class TripPage(APIModel):
    """Paginated trip collection."""

    items: list[TripRead]
    offset: int
    limit: int
    total: int


class PreferenceResponse(APIModel):
    """Public preference payload."""

    id: UUID
    user_id: UUID
    travel_style: str | None
    food_preferences: dict[str, Any]
    accommodation_preferences: dict[str, Any]
    accessibility_needs: dict[str, Any]
    preferred_activities: list[str]


class PlanRequest(APIModel):
    """Start a planning run from a natural-language request."""

    user_request: str = Field(min_length=1, max_length=10_000)


class ClarificationRequest(APIModel):
    """Answers to a clarification pause."""

    answers: dict[str, str | int | float | bool | None] = Field(default_factory=dict)


class RunResponse(APIModel):
    """Current planning run status."""

    run_id: UUID
    trip_id: UUID
    status: str
    requirements: Any | None = None
    plan: Any | None = None
    task_states: dict[str, Any] = Field(default_factory=dict)
    clarification_questions: list[str] = Field(default_factory=list)
    errors: list[str] = Field(default_factory=list)
    interrupted: bool = False


class VersionDetail(APIModel):
    """Trip version with typed result snapshots."""

    version: TripVersionRead
    itinerary: dict[str, Any]
    budget: dict[str, Any]
    validation: dict[str, Any]


class VersionPatchRequest(APIModel):
    """Mutable labels and notes attached to an immutable version."""

    label: str | None = Field(default=None, max_length=200)
    note: str | None = None


class VersionDiffResponse(APIModel):
    """Semantic itinerary changes and Decimal budget deltas between versions."""

    from_version: int
    to_version: int
    itinerary_changes: list[dict[str, Any]] = Field(default_factory=list)
    days_added: list[dict[str, Any]] = Field(default_factory=list)
    days_removed: list[dict[str, Any]] = Field(default_factory=list)
    days_changed: list[dict[str, Any]] = Field(default_factory=list)
    items_added: list[dict[str, Any]] = Field(default_factory=list)
    items_removed: list[dict[str, Any]] = Field(default_factory=list)
    items_moved: list[dict[str, Any]] = Field(default_factory=list)
    items_modified: list[dict[str, Any]] = Field(default_factory=list)
    cost_delta: dict[str, Any] = Field(default_factory=dict)
    total_cost_delta: Decimal = Decimal("0")
    validation_status_change: dict[str, Any] = Field(default_factory=dict)
    budget_delta: dict[str, Any] = Field(default_factory=dict)


class CollaboratorRequest(APIModel):
    """Add a collaborator by account email."""

    email: str
    role: CollaboratorRole = CollaboratorRole.VIEWER


class ShareLinkRequest(APIModel):
    """Create an expiring read-only or editor share link."""

    expires_at: datetime
    permission: SharedTripPermission = SharedTripPermission.VIEWER


class ShareLinkResponse(APIModel):
    """Share link metadata; the raw token is returned only at creation."""

    token: str
    trip_id: UUID
    expires_at: datetime
    permission: SharedTripPermission


class SharedTripResponse(APIModel):
    """Read-only public shared trip response."""

    trip: TripRead
    version: VersionDetail | None = None


class ApprovalDecisionRequest(APIModel):
    """Explicit approval or rejection action."""

    status: ApprovalStatus
