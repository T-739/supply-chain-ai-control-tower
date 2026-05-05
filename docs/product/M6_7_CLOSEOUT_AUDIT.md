# M6.7 Closeout Audit — Stockout Incident Generation API Route

**Status:** Complete.
**Slice:** M6.7 — Stockout Incident Generation API Route (one
operator-triggered POST route only; the thinnest possible HTTP
adapter over the M6.6 route-free generation service).
**Scope shape:** First HTTP bridge from configurable-twin stockout
candidates into the operations incident store.
**Date:** 2026-05-04.
**Companion documents:**
[PRODUCTIZATION_BOUNDARY.md](PRODUCTIZATION_BOUNDARY.md),
[PRODUCT_ACCEPTANCE_MATRIX.md](PRODUCT_ACCEPTANCE_MATRIX.md),
[M5_CLOSEOUT_AUDIT.md](M5_CLOSEOUT_AUDIT.md),
[M6_2_0_AUDIT_LOG_SCOPE_GENERALIZATION_CONTRACT.md](M6_2_0_AUDIT_LOG_SCOPE_GENERALIZATION_CONTRACT.md),
[M6_2_NETWORK_CRUD_API_CONTRACT.md](M6_2_NETWORK_CRUD_API_CONTRACT.md),
[M6_3_NETWORK_SEED_FIXTURES_CONTRACT.md](M6_3_NETWORK_SEED_FIXTURES_CONTRACT.md),
[M6_4_CHILD_RESOURCE_READ_API_CONTRACT.md](M6_4_CHILD_RESOURCE_READ_API_CONTRACT.md),
[M6_5_STOCKOUT_CANDIDATE_DETECTOR_CONTRACT.md](M6_5_STOCKOUT_CANDIDATE_DETECTOR_CONTRACT.md),
[M6_6_STOCKOUT_INCIDENT_GENERATION_SERVICE_CONTRACT.md](M6_6_STOCKOUT_INCIDENT_GENERATION_SERVICE_CONTRACT.md),
[M6_7_STOCKOUT_INCIDENT_GENERATION_ROUTE_CONTRACT.md](M6_7_STOCKOUT_INCIDENT_GENERATION_ROUTE_CONTRACT.md),
[ADR/ADR-004-event-append-strategy.md](ADR/ADR-004-event-append-strategy.md),
[ADR/ADR-005-demo-identity-strategy.md](ADR/ADR-005-demo-identity-strategy.md),
[ADR/ADR-007-demo-incident-strategy.md](ADR/ADR-007-demo-incident-strategy.md).

---

## 1. Executive verdict

- **M6.7 Stockout Incident Generation API Route is complete.**
- It exposes exactly **one** operator-triggered route:
  `POST /ops/networks/{network_id}/stockout-incidents`.
- It is the **first HTTP bridge** from configurable-twin stockout
  candidates (M6.5 detector + M6.6 generation service) into the
  operations incident store (`incidents`, `events`, `audit_logs`).
- **It does not make the configurable twin
  recommendation-context-aware yet.** The M3.4 stockout rules
  kernel and the M3.5 policy gate are unchanged; cost / SLA
  policies remain consulted by neither the recommendation nor
  the route.
- **It does not add frontend UI.** The Operator Console
  (`frontend_ops/`) is unchanged.
- **It does not execute actions or record outcomes.** A generated
  incident enters the operations store at `status="OPEN"`; an
  operator runs M3.6b → M5.4.2 → M5.5.2 → M2.6 explicitly through
  the existing M5 supervised loop.
- **Ready for the next M6 integration slice.** §11 below
  recommends a deliberately narrow lifecycle smoke as the
  next step.

---

## 2. Scope completed

What landed in this slice:

- `backend_ops/app/api/networks.py` — adds
  `POST /ops/networks/{network_id}/stockout-incidents`
  (`generate_stockout_incident`). The route is the thinnest
  possible HTTP adapter — it resolves the demo user, calls
  `generate_stockout_incident_from_candidate`, and serialises
  the result. No business logic in the route, no `commit` /
  `rollback`.
