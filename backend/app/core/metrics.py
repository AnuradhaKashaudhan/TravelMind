"""Small thread-safe Prometheus metrics registry for application runtime data."""

from __future__ import annotations

import threading
from collections import defaultdict

_HISTOGRAM_BUCKETS = (0.01, 0.05, 0.1, 0.5, 1.0, 5.0, 30.0)


class MetricsRegistry:
    """Collect bounded-cardinality counters, gauges, and histograms."""

    def __init__(self) -> None:
        """Create empty metric collections and their synchronization lock."""
        self._lock = threading.Lock()
        self._counters: dict[tuple[str, tuple[tuple[str, str], ...]], float] = (
            defaultdict(float)
        )
        self._gauges: dict[tuple[str, tuple[tuple[str, str], ...]], float] = {}
        self._histograms: dict[
            tuple[str, tuple[tuple[str, str], ...]],
            tuple[int, float, tuple[int, ...]],
        ] = {}

    def increment(self, name: str, amount: float = 1, **labels: str) -> None:
        """Increment a named counter."""
        key = (name, tuple(sorted(labels.items())))
        with self._lock:
            self._counters[key] += amount

    def set_gauge(self, name: str, value: float, **labels: str) -> None:
        """Set a named gauge."""
        key = (name, tuple(sorted(labels.items())))
        with self._lock:
            self._gauges[key] = value

    def observe(self, name: str, value: float, **labels: str) -> None:
        """Observe a value in a fixed-bucket histogram."""
        key = (name, tuple(sorted(labels.items())))
        with self._lock:
            count, total, bucket_counts = self._histograms.get(
                key,
                (0, 0.0, tuple(0 for _ in _HISTOGRAM_BUCKETS) + (0,)),
            )
            updated = tuple(
                current + int(value <= bound)
                for current, bound in zip(
                    bucket_counts[:-1],
                    _HISTOGRAM_BUCKETS,
                    strict=True,
                )
            ) + (bucket_counts[-1] + 1,)
            self._histograms[key] = (count + 1, total + value, updated)

    def render(self) -> str:
        """Render counters, gauges, and histograms in Prometheus text format."""
        lines: list[str] = []
        declared: set[tuple[str, str]] = set()
        with self._lock:
            for (name, labels), value in sorted(self._counters.items()):
                if (name, "counter") not in declared:
                    lines.append(f"# TYPE {name} counter")
                    declared.add((name, "counter"))
                lines.append(f"{name}{_labels(labels)} {value:g}")
            for (name, labels), value in sorted(self._gauges.items()):
                if (name, "gauge") not in declared:
                    lines.append(f"# TYPE {name} gauge")
                    declared.add((name, "gauge"))
                lines.append(f"{name}{_labels(labels)} {value:g}")
            for (name, labels), (count, total, buckets) in sorted(
                self._histograms.items()
            ):
                if (name, "histogram") not in declared:
                    lines.append(f"# TYPE {name} histogram")
                    declared.add((name, "histogram"))
                for bound, bucket_count in zip(
                    (*_HISTOGRAM_BUCKETS, None),
                    buckets,
                    strict=True,
                ):
                    bucket_labels = tuple(
                        sorted(
                            (*labels, ("le", "+Inf" if bound is None else str(bound)))
                        )
                    )
                    lines.append(
                        f"{name}_bucket{_labels(bucket_labels)} {bucket_count}"
                    )
                lines.append(f"{name}_sum{_labels(labels)} {total:g}")
                lines.append(f"{name}_count{_labels(labels)} {count}")
        return "\n".join(lines) + ("\n" if lines else "")


def _labels(labels: tuple[tuple[str, str], ...]) -> str:
    """Escape and format Prometheus label pairs."""
    if not labels:
        return ""
    values = []
    for key, raw_value in labels:
        value = raw_value.replace("\\", "\\\\").replace("\n", "\\n").replace('"', '\\"')
        values.append(f'{key}="{value}"')
    return "{" + ",".join(values) + "}"


metrics = MetricsRegistry()
