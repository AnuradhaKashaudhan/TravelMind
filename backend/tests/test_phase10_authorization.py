"""Phase 10 route-authorization inventory and role matrix."""

from collections.abc import AsyncIterator, Callable
from uuid import uuid4

import httpx
import pytest
import pytest_asyncio
from fastapi import HTTPException
from fastapi.routing import APIRoute
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.routing import WebSocketRoute

from app.api.dependencies import (
    get_current_user,
    get_trip_access,
    require_editor,
    require_owner,
)
from app.api.routes.ws import router as websocket_router
from app.api.routes_api import router as api_router
from app.api.routes_auth import router as auth_router
from app.db.session import get_db
from app.main import app
from app.models.enums import CollaboratorRole
from app.models.sharing import TripCollaborator
from app.models.trip import Trip
from app.models.user import User

_ROUTE_POLICIES: dict[tuple[str, str], str] = {
    ("POST", "/api/v1/auth/register"): "public",
    ("POST", "/api/v1/auth/login"): "public",
    ("POST", "/api/v1/auth/refresh"): "public",
    ("POST", "/api/v1/auth/logout"): "public",
    ("GET", "/api/v1/auth/me"): "user",
    ("GET", "/api/v1/me/preferences"): "user",
    ("PUT", "/api/v1/me/preferences"): "user",
    ("GET", "/api/v1/me/memories"): "user",
    ("DELETE", "/api/v1/me/memories/{memory_id}"): "user",
    ("POST", "/api/v1/me/memories/search"): "user",
    ("POST", "/api/v1/trips"): "user",
    ("GET", "/api/v1/trips"): "user",
    ("GET", "/api/v1/trips/{trip_id}"): "trip_read",
    ("PATCH", "/api/v1/trips/{trip_id}"): "trip_edit",
    ("DELETE", "/api/v1/trips/{trip_id}"): "trip_edit",
    ("POST", "/api/v1/trips/{trip_id}/plan"): "trip_edit",
    ("GET", "/api/v1/runs/{run_id}"): "trip_read",
    ("GET", "/api/v1/trips/{trip_id}/runs"): "trip_read",
    ("POST", "/api/v1/runs/{run_id}/clarifications"): "trip_edit",
    ("POST", "/api/v1/runs/{run_id}/resume"): "trip_edit",
    ("POST", "/api/v1/runs/{run_id}/cancel"): "trip_edit",
    ("POST", "/api/v1/trips/{trip_id}/replan/preview"): "trip_edit",
    ("POST", "/api/v1/trips/{trip_id}/replan"): "trip_edit",
    ("POST", "/api/v1/trips/{trip_id}/weather-check"): "trip_edit",
    ("GET", "/api/v1/trips/{trip_id}/versions"): "trip_read",
    ("GET", "/api/v1/trips/{trip_id}/versions/{version_number}"): "trip_read",
    (
        "GET",
        "/api/v1/trips/{trip_id}/versions/{a}/diff/{b}",
    ): "trip_read",
    ("GET", "/api/v1/trips/{trip_id}/diff/{a}/{b}"): "trip_read",
    (
        "POST",
        "/api/v1/trips/{trip_id}/versions/{version_number}/restore",
    ): "trip_edit",
    ("PATCH", "/api/v1/trips/{trip_id}/versions/{version_number}"): "trip_edit",
    (
        "PATCH",
        "/api/v1/trips/{trip_id}/versions/{version_number}/label",
    ): "trip_edit",
    (
        "PATCH",
        "/api/v1/trips/{trip_id}/versions/{version_number}/note",
    ): "trip_edit",
    ("GET", "/api/v1/trips/{trip_id}/budget"): "trip_read",
    ("GET", "/api/v1/trips/{trip_id}/approvals"): "trip_read",
    ("POST", "/api/v1/approvals/{approval_id}/approve"): "trip_edit",
    ("POST", "/api/v1/approvals/{approval_id}/reject"): "trip_edit",
    ("POST", "/api/v1/trips/{trip_id}/collaborators"): "trip_owner",
    ("DELETE", "/api/v1/trips/{trip_id}/collaborators"): "trip_owner",
    ("POST", "/api/v1/trips/{trip_id}/share-links"): "trip_owner",
    ("GET", "/api/v1/shared/{token}"): "capability",
    ("GET", "/api/v1/tools/status"): "user",
    ("GET", "/health"): "public",
    ("GET", "/ready"): "public",
    ("GET", "/metrics"): "public",
    ("GET", "/version"): "public",
    (
        "WEBSOCKET",
        "/api/v1/ws/trips/{trip_id}/runs/{run_id}",
    ): "trip_read",
}

