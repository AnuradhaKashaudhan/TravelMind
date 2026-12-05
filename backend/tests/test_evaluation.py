"""Tests for the versioned evaluation fixtures and regression thresholds."""

import json
import os
from decimal import Decimal
from pathlib import Path

from app.evaluation.runner import _baseline_failures, _task_metrics, load_scenarios

_REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
_EVALUATION_DIR = Path(
    os.environ.get(
        "EVALUATION_OUTPUT_DIR",
        str(_REPOSITORY_ROOT / "docs" / "evaluation"),
    )
)


def test_evaluation_fixtures_cover_all_required_scenarios() -> None:
    """Keep the eight required planning cases available at fixture version 1."""
    scenarios = load_scenarios()

    assert len(scenarios) == 8
    assert {scenario.version for scenario in scenarios} == {1}
    assert {scenario.id for scenario in scenarios} == {
        "solo-budget",
        "couple",
        "family-accessibility",
        "group",
        "business",
        "tight-budget",
        "long-trip",
        "infeasible-budget",
    }


def test_fake_evaluation_regression_guard_rejects_lower_quality() -> None:
    """Compare every aggregate against the committed fake-mode thresholds."""
    baseline = json.loads(
        (_EVALUATION_DIR / "baseline.json").read_text(encoding="utf-8")
    )
    thresholds = baseline["thresholds"]
    summary = {
        "average_budget_accuracy": thresholds["average_budget_accuracy_min"],
        "constraint_violations_caught": thresholds["constraint_violations_caught_min"],
        "constraint_violations_fixed": thresholds["constraint_violations_fixed_min"],
        "verified_place_ratio": thresholds["verified_place_ratio_min"],
        "estimated_itinerary_share": thresholds["estimated_itinerary_share_max"],
        "schedule_validity": thresholds["schedule_validity_min"],
        "replan_correctness": thresholds["replan_correctness_min"],
        "memory_retrieval_hit_rate": thresholds["memory_retrieval_hit_rate_min"],
        "p50_latency_ms": thresholds["p50_latency_ms_max"],
        "p95_latency_ms": thresholds["p95_latency_ms_max"],
        "average_tokens_per_trip": thresholds["average_tokens_per_trip_max"],
        "average_cost_per_trip_usd": thresholds["average_cost_per_trip_usd_max"],
        "retry_count": thresholds["retry_count_max"],
        "fallback_count": thresholds["fallback_count_max"],
        "status_distribution": {"failed": 0},
    }
    report = {"mode": "fake", "summary": summary}

    assert _baseline_failures(report, baseline) == []

    summary["average_budget_accuracy"] = -0.01
    assert "average_budget_accuracy" in _baseline_failures(report, baseline)

    latest_path = _EVALUATION_DIR / "latest.json"
    if latest_path.exists():
        latest = json.loads(latest_path.read_text(encoding="utf-8"))
        assert latest["mode"] == "fake"
        assert latest["summary"]["scenario_count"] == 8
        assert _baseline_failures(latest, baseline) == []


def test_task_metrics_count_supervisor_fallback() -> None:
    """Include the deterministic fallback plan in the evaluation fallback count."""
    assert _task_metrics({"plan": {"rationale": "fallback"}}) == (
        0,
        0,
        1,
        Decimal(0),
    )
