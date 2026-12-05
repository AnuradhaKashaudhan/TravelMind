"""Scenario evaluation against the real planning service."""

from __future__ import annotations

import json
import math
import statistics
import time
from collections import Counter
from datetime import date
from datetime import time as datetime_time
from decimal import Decimal
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

from pydantic import BaseModel, Field
from sqlalchemy import select

from app.core.config import get_settings
from app.core.security import hash_password
from app.db.session import SessionFactory
from app.models.enums import AgentRunStatus, TravelerType, TripStatus
from app.models.execution import AgentRun
from app.models.trip import Trip, TripVersion
from app.models.user import User
from app.schemas.agent_io import (
    BudgetReport,
    ItineraryPlan,
    ValidationReport,
)
from app.services.planning_service import PlanningService
from app.services.replanning_service import ReduceBudget, ReplanningService

FIXTURE_DIR = Path(__file__).parent / "fixtures" / "v1"
ROOT = Path(__file__).resolve().parents[3]
DEFAULT_OUTPUT_DIR = ROOT / "docs" / "evaluation"


class EvaluationScenario(BaseModel):
    """Versioned planning scenario and expected user constraints."""

    version: int = Field(ge=1)
    id: str
    title: str
    origin: str
    destination: str
    start_date: date
    end_date: date
    traveler_count: int = Field(ge=1)
    traveler_type: TravelerType
    budget: Decimal = Field(gt=0)
    currency: str
    constraints: list[str]


def load_scenarios(scenario_ids: set[str] | None = None) -> list[EvaluationScenario]:
    """Load and validate fixture files in stable ID order."""
    scenarios = [
        EvaluationScenario.model_validate_json(path.read_text(encoding="utf-8"))
        for path in sorted(FIXTURE_DIR.glob("*.json"))
    ]
    if scenario_ids:
        scenarios = [scenario for scenario in scenarios if scenario.id in scenario_ids]
        found = {scenario.id for scenario in scenarios}
        missing = scenario_ids - found
        if missing:
            raise ValueError(f"Unknown evaluation scenario(s): {sorted(missing)}")
    if not scenarios:
        raise ValueError("No evaluation scenarios selected")
    return scenarios


def _request_text(scenario: EvaluationScenario) -> str:
    """Produce a stable natural-language request from the fixture."""
    constraints = "; ".join(scenario.constraints)
    request = (
        f"Plan {scenario.title} from {scenario.origin} to {scenario.destination} "
        f"for {scenario.traveler_count} {scenario.traveler_type.value} traveler(s), "
        f"from {scenario.start_date.isoformat()} through "
        f"{scenario.end_date.isoformat()}. "
        f"The total budget is {scenario.currency} {scenario.budget}. "
        f"Requirements: {constraints}."
    )
    context = {
        "destination": scenario.destination,
        "origin": scenario.origin,
        "start_date": scenario.start_date.isoformat(),
        "end_date": scenario.end_date.isoformat(),
        "traveler_count": scenario.traveler_count,
        "traveler_type": scenario.traveler_type.value,
        "budget": str(scenario.budget),
        "currency": scenario.currency,
        "interests": scenario.constraints,
        "accessibility": [
            item
            for item in scenario.constraints
            if any(
                keyword in item.casefold()
                for keyword in ("wheelchair", "step-free", "accessible")
            )
        ],
        "food": [
            item
            for item in scenario.constraints
            if any(keyword in item.casefold() for keyword in ("meal", "dining", "food"))
        ],
        "travel_style": constraints,
    }
    return (
        f"{request}\n\nStructured trip context: {json.dumps(context, sort_keys=True)}"
    )


