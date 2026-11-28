"""Phase 8 itinerary version diffing and immutable restore tests."""

from collections.abc import AsyncIterator
from decimal import Decimal
from uuid import UUID, uuid4

import httpx
import pytest
import pytest_asyncio
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db
from app.main import app
from app.models.enums import CollaboratorRole
from app.models.sharing import TripCollaborator
from app.models.trip import TripVersion
from app.models.user import User
from app.services.version_diff import diff_budget, diff_itinerary


@pytest_asyncio.fixture
async def client(db_session: object) -> AsyncIterator[httpx.AsyncClient]:
    """Create an API client with the real test database session."""

    async def override_db() -> AsyncIterator[object]:
        yield db_session

    app.dependency_overrides[get_db] = override_db
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        yield client
    app.dependency_overrides.clear()


def test_pure_diff_uses_decimal_money_deltas() -> None:
    """Itinerary changes and budget totals use deterministic Decimal arithmetic."""
    before = {
        "days": [
            {
                "day_number": 1,
                "items": [{"id": "a", "title": "Old", "estimated_cost": "10.25"}],
            }
        ]
    }
    after = {
        "days": [
            {
                "day_number": 1,
                "items": [{"id": "a", "title": "New", "estimated_cost": "12.50"}],
            }
        ]
    }
    itinerary = diff_itinerary(before, after)
    assert itinerary == [
        {
            "type": "changed",
            "item_key": "a",
            "from": {
                "id": "a",
                "title": "Old",
                "estimated_cost": "10.25",
                "_day_number": 1,
            },
            "to": {
                "id": "a",
                "title": "New",
                "estimated_cost": "12.50",
                "_day_number": 1,
            },
        }
    ]
    budget_delta = diff_budget(
        {
            "budget": {
                "total_budget": "500.00",
                "total_allocated": "300.00",
                "total_estimated": "250.00",
                "allocations": [
                    {
                        "category": "food",
                        "allocated_amount": "100.00",
                        "estimated_amount": "80.00",
                    }
                ],
            }
        },
        {
            "budget": {
                "currency": "USD",
                "total_budget": "550.00",
                "total_allocated": "320.00",
                "total_estimated": "275.25",
                "allocations": [
                    {
                        "category": "food",
                        "allocated_amount": "130.00",
                        "estimated_amount": "95.25",
                    }
                ],
            }
        },
    )
    assert budget_delta["total_budget_delta"] == Decimal("50.00")
    assert budget_delta["total_allocated_delta"] == Decimal("20.00")
    assert budget_delta["total_estimated_delta"] == Decimal("25.25")
    assert budget_delta["allocations"]["food"]["allocated_delta"] == Decimal("30.00")
    assert budget_delta["allocations"]["food"]["estimated_delta"] == Decimal("15.25")


async def _register(
    client: httpx.AsyncClient,
    email: str,
) -> tuple[dict[str, object], str]:
    """Register an account and return its public body and access token."""
    response = await client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": "CorrectHorseBattery9!",
            "full_name": "Phase Eight",
        },
    )
    assert response.status_code == 201
    body = response.json()
    return body, str(body["tokens"]["access_token"])


