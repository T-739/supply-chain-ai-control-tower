# M6.7 Stockout Incident Generation API Route — Contract

**Slice:** M6.7 — Stockout Incident Generation API Route.
**Status:** One operator-triggered POST route only.
**Date:** 2026-05-04.
**Source of truth:**
- [M6_5_STOCKOUT_CANDIDATE_DETECTOR_CONTRACT.md](M6_5_STOCKOUT_CANDIDATE_DETECTOR_CONTRACT.md)
  — the detector this route's service consumes.
- [M6_6_STOCKOUT_INCIDENT_GENERATION_SERVICE_CONTRACT.md](M6_6_STOCKOUT_INCIDENT_GENERATION_SERVICE_CONTRACT.md)
  — the route-free service this route wraps.
- [M6_2_0_AUDIT_LOG_SCOPE_GENERALIZATION_CONTRACT.md](M6_2_0_AUDIT_LOG_SCOPE_GENERALIZATION_CONTRACT.md)
  — the generalised audit table the audit row uses.
- [M6_2_NETWORK_CRUD_API_CONTRACT.md](M6_2_NETWORK_CRUD_API_CONTRACT.md)
  — the matching top-level supply-network surface.
- [PRODUCTIZATION_BOUNDARY.md](PRODUCTIZATION_BOUNDARY.md) — B5
  GET-only, `/ops` POST-only writes, no L1 read, no real LLM.
- [ADR/ADR-004-event-append-strategy.md](ADR/ADR-004-event-append-strategy.md)
  — every product write also writes one audit row.
- [ADR/ADR-005-demo-identity-strategy.md](ADR/ADR-005-demo-identity-strategy.md)
  — demo identity is the seeded `X-Demo-User-Email` user.
- [ADR/ADR-007-demo-incident-strategy.md](ADR/ADR-007-demo-incident-strategy.md)
  — stockout-first; carrier delay deferred.

---

## 1. Scope

What this slice adds:

- One new HTTP route under the existing networks router:

  `POST /ops/networks/{network_id}/stockout-incidents`

- One Pydantic request shape
  (`GenerateStockoutIncidentRequest`) and one response shape
  (`GenerateStockoutIncidentResponse`) in
  `backend_ops/app/schemas/stockout_candidates.py`.
- A new test file
  `backend_ops/tests/test_stockout_generation_route_m6.py`
  (30 tests covering route surface, auth, success, candidate /
  network errors, validation, no-extra-writes, transaction
  boundary).
- Updates to every existing route-surface invariant test so the
  central pin in `test_product_invariants_m2.py` and the 22
  per-slice mirror tests now admit the 20-route shape.

After this slice the `/ops` route surface is **exactly 20
(path, method) entries** (the 19 M6.4 routes plus the 1 M6.7
generation route). Still no PUT, no PATCH, no DELETE.

The route is the thinnest possible adapter around the M6.6
service — it does not duplicate business logic, does not call
`commit` / `rollback`, and does not pre-validate the candidate
beyond the closed schema rejecting stray fields.

## 2. Route

### 2.1 `POST /ops/networks/{network_id}/stockout-incidents`

Generate one stockout incident from one M6.5 candidate.

**Request**

```
POST /ops/networks/{network_id}/stockout-incidents
Headers:
    X-Demo-User-Email: <seeded operator email>
    Content-Type: application/json

Body (GenerateStockoutIncidentRequest, extra="forbid"):
{
    "candidate_id": "stockout_candidate_<network>_<warehouse>_<sku>"
}
```

Closed-input rules:

- `candidate_id` non-empty (1..255 chars).
- `extra="forbid"` rejects every other key with 422 — including
  `incident_id`, `event_id`, `audit_log_id`, `organization_id`,
  `network_id` (the path parameter is the source of truth), and
  any L1 / LLM key (`oracle_truth_id`, `case_id`,
  `evaluation_id`, `llm_response`, `chain_of_thought`,
  `prompt`).

**Response (201 Created)**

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

**Errors**

| Status | Source | Cases |
|---|---|---|
| 401 | `resolve_demo_user` | Missing / unknown / inactive `X-Demo-User-Email`. |
| 404 | `NotFoundError` handler | Unknown `network_id`. |
| 409 | `ConflictError` handler | Unknown `candidate_id` → `STOCKOUT_CANDIDATE_NOT_FOUND`. Active duplicate → `STOCKOUT_CANDIDATE_ALREADY_HAS_ACTIVE_INCIDENT`. |
| 422 | Pydantic | Blank `candidate_id`, missing field, stray field. |
| 201 | success | One `incidents` row + one `events` row + one incident-scoped `audit_logs` row. |

## 3. Auth

- **Missing `X-Demo-User-Email`** → 401 from
  `resolve_demo_user`.
- **Unknown email** → 401.
- **Inactive seeded user** → 401.
- **Valid demo user** → audit row's `actor_id` is the resolved
  user id, `actor_type` is `"USER"`, `incident.organization_id`
  is the resolved user's `organization_id`.