async def _create_trip(scenario: EvaluationScenario) -> tuple[Trip, User]:
    """Create an isolated owner and trip for a scenario run."""
    async with SessionFactory() as session:
        async with session.begin():
            user = User(
                email=f"evaluation-{uuid4()}@example.invalid",
                hashed_password=hash_password(uuid4().hex),
                full_name="Evaluation Runner",
            )
            session.add(user)
            await session.flush()
            trip = Trip(
                user_id=user.id,
                title=scenario.title,
                origin=scenario.origin,
                destination=scenario.destination,
                start_date=scenario.start_date,
                end_date=scenario.end_date,
                traveler_count=scenario.traveler_count,
                traveler_type=scenario.traveler_type,
                total_budget=scenario.budget,
                currency=scenario.currency,
                requirements={
                    "origin": scenario.origin,
                    "destination": scenario.destination,
                    "start_date": scenario.start_date.isoformat(),
                    "end_date": scenario.end_date.isoformat(),
                    "traveler_count": scenario.traveler_count,
                    "traveler_type": scenario.traveler_type.value,
                    "budget": str(scenario.budget),
                    "currency": scenario.currency,
                    "constraints": scenario.constraints,
                },
            )
            session.add(trip)
            await session.flush()
            return trip, user


async def _latest_version(trip_id: UUID) -> TripVersion | None:
    """Read the latest immutable plan snapshot for a trip."""
    async with SessionFactory() as session:
        return await session.scalar(
            select(TripVersion)
            .where(TripVersion.trip_id == trip_id)
            .order_by(TripVersion.version_number.desc())
        )


def _schedule_checks(plan: ItineraryPlan | None) -> tuple[int, int]:
    """Count itinerary days whose timed items are ordered and non-overlapping."""
    if plan is None:
        return 0, 0
    valid_days = 0
    for day in plan.days:
        scheduled: list[tuple[datetime_time, datetime_time]] = []
        valid = True
        for item in day.items:
            if item.start_time is None and item.end_time is None:
                continue
            if item.start_time is None or item.end_time is None:
                valid = False
                continue
            scheduled.append((item.start_time, item.end_time))
        scheduled.sort(key=lambda interval: interval[0])
        valid = valid and all(start < end for start, end in scheduled)
        valid = valid and all(
            previous_end <= next_start
            for (_, previous_end), (next_start, _) in zip(
                scheduled, scheduled[1:], strict=False
            )
            if previous_end is not None and next_start is not None
        )
        valid_days += int(valid)
    return valid_days, len(plan.days)


def _result_data(state: dict[str, Any], agent_name: str) -> dict[str, Any] | None:
    """Find the JSON result payload for a named agent."""
    results = state.get("results", {})
    if not isinstance(results, dict):
        return None
    for result in results.values():
        if isinstance(result, dict) and result.get("agent_name") == agent_name:
            data = result.get("data")
            return data if isinstance(data, dict) else None
    return None


def _task_metrics(state: dict[str, Any]) -> tuple[int, int, int, Decimal]:
    """Aggregate token, retry, fallback, and cost data from task states."""
    tasks = state.get("task_states", {})
    if not isinstance(tasks, dict):
        tasks = {}
    tokens = retries = fallbacks = 0
    cost = Decimal(0)
    plan = state.get("plan", {})
    if isinstance(plan, dict) and plan.get("rationale") == "fallback":
        fallbacks += 1
    for task in tasks.values():
        if not isinstance(task, dict):
            continue
        attempts = task.get("attempts", 1)
        retries += max(0, int(attempts) - 1) if isinstance(attempts, int) else 0
        fallbacks += int(bool(task.get("degraded_input_note")))
        usage = task.get("token_usage", {})
        if isinstance(usage, dict):
            total = usage.get("total_tokens", 0)
            tokens += int(total) if isinstance(total, (int, float)) else 0
            cost += Decimal(str(usage.get("estimated_cost_usd", 0)))
    return tokens, retries, fallbacks, cost


