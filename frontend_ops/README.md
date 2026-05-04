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

## Current scope — M4.5 (Incident Detail + Decision Workspace shell)

M4.1 shipped the skeleton, M4.2 added the typed read API client,
M4.3 added the demo user switcher, M4.4 made the queue the product
entry point. M4.5 turns each queue row into a real detail page and
sketches the Decision Workspace shell:

- `src/app/incidents/[incidentId]/page.tsx` — dynamic Next.js route
  marked `dynamic = 'force-dynamic'` so `next build` does not try
  to pre-render every incident id. The page is a thin wrapper that
  hands the id to the client component.
- `src/components/IncidentDetail.tsx` — client component. Fetches
  `GET /ops/incidents/{incident_id}` via the existing
  `fetchIncidentDetail` helper, renders one of loading / error /
  not-found / loaded states, and shows: back link to queue,
  incident header (title + id + severity/status badges), metadata
  grid (type / SLA / created / updated / network / org), and the
  forward-chronological event history with collapsible JSON
  payloads.
- `src/components/DecisionWorkspaceShell.tsx` — three placeholder
  panels — Audit timeline (M4.6), Human decision (M4.7),
  Recommendation (M4.8) — that describe what each future slice will
  ship. **No fake data**, **no write controls**, **no recommendation
  fetch**.
- `src/lib/incidentDetail.ts` — pure helper (`formatEventPayload`)
  for read-only payload pretty-printing.
- `src/components/IncidentQueue.tsx` — the per-row "Open" affordance
  is now a real `Link` to `/incidents/{id}` (replacing the M4.4
  disabled button).

### In scope for M4.5

- Dynamic detail route reachable from the queue.
- One client fetch of `GET /ops/incidents/{id}` per mount; no
  polling.
- Loading / 404-not-found / generic error / loaded states with no
  mock data on any path.
- Read-only render of every documented field on `IncidentRead`
  plus the events list from `IncidentDetailResponse`.
- Decision Workspace shell with explicit "this lands in M4.x"
  labels per panel.

### Out of scope for M4.5

The following deliberately do **not** ship in this slice:

- Recommendation read fetch — backend has no `GET` for the latest
  recommendation/policy run-pair yet. Adding one is a future
  backend slice (e.g. `GET /ops/incidents/{id}/recommendations/latest`)
  that requires an explicit contract decision.
- Audit timeline fetch / render (M4.6) — even though
  `GET /ops/incidents/{id}/audit` exists, M4.5 does not call it to
  keep the slice focused.
- Human decision form / `POST .../human-decision` (M4.7).
- Recommendation trigger button (M4.8).
- Auto-refresh / polling.
- Write-route client helpers.
- Attaching `X-Demo-User-Email` to read calls — read routes do not
  require identity.

No backend routes, no DB migrations, no imports from `backend/`,
no reads of the L1 research core (`data/cases/`, `evaluation.py`,
`src/evaluation.py`, `action_code_mapper.py`,
`src/action_code_mapper.py`).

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

### `X-Demo-User-Email` and seeded users (ADR-005)

`backend_ops/` has **no production authentication** in v0.1. Identity
on signed decisions and on every operator-triggered write comes from
a single HTTP header, `X-Demo-User-Email`, which the backend resolves
to one of three seeded users:

| Email                       | Role          |
|-----------------------------|---------------|
| `ops_manager@example.com`   | `OPS_MANAGER` |
| `approver@example.com`      | `APPROVER`    |
| `admin@example.com`         | `ADMIN`       |

These three rows are created by the `backend_ops` demo seed
(`backend_ops/app/seed/demo_seed.py`) and mirrored verbatim in
`src/lib/demoUsers.ts`. Adding or renaming a user is a backend seed
change; the frontend list must move with it.

**State and persistence (M4.3):**

- The shell header mounts `DemoUserSwitcher`, which lets the demo
  operator pick which seeded user the Operator Console acts as.
- The selected email is persisted to `localStorage` under the key
  `frontend_ops.demoUserEmail`.
- On first load (or when the stored value is unknown / stale), the
  switcher falls back to `ops_manager@example.com`.
- The header name lives in **one** place — `DEMO_USER_HEADER_NAME`
  in `src/lib/opsApiConfig.ts`. The `buildDemoUserHeader(email)`
  helper in `src/lib/demoUsers.ts` is the only thing M4.4+ write
  helpers should use to attach it to a request.
- Read-route helpers in `opsApi.ts` deliberately do **not** attach
  the header. Read routes do not require identity, and attaching it
  would muddy the boundary between the read and write surfaces.

**Demo, not production.** This is a portfolio-grade local demo. The
switcher is a UI affordance, not an authentication boundary. Any
later production deployment swaps this layer for a real auth
provider without changing the audit shape.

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
