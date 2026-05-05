# M6 Product Backbone Integration Audit

**Status:** Complete at the stockout configurable-twin demo level.
**Milestone:** M6 — Product Backbone Integration (M6.0 → M6.10).
**Scope of this document:** Milestone-level integration audit
that records the current M6 exit state across `backend_ops/`,
`frontend_ops/`, the `/ops` route surface, the configurable-twin
seed fixture, audit semantics, the generated stockout
incident lifecycle, test evidence, and explicitly-deferred work.
This is **not** a new implementation plan and **not** a slice
contract — every claim below describes what is already in the
repo as of M6.10.
**Date:** 2026-05-04.
**Companion documents:**
[PRODUCTIZATION_BOUNDARY.md](PRODUCTIZATION_BOUNDARY.md),
[PRODUCT_ACCEPTANCE_MATRIX.md](PRODUCT_ACCEPTANCE_MATRIX.md),
[PRODUCTIZATION_ROADMAP_v1_1.md](PRODUCTIZATION_ROADMAP_v1_1.md),
[PRODUCTIZATION_ROADMAP_ADDENDUM_M6_0.md](PRODUCTIZATION_ROADMAP_ADDENDUM_M6_0.md),
[M5_CLOSEOUT_AUDIT.md](M5_CLOSEOUT_AUDIT.md),
[M6_0_DEMO_READINESS_CLOSEOUT.md](M6_0_DEMO_READINESS_CLOSEOUT.md),
[M6_1_CLOSEOUT_AUDIT.md](M6_1_CLOSEOUT_AUDIT.md),
[M6_1_NETWORK_TABLES_FIELD_MAPPING.md](M6_1_NETWORK_TABLES_FIELD_MAPPING.md),
[M6_2_0_AUDIT_LOG_SCOPE_GENERALIZATION_CONTRACT.md](M6_2_0_AUDIT_LOG_SCOPE_GENERALIZATION_CONTRACT.md),
[M6_2_NETWORK_CRUD_API_CONTRACT.md](M6_2_NETWORK_CRUD_API_CONTRACT.md),
[M6_2_CLOSEOUT_AUDIT.md](M6_2_CLOSEOUT_AUDIT.md),
[M6_3_NETWORK_SEED_FIXTURES_CONTRACT.md](M6_3_NETWORK_SEED_FIXTURES_CONTRACT.md),
[M6_4_CHILD_RESOURCE_READ_API_CONTRACT.md](M6_4_CHILD_RESOURCE_READ_API_CONTRACT.md),
[M6_5_STOCKOUT_CANDIDATE_DETECTOR_CONTRACT.md](M6_5_STOCKOUT_CANDIDATE_DETECTOR_CONTRACT.md),
[M6_6_STOCKOUT_INCIDENT_GENERATION_SERVICE_CONTRACT.md](M6_6_STOCKOUT_INCIDENT_GENERATION_SERVICE_CONTRACT.md),
[M6_7_STOCKOUT_INCIDENT_GENERATION_ROUTE_CONTRACT.md](M6_7_STOCKOUT_INCIDENT_GENERATION_ROUTE_CONTRACT.md),
[M6_7_CLOSEOUT_AUDIT.md](M6_7_CLOSEOUT_AUDIT.md),
[M6_9_STOCKOUT_CANDIDATE_READ_ROUTE_CONTRACT.md](M6_9_STOCKOUT_CANDIDATE_READ_ROUTE_CONTRACT.md),
[M6_10_OPERATOR_STOCKOUT_CANDIDATE_PANEL_CONTRACT.md](M6_10_OPERATOR_STOCKOUT_CANDIDATE_PANEL_CONTRACT.md),
[ADR/ADR-003-layered-write-architecture.md](ADR/ADR-003-layered-write-architecture.md),
[ADR/ADR-004-event-append-strategy.md](ADR/ADR-004-event-append-strategy.md),
[ADR/ADR-005-demo-identity-strategy.md](ADR/ADR-005-demo-identity-strategy.md),
[ADR/ADR-007-demo-incident-strategy.md](ADR/ADR-007-demo-incident-strategy.md).

---

## 1. Executive verdict

- **M6 product-backbone integration is complete at the stockout
  configurable-twin demo level.** The twelve M6 slices (M6.0
  through M6.10, including the M6.2.0 audit-log generalization
  micro-slice) have all landed, closed, and been re-verified by
  the per-slice tests plus the full `backend_ops/` and
  `frontend_ops/` suites.