async def _run_scenario(
    service: PlanningService,
    replanning_service: ReplanningService,
    scenario: EvaluationScenario,
) -> dict[str, Any]:
    """Plan a scenario, evaluate quality, and verify targeted budget replanning."""
    trip, _ = await _create_trip(scenario)
    request_text = _request_text(scenario)
    run_id = await service.create_planning_run(trip.id, request_text)
    started = time.perf_counter()
    run_info = await service.run_planning(run_id, trip.id, request_text)
    latency_ms = round((time.perf_counter() - started) * 1000)

    async with SessionFactory() as session:
        root_run = await session.get(AgentRun, run_id)
        saved = (root_run.output or {}).get("state", {}) if root_run else {}
    state = saved if isinstance(saved, dict) else {}
    budget_data = _result_data(state, "budget")
    itinerary_data = _result_data(state, "itinerary")
    validation_data = _result_data(state, "validation")
    budget = BudgetReport.model_validate(budget_data) if budget_data else None
    itinerary = (
        ItineraryPlan.model_validate(state["itinerary_plan"])
        if state.get("itinerary_plan")
        else (ItineraryPlan.model_validate(itinerary_data) if itinerary_data else None)
    )
    validation = (
        ValidationReport.model_validate(state["validation_report"])
        if state.get("validation_report")
        else (
            ValidationReport.model_validate(validation_data)
            if validation_data
            else None
        )
    )
    items = [
        item for day in (itinerary.days if itinerary else []) for item in day.items
    ]
    place_items = [item for item in items if item.place_id]
    valid_days, total_days = _schedule_checks(itinerary)
    token_count, retry_count, fallback_count, cost = _task_metrics(state)
    final_violations = len(validation.issues) if validation else 0
    initial_violations = int(
        state.get("initial_constraint_violations", final_violations)
    )
    fixed_violations = int(
        state.get(
            "fixed_constraint_violations",
            max(0, initial_violations - final_violations),
        )
    )
    status = (
        "failed"
        if run_info.status == AgentRunStatus.FAILED
        else "completed_with_issues"
        if validation and validation.issues
        else "planned"
    )

    replan_correct = False
    replan_details: dict[str, Any] = {"ran": False, "correct": False}
    if status != "failed":
        change = ReduceBudget(percent=Decimal("5"))
        replan_id, impact = await replanning_service.create_replan_run(
            trip.id,
            change,
        )
        before = await _latest_version(trip.id)
        replan_info = await replanning_service.execute_replan(
            replan_id,
            trip.id,
            change,
            impact,
        )
        after = await _latest_version(trip.id)
        expected = {"budget", "itinerary", "validation"}
        expected_only = set(impact.rerun) == expected
        untouched_identical = _untouched_days_identical(
            before.itinerary if before else {},
            after.itinerary if after else {},
            set(impact.affected_days),
        )
        replan_correct = (
            replan_info.status == TripStatus.PLANNED.value
            and expected_only
            and untouched_identical
        )
        replan_details = {
            "ran": True,
            "correct": replan_correct,
            "rerun": impact.rerun,
            "reused": impact.reused,
            "affected_days": impact.affected_days,
            "untouched_days_identical": untouched_identical,
            "status": replan_info.status,
        }

    return {
        "id": scenario.id,
        "status": status,
        "budget_accuracy": _budget_accuracy(budget),
        "constraint_violations_caught": initial_violations,
        "constraint_violations_fixed": fixed_violations,
        "verified_place_ratio": (
            sum(item.verified for item in place_items) / len(place_items)
            if place_items
            else 0.0
        ),
        "estimated_itinerary_share": (
            sum(item.is_estimate for item in items) / len(items) if items else 0.0
        ),
        "schedule_valid_days": valid_days,
        "schedule_days": total_days,
        "schedule_validity": valid_days / total_days if total_days else 0.0,
        "replan_correct": replan_correct,
        "replan": replan_details,
        "memory_retrieval_hit": bool(state.get("memory_context")),
        "latency_ms": latency_ms,
        "tokens": token_count,
        "estimated_cost_usd": str(cost),
        "retries": retry_count,
        "fallbacks": fallback_count,
    }


def _budget_accuracy(budget: BudgetReport | None) -> float:
    """Return one minus normalized absolute budget estimation error."""
    if budget is None or budget.total_budget <= 0:
        return 0.0
    return max(
        0.0,
        min(
            1.0,
            float(
                Decimal(1)
                - abs(budget.total_estimated - budget.total_allocated)
                / budget.total_budget
            ),
        ),
    )


def _untouched_days_identical(
    before: dict[str, Any],
    after: dict[str, Any],
    affected_days: set[int],
) -> bool:
    """Check that the replan leaves every untouched day byte-for-byte equivalent."""
    before_days = {
        day.get("day_number"): day
        for day in before.get("days", [])
        if isinstance(day, dict)
    }
    after_days = {
        day.get("day_number"): day
        for day in after.get("days", [])
        if isinstance(day, dict)
    }
    untouched = set(before_days) - affected_days
    return all(before_days[number] == after_days.get(number) for number in untouched)


