"""Fake-provider Phase 8 memory and partial-replanning demonstration."""

from __future__ import annotations

import asyncio
import json
import os
import uuid
from typing import Any

import httpx
import websockets

RESEARCH_TASKS = {
    "destination",
    "transport",
    "accommodation",
    "weather",
    "activity",
    "local_intelligence",
}


async def stream_run(
    *,
    ws_base: str,
    trip_id: str,
    run_id: str,
    token: str,
    terminal_events: set[str],
) -> list[dict[str, Any]]:
    """Replay and stream a run, printing stable lines and preserving payloads."""
    events: list[dict[str, Any]] = []
    async with websockets.connect(
        f"{ws_base}/api/v1/ws/trips/{trip_id}/runs/{run_id}"
        f"?access_token={token}&last_seq=0"
    ) as socket:
        while True:
            raw = await asyncio.wait_for(socket.recv(), timeout=30)
            event: dict[str, Any] = json.loads(raw)
            if event.get("event_type") is None:
                continue
            events.append(event)
            event_type = str(event["event_type"])
            task_key = event.get("task_key") or "-"
            line = f"{event.get('sequence') or 0} {event_type} {task_key}"
            if event_type == "replan_impact_computed":
                line += (
                    f" rerun={json.dumps(event['payload'].get('rerun', []))}"
                    f" reused={json.dumps(event['payload'].get('reused', []))}"
                )
            print(line)
            if event_type == "run_failed":
                raise RuntimeError(f"Run {run_id} failed: {event.get('payload')}")
            if event_type in terminal_events:
                return events


async def get_version(
    client: httpx.AsyncClient,
    headers: dict[str, str],
    trip_id: str,
    number: int,
) -> dict[str, Any]:
    """Fetch one immutable version detail and raise on API errors."""
    response = await client.get(
        f"/api/v1/trips/{trip_id}/versions/{number}",
        headers=headers,
    )
    response.raise_for_status()
    return response.json()


async def wait_for_successful_run(
    client: httpx.AsyncClient,
    headers: dict[str, str],
    run_id: str,
) -> None:
    """Wait until persisted run state is terminal before starting dependent work."""
    for _ in range(600):
        response = await client.get(f"/api/v1/runs/{run_id}", headers=headers)
        response.raise_for_status()
        status = response.json()["status"]
        if status == "succeeded":
            return
        if status in {"failed", "cancelled", "interrupted"}:
            raise RuntimeError(f"Run {run_id} ended with status {status}")
        await asyncio.sleep(0.05)
    raise TimeoutError(f"Run {run_id} did not complete within 30 seconds")


def summarize_diff(diff: dict[str, Any]) -> dict[str, Any]:
    """Keep the demo readable while retaining all semantic changes and deltas."""
    return {
        "from_version": diff["from_version"],
        "to_version": diff["to_version"],
        "days_added": [item["day_number"] for item in diff["days_added"]],
        "days_removed": [item["day_number"] for item in diff["days_removed"]],
        "days_changed": [item["day_number"] for item in diff["days_changed"]],
        "items_added": [
            {
                "item_key": item["item_key"],
                "title": item["item"].get("title"),
            }
            for item in diff["items_added"]
        ],
        "items_removed": [
            {
                "item_key": item["item_key"],
                "title": item["item"].get("title"),
            }
            for item in diff["items_removed"]
        ],
        "items_moved": diff["items_moved"],
        "items_modified": [
            {
                "item_key": item["item_key"],
                "from_title": item["from"].get("title"),
                "to_title": item["to"].get("title"),
            }
            for item in diff["items_modified"]
        ],
        "cost_delta": diff["cost_delta"],
        "total_cost_delta": diff["total_cost_delta"],
        "validation_status_change": diff["validation_status_change"],
    }


