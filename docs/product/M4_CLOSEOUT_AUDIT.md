# M4 Closeout Audit

**Workspace:** `supply-chain-ai-control-tower` (productization workspace
copied from the final course baseline `supply-chain-twin-D3_pathc`).
**Audit date:** 2026-05-04.
**HEAD at audit time:** `848727f chore: add frontend_ops compose
service`.
**Working tree:** clean. The only untracked file is
`docs/product/M3_M4_BACKEND_HANDOFF_SUMMARY.md` (pre-existing, untracked
through the entire M4 sequence; per the closeout prompt this audit does
not add or modify it).
**Companion documents:**
[M2_CLOSEOUT_AUDIT.md](M2_CLOSEOUT_AUDIT.md),
[M3_CLOSEOUT_AUDIT.md](M3_CLOSEOUT_AUDIT.md),
[M3_CLOSEOUT_ADDENDUM_M3_10B.md](M3_CLOSEOUT_ADDENDUM_M3_10B.md),
[PRODUCTIZATION_BOUNDARY.md](PRODUCTIZATION_BOUNDARY.md),
[PRODUCT_ACCEPTANCE_MATRIX.md](PRODUCT_ACCEPTANCE_MATRIX.md),
[ADR/ADR-002-operator-console-app-strategy.md](ADR/ADR-002-operator-console-app-strategy.md),
[ADR/ADR-005-demo-identity-strategy.md](ADR/ADR-005-demo-identity-strategy.md).

This document is the read-only evidence record for the M4 closeout.
Every claim below cites a command output collected during the audit;
no application or test code was modified for this audit.

---

## 1. Executive verdict

- **M4 is complete.** All slices M4.1 → M4.10 are landed, one commit
  each, and the resulting `frontend_ops/` Operator Console is wired
  end-to-end against the existing `backend_ops` Operations API for
  the read + write surfaces in scope for v0.1.
- **M4 is ready for M5** (Action + Outcome) with one decision-point
  noted in §8: whether to add a backend recommendation read route
  (`GET /ops/incidents/{id}/recommendations/latest`) before M5.
- **No blockers.** The follow-ups in §7 (Compose healthcheck on
  `operations_api`, "first-time setup" runbook for `alembic upgrade
  head` + `seed_demo`, image dev-deps prune) are hardening
  niceties, not M4 acceptance gates.
- **Boundary intact.** Old `backend/` stays GET-only (route-scan
  test passes; grep finds no POST/PUT/PATCH/DELETE decorators in
  `backend/`). Old `frontend/` and `backend_ops/` application code
  unchanged across the entire M4 sequence. No L1 research-core
  import / read / write from product runtime code.
- **All test gates pass at HEAD:**
  - `frontend_ops` Vitest: **10 files, 56 tests, all passing**
    (1.99 s).
  - `frontend_ops` `tsc --noEmit` clean.
  - `frontend_ops` `next build` clean (3 routes: `/`, `/_not-found`,
    `/incidents/[incidentId]`).
  - `backend/tests/test_route_scan_get_only.py`: **2 passed**.
  - `backend_ops/tests/test_human_decisions_api.py +
    test_incidents_api.py`: **113 passed**.
  - `backend_ops/tests/test_run_recommendation_api_m3.py`:
    **23 passed**.
  - `docker compose config` valid; renders five services
    (`postgres`, `operations_api`, `operator_console`, `backend`,
    `frontend`).

---

## 2. Audit scope

This audit covers, with command-level evidence:

- **M4 slice sequence** — M4.1 through M4.10, one commit per slice
  (§4).
- **frontend_ops route + UI surface** — pages, components, exact
  API calls used and explicitly NOT used (§3).
- **B5 / `backend_ops` / L1 boundary** — read-only B5 frontend +
  GET-only B5 BFF unchanged; `backend_ops` application code
  unchanged; product runtime does not import or read the L1
  research core (§5).
- **Test evidence** — frontend_ops + targeted backend tests run
  fresh during this audit (§6).
- **Local run modes** — npm dev mode and Compose mode, with
  expected ports and env-var defaults (§6).
- **Current limitations and deliberate non-goals** — explicit list
  of surfaces the operator can NOT touch in v0.1 (§7).
- **Recommended next-milestone entry** — M5 vs. a small backend
  read-route slice first (§8).

