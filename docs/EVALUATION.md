# Evaluation harness

Run from the root with `make eval`, which executes the runner in the backend
container. Fake-provider mode is the default: the script forces the fake LLM and
tools before importing the application, requires `USE_FAKE_PROVIDERS=true`, and
does not make network provider calls. Use `--scenario solo-budget` to select
one case, or repeat the option. `--live` requires a configured provider key and
refuses fake-provider mode.

Versioned JSON fixtures are in
`backend/app/evaluation/fixtures/v1/`: solo budget, couple, accessible family,
group, business, tight budget, long trip, and infeasible budget. They include
explicit dates, party size/type, budget, and constraints.

Each run writes `docs/evaluation/latest.json` and `latest.md`. Per-scenario
metrics include budget estimate accuracy, caught/fixed validation issues,
status, verified-place ratio, estimated itinerary share, timed-schedule
validity, reduce-budget replan impact and untouched-day equality, memory
retrieval hit, wall latency, token/cost totals, retries, and fallbacks. Aggregate
latency uses nearest-rank p50/p95. The fake-mode runner checks its summary
against `baseline.json` and exits nonzero on regression.

Baseline changes require a complete fake-mode run in Docker, review of all
scenario results, and a focused explanation in the pull request. Never update
the baseline just to make a failing result pass. Live mode is diagnostic and
does not alter the fake baseline.
