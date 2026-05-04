# M6.2 Network CRUD API Foundation — Route Contract

**Slice:** M6.2 — Network CRUD API Foundation.
**Status:** Top-level `supply_networks` API only.
**Date:** 2026-05-04.
**Source of truth:**
- RFC §10.2 + §12 — configurable twin tables and user-configurable
  twin objects.
- Roadmap v1.1 §9 — Milestone 6 / M6.2 Network CRUD.
- [M6_1_NETWORK_TABLES_FIELD_MAPPING.md](M6_1_NETWORK_TABLES_FIELD_MAPPING.md)
  — schema foundation.
- [M6_1_CLOSEOUT_AUDIT.md](M6_1_CLOSEOUT_AUDIT.md) — schema-only
  closeout that pointed at this slice as the next narrow step.
- [M6_2_0_AUDIT_LOG_SCOPE_GENERALIZATION_CONTRACT.md](M6_2_0_AUDIT_LOG_SCOPE_GENERALIZATION_CONTRACT.md)
  — prerequisite that made entity-scoped audit rows possible.
- [ADR/ADR-003-database-layer-strategy.md](ADR/ADR-003-database-layer-strategy.md)
  — schemas separate from models; route owns ids; service owns
  business logic; DB dependency owns transaction boundaries.
- [ADR/ADR-004-event-append-strategy.md](ADR/ADR-004-event-append-strategy.md)
  — every product write appends an audit row.
- [ADR/ADR-005-demo-identity-strategy.md](ADR/ADR-005-demo-identity-strategy.md)
  — demo identity via `X-Demo-User-Email`; no production auth.
- [PRODUCTIZATION_BOUNDARY.md](PRODUCTIZATION_BOUNDARY.md) — B5
  GET-only, `/ops` POST-only, no L1 research-core read, no real
  LLM, no carrier-delay support yet (ADR-007).

---

## 1. Scope

What this slice adds:

- Three new HTTP routes:
  - `POST /ops/networks` — create one supply network.
  - `GET /ops/networks` — list networks, optional `organization_id`
    / `include_inactive` filters.
  - `GET /ops/networks/{network_id}` — read one network by id.
- One new repository module (`backend_ops/app/repositories/networks.py`).
- One new service module (`backend_ops/app/services/networks.py`).
- One new API router module (`backend_ops/app/api/networks.py`),
  wired into `backend_ops/app/main.py`.
- New write/response Pydantic schemas in
  `backend_ops/app/schemas/network.py`
  (`CreateSupplyNetworkRequest`, `CreateSupplyNetworkResponse`,
  `ListSupplyNetworksResponse`, `GetSupplyNetworkResponse`).
- New `generate_supply_network_id()` helper in
  `backend_ops/app/core/ids.py` (prefix `net_<hex>`).
- One new closed-vocabulary audit event name:
  `network.created`.
- One new closed reason code: `NETWORK_NAME_ALREADY_EXISTS`.
- Updates to the existing M2/M3/M5 route-surface invariant tests
  (the central pin in `test_product_invariants_m2.py` plus the
  per-slice mirror tests) so all of them now admit the new
  three-route surface.
- A new test file `backend_ops/tests/test_networks_api_m6.py`.

After this slice the `/ops` route surface is **exactly 14
(path, method) entries** (the 11 M5 routes plus the 3 M6.2
routes). Still no PUT, no PATCH, no DELETE.

## 2. Explicit non-scope

This slice deliberately does **not** add:

- **No update / delete on `supply_networks`.** No PUT, no PATCH,
  no DELETE.
- **No supplier / warehouse / carrier / customer-zone / inventory
  / cost-policy / SLA-policy CRUD.**
- **No CSV import** (original Roadmap M6.3).
- **No JSON import** (original Roadmap M6.4).
- **No mock webhook** (original Roadmap M6.5).
- **No twin-driven incident generation** (original Roadmap M6.6).
- **No twin-context recommendation kernel update** (original
  Roadmap M6.7).
- **No frontend UI** (original Roadmap M6.8).
- **No seeded network data** (original Roadmap M6.9). The
  existing `seed_demo` CLI is unchanged; running it after M6.2
  produces the same row counts it did at the M6.0 closeout.
