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

## Current scope — M4.8 (Run Recommendation button integration)

M4.1–M4.7 built the skeleton, the typed API client (read +
human-decision write), the demo user switcher, the Incident Queue,
the Incident Detail page, the read-only Audit Timeline, and the
Human Decision action UI. M4.8 wires the second write surface —
the rules-first Run Recommendation trigger — and removes the now-
empty Decision Workspace shell.

- `src/lib/opsSchemas.ts` — added closed enums (`PolicyRouteSchema`,
  `RiskLevelSchema`, `RecommendationRunAuditEventNameSchema`),
  `GovernanceTruthSchema`, `RecommendationReadSchema`,
  `PolicyDecisionReadSchema`, and `RunRecommendationResponseSchema`
  (`{ recommendation, policy_decision, audit_event_name:
  "recommendation.run" }`). Mirrors the closed-shape Pydantic
  models in `backend_ops/app/schemas/recommendations.py`.
- `src/lib/opsApi.ts` — `postAndParse` now accepts no body
  (omits `Content-Type` when the body is `undefined`). New
  `postRunRecommendation(incidentId)` write helper sends no body,
  attaches `X-Demo-User-Email` via
  `buildDemoUserHeader(getCurrentDemoUserEmail())`, and validates
  the 201 body.
- `src/lib/recommendationRun.ts` — pure helper
  `policyRouteDescription(route)` that renders the operator-facing
  meaning of `AUTO_EXECUTE` / `HUMAN_REQUIRED` honestly (route is
  the routing decision, NOT permission to execute — execution is
  M5).
- `src/components/RunRecommendationPanel.tsx` — idle / submitting /
  success / error states. The success view renders the returned
  recommendation (id, governance risk, recommended action,
  candidate type, governance / model / policy versions, prompt
  version id, evidence refs, created_at) and policy decision (id,
  route, effective risk, reason code, policy version, linked
  recommendation id, created_at). Error rendering branches on
  `OpsApiError.kind` and HTTP status (401 / 404 / 409 / 422).
- `src/components/IncidentDetail.tsx` — mounts
  `<RunRecommendationPanel />` above `<HumanDecisionPanel />`. Both
  panels share the same `auditRefreshKey` so either successful
  write refreshes the audit timeline.
- `src/components/DecisionWorkspaceShell.tsx` — **deleted**. All
  three workspace placeholders have now been replaced by real
  surfaces (Audit Timeline in M4.6, Human Decision in M4.7, Run
  Recommendation in M4.8).

The panel is **honest about scope**:
  - v0.1 is rules-first. **No live LLM call** is made and the
    response carries no `llm_call_log_id`. The DB column exists but
    `RecommendationRead` (`extra="forbid"`) does not surface it.
  - Running does **not** execute any action. Action execution is
    M5.
  - Running does **not** record an observed outcome. Observed
    outcomes are M5; per `PRODUCTIZATION_BOUNDARY.md` §2.7, an
    `ObservedOutcome` must never become `OracleTruth` automatically.
  - Running does **not** mutate prior `GovernanceTruth` — each run
    creates a new row.
  - Backend has no "latest recommendation" read route; the panel
    only shows the most recent run made within the current page
    session. Refreshing the page clears the panel — the audit
    timeline below is the persistent record.

### In scope for M4.8

- Second frontend POST: `POST /ops/incidents/{id}/run-recommendation`.
- `X-Demo-User-Email` header on the write only — read routes still
  do not attach it.
- Display of the returned recommendation + policy decision pair.
- Audit-timeline refetch on successful run.
- Removal of the (now-empty) Decision Workspace shell.

### Out of scope for M4.8

The following deliberately do **not** ship in this slice:

- A backend recommendation read route.
- Real LLM provider configuration; prompt editing UI.
- Status-transition control (`POST .../status-transition`).
- Action execution, `action_attempts`, observed outcomes, evidence
  export (M5+).