The route uses the same `Depends(resolve_demo_user)` dependency
as M2.7 / M3.6b / M5.4.2 / M5.5.2 / M6.2 — no new identity
machinery is introduced.

## 4. Success behaviour

A successful call performs **exactly three** writes (delegated
to the M6.6 service):

| Row | Closed values |
|---|---|
| `Incident` | `incident_type="stockout"`, `status="OPEN"`, `severity=candidate.severity_hint` (`HIGH` for the seeded `SKU_DEMO_LOW`), `organization_id=actor_user.organization_id`, `network_id=path network_id`, `title="Stockout risk for {sku} at {warehouse_id}"`. |
| `Event` | `event_type="stockout_candidate.detected"`, `source_type="MOCK_CONNECTOR"`, `payload_json` carries every M6.5 candidate field plus `detector_version="m6.5"`. No oracle / case / evaluation / LLM / prompt / chain-of-thought keys. |
| `AuditLog` | Incident-scoped: `event_name="incident.generated_from_stockout_candidate"`, `incident_id=<new>`, `entity_type="INCIDENT"`, `entity_id=<new>`, `actor_type="USER"`, `actor_id=actor_user.id`, `after_json` carries `{incident_id, network_id, candidate_id, event_id, incident_type, status, severity}`. |

The route writes **nothing else**: no `recommendations`, no
`policy_decisions`, no `human_decisions`, no `action_attempts`,
no `observed_outcomes`, no `supply_networks` / `suppliers` /
`warehouses` / `carriers` / `customer_zones` / `inventory` /
`cost_policies` / `sla_policies` row, no second audit row, no
bundle.

The session is committed once on success via the existing FastAPI
`get_db_session` dependency — the route never calls `commit` /
`rollback` directly.

## 5. Duplicate behaviour

Active incident statuses block a duplicate generation per the
M6.6 contract:

- `OPEN`
- `WAITING_HUMAN`
- `ACTION_SUBMITTED`

A second POST with the same `(network_id, candidate_id)` while
the first incident is in any of these statuses returns **409**
with closed reason
`STOCKOUT_CANDIDATE_ALREADY_HAS_ACTIVE_INCIDENT` and writes
nothing. `RESOLVED` and `CLOSED` priors do not block.

## 6. Route surface after this slice

**Exactly 20 (path, method) entries.**

Existing M6.4 routes (19):

| Method | Path |
|---|---|
| GET | `/ops/health` |
| POST | `/ops/incidents` |
| GET | `/ops/incidents` |
| GET | `/ops/incidents/{incident_id}` |
| POST | `/ops/incidents/{incident_id}/events` |
| POST | `/ops/incidents/{incident_id}/status-transition` |
| POST | `/ops/incidents/{incident_id}/human-decision` |
| GET | `/ops/incidents/{incident_id}/audit` |
| POST | `/ops/incidents/{incident_id}/run-recommendation` |
| POST | `/ops/incidents/{incident_id}/execute-action` |
| POST | `/ops/incidents/{incident_id}/record-outcome` |
| POST | `/ops/networks` |
| GET | `/ops/networks` |
| GET | `/ops/networks/{network_id}` |
| GET | `/ops/networks/{network_id}/warehouses` |
| GET | `/ops/networks/{network_id}/inventory` |
| GET | `/ops/networks/{network_id}/suppliers` |
| GET | `/ops/networks/{network_id}/carriers` |
| GET | `/ops/networks/{network_id}/customer-zones` |

New M6.7 route (1):

| Method | Path |
|---|---|
| POST | `/ops/networks/{network_id}/stockout-incidents` |

**No PUT.** Anywhere on `/ops`.
**No PATCH.** Anywhere on `/ops`.
**No DELETE.** Anywhere on `/ops`.
**No `GET /ops/networks/{network_id}/stockout-candidates`** — a
read route for the M6.5 detector remains deferred until its
shape is needed by a concrete consumer.

## 7. Explicit non-scope

This slice deliberately does NOT add:

- **No second route.** Only the generation POST.
- **No GET stockout-candidates route.** The M6.5 detector remains
  callable only from inside `backend_ops/app/services/`.
- **No child-resource write APIs.** No POST / PUT / PATCH /
  DELETE on `/ops/networks/{network_id}/<child>`.
- **No frontend UI.** The M5 Operator Console is unchanged.
- **No recommendation runtime change.** The M3.4 stockout rules
  kernel and the M3.5 policy gate are untouched.
- **No action execution.** The new incident does not auto-run
  `POST /ops/incidents/{id}/run-recommendation` or
  `POST /ops/incidents/{id}/execute-action`. The operator runs
  M3.6b / M5.4.2 explicitly through the M5 supervised loop.
- **No observed-outcome write.** M5.5 territory.
- **No evidence-export route, no bundle write.** M7 territory.
- **No real LLM SDK import.**
- **No production auth.** Demo identity continues via the seeded
  `X-Demo-User-Email` user (ADR-005).
