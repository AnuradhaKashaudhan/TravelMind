# TravelMind frontend

The Phase 9 client is a Next.js App Router application using React, strict
TypeScript, Tailwind CSS, TanStack Query, and types generated from the backend
OpenAPI document.

## Local development

1. Start the backend and infrastructure from the repository root:

   ```powershell
   docker compose up --build -d
   ```

2. Install and start the frontend:

   ```powershell
   cd frontend
   Copy-Item .env.example .env.local
   npm ci
   npm run dev
   ```

The frontend is served at `http://localhost:3000`. Configure the backend URL
with `NEXT_PUBLIC_API_URL`; the default is `http://localhost:8000`.

The access token is kept in application memory and is not persisted across page
reloads. The rotating refresh token is stored in `sessionStorage`, which limits
its lifetime to the current browser tab session but still exposes it to
same-origin JavaScript. This is a deliberate trade-off for the current API,
which returns refresh tokens in its JSON response; a future same-site,
httpOnly-cookie flow would reduce exposure to script injection.

## Quality and API types

```powershell
npm run gen:api
npm run lint
npm run typecheck
npm run test
npm run build
npm run test:e2e
```

`npm run gen:api` regenerates `src/lib/api-types.ts` from the checked-in
`openapi.json`. The Windows E2E runner starts Docker with fake providers and
starts/stops the frontend through Playwright:

```powershell
.\scripts\e2e.ps1
```

The Playwright journey saves its screenshots under `e2e-screenshots/`.
