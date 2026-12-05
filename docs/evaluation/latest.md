# Evaluation report

Mode: **fake** · fixture version: **1**

Scenarios: 8 · statuses: {"completed_with_issues": 1, "failed": 0, "planned": 7}

Budget accuracy: 0.263; verified-place ratio: 1.000; estimate share: 1.000; schedule validity: 1.000; replan correctness: 1.000.

Constraint violations caught/fixed: 1/0; memory retrieval hit rate: 0.000.

Latency p50/p95: 5179/9521 ms; average tokens/cost: 1986.0 / $0.0; retries/fallbacks: 0/8.

| Scenario | Status | Budget accuracy | Violations caught/fixed | Verified places | Estimates | Schedule | Memory hit | Replan | Latency | Tokens | Retries/fallbacks |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| business | planned | 0.153 | 0/0 | 1.000 | 1.000 | 1.000 | False | True | 8621 ms | 2025 | 0/1 |
| couple | planned | 0.241 | 0/0 | 1.000 | 1.000 | 1.000 | False | True | 9521 ms | 1899 | 0/1 |
| family-accessibility | planned | 0.186 | 0/0 | 1.000 | 1.000 | 1.000 | False | True | 5985 ms | 1921 | 0/1 |
| group | planned | 0.153 | 0/0 | 1.000 | 1.000 | 1.000 | False | True | 5179 ms | 1957 | 0/1 |
| infeasible-budget | completed_with_issues | 0.000 | 1/0 | 1.000 | 1.000 | 1.000 | False | True | 4850 ms | 2061 | 0/1 |
| long-trip | planned | 0.156 | 0/0 | 1.000 | 1.000 | 1.000 | False | True | 5504 ms | 1993 | 0/1 |
| solo-budget | planned | 0.443 | 0/0 | 1.000 | 1.000 | 1.000 | False | True | 4500 ms | 2025 | 0/1 |
| tight-budget | planned | 0.775 | 0/0 | 1.000 | 1.000 | 1.000 | False | True | 4589 ms | 2007 | 0/1 |

Fake-mode figures are deterministic application estimates, not live travel data.