- **The system now has an end-to-end backend + frontend path
  from seeded network inventory to a generated stockout
  incident.** The Operator Console reads candidates from the
  M6.5 detector via the M6.9 GET route and generates an
  incident through the M6.7 POST route. The generated incident
  lands in the same `incidents` / `events` / `audit_logs`
  tables that the M1-M5 supervised loop already operates on,
  so the operator continues the lifecycle in the existing
  Incident Detail workspace.
- **The generated incident can complete the existing M3 / M5
  supervised lifecycle.** M6.8 verifies, in-memory through
  `TestClient`, that a candidate-generated incident can run
  through `POST /run-recommendation`, the optional
  `POST /human-decision` (only on the `HUMAN_REQUIRED` policy
  path), `POST /execute-action`, `POST /record-outcome`, and a
  final `POST /status-transition → RESOLVED`, and that
  `GET /incidents/{id}/audit` returns the documented audit
  subsequence.
- **M6 does not yet include CSV / JSON import, mock-webhook
  ingestion, recommendation network-context wiring, carrier-
  delay support, or a full network configuration UI.** Each of
  these is enumerated in §12 (Deferred work) so a later slice
  can pick them up without re-deriving context.
- **M6 is ready for the next milestone / next decision point.**
  §13 below recommends two narrow alternatives (M7 evidence
  export, or M6.12 frontend continuity smoke) and explains the
  trade-off.

---

## 2. What M6 added

| Slice | Title | Type | Closeout |
|---|---|---|---|
| M6.0 | Demo Readiness Gate | gate / docs | [M6_0_DEMO_READINESS_CLOSEOUT.md](M6_0_DEMO_READINESS_CLOSEOUT.md) |
| M6.1 | Network Tables Foundation | DB schema | [M6_1_CLOSEOUT_AUDIT.md](M6_1_CLOSEOUT_AUDIT.md) |
| M6.2.0 | Audit Log Scope Generalization | DB schema (audit) | [M6_2_0_AUDIT_LOG_SCOPE_GENERALIZATION_CONTRACT.md](M6_2_0_AUDIT_LOG_SCOPE_GENERALIZATION_CONTRACT.md) |
| M6.2 | Supply Network API Foundation | backend route + service | [M6_2_CLOSEOUT_AUDIT.md](M6_2_CLOSEOUT_AUDIT.md) |
| M6.3 | Network Seed Fixtures | seed data | [M6_3_NETWORK_SEED_FIXTURES_CONTRACT.md](M6_3_NETWORK_SEED_FIXTURES_CONTRACT.md) |
| M6.4 | Child Resource Read APIs | backend routes | [M6_4_CHILD_RESOURCE_READ_API_CONTRACT.md](M6_4_CHILD_RESOURCE_READ_API_CONTRACT.md) |
| M6.5 | Stockout Candidate Detector | route-free service | [M6_5_STOCKOUT_CANDIDATE_DETECTOR_CONTRACT.md](M6_5_STOCKOUT_CANDIDATE_DETECTOR_CONTRACT.md) |
| M6.6 | Route-Free Stockout Incident Generation Service | route-free service | [M6_6_STOCKOUT_INCIDENT_GENERATION_SERVICE_CONTRACT.md](M6_6_STOCKOUT_INCIDENT_GENERATION_SERVICE_CONTRACT.md) |
| M6.7 | Stockout Incident Generation API Route | backend route | [M6_7_STOCKOUT_INCIDENT_GENERATION_ROUTE_CONTRACT.md](M6_7_STOCKOUT_INCIDENT_GENERATION_ROUTE_CONTRACT.md), [M6_7_CLOSEOUT_AUDIT.md](M6_7_CLOSEOUT_AUDIT.md) |
| M6.8 | Generated Incident Lifecycle Smoke | tests | (tests file `test_generated_stockout_lifecycle_m6.py`) |
| M6.9 | Stockout Candidate Read API Route | backend route | [M6_9_STOCKOUT_CANDIDATE_READ_ROUTE_CONTRACT.md](M6_9_STOCKOUT_CANDIDATE_READ_ROUTE_CONTRACT.md) |
| M6.10 | Operator Console Stockout Candidate Generation Panel | frontend | [M6_10_OPERATOR_STOCKOUT_CANDIDATE_PANEL_CONTRACT.md](M6_10_OPERATOR_STOCKOUT_CANDIDATE_PANEL_CONTRACT.md) |

Per-slice plain-language summary:

- **M6.0** — pre-M6 demo-readiness gate. No new product code;
  established the seeded `M5` walkthrough as the baseline that
  every subsequent M6 slice would have to keep green.