- `backend_ops/app/schemas/stockout_candidates.py` — adds
  `GenerateStockoutIncidentRequest` and
  `GenerateStockoutIncidentResponse` (Pydantic v2,
  `extra="forbid"`, closed Literal `audit_event_name`).
- `backend_ops/tests/test_stockout_generation_route_m6.py` — 30
  new tests covering route surface, auth, success,
  candidate / network errors, validation, no-extra-writes,
  transaction boundary.
- Route-surface invariant updates from 19 to **exactly 20**
  across the central pin in `test_product_invariants_m2.py` and
  ~22 per-slice mirror tests
  (`test_health.py`, `test_services.py`,
  `test_seed_script_boundary.py`,
  `test_run_recommendation_api_m3.py`,
  `test_recommendation_evidence_contract_m3.py`,
  `test_recommendation_repositories_m3.py`,
  `test_recommendation_service_m3.py`,
  `test_recommendation_models_m3.py`,
  `test_stockout_rules_kernel_m3.py`,
  `test_stockout_action_simulator_m5.py`,
  `test_action_outcomes_models_m5.py`,
  `test_execution_preconditions_m5.py`,
  `test_outcome_recording_service_m5.py`,
  `test_close_incident_lifecycle_m5.py`,
  `test_record_outcome_api_m5.py`,
  `test_policy_gate_kernel_m3.py`,
  `test_prompt_versions_model_m3.py`,
  `test_prompt_version_binding_m3.py`,
  `test_llm_call_logs_model_m3.py`,
  `test_noop_llm_provider_m3.py`,
  `test_operator_actor_attribution_m4_prep.py`,
  `test_networks_api_m6.py`,
  `test_network_child_read_api_m6.py`,
  `test_stockout_candidate_detector_m6.py`,
  `test_stockout_incident_generation_m6.py`).
- `backend_ops/tests/test_live_db_infra.py` — one new gated live
  test drives the M6.7 route through `TestClient` against real
  Postgres after the M6.3 seed, asserts one incident + one
  event + one incident-scoped audit row land, the M2.10 audit
  append-only trigger still rejects UPDATE on the new audit
  row, and the duplicate-active second call returns 409 with
  the closed reason and zero row-count drift.
- `docs/product/M6_7_STOCKOUT_INCIDENT_GENERATION_ROUTE_CONTRACT.md`
  — slice contract.

No new migration. No model change. No `frontend/` /
`frontend_ops/` change. No `bundles/` / `tools/bundler/` change.
No M5 supervised-loop service change. The Alembic head remains
`0012_audit_log_scope_gen` (M6.2.0).

---

## 3. Route added

Exactly one new route:

| Method | Path | Auth | Side effects |
|---|---|---|---|
| POST | `/ops/networks/{network_id}/stockout-incidents` | requires `X-Demo-User-Email` | one `incidents` row + one `events` row + one incident-scoped `audit_logs` row |

Properties:

- **Route surface expands from 19 to exactly 20 path-method
  entries.**
- **No PUT.** Anywhere on `/ops`.
- **No PATCH.** Anywhere on `/ops`.
- **No DELETE.** Anywhere on `/ops`.
- **The only `/stockout-incidents` route.** No
  `/ops/networks/{network_id}/stockout-incidents/{...}`,
  no `/ops/stockout-incidents`, no nested write.
- **No GET stockout-candidates route was added.** A read route
  for the M6.5 detector remains deferred.
- **No frontend route was added.** The Operator Console is
  unchanged.

