# Architecture

TravelMind is an async-first trip planning system. The Next.js App Router
frontend talks to a FastAPI API. The API owns authentication, access control,
request validation, and orchestration. PostgreSQL stores trips, task results,
events, memories, and immutable trip versions; pgvector supports owner-scoped
memory retrieval. Redis supports cache and rate-limit state.

```mermaid
flowchart LR
  Browser --> Next[Next.js App Router]
  Next -->|REST + WebSocket| API[FastAPI]
  API --> Auth[JWT / Argon2id]
  API --> Services[Planning and replanning services]
  Services --> Graph[LangGraph workflow]
  Graph --> Agents[Research, budget, itinerary, validation]
  Agents --> LLM[LLMRouter]
  Agents --> Tools[Typed tools]
  LLM --> Providers[Gemini / OpenAI-compatible]
  Tools --> External[Places / weather]
  API --> PG[(PostgreSQL + pgvector)]
  API --> Redis[(Redis)]
  Graph --> Events[Sequenced persisted events]
```

## Boundaries

- `backend/app/api/` contains thin FastAPI routers and API access checks.
- `backend/app/services/` owns use-case coordination and transaction boundaries.
- `backend/app/db/repositories/` contains async persistence access.
- `backend/app/orchestration/` validates task graphs, executes bounded
  concurrent work, checkpoints state, and performs targeted repair.
- `backend/app/agents/` contains typed research, budget, itinerary, and
  validation agents.
- `backend/app/tools/` contains normalized provider integrations and schemas.
- `backend/app/llm/` routes model requests through one provider-neutral API.
- `frontend/src/` contains pages, components, hooks, and generated API types.

## Planning lifecycle

1. A user creates a trip and starts a planning run.
2. Authentication and trip authorization are enforced before service calls.
3. The supervisor extracts typed requirements and validates the task DAG.
4. Independent tasks execute with bounded concurrency, task-level persistence,
   retries, and checkpoints.
5. Deterministic Decimal budget, schedule, and validation rules constrain
   generated suggestions. Place grounding is required before a place is marked
   verified.
6. A bounded repair loop repairs targeted work at most twice.
7. The service persists a new immutable trip version, event stream, and result.
8. Replanning computes impacted tasks and reuses successful untouched results.
   Restore creates another version; it does not rewrite history.

Booking and payment stay behind an explicit human approval gate.

## Runtime and operations

Docker Compose provides local PostgreSQL/pgvector and Redis. Production Compose
uses separate migration, backend, frontend, database, cache, and Caddy services.
Readiness checks dependencies and Alembic migration heads; liveness remains
available at `/health`. `/metrics` is loopback-only.