@pytest.mark.asyncio
async def test_version_diff_restore_patch_and_authorization(
    client: httpx.AsyncClient,
    db_session: AsyncSession,
) -> None:
    """Owner/editor may operate versions; viewers and outsiders receive 404."""
    _, owner_token = await _register(client, f"{uuid4().hex}@example.com")
    _, editor_token = await _register(client, f"{uuid4().hex}@example.com")
    _, viewer_token = await _register(client, f"{uuid4().hex}@example.com")
    _, other_token = await _register(client, f"{uuid4().hex}@example.com")
    owner_headers = {"Authorization": f"Bearer {owner_token}"}
    created = await client.post(
        "/api/v1/trips",
        headers=owner_headers,
        json={
            "title": "Version trip",
            "destination": "Jaipur",
            "traveler_count": 2,
            "total_budget": "500.00",
            "currency": "USD",
        },
    )
    assert created.status_code == 201
    trip_id = UUID(str(created.json()["id"]))

    editor_user = await db_session.scalar(
        select(User).where(User.email == (await _me(client, editor_token))["email"])
    )
    viewer_user = await db_session.scalar(
        select(User).where(User.email == (await _me(client, viewer_token))["email"])
    )
    assert editor_user is not None
    assert viewer_user is not None
    db_session.add_all(
        [
            TripCollaborator(
                trip_id=trip_id, user_id=editor_user.id, role=CollaboratorRole.EDITOR
            ),
            TripCollaborator(
                trip_id=trip_id, user_id=viewer_user.id, role=CollaboratorRole.VIEWER
            ),
        ]
    )
    db_session.add_all(
        [
            TripVersion(
                trip_id=trip_id,
                version_number=1,
                itinerary={
                    "days": [
                        {"day_number": 1, "items": [{"id": "a", "title": "Museum"}]}
                    ]
                },
                budget_snapshot={
                    "budget": {
                        "currency": "USD",
                        "total_budget": "500.00",
                        "total_allocated": "300.00",
                        "total_estimated": "250.00",
                    }
                },
                created_by="test",
            ),
            TripVersion(
                trip_id=trip_id,
                version_number=2,
                itinerary={
                    "days": [{"day_number": 1, "items": [{"id": "b", "title": "Fort"}]}]
                },
                budget_snapshot={
                    "budget": {
                        "currency": "USD",
                        "total_budget": "550.00",
                        "total_allocated": "320.00",
                        "total_estimated": "275.25",
                    }
                },
                created_by="test",
            ),
        ]
    )
    await db_session.commit()

    editor_headers = {"Authorization": f"Bearer {editor_token}"}
    viewer_headers = {"Authorization": f"Bearer {viewer_token}"}
    other_headers = {"Authorization": f"Bearer {other_token}"}

    diffed = await client.get(
        f"/api/v1/trips/{trip_id}/versions/1/diff/2", headers=viewer_headers
    )
    assert diffed.status_code == 200
    assert diffed.json()["budget_delta"]["total_estimated_delta"] == "25.25"

    patched = await client.patch(
        f"/api/v1/trips/{trip_id}/versions/1",
        headers=editor_headers,
        json={"label": "Stable", "note": "Before changes"},
    )
    assert patched.status_code == 200
    assert patched.json()["label"] == "Stable"
    assert patched.json()["note"] == "Before changes"

    viewer_patch = await client.patch(
        f"/api/v1/trips/{trip_id}/versions/1",
        headers=viewer_headers,
        json={"label": "Forbidden"},
    )
    assert viewer_patch.status_code == 404
    outsider_restore = await client.post(
        f"/api/v1/trips/{trip_id}/versions/1/restore", headers=other_headers
    )
    assert outsider_restore.status_code == 404
    viewer_restore = await client.post(
        f"/api/v1/trips/{trip_id}/versions/1/restore", headers=viewer_headers
    )
    assert viewer_restore.status_code == 404

    restored = await client.post(
        f"/api/v1/trips/{trip_id}/versions/1/restore", headers=editor_headers
    )
    assert restored.status_code == 201
    assert restored.json()["version_number"] == 3
    assert restored.json()["itinerary"]["days"][0]["items"][0]["title"] == "Museum"
    assert restored.json()["change_reason"] == "Restored from version 1"

    original = await db_session.scalar(
        select(TripVersion).where(
            TripVersion.trip_id == trip_id,
            TripVersion.version_number == 1,
        )
    )
    assert original is not None
    assert original.itinerary["days"][0]["items"][0]["title"] == "Museum"


@pytest.mark.asyncio
async def test_legacy_diff_label_and_note_routes_remain_compatible(
    client: httpx.AsyncClient,
    db_session: AsyncSession,
) -> None:
    """Legacy version URLs remain functional and the old diff URL is deprecated."""
    _, owner_token = await _register(client, f"{uuid4().hex}@example.com")
    headers = {"Authorization": f"Bearer {owner_token}"}
    created = await client.post(
        "/api/v1/trips",
        headers=headers,
        json={
            "title": "Legacy aliases",
            "destination": "Manali",
            "traveler_count": 1,
            "total_budget": "500.00",
            "currency": "USD",
        },
    )
    assert created.status_code == 201
    trip_id = UUID(created.json()["id"])
    db_session.add_all(
        [
            TripVersion(
                trip_id=trip_id,
                version_number=1,
                itinerary={"days": []},
                budget_snapshot={},
                created_by="test",
            ),
            TripVersion(
                trip_id=trip_id,
                version_number=2,
                itinerary={"days": []},
                budget_snapshot={},
                created_by="test",
            ),
        ]
    )
    await db_session.commit()

    old_diff = await client.get(
        f"/api/v1/trips/{trip_id}/diff/1/2",
        headers=headers,
    )
    label = await client.patch(
        f"/api/v1/trips/{trip_id}/versions/1/label",
        headers=headers,
        json={"label": "Legacy label"},
    )
    note = await client.patch(
        f"/api/v1/trips/{trip_id}/versions/1/note",
        headers=headers,
        json={"note": "Legacy note"},
    )
    assert old_diff.status_code == 200
    assert label.status_code == 200
    assert label.json()["label"] == "Legacy label"
    assert note.status_code == 200
    assert note.json()["note"] == "Legacy note"
    old_diff_operation = app.openapi()["paths"][
        "/api/v1/trips/{trip_id}/diff/{a}/{b}"
    ]["get"]
    assert old_diff_operation["deprecated"] is True


async def _me(client: httpx.AsyncClient, token: str) -> dict[str, object]:
    """Fetch public identity for a test account."""
    response = await client.get(
        "/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"}
    )
    assert response.status_code == 200
    return response.json()
