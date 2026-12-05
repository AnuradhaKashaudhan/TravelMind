"""Exercise health, readiness, registration, and fake planning inside the API image."""

from __future__ import annotations

import asyncio
import os
import secrets
from uuid import uuid4

import httpx


async def run() -> None:
    """Run a local production-compose smoke journey without printing credentials."""
    base_url = os.environ.get("SMOKE_API_URL", "http://127.0.0.1:8000")
    async with httpx.AsyncClient(base_url=base_url, timeout=30.0) as client:
        for path in ("/health", "/ready"):
            response = await client.get(path)
            response.raise_for_status()
            print(f"{path}: {response.status_code}")

        registered = await client.post(
            "/api/v1/auth/register",
            json={
                "email": f"smoke-{uuid4().hex}@example.com",
                "password": secrets.token_urlsafe(24),
                "full_name": "Production smoke",
            },
        )
        registered.raise_for_status()
        token = registered.json()["tokens"]["access_token"]
        headers = {"Authorization": f"Bearer {token}"}
        trip_response = await client.post(
            "/api/v1/trips",
            headers=headers,
            json={
                "title": "Production stack smoke",
                "destination": "Portland",
                "origin": "Seattle",
                "start_date": "2027-01-10",
                "end_date": "2027-01-12",
                "traveler_count": 1,
                "total_budget": "900.00",
                "currency": "USD",
            },
        )
        trip_response.raise_for_status()
        trip_id = trip_response.json()["id"]
        plan_response = await client.post(
            f"/api/v1/trips/{trip_id}/plan",
            headers=headers,
            json={
                "user_request": (
                    "Plan a 3 day trip from Seattle to Portland from "
                    "2027-01-10 through 2027-01-12 for one solo traveler "
                    "with a USD 900 budget."
                )
            },
        )
        plan_response.raise_for_status()
        run_id = plan_response.json()["run_id"]
        for _ in range(120):
            run_response = await client.get(f"/api/v1/runs/{run_id}", headers=headers)
            run_response.raise_for_status()
            if run_response.json()["status"] in {
                "succeeded",
                "failed",
                "retrying",
            }:
                status = run_response.json()["status"]
                break
            await asyncio.sleep(1)
        else:
            raise TimeoutError("Planning smoke run did not finish within 120 seconds")
        if status != "succeeded":
            raise RuntimeError(f"Planning smoke run ended with status {status}")
        print("registration: 201")
        print("planning: succeeded")


if __name__ == "__main__":
    asyncio.run(run())