def _percentile(values: list[int], percentile: float) -> int:
    """Compute a deterministic nearest-rank percentile."""
    if not values:
        return 0
    ordered = sorted(values)
    index = max(0, math.ceil(percentile * len(ordered)) - 1)
    return ordered[index]


def aggregate_metrics(scenarios: list[dict[str, Any]]) -> dict[str, Any]:
    """Aggregate individual run measurements into stable report fields."""
    count = len(scenarios)
    statuses = Counter(item["status"] for item in scenarios)
    return {
        "scenario_count": count,
        "status_distribution": {
            status: statuses.get(status, 0)
            for status in ("planned", "completed_with_issues", "failed")
        },
        "average_budget_accuracy": (
            statistics.fmean(item["budget_accuracy"] for item in scenarios)
            if count
            else 0.0
        ),
        "constraint_violations_caught": sum(
            item["constraint_violations_caught"] for item in scenarios
        ),
        "constraint_violations_fixed": sum(
            item["constraint_violations_fixed"] for item in scenarios
        ),
        "verified_place_ratio": (
            statistics.fmean(item["verified_place_ratio"] for item in scenarios)
            if count
            else 0.0
        ),
        "estimated_itinerary_share": (
            statistics.fmean(item["estimated_itinerary_share"] for item in scenarios)
            if count
            else 0.0
        ),
        "schedule_validity": (
            statistics.fmean(item["schedule_validity"] for item in scenarios)
            if count
            else 0.0
        ),
        "replan_correctness": (
            sum(item["replan_correct"] for item in scenarios) / count if count else 0.0
        ),
        "memory_retrieval_hit_rate": (
            sum(item["memory_retrieval_hit"] for item in scenarios) / count
            if count
            else 0.0
        ),
        "p50_latency_ms": _percentile([item["latency_ms"] for item in scenarios], 0.50),
        "p95_latency_ms": _percentile([item["latency_ms"] for item in scenarios], 0.95),
        "average_tokens_per_trip": (
            statistics.fmean(item["tokens"] for item in scenarios) if count else 0
        ),
        "average_cost_per_trip_usd": str(
            sum(
                (Decimal(item["estimated_cost_usd"]) for item in scenarios),
                Decimal(0),
            )
            / max(1, count)
        ),
        "retry_count": sum(item["retries"] for item in scenarios),
        "fallback_count": sum(item["fallbacks"] for item in scenarios),
    }


def _baseline_failures(report: dict[str, Any], baseline: dict[str, Any]) -> list[str]:
    """Return fake-mode metrics that fall outside the committed thresholds."""
    metrics = report["summary"]
    thresholds = baseline["thresholds"]
    failures: list[str] = []
    comparisons = {
        "average_budget_accuracy": ("average_budget_accuracy_min", "min"),
        "constraint_violations_caught": ("constraint_violations_caught_min", "min"),
        "constraint_violations_fixed": ("constraint_violations_fixed_min", "min"),
        "verified_place_ratio": ("verified_place_ratio_min", "min"),
        "estimated_itinerary_share": ("estimated_itinerary_share_max", "max"),
        "schedule_validity": ("schedule_validity_min", "min"),
        "replan_correctness": ("replan_correctness_min", "min"),
        "memory_retrieval_hit_rate": ("memory_retrieval_hit_rate_min", "min"),
        "p50_latency_ms": ("p50_latency_ms_max", "max"),
        "p95_latency_ms": ("p95_latency_ms_max", "max"),
        "average_tokens_per_trip": ("average_tokens_per_trip_max", "max"),
        "average_cost_per_trip_usd": ("average_cost_per_trip_usd_max", "max"),
        "retry_count": ("retry_count_max", "max"),
        "fallback_count": ("fallback_count_max", "max"),
    }
    for metric, (threshold_name, direction) in comparisons.items():
        observed = Decimal(str(metrics[metric]))
        threshold = Decimal(str(thresholds[threshold_name]))
        if (direction == "min" and observed < threshold) or (
            direction == "max" and observed > threshold
        ):
            failures.append(metric)
    if metrics["status_distribution"]["failed"] > thresholds["failed_scenarios_max"]:
        failures.append("failed_scenarios")
    return failures


