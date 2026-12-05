# Evaluation results

Measured with the eight versioned fixtures in fake-provider mode inside the
backend container. The canonical machine-readable report and summary table are
`docs/evaluation/latest.json` and `docs/evaluation/latest.md`; regression
thresholds and the reviewed aggregate baseline are in
`docs/evaluation/baseline.json`.

| Metric | Verified fake-mode result |
|---|---:|
| Scenarios | 8 |
| Status distribution | 7 planned, 1 completed with issues, 0 failed |
| Average budget accuracy | 0.263 |
| Constraint violations caught / fixed | 1 / 0 |
| Verified-place ratio / estimate share | 1.000 / 1.000 |
| Schedule validity | 1.000 |
| Reduce-budget replan correctness | 1.000 |
| Memory retrieval hit rate | 0.000 |
| p50 / p95 latency | 5,179 / 9,521 ms |
| Tokens / estimated cost per trip | 1,986 / $0.00 |
| Retries / fallback plans | 0 / 8 |

Fake estimates are deterministic and are not live travel data. The infeasible
budget scenario finishes with issues; no validation violations were fixed in
this run, and the supervisor used its deterministic fallback plan in each
scenario.