- **M6.1** — added the eight configurable-twin tables to the
  `backend_ops/` schema (Alembic revision `0011_network_tables`).
  No routes, no service code, no UI.
- **M6.2.0** — generalized `audit_logs` from incident-only scope
  to `(entity_type, entity_id, incident_id NULL)` so future
  network-scoped audit rows do not break the M2.10 append-only
  trigger. Bumped Alembic head to
  `0012_audit_log_scope_gen` — the head every later M6 slice
  has held without re-bumping.
- **M6.2** — added the top-level supply-network CRUD foundation
  (`POST /ops/networks`, `GET /ops/networks`,
  `GET /ops/networks/{network_id}`) plus the closed-vocabulary
  reason code `NETWORK_NAME_ALREADY_EXISTS`. Writes one
  `supply_networks` row plus one entity-scoped audit row per
  successful create.
- **M6.3** — deterministic seed fixtures across all eight
  configurable-twin tables, including one `SKU_DEMO_LOW`
  inventory row whose levels are intentionally below reorder
  point so M6.5 surfaces exactly one candidate.
- **M6.4** — five read-only child-resource routes under
  `/ops/networks/{network_id}/...` (warehouses, inventory,
  suppliers, carriers, customer-zones). No write companions.
- **M6.5** — the route-free stockout candidate detector
  (`detect_stockout_candidates(session, network_id)`). Pure
  read; closed reason vocabulary
  (`INVENTORY_BELOW_REORDER_POINT`); deterministic candidate id.
- **M6.6** — the route-free incident-generation service
  (`generate_stockout_incident_from_candidate`). Wraps M6.5,
  writes one incident + one event + one incident-scoped audit
  row, enforces the duplicate-active guard against
  `OPEN | WAITING_HUMAN | ACTION_SUBMITTED`.
- **M6.7** — the operator-triggered HTTP wrapper around the
  M6.6 service: `POST /ops/networks/{network_id}/stockout-incidents`.
  Demo identity required (ADR-005); 201 carries the closed
  `audit_event_name` Literal.
- **M6.8** — default-suite, in-memory integration smoke that
  drives a generated incident through the full M3 / M5
  supervised loop in `TestClient`, asserting the audit
  subsequence.
- **M6.9** — read-only HTTP companion to M6.7:
  `GET /ops/networks/{network_id}/stockout-candidates`. No
  demo identity, no writes.
- **M6.10** — `frontend_ops/` Operator Console panel
  (`StockoutCandidatePanel`) on the landing page, beneath the
  Incident Queue. Reads from M6.9, writes through M6.7,
  surfaces the generated incident id with a link to
  `/incidents/{id}` so the operator continues the lifecycle in
  the existing Incident Detail workspace. No frontend route
  change — a panel on the existing landing page.

---

## 3. Current `backend_ops` route surface

Final `/ops` route surface after M6.10 — **exactly 21
path-method entries**:

| # | Method | Path | Source slice |
|---|---|---|---|
| 1 | GET | `/ops/health` | M1 |
| 2 | POST | `/ops/incidents` | M2.2 |
| 3 | GET | `/ops/incidents` | M2.3 |
| 4 | GET | `/ops/incidents/{incident_id}` | M2.4 |
| 5 | POST | `/ops/incidents/{incident_id}/events` | M2.5 |
| 6 | POST | `/ops/incidents/{incident_id}/status-transition` | M2.6 (+ M5.6 guard) |
| 7 | POST | `/ops/incidents/{incident_id}/human-decision` | M2.7 |
| 8 | GET | `/ops/incidents/{incident_id}/audit` | M2.8 |
| 9 | POST | `/ops/incidents/{incident_id}/run-recommendation` | M3.6b |
| 10 | POST | `/ops/incidents/{incident_id}/execute-action` | M5.4.2 |
| 11 | POST | `/ops/incidents/{incident_id}/record-outcome` | M5.5.2 |
| 12 | POST | `/ops/networks` | **M6.2** |
| 13 | GET | `/ops/networks` | **M6.2** |
| 14 | GET | `/ops/networks/{network_id}` | **M6.2** |
| 15 | GET | `/ops/networks/{network_id}/warehouses` | **M6.4** |
| 16 | GET | `/ops/networks/{network_id}/inventory` | **M6.4** |
| 17 | GET | `/ops/networks/{network_id}/suppliers` | **M6.4** |
| 18 | GET | `/ops/networks/{network_id}/carriers` | **M6.4** |
| 19 | GET | `/ops/networks/{network_id}/customer-zones` | **M6.4** |
| 20 | POST | `/ops/networks/{network_id}/stockout-incidents` | **M6.7** |
| 21 | GET | `/ops/networks/{network_id}/stockout-candidates` | **M6.9** |

