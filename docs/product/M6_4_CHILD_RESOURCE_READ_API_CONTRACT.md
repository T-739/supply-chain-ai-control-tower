# M6.4 Child Resource Read API Foundation — Route Contract

**Slice:** M6.4 — Child Resource Read API Foundation.
**Status:** Read-only child-resource surface only (warehouses,
inventory, suppliers, carriers, customer-zones).
**Date:** 2026-05-04.
**Source of truth:**
- RFC §10.2 + §12 — configurable twin tables and user-configurable
  twin objects.
- Roadmap v1.1 §9 — Milestone 6 / configurable twin direction.
- [M6_1_NETWORK_TABLES_FIELD_MAPPING.md](M6_1_NETWORK_TABLES_FIELD_MAPPING.md)
  — schema foundation that backs these reads.
- [M6_2_NETWORK_CRUD_API_CONTRACT.md](M6_2_NETWORK_CRUD_API_CONTRACT.md)
  — the matching top-level supply-network surface.
- [M6_2_CLOSEOUT_AUDIT.md](M6_2_CLOSEOUT_AUDIT.md) §10
  recommended a narrow next slice; this is one of the two paths
  it identified.
- [M6_3_NETWORK_SEED_FIXTURES_CONTRACT.md](M6_3_NETWORK_SEED_FIXTURES_CONTRACT.md)
  — the deterministic seed rows these reads expose.
- [PRODUCTIZATION_BOUNDARY.md](PRODUCTIZATION_BOUNDARY.md) — B5
  GET-only, `/ops` POST-only writes, no L1 read.
- [ADR/ADR-003-database-layer-strategy.md](ADR/ADR-003-database-layer-strategy.md)
  — schemas separate from models; service owns business logic; DB
  dependency owns transaction boundaries.
- [ADR/ADR-005-demo-identity-strategy.md](ADR/ADR-005-demo-identity-strategy.md)
  — demo identity required only for writes; reads are
  identity-free per the existing M2 read-route convention.

---

## 1. Scope

What this slice adds:

- Five new HTTP routes:
  - `GET /ops/networks/{network_id}/warehouses`
  - `GET /ops/networks/{network_id}/inventory`
  - `GET /ops/networks/{network_id}/suppliers`
  - `GET /ops/networks/{network_id}/carriers`
  - `GET /ops/networks/{network_id}/customer-zones`
- Five new repository helpers (`list_warehouses_for_network`,
  `list_inventory_for_network`, `list_suppliers_for_network`,
  `list_carriers_for_network`, `list_customer_zones_for_network`)
  in `backend_ops/app/repositories/networks.py`.
- Five new service functions (one per route) in
  `backend_ops/app/services/networks.py`. Each verifies the
  parent network exists (raising `NotFoundError` → 404 when it
  does not), then delegates to the matching repo helper.
- Five new closed-shape Pydantic response models in
  `backend_ops/app/schemas/network.py` (`ListWarehousesResponse`,
  `ListInventoryResponse`, `ListSuppliersResponse`,
  `ListCarriersResponse`, `ListCustomerZonesResponse`). Each is
  `extra="forbid"` and surfaces only the matching M6.1 read
  schema (`WarehouseRead`, `InventoryRead`, `SupplierRead`,
  `CarrierRead`, `CustomerZoneRead`).
- A new test file
  `backend_ops/tests/test_network_child_read_api_m6.py` (43
  tests) covering route surface, seeded fixture reads, parent
  not found, no-demo-identity, no side effects, response shape,
  and route ordering.
- Updates to the existing M2/M3/M5/M6.2 route-surface invariant
  tests so all of them now admit the five new entries.

After this slice the `/ops` route surface is **exactly 19
(path, method) entries** (the 14 M6.2 routes plus the 5 M6.4
child read routes). Still no PUT, no PATCH, no DELETE.

## 2. Why cost-policy and SLA-policy reads are deferred

Both `cost_policies` and `sla_policies` carry semantics that
M6.4 cannot freeze without a dedicated contract:

