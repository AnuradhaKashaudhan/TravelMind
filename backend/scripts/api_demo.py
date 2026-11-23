"""Run a no-network Phase 7 API and WebSocket demonstration."""

from __future__ import annotations

import asyncio
import json
import os
import uuid
from typing import Any

import httpx
import websockets
from websockets.exceptions import ConnectionClosedError, ConnectionClosedOK


async def main() -> None:
    """Register, plan, stream events, and print the persisted result."""
    base_url = os.getenv("TRAVELMIND_API_URL", "http://localhost:8000")
    email = f"api-demo-{uuid.uuid4().hex[:8]}@example.com"
    password = "DemoPassword123!"
    async with httpx.AsyncClient(base_url=base_url, timeout=30) as client:
        registered = await client.post(
            "/api/v1/auth/register",
            json={"email": email, "password": password, "full_name": "API Demo"},
        )
        registered.raise_for_status()
        auth = registered.json()
        token = auth["tokens"]["access_token"]
        headers = {"Authorization": f"Bearer {token}"}
        trip_response = await client.post(
            "/api/v1/trips",
            headers=headers,
            json={
                "title": "API demo trip",
                "origin": "Delhi",
                "destination": "Manali",
                "start_date": "2027-01-01",
                "end_date": "2027-01-03",
                "traveler_count": 1,
                "total_budget": "1000.00",
                "currency": "INR",
            },
        )
        trip_response.raise_for_status()
        trip = trip_response.json()
        plan_response = await client.post(
            f"/api/v1/trips/{trip['id']}/plan",
            headers=headers,
            json={"user_request": "Plan a grounded three-day trip."},
        )
        plan_response.raise_for_status()
        run = plan_response.json()
        run_id = run["run_id"]
        print(f"run_id={run_id}")
        websocket_url = base_url.replace("http://", "ws://").replace(
            "https://", "wss://"
        )
        last_seq = 0
        reconnect_attempts = 0
        terminal = False
        while not terminal:
            socket_url = (
                f"{websocket_url}/api/v1/ws/trips/{trip['id']}/runs/{run_id}"
                f"?access_token={token}&last_seq={last_seq}"
            )
            try:
                async with websockets.connect(socket_url) as socket:
                    while True:
                        try:
                            event: dict[str, Any] = await asyncio.wait_for(
                                socket.recv(), 30
                            )
                        except ConnectionClosedOK:
                            terminal = True
                            break
                        except ConnectionClosedError:
                            reconnect_attempts += 1
                            break
                        if isinstance(event, str):
                            event = json.loads(event)
                        if event.get("event_type") is None:
                            continue
                        event_seq = int(event.get("sequence") or 0)
                        last_seq = max(last_seq, event_seq)
                        task_key = event.get("task_key") or "-"
                        print(
                            f"{event_seq} {event.get('event_type')} {task_key}"
                        )
            except ConnectionClosedError:
                reconnect_attempts += 1
            if reconnect_attempts > 3:
                raise RuntimeError("WebSocket reconnect limit exceeded")
            if not terminal:
                await asyncio.sleep(0.25)
        while True:
            status_response = await client.get(
                f"/api/v1/runs/{run_id}", headers=headers
            )
            status_response.raise_for_status()
            status = status_response.json()
            if status["status"] in {"succeeded", "failed"}:
                break
            await asyncio.sleep(0.25)
        versions = await client.get(
            f"/api/v1/trips/{trip['id']}/versions", headers=headers
        )
        versions.raise_for_status()
        print(f"final_status={status['status']}")
        version_list = versions.json()
        if version_list:
            version = version_list[0]
            detail = await client.get(
                f"/api/v1/trips/{trip['id']}/versions/{version['version_number']}",
                headers=headers,
            )
            detail.raise_for_status()
            result = detail.json()
            itinerary = result["itinerary"]
            days = itinerary.get("days", []) if isinstance(itinerary, dict) else []
            if not days:
                print("itinerary=[]")
                raise SystemExit("API demo failed: itinerary is empty")
            print("itinerary:")
            for day in days:
                print(
                    f"  day={day.get('day_number')} "
                    f"date={day.get('date')} "
                    f"summary={day.get('summary') or ''}"
                )
                for item in day.get("items", []):
                    print(
                        f"    {item.get('item_type')} "
                        f"title={item.get('title')}"
                    )
            budget_response = await client.get(
                f"/api/v1/trips/{trip['id']}/budget",
                headers=headers,
            )
            budget_response.raise_for_status()
            budget = budget_response.json()
            print("budget:")
            if not budget:
                raise SystemExit("API demo failed: budget is empty")
            for category, amount in budget.items():
                print(f"  {category}: {amount}")
        else:
            print("itinerary=[]")
            raise SystemExit("API demo failed: no TripVersion was created")


if __name__ == "__main__":
    asyncio.run(main())