async def main() -> None:
    """Register, plan, replan, diff, replace, and restore using fake providers."""
    base_url = os.getenv("TRAVELMIND_API_URL", "http://localhost:8000")
    email = f"replan-demo-{uuid.uuid4().hex[:8]}@example.com"
    password = "DemoPassword123!"
    async with httpx.AsyncClient(base_url=base_url, timeout=30) as client:
        registered = await client.post(
            "/api/v1/auth/register",
            json={"email": email, "password": password, "full_name": "Replan Demo"},
        )
        registered.raise_for_status()
        token = registered.json()["tokens"]["access_token"]
        headers = {"Authorization": f"Bearer {token}"}

        trip_response = await client.post(
            "/api/v1/trips",
            headers=headers,
            json={
                "title": "Phase 8 replan demo",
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
        trip_id = str(trip_response.json()["id"])
        plan = await client.post(
            f"/api/v1/trips/{trip_id}/plan",
            headers=headers,
            json={"user_request": "Plan a grounded three-day Manali trip."},
        )
        plan.raise_for_status()
        initial_run_id = str(plan.json()["run_id"])
        ws_base = base_url.replace("http://", "ws://").replace("https://", "wss://")
        await stream_run(
            ws_base=ws_base,
            trip_id=trip_id,
            run_id=initial_run_id,
            token=token,
            terminal_events={"run_completed"},
        )
        await wait_for_successful_run(client, headers, initial_run_id)

        memories: list[dict[str, Any]] = []
        for _ in range(500):
            memory_response = await client.get(
                "/api/v1/me/memories",
                headers=headers,
            )
            memory_response.raise_for_status()
            memories = memory_response.json()
            if memories:
                break
            await asyncio.sleep(0.01)
        if not memories:
            raise RuntimeError("Replan demo failed: memories are empty after planning")
        print(f"memories_count={len(memories)}")

        preview = await client.post(
            f"/api/v1/trips/{trip_id}/replan/preview",
            headers=headers,
            json={"kind": "reduce_budget", "percent": "20"},
        )
        preview.raise_for_status()
        print("reduce_budget_preview:")
        print(json.dumps(preview.json(), indent=2))

        replan = await client.post(
            f"/api/v1/trips/{trip_id}/replan",
            headers=headers,
            json={"kind": "reduce_budget", "percent": "20"},
        )
        replan.raise_for_status()
        replan_run_id = str(replan.json()["run_id"])
        reduce_events = await stream_run(
            ws_base=ws_base,
            trip_id=trip_id,
            run_id=replan_run_id,
            token=token,
            terminal_events={"replan_completed"},
        )
        await wait_for_successful_run(client, headers, replan_run_id)
        started = {
            str(event.get("task_key"))
            for event in reduce_events
            if event.get("event_type") == "task_started"
        }
        if started != {"budget", "itinerary", "validation"}:
            raise RuntimeError(
                "reduce_budget started unexpected tasks: " + repr(sorted(started))
            )
        if any(task in RESEARCH_TASKS for task in started):
            raise RuntimeError("reduce_budget started a research agent task")
        impact_events = [
            event
            for event in reduce_events
            if event.get("event_type") == "replan_impact_computed"
        ]
        if not impact_events:
            raise RuntimeError("replan_impact_computed event was not emitted")
        impact_payload = impact_events[-1]["payload"]
        if set(impact_payload.get("rerun", [])) != {
            "budget",
            "itinerary",
            "validation",
        }:
            raise RuntimeError("Unexpected reduce_budget impact payload")
        if not impact_payload.get("reused"):
            raise RuntimeError("reduce_budget did not report reused tasks")

        budget_diff_response = await client.get(
            f"/api/v1/trips/{trip_id}/versions/1/diff/2",
            headers=headers,
        )
        budget_diff_response.raise_for_status()
        budget_diff = budget_diff_response.json()
        print("v1_v2_diff:")
        print(json.dumps(summarize_diff(budget_diff), indent=2))
        print(
            "v1_v2_budget_delta="
            f"{budget_diff['cost_delta']['total_budget_delta']}"
        )
        print(
            "v1_v2_estimated_cost_delta="
            f"{budget_diff['cost_delta']['total_estimated_delta']}"
        )

        version_one = await get_version(client, headers, trip_id, 1)
        activity_title: str | None = None
        for day in version_one["itinerary"].get("days", []):
            for item in day.get("items", []):
                if item.get("item_type") == "activity":
                    activity_title = item.get("title")
                    break
            if activity_title:
                break
        if not activity_title:
            raise RuntimeError("Version 1 has no activity to replace")
        replacement_payload = {
            "kind": "replace_activity",
            "item_id": activity_title,
            "replacement": "Manali Nature Park",
        }
        replace_preview = await client.post(
            f"/api/v1/trips/{trip_id}/replan/preview",
            headers=headers,
            json=replacement_payload,
        )
        replace_preview.raise_for_status()
        print("replace_activity_impact:")
        print(json.dumps(replace_preview.json(), indent=2))
        replace = await client.post(
            f"/api/v1/trips/{trip_id}/replan",
            headers=headers,
            json=replacement_payload,
        )
        replace.raise_for_status()
        replace_run_id = str(replace.json()["run_id"])
        await stream_run(
            ws_base=ws_base,
            trip_id=trip_id,
            run_id=replace_run_id,
            token=token,
            terminal_events={"replan_completed"},
        )
        await wait_for_successful_run(client, headers, replace_run_id)
        replace_diff = await client.get(
            f"/api/v1/trips/{trip_id}/versions/2/diff/3",
            headers=headers,
        )
        replace_diff.raise_for_status()
        print("v2_v3_diff:")
        print(json.dumps(summarize_diff(replace_diff.json()), indent=2))

        version_two = await get_version(client, headers, trip_id, 2)
        restored = await client.post(
            f"/api/v1/trips/{trip_id}/versions/1/restore",
            headers=headers,
        )
        restored.raise_for_status()
        print("restored_version:")
        restored_body = restored.json()
        print(
            json.dumps(
                {
                    "version_number": restored_body["version_number"],
                    "change_reason": restored_body["change_reason"],
                },
                indent=2,
            )
        )
        version_one_after = await get_version(client, headers, trip_id, 1)
        version_two_after = await get_version(client, headers, trip_id, 2)
        for key in ("itinerary", "budget", "validation"):
            if version_one_after.get(key) != version_one.get(key):
                raise RuntimeError(f"Restore mutated version 1 field {key}")
            if version_two_after.get(key) != version_two.get(key):
                raise RuntimeError(f"Restore mutated version 2 field {key}")

        versions = await client.get(
            f"/api/v1/trips/{trip_id}/versions",
            headers=headers,
        )
        versions.raise_for_status()
        print("versions:")
        print(
            json.dumps(
                [
                    {
                        "version_number": version["version_number"],
                        "change_reason": version["change_reason"],
                    }
                    for version in versions.json()
                ],
                indent=2,
            )
        )


if __name__ == "__main__":
    asyncio.run(main())
