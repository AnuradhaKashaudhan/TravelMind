# API reference

The REST contract is generated from FastAPI and checked in at
[`frontend/openapi.json`](../frontend/openapi.json). Interactive docs are
available at `/docs` only when `DOCS_ENABLED=true`; production configuration
must disable them. Run `python scripts/export_openapi.py` from the backend
container after changing API routes, then run `npm run gen:api` in the
frontend environment.

## API groups

- `/api/v1/auth/*`: register, login, refresh, logout, current user.
- `/api/v1/me/*`: preferences and owner-scoped memories.
- `/api/v1/trips/*`: trip CRUD, planning, budget, versions, sharing,
  collaborators, approvals, and replanning.
- `/api/v1/runs/*`: status, clarification, resume, and cancellation.
- `/api/v1/shared/{token}`: intentionally public read access through an
  unexpired share token.
- `/health`, `/ready`, `/version`: liveness, readiness, and build metadata.
- `/metrics`: loopback-only Prometheus endpoint; intentionally omitted from
  OpenAPI and blocked by the production proxy.

## WebSocket protocol

Connect to
`/api/v1/ws/trips/{trip_id}/runs/{run_id}?access_token=...&last_seq=0` over
`wss://` in production. The access token must be an access JWT, the user must
have trip access, and the `Origin` must exactly match a configured CORS origin.
Events replay from `last_seq` before live events are streamed. Each event has
`event_type`, `trip_id`, `run_id`, monotonically increasing `sequence`,
UTC `timestamp`, optional `task_key`, and typed JSON `payload`. Terminal run
events close the stream. Idle streams send `{"type":"ping"}`.

Event names are defined in
[`EventType`](../backend/app/orchestration/events.py): `run_started`,
`task_started`, `task_succeeded`, `task_failed`, `task_retrying`,
`task_skipped`, `clarification_needed`, `approval_needed`, `run_completed`,
`run_failed`, `validation_started`, `validation_failed`, `repair_started`,
`repair_completed`, `validation_passed`, `replan_started`,
`replan_impact_computed`, and `replan_completed`.

Never log or persist the WebSocket query-string token in application or proxy
access logs.
