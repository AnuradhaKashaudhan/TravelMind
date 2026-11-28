"""Pure itinerary and budget comparison for trip versions."""

from __future__ import annotations

from decimal import Decimal
from typing import Any


def _decimal(value: object) -> Decimal:
    """Convert a JSON/Decimal value to a Decimal without float arithmetic."""
    if value is None:
        return Decimal("0")
    if isinstance(value, Decimal):
        return value
    try:
        return Decimal(str(value))
    except (TypeError, ValueError):
        return Decimal("0")


def _items(itinerary: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Flatten itinerary days/items into stable keys."""
    result: dict[str, dict[str, Any]] = {}
    for day in itinerary.get("days", []) if isinstance(itinerary, dict) else []:
        if not isinstance(day, dict):
            continue
        day_number = day.get("day_number")
        for index, item in enumerate(day.get("items", []) or []):
            if not isinstance(item, dict):
                continue
            key = str(item.get("id") or f"{day_number}:{item.get('title', '')}:{index}")
            result[key] = {**item, "_day_number": day_number}
    return result


def diff_itinerary(
    from_itinerary: dict[str, Any],
    to_itinerary: dict[str, Any],
) -> list[dict[str, Any]]:
    """Return deterministic item additions, removals, and changes."""
    before = _items(from_itinerary)
    after = _items(to_itinerary)
    changes: list[dict[str, Any]] = []
    for key in sorted(before.keys() & after.keys()):
        if before[key] != after[key]:
            changes.append(
                {
                    "type": "changed",
                    "item_key": key,
                    "from": before[key],
                    "to": after[key],
                }
            )
    for key in sorted(before.keys() - after.keys()):
        changes.append({"type": "removed", "item_key": key, "item": before[key]})
    for key in sorted(after.keys() - before.keys()):
        changes.append({"type": "added", "item_key": key, "item": after[key]})
    return changes


def diff_budget(
    from_snapshot: dict[str, Any],
    to_snapshot: dict[str, Any],
) -> dict[str, Any]:
    """Calculate Decimal money deltas for totals and budget categories."""
    before = from_snapshot.get("budget", {}) if isinstance(from_snapshot, dict) else {}
    after = to_snapshot.get("budget", {}) if isinstance(to_snapshot, dict) else {}
    before = before if isinstance(before, dict) else {}
    after = after if isinstance(after, dict) else {}

    before_total_estimated = _decimal(before.get("total_estimated"))
    after_total_estimated = _decimal(after.get("total_estimated"))
    before_total_allocated = _decimal(before.get("total_allocated"))
    after_total_allocated = _decimal(after.get("total_allocated"))
    before_budget = _decimal(before.get("total_budget"))
    after_budget = _decimal(after.get("total_budget"))

    allocations: dict[str, dict[str, Decimal]] = {}
    before_allocations = before.get("allocations", [])
    after_allocations = after.get("allocations", [])
    before_allocations = (
        before_allocations if isinstance(before_allocations, list) else []
    )
    after_allocations = after_allocations if isinstance(after_allocations, list) else []

    def allocation_map(
        rows: list[object],
    ) -> dict[str, dict[str, Decimal]]:
        result: dict[str, dict[str, Decimal]] = {}
        for row in rows:
            if not isinstance(row, dict):
                continue
            category = str(row.get("category", ""))
            if category:
                result[category] = {
                    "allocated": _decimal(row.get("allocated_amount")),
                    "estimated": _decimal(row.get("estimated_amount")),
                }
        return result

    before_map = allocation_map(before_allocations)
    after_map = allocation_map(after_allocations)
    for category in sorted(set(before_map) | set(after_map)):
        empty = {"allocated": Decimal("0"), "estimated": Decimal("0")}
        old = before_map.get(category, empty)
        new = after_map.get(category, empty)
        allocations[category] = {
            "allocated_delta": new["allocated"] - old["allocated"],
            "estimated_delta": new["estimated"] - old["estimated"],
        }

    return {
        "currency": after.get("currency", before.get("currency")),
        "total_budget_delta": after_budget - before_budget,
        "total_allocated_delta": after_total_allocated - before_total_allocated,
        "total_estimated_delta": after_total_estimated - before_total_estimated,
        "allocations": allocations,
    }


def diff_versions(
    from_number: int,
    to_number: int,
    from_itinerary: dict[str, Any],
    to_itinerary: dict[str, Any],
    from_snapshot: dict[str, Any],
    to_snapshot: dict[str, Any],
) -> dict[str, Any]:
    """Compose a public, JSON-serializable version diff."""
    budget_delta = diff_budget(from_snapshot, to_snapshot)
    before_days = {
        int(day["day_number"]): day
        for day in (
            from_itinerary.get("days", []) if isinstance(from_itinerary, dict) else []
        )
        if isinstance(day, dict) and day.get("day_number") is not None
    }
    after_days = {
        int(day["day_number"]): day
        for day in (
            to_itinerary.get("days", []) if isinstance(to_itinerary, dict) else []
        )
        if isinstance(day, dict) and day.get("day_number") is not None
    }
    before_items = _items(from_itinerary)
    after_items = _items(to_itinerary)

    items_added = [
        {"item_key": key, "item": after_items[key]}
        for key in sorted(after_items.keys() - before_items.keys())
    ]
    items_removed = [
        {"item_key": key, "item": before_items[key]}
        for key in sorted(before_items.keys() - after_items.keys())
    ]
    items_moved: list[dict[str, Any]] = []
    items_modified: list[dict[str, Any]] = []
    for key in sorted(before_items.keys() & after_items.keys()):
        before = before_items[key]
        after = after_items[key]
        if before["_day_number"] != after["_day_number"]:
            items_moved.append(
                {
                    "item_key": key,
                    "from_day": before["_day_number"],
                    "to_day": after["_day_number"],
                }
            )
        comparable_before = {k: v for k, v in before.items() if k != "_day_number"}
        comparable_after = {k: v for k, v in after.items() if k != "_day_number"}
        if comparable_before != comparable_after:
            items_modified.append({"item_key": key, "from": before, "to": after})

    before_validation = (
        from_snapshot.get("validation", {}) if isinstance(from_snapshot, dict) else {}
    )
    after_validation = (
        to_snapshot.get("validation", {}) if isinstance(to_snapshot, dict) else {}
    )
    before_validation = before_validation if isinstance(before_validation, dict) else {}
    after_validation = after_validation if isinstance(after_validation, dict) else {}
    before_passed = bool(before_validation.get("passed"))
    after_passed = bool(after_validation.get("passed"))

    before_budget = (
        from_snapshot.get("budget", {}) if isinstance(from_snapshot, dict) else {}
    )
    after_budget = (
        to_snapshot.get("budget", {}) if isinstance(to_snapshot, dict) else {}
    )
    before_budget = before_budget if isinstance(before_budget, dict) else {}
    after_budget = after_budget if isinstance(after_budget, dict) else {}

    return {
        "from_version": from_number,
        "to_version": to_number,
        "itinerary_changes": diff_itinerary(from_itinerary, to_itinerary),
        "days_added": [
            {"day_number": number, "day": after_days[number]}
            for number in sorted(after_days.keys() - before_days.keys())
        ],
        "days_removed": [
            {"day_number": number, "day": before_days[number]}
            for number in sorted(before_days.keys() - after_days.keys())
        ],
        "days_changed": [
            {
                "day_number": number,
                "from": before_days[number],
                "to": after_days[number],
            }
            for number in sorted(before_days.keys() & after_days.keys())
            if before_days[number] != after_days[number]
        ],
        "items_added": items_added,
        "items_removed": items_removed,
        "items_moved": items_moved,
        "items_modified": items_modified,
        "cost_delta": budget_delta,
        "total_cost_delta": _decimal(after_budget.get("total_estimated"))
        - _decimal(before_budget.get("total_estimated")),
        "validation_status_change": {
            "from": "passed" if before_passed else "issues",
            "to": "passed" if after_passed else "issues",
            "changed": before_passed != after_passed,
        },
        "budget_delta": budget_delta,
    }