- Polling / auto-refresh of audit timeline beyond the post-write
  refetch.
- Persistence of run results across page refresh — the panel state
  is per-session.

No backend routes, no DB migrations, no imports from `backend/`,
no reads of the L1 research core (`data/cases/`, `evaluation.py`,
`src/evaluation.py`, `action_code_mapper.py`,
`src/action_code_mapper.py`).

## Local development

### Option A — npm (host)

Install once:

```bash
cd frontend_ops
npm install
```

Then either typecheck, build, run the dev server, or run tests:

```bash
npm run typecheck   # primary local validation
npm run build       # production build
npm run dev         # starts on http://localhost:3100
npm run test        # vitest run (M4.9 smoke + unit tests)
```

The dev port is **3100** to avoid colliding with the B5 frontend on 3000.

In this mode you supply `OPERATIONS_API_BASE_URL` yourself if your
local `backend_ops` is not on the default `http://localhost:8002`.

### Option B — Docker Compose (full local stack)

`frontend_ops` is wired into the repo-root `docker-compose.yml` as
the `operator_console` service. From the repo root:

```bash
docker compose up --build operator_console
```

Compose will also start the dependencies it needs (`postgres`,
`operations_api`). Bring up the entire local product stack with:

```bash
docker compose up --build
```

Expected URLs after startup:

| URL                          | Service                                                 |
|------------------------------|---------------------------------------------------------|
| `http://localhost:3000`      | B5 Evidence Console (`frontend/`, GET-only)             |
| `http://localhost:3100`      | **Operator Console (`frontend_ops/`, write-enabled)**   |
| `http://localhost:8001`      | B5 BFF (`backend/`, GET-only)                           |
| `http://localhost:8002`      | Operations API (`backend_ops/`)                         |

In this mode the compose service sets
`OPERATIONS_API_BASE_URL=http://operations_api:8002`. The Next
server inside the container proxies browser `/ops/*` traffic to
that compose service name on the default compose network — no CORS
middleware is required on `operations_api`.

The same value is also set as a build-time `ENV` in
`frontend_ops/Dockerfile` **before** `RUN npm run build`. This is
load-bearing: in production (`next start`), the Next.js rewrite
destination is read from `.next/routes-manifest.json` which is
frozen at `next build` time — a runtime env override on the same
variable does not change it. Setting the value at build time bakes
`http://operations_api:8002` into the manifest so the Operator
Console reaches `operations_api` over the Compose network instead
of trying `localhost:8002` (which inside the `operator_console`
container is the `operator_console` itself and connection-refuses).
Local non-Docker dev (`npm run dev`) is unaffected — it falls
back to `http://localhost:8002` when the env var is unset.

Compose wiring **does not change product boundaries**: `frontend_ops`
still talks only to `backend_ops`, the B5 stack still talks only to
`backend`, and `audit_logs` is still append-only at the DB layer.

For a fresh-checkout walkthrough that includes explicit Postgres
bring-up, migrations, seed, and the gated live-route smoke test,
see [`docs/product/M6_1_DEMO_READINESS_RUNBOOK.md`](../docs/product/M6_1_DEMO_READINESS_RUNBOOK.md).

## Configuring the Operations API base URL

`frontend_ops/` talks to **only one** backend host: the Operations
API in `backend_ops/`. The host is configured by a single environment
variable.

| Variable | Default | Used by |
|---|---|---|
| `OPERATIONS_API_BASE_URL` | `http://localhost:8002` (npm dev) · `http://operations_api:8002` (compose) | `next.config.js` rewrite (proxies `/ops/:path*` to this host) and `getOperationsApiBaseUrl()` in `src/lib/opsApiConfig.ts` (server-side fetches) |

In **npm dev** the default points at a host-side `backend_ops` on
`localhost:8002`. In **Compose** the `operator_console` service
overrides the variable to the compose service name
`operations_api:8002`, which resolves on the default compose
network — no host port mapping is involved in that call path.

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