- **No carrier-delay incident type** — deferred per ADR-007.
- **No `incidents.network_id` FK** — still deferred per
  [M6_1_NETWORK_TABLES_FIELD_MAPPING.md](M6_1_NETWORK_TABLES_FIELD_MAPPING.md)
  §4.
- **No real LLM** — no SDK import, no API key, no provider config.
- **No production auth** — demo identity continues via
  `X-Demo-User-Email` (ADR-005).
- **No evidence-export route, no bundle write.** M7 territory.
- **No Alembic migration.** The configurable-twin tables exist
  from M6.1; the audit-table generalization landed in M6.2.0.
  M6.2 is a routes-and-services slice only.

## 3. Routes

### 3.1 `POST /ops/networks`

Create one supply network in the actor user's organization.

**Request**

```
POST /ops/networks
Headers:
    X-Demo-User-Email: <seeded operator email>
    Content-Type: application/json

Body (CreateSupplyNetworkRequest, extra="forbid"):
{
    "name":        "Demo Network",        // 1..255 chars, required
    "description": "Demo only",           // 0..500 chars, optional
    "is_active":   true                   // bool, optional, default true
}
```

Closed-input rules:

- `extra="forbid"` rejects every other key with 422 — including
  `id`, `organization_id`, `created_at`, `updated_at`, child
  resources (`suppliers`, `warehouses`, `carriers`,
  `customer_zones`, `inventory`, `cost_policies`, `sla_policies`),
  and L1 / LLM fields (`oracle_truth_id`, `case_id`,
  `evaluation_id`, `llm_response`, `chain_of_thought`).
- `name` non-empty after Pydantic length validation.
- `description` capped at 500 chars.
- `is_active` is a strict bool (Pydantic v2 default).

The created row's `organization_id` is **always** the actor user's
`organization_id` (resolved from the seeded `X-Demo-User-Email`).
Clients are intentionally not allowed to override it; the schema
rejects `organization_id` as a stray key.

**Response (201 Created)**

```jsonc
{
  "network": {
    "id":              "net_<hex>",
    "organization_id": "org_demo",
    "name":            "Demo Network",
    "description":     "Demo only",
    "is_active":       true,
    "created_at":      "2026-05-04T12:00:00Z",
    "updated_at":      "2026-05-04T12:00:00Z"
  },
  "audit_log_id": "aud_<hex>"
}
```

**Errors**

| Status | Source | Cases |
|---|---|---|
| 401 | `resolve_demo_user` | Missing `X-Demo-User-Email`; unknown email; inactive user. |
| 409 | `ConflictError` handler | Duplicate `(organization_id, name)` → `NETWORK_NAME_ALREADY_EXISTS`. |
| 422 | Pydantic | Blank `name`, name > 255 chars, description > 500 chars, stray fields, wrong types. |
| 201 | success | One `supply_networks` row + one entity-scoped `audit_logs` row written; nothing else changed. |

### 3.2 `GET /ops/networks`

List networks. Read route — does not require `X-Demo-User-Email`,
matching the M2 queue / detail / audit-timeline read convention.

**Query parameters**

| Name | Type | Default | Behaviour |
|---|---|---|---|
| `organization_id` | string | unset | when set, returns only networks in that organization |
| `include_inactive` | bool | `true` | when `false`, filters out `is_active=false` rows |

Ordering: `created_at DESC, id ASC` (deterministic). No pagination
in v0.1 — the demo dataset is small. Adding pagination is a future
slice for both `/ops/incidents` and `/ops/networks` together.

**Response (200 OK)**

```jsonc
{
  "items": [
    { "id": "net_a", "organization_id": "org_demo", ... },
    { "id": "net_b", "organization_id": "org_demo", ... }
  ],
  "count": 2
}
```

Child resources are intentionally not joined or returned; the
response is `extra="forbid"` and only carries `SupplyNetworkRead`
shapes.

### 3.3 `GET /ops/networks/{network_id}`

Read one network by id. Read route — does not require demo
identity.

**Response (200 OK)**

```jsonc
{
  "network": {
    "id":              "net_a",
    "organization_id": "org_demo",
    "name":            "Demo Network",
    "description":     null,
    "is_active":       true,
    "created_at":      "2026-05-04T12:00:00Z",
    "updated_at":      "2026-05-04T12:00:00Z"
  }
}
```