Hard surface invariants that hold after M6.10:

- **No PUT** anywhere under `/ops`.
- **No PATCH** anywhere under `/ops`.
- **No DELETE** anywhere under `/ops`.
- The M6 slices added 10 new entries (rows 12–21 above): three
  M6.2 network CRUD foundation routes, five M6.4 child-resource
  read routes, the M6.7 stockout-incident generation POST, and
  the M6.9 stockout-candidate read GET.
- Every other entry in the surface (rows 1–11) is unchanged
  from the M5 closeout.

The central pin lives at
[`backend_ops/tests/test_product_invariants_m2.py`](../../backend_ops/tests/test_product_invariants_m2.py)
and is mirrored by ~26 per-slice route-surface tests; the
M6.9 contract doc records the same surface at the slice level.

---

## 4. Current Alembic / DB state

- **Alembic head remains `0012_audit_log_scope_gen`.**
- **M6.1** added the configurable-twin tables (revision
  `0011_network_tables`).
- **M6.2.0** generalized the audit-log scope (revision
  `0012_audit_log_scope_gen`) — the head every later M6 slice
  has held.
- **No later M6 slice added a migration.** M6.2, M6.3, M6.4,
  M6.5, M6.6, M6.7, M6.8, M6.9, and M6.10 are all migration-
  free.
- **`incidents.network_id` remains nullable and has no FK to
  `supply_networks.id`.** Per
  [M6_1_NETWORK_TABLES_FIELD_MAPPING.md](M6_1_NETWORK_TABLES_FIELD_MAPPING.md)
  §4 the FK is intentionally deferred — backfilling the seeded
  M1-M5 incidents is its own slice. M6 deliberately does not
  do that.
- **Newly generated incidents (M6.6 / M6.7) may set
  `network_id`.** The M6.6 service wires the path's
  `network_id` onto the new `incidents` row.
- **Seeded M1-M5 incidents remain unlinked.** They continue to
  carry `network_id IS NULL`, which is why the M6.6 duplicate-
  guard scan (`incidents.list_for_network_and_statuses`) is
  naturally scoped to incidents M6.6 itself has generated.

Configurable-twin tables added by M6.1:

- `supply_networks`
- `suppliers`
- `warehouses`
- `carriers`
- `customer_zones`
- `inventory`
- `cost_policies`
- `sla_policies`

The eight tables share `network_id` foreign keys to
`supply_networks.id` (`ON DELETE CASCADE`) so a future "demo
reset" can drop one row and trim every dependent fixture in the
same statement.

The M2.10 / M3.8 / pre-M4 / M6.2.0 append-only triggers continue
to apply unchanged. The M6.7-generated audit row is rejected by
the trigger if an UPDATE is attempted (verified by the M6.7
gated live-DB test).

---

## 5. Seeded configurable-twin fixture

M6.3 deterministic seed counts (verified by
[M6_3_NETWORK_SEED_FIXTURES_CONTRACT.md](M6_3_NETWORK_SEED_FIXTURES_CONTRACT.md)
plus the seed-script tests):

| Table | Row count |
|---|---|
| `supply_networks` | **1** |
| `suppliers` | **2** |
| `warehouses` | **2** |
| `carriers` | **2** |
| `customer_zones` | **2** |
| `inventory` | **2** |
| `cost_policies` | **4** |
| `sla_policies` | **2** |

Key seeded ids:

- Network: **`net_demo_stockout`**.
- SKUs: **`SKU_DEMO_LOW`** (intentionally below reorder point)
  and **`SKU_DEMO_HEALTHY`** (not a candidate).
- Warehouses: **`wh_demo_east`** (where the low-stock row
  lives) and **`wh_demo_west`** (where the healthy row lives).

Properties:

- **`SKU_DEMO_LOW` is intentionally below reorder point.**
  `quantity_on_hand=5`, `reorder_point=20`, `safety_stock=10` —
  the M6.5 detector classifies the row as a `HIGH`-severity
  candidate (`quantity_on_hand <= safety_stock`).
- **`SKU_DEMO_HEALTHY` is not a candidate.** Its on-hand
  inventory is well above reorder point.
- **The seed remains idempotent.** Running the seed CLI a
  second time produces zero new rows; the row count stays
  exactly at the §5 totals.
- **The seed does not write any network-generated incident
  audit row.** Generation is M6.6 / M6.7 territory and runs at
  request time, not seed time.

---

## 6. Stockout candidate semantics

The M6.5 detector is pure (no DB write, no clock, no random,
no LLM). Its closed contract:

