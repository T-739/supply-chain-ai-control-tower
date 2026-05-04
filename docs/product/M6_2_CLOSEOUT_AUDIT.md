# M6.2 Closeout Audit — Network CRUD API Foundation

**Status:** Complete.
**Slice:** M6.2 — Network CRUD API Foundation (top-level
`supply_networks` only).
**Scope shape:** First configurable-twin write/read API surface.
**Date:** 2026-05-04.
**Companion documents:**
[PRODUCTIZATION_ROADMAP_v1_1.md](../PRODUCTIZATION_ROADMAP_v1_1.md),
[PRODUCTIZATION_ROADMAP_ADDENDUM_M6_0.md](PRODUCTIZATION_ROADMAP_ADDENDUM_M6_0.md),
[PRODUCT_ACCEPTANCE_MATRIX.md](PRODUCT_ACCEPTANCE_MATRIX.md),
[PRODUCTIZATION_BOUNDARY.md](PRODUCTIZATION_BOUNDARY.md),
[M5_CLOSEOUT_AUDIT.md](M5_CLOSEOUT_AUDIT.md),
[M6_0_DEMO_READINESS_CLOSEOUT.md](M6_0_DEMO_READINESS_CLOSEOUT.md),
[M6_1_NETWORK_TABLES_FIELD_MAPPING.md](M6_1_NETWORK_TABLES_FIELD_MAPPING.md),
[M6_1_CLOSEOUT_AUDIT.md](M6_1_CLOSEOUT_AUDIT.md),
[M6_2_0_AUDIT_LOG_SCOPE_GENERALIZATION_CONTRACT.md](M6_2_0_AUDIT_LOG_SCOPE_GENERALIZATION_CONTRACT.md),
[M6_2_NETWORK_CRUD_API_CONTRACT.md](M6_2_NETWORK_CRUD_API_CONTRACT.md),
[ADR/ADR-003-database-layer-strategy.md](ADR/ADR-003-database-layer-strategy.md),
[ADR/ADR-004-event-append-strategy.md](ADR/ADR-004-event-append-strategy.md),
[ADR/ADR-005-demo-identity-strategy.md](ADR/ADR-005-demo-identity-strategy.md),
[ADR/ADR-007-demo-incident-strategy.md](ADR/ADR-007-demo-incident-strategy.md).

---

## 1. Executive verdict

- **M6.2 Network CRUD API Foundation is complete.** Three new
  HTTP routes — `POST /ops/networks`, `GET /ops/networks`,
  `GET /ops/networks/{network_id}` — are live in
  `backend_ops/`, backed by a thin repository, a service that
  owns business logic and writes a generalised audit row, and
  closed-shape Pydantic schemas.
- **This is the first configurable-twin write/read API surface.**
  M6.0 was demo-readiness; M6.1 was DB schema only; M6.2.0 was
  audit-log scope generalization; M6.2 is the first slice that
  lets an operator create and read configurable-twin state over
  HTTP.
- **M6.2 exposes only top-level `supply_networks`.** Suppliers,
  warehouses, carriers, customer_zones, inventory, cost_policies,
  and sla_policies remain schema-only; no CRUD route, repository,
  service, or schema for those tables exists yet.
- **Ready for a future M6.3 slice, but child-table APIs remain
  deferred.** §10 below recommends a deliberately narrow next
  slice that seeds demo data first; child-table APIs are a
  larger follow-on.
- **The configurable twin is not fully runtime-ready yet.** No
  twin-driven incident generation (M6.6), no twin-context
  recommendation (M6.7), no CSV / JSON import (M6.3 / M6.4
  alternative), no mock webhook (M6.5), no frontend (M6.8). The
  M3.4 stockout rules kernel is unchanged.

---

## 2. Scope completed

- `backend_ops/app/repositories/networks.py` — thin
  `add_supply_network`, `get_supply_network_by_id`,
  `get_supply_network_by_org_and_name`,
  `list_supply_networks` helpers. No commit / rollback / update
  / delete / patch.
- `backend_ops/app/services/networks.py` —
  `create_supply_network`, `list_supply_networks`,
  `get_supply_network_or_raise`. Owns duplicate detection
  (`NETWORK_NAME_ALREADY_EXISTS`) and the entity-scoped audit-row
  write.