**Errors**

| Status | Source | Cases |
|---|---|---|
| 404 | `NotFoundError` handler | Unknown `network_id`. |

Child resources are not returned. Suppliers / warehouses / carriers
/ customer_zones / inventory / cost_policies / sla_policies all
get their own dedicated CRUD slices later.

## 4. Audit event

Every successful `POST /ops/networks` writes exactly **one** audit
row. The row uses the M6.2.0 generalised non-incident scope:

| Field | Value |
|---|---|
| `event_name` | `"network.created"` (closed) |
| `entity_type` | `"SUPPLY_NETWORK"` (closed; M6.2.0) |
| `entity_id` | `<created network id>` |
| `incident_id` | `NULL` |
| `actor_type` | `"USER"` |
| `actor_id` | resolved demo user's `users.id` |
| `before_json` | `null` |
| `after_json` | `{ "network_id": ..., "organization_id": ..., "name": ..., "description": ..., "is_active": ... }` |

The matching DB-level CHECK
(`ck_audit_logs_scope_consistency`, M6.2.0) accepts this row via
the second OR-branch
(`entity_type<>'INCIDENT' AND incident_id IS NULL AND
entity_id IS NOT NULL`). The M2.10 append-only trigger on
`audit_logs` continues to reject any subsequent UPDATE or DELETE.

No audit row is written for read routes.

## 5. Side effects

On a successful create the route writes:

- exactly one `supply_networks` row, and
- exactly one `audit_logs` row with `event_name="network.created"`.

It does **not** write:

- any `incidents` / `events` / `human_decisions` /
  `recommendations` / `policy_decisions` / `action_attempts` /
  `observed_outcomes` row;
- any `suppliers` / `warehouses` / `carriers` /
  `customer_zones` / `inventory` / `cost_policies` /
  `sla_policies` row;
- any evidence-export bundle;
- any L1 research-core artifact.

These boundary invariants are exercised end-to-end by
`backend_ops/tests/test_networks_api_m6.py::test_create_does_not_write_incidents_or_events_or_children`
and `test_create_response_contains_no_l1_or_llm_fields`.

## 6. Truth-type and storage boundary

- **GovernanceTruth, HumanSignedDecision, EffectiveDecision,
  ObservedOutcome, OracleTruth** — unchanged. `supply_networks`
  rows are configurable-twin **state**, not truth records.
  Creating a network does not produce a recommendation, sign a
  human decision, execute an action, record an outcome, or write
  to `data/cases/`.
- **`audit_logs`** — the new write uses the M6.2.0 generalised
  non-incident scope. The existing incident audit timeline is
  unaffected; rows continue to populate `incident_id` for incident
  scope.
- **Bundles vs Postgres** — unchanged. Configurable-twin rows
  live in Postgres alongside operations state. Bundles remain
  evidence packages and are not touched.
- **L1 research core isolation** — unchanged. No model, schema,
  service, route, or test in this slice imports from
  `evaluation.py`, `src/evaluation.py`, `action_code_mapper.py`,
  `src/action_code_mapper.py`, `data/cases/`, or any Path B / C
  runtime.

## 7. Route surface after this slice

**Exactly 14 (path, method) entries.**

Existing M5 routes (11):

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

New M6.2 routes (3):

| Method | Path |
|---|---|
| POST | `/ops/networks` |
| GET | `/ops/networks` |
| GET | `/ops/networks/{network_id}` |

**No PUT.** Anywhere on `/ops`.
**No PATCH.** Anywhere on `/ops`.
**No DELETE.** Anywhere on `/ops`.

## 8. Transaction rule

Per ADR-003:

- The FastAPI request-time DB session dependency
  (`get_db_session`) owns commit / rollback / close.
- Routes generate ids and call services.
- Services own business logic (validation, duplicate check, audit
  write, flush) but **never** call `commit()` / `rollback()`.
- Repositories own SQL but **never** call `commit()` /
  `rollback()` and **never** expose update / delete helpers.

`backend_ops/tests/test_networks_api_m6.py::test_networks_service_repo_router_do_not_call_commit_or_rollback`
greps the new modules to enforce this; the existing M2/M3/M5
boundary tests continue to enforce it for the older modules.