- **Candidate rule:** an `inventory` row is a candidate when
  `quantity_on_hand <= reorder_point`. Rows whose
  `reorder_point IS NULL` are not eligible (no operator-
  configured threshold to compare against).
- **`reorder_point` must be non-null** for the row to surface.
- **`shortage_units = max(reorder_point - quantity_on_hand, 0)`**
  (always `>= 0` for surfaced rows).
- **Severity hint:** `HIGH` when `safety_stock` is set and
  `quantity_on_hand <= safety_stock`; otherwise `MEDIUM`.
- **Reason code:** the closed Literal
  `INVENTORY_BELOW_REORDER_POINT` — the only reason code the
  detector emits in v0.1.
- **Deterministic candidate id:**
  `stockout_candidate_<network_id>_<warehouse_id>_<sku>` (no
  hashing — legible so reviewers can grep the audit timeline).

Seeded result for `net_demo_stockout`:

- **Exactly one candidate** is produced:
  `stockout_candidate_net_demo_stockout_wh_demo_east_SKU_DEMO_LOW`.
  `severity_hint=HIGH`, `reason_code=INVENTORY_BELOW_REORDER_POINT`,
  `quantity_on_hand=5`, `reorder_point=20`, `safety_stock=10`,
  `shortage_units=15`. `SKU_DEMO_HEALTHY` does not surface.

The detector returns an empty list for networks whose inventory
is all healthy — that empty list is the valid 200 response on
the M6.9 read route.

---

## 7. Stockout generation semantics

The M6.6 route-free service and the M6.7 operator-triggered
route share one closed write contract:

- **M6.6 service is route-free.** It exposes
  `generate_stockout_incident_from_candidate(session, *,
  network_id, candidate_id, actor_user, ...)` and writes
  exactly **one incident + one event + one incident-scoped
  audit row** in the supplied session. No commit / rollback —
  the route handler (or test fixture) owns the transaction.
- **M6.7 route:** `POST /ops/networks/{network_id}/stockout-incidents`.
  The thinnest possible HTTP adapter — resolves the demo user,
  calls the M6.6 service, serialises the result.

Closed write shape per successful 201:

- **Generated `incidents` row:**
  - `incident_type = "stockout"`
  - `status = "OPEN"`
  - `network_id = <path network_id>` (the one M6 difference vs.
    the seeded M1-M5 incidents, which carry `NULL`)
  - `severity = candidate.severity_hint` (`HIGH` for the seeded
    `SKU_DEMO_LOW`)
  - `title = "Stockout risk for {sku} at {warehouse_id}"`
- **Generated `events` row:**
  - `event_type = "stockout_candidate.detected"`
  - `source_type = "MOCK_CONNECTOR"` (existing ADR-004 enum
    value)
  - `payload_json` includes every M6.5 candidate field plus
    `detector_version = "m6.5"`. No oracle-truth / L1 / LLM
    keys.
- **Generated `audit_logs` row (incident-scoped):**
  - `event_name = "incident.generated_from_stockout_candidate"`
    (closed Literal)
  - `entity_type = "INCIDENT"` (uppercase per M6.2.0)
  - `entity_id = <new incident id>`
  - `incident_id = <new incident id>`
  - `actor_type = "USER"`, `actor_id = resolved demo user id`
  - `before_json = null`, `after_json` carries
    `{incident_id, network_id, candidate_id, event_id,
    incident_type, status, severity}`.

Duplicate-active guard:

- **Blocks** when the candidate already has an active incident
  on the same network in `OPEN`, `WAITING_HUMAN`, or
  `ACTION_SUBMITTED`. Surfaces as a 409 with closed reason
  `STOCKOUT_CANDIDATE_ALREADY_HAS_ACTIVE_INCIDENT`.
- **Allows** re-generation when the prior incident is
  `RESOLVED` or `CLOSED`. The operator can re-generate from
  the same candidate after closing the previous incident.
- **Service-layer only** — no DB UNIQUE constraint added by
  M6.

---

## 8. Generated incident lifecycle

M6.8 verifies that a generated incident is operationally
indistinguishable from the seeded M1-M5 walkthrough incident at
the operator level. The lifecycle drives, in order, through:

1. `POST /ops/networks/{network_id}/stockout-incidents` (M6.7) —
   201 with the new incident id, status `OPEN`, severity `HIGH`.
2. `POST /ops/incidents/{id}/run-recommendation` (M3.6b) —
   carries `recommendation` + `policy_decision`;
   `audit_event_name = "recommendation.run"`.