- `backend_ops/app/api/networks.py` — three new routes wired
  via FastAPI's `APIRouter(prefix="/ops/networks", tags=["networks"])`.
- `backend_ops/app/schemas/network.py` — additions:
  `CreateSupplyNetworkRequest`, `CreateSupplyNetworkResponse`,
  `ListSupplyNetworksResponse`, `GetSupplyNetworkResponse`
  (Pydantic v2, every shape `extra="forbid"`).
- `backend_ops/app/core/ids.py` — supply-network id generator
  added: `SUPPLY_NETWORK_ID_PREFIX = "net"` and
  `generate_supply_network_id()` (`net_<uuid4 hex>`).
- `backend_ops/app/main.py` — wires the new networks router into
  `create_app()`.
- `backend_ops/tests/test_networks_api_m6.py` — 42 new tests
  covering route surface, identity, validation, duplicate, reads,
  boundaries, transaction-ownership.
- `docs/product/M6_2_NETWORK_CRUD_API_CONTRACT.md` — slice
  contract.
- Route-surface invariant updates from 11 to 14 across the
  central pin (`test_product_invariants_m2.py`) and each existing
  per-slice mirror (`test_health.py`, `test_services.py`,
  `test_seed_script_boundary.py`, `test_run_recommendation_api_m3.py`,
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
  `test_operator_actor_attribution_m4_prep.py`).
- `test_network_models_m6.py` updated: the M6.1 "M6.1 does not
  change the route surface" pin was renamed/refocused to the
  negative form (M6.1 schema module itself does not register a
  router — no `APIRouter`, no `@router.*`, no `FastAPI(`, no
  `include_router`). The "no PUT/PATCH/DELETE under /ops"
  assertion was kept and renamed to
  `test_no_put_patch_delete_under_ops_after_m6_2`. Boundary
  coverage was preserved, not removed.

No Alembic migration was added; the head remains
`0012_audit_log_scope_gen` (M6.2.0). No frontend file was
modified. No model / migration was modified.

---

## 3. Routes added

Exactly three new routes:

| Method | Path | Auth | Side effects |
|---|---|---|---|
| POST | `/ops/networks` | requires `X-Demo-User-Email` | one `supply_networks` row + one entity-scoped `audit_logs` row |
| GET | `/ops/networks` | none | read |
| GET | `/ops/networks/{network_id}` | none | read |

Route surface count: **expanded from 11 to 14 path-method
entries**. Still:

- **No PUT.** Anywhere on `/ops`.
- **No PATCH.** Anywhere on `/ops`.
- **No DELETE.** Anywhere on `/ops`.
- **No child-table routes.** No `/ops/suppliers`,
  `/ops/warehouses`, `/ops/carriers`, `/ops/customer-zones`,
  `/ops/inventory`, `/ops/cost-policies`, `/ops/sla-policies`,
  or any nested-under-`/ops/networks/{id}/...` route.

The full 14-route surface after M6.2:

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

---

## 4. Supply-network create behavior

- **Demo identity required.** `POST /ops/networks` declares
  `Depends(resolve_demo_user)`; missing / unknown / inactive
  `X-Demo-User-Email` returns 401 from the existing M2.7-style
  dependency.
- **Organization derived from the resolved demo user.** The
  service writes
  `SupplyNetwork.organization_id = actor_user.organization_id`.
  This matches the ADR-005 demo-identity boundary and avoids
  trusting client-supplied tenant scope.
- **Client cannot submit `organization_id`.**
  `CreateSupplyNetworkRequest.model_config = ConfigDict(extra="forbid")`
  rejects a stray `organization_id` field with 422.
- **Client cannot submit `id`, `created_at`, `updated_at`,
  child resources, oracle-truth fields, or LLM fields.**
  The same `extra="forbid"` rejects every key not in the closed
  set `{name, description, is_active}`. A parametrised test
  exercises 16 forbidden keys (`id`, `organization_id`,
  `created_at`, `updated_at`, `suppliers`, `warehouses`,
  `carriers`, `customer_zones`, `inventory`, `cost_policies`,
  `sla_policies`, `oracle_truth_id`, `case_id`, `evaluation_id`,
  `llm_response`, `chain_of_thought`).