The full 20-route surface after M6.7:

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
| 12 | POST | `/ops/networks` | M6.2 |
| 13 | GET | `/ops/networks` | M6.2 |
| 14 | GET | `/ops/networks/{network_id}` | M6.2 |
| 15 | GET | `/ops/networks/{network_id}/warehouses` | M6.4 |
| 16 | GET | `/ops/networks/{network_id}/inventory` | M6.4 |
| 17 | GET | `/ops/networks/{network_id}/suppliers` | M6.4 |
| 18 | GET | `/ops/networks/{network_id}/carriers` | M6.4 |
| 19 | GET | `/ops/networks/{network_id}/customer-zones` | M6.4 |
| 20 | POST | `/ops/networks/{network_id}/stockout-incidents` | **M6.7** |

---

## 4. Request / response shape

**Request** (`GenerateStockoutIncidentRequest`, `extra="forbid"`):

```jsonc
{
  "candidate_id": "stockout_candidate_<network>_<warehouse>_<sku>"
}
```

- `candidate_id` is the **only** accepted field; non-empty
  (1..255 chars).
- The path's `network_id` is the source of truth — clients
  cannot supply a `network_id` field in the body.
- Closed schema rejects every other key with 422:
  - `network_id`
  - `organization_id`
  - `incident_id`
  - `event_id`
  - `audit_log_id`
  - oracle-truth fields (`oracle_truth_id`, `case_id`,
    `evaluation_id`)
  - LLM fields (`llm_response`)
  - prompt / chain-of-thought fields (`prompt`,
    `chain_of_thought`)

**Response (201 Created)** (`GenerateStockoutIncidentResponse`,
`extra="forbid"`):

```jsonc
{
  "network_id":       "net_demo_stockout",
  "incident": {
    "id":              "inc_<hex>",
    "organization_id": "org_demo_control_tower",
    "network_id":      "net_demo_stockout",
    "title":           "Stockout risk for SKU_DEMO_LOW at wh_demo_east",
    "incident_type":   "stockout",
    "severity":        "HIGH",
    "status":          "OPEN",
    "created_at":      "2026-05-04T12:00:00Z",
    "updated_at":      "2026-05-04T12:00:00Z",
    "sla_deadline_at": null
  },
  "event_id":         "evt_<hex>",
  "candidate_id":     "stockout_candidate_net_demo_stockout_wh_demo_east_SKU_DEMO_LOW",
  "audit_log_id":     "aud_<hex>",
  "audit_event_name": "incident.generated_from_stockout_candidate"
}
```

`audit_event_name` is the closed Literal
`"incident.generated_from_stockout_candidate"` — a future
refactor that quietly renames the event fails at the schema
layer.

---

## 5. Auth and error behavior

- **`X-Demo-User-Email` is required.** The route declares
  `Depends(resolve_demo_user)` per ADR-005 / the existing M2.7 /
  M3.6b / M5.4.2 / M5.5.2 / M6.2 pattern.
- **Missing / unknown / inactive demo user → 401** from the
  existing dependency. No new identity machinery introduced.
- **Unknown `network_id` → 404.** The M6.6 service raises
  `NotFoundError` via `get_supply_network_or_raise`; the
  app-level handler maps to 404.
- **Unknown `candidate_id` → 409** with closed reason
  `STOCKOUT_CANDIDATE_NOT_FOUND`. The M6.6 service raises
  `ConflictError`; the app-level handler maps to 409.
- **Healthy SKU candidate id → 409** with the same closed reason.
  The M6.5 detector only emits candidates for low-stock rows;
  asking for a healthy SKU's deterministic candidate id surfaces
  `STOCKOUT_CANDIDATE_NOT_FOUND`, not a silent generation.
- **Duplicate active generation → 409** with closed reason
  `STOCKOUT_CANDIDATE_ALREADY_HAS_ACTIVE_INCIDENT` (see §7).
- **Validation errors (blank / missing / stray field) → 422**
  from Pydantic before the request reaches the service.

---

## 6. Write behavior

A successful 201 produces **exactly three** rows (delegated to
the M6.6 service):

**Incident**

- `incident_type = "stockout"`
- `status = "OPEN"`
- `severity = candidate.severity_hint` (`HIGH` for the seeded
  `SKU_DEMO_LOW`)