- **No carrier-delay support.** Deferred per ADR-007.
- **No CSV / JSON / mock webhook ingestion.** The route is
  operator-triggered HTTP only.
- **No `incidents.network_id` FK.** The new incidents
  legitimately set the existing nullable column; the seeded
  M1-M5 incidents continue to leave it `NULL`.
- **No L1 research-core read or write.** No reference to
  `data/cases/`, `evaluation.py`, `src/evaluation.py`,
  `action_code_mapper.py`, or `src/action_code_mapper.py`.
- **No new migration.** Alembic head remains
  `0012_audit_log_scope_gen` (M6.2.0).
- **No seed change.** The M6.3 fixtures are unchanged.

## 8. Tests

| Test file | What it locks |
|---|---|
| `test_stockout_generation_route_m6.py` (new) | (A) Exact 20-route `/ops` surface; the M6.7 route exists once and is POST-only; no `/stockout-candidates` / `/from-candidate` / `/generate` fragments; no PUT / PATCH / DELETE under `/ops`. (B) Missing / unknown / inactive `X-Demo-User-Email` → 401. (C) Successful 201 returns the full closed `GenerateStockoutIncidentResponse` shape; the FakeSession sees exactly one Incident, one Event, one AuditLog; event payload mirrors the M6.5 candidate plus `detector_version="m6.5"` and rejects oracle/LLM/prompt/chain-of-thought keys; audit row uses `entity_type="INCIDENT"`, `entity_id=<new>`, `event_name="incident.generated_from_stockout_candidate"`, actor=`("USER", actor_user.id)`, `after_json={incident_id, network_id, candidate_id, event_id, incident_type, status, severity}`. (D) Unknown network → 404; unknown candidate → 409 with `STOCKOUT_CANDIDATE_NOT_FOUND`; healthy-SKU candidate id → 409; duplicate active → 409 with `STOCKOUT_CANDIDATE_ALREADY_HAS_ACTIVE_INCIDENT` and no row-count drift. (E) Blank / missing / stray-field bodies → 422 (parametrised over 11 forbidden keys). (F) No extra writes (no `Recommendation` / `PolicyDecision` / `HumanDecision` / `ActionAttempt` / `ObservedOutcome` / network-child rows); exactly one audit row; commit count is 1, rollback count is 0, session is closed. |
| Existing route-surface mirrors (~22 files) | Each per-slice route-surface pin is extended with the M6.7 entry; the central `EXPECTED_ROUTE_SURFACE` in `test_product_invariants_m2.py` admits it; `test_record_outcome_api_m5.py`'s historical "exactly 19" count is updated to 20; the M6.4 historical "no POST under `/ops/networks/{network_id}/...`" pin evolved to "the only POST is the M6.7 generation route". |
| `test_stockout_incident_generation_m6.py` (M6.6) | The M6.6 historical "M6.6 must remain route-free" test now reads "the only allowed `/stockout-incidents` path is the M6.7 generation route" — M6.6 itself remains route-free at the **service module** level (no `APIRouter` / decorator / `FastAPI(` / `include_router` in `services/stockout_generation.py`). |
| `test_health.py`, `test_seed_script_boundary.py` | The POST-surface set is extended with the M6.7 entry. |

## 9. Live-DB optional

If `OPS_RUN_LIVE_DB_TESTS=1` and `OPS_DATABASE_URL` are set, an
optional live test runs the route through `TestClient` against
real Postgres after the M6.3 seed and asserts:

- the seeded ops_manager demo user can drive a successful
  generation;
- exactly one `incidents`, one `events`, one `audit_logs` row
  land;
- a second call against the same active candidate returns 409
  with the closed reason code;
- the M2.10 audit append-only trigger still rejects UPDATE on
  the new audit row.

The test rebuilds the DB through the existing `freshly_seeded_db`
fixture, so it does not pollute the M5 supervised demo flow that
runs in `test_live_demo_flow_m6.py`.

## 10. Boundary result

After M6.7 every product boundary set in earlier closeouts still
holds:

- B5 `backend/` GET-only — green.
- `frontend/`, `frontend_ops/`, `bundles/`, `tools/bundler/` —
  untouched.
- L1 research-core isolation — untouched.
- No Path B / C runtime import.
- No real LLM SDK import.
- No production auth.
- No carrier-delay support.
- No evidence-export route.
- No CSV / JSON / mock-webhook ingestion.
- No twin-context recommendation update (still M6.7's *next*
  slice, not this one — the route shipped here is generation,
  not recommendation context).
- No frontend UI.
- `/ops` route surface is exactly **20 entries**.
- No PUT / PATCH / DELETE.
- No new migration; Alembic head remains
  `0012_audit_log_scope_gen`.
- No seed change.
- M5 supervised stockout demo continues to drive end-to-end.

---

*End of M6.7 Stockout Incident Generation API Route contract.
The configurable twin can now produce real incidents through HTTP;
the next milestone surface decisions (operator UI, scheduled
generation, GET stockout-candidates read route) remain their own
deliberately-narrow slices.*