- **Duplicate handling.** A second create with the same
  `(organization_id, name)` returns **409** with closed reason
  code `NETWORK_NAME_ALREADY_EXISTS`. The DB-level UNIQUE
  constraint `uq_supply_networks_organization_id_name` (M6.1) is
  the safety net; the service performs an explicit
  `get_supply_network_by_org_and_name` lookup first so the route
  surfaces the closed reason without translating
  `IntegrityError`. The duplicate check is per-organization — a
  same-name network in a different organization succeeds.
- **Id generation.** Routes generate ids and pass them to
  services per ADR-003. The new `generate_supply_network_id()`
  in `backend_ops/app/core/ids.py` produces `net_<uuid4 hex>`,
  matching the project's prefix style (`inc_`, `evt_`, `aud_`,
  `hdec_`, `rec_`, `pdec_`).

---

## 5. Audit behavior

A successful `POST /ops/networks` writes **exactly one**
`audit_logs` row. The row uses the M6.2.0 generalised
non-incident scope:

| Field | Value |
|---|---|
| `event_name` | `"network.created"` (closed) |
| `entity_type` | `"SUPPLY_NETWORK"` (closed; M6.2.0 vocabulary) |
| `entity_id` | `<created network id>` |
| `incident_id` | `NULL` |
| `actor_type` | `"USER"` |
| `actor_id` | resolved demo user's `users.id` |
| `before_json` | `null` |
| `after_json` | `{ "network_id": ..., "organization_id": ..., "name": ..., "description": ..., "is_active": ... }` |

Properties:

- **No incident audit timeline is involved.** Because
  `incident_id IS NULL`, the row is invisible to
  `GET /ops/incidents/{incident_id}/audit` — it is reachable
  only by `(entity_type, entity_id)` (the new
  `ix_audit_logs_entity` composite index from M6.2.0) or by
  `audit_log_id` direct lookup. A network audit read view is
  deferred (§9).
- **The DB-level scope-consistency CHECK accepts this row** via
  the second OR-branch
  (`entity_type<>'INCIDENT' AND incident_id IS NULL AND
  entity_id IS NOT NULL`). Existing incident audit rows continue
  to satisfy the first OR-branch unchanged.
- **The append-only audit trigger remains preserved.** The
  M2.10 / M3.8 / pre-M4 hardening triggers continue to reject
  UPDATE and DELETE on `audit_logs`. M6.2.0 did not drop or
  recreate them; M6.2 does not touch them.
- **No second audit row is written.** No `incidents` row, no
  `events` row, no `human_decisions`, no `recommendations` /
  `policy_decisions`, no `action_attempts`, no
  `observed_outcomes`, and no child configurable-twin row is
  written by the create flow. A boundary test
  (`test_create_does_not_write_incidents_or_events_or_children`)
  walks every staged ORM object and rejects any non-`SupplyNetwork`
  / non-`AuditLog` row.

---

## 6. Read behavior

- **`GET /ops/networks`** lists networks with simple equality
  filters (`organization_id`, `include_inactive`). Ordering is
  deterministic (`created_at DESC, id ASC`). No pagination in
  v0.1 — the demo dataset is small; matches the M2.3 incident
  queue convention.
- **`GET /ops/networks/{network_id}`** returns one network by
  id, or **404** for an unknown id (`NotFoundError` mapped by
  the existing app-level handler).
- **Reads do not require demo identity.** Both routes are
  read-only and consistent with the existing M2 read-route
  convention (`GET /ops/incidents`, `GET /ops/incidents/{id}`,
  `GET /ops/incidents/{id}/audit`). Demo identity is required
  only on writes.
- **Read responses do not include child resources.** The
  closed-shape response Pydantic models surface only
  `SupplyNetworkRead`. Suppliers, warehouses, carriers,
  customer_zones, inventory, cost_policies, and sla_policies
  are not joined or projected. A boundary test
  (`test_list_response_does_not_expose_child_resources`)
  re-asserts this for every listed item; a matching test on
  the detail route covers `GET /ops/networks/{network_id}`.

