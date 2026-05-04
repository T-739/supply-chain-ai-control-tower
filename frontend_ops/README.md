# frontend_ops — Operator Console

Write-enabled Operator Console for the **Supply Chain AI Control Tower**.

This is the surface where a human operator triages incidents, reviews
governed recommendations, and signs decisions that the policy gate then
routes to action. It is **incident-driven by design** — there is no chat
box and no free-form agent prompt as the entry point.

## How this app relates to `frontend/`

This repository contains **two** Next.js apps. They are separate on
purpose and must stay separate:

| App             | Role                                | Talks to                  | HTTP verbs |
|-----------------|-------------------------------------|---------------------------|------------|
| `frontend/`     | B5 Evidence Console (read-only)     | `backend/` (B5 BFF)       | GET only   |
| `frontend_ops/` | Operator Console (write-enabled)    | `backend_ops/` (Ops API)  | GET + writes (M4.2+) |

Why the split (see `docs/product/ADR/ADR-002-operator-console-app-strategy.md`):

- The B5 GET-only invariant is enforced by
  `backend/tests/test_route_scan_get_only.py`. Mixing write controls into
  the same UI surface invites the same write capability to grow on the
  BFF side.
- Two physically separate apps make it impossible for the operator UI to
  accidentally call B5 endpoints, and impossible for B5 demo viewers to
  accidentally see write controls.

**Do not modify `frontend/` to add operator write flows.**

## Current scope — M4.2 (API client + typed schemas)

M4.1 shipped the app skeleton. M4.2 adds the API client foundation
the later UI slices will call:

- `src/lib/opsApiConfig.ts` — env-driven Operations API base URL,
  browser path prefix, demo-user header name constant.
- `src/lib/opsSchemas.ts` — Zod schemas + inferred TypeScript types
  for the four read responses currently exposed by `backend_ops`:
  `GET /ops/health`, `GET /ops/incidents`,
  `GET /ops/incidents/{id}`, `GET /ops/incidents/{id}/audit`.
- `src/lib/opsApi.ts` — typed fetch helpers (`fetchHealth`,
  `fetchIncidents`, `fetchIncidentDetail`, `fetchIncidentAudit`)
  that validate every response with the matching Zod schema and
  throw a categorised `OpsApiError` on failure.
- `next.config.js` — `/ops/:path*` rewrite that proxies browser
  traffic to the configured Operations API base URL so the UI is
  CORS-free and same-origin.

The landing page is intentionally still static — no `fetch` calls
fire from the UI in M4.2. M4.4+ owns the first real pages.

### In scope for M4.2

- Zod-based read schemas mirroring `backend_ops/app/schemas/operations.py`
  and `backend_ops/app/core/config.py`.
- Read-only fetch helpers for the four routes above.
- `OpsApiError` with `kind` (`network` / `http` / `parse` / `decode`),
  `status`, and FastAPI `detail`.
- Next.js rewrite under `/ops/:path*`.
- `OPERATIONS_API_BASE_URL` env var, documented below.
- `DEMO_USER_HEADER_NAME` constant exported for M4.3.

### Out of scope for M4.2

The following deliberately do **not** ship in this slice:

- Demo user switcher and `X-Demo-User-Email` request wiring (M4.3)
- Incident Queue page (M4.4)
- Incident Detail page (M4.5)
- Decision Workspace form (M4.6)
- Audit Timeline UI (M4.7)
- Recommendation trigger button (M4.8)
- Frontend smoke tests (M4.9)
- `docker-compose.yml` `operator_console` service (M4.10)
- Write-route client functions (POST `/ops/incidents`,
  `/events`, `/status-transition`, `/human-decision`,
  `/run-recommendation`) — added alongside the slice that needs them.
- A recommendation read endpoint — backend does not expose one yet
  and M4.2 does not request one.

No backend routes, no DB migrations, no calls to `backend_ops/` from
the UI yet, no imports from `backend/`, no reads of the L1 research
core (`data/cases/`, `evaluation.py`, `src/evaluation.py`,
`action_code_mapper.py`, `src/action_code_mapper.py`).

## Local development

Install once:

```bash
cd frontend_ops
npm install
```

Then either typecheck, build, or run the dev server:

```bash
npm run typecheck   # primary local validation
npm run build       # production build
npm run dev         # starts on http://localhost:3100
```

The dev port is **3100** to avoid colliding with the B5 frontend on 3000.

## Configuring the Operations API base URL

`frontend_ops/` talks to **only one** backend host: the Operations
API in `backend_ops/`. The host is configured by a single environment
variable.

| Variable | Default | Used by |
|---|---|---|
| `OPERATIONS_API_BASE_URL` | `http://localhost:8002` | `next.config.js` rewrite (proxies `/ops/:path*` to this host) and `getOperationsApiBaseUrl()` in `src/lib/opsApiConfig.ts` (server-side fetches) |

The default matches the `operations_api` service in
`docker-compose.yml`, so a developer running both apps locally needs
no extra setup.

For client (browser) code, **always use relative paths under `/ops/...`**
— do not import the base URL into a React component. The Next rewrite
forwards the request, which keeps the browser same-origin and CORS-free.
Server-side callers (Route Handlers, Server Components) need the
absolute URL and should call `getOperationsApiBaseUrl()`. Both forms
are wrapped by the helpers in `src/lib/opsApi.ts`, so most call sites
just import `fetchIncidents` / `fetchIncidentDetail` / etc. and never
construct a URL directly.

Example (M4.4+):

```ts
import { fetchIncidents } from '@/lib/opsApi';

const { items, count } = await fetchIncidents({ status: 'OPEN' });
```

### `X-Demo-User-Email` (ADR-005)

The header name is exported from `src/lib/opsApiConfig.ts` as
`DEMO_USER_HEADER_NAME`. M4.2 does **not** read or send the header
yet. M4.3 wires the demo user switcher and starts attaching the
header on every request that hits a write route.

## Stack

- **Next.js 14** (App Router) — same major as `frontend/`, kept aligned
  to reduce mental switching cost between the two apps.
- **React 18** + **TypeScript 5** — same as `frontend/`.
- **Zod** for runtime validation of API responses. Single small
  dependency (~30 KB minified). Mirrors the Pydantic v2 read schemas
  in `backend_ops/app/schemas/operations.py` so backend/frontend
  drift fails loudly at the fetch boundary instead of producing
  `undefined`s deep in the UI.
- **Plain CSS** in `src/app/globals.css` — matches the `frontend/`
  convention. Tailwind is intentionally not introduced to keep the
  dependency surface minimal; if the team later decides to adopt
  it, that is a separate slice and applies to both apps consistently.

A test runner (Vitest, mirroring `frontend/`) will be added in M4.9
together with the first smoke tests.

## Boundary reminders

- This app is part of the productization workspace and obeys
  `docs/product/PRODUCTIZATION_BOUNDARY.md`.
- Never add code here that imports from `backend/` or from the L1
  research core.
- Never add UI here that updates or deletes audit records — audit is
  append-only and the database trigger will reject such writes.
- Treat the Operator Console as supervised tooling: humans sign
  decisions; LLMs may produce candidates but never execute actions.