3. **If** the policy gate returns `HUMAN_REQUIRED`:
   `POST /ops/incidents/{id}/human-decision` (M2.7) — signs an
   `APPROVE` decision against the recommended action;
   `audit_event_name = "incident.human_decision.signed"`.
4. `POST /ops/incidents/{id}/execute-action` (M5.4.2) —
   carries `action_attempt` (status ∈ {`EXECUTED`, `FAILED`});
   `audit_event_name = "action.execution.attempted"`.
5. `POST /ops/incidents/{id}/record-outcome` (M5.5.2) —
   carries `observed_outcome`;
   `audit_event_name = "outcome.observed.recorded"`.
6. `POST /ops/incidents/{id}/status-transition →
   target_status="RESOLVED"` (M2.6 + M5.6 guard) — the
   incident is now `RESOLVED`;
   `audit_event_name = "incident.status.transitioned"`.
7. `GET /ops/incidents/{id}/audit` (M2.8) — returns the
   timeline ordered `created_at ASC, id ASC`.

Required audit subsequence after a full successful run:

- `incident.generated_from_stockout_candidate` (M6.7)
- `recommendation.run` (M3.6b)
- `incident.human_decision.signed` — **only on the
  `HUMAN_REQUIRED` path** (M2.7)
- `action.execution.attempted` (M5.4.2)
- `outcome.observed.recorded` (M5.5.2)
- `incident.status.transitioned` (M2.6 + M5.6 guard)

The M6.8 file (`test_generated_stockout_lifecycle_m6.py`)
also verifies that no oracle-truth / L1 / LLM key surfaces in
any captured response body, that the M6.7 duplicate-active
guard remains intact while the first generated incident is
still active, and that the `/ops` route surface does not drift.

---

## 9. Operator Console integration

`frontend_ops/` (the write-enabled Operator Console — distinct
from the read-only B5 `frontend/` Evidence Console) gained one
new component in M6.10:

- **`frontend_ops/src/components/StockoutCandidatePanel.tsx`**
  — mounted on the Operator Console landing page
  ([`frontend_ops/src/app/page.tsx`](../../frontend_ops/src/app/page.tsx))
  beneath the existing `<IncidentQueue />`.
- **The Incident Queue remains the primary entry point.** The
  panel is a secondary surface; the queue still owns the
  triage flow.

Panel reads:

- `GET /ops/networks/net_demo_stockout/stockout-candidates`
  via the new `fetchStockoutCandidates` helper in
  `frontend_ops/src/lib/opsApi.ts`. No demo identity header
  attached (read-route convention).

Panel writes:

- `POST /ops/networks/net_demo_stockout/stockout-incidents`
  via the new `generateStockoutIncident` helper. Demo identity
  attached at request time via the existing
  `getCurrentDemoUserEmail()` seam (ADR-005).

Panel display behavior (verified by the 13 vitest cases in
[`frontend_ops/src/__tests__/StockoutCandidatePanel.test.tsx`](../../frontend_ops/src/__tests__/StockoutCandidatePanel.test.tsx)):

- For each candidate, displays SKU, warehouse_id,
  quantity_on_hand, reorder_point, safety_stock,
  shortage_units, severity_hint, reason_code, plus a
  "Generate Incident" button.
- On a successful 201: renders the new incident id, status,
  severity, the closed `audit_event_name`, and a Next.js
  `<Link href="/incidents/{incidentId}">` so the operator
  continues the supervised lifecycle in the existing Incident
  Detail workspace.
