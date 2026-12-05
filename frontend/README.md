# TravelMind frontend

The Phase 9 client is a Next.js App Router application using React, strict
TypeScript, Tailwind CSS, TanStack Query, and types generated from the backend
OpenAPI document.

## Local development

Start the backend and infrastructure from the repository root:

```powershell
docker compose up --build -d
```

For local UI development, `npm run dev` may be used from `frontend`. Run all
verification in the Node/Playwright container or CI, not on the Windows host:

```powershell
docker compose --profile tools up -d frontend-toolbox
docker compose --profile tools exec -T frontend-toolbox npm ci
docker compose --profile tools exec -T frontend-toolbox npm run dev
```

Set `NEXT_PUBLIC_API_URL` before starting the toolbox when overriding the
default `http://host.docker.internal:8000`.

The access token is kept in application memory and is not persisted across page
reloads. The rotating refresh token is stored in `sessionStorage`, which limits
its lifetime to the current browser tab session but still exposes it to
same-origin JavaScript. This is a deliberate trade-off for the current API,
which returns refresh tokens in its JSON response; a future same-site,
httpOnly-cookie flow would reduce exposure to script injection.

## Quality and API types

```powershell
docker compose exec -T backend python scripts/export_openapi.py /workspace/frontend/openapi.json
docker compose --profile tools exec -T frontend-toolbox npm run gen:api
docker compose --profile tools exec -T frontend-toolbox npm run lint
docker compose --profile tools exec -T frontend-toolbox npm run typecheck
docker compose --profile tools exec -T frontend-toolbox npm run test
docker compose --profile tools exec -T frontend-toolbox npm run build
docker compose --profile tools exec -T frontend-toolbox npm run test:e2e
```

`npm run gen:api` regenerates `src/lib/api-types.ts` from the checked-in
`openapi.json`. Start the fake-provider backend before E2E. Playwright starts
the frontend and saves screenshots under `e2e-screenshots/`.