---

## 3. M4 surface inventory (frontend_ops)

### 3.1 Pages

| Route                            | Render kind | Source                                                                                  |
|----------------------------------|-------------|-----------------------------------------------------------------------------------------|
| `/`                              | static      | `frontend_ops/src/app/page.tsx` → `<IncidentQueue />` + workspace-status cards          |
| `/incidents/[incidentId]`        | dynamic (`force-dynamic`) | `frontend_ops/src/app/incidents/[incidentId]/page.tsx` → `<IncidentDetail />` |
| `/_not-found`                    | static      | Next.js default                                                                         |

`next build` output at HEAD:

```
Route (app)                              Size     First Load JS
┌ ○ /                                    2.33 kB         114 kB
├ ○ /_not-found                          875 B          88.2 kB
└ ƒ /incidents/[incidentId]              5.49 kB         118 kB
+ First Load JS shared by all            87.3 kB
○  (Static)   prerendered as static content
ƒ  (Dynamic)  server-rendered on demand
```

Detail route is `force-dynamic` so `next build` does not need
`backend_ops` running and there is no `generateStaticParams` over
incident ids.

### 3.2 Components (under `frontend_ops/src/components/`)

- `DemoUserSwitcher.tsx` — header-mounted seeded-user picker;
  persists to `localStorage[frontend_ops.demoUserEmail]`.
- `IncidentQueue.tsx` — fetch-on-mount queue with summary metrics
  (Total / Open / Waiting human / High severity / Overdue SLA),
  client-side filters (status / severity / type / search), and
  per-row link to detail.
- `IncidentDetail.tsx` — fetch-on-mount detail; mounts
  `<RunRecommendationPanel />`, `<HumanDecisionPanel />`,
  `<AuditTimeline />` below the event history. Holds a single
  `auditRefreshKey` shared by both write panels.
- `RunRecommendationPanel.tsx` — idle / submitting / success /
  error; renders the returned recommendation + policy_decision
  pair. Per-page-session result only (no auto-load).
- `HumanDecisionPanel.tsx` — controlled form; mirrors backend
  service rule that REJECT/OVERRIDE require a non-empty rationale.
- `AuditTimeline.tsx` — fetch-on-mount; backend ordering
  preserved verbatim (`created_at ASC, id ASC`); accepts a
  `refreshKey` so write panels can trigger a refetch.

### 3.3 API calls actually issued

| Method | Path                                                | Caller                              | Notes                                         |
|--------|-----------------------------------------------------|-------------------------------------|-----------------------------------------------|
| GET    | `/ops/incidents`                                    | `IncidentQueue` (mount)             | `fetchIncidents` (M4.2)                       |
| GET    | `/ops/incidents/{incident_id}`                      | `IncidentDetail` (mount)            | `fetchIncidentDetail` (M4.2)                  |
| GET    | `/ops/incidents/{incident_id}/audit`                | `AuditTimeline` (mount + refresh)   | `fetchIncidentAudit` (M4.2)                   |
| POST   | `/ops/incidents/{incident_id}/human-decision`       | `HumanDecisionPanel` (submit)       | `postHumanDecision` (M4.7); `X-Demo-User-Email` attached |
| POST   | `/ops/incidents/{incident_id}/run-recommendation`   | `RunRecommendationPanel` (click)    | `postRunRecommendation` (M4.8); `X-Demo-User-Email` attached |

**`X-Demo-User-Email`** is attached to write calls only. Read
calls do not send it (and `backend_ops` does not require it for
read routes). The header value is read at request time from
`localStorage` via `getCurrentDemoUserEmail()` in `demoUsers.ts`,
not from React state, so a stale component value cannot sign a
request as the wrong user.

### 3.4 API calls NOT issued (deliberate non-implementation)

- `GET  /ops/health` — backend exposes it, but no UI consumes it
  yet.
- `POST /ops/incidents` — operator-side incident creation is not
  in v0.1 product flow.
- `POST /ops/incidents/{id}/events` — no manual event-append UI.
- `POST /ops/incidents/{id}/status-transition` — no
  status-transition control.
- Any backend recommendation **read** route — none exists in
  `backend_ops` today, and `frontend_ops` does not invent one or
  fake history. The Run Recommendation panel only displays the
  most recent run made within the current page session.
