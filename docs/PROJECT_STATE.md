# TravelMind project state

## Phase status

Phases 1–9 are implemented: foundation and models; LLM/tools; LangGraph
orchestration; research and planning agents; authenticated API, event streaming,
memory, replanning, immutable trip versions; and the Next.js frontend.

Phase 10 verification is complete. It added evaluation fixtures and a runner,
production settings validation, readiness/metrics, request-size and WebSocket
origin checks, security headers, production Compose assets, CI, and operator
documentation. All requested test and deployment checks passed; historical
test-fixture matches from the secrets scan are documented below.

## Current architecture

- Backend: FastAPI, Pydantic v2, SQLAlchemy async, Alembic, PostgreSQL/pgvector,
  Redis, LangGraph, typed agents and tools.
- Frontend: Next.js App Router, React, TypeScript, Tailwind, generated OpenAPI
  types, Vitest/Testing Library, and Playwright.
- Planning lifecycle: validated requirements and DAG, bounded task execution,
  checkpoints, persisted events/results, deterministic planning/validation,
  bounded targeted repair, and immutable trip versions.
- Security boundaries: Argon2id passwords, short-lived JWT access tokens,
  refresh-token rotation, role-aware trip access, explicit booking/payment
  approvals, bounded request and run controls, and structured credential
  redaction.
- Production assets: multi-target backend image (runtime excludes development
  dependencies), standalone Next.js image, separate Alembic task, PostgreSQL,
  authenticated Redis, and Caddy.

## Phase 10 files

- Evaluation code: `backend/app/evaluation/`, eight version-1 JSON fixtures,
  `backend/scripts/run_evaluation.py`, and `docs/evaluation/`.
- Security and reliability: `backend/app/core/security.py`,
  `backend/app/main.py`, `backend/app/api/routes/ws.py`, associated tests, and
  `frontend/next.config.ts`.
- Delivery: `.github/workflows/ci.yml`, `docker-compose.prod.yml`,
  `backend/Dockerfile`, `frontend/Dockerfile`, `deploy/Caddyfile`, and
  `scripts/smoke_prod.ps1`.
- Documentation: `README.md`, `docs/SECURITY.md`, `docs/DEPLOYMENT.md`,
  `docs/ARCHITECTURE.md`, `docs/API.md`, `docs/AGENTS.md`,
  `docs/TESTING.md`, `docs/EVALUATION.md`, `docs/CONTRIBUTING.md`,
  `CHANGELOG.md`, and `LICENSE` (license selection TODO).

## Verification state

All checks below ran in the backend/frontend containers with fake providers;
`.env` was not opened and no secret values were emitted.

- Backend: 179 passed, 7 skipped, 83% coverage. Ruff passed; mypy reported no
  issues in 98 source files. `alembic check` found no new upgrade operations;
  the selected head is `20261124_01`.
- Authorization: 46 route records have a five-principal matrix (230 expected
  route/role outcomes). All 36 protected HTTP routes reject anonymous requests;
  owner/editor/viewer/other-user policies are exercised through the shared trip
  access guards. The separate executor semaphore-cap test remains in place.
- Production guards, readiness/metrics, cost/quota, recovery, logging, and
  evaluation tests are included in the passing backend suite. The evaluation
  baseline regression tests passed (3 tests); fake evaluation covered all 8
  scenarios with 7 planned, 1 completed with issues, and 0 failed.
- Python dependency audit: no known vulnerabilities; the local editable project
  was skipped because it is not published on PyPI. Bandit found no issues in
  22,409 lines. Gitleaks found two historical `generic-api-key` matches at
  `backend/tests/test_phase7_api.py:93`; both are synthetic test JWT fixtures,
  not active credentials. The current worktree has no match. The findings cannot
  be removed without rewriting repository history.
- Frontend: `npm ci`, lint, typecheck, 16 unit tests, production build, and the
  one-test Playwright journey passed. `npm audit --omit=dev` found 0
  vulnerabilities. `npm ci` reported one low-severity development dependency
  issue and an npm engine warning; the production dependency audit is clean.
- Production Compose configuration validated with `.env.example`. The isolated
  staging production stack built and started in fake mode; the backend smoke
  script passed and the stack/volumes were cleaned up. The nested Docker daemon
  could not resolve the repository bind path, so a transient proxy image
  packaged the unchanged `deploy/Caddyfile`; `pwsh` was unavailable in the
  backend image, so the same Compose flow was run by a container-side harness.
  `/health` and `/ready` returned 200, registration returned 201, and planning
  succeeded.
- `.gitignore` already excludes `/backend/.coverage`. `LICENSE` remains the
  clearly marked no-license-selected placeholder; no license was chosen.
- No migration or MemoryService work was performed for this phase.

The fake evaluation report and reviewed baseline are in `docs/evaluation/`.

## Constraints and known operational notes

- Never edit an existing Alembic revision. Schema changes require a new
  reversible migration and a clean `alembic check`.
- Python verification is run inside the backend container after a real Compose
  startup. Frontend and security tooling run in containers/CI, not on the
  Windows host.
- `.env` is ignored and must not be printed or scanned in a way that exposes
  values. `.env.example` contains placeholders only.
- Fake-provider prices and results are illustrative estimates, not live travel
  data. Live integrations require operator-supplied credentials.
- License selection remains pending repository-owner confirmation.