- **`cost_policies.cost_parameters_json`** is intentionally
  permissive in M6.3 (one row per closed `action_type`, JSON
  contents are simple deterministic numerics). M6.7 — twin-context
  recommendation — is the slice that actually consumes those
  values and therefore the slice that should lock the closed JSON
  shape. Exposing the raw JSON over a read route now would either
  (a) ship a deliberately open shape into the API and force a
  breaking change later, or (b) lock the shape prematurely
  without a consumer to validate it.
- **`sla_policies.priority_segment` / `customer_zone_id`** mix
  global, zone-scoped, and segment-scoped targeting. The M6.1
  schema deliberately left `priority_segment` as a free-form
  string; pinning the targeting / matching semantics ahead of
  M6.7 would have the same forward-incompatibility risk.

Both tables therefore stay readable only at the DB level until
their dedicated read slices land. The new routes in this slice do
**not** join, project, or otherwise leak `cost_policies` /
`sla_policies` rows.

## 3. Routes

### 3.1 `GET /ops/networks/{network_id}/warehouses`

**Request**

```
GET /ops/networks/{network_id}/warehouses
```

No `X-Demo-User-Email` header required (matches the existing M2
read-route convention: `GET /ops/incidents`,
`GET /ops/incidents/{id}`, `GET /ops/incidents/{id}/audit`,
`GET /ops/networks`, `GET /ops/networks/{id}`).

**Response (200 OK)**

```jsonc
{
  "network_id": "net_demo_stockout",
  "warehouses": [
    {
      "id":              "wh_demo_east",
      "network_id":      "net_demo_stockout",
      "warehouse_code":  "WH_EAST",
      "name":            "Demo East Warehouse",
      "region":          "East",
      "capacity_units":  5000.0,
      "created_at":      "2026-05-01T12:00:00Z"
    },
    { "id": "wh_demo_west", ... }
  ],
  "count": 2
}
```

Ordering is deterministic: `warehouse_code ASC`, then `id ASC` as
a tiebreaker.

### 3.2 `GET /ops/networks/{network_id}/inventory`

Returns `ListInventoryResponse`. Items are
`InventoryRead` shapes with `id`, `network_id`, `warehouse_id`,
`sku`, `quantity_on_hand`, `reorder_point`, `safety_stock`,
`created_at`, `updated_at`. Ordering: `warehouse_id ASC`, then
`sku ASC`, then `id ASC`.

### 3.3 `GET /ops/networks/{network_id}/suppliers`

Returns `ListSuppliersResponse`. Items are
`SupplierRead` shapes. Ordering: `supplier_code ASC`.

### 3.4 `GET /ops/networks/{network_id}/carriers`

Returns `ListCarriersResponse`. Items are
`CarrierRead` shapes. Ordering: `carrier_code ASC`.

### 3.5 `GET /ops/networks/{network_id}/customer-zones`

Returns `ListCustomerZonesResponse`. Items are
`CustomerZoneRead` shapes. Ordering: `zone_code ASC`.

**Errors (every route)**

| Status | Source | Cases |
|---|---|---|
| 404 | `NotFoundError` handler | Unknown `network_id` (the parent supply network does not exist). |
| 200 | success | Returns the matching list (possibly empty if the parent exists but has no children). |

Empty list is valid: a network with no warehouses returns
`{"network_id": "...", "warehouses": [], "count": 0}` with a 200
status.

## 4. Read auth

- **No `X-Demo-User-Email` header is required.** M6.4 read routes
  do not call `resolve_demo_user`. Sending an unknown email still
  returns 200 — the header is ignored. This matches the existing
  M2 / M6.2 read-route convention; demo identity is a write-only
  contract.
- A separate test
  (`test_child_read_with_unknown_header_still_returns_200`)
  re-asserts the header is not enforced.

## 5. Audit