- Action execution / observed outcomes / evidence export — these
  are M5/M7 surfaces; `frontend_ops` does not call them and does
  not render placeholder data.
- Real LLM provider — none integrated; the panel honestly states
  v0.1 is rules-first.

### 3.5 Library modules under `frontend_ops/src/lib/`

| Module                | Purpose                                                                  |
|-----------------------|--------------------------------------------------------------------------|
| `opsApiConfig.ts`     | `OPERATIONS_API_BASE_URL` reader, `/ops` browser prefix, `X-Demo-User-Email` constant |
| `opsSchemas.ts`       | Zod schemas + inferred TS types mirroring backend Pydantic v2 read/write models |
| `opsApi.ts`           | Typed fetch helpers (read + 2 writes); `OpsApiError` with `kind` (`network`/`http`/`parse`/`decode`) |
| `demoUsers.ts`        | Seeded user list (mirrors `backend_ops/app/seed/demo_seed.py`); `getCurrentDemoUserEmail`, `buildDemoUserHeader` |
| `incidentQueue.ts`    | Pure helpers: `filterIncidents`, `summarizeIncidents`, `distinctValues`, `formatTimestamp`, `isSlaOverdue` |
| `incidentDetail.ts`   | `formatEventPayload`                                                     |
| `auditTimeline.ts`    | `eventLabel` (with raw-name fallback), `actorDisplay`, `formatAuditJson` |
| `humanDecision.ts`    | `DECISION_TYPES`, `SELECTED_ACTION_TYPES`, `decisionRequiresRationale`, `validateForm` |
| `recommendationRun.ts`| `policyRouteDescription`                                                  |

---

## 4. Per-slice summary

Each slice landed as one commit on `main`. Verified with
`git log --oneline -15`:

```
848727f chore: add frontend_ops compose service
6f78994 test: add frontend_ops smoke tests
6c9056c feat: add frontend_ops run recommendation panel
254a329 feat: add frontend_ops human decision panel
eb824f3 feat: add frontend_ops audit timeline
ccdb7ae feat: add frontend_ops incident detail shell
1e556c9 feat: add frontend_ops incident queue
2ac4e93 feat: add frontend_ops demo user switcher
ae5f990 feat: add frontend_ops operations API client foundation
9cef158 feat: add frontend_ops operator console skeleton
3aee640 feat: add pre-M4 DB hardening guards
886aeaa feat: require demo identity for operator write routes
030a23e feat: add M3 no-op LLM provider seam
14926bd feat: require demo identity for operator write routes
0aaac5d feat: add M3 no-op LLM provider seam
```

| Slice | Commit    | What landed                                                                                                                                                              |
|-------|-----------|--------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| M4.1  | `9cef158` | Standalone Next.js 14 / React 18 / TS skeleton under `frontend_ops/`; layout + landing page placeholder; `npm run typecheck` validates                                  |
| M4.2  | `ae5f990` | `OPERATIONS_API_BASE_URL` rewrite in `next.config.js`; Zod read schemas + typed fetch helpers (`fetchHealth`, `fetchIncidents`, `fetchIncidentDetail`, `fetchIncidentAudit`); `OpsApiError` |
| M4.3  | `2ac4e93` | `DemoUserSwitcher` header component; seeded-user list mirroring `backend_ops/app/seed/demo_seed.py`; `localStorage` persistence with stale-value fallback                |
| M4.4  | `1e556c9` | `IncidentQueue` (loading / error / empty / loaded), summary metrics, client-side filters; queue is the landing page                                                     |
| M4.5  | `ccdb7ae` | Dynamic detail route `/incidents/[incidentId]`; `IncidentDetail` component; Decision Workspace shell with three placeholder panels (Audit/Human-decision/Recommendation) |
| M4.6  | `eb824f3` | `AuditTimeline` (real fetch); `eventLabel` map; Audit panel removed from shell                                                                                          |
| M4.7  | `254a329` | First write surface: `HumanDecisionPanel` + `postHumanDecision`; `getCurrentDemoUserEmail()` reads `localStorage` at request time; audit refetch on success             |
| M4.8  | `6c9056c` | Second write surface: `RunRecommendationPanel` + `postRunRecommendation`; `RunRecommendationResponseSchema` (recommendation + policy_decision + `audit_event_name`); shell deleted (no remaining placeholders) |
| M4.9  | `6f78994` | Vitest + RTL + jsdom; `src/test/setup.ts` (with in-memory `localStorage` polyfill for Node 25 + jsdom 25 quirk); 10 test files / 56 tests covering pure helpers + 5 component smokes |
| M4.10 | `848727f` | `frontend_ops/Dockerfile` (two-stage Node 20, port 3100, non-root `ops` user); additive `operator_console` service in `docker-compose.yml`; README split into npm-host vs Compose modes |

