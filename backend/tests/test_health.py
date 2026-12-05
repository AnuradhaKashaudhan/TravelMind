"""Tests for foundational health and version endpoints."""

from collections.abc import AsyncIterator

import httpx
import pytest
from fastapi import Request

from app import main


@pytest.fixture
async def client(monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[httpx.AsyncClient]:
    """Create an HTTP client with infrastructure checks isolated from services."""

    async def healthy_database() -> None:
        return None

    async def healthy_redis(request: Request) -> None:
        return None

    monkeypatch.setattr(main, "check_database", healthy_database)
    monkeypatch.setattr(main, "check_redis", healthy_redis)
    monkeypatch.setattr(main, "check_migrations", healthy_database)
    transport = httpx.ASGITransport(app=main.app)
    async with httpx.AsyncClient(
        transport=transport,
        base_url="http://test",
    ) as test_client:
        yield test_client


@pytest.mark.asyncio
async def test_health_reports_healthy_components(
    client: httpx.AsyncClient,
) -> None:
    """Return a successful health result when both dependencies respond."""
    response = await client.get("/health")

    assert response.status_code == 200
    assert response.json() == {
        "status": "healthy",
        "components": {"database": "healthy", "redis": "healthy"},
    }


@pytest.mark.asyncio
async def test_version_reports_service_metadata(client: httpx.AsyncClient) -> None:
    """Return the service name, version, and configured environment."""
    response = await client.get("/version")

    assert response.status_code == 200
    assert response.json() == {
        "name": "TravelMind API",
        "version": main.VERSION,
        "environment": "development",
    }


@pytest.mark.asyncio
async def test_readiness_checks_database_redis_and_migration_head(
    client: httpx.AsyncClient,
) -> None:
    """Report ready only after all dependencies and migrations are healthy."""
    response = await client.get("/ready")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ready",
        "components": {
            "database": "healthy",
            "redis": "healthy",
            "migrations": "healthy",
        },
    }


@pytest.mark.asyncio
async def test_metrics_are_prometheus_formatted_and_loopback_only(
    client: httpx.AsyncClient,
) -> None:
    """Expose request metrics to local clients but not remote callers."""
    await client.get("/version")
    response = await client.get("/metrics")

    assert response.status_code == 200
    assert "travelmind_http_requests_total" in response.text
    assert "travelmind_http_request_duration_seconds_bucket" in response.text

    remote = httpx.AsyncClient(
        transport=httpx.ASGITransport(app=main.app, client=("203.0.113.4", 1234)),
        base_url="http://test",
    )
    async with remote:
        forbidden = await remote.get("/metrics")
    assert forbidden.status_code == 404


@pytest.mark.asyncio
async def test_request_body_size_limit_rejects_oversized_content(
    client: httpx.AsyncClient,
) -> None:
    """Return a structured 413 before parsing an oversized request body."""
    response = await client.post(
        "/api/v1/auth/register",
        content=b"x" * 1_000_001,
        headers={"content-type": "application/json"},
    )

    assert response.status_code == 413
    assert response.json()["error"]["code"] == "request_too_large"
