# Contributing

1. Read `.github/copilot-instructions.md`, `docs/PROJECT_STATE.md`, and the
   relevant architecture/API docs before making changes.
2. Keep changes scoped, typed, and covered by focused tests. Do not edit an
   existing Alembic migration; add a new reversible migration when a schema
   change is required.
3. Use fake providers for local development and tests. Never add keys, tokens,
   production endpoints, or real personal trip data to source, fixtures, logs,
   screenshots, or commits.
4. Verify the backend in its container after `docker compose up --build -d`.
   **Never copy files into running containers**; use bind mounts or rebuild the
   image. Run frontend checks in a Node/Playwright container or CI runner, not
   on the Windows host.
5. Run the focused tests and linters, then the required evaluation and security
   scans when relevant. Report raw command results only after checking that no
   secret values or credential-bearing URLs are present.
6. Preserve owner/editor/viewer authorization, approval-gated booking/payment,
   request IDs, structured error envelopes, generated API types, and immutable
   trip-version semantics.

Pull requests should state behavior changes, tests run, migration/recovery
impact, and any security/evaluation baseline changes. Keep screenshots synthetic
and scrubbed.