- `network_id = path network_id`
- `organization_id = resolved demo user's organization_id`
- `title = "Stockout risk for {sku} at {warehouse_id}"`
  (deterministic, operator-readable)
- timestamps via the existing server defaults

**Event**

- `event_type = "stockout_candidate.detected"`
- `source_type = "MOCK_CONNECTOR"` (existing ADR-004 enum value)
- `payload_json` carries every M6.5 candidate field
  (`candidate_id`, `network_id`, `warehouse_id`, `sku`,
  `quantity_on_hand`, `reorder_point`, `safety_stock`,
  `shortage_units`, `severity_hint`, `reason_code`) plus
  `detector_version = "m6.5"`
- payload contains **no** oracle / L1 / LLM / chain-of-thought /
  prompt keys (a route-test boundary scan rejects each)

**Audit (incident-scoped)**

- `event_name = "incident.generated_from_stockout_candidate"`
- `entity_type = "INCIDENT"`
- `entity_id = generated incident id`
- `incident_id = generated incident id`
- `actor_type = "USER"`
- `actor_id = resolved demo user id`
- `before_json = null`
- `after_json = {incident_id, network_id, candidate_id,
  event_id, incident_type, status, severity}`

The route writes **nothing else**:

- no `recommendations` row
- no `policy_decisions` row
- no `human_decisions` row
- no `action_attempts` row
- no `observed_outcomes` row
- no `supply_networks` / `suppliers` / `warehouses` /
  `carriers` / `customer_zones` / `inventory` / `cost_policies`
  / `sla_policies` row
- no second audit row
- no bundle write

The route never calls `commit` / `rollback` directly — the
FastAPI `get_db_session` dependency commits exactly once on
successful return. The M2.10 / M3.8 / pre-M4 / M6.2.0
append-only triggers continue to apply to the new audit row.

---

## 7. Duplicate guard

Active incident statuses block a duplicate generation per the
M6.6 contract:

- `OPEN`
- `WAITING_HUMAN`
- `ACTION_SUBMITTED`

Properties:

- **Scoped by `(network_id, candidate_id)`.** An active
  incident on a *different* network with the same candidate id
  does not block; an active incident on the same network with a
  *different* candidate id does not block.
- **`RESOLVED` and `CLOSED` priors do not block.** An operator
  can re-generate from the same candidate after the previous
  incident has been resolved through the M5 supervised loop.
- **Duplicate-active second call writes no new rows.** The 409
  response surfaces the closed reason
  `STOCKOUT_CANDIDATE_ALREADY_HAS_ACTIVE_INCIDENT`; row counts
  for `incidents`, `events`, and `audit_logs` are unchanged.
  The first incident remains in its prior status.

The duplicate guard is service-layer only. No DB UNIQUE
constraint is added in this slice; the route-level closed
reason code is the operator-facing contract.

---

## 8. Tests and verification evidence

Captured at the time the M6.7 implementation slice landed:

| Check | Result |
|---|---|
| `python3 -m pytest backend/tests/test_route_scan_get_only.py -q` | **2 passed** in 0.15s — B5 GET-only invariant green |
| `python3 -m pytest backend_ops/tests -q` | **2097 passed, 2 skipped** in 2.82s (the two skipped are the gated live-DB files; up from 2067 before M6.7 thanks to the 30 new route tests) |
| `python3 -m pytest backend_ops/tests/test_stockout_generation_route_m6.py -q` | **30 passed** in 0.57s |
| `docker compose config` | valid (no compose change in this slice) |
| Live DB combined: `OPS_RUN_LIVE_DB_TESTS=1 python3 -m pytest backend_ops/tests/test_live_db_infra.py backend_ops/tests/test_live_demo_flow_m6.py -q` | **40 passed** in 64.33s — alembic head still `0012_audit_log_scope_gen`; M6.3 seeded counts intact; the new M6.7 live test drives the route through `TestClient` against real Postgres and confirms one incident + event + audit row land, the M2.10 trigger still rejects UPDATE on the new audit row, and a duplicate-active second call returns 409 with the closed reason and zero row-count drift; the M5 supervised stockout demo continues to drive end-to-end |