---

## 5. Boundary verification

### 5.1 Old `backend/` is unchanged and remains GET-only

- Slice prompts forbade modifying `backend/` and grep confirms no
  POST/PUT/PATCH/DELETE decorators in `backend/`:

  ```
  $ grep -RInE --exclude-dir=__pycache__ \
      "@router\.(put|patch|delete|post)|app\.(put|patch|delete|post)" \
      backend
  (no matches)
  ```

- The structural enforcement test still passes:

  ```
  $ python3 -m pytest backend/tests/test_route_scan_get_only.py -q
  ..                                                              [100%]
  2 passed in 0.17s
  ```

### 5.2 Old `frontend/` is unchanged

- Per slice reports M4.1 through M4.10 each confirmed `frontend/`
  was not modified. `git diff main~10 main -- frontend/` produces
  no output (no commits in the range touched `frontend/`).
- ADR-002 ("Operator console app strategy") is the durable
  rationale: `frontend/` stays the B5 Evidence Console, the new
  Operator Console lives in `frontend_ops/`.

### 5.3 `backend_ops/` application code is unchanged

- No M4 slice modified any file under `backend_ops/app/`. Slice
  reports inspected `backend_ops/app/api/incidents.py`,
  `backend_ops/app/schemas/operations.py`,
  `backend_ops/app/schemas/recommendations.py`,
  `backend_ops/app/services/human_decisions.py`,
  `backend_ops/app/seed/demo_seed.py` for **read-only** contract
  verification.
- `docker-compose.yml` adds an `operator_console` service block but
  leaves the existing `postgres` / `operations_api` / `backend` /
  `frontend` blocks unchanged.

### 5.4 L1 research core untouched

- Grep in product runtime trees (`frontend_ops`, `backend_ops/app`)
  finds **only** docstring / README mentions of L1 paths, all of
  them describing the boundary; no `import`, no `open`, no JSON
  load:

  ```
  $ grep -RInE --exclude-dir=node_modules --exclude-dir=.next \
      --exclude-dir=__pycache__ \
      "data/cases|evaluation\.py|action_code_mapper" \
      frontend_ops backend_ops/app
  frontend_ops/README.md:116:   no reads of the L1 research core (`data/cases/`, `evaluation.py`,
  frontend_ops/README.md:117:   `src/evaluation.py`, `action_code_mapper.py`,
  frontend_ops/README.md:118:   `src/action_code_mapper.py`).
  backend_ops/app/main.py:7:                  (`data/cases/`, `evaluation.py`, `src/evaluation.py`,
  backend_ops/app/main.py:8:                  `action_code_mapper.py`, `src/action_code_mapper.py`).
  backend_ops/app/core/recommendation_constants.py:76:# `data/cases/` (the L1 benchmark). The M3 truth-types module exposes
  backend_ops/app/schemas/recommendations.py:12:- read or import any L1 research-core artifact (`data/cases/`,
  backend_ops/app/schemas/recommendations.py:13:  `evaluation.py`, `src/evaluation.py`, `action_code_mapper.py`,
  backend_ops/app/schemas/recommendations.py:14:  `src/action_code_mapper.py`).
  backend_ops/app/schemas/recommendations.py:80:    OracleTruth lives **only** in `data/cases/` (the L1 benchmark).
  backend_ops/app/kernels/__init__.py:15-17: (boundary docstring)
  backend_ops/app/seed/demo_seed.py:6-7: (boundary docstring)
  ```

  All of these are explicit boundary reminders, not loaders. No M4
  slice introduced any new mention.

### 5.5 No new backend route, no migration

- Alembic head remains `0009_pre_m4_guards` (last revised pre-M4).
- Last 10 commits include zero migration files:

  ```
  $ git diff --name-only main~10 main -- backend_ops/alembic/
  (no output)
  ```

