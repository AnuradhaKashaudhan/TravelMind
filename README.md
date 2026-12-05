# TravelMind

TravelMind is an async-first, multi-agent travel-planning platform. It turns
trip requirements into a research-backed, budget-aware itinerary, while
preserving user approval for bookings and payments. Phases 1–9 are implemented;
Phase 10 backend, frontend, security, evaluation, and production checks have
completed. See [Project state](docs/PROJECT_STATE.md) for results and known scan
limitations.

## Features

- Trip creation, collaboration, sharing, and owner/editor/viewer authorization.
- Planning runs with typed agents, bounded concurrency, checkpoints, event
  replay, clarification, and crash recovery.
- Grounded destination research, transparent transport/accommodation estimates,
  deterministic budget allocation, itinerary scheduling, and validation repair.
- Owner-scoped preference/trip memories and targeted replanning with immutable
  version history.
- Next.js UI with itinerary, budget, map, live-run, approvals, and version views.
- Fake providers for deterministic, no-network local development and CI.

Prices and some provider results are estimates, not live quotes. Current/live
data requires provider keys and availability checks.

## Architecture

```mermaid
flowchart LR
  User --> Web[Next.js / React]
  Web -->|REST + WebSocket| API[FastAPI]
  API --> Services[Planning and replanning services]
  Services --> Graph[LangGraph orchestration]
  Graph --> Agents[Research / budget / itinerary / validation]
  Agents --> LLM[LLMRouter]
  Agents --> Tools[Typed integrations]
  LLM --> Providers[Gemini / OpenAI-compatible]
  Tools --> External[Places / weather]
  API --> PG[(PostgreSQL + pgvector)]
  API --> Redis[(Redis)]
  Graph --> Events[Sequenced events and checkpoints]
```

See [Architecture](docs/ARCHITECTURE.md), [API](docs/API.md), and
[Agent contracts](docs/AGENTS.md).

## Quick start (fake mode, Docker Desktop)

From PowerShell at the repository root:

```powershell
Copy-Item .env.example .env
$env:USE_FAKE_PROVIDERS = "true"; $env:LLM_PROVIDER = "fake"; docker compose up --build -d
Invoke-RestMethod http://localhost:8000/health; Invoke-RestMethod http://localhost:8000/ready
```

Compose applies the local database migrations before starting the API. Open the
frontend separately with `cd frontend; npm ci; npm run dev`, then browse to
`http://localhost:3000`. Fake travel outputs are placeholders, not provider
data. See [Deployment](docs/DEPLOYMENT.md) for live mode and production setup.

## Screenshots

| Itinerary | Map | Budget | Version history |
|---|---|---|---|
| ![Itinerary](frontend/e2e-screenshots/04-itinerary.png) | ![Trip map](frontend/e2e-screenshots/05-map.png) | ![Budget](frontend/e2e-screenshots/06-budget.png) | ![Versions](frontend/e2e-screenshots/09-version-diff.png) |

Screenshots are existing Playwright evidence from the fake-provider UI journey.

## Technology

- **Backend:** Python 3.12+, FastAPI, Pydantic v2, SQLAlchemy async, Alembic,
  LangGraph, PostgreSQL/pgvector, Redis.
- **Frontend:** Next.js App Router, React, TypeScript, Tailwind, TanStack Query,
  Vitest/Testing Library, Playwright.
- **Operations:** Docker Compose, Caddy HTTPS reverse proxy, structured JSON
  logs, readiness and internal Prometheus metrics.

## Testing and evaluation

Backend verification runs in Docker after `docker compose up --build -d`.
Frontend checks run in a Node/Playwright container or CI. Do not copy files into
running containers or run verification tools on the Windows host.

```powershell
docker compose exec -T backend pytest --cov=app --cov-report=term-missing
docker compose exec -T backend ruff check .
docker compose exec -T backend mypy app
docker compose exec -T backend alembic check
docker compose exec -T backend python scripts/run_evaluation.py
```

| Evaluation metric | Latest verified fake-mode result |
|---|---:|
| Scenarios and statuses | 8: 7 planned, 1 completed with issues, 0 failed |
| Budget accuracy / schedule validity | 0.263 / 1.000 |
| Verified-place ratio / estimate share | 1.000 / 1.000 |
| Constraint violations caught / fixed | 1 / 0 |
| Reduce-budget replan correctness | 1.000 |
| Memory retrieval hit rate | 0.000 |
| p50 / p95 latency | 5,179 / 9,521 ms |
| Tokens / estimated cost per trip | 1,986 / $0.00 |
| Retries / supervisor fallback plans | 0 / 8 |

The eight versioned scenarios, committed regression baseline, JSON report, and
Markdown summary are documented in [Evaluation](docs/EVALUATION.md). Fake
results are estimates, not live travel data; the infeasible-budget case
finishes with issues and all scenarios used the deterministic supervisor
fallback.

## Security

Production rejects default/short JWT secrets, wildcard CORS, enabled API docs,
fake providers, and default database/Redis credentials. Passwords use Argon2id;
trip resources are access-controlled; booking and payment require explicit
approval. Production images run non-root and omit development dependencies.
See [Security](docs/SECURITY.md) for controls, threat model, and key rotation.

## Deployment

The production topology is `docker-compose.prod.yml`: migration job, backend,
standalone frontend, PostgreSQL/pgvector, authenticated Redis, and Caddy.
`docs/DEPLOYMENT.md` covers VPS/cloud setup, backups, rollback, secrets, and
cost considerations. Run `.\scripts\smoke_prod.ps1` to exercise the local
production topology with staging configuration and fake providers.

## Roadmap and limitations

- Phase 10: verification complete; see [Project state](docs/PROJECT_STATE.md)
  for results.
- Future: managed secret-store integrations, atomic global budget reservations,
  and a same-site `httpOnly` refresh-cookie option.
- Heuristic prices are estimates; live inventory, fares, weather, and place
  details depend on provider coverage and keys. No booking or payment is
  executed automatically. The license remains owner-selected (`LICENSE` TODO).

## Phase checklist

- [x] Phase 1 — Project foundation
- [x] Phase 2 — Data models, schemas, and migrations
- [x] Phase 3 — LLM abstraction, tools, cache, and resilience
- [x] Phase 4 — Agent orchestration
- [x] Phase 5 — Research agents
- [x] Phase 6 — Planning and validation workflows
- [x] Phase 7 — Authenticated API and live events
- [x] Phase 8 — Memory, replanning, and immutable versions
- [x] Phase 9 — Next.js frontend
- [x] Phase 10 — Testing, evaluation, security hardening, deployment, docs