- On 409 `STOCKOUT_CANDIDATE_ALREADY_HAS_ACTIVE_INCIDENT`:
  renders the operator-readable duplicate copy verbatim ("An
  active incident already exists for this candidate. Resolve
  or close the existing incident before generating a new
  one."). The closed reason code itself is **not** surfaced.

Panel does **not**:

- Auto-run recommendation.
- Execute any action.
- Record any observed outcome.
- Resolve the generated incident.
- Insert any local fake audit row, recommendation,
  action attempt, or observed outcome.
- Render any `oracle_truth_id` / `case_id` /
  `evaluation_id` / `llm_response` / `chain_of_thought` /
  `prompt` field.
- Use a chatbot-first / prompt-first UI. There is no
  `<textarea>` and no "Ask AI" primary action in the panel.

---

## 10. Test evidence

Captured at the time the M6 slices closed. Where exact timing
was not visible at audit time, only the pass / fail count is
recorded. Live-DB results are pinned to the latest reported
evidence; M6.10 was not re-asserted against the live DB
because it changed zero backend behavior.

### Backend

| Check | Result |
|---|---|
| Full ops suite at M6.9 close | **2126 passed, 2 skipped** (the 2 skipped are the gated live-DB suites that need `OPS_RUN_LIVE_DB_TESTS=1`) |
| M6.8 generated lifecycle (`test_generated_stockout_lifecycle_m6.py`) | **7 passed** |
| M6.7 route tests (`test_stockout_generation_route_m6.py`) | **30 passed** |
| M6.6 generation service tests (`test_stockout_incident_generation_m6.py`) | **26 passed** |
| M6.5 detector tests (`test_stockout_candidate_detector_m6.py`) | **52 passed** |
| M6.4 child read tests (`test_network_child_read_api_m6.py`) | **43 passed** |
| M6.3 seed tests | **31 passed** |
| B5 GET-only invariant (`backend/tests/test_route_scan_get_only.py`) | **2 passed** |
| `docker compose config` | **valid** |

### Frontend

| Check | Result |
|---|---|
| M6.10 vitest suite (full `frontend_ops/`) | **20 files, 196 tests passed** |
| `npm run typecheck` (strict TS) | clean |

### Live DB

| Check | Result |
|---|---|
| M6.7 live infra + demo flow combined (`OPS_RUN_LIVE_DB_TESTS=1 backend_ops/tests/test_live_db_infra.py + test_live_demo_flow_m6.py`) | **40 passed** |
| Earlier M6.3 / M6.5 / M6.6 live assertions | covered by the live-infra evolution; the M6.7 combined run subsumes them |
| M6.10 live-DB | not run — M6.10 changed zero backend behavior |

The two skipped tests in the default backend_ops run are the
gated live-DB suites; both require `OPS_RUN_LIVE_DB_TESTS=1`
plus `OPS_DATABASE_URL`. The
[M6.1 demo readiness runbook](M6_1_DEMO_READINESS_RUNBOOK.md)
documents how to opt in.

---

## 11. Boundary result

After M6.10 every product boundary set in earlier closeouts
still holds:

- **B5 `backend/` remains GET-only.** Verified by
  `backend/tests/test_route_scan_get_only.py` (2 passed).
- **`frontend/` remains the B5 Evidence Console.** Read-only,
  no M6 change.
- **The product Operator UI lives in `frontend_ops/`.** All M6
  frontend work landed there (M6.10's `StockoutCandidatePanel`
  + schema + API client extensions).
- **`bundles/` and `tools/bundler/` were not modified for M6.**
  Bundles remain evidence packages; no bundle write was added
  in any M6 slice.
- **L1 research-core isolation remains intact.** No model,
  schema, service, route, repository, test, or component in
  any M6 slice imports from or references:
  - `data/cases/`
  - `evaluation.py`
  - `src/evaluation.py`
  - `action_code_mapper.py`
  - `src/action_code_mapper.py`.
- **No real LLM SDK** (`openai`, `anthropic`, `cohere`,
  `mistralai`) was introduced.
- **No production auth.** Demo identity continues to ride on
  the seeded `X-Demo-User-Email` header (ADR-005).
- **No carrier-delay support.** Carrier-delay incidents remain
  deferred per ADR-007.
- **No evidence-export route, no bundle write.** M7 territory.
- **No CSV / JSON / mock-webhook ingestion** was introduced.
  The `source_type="MOCK_CONNECTOR"` value on M6.7-generated
  events reuses the existing ADR-004 enum; no new ingestion
  path was added.
- **No recommendation runtime change.** The M3.4 stockout
  rules kernel and the M3.5 policy gate are untouched. A
  generated incident enters the operations store at
  `status="OPEN"`; the operator runs M3.6b explicitly through
  the existing M5 supervised loop.
- **No chatbot-first UI** was introduced. The Operator Console
  remains queue-first; M6.10 added a panel, not a chat
  surface.
- **No automatic promotion of `ObservedOutcome` to
  `OracleTruth`** (RFC §15.3 #3). The two records are
  permanently separate; nothing in M6 writes to `data/cases/`.

---

## 12. Explicit non-scope / deferred work

The following are real follow-up work, deliberately **not**
attempted in M6. Each is recorded so a future slice can pick it
up without re-deriving context:

- **CSV import.** Original Roadmap M6.3-direction. Out of
  scope for the demo backbone integration.
- **JSON import.** Original Roadmap M6.4-direction.
- **Mock-webhook ingestion.** Original Roadmap M6.5-direction.
  The `source_type="MOCK_CONNECTOR"` enum value is in place
  but no HTTP webhook receives it.
- **Full network configuration UI.** No supplier / warehouse /
  carrier / inventory / cost-policy / SLA-policy CRUD UI in
  `frontend_ops/`. M6.10's panel is candidate-list-and-
  generate, nothing more.
- **Child-resource create / update / delete APIs.** M6.4 added
  read-only routes only. No POST / PUT / PATCH / DELETE under
  `/ops/networks/{id}/<child>`.
- **Cost-policy / SLA-policy runtime semantics.** The M6.3
  fixtures expose values but no service or kernel consumes
  them yet.
- **Recommendation using network context.** The original
  Roadmap M6.7-direction — the M3.4 kernel still operates on
  incident payload only; it does not consult `cost_policies`
  or `sla_policies`.
- **Carrier-delay incident support.** Deferred per ADR-007.
- **Evidence export / bundle generation from the operations
  store.** M7 territory — the missing bridge between the
  operations Postgres store and the evidence-package bundle
  surface in `bundles/` / `tools/bundler/`.
- **Production authentication.** Demo identity stays on the
  seeded `X-Demo-User-Email` header.
- **Real LLM provider integration.** The M3.10a
  `llm_call_logs` placeholder remains unwired.
- **Network audit read views.** A dedicated
  `GET /ops/networks/{id}/audit` (or a generic entity-scoped
  audit read) does not exist; M2.8 still reads only
  incident-scoped rows.
- **`incidents.network_id` FK and back-fill.** Per
  [M6_1_NETWORK_TABLES_FIELD_MAPPING.md](M6_1_NETWORK_TABLES_FIELD_MAPPING.md)
  §4 the FK is intentionally deferred.
- **Browser end-to-end test against a live backend** (if one
  is still absent). M6.8 covers the in-memory lifecycle;
  M6.10 covers the panel via vitest with mocked API; a real
  Playwright / Cypress walk against a live backend is
  separately deferred.

---

## 13. Recommended next direction

Two narrow next steps, in priority order:

**Preferred — `M7 — Evidence Export / Bundle Bridge`** (only if
the project wants to reconnect the operations store to evidence
packages now). Strategically important because:

- Postgres is the operations store; bundles are the evidence
  package; the product demo eventually needs to export an
  incident's evidence package as a bundle.
- The closed `audit_logs` timeline already contains every row
  a bundle would need; the bridge is the missing seam.
- Productization-boundary §2.8 already pins the audit log as
  append-only and §6 already classifies the bundle write as
  M7's concern, so the contract surface is well-scoped.

Risks: M7 is a non-trivial new surface (write to `bundles/` or
a new `bundle_exports` table; ADR for who owns the bundle
write — operator or system). It needs a proper RFC-level slice
plan, not just an integration smoke.

**Alternative — `M6.12 — Operator Console Generated Incident
Flow Smoke`** (lower risk, testing-only, validates UI
continuity). Scope:

- Drive the M6.10 panel through `userEvent`: load candidates
  → click "Generate Incident" → confirm the rendered
  `<Link>` → simulate navigation to `/incidents/{id}` →
  confirm the existing M5 panels mount on the detail page.
- No new product feature; one new vitest file, possibly one
  small `IncidentDetail` mock extension.

Trade-off:

- **M7** moves the product forward by closing the
  operations-store ↔ evidence-bundle gap. Higher value,
  higher cost, requires its own contract.
- **M6.12** validates UI continuity from candidate panel to
  incident detail with very little risk. Lower value, much
  lower cost, locks the M6.10 → M5-workspace handoff before
  M7 work begins.

A reasonable sequencing is **M6.12 first, then M7**: M6.12 is
small and proves the M6 frontend story end-to-end without
introducing new surface; M7 is then the next product-level
investment.

---

## 14. Final status

- **M6 product backbone integration complete.**
- **Stockout configurable-twin-to-incident path complete at
  the demo level.** Backend route surface at exactly 21
  entries; configurable-twin tables seeded; M6.5 detector +
  M6.6 service + M6.7 route + M6.9 read route + M6.10
  Operator Console panel all green.
- **Supervised lifecycle remains intact.** The M3 / M5
  recommendation → human-decision → execute-action →
  record-outcome → resolve chain still works for both the
  seeded M1-M5 walkthrough incident and the M6.7-generated
  incidents.
- **Ready for `M7 — Evidence Export / Bundle Bridge` or one
  final `M6.12` Operator Console continuity smoke** as scoped
  in §13 above.

---

*End of M6 Product Backbone Integration Audit. The configurable
twin can now produce real operational incidents through HTTP
and through the Operator Console; the next product-level
investment is the evidence-export bridge that lets those
incidents leave the operations store as bundles.*
