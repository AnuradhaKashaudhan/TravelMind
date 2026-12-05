# Testing

## Required environment

Run Python verification inside the backend container after bringing up the
stack with `docker compose up --build -d`. Never copy source files into an
already-running container; the repository bind mount is the source of truth.
The local stack uses PostgreSQL/pgvector and Redis. Use fake providers for
deterministic, no-network tests.

```powershell
docker compose --profile test up -d postgres-test
docker compose exec -T backend pytest --cov=app --cov-report=term-missing
docker compose exec -T backend ruff check .
docker compose exec -T backend mypy app
docker compose exec -T backend alembic check
docker compose exec -T backend python scripts/run_evaluation.py
```

`TEST_DATABASE_URL` is passed to the backend test process and should point to
the isolated `postgres-test` service, not the application database. The test
fixtures create and remove their schema. Live-provider tests remain opt-in and
must not run in CI.

## Frontend

Use the Node/Playwright container or CI runner; do not run verification tools on
the Windows host:

```sh
npm ci
npm run lint
npm run typecheck
npm run test
npm run build
npm audit --omit=dev
npm run test:e2e
```

Playwright uses the fake-provider backend and saves screenshots under
`frontend/e2e-screenshots/`. Review screenshots for regressions before
replacing checked-in evidence.

## Security and deployment checks

CI runs `pip-audit`, `npm audit`, Bandit, and gitleaks over the checked-out Git
history, then builds both application images. Production deployment checks
include `docker compose -f docker-compose.prod.yml config` and
`scripts/smoke_prod.ps1`. The smoke journey runs its HTTP checks from inside
the backend image and uses ephemeral credentials.

Do not paste tokens, keys, password-bearing URLs, or raw secret-scan output into
logs or issue comments. Report only file, line, and secret type for findings.