Reads are not audited. The five new routes never call
`audit_service.append_audit_log`, never set `entity_type` /
`entity_id` on a new row, and never insert / update / delete any
DB row. The boundary tests
(`test_child_read_writes_no_audit_or_orm_row`,
`test_child_read_does_not_create_incident_or_event_or_audit`)
walk every staged ORM object after each read and reject any
non-empty insertion set.

The M2.10 / M3.8 / pre-M4 / M6.2.0 append-only triggers continue
to apply to the audit / governance tables; M6.4 does not touch
them.

## 6. Side effects

On every successful read:

- The route fetches rows via the matching repo helper.
- The route serializes them via the matching M6.1 read schema.
- The route returns the response.
- **No row is added, mutated, or deleted.**
- **No audit row is written.**
- The DB session is committed once at the end of the request via
  the FastAPI `get_db_session` dependency (a no-op for a
  read-only flow).

## 7. Truth-type and storage boundary

- **GovernanceTruth, HumanSignedDecision, EffectiveDecision,
  ObservedOutcome, OracleTruth** — unchanged. M6.4 reads return
  configurable-twin **state** rows; nothing in the response
  carries an L1 / oracle / LLM key. `extra="forbid"` on every
  response model rejects a stray `oracle_truth_id`, `case_id`,
  `evaluation_id`, `llm_response`, `chain_of_thought`, or
  `prompt`; a body-text scan
  (`test_child_read_response_shape_excludes_l1_and_llm_fields`)
  re-asserts this for every response.
- **`audit_logs`** — unchanged. The M6.2.0 generalised schema and
  the matching CHECKs / triggers continue to apply. M6.4 writes
  no audit row.
- **`incidents.network_id`** — still `NULL` for every seeded
  incident. M6.4 does not link incidents to the network; the FK
  remains deferred.
- **L1 research-core isolation** — unchanged. No model, schema,
  service, route, repository, or test in this slice imports from
  or references `data/cases/`, `evaluation.py`,
  `src/evaluation.py`, `action_code_mapper.py`, or
  `src/action_code_mapper.py`.

## 8. Route surface after this slice

**Exactly 19 (path, method) entries.**

Existing M6.2 routes (14):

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

New M6.4 routes (5):

| Method | Path |
|---|---|
| GET | `/ops/networks/{network_id}/warehouses` |
| GET | `/ops/networks/{network_id}/inventory` |
| GET | `/ops/networks/{network_id}/suppliers` |
| GET | `/ops/networks/{network_id}/carriers` |
| GET | `/ops/networks/{network_id}/customer-zones` |

**No PUT.** Anywhere on `/ops`.
**No PATCH.** Anywhere on `/ops`.
**No DELETE.** Anywhere on `/ops`.
**No POST.** Under `/ops/networks/{network_id}/...`. M6.4 is
read-only; child create / update / delete is deferred.

## 9. Route ordering

FastAPI matches the more specific child path templates
(`/ops/networks/{network_id}/warehouses`, etc.) ahead of the
catch-all `/ops/networks/{network_id}` automatically because
each template is a distinct path string in the routing trie.
The route-ordering test
(`test_network_detail_still_returns_network_not_child`,
`test_child_route_does_not_collide_with_detail_id_lookup`)
re-asserts this so a future move of decorator order cannot
accidentally swallow a child path into the parent detail
handler.

## 10. Transaction rule

Per ADR-003:

- The FastAPI request-time DB session dependency
  (`get_db_session`) owns commit / rollback / close.
- Routes generate ids and call services. M6.4 reads never
  generate audit-log ids because no audit is written.
- Services own business logic (parent-existence check, ordering
  delegation) but never call `commit()` / `rollback()`.
- Repositories own SQL but never call `commit()` /
  `rollback()` and never expose update / delete helpers.

## 11. Tests