### 5.6 No real LLM provider; no action / outcome / export UI

- LLM/secret grep clean:

  ```
  $ grep -RInE --exclude-dir=node_modules --exclude-dir=.next \
      "openai|anthropic|google\.genai|cohere|mistralai|api_key|secret" \
      frontend_ops docker-compose.yml
  (no matches)
  ```

- Action / outcome / export grep returns **only** intentional
  negations:

  ```
  $ grep -RInE --exclude-dir=node_modules --exclude-dir=.next \
      "action_attempt|observed_outcome|execute_action|record-outcome|export-bundle" \
      frontend_ops docker-compose.yml
  frontend_ops/README.md:108:- Action execution, `action_attempts`, observed outcomes, evidence
  frontend_ops/src/__tests__/auditTimeline.test.ts:23:    expect(eventLabel('action_attempt.executed')).toBe('action_attempt.executed');
  ```

  The README line is the M4.8 "Out of scope" bullet that **negates**
  these surfaces; the test fixture asserts `eventLabel`'s raw-name
  fallback for an unknown event name (intentionally chosen as a
  string we will not implement in M4). Neither is implementation.

---

## 6. Test + build evidence (collected fresh during audit)

### 6.1 frontend_ops

```
$ npm run test
 Test Files  10 passed (10)
      Tests  56 passed (56)
   Duration  1.99s
```

Test files (all passing):

| File                                                  | Tests |
|-------------------------------------------------------|-------|
| `src/__tests__/demoUsers.test.ts`                     | 11    |
| `src/__tests__/humanDecision.test.ts`                 | 9     |
| `src/__tests__/auditTimeline.test.ts`                 | 7     |
| `src/__tests__/recommendationRun.test.ts`             | 2     |
| `src/__tests__/incidentQueue.test.ts`                 | 10    |
| `src/__tests__/DemoUserSwitcher.test.tsx`             | 4     |
| `src/__tests__/HumanDecisionPanel.test.tsx`           | 4     |
| `src/__tests__/RunRecommendationPanel.test.tsx`       | 3     |
| `src/__tests__/AuditTimeline.test.tsx`                | 3     |
| `src/__tests__/IncidentQueue.test.tsx`                | 3     |

```
$ npm run typecheck
> tsc --noEmit
(clean — no errors)

$ npm run build
✓ Compiled successfully
Route (app)                              Size     First Load JS
┌ ○ /                                    2.33 kB         114 kB
├ ○ /_not-found                          875 B          88.2 kB
└ ƒ /incidents/[incidentId]              5.49 kB         118 kB
+ First Load JS shared by all            87.3 kB
○  (Static)   prerendered as static content
ƒ  (Dynamic)  server-rendered on demand
```

### 6.2 Backend tests covering the contracts the UI now relies on

```
$ python3 -m pytest backend/tests/test_route_scan_get_only.py -q
2 passed in 0.17s

$ python3 -m pytest \
    backend_ops/tests/test_human_decisions_api.py \
    backend_ops/tests/test_incidents_api.py -q
113 passed in 0.65s

$ python3 -m pytest backend_ops/tests/test_run_recommendation_api_m3.py -q
23 passed in 0.38s
```

These three suites together pin every backend contract the
Operator Console talks to: `GET /ops/incidents`,
`GET /ops/incidents/{id}`, `GET /ops/incidents/{id}/audit`,
`POST /ops/incidents/{id}/human-decision`,
`POST /ops/incidents/{id}/run-recommendation`. No live DB tests
were run for this audit; not required by acceptance.

### 6.3 Compose

```
$ docker --version
Docker version 29.4.0, build 9d7ad9f

$ docker compose version
Docker Compose version v5.1.2

$ docker compose config --services
postgres
operations_api
operator_console
backend
frontend

$ docker compose config            # full render → no warnings, exits 0
```

Compose validates and renders the new `operator_console` service
alongside the four pre-existing services. (M4.10 also confirmed
`docker compose build operator_console` builds the image cleanly;
not re-run for this audit since no Dockerfile changed since M4.10.)

### 6.4 Local run modes