def _markdown_report(report: dict[str, Any]) -> str:
    """Render a concise Markdown summary and scenario table."""
    summary = report["summary"]
    rows = [
        "| Scenario | Status | Budget accuracy | Violations caught/fixed | "
        "Verified places | Estimates | Schedule | Memory hit | Replan | "
        "Latency | Tokens | Retries/fallbacks |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for item in report["scenarios"]:
        rows.append(
            f"| {item['id']} | {item['status']} | "
            f"{item['budget_accuracy']:.3f} | "
            f"{item['constraint_violations_caught']}/"
            f"{item['constraint_violations_fixed']} | "
            f"{item['verified_place_ratio']:.3f} | "
            f"{item['estimated_itinerary_share']:.3f} | "
            f"{item['schedule_validity']:.3f} | "
            f"{item['memory_retrieval_hit']} | {item['replan_correct']} | "
            f"{item['latency_ms']} ms | {item['tokens']} | "
            f"{item['retries']}/{item['fallbacks']} |"
        )
    return "\n".join(
        [
            "# Evaluation report",
            "",
            f"Mode: **{report['mode']}** · "
            f"fixture version: **{report['fixture_version']}**",
            "",
            f"Scenarios: {summary['scenario_count']} · statuses: "
            f"{json.dumps(summary['status_distribution'], sort_keys=True)}",
            "",
            f"Budget accuracy: {summary['average_budget_accuracy']:.3f}; "
            f"verified-place ratio: {summary['verified_place_ratio']:.3f}; "
            f"estimate share: {summary['estimated_itinerary_share']:.3f}; "
            f"schedule validity: {summary['schedule_validity']:.3f}; "
            f"replan correctness: {summary['replan_correctness']:.3f}.",
            "",
            f"Constraint violations caught/fixed: "
            f"{summary['constraint_violations_caught']}/"
            f"{summary['constraint_violations_fixed']}; "
            f"memory retrieval hit rate: "
            f"{summary['memory_retrieval_hit_rate']:.3f}.",
            "",
            f"Latency p50/p95: "
            f"{summary['p50_latency_ms']}/{summary['p95_latency_ms']} ms; "
            f"average tokens/cost: {summary['average_tokens_per_trip']:.1f} / "
            f"${summary['average_cost_per_trip_usd']}; retries/fallbacks: "
            f"{summary['retry_count']}/{summary['fallback_count']}.",
            "",
            *rows,
            "",
            "Fake-mode figures are deterministic application estimates, "
            "not live travel data.",
            "",
        ]
    )


async def run_evaluation(
    *,
    scenario_ids: set[str] | None = None,
    live: bool = False,
    output_dir: Path = DEFAULT_OUTPUT_DIR,
) -> dict[str, Any]:
    """Execute selected fixtures through the application lifespan and write reports."""
    settings = get_settings()
    if not live and not settings.use_fake_providers:
        raise RuntimeError("Fake evaluation requires USE_FAKE_PROVIDERS=true")
    if live and settings.use_fake_providers:
        raise RuntimeError("Live evaluation refuses fake-provider mode")

    from app.main import app

    scenarios = load_scenarios(scenario_ids)
    results: list[dict[str, Any]] = []
    async with app.router.lifespan_context(app):
        service: PlanningService = app.state.planning_service
        replanning_service = app.state.replanning_service
        for scenario in scenarios:
            results.append(await _run_scenario(service, replanning_service, scenario))

    report: dict[str, Any] = {
        "schema_version": 1,
        "mode": "live" if live else "fake",
        "fixture_version": 1,
        "scenarios": results,
        "summary": aggregate_metrics(results),
    }
    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / "latest.json").write_text(
        json.dumps(report, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    (output_dir / "latest.md").write_text(
        _markdown_report(report),
        encoding="utf-8",
    )
    if not live:
        baseline_path = output_dir / "baseline.json"
        baseline = json.loads(baseline_path.read_text(encoding="utf-8"))
        failures = _baseline_failures(report, baseline)
        if failures:
            raise AssertionError(
                "Fake evaluation regressed against baseline: " + ", ".join(failures)
            )
    return report