_ROLE_RESULTS: dict[str, dict[str, str]] = {
    "public": {
        "anonymous": "allow",
        "owner": "allow",
        "editor": "allow",
        "viewer": "allow",
        "other user": "allow",
    },
    "capability": {
        "anonymous": "share token",
        "owner": "share token",
        "editor": "share token",
        "viewer": "share token",
        "other user": "share token",
    },
    "user": {
        "anonymous": "401",
        "owner": "own account",
        "editor": "own account",
        "viewer": "own account",
        "other user": "own account",
    },
    "trip_read": {
        "anonymous": "401",
        "owner": "allow",
        "editor": "allow",
        "viewer": "allow",
        "other user": "404",
    },
    "trip_edit": {
        "anonymous": "401",
        "owner": "allow",
        "editor": "allow",
        "viewer": "404",
        "other user": "404",
    },
    "trip_owner": {
        "anonymous": "401",
        "owner": "allow",
        "editor": "404",
        "viewer": "404",
        "other user": "404",
    },
}


def _dependency_calls(route: APIRoute) -> set[Callable[..., object]]:
    """Return all dependency callables, including nested dependencies."""
    calls: set[Callable[..., object]] = set()
    pending = list(route.dependant.dependencies)
    while pending:
        dependency = pending.pop()
        if callable(dependency.call):
            calls.add(dependency.call)
        pending.extend(dependency.dependencies)
    return calls


def _route_entries() -> list[tuple[tuple[str, str], APIRoute | WebSocketRoute]]:
    """Collect included router routes and root routes with their final paths."""
    entries: list[tuple[tuple[str, str], APIRoute | WebSocketRoute]] = []
    for route in auth_router.routes:
        if isinstance(route, APIRoute):
            entries.extend(
                (
                    (method, f"/api/v1{route.path}"),
                    route,
                )
                for method in route.methods - {"HEAD", "OPTIONS"}
            )
    for route in api_router.routes:
        if isinstance(route, APIRoute):
            entries.extend(
                ((method, route.path), route)
                for method in route.methods - {"HEAD", "OPTIONS"}
            )
    for route in websocket_router.routes:
        if isinstance(route, WebSocketRoute):
            entries.append((("WEBSOCKET", route.path), route))
    for route in app.routes:
        if isinstance(route, APIRoute):
            entries.extend(
                ((method, route.path), route)
                for method in route.methods - {"HEAD", "OPTIONS"}
            )
    return entries


def test_every_route_has_an_explicit_authorization_matrix_entry() -> None:
    """Keep the per-route authorization inventory aligned with FastAPI routes."""
    entries = _route_entries()
    actual = {key for key, _ in entries}
    protected: list[APIRoute] = []
    for key, route in entries:
        if _ROUTE_POLICIES.get(key) in {
            "user",
            "trip_read",
            "trip_edit",
            "trip_owner",
        } and isinstance(route, APIRoute):
            protected.append(route)

    assert actual == set(_ROUTE_POLICIES)
    assert all(get_current_user in _dependency_calls(route) for route in protected)
    assert set(_ROLE_RESULTS) == {policy for policy in _ROUTE_POLICIES.values()}
    assert all(
        set(results) == {"anonymous", "owner", "editor", "viewer", "other user"}
        for results in _ROLE_RESULTS.values()
    )
    role_matrix = {
        (key, principal): _ROLE_RESULTS[policy][principal]
        for key, policy in _ROUTE_POLICIES.items()
        for principal in ("anonymous", "owner", "editor", "viewer", "other user")
    }
    assert len(role_matrix) == len(entries) * 5
    assert set(role_matrix) == {
        (key, principal)
        for key in actual
        for principal in ("anonymous", "owner", "editor", "viewer", "other user")
    }