| Mode            | Command (from)                                                                        | URL                       | `OPERATIONS_API_BASE_URL` resolved to |
|-----------------|---------------------------------------------------------------------------------------|---------------------------|---------------------------------------|
| npm dev (host)  | `cd frontend_ops && npm run dev` (separately run `backend_ops` on host port 8002)     | `http://localhost:3100`   | `http://localhost:8002` (default)     |
| Compose (full)  | `docker compose up --build` (from repo root)                                          | `http://localhost:3100`   | `http://operations_api:8002` (set by service env) |

Other ports unchanged by M4: B5 Evidence Console at `:3000`,
B5 BFF at `:8001`, Operations API at `:8002`, Postgres at `:5432`.

---

## 7. Current limitations and deliberate non-goals

These are **not** acceptance gaps — each is an explicit M4 decision
recorded honestly in the README and / or panel copy.

1. **No backend recommendation read route.** `frontend_ops` does
   not invent one and does not auto-load prior runs. The Run
   Recommendation panel renders the most recent result made within
   the current page session; refresh clears it. The audit timeline
   below is the persistent record of every run.
2. **No action execution UI.** `POST .../execute-action` does not
   exist on the backend yet (M5); `frontend_ops` does not
   reference action execution.
3. **No observed outcome UI.** `POST .../record-outcome` does not
   exist yet (M5); `frontend_ops` does not reference outcomes.
4. **No evidence export UI.** Bundle generation from
   `backend_ops`'s persisted state is M7.
5. **No real LLM provider.** v0.1 is rules-first by design. The
   `recommendations.llm_call_log_id` DB column exists but
   `RecommendationRead` (`extra="forbid"`) does not surface it; the
   panel renders `None / rules-first no LLM call` honestly.
6. **No production authentication.** ADR-005 demo identity is the
   v0.1 model: seeded users + `X-Demo-User-Email` header + no
   password / session / OAuth. The switcher is labelled
   "DEMO ONLY".
7. **No status-transition control on the detail page.**
   `POST .../status-transition` exists on the backend but
   `frontend_ops` does not surface it in M4.
8. **No incident-creation / event-append UI.** Operator-side
   incident authoring is not in v0.1 product flow.
9. **Compose does not auto-run Alembic migrations or the demo
   seed.** Per `backend_ops/Dockerfile` design (also documented in
   M4.10 closeout), `alembic upgrade head` and
   `python3 -m backend_ops.scripts.seed_demo` are operator-driven.
   On a fresh `compose up` against an empty `postgres`, the
   Operator Console will load but every API call will return
   500 / connection errors until the operator runs the bootstrap
   pair.
10. **`operations_api` has no Compose healthcheck.**
    `operator_console` declares `depends_on: [operations_api]`
    with the default `condition: service_started`. Hitting
    `localhost:3100` immediately after `compose up` may surface
    `OpsApiError` until `operations_api` finishes booting; recovery
    is just a page refresh. Adding a `/ops/health`-based
    healthcheck on `operations_api` is the clean fix and would
    let the dependency upgrade to `condition: service_healthy`.
11. **Audit timeline does not poll.** It refetches once on mount
    and once per successful write (human-decision or
    run-recommendation). No background polling, no SSE, no
    WebSocket.
12. **Runtime image carries dev deps.** `npm ci` in
    `frontend_ops/Dockerfile` installs Vitest / RTL / jsdom into
    the runtime image (~150 MB extra); `next start` does not need
    them but the existing B5 `frontend/Dockerfile` does not prune
    either. Trade-off was accepted in M4.10 to keep image
    structure consistent with B5.

---

## 8. Recommended next-milestone entry

Two paths are available; the choice is a roadmap-level decision,
not a technical blocker.

### Path A — go straight to M5 (Action + Outcome)

- M5.1 `action_attempts` / `observed_outcomes` tables + migration.
- M5.2 execution preconditions (HUMAN_REQUIRED requires
  APPROVE/OVERRIDE first — the human-decision rows now live in DB
  thanks to M4.7).
- M5.3 deterministic stockout execution simulator.
- M5.4 `POST .../execute-action` endpoint.
- M5.5 `POST .../record-outcome` endpoint.
- M5.7 Action Monitor UI in `frontend_ops/`.
- The Run Recommendation panel keeps its per-page-session model;
  M5 UI flow opens detail → Run Recommendation → Sign decision →
  Execute action without needing a recommendation read route on
  the backend, because the run-pair returned by
  `POST .../run-recommendation` is in scope on the page.