| Test file | What it locks |
|---|---|
| `test_network_child_read_api_m6.py` (new) | Exact 19-route `/ops` surface; exactly five new `/ops/networks/{network_id}/<child>` GET routes; no PUT/PATCH/DELETE under `/ops`; no POST under `/ops/networks/{network_id}/...`; no `cost-policies` / `sla-policies` routes; reads return seeded fixture rows for warehouses / inventory / suppliers / carriers / customer-zones; unknown parent network → 404 on every child route; reads do not require `X-Demo-User-Email`; reads do not write any ORM row, audit row, incident, or event; reads are idempotent (same count across calls); response shape contains only the closed M6.1 read schemas (no oracle / LLM / chain-of-thought tokens); `GET /ops/networks/{network_id}` still returns the detail shape and is not swallowed by child routes; child-route lookups never call the detail handler with `network_id="warehouses"`. |
| `test_product_invariants_m2.py` (extended) | `EXPECTED_ROUTE_SURFACE` admits the five new routes; `test_invariant_1_route_surface_matches_m2_contract` continues to be the canonical pin. |
| `test_networks_api_m6.py` (extended) | The historical "M6.2 = 14 routes" pin is preserved by name but the expected size now reflects the M6.4 surface (`len(observed) == 19`); the "exactly three network routes" pin is renamed conceptually to admit the union of M6.2 + M6.4 supply-network routes. |
| Per-slice route-surface mirrors (~22 files: `test_health.py`, `test_services.py`, `test_seed_script_boundary.py`, `test_run_recommendation_api_m3.py`, `test_recommendation_evidence_contract_m3.py`, `test_recommendation_repositories_m3.py`, `test_recommendation_service_m3.py`, `test_recommendation_models_m3.py`, `test_stockout_rules_kernel_m3.py`, `test_stockout_action_simulator_m5.py`, `test_action_outcomes_models_m5.py`, `test_execution_preconditions_m5.py`, `test_outcome_recording_service_m5.py`, `test_close_incident_lifecycle_m5.py`, `test_record_outcome_api_m5.py`, `test_policy_gate_kernel_m3.py`, `test_prompt_versions_model_m3.py`, `test_prompt_version_binding_m3.py`, `test_llm_call_logs_model_m3.py`, `test_noop_llm_provider_m3.py`, `test_operator_actor_attribution_m4_prep.py`) | Each per-slice mirror admits the five new `/ops/networks/{network_id}/<child>` routes; each mirror's "no PUT/PATCH/DELETE under /ops" assertion is unchanged. `test_record_outcome_api_m5.py`'s `len(method_paths) == 14` assertion is updated to `== 19`. |

## 12. Deferrals

- **Cost-policy read route** — `GET /ops/networks/{network_id}/cost-policies`.
  Deferred until M6.7 locks the `cost_parameters_json` contract.
- **SLA-policy read route** — `GET /ops/networks/{network_id}/sla-policies`.
  Deferred until M6.7 locks the targeting semantics.
- **Child create / update / delete** — no POST / PUT / PATCH /
  DELETE on `/ops/networks/{network_id}/<child>`. Deferred to
  later per-table CRUD slices (each its own narrow contract).
- **Pagination, search, filtering** — every list route returns
  the full set ordered deterministically. The demo dataset is
  small (M6.3 seeds at most a handful of rows per child). When a
  consumer demands pagination, it ships in a dedicated slice
  alongside the matching M2 incident-queue change.
- **CSV / JSON import / mock webhook** — original Roadmap M6.3
  alternative / M6.4 / M6.5 in the v1.1 roadmap; not part of
  this M6.4 slice.
- **Twin-driven incident generation** — original Roadmap M6.6.
- **Twin-context recommendation** — original Roadmap M6.7.
- **`incidents.network_id` FK** — still deferred per
  [M6_1_NETWORK_TABLES_FIELD_MAPPING.md](M6_1_NETWORK_TABLES_FIELD_MAPPING.md)
  §4.
- **Frontend UI** — original Roadmap M6.8.
- **Carrier-delay incident support** — deferred per ADR-007.

---

*End of M6.4 Child Resource Read API Foundation contract. The
configurable twin can now be inspected through HTTP at the
warehouse / inventory / supplier / carrier / customer-zone
level; cost-policy and SLA-policy reads remain deferred until
their semantics are pinned.*