---

## 7. Tests and verification evidence

Captured at the time the M6.2 implementation slice landed:

| Check | Result |
|---|---|
| `python3 -m pytest backend/tests/test_route_scan_get_only.py -q` | **2 passed** in 0.17s |
| `python3 -m pytest backend_ops/tests -q` | **1889 passed, 2 skipped** in 2.40s (the two skipped are the gated live-DB files: `test_live_db_infra.py`, `test_live_demo_flow_m6.py`) |
| `python3 -m pytest backend_ops/tests/test_networks_api_m6.py -q` | **42 passed** in 0.59s |
| `docker compose config` | valid (no compose change in this slice) |
| Live DB combined: `OPS_RUN_LIVE_DB_TESTS=1 python3 -m pytest backend_ops/tests/test_live_db_infra.py backend_ops/tests/test_live_demo_flow_m6.py -q` | **24 passed** in 35.98s — alembic head is `0012_audit_log_scope_gen`; M2.10 / M3.8 / pre-M4 append-only triggers all green; M6.0 supervised stockout demo flow drives end-to-end |

The two skipped tests in the default backend_ops run are the
gated live-DB suites; both require `OPS_RUN_LIVE_DB_TESTS=1`
plus `OPS_DATABASE_URL`. The M6.0 readiness runbook
(`docs/product/M6_1_DEMO_READINESS_RUNBOOK.md`) documents how
to opt in.

The frontend test suite was **not re-run** for this slice. M6.2
did not touch `frontend_ops/`, and the M5 closeout already
captured the frontend baseline (`183 passed (19 files)`).

---

## 8. Boundary result

After M6.2 every product boundary set in earlier closeouts still
holds:

- **B5 `backend/` remains GET-only.** Verified by
  `backend/tests/test_route_scan_get_only.py` (2 passed).
- **`frontend/` remains the B5 Evidence Console.** Read-only,
  no M6.2 change.
- **`frontend_ops/` was not modified.** The Operator Console's
  M5 supervised-loop UI is unchanged. There is no Operator
  Console UI for `/ops/networks` in v0.1; that is M6.8 territory.
- **`bundles/` and `tools/bundler/` were not modified.** Bundles
  remain evidence packages; no bundle write was added.
- **L1 research core remains isolated.** No model, schema,
  service, route, repository, or test in this slice imports
  from or references `data/cases/`, `evaluation.py`,
  `src/evaluation.py`, `action_code_mapper.py`, or
  `src/action_code_mapper.py`. A response-text scan
  (`test_create_response_contains_no_l1_or_llm_fields`) walks
  the create-response body and rejects `oracle_truth_id`,
  `case_id`, `evaluation_id`, `llm_response`,
  `chain_of_thought`, `prompt`.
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
- **No CSV / JSON / mock webhook ingestion** was added.
- **No recommendation runtime change.** The M3.4 stockout rules
  kernel and the M3.5 policy gate are untouched.
- **No frontend UI** was added.

---

## 9. Explicit non-scope / deferrals

The following are real follow-up work, deliberately **not**
attempted in M6.2. Each is recorded so a future slice can pick
it up without re-deriving context.

- **Supplier CRUD.**
- **Warehouse CRUD.**
- **Carrier CRUD.**
- **Customer-zone CRUD.**
- **Inventory CRUD.** Including update semantics for
  `quantity_on_hand`, `reorder_point`, `safety_stock`.
- **Cost-policy CRUD.**
- **SLA-policy CRUD.**
- **Network seed data.** The existing `seed_demo` CLI is
  unchanged; running it after M6.2 produces the same row counts
  it did at the M6.0 closeout (no `supply_networks` row is
  seeded). M6.9 owns the demo dataset.
- **CSV import** (original Roadmap M6.3 alternative).
- **JSON import** (original Roadmap M6.4).
- **Mock webhook** (original Roadmap M6.5).
- **Stockout incident generation from inventory** (original
  Roadmap M6.6).
- **Recommendation using network context** (original Roadmap
  M6.7). The M3.4 stockout rules kernel is unchanged in M6.2.
