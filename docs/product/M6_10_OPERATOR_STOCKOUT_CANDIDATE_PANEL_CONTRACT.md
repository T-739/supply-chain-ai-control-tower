# M6.10 Operator Console Stockout Candidate Generation Panel — Contract

**Slice:** M6.10 — Operator Console Stockout Candidate Generation
Panel.
**Status:** Frontend integration only. No backend code, schema,
service, repository, route, migration, or seed changed.
**Date:** 2026-05-04.

**Source of truth:**
- [M6_5_STOCKOUT_CANDIDATE_DETECTOR_CONTRACT.md](M6_5_STOCKOUT_CANDIDATE_DETECTOR_CONTRACT.md)
  — the route-free detector that produces the candidates the
  panel lists.
- [M6_7_STOCKOUT_INCIDENT_GENERATION_ROUTE_CONTRACT.md](M6_7_STOCKOUT_INCIDENT_GENERATION_ROUTE_CONTRACT.md)
  — the operator-triggered POST the panel calls.
- [M6_9_STOCKOUT_CANDIDATE_READ_ROUTE_CONTRACT.md](M6_9_STOCKOUT_CANDIDATE_READ_ROUTE_CONTRACT.md)
  — the read-only GET the panel calls on mount and on refresh.
- [PRODUCTIZATION_BOUNDARY.md](PRODUCTIZATION_BOUNDARY.md) — B5
  `frontend/` Evidence Console stays read-only; this slice lives
  entirely in `frontend_ops/` (write-enabled Operator Console).
- [ADR/ADR-005-demo-identity-strategy.md](ADR/ADR-005-demo-identity-strategy.md)
  — demo identity is the seeded `X-Demo-User-Email` header for
  writes; reads do not require it.
- [ADR/ADR-007-demo-incident-strategy.md](ADR/ADR-007-demo-incident-strategy.md)
  — stockout-first; carrier delay deferred.

---

## 1. Scope

What this slice adds:

- One new React component
  `frontend_ops/src/components/StockoutCandidatePanel.tsx` mounted
  on the Operator Console landing page (`src/app/page.tsx`)
  beneath the existing `IncidentQueue`.
- Zod schemas + inferred TypeScript types for the M6.5 / M6.7 /
  M6.9 stockout candidate vocabulary in
  `frontend_ops/src/lib/opsSchemas.ts`:
  - `StockoutCandidateSchema` (`StockoutCandidate`).
  - `ListStockoutCandidatesResponseSchema`
    (`ListStockoutCandidatesResponse`).
  - `GenerateStockoutIncidentRequestSchema`
    (`GenerateStockoutIncidentRequest`).
  - `GenerateStockoutIncidentResponseSchema`
    (`GenerateStockoutIncidentResponse`).
  - Closed Literal mirrors:
    - `severity_hint`: `HIGH | MEDIUM`.
    - `reason_code`: `INVENTORY_BELOW_REORDER_POINT`.
    - `audit_event_name`:
      `incident.generated_from_stockout_candidate`.
- API client helpers in `frontend_ops/src/lib/opsApi.ts`:
  - `fetchStockoutCandidates(networkId)` — GET helper, no demo
    identity attached, validates with
    `ListStockoutCandidatesResponseSchema`.
  - `generateStockoutIncident(networkId, candidateId)` — POST
    helper, attaches `X-Demo-User-Email` via the existing
    `getCurrentDemoUserEmail()` seam, validates with
    `GenerateStockoutIncidentResponseSchema`, surfaces 409
    duplicate / candidate-not-found errors through the existing
    `OpsApiError.detail`.
- A new test file
  `frontend_ops/src/__tests__/StockoutCandidatePanel.test.tsx`
  with 13 tests across A-E in §4 below.

What this slice does **not** add: every guardrail in §5 below.

## 2. Backend routes consumed

The panel consumes exactly two existing backend routes. **No
backend route was added or modified** in this slice.

| Route | Slice | Auth | Side effects (per backend contract) |
|---|---|---|---|
| `GET /ops/networks/{network_id}/stockout-candidates` | M6.9 | none required | none — read-only |
| `POST /ops/networks/{network_id}/stockout-incidents` | M6.7 | `X-Demo-User-Email` (ADR-005) | one `incidents` row + one `events` row + one incident-scoped `audit_logs` row per successful 201 |

Closed-vocabulary 409 reasons surfaced by the panel:

- `STOCKOUT_CANDIDATE_NOT_FOUND` — rendered as a refresh-prompt
  message ("This candidate is no longer present…").
- `STOCKOUT_CANDIDATE_ALREADY_HAS_ACTIVE_INCIDENT` — rendered
  verbatim as the operator-readable duplicate copy:
  > An active incident already exists for this candidate.
  > Resolve or close the existing incident before generating a
  > new one.

## 3. Hardcoded demo network id

`net_demo_stockout` — the seeded M6.3 demo network. The panel
exports the constant `M6_10_DEMO_NETWORK_ID` from
`StockoutCandidatePanel.tsx` so future slices that introduce a
network picker can replace the hardcoded default in one place.

A future slice (out of scope for M6.10) can surface a network
picker; the current slice is deliberately narrow to the demo.

## 4. UI behavior

On mount the panel:

1. Fetches `GET /ops/networks/net_demo_stockout/stockout-candidates`
   via `fetchStockoutCandidates` (no demo identity header).
