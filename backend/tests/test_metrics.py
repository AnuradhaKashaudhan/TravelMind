"""Tests for bounded Prometheus metric aggregation."""

from app.core.metrics import MetricsRegistry


def test_metrics_registry_renders_counter_gauge_and_histogram() -> None:
    """Render collected values with Prometheus-compatible labels and buckets."""
    registry = MetricsRegistry()
    registry.increment("travelmind_tool_calls_total", tool="places", status="success")
    registry.set_gauge("travelmind_active_runs", 2)
    registry.observe(
        "travelmind_agent_task_duration_seconds",
        0.25,
        agent="destination",
    )

    rendered = registry.render()

    assert 'travelmind_tool_calls_total{status="success",tool="places"} 1' in rendered
    assert "travelmind_active_runs 2" in rendered
    assert (
        'travelmind_agent_task_duration_seconds_bucket{agent="destination",le="+Inf"} 1'
        in rendered
    )
    assert (
        'travelmind_agent_task_duration_seconds_count{agent="destination"} 1'
        in rendered
    )
