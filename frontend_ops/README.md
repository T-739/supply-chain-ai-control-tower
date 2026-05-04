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

## Current scope — M4.4 (Incident Queue)

M4.1 shipped the skeleton, M4.2 added the typed read API client,
M4.3 added the demo user switcher. M4.4 makes the queue the product
entry point:

- `src/lib/incidentQueue.ts` — pure helpers (`filterIncidents`,
  `summarizeIncidents`, `distinctValues`, `formatTimestamp`,
  `isSlaOverdue`) so the rendering component stays focused on UI
  state and the filter / summary logic is easy to unit-test in M4.9.
- `src/components/IncidentQueue.tsx` — client component that fetches
  `GET /ops/incidents` once on mount via the existing
  `fetchIncidents` helper, renders loading / error / empty / loaded
  states, computes summary metrics (Total / Open / Waiting human /
  High severity / Overdue SLA), and exposes client-side status /
  severity / type / search filters built from the values present in
  the loaded snapshot.
- `src/app/page.tsx` — replaces the M4.1 intro lede with
  `<IncidentQueue />`. The "workspace sections" cards from earlier
  slices stay below as a status map of the M4 work.

The queue does **no fake data**, **no writes**, and **no detail
routing** — the per-row "Open" affordance is a disabled button
labelled `Open · M4.5`.

The previous M4.3 documentation (seeded users, header name,
storage key) still applies and is unchanged below.

### In scope for M4.4

- One client read of `GET /ops/incidents` per mount; no polling.
- Loading / error / empty / loaded states with no mock data on any
  path.
- Summary metrics computed honestly from the loaded set
  (`overdueSla` only counts incidents whose `sla_deadline_at` is
  present and parseable and earlier than `now`).
- Local-only filters (status / severity / incident_type / search
  over title+id). The first three populate from values present in
  the response, so they cannot drift from the backend's free-string
  vocabulary for `severity` / `incident_type`.
- Status and severity badges. Severity badge tone keys off
  `LOW` / `MEDIUM` / `HIGH` (case-insensitive); other strings render
  as a neutral badge so a future seed change does not break.

### Out of scope for M4.4

The following deliberately do **not** ship in this slice:

- A live Incident Detail route (M4.5) — the per-row "Open" button
  is disabled and labelled `M4.5`.
- Recommendation display or trigger (M4.5 / M4.8).
- Human decision form (M4.6).
- Audit Timeline rendering (M4.7).
- Server-side pagination, sorting, or backend filter pushdown.
- Auto-refresh / polling.
- Attaching `X-Demo-User-Email` to read calls — read routes do not
  require identity.
- Write-route client helpers (none added in this slice).
- Incident Detail (M4.5), Decision Workspace (M4.6), Audit Timeline
  UI (M4.7), Recommendation trigger (M4.8), smoke tests (M4.9), and
  Compose `operator_console` service (M4.10).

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