## 9. Tests

| Test file | What it locks |
|---|---|
| `test_networks_api_m6.py` (new) | Exact 14-route `/ops` surface; exactly three new `/ops/networks` routes; no PUT/PATCH/DELETE under `/ops`; create rejects missing / unknown / inactive demo user with 401; happy-path create returns 201, body shape, network id has `net_` prefix, organization_id is the actor user's, exactly one `supply_networks` row + one `audit_logs` row written; audit row uses non-incident scope (`incident_id=None`, `entity_type="SUPPLY_NETWORK"`, `entity_id=<network_id>`, `actor_type="USER"`, `actor_id=<user.id>`, `event_name="network.created"`, `after_json` carries `network_id` / `organization_id` / `name` / `description` / `is_active`); blank / too-long name and description rejected with 422; stray fields (`id`, `organization_id`, `created_at`, `updated_at`, child resources, `oracle_truth_id`, `case_id`, `evaluation_id`, `llm_response`, `chain_of_thought`) rejected with 422; duplicate `(organization_id, name)` returns 409 with closed reason `NETWORK_NAME_ALREADY_EXISTS`; the duplicate check is per-organization; list returns rows with deterministic ordering; list filters by `organization_id` and `include_inactive`; list / detail responses do not expose child resources or L1 / LLM fields; detail returns 404 for unknown id; create flow does not write any other row type (incidents / events / human_decisions / action_attempts / observed_outcomes / suppliers / warehouses / carriers / customer_zones / inventory / cost_policies / sla_policies); response carries no L1 / LLM tokens; service / repo / router source contains no `session.commit(` / `session.rollback(`; happy-path create commits exactly once via the FastAPI dependency. |
| `test_product_invariants_m2.py` (extended) | `EXPECTED_ROUTE_SURFACE` admits the three new routes; `test_invariant_1_route_surface_matches_m2_contract` continues to be the canonical pin. |
| Per-slice route-surface mirrors (`test_health.py`, `test_services.py`, `test_seed_script_boundary.py`, `test_run_recommendation_api_m3.py`, `test_recommendation_evidence_contract_m3.py`, `test_recommendation_repositories_m3.py`, `test_recommendation_service_m3.py`, `test_recommendation_models_m3.py`, `test_stockout_rules_kernel_m3.py`, `test_stockout_action_simulator_m5.py`, `test_action_outcomes_models_m5.py`, `test_execution_preconditions_m5.py`, `test_outcome_recording_service_m5.py`, `test_close_incident_lifecycle_m5.py`, `test_record_outcome_api_m5.py`, `test_policy_gate_kernel_m3.py`, `test_prompt_versions_model_m3.py`, `test_prompt_version_binding_m3.py`, `test_llm_call_logs_model_m3.py`, `test_noop_llm_provider_m3.py`, `test_operator_actor_attribution_m4_prep.py`) | Each per-slice mirror admits the three new `/ops/networks` routes; each mirror's "no PUT/PATCH/DELETE under /ops" assertion is unchanged. |
| `test_network_models_m6.py` (extended) | The historical M6.1 "M6.1 does not change the route surface" pin is replaced with the negative form: the network model module itself does not register a router (no `APIRouter`, no `@router.*` decorator, no `FastAPI(`, no `include_router`). The full live-route invariant is owned by `test_product_invariants_m2.py`. |

## 10. Deferrals

Already documented:

- Supplier / warehouse / carrier / customer-zone / inventory /
  cost-policy / SLA-policy CRUD.
- Update / delete semantics on `supply_networks`.
- CSV / JSON / mock webhook ingestion (M6.3 / M6.4 / M6.5).
- Twin-driven incident generation (M6.6).
- Twin-context recommendation update (M6.7).
- Frontend configuration UI (M6.8).
- Network seed data (M6.9).
- Carrier-delay incident support (after M6.7+).
- `incidents.network_id` FK.
- Closed `priority_segment` vocabulary.
- Closed `cost_parameters_json` shape.

---

*End of M6.2 Network CRUD API Foundation contract. The first
configurable-twin write surface is live; supplier / warehouse /
carrier CRUD slices follow.*
