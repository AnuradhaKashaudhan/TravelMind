# Deployment

## Single VPS

1. Provision a supported Linux VPS with Docker Engine and the Compose plugin.
   Restrict SSH, allow inbound TCP 80/443, and keep the host patched.
2. Clone the repository and create an untracked `.env.production` file
   from the variable names in `.env.example`. Set unique database and Redis
   credentials, a JWT secret with at least 32 random bytes, explicit CORS
   origins, provider keys if live planning is enabled, and `DOMAIN`.
3. Set `ENVIRONMENT=production`, `USE_FAKE_PROVIDERS=false`, and
   `DOCS_ENABLED=false`. The production startup guard intentionally refuses
   development defaults.
4. Validate configuration without sharing the rendered environment:

   ```sh
   docker compose --env-file .env.production -f docker-compose.prod.yml config --quiet
   ```

5. Start the stack and inspect service health:

   ```sh
   docker compose --env-file .env.production -f docker-compose.prod.yml up --build -d
   docker compose --env-file .env.production -f docker-compose.prod.yml ps
   ```

   The one-shot `migrate` service completes before the backend starts. Caddy
   terminates HTTPS and proxies API, WebSocket, and frontend traffic.
6. Confirm `https://DOMAIN/health` and `https://DOMAIN/ready`, register a
   synthetic user, and exercise a fake-provider plan before enabling live keys.
7. Store environment files outside Git with owner-only permissions. Prefer the
   host's secret manager or Docker secrets for production. Do not mount the
   Docker socket into application containers.

The local smoke script uses the production Compose topology with staging
configuration and ephemeral credentials so fake providers remain permitted:
run `.\scripts\smoke_prod.ps1` from PowerShell. It creates no live provider
calls and does not print tokens.

## Managed cloud outline

- Use managed PostgreSQL with the required pgvector extension and automated
  point-in-time recovery.
- Use managed Redis with TLS and authentication.
- Run backend and standalone Next.js images in a private container network.
  Run Alembic as a gated one-shot deployment task before shifting traffic.
- Put a managed HTTPS load balancer or reverse proxy in front; restrict
  `/metrics` and internal health interfaces.
- Store provider keys, database credentials, and JWT secret in the cloud secret
  manager. Use workload identity where available.
- Configure CPU/memory limits, autoscaling bounds, per-user planning quotas,
  alerts, log retention, and backup restore drills.

## Environment variables

| Name | Purpose | Example placeholder |
|---|---|---|
| `ENVIRONMENT` | Startup safety profile | `production` |
| `DB_URL` | Async PostgreSQL connection | `postgresql+asyncpg://USER:PASS@HOST/DB` |
| `POSTGRES_DB` / `POSTGRES_USER` / `POSTGRES_PASSWORD` | Container database bootstrap | `travelmind` / `APP_USER` / `CHANGE_ME` |
| `REDIS_URL` / `REDIS_PASSWORD` | Authenticated Redis connection | `redis://:CHANGE_ME@HOST:6379/0` |
| `JWT_SECRET` | JWT signing secret, at least 32 bytes | `GENERATE_A_RANDOM_VALUE` |
| `CORS_ORIGINS` | Comma-separated trusted web origins | `https://travel.example` |
| `USE_FAKE_PROVIDERS` | Select no-network fakes | `false` |
| `DOCS_ENABLED` | Publish interactive API docs | `false` |
| `LLM_PROVIDER` | Primary LLM provider | `gemini` |
| `GEMINI_API_KEY` / `OPENAI_API_KEY` | LLM credentials | `SET_IN_SECRET_STORE` |
| `GOOGLE_MAPS_API_KEY` / `WEATHER_API_KEY` | Optional research credentials | `SET_IN_SECRET_STORE` |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | Access-token lifetime | `15` |
| `REFRESH_TOKEN_EXPIRE_DAYS` | Refresh-token lifetime | `30` |
| `PLANNING_DAILY_QUOTA` | Per-user daily planning limit | `20` |
| `GLOBAL_LLM_COST_CEILING_USD` | Global UTC-day LLM spend ceiling | `100` |
| `REQUEST_BODY_MAX_BYTES` | Maximum HTTP request body size | `1000000` |
| `DOMAIN` | Public hostname served by Caddy | `travel.example` |
| `HTTP_PORT` / `HTTPS_PORT` | Host listener ports | `80` / `443` |
| `NEXT_PUBLIC_API_URL` | Browser-visible API origin | `https://travel.example` |

Use the complete variable list in `.env.example` for optional rate-limit,
timeout, model, cache, and memory settings. Never commit production values.

## Backup, restore, rollback

Back up PostgreSQL with an encrypted off-host copy and validate restores
regularly. For a local Compose database:

```sh
docker compose -f docker-compose.prod.yml exec -T postgres \
  pg_dump -U "$POSTGRES_USER" "$POSTGRES_DB" > travelmind.sql
```

Restore into a new/empty database after stopping application writes:

```sh
docker compose -f docker-compose.prod.yml exec -T postgres \
  psql -U "$POSTGRES_USER" "$POSTGRES_DB" < travelmind.sql
```

Keep the previous application image available for rollback. Roll back the
application first only when the old code is compatible with the current schema;
otherwise restore the matching database backup. Migrations should be additive
and reversible, but downgrade a migration only after checking its data effects.
Do not delete production volumes during rollback.

## Cost notes

Gemini/OpenAI model usage depends on prompts, output size, and retries. Google
Maps Places/Routes/Geocoding may incur per-request costs and should use project
quotas and key restrictions. Weather sources can have separate limits. Prices
shown by fake or heuristic providers are estimates, not quotes.