- **`incidents.network_id` FK.** Still deferred per
  [M6_1_NETWORK_TABLES_FIELD_MAPPING.md](M6_1_NETWORK_TABLES_FIELD_MAPPING.md)
  §4.
- **Network audit read view.** A dedicated `GET /ops/networks/{id}/audit`
  (or a generic entity-scoped audit read) is **not** part of
  M6.2. Network audit rows are reachable today only by
  `(entity_type, entity_id)` queries directly against the DB or
  by `audit_log_id` direct lookup.
- **Frontend configuration UI** (original Roadmap M6.8).
- **Carrier-delay incident support** (after M6.7+; ADR-007).
- **PUT / PATCH / DELETE lifecycle for networks.** No update,
  patch, or delete route. Renaming, deactivating after creation,
  archival, and full-row replacement are all deferred.
- **Archival / deactivation semantics beyond create-time
  `is_active`.** The boolean exists on the row but no service
  flips it after create. The `include_inactive=false` filter on
  `GET /ops/networks` is wired but currently can only match the
  create-time value.

---

## 10. Recommended next slice

**Preferred — `M6.3 — Network Seed Data + Readiness Fixtures`.**

Scope (deliberately narrow, no new APIs):

- Seed exactly one deterministic demo `supply_networks` row for
  the existing demo organization (e.g. `net_demo_main`,
  `name="Demo Main Network"`, `is_active=true`).
- Seed minimal child rows so the configurable twin has a
  walkable shape:
  - 2–3 `warehouses` (e.g. `WH-CENTRAL`, `WH-EAST`,
    `WH-DEMO`) tied to that network.
  - 2–3 `suppliers`.
  - 2–3 `carriers` (per RFC §10.2 + Roadmap §10 reminder, the
    `carriers` table exists even though carrier-delay is
    deferred).
  - 2–3 `customer_zones` (e.g. `ZONE-IL`, `ZONE-NY`,
    `ZONE-DEMO`).
  - A handful of `inventory` rows tied to the seeded
    warehouses (matches the existing seeded-incident SKUs so a
    future M6.6 slice can join them).
  - 1–2 `cost_policies` per `action_type` from the closed v0.1
    vocabulary.
  - 1–2 `sla_policies`, including a global one and a
    zone-scoped one.
- Update the seed CLI to be idempotent for the new rows
  (existing `session.merge` pattern).
- Live infra test pins the new expected counts.
- **No** new routes — child tables remain readable only at the
  DB level until their CRUD slices land.
- **No** recommendation-logic change.
- **No** frontend.
- **No** CSV / JSON import or mock webhook.
- **No** carrier-delay support.

Why narrow first: a deterministic seed is the cheapest way to
unlock the next decisions (twin-driven incident generation,
twin-context recommendation, configuration UI) without
prematurely locking the supplier / warehouse / carrier API
shapes. It also lets the Operator Console eventually render a
real configurable twin without first needing seven new CRUD
endpoints.

**Alternative — `M6.3 — Supplier / Warehouse / Inventory
Read+Create API Slice`** (API-first).

Scope:

- Add read+create routes for the three highest-leverage child
  tables: `suppliers`, `warehouses`, `inventory`.
- Skip CSV / JSON import for this slice.
- Skip carriers / customer_zones / cost_policies / sla_policies
  CRUD.

**Warning:** this is broader than the seed-first option. Each
table needs a repository + service + router + closed-shape
schemas + audit event + tests + route-surface invariant
updates across the same 21 files M6.2 already touched. If
chosen, it should be split into smaller per-table slices
(M6.3a suppliers, M6.3b warehouses, M6.3c inventory) to keep
each slice ≤ M6.2 in size.

The seed-first option is the safer next step.

---

## 11. Final status

- **M6.2 complete.**
- **The first configurable-twin write/read surface is complete.**
- **`/ops` route surface is now 14** (the 11 M5 routes plus the
  3 M6.2 supply-network routes); still no PUT, no PATCH, no
  DELETE.
- **Ready for M6.3** — the recommended narrow seed-first slice
  is in §10 above.

---

*End of M6.2 Closeout Audit. The configurable twin can now be
created and read through HTTP; the next step is to populate it
deterministically so the rest of M6 has something to reason
against.*