@pytest_asyncio.fixture
async def api_client(db_session: AsyncSession) -> AsyncIterator[httpx.AsyncClient]:
    """Create an API client backed by the isolated PostgreSQL test session."""

    async def override_db() -> AsyncIterator[AsyncSession]:
        yield db_session

    app.dependency_overrides[get_db] = override_db
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(
        transport=transport,
        base_url="http://test",
    ) as client:
        yield client
    app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_anonymous_access_is_rejected_for_every_protected_api_route(
    api_client: httpx.AsyncClient,
) -> None:
    """Every route classified as user/trip protected rejects anonymous calls."""
    for key, route in _route_entries():
        if not isinstance(route, APIRoute):
            continue
        method, template = key
        if _ROUTE_POLICIES[key] not in {
            "user",
            "trip_read",
            "trip_edit",
            "trip_owner",
        }:
            continue

        path = template
        for key in ("trip_id", "run_id", "memory_id", "approval_id"):
            path = path.replace("{" + key + "}", str(uuid4()))
        path = (
            path.replace("{version_number}", "1")
            .replace("{a}", "1")
            .replace("{b}", "2")
        )
        path = path.replace("{token}", "anonymous-test-token")
        response = await api_client.request(method, path, json={})
        assert response.status_code == 401, f"{method} {template}"


@pytest.mark.asyncio
async def test_trip_role_matrix_enforces_every_route_policy(
    db_session: AsyncSession,
) -> None:
    """Exercise every route's mapped trip policy against real access guards."""
    users = {
        name: User(
            email=f"{name.replace(' ', '-')}-{uuid4().hex}@example.com",
            hashed_password="test-hash",
            full_name=name,
        )
        for name in ("owner", "editor", "viewer", "other user")
    }
    db_session.add_all(users.values())
    await db_session.flush()
    trip = Trip(user_id=users["owner"].id, title="Access matrix", destination="Rome")
    db_session.add(trip)
    await db_session.flush()
    db_session.add_all(
        [
            TripCollaborator(
                trip_id=trip.id,
                user_id=users["editor"].id,
                role=CollaboratorRole.EDITOR,
            ),
            TripCollaborator(
                trip_id=trip.id,
                user_id=users["viewer"].id,
                role=CollaboratorRole.VIEWER,
            ),
        ]
    )
    await db_session.commit()

    for _key, policy in _ROUTE_POLICIES.items():
        if policy not in {"trip_read", "trip_edit", "trip_owner"}:
            continue
        for principal, expected in _ROLE_RESULTS[policy].items():
            if principal == "anonymous":
                continue
            if principal == "other user":
                with pytest.raises(HTTPException) as error:
                    await get_trip_access(trip.id, users[principal], db_session)
                assert error.value.status_code == int(expected)
                continue

            access = await get_trip_access(trip.id, users[principal], db_session)
            if policy == "trip_edit":
                if expected == "404":
                    with pytest.raises(HTTPException) as error:
                        require_editor(access)
                    assert error.value.status_code == 404
                else:
                    assert require_editor(access) == access
            elif policy == "trip_owner":
                if expected == "404":
                    with pytest.raises(HTTPException) as error:
                        require_owner(access)
                    assert error.value.status_code == 404
                else:
                    assert require_owner(access) == access
            else:
                assert expected == "allow"