The two skipped tests in the default backend_ops run are the
gated live-DB suites; both require `OPS_RUN_LIVE_DB_TESTS=1`
plus `OPS_DATABASE_URL`. The M6.0 readiness runbook documents
how to opt in.

The frontend test suite was **not re-run** for this slice. M6.7
did not touch `frontend_ops/`, and the M5 closeout already
captured the frontend baseline.

---

## 9. Boundary result

After M6.7 every product boundary set in earlier closeouts still
holds:

- **B5 `backend/` remains GET-only.** Verified by
  `backend/tests/test_route_scan_get_only.py` (2 passed).
- **`frontend/` remains the B5 Evidence Console.** Read-only,
  no M6.7 change.
- **`frontend_ops/` was not modified.** The Operator Console's
  M5 supervised-loop UI is unchanged. There is no Operator
  Console UI for M6.7 in this slice; that is M6.8+ territory.
- **`bundles/` and `tools/bundler/` were not modified.** Bundles
  remain evidence packages; no bundle write was added.
- **L1 research core remains isolated.** No model, schema,
  service, route, repository, or test in this slice imports
  from or references `data/cases/`, `evaluation.py`,
  `src/evaluation.py`, `action_code_mapper.py`, or
  `src/action_code_mapper.py`.
- **No Path B / C runtime import** was introduced into
  `backend_ops/app`.
- **No real LLM SDK** was introduced (`openai`, `anthropic`,
  `cohere`, `mistralai` remain absent).
- **No production auth.** Demo identity continues to ride on
  the seeded `X-Demo-User-Email` header (ADR-005); missing /
  unknown / inactive users get 401 from `resolve_demo_user`.
- **No evidence-export route, no bundle write.** M7 territory.
- **No carrier-delay support.** Carrier delay remains deferred
  per ADR-007.
- **No CSV / JSON / mock webhook** ingestion was introduced.
  The `source_type="MOCK_CONNECTOR"` value on generated events
  reuses the existing ADR-004 enum; no new ingestion path was
  added.
- **No recommendation runtime change.** The M3.4 stockout rules
  kernel and the M3.5 policy gate are untouched. A generated
  incident enters the operations store at `status="OPEN"`; the
  operator runs M3.6b explicitly through the existing M5
  supervised loop.
- **No frontend UI** was added.
- **No action / outcome lifecycle change** was introduced. M5.4
  / M5.5 services remain the only path to `action_attempts` /
  `observed_outcomes` rows.
- **No Alembic migration was added.** Alembic head remains
  `0012_audit_log_scope_gen` (M6.2.0).
- **The M2.10 / M3.8 / pre-M4 / M6.2.0 append-only triggers
  continue to apply unchanged.** The new audit row written by
  M6.7 is rejected by the trigger when an UPDATE is attempted
  (verified by the new live test).

---

## 10. Explicit non-scope / deferrals

The following are real follow-up work, deliberately **not**
attempted in M6.7. Each is recorded so a future slice can pick
it up without re-deriving context.

- **Stockout candidate list HTTP route** — `GET
  /ops/networks/{network_id}/stockout-candidates`. The M6.5
  detector remains callable only from inside
  `backend_ops/app/services/`.
- **Frontend operator-trigger UI.** The Operator Console
  (`frontend_ops/`) has no panel / button for the new route.
- **Run recommendation on a generated incident.** No automatic
  M3.6b call; the operator opens the new incident and runs
  recommendation through the existing M5 supervised loop.
- **Full generated-incident M5 lifecycle smoke** —
  generation → recommendation → human decision → execute action
  → record outcome → resolve, asserted end-to-end against the
  live DB. Recommended next slice (§11).