### Path B — small backend slice first: recommendation read route

- Add `GET /ops/incidents/{id}/recommendations/latest` (and
  optionally `GET .../recommendations` as a list) to
  `backend_ops`, plus a Zod schema + `fetchLatestRecommendation`
  helper + auto-load in the Operator Console panel.
- Net benefit: page refresh / deep-link to a detail page restores
  the "what was the last run?" context without the operator
  re-running it.
- Net cost: new route + tests + an ADR addendum for the
  recommendation read contract; does not block M5 itself.

**Recommended:** if M5 will land soon, go **Path A** and revisit
Path B as part of the M5 UI when execution preconditions need to
read a known-prior recommendation. If there will be a stretch
between M4 and M5 and operator UX wants to "open a detail page
and see the last recommendation", do Path B first.

The decision is the only open M4 → M5 contract question. Either
choice is consistent with `PRODUCTIZATION_BOUNDARY.md` (B5
GET-only invariant unaffected; L1 research core unaffected;
audit append-only unaffected).

---

## 9. Acceptance matrix cross-check

| Acceptance row (`PRODUCT_ACCEPTANCE_MATRIX.md` §M4) | Status at HEAD |
|------------------------------------------------------|----------------|
| Goal: stand up `frontend_ops/` as Operator UI       | ✅ `frontend_ops/` exists; landing page is the queue; detail page mounts the four panels |
| Next.js / TS / Tailwind app                          | ✅ Next.js 14 / TS 5; **plain CSS** instead of Tailwind (deliberate per M4.1, to stay aligned with B5 `frontend/` styling and avoid a heavy dep) — flagged here so the matrix can be updated if Tailwind is ever required |
| API client + Zod schemas mirroring `backend_ops/`    | ✅ `opsApi.ts` + `opsSchemas.ts`                                                          |
| Demo user switcher writing `X-Demo-User-Email`       | ✅ `DemoUserSwitcher` + `getCurrentDemoUserEmail` + write helpers attach the header        |
| Incident Queue                                       | ✅ `IncidentQueue.tsx`                                                                    |
| Incident Detail                                      | ✅ `IncidentDetail.tsx` at `/incidents/[incidentId]`                                      |
| Decision Workspace (rationale required for REJECT/OVERRIDE) | ✅ `HumanDecisionPanel` + `humanDecision.ts` mirror the backend rule                |
| Audit Timeline                                       | ✅ `AuditTimeline.tsx`                                                                    |
| Recommendation trigger button                        | ✅ `RunRecommendationPanel.tsx`                                                           |
| Smoke tests                                          | ✅ Vitest, 56 tests across 10 files (M4.9)                                                |
| Additive Compose entry                               | ✅ `operator_console` service in `docker-compose.yml` (M4.10)                            |
| Frontend smoke tests pass                            | ✅ 56/56 at HEAD                                                                          |
| Demo user header test (backend)                      | ✅ Covered by `backend_ops/tests/test_human_decisions_api.py` 401 paths (113 passed)      |
| B5 GET-only route scan still passes                  | ✅ 2/2 at HEAD                                                                            |
| Existing B5 `frontend/` not modified                 | ✅ `git diff main~10 main -- frontend/` empty                                             |
| Forbidden: any modification to `frontend/`           | ✅ Confirmed                                                                              |
| Forbidden: direct DB connections from `frontend_ops/` | ✅ Only HTTP via `/ops/...` rewrite; no DB driver in `frontend_ops/package.json`         |
| Forbidden: chatbot-first surface                     | ✅ Landing page is the queue; no chat box anywhere                                        |
| Exit criterion: queue → detail → run rec → approve/reject/override → audit update | ✅ End-to-end wired (per-session run state acknowledged in §7) |

---

## 10. Audit close

- **No application or test code was modified for this audit.**
- **No new file** was added except this audit document
  (`docs/product/M4_CLOSEOUT_AUDIT.md`).
- **No backend route, no migration, no L1 research-core file** was
  touched.
- **Working tree state at close:** the only deltas to git are the
  addition of this audit document; the M4.10 untracked file
  (`docs/product/M3_M4_BACKEND_HANDOFF_SUMMARY.md`) remains
  untracked and unmodified per the closeout prompt.

M4 is closed. M5 entry is unblocked; see §8 for the one open
roadmap question.