2. Renders one of four states: loading, error, empty, loaded.
3. For each candidate row, renders SKU / warehouse_id /
   quantity_on_hand / reorder_point / safety_stock /
   shortage_units / severity_hint / reason_code, plus a
   per-row "Generate Incident" button.
4. On click of "Generate Incident":
   - calls `generateStockoutIncident("net_demo_stockout", candidate.candidate_id)`,
   - on 201, surfaces `incident.id`, `incident.status`,
     `incident.severity`, `audit_event_name`, and a Next.js
     `<Link>` to `/incidents/{incident.id}`,
   - on 409 `STOCKOUT_CANDIDATE_ALREADY_HAS_ACTIVE_INCIDENT`,
     renders the operator-readable duplicate copy verbatim,
   - on any other `OpsApiError`, renders the existing
     error-message helper (mirrors the M4.7 / M4.8 / M5 panels).

The panel does **not** optimistically add a row to the Incident
Queue; the queue refreshes on its own when the operator visits or
re-mounts the page. The panel does **not** invent any audit row,
recommendation row, action attempt, observed outcome, or status
transition.

## 5. Non-scope / deferrals

This slice deliberately does **not**:

- **Build a full network configuration UI.** No supplier /
  warehouse / carrier / inventory CRUD.
- **Add cost-policy or SLA-policy UI.**
- **Add CSV / JSON / mock webhook ingestion UI.**
- **Auto-run recommendation, execute action, record outcome, or
  resolve an incident.** Those continue to live in the existing
  Incident Detail workspace (M4.5 / M4.7 / M4.8 / M5.4.2 /
  M5.5.2 / M2.6 + M5.6 close).
- **Insert any local fake audit row, recommendation row, action
  attempt, observed outcome, or incident.** The audit timeline
  remains the single source of truth.
- **Use a chatbot-first UI.** No free-form prompt textarea, no
  "Ask AI" primary action, no LLM-shaped fields, no
  oracle-truth fields anywhere in the rendered DOM.
- **Make any backend route change.** The `/ops` route surface is
  unchanged at exactly 21 entries. No PUT / PATCH / DELETE.
- **Add a real LLM provider.** v0.1 is rules-first; the panel's
  honesty copy says so.
- **Add production auth.** Demo identity remains the seeded
  `X-Demo-User-Email` header (ADR-005).
- **Add carrier-delay support.** Deferred per ADR-007.
- **Touch B5 `frontend/` (read-only Evidence Console).** This
  slice lives entirely in `frontend_ops/`.
- **Touch B5 `backend/` or the L1 research core.** No backend
  files modified.
- **Add an Alembic migration.** Alembic head remains
  `0012_audit_log_scope_gen` (M6.2.0).
- **Modify the M6.3 seed data.**

## 6. Generated incident lifecycle

Once an incident is generated, the supervised lifecycle continues
**outside** this panel:

1. The operator clicks the rendered link to
   `/incidents/{incident_id}`.
2. The existing Incident Detail workspace mounts, where the M4.7
   Human Decision Panel, M4.8 Run Recommendation Panel, M5.4.2
   Execute Action Panel, M5.5.2 Record Outcome Panel, and the
   Close Incident Panel (M5.6 guard) are already wired.
3. The audit timeline below those panels renders the full audit
   chain — including the
   `incident.generated_from_stockout_candidate` row this slice
   produced via the M6.7 backend write.

## 7. Test coverage

`frontend_ops/src/__tests__/StockoutCandidatePanel.test.tsx`
contains 13 tests across the prompt's §A-E:

- **A. Fetch candidates** — loading then loaded list; helper
  called with `M6_10_DEMO_NETWORK_ID` exactly once on mount; no
  `RequestInit` arg with a demo identity header.
- **B. Empty state** — `count=0` renders an explicit empty
  message; no table is rendered.
- **C. Generate incident** — button click calls
  `generateStockoutIncident(networkId, candidateId)` with
  exactly two positional args; renders the new incident id,
  status, severity, audit event name, and a `<Link>` to
  `/incidents/{incidentId}`; does not call
  `postRunRecommendation`, `postHumanDecision`, `executeAction`,
  `recordOutcome`, or `transitionIncidentStatus`.
- **D. Duplicate 409** —
  `STOCKOUT_CANDIDATE_ALREADY_HAS_ACTIVE_INCIDENT` renders the
  operator-readable duplicate copy verbatim (the closed reason
  code itself is not surfaced); no crash; the candidate row
  remains in the DOM and the button is re-enabled.
- **E. Boundary / no chatbot** — no `<textarea>` element; no
  "Ask AI" / "Chat with" / `prompt:` strings; no
  `oracle_truth_id` / `case_id` / `evaluation_id` /
  `llm_response` / `chain_of_thought` / `prompt` keys in the
  rendered DOM; rules-first / no-auto-recommendation honesty
  copy is rendered; copy explicitly states reads do not require
  a demo identity.

The existing `M5OperatorFlow.test.tsx` smoke remains green
(panel is mounted on the landing page only; the M5 smoke mounts
`IncidentDetail` directly and does not see the new panel).

## 8. Route surface

Backend `/ops` surface remains exactly **21 path-method entries**
after M6.10 — the M6.7 / M6.9 surface unchanged. Still no PUT /
PATCH / DELETE anywhere under `/ops`. Verified by:

- `python3 -m pytest backend/tests/test_route_scan_get_only.py -q`
- `python3 -m pytest backend_ops/tests -q`