- **Recommendation using network context.** Original Roadmap
  M6.7-direction — the M3.4 kernel still operates on incident
  payload only; it does not consult `cost_policies` or
  `sla_policies`.
- **`incidents.network_id` FK.** Still deferred per
  [M6_1_NETWORK_TABLES_FIELD_MAPPING.md](M6_1_NETWORK_TABLES_FIELD_MAPPING.md)
  §4. Generated incidents legitimately set the existing
  nullable column; the seeded M1-M5 incidents continue to
  leave it `NULL`.
- **Network audit read view.** A dedicated
  `GET /ops/networks/{id}/audit` (or a generic entity-scoped
  audit read) is not part of M6.7.
- **CSV import** (original Roadmap M6.3-direction).
- **JSON import** (original Roadmap M6.4-direction).
- **Mock webhook** (original Roadmap M6.5-direction).
- **Carrier-delay incident support.** Deferred per ADR-007.
- **Evidence-export route, bundle write.** M7 territory.
- **Production authentication.** Demo identity stays on the
  seeded `X-Demo-User-Email` header.
- **Real LLM provider.** The M3.10a `llm_call_logs` placeholder
  remains unwired.
- **Cost-policy / SLA-policy runtime semantics.** The M6.3
  fixtures expose values but no service consumes them yet.

---

## 11. Recommended next slice

**`M6.8 — Generated Stockout Incident Lifecycle Smoke`**.

Scope (deliberately narrow — no new product feature if
possible; ideally a single new gated live test plus any
necessary fixture wiring):

- Use the M6.7 route to generate one stockout incident from the
  seeded `SKU_DEMO_LOW` candidate.
- Drive that incident through the existing M5 supervised loop:
  - `POST /ops/incidents/{id}/run-recommendation` (M3.6b);
  - `POST /ops/incidents/{id}/human-decision` if the policy
    route is `HUMAN_REQUIRED` (M2.7);
  - `POST /ops/incidents/{id}/execute-action` (M5.4.2);
  - `POST /ops/incidents/{id}/record-outcome` (M5.5.2);
  - `POST /ops/incidents/{id}/status-transition` to `RESOLVED`
    (M2.6 + M5.6 guard).
- Assert the audit timeline contains, in order:
  1. `incident.generated_from_stockout_candidate` (M6.7);
  2. `recommendation.run` (M3.6b);
  3. `incident.human_decision.signed` only on the
     `HUMAN_REQUIRED` path (M2.7);
  4. `action.execution.attempted` (M5.4.2);
  5. `outcome.observed.recorded` (M5.5.2);
  6. `incident.status.transitioned` (M2.6 + M5.6 guard).
- No frontend yet.
- No recommendation network-context change yet (the M3.4 kernel
  continues to operate on the synthetic event payload).
- No carrier-delay support.

Why narrow: the M6.0 demo-readiness gate already covers the
walkthrough incident; M6.8 proves the *generated* incident is
indistinguishable from the seeded walkthrough at the operator
level. That validation is the smallest defensible step before
deciding whether the next slice should ship operator UI, a GET
candidates route, or recommendation-context wiring.

---

## 12. Final status

- **M6.7 complete.**
- **The configurable-twin candidate-to-incident HTTP bridge is
  complete.**
- **`/ops` route surface is now exactly 20 path-method
  entries.** M6.7 adds exactly one new route
  (`POST /ops/networks/{network_id}/stockout-incidents`); the
  existing 19 entries include both GET and POST routes
  inherited from M1 / M2.x / M3.6b / M5.4.2 / M5.5.2 / M6.2 /
  M6.4 (see the full table in §3). No PUT, PATCH, or DELETE
  exists anywhere under `/ops`.
- **Ready for M6.8 — Generated Stockout Incident Lifecycle
  Smoke** as scoped in §11 above.

---

*End of M6.7 Closeout Audit. The configurable twin can now
produce real operational incidents through HTTP; the next step
is to prove those incidents flow through the supervised loop the
same way the seeded ones do.*
