# M6.1 Closeout Audit — Network Tables Foundation

**Status:** Complete.
**Slice:** M6.1 — Network Tables Foundation (original Roadmap v1.1
M6.1, executed after the M6.0 Demo Readiness Gate per the M6.0
addendum).
**Scope shape:** DB / schema foundation only. No CRUD route, no
import path, no runtime wiring.
**Date:** 2026-05-04.
**Companion documents:**
[PRODUCTIZATION_ROADMAP_v1_1.md](../PRODUCTIZATION_ROADMAP_v1_1.md),
[PRODUCTIZATION_ROADMAP_ADDENDUM_M6_0.md](PRODUCTIZATION_ROADMAP_ADDENDUM_M6_0.md),
[PRODUCT_ACCEPTANCE_MATRIX.md](PRODUCT_ACCEPTANCE_MATRIX.md),
[PRODUCTIZATION_BOUNDARY.md](PRODUCTIZATION_BOUNDARY.md),
[M6_0_DEMO_READINESS_CLOSEOUT.md](M6_0_DEMO_READINESS_CLOSEOUT.md),
[M6_1_NETWORK_TABLES_FIELD_MAPPING.md](M6_1_NETWORK_TABLES_FIELD_MAPPING.md),
[M5_CLOSEOUT_AUDIT.md](M5_CLOSEOUT_AUDIT.md),
[M5_BACKEND_CLOSEOUT_AUDIT.md](M5_BACKEND_CLOSEOUT_AUDIT.md),
[ADR/ADR-003-database-layer-strategy.md](ADR/ADR-003-database-layer-strategy.md),
[ADR/ADR-005-demo-identity-strategy.md](ADR/ADR-005-demo-identity-strategy.md),
[ADR/ADR-007-demo-incident-strategy.md](ADR/ADR-007-demo-incident-strategy.md).

---

## 1. Executive verdict

- **M6.1 Network Tables Foundation is complete.** The eight
  configurable-twin tables (`supply_networks`, `suppliers`,
  `warehouses`, `carriers`, `customer_zones`, `inventory`,
  `cost_policies`, `sla_policies`) are persisted in Postgres via a
  single Alembic migration, mirrored by SQLAlchemy 2.0 typed models
  and Pydantic v2 read schemas, and pinned by dedicated tests.
- **This is the original Roadmap v1.1 M6.1**, executed after the
  M6.0 Demo Readiness Gate. The naming reconciliation in
  [PRODUCTIZATION_ROADMAP_ADDENDUM_M6_0.md](PRODUCTIZATION_ROADMAP_ADDENDUM_M6_0.md)
  holds: M6.0 is the demo-readiness gate, M6.1 is the
  network-tables foundation, M6.2+ continues per Roadmap.
- **M6.1 is DB / schema foundation only.** No CRUD route, no
  repository, no service, no import, no seed data, no frontend.
- **The configurable twin is _not_ runtime-ready yet.** Persisting
  the schema is the *first* step. Writes (M6.2), imports
  (M6.3 / M6.4), twin-driven incident generation (M6.6),
  twin-context recommendation (M6.7), and the configuration UI
  (M6.8) all remain ahead.
- **Ready for M6.2 — Network CRUD API Foundation.** §10 below
  recommends a deliberately narrow next slice.

---

## 2. Scope completed

What landed in this slice:

- `backend_ops/app/models/network.py` — eight SQLAlchemy 2.0 typed
  declarative models (`SupplyNetwork`, `Supplier`, `Warehouse`,
  `Carrier`, `CustomerZone`, `Inventory`, `CostPolicy`,
  `SlaPolicy`).
- `backend_ops/app/models/__init__.py` — re-exports the new models
  so `Base.metadata` carries the new tables and Alembic autogenerate
  / live tests reflect them.
- `backend_ops/alembic/versions/0011_network_tables.py` — single
  forward migration that creates the eight tables with named FK,
  CHECK, UNIQUE, and INDEX constructs and a FK-safe downgrade path.
- `backend_ops/app/schemas/network.py` — Pydantic v2 read schemas
  (`*Read` only).
- `docs/product/M6_1_NETWORK_TABLES_FIELD_MAPPING.md` — per-column
  contract, scope / non-scope, inventory rationale, FK-RESTRICT
  rationale, deferrals.
- `backend_ops/tests/test_network_models_m6.py` — registry,
  column / constraint / index / FK assertions, module-boundary
  scan, route-surface invariant.
- `backend_ops/tests/test_network_migration_m6.py` — static
  migration tests: revision id and pointer, exact `create_table`
  set, named-constraint matrix, every-FK-RESTRICT, FK-safe drop
  order, forbidden-token scan.
- `backend_ops/tests/test_network_schemas_m6.py` — schema
  validation, `extra="forbid"`, non-negative / unit-interval /
  closed-vocabulary rejection, schema-module boundary check.
- Updates to existing invariant pins:
  - `backend_ops/tests/test_models.py` — `ALLOWED_TABLES` extended
    by the eight new tables; `FORBIDDEN_FUTURE_TABLES` reduced to
    `{evidence_exports}`.
  - `backend_ops/tests/test_alembic_revisions.py` — head pin,
    chain order, down-revision pointer for `0011_network_tables`;
    pre-M6.1 forbidden-table parametrize uses the union of still-
    future tables and the M6.1 set.
  - `backend_ops/tests/test_alembic_scaffold.py` — admits
    `0011_network_tables.py` in the on-disk version list.
  - `backend_ops/tests/test_operator_actor_attribution_m4_prep.py`,
    `backend_ops/tests/test_prompt_version_binding_m3.py`,
    `backend_ops/tests/test_noop_llm_provider_m3.py` — the same
    on-disk version-list pin updated.
  - `backend_ops/tests/test_recommendation_evidence_contract_m3.py`
    — the `Base.metadata` snapshot extended.
- `backend_ops/tests/test_live_db_infra.py` — expected Alembic head
  bumped to `0011_network_tables`.

---

## 3. New Alembic state

- New revision: **`0011_network_tables`**.
- Down revision: **`0010_action_outcomes`**.
- Head after this slice: **`0011_network_tables`**.
- Chain remains linear: `0001_baseline → … → 0010_action_outcomes
  → 0011_network_tables`.
- **No seed data was added.** The existing `seed_demo` CLI is
  unchanged; running it after M6.1 produces the same row counts it
  did at the M5 closeout (no `supply_networks` row is created).
- **No `incidents.network_id` FK was added.** The M1.6
  `incidents.network_id` column remains FK-less.

Why the `incidents.network_id` FK is deferred:

- The existing seeded incidents predate any network row, and they
  carry `network_id = NULL`. Adding a NOT NULL FK now is a
  non-starter; adding a NULL-allowed FK still requires deciding
  what cleanup operations the future CRUD slice will support.
- Adding the FK now risks breaking the M1–M5 demo data path (the
  M6.0 demo readiness gate). The gate is the first thing a
  reviewer will exercise from a fresh checkout.
- The FK should be revisited **after** the network seed (M6.9) and
  network CRUD foundation (M6.2) exist. At that point the
  decision is concrete: either backfill the FK on the seeded
  incidents to a default network, or keep the column nullable and
  enforce the FK only when set.
- The deferral is recorded in
  [M6_1_NETWORK_TABLES_FIELD_MAPPING.md](M6_1_NETWORK_TABLES_FIELD_MAPPING.md)
  §4 and §9.

---

## 4. New tables

All eight tables share these properties:

- **All FKs use `ON DELETE RESTRICT`.** No `ON DELETE CASCADE` on
  any FK in this slice. A migration test
  (`test_m6_1_every_fk_uses_restrict`) and a model test
  (`test_network_tables_have_no_cascade_fks`) re-assert this.
- **No ORM-level `delete` / `delete-orphan` cascade.** Models do
  not configure any cascade.
- **Named CHECK / UNIQUE / INDEX constraints.** Every constraint
  carries a stable name (e.g. `ck_inventory_quantity_on_hand_non_negative`,
  `uq_supply_networks_organization_id_name`,
  `ix_carriers_network_id`) so future migrations can target them
  by name.
- **JSONB is used only on `cost_policies.cost_parameters_json`**
  — every other field is a typed scalar. The full
  `cost_parameters_json` shape is intentionally left open in M6.1
  and is owned by M6.7 (twin-context recommendation).

| Table | Purpose | Notable constraints |
|---|---|---|
| `supply_networks` | Per-organization configurable network root. | UQ `(organization_id, name)`; FK -> `organizations` RESTRICT; `is_active` server-default `true`; `created_at` / `updated_at`. |
| `suppliers` | Per-network supplier. | UQ `(network_id, supplier_code)`; FK -> `supply_networks` RESTRICT; CHECK `lead_time_days IS NULL OR >= 0`; CHECK `reliability_score IS NULL OR (>= 0 AND <= 1)`. |
| `warehouses` | Per-network warehouse. | UQ `(network_id, warehouse_code)`; FK -> `supply_networks` RESTRICT; CHECK `capacity_units IS NULL OR >= 0`. |
| `carriers` | Per-network carrier. Present even though carrier-delay incidents are deferred per ADR-007. | UQ `(network_id, carrier_code)`; FK -> `supply_networks` RESTRICT; CHECK `reliability_score IS NULL OR (>= 0 AND <= 1)`; CHECK `avg_delay_hours IS NULL OR >= 0`. |
| `customer_zones` | Per-network customer zone. | UQ `(network_id, zone_code)`; FK -> `supply_networks` RESTRICT. |
| `inventory` | Per-warehouse SKU stock. **Included** because RFC §12 names inventory as user-configurable and Roadmap M6.1 names it in the schema foundation; the stockout sandbox cannot exist without it. | UQ `(warehouse_id, sku)`; FKs -> `supply_networks` and `warehouses` RESTRICT; CHECK `quantity_on_hand >= 0`; CHECK `reorder_point IS NULL OR >= 0`; CHECK `safety_stock IS NULL OR >= 0`. |
| `cost_policies` | Per-network cost rule per action_type. | UQ `(network_id, policy_name, action_type)`; FK -> `supply_networks` RESTRICT; CHECK `action_type IN ('EXPEDITE','TRANSFER','COMPENSATE','NO_ACTION')`; `cost_parameters_json` JSONB (open shape). |
| `sla_policies` | Per-network SLA rule, optionally bound to a customer zone. | UQ `(network_id, policy_name)`; FKs -> `supply_networks` and `customer_zones` (nullable) RESTRICT; CHECK `target_hours >= 0`. |

Per-column rationale and source mapping live in
[M6_1_NETWORK_TABLES_FIELD_MAPPING.md](M6_1_NETWORK_TABLES_FIELD_MAPPING.md)
§8.

---

## 5. Pydantic schemas

The schema module exports eight read-only shapes:

- `SupplyNetworkRead`
- `SupplierRead`
- `WarehouseRead`
- `CarrierRead`
- `CustomerZoneRead`
- `InventoryRead`
- `CostPolicyRead`
- `SlaPolicyRead`

Properties enforced and tested:

- **Schemas are separate from SQLAlchemy models.** Per ADR-003 the
  schema module mirrors the model field set without depending on
  SQLAlchemy. A test
  (`test_network_schemas_m6::test_schema_module_does_not_import_models`)
  walks the AST and rejects any import from
  `backend_ops.app.models` or `sqlalchemy`.
- **No SQLAlchemy imports** anywhere in
  `backend_ops/app/schemas/network.py`.
- **`extra="forbid"`** is enforced on every read schema; a
  parametrised test rejects a stray `oracle_truth_id` key on each
  one.
- **Validation:**
  - Non-negative numerics: `lead_time_days`, `capacity_units`,
    `avg_delay_hours`, `quantity_on_hand`, `reorder_point`,
    `safety_stock`, `target_hours`.
  - Unit-interval `reliability_score` on `SupplierRead` and
    `CarrierRead` (`ge=0, le=1`).
  - Closed-vocabulary `action_type` on `CostPolicyRead`
    (Literal `"EXPEDITE" | "TRANSFER" | "COMPENSATE" | "NO_ACTION"`).
- `from_attributes=True` and `frozen=True` on every read schema —
  consistent with the existing M2 / M3 / M5 read shapes.
- Write / create schemas are **deliberately deferred** to M6.2
  (network CRUD); pre-defining them would either lock decisions
  M6.2 wants to make or ship dead schemas.

---

## 6. Tests and verification evidence

Captured at the time the M6.1 implementation slice landed:

| Check | Result |
|---|---|
| `python3 -m pytest backend/tests/test_route_scan_get_only.py -q` | **2 passed** in 0.17s |
| `python3 -m pytest backend_ops/tests -q` | **1808 passed, 2 skipped** in 2.22s (the two skipped are the gated live-DB files: `test_live_db_infra.py` and `test_live_demo_flow_m6.py`) |
| `docker compose config` | valid (no compose change in this slice) |
| Live DB infra: `OPS_RUN_LIVE_DB_TESTS=1 python3 -m pytest backend_ops/tests/test_live_db_infra.py -q` | **23 passed** in 34.00s — `alembic downgrade base` + `upgrade head` reaches `0011_network_tables`; M5 invariants (audit append-only triggers, governance append-only triggers, `policy_decisions.reason_code` CHECK, prompt-version registry) remain green. |
| Live demo flow: `OPS_RUN_LIVE_DB_TESTS=1 python3 -m pytest backend_ops/tests/test_live_demo_flow_m6.py -q` | **1 passed** in 2.11s — the M6.0 supervised stockout smoke still drives the full M5 chain end-to-end against the new head. |

The two skipped tests in the default backend_ops run are the
gated live-DB suites; both require `OPS_RUN_LIVE_DB_TESTS=1` plus
`OPS_DATABASE_URL`. The M6.0 readiness runbook
([M6_1_DEMO_READINESS_RUNBOOK.md](M6_1_DEMO_READINESS_RUNBOOK.md))
documents how to opt in.

The frontend test suite was **not re-run** for this slice. M6.1
did not touch `frontend_ops/`, and the M5 closeout already
captured the frontend baseline (`183 passed (19 files)`).

---

## 7. Route surface

M6.1 adds **zero routes**. The `/ops` route surface remains
exactly the **same 11 path-method entries** that closed M5. A
test (`test_network_models_m6::test_m6_1_does_not_change_route_surface`)
re-asserts the full set on every run.

| # | Method | Path |
|---|---|---|
| 1 | GET | `/ops/health` |
| 2 | POST | `/ops/incidents` |
| 3 | GET | `/ops/incidents` |
| 4 | GET | `/ops/incidents/{incident_id}` |
| 5 | POST | `/ops/incidents/{incident_id}/events` |
| 6 | POST | `/ops/incidents/{incident_id}/status-transition` |
| 7 | POST | `/ops/incidents/{incident_id}/human-decision` |
| 8 | GET | `/ops/incidents/{incident_id}/audit` |
| 9 | POST | `/ops/incidents/{incident_id}/run-recommendation` |
| 10 | POST | `/ops/incidents/{incident_id}/execute-action` |
| 11 | POST | `/ops/incidents/{incident_id}/record-outcome` |

- **No PUT.** Anywhere on `/ops`.
- **No PATCH.** Anywhere on `/ops`.
- **No DELETE.** Anywhere on `/ops`.
- **No `/ops/networks` route yet.**
- **No `/ops/suppliers`**, **no `/ops/warehouses`**, **no
  `/ops/carriers`**, **no `/ops/customer-zones`**, **no
  `/ops/inventory`**, **no `/ops/cost-policies`**, **no
  `/ops/sla-policies`** routes yet.

---

## 8. Boundary result

After M6.1 every product boundary set in earlier closeouts still
holds:

- **B5 `backend/` remains GET-only.** Verified by
  `backend/tests/test_route_scan_get_only.py` (2 passed).
- **`frontend/` remains the B5 Evidence Console.** Read-only, no
  M6.1 change.
- **`frontend_ops/` was not modified.** The Operator Console's
  M5 supervised-loop UI is unchanged.
- **`bundles/` and `tools/bundler/` were not modified.** Bundles
  remain evidence packages; no bundle write was added.
- **L1 research core remains isolated.** No model, schema,
  migration, or test in this slice imports from or references
  `data/cases/`, `evaluation.py`, `src/evaluation.py`,
  `action_code_mapper.py`, or `src/action_code_mapper.py`. Two
  scans
  (`test_network_models_m6::test_network_module_imports_no_forbidden_top_levels`,
  `test_network_models_m6::test_network_module_does_not_reference_l1_path_fragments`,
  plus `test_network_migration_m6::test_m6_1_does_not_contain_forbidden_tokens`)
  re-assert this.
- **No Path B / C runtime import** was introduced into
  `backend_ops/app`. The new model, schema, and migration source
  files reject `backend.`, `src.`, `scripts.`, `tools.`, `data.`,
  `evaluation`, and `action_code_mapper` at module-level scan time.
- **No real LLM SDK** was introduced (`openai`, `anthropic`,
  `cohere`, `mistralai` are all in the forbidden import set).
- **No production auth** was introduced. Demo identity continues
  to ride on the seeded `X-Demo-User-Email` header (ADR-005).
- **No evidence-export route, no bundle write.** M7 territory.
- **No carrier-delay support.** Carrier delay remains deferred
  per ADR-007; the new `carriers` table exists per RFC §10.2 +
  Roadmap §10 reminder, but no carrier-delay rule, simulator, or
  incident type is introduced.

---

## 9. Explicit non-scope / deferrals

The following are real follow-up work, deliberately **not**
attempted in M6.1. Each is recorded so a future slice can pick it
up without re-deriving context.

- **Network CRUD routes** — `/ops/networks` (POST, GET, GET-by-id).
  Owned by M6.2.
- **Network repositories / services** — none exist yet.
- **Network seed data** — the existing `seed_demo` CLI is
  unchanged; M6.9 owns the demo dataset.
- **Supplier / warehouse / carrier / customer-zone CRUD** —
  follow-on slices after M6.2.
- **Inventory CRUD** — including update semantics for
  `quantity_on_hand`, `reorder_point`, `safety_stock`. Owned by
  M6.2 and the import slices that follow.
- **Cost-policy / SLA-policy create / update semantics** — write
  paths and their service-layer rules belong to M6.2; the
  `cost_parameters_json` shape lock is M6.7.
- **CSV import** — original Roadmap M6.3.
- **JSON import** — original Roadmap M6.4.
- **Mock webhook** — original Roadmap M6.5.
- **Stockout incident generation from inventory** — original
  Roadmap M6.6.
- **Recommendation using network context** — original Roadmap
  M6.7. The M3.4 stockout rules kernel is unchanged in M6.1.
- **`incidents.network_id` FK** — see §3 above for the deferral
  rationale.
- **Append-only / immutability triggers for configurable-twin
  tables** — the M2.10 / M3.8 / pre-M4 hardening pattern protects
  audit / governance tables; configurable-twin state is
  intentionally mutable, and triggers on the new tables would
  block operator edits before CRUD even ships.
- **Closed vocabulary for `priority_segment`** — operator needs
  are not yet known; locking it now would have to be re-opened by
  M6.7 / M6.8.
- **Closed JSON contract for `cost_parameters_json`** — owned by
  M6.7 (twin-context recommendation).
- **Frontend configuration UI** — original Roadmap M6.8.
- **Carrier-delay incident support** — deferred per ADR-007 until
  the stockout configurable-twin foundation is stable (M6.7+).

---

## 10. Recommended next slice

**`M6.2 — Network CRUD API Foundation`** — keep it deliberately
narrow.

Scope:

- Top-level `supply_networks` CRUD only.
- Add a repository + service + route layer for:
  - `POST /ops/networks` — create one network. Returns the
    persisted row plus the audit log id. Requires
    `X-Demo-User-Email` for identity attribution.
  - `GET /ops/networks` — list networks for the caller's
    organization, filtered by `is_active` and ordered
    deterministically.
  - `GET /ops/networks/{network_id}` — read one network by id.
- Every write must append exactly one `audit_logs` row with a
  closed event name (proposed: `network.created`).
- Demo identity flow follows ADR-005 + the M2.7 / M3.6b /
  M5.4.2 / M5.5.2 pattern: `X-Demo-User-Email` is required for
  writes and ignored for reads.

Out of scope for M6.2:

- **No supplier / warehouse / carrier / customer-zone CRUD.**
  Those are separate later slices.
- **No update or delete route on `/ops/networks`.** Decide the
  update / soft-delete story in a follow-up slice once write
  flows exist.
- **No CSV import.** Owned by M6.3.
- **No JSON import.** Owned by M6.4.
- **No mock webhook.** Owned by M6.5.
- **No frontend UI.** Owned by M6.8.
- **No recommendation runtime change.** The M3.4 kernel and
  M3.5 policy gate stay untouched; twin context is M6.7.
- **No `incidents.network_id` FK.** Still deferred.
- **No real LLM, no production auth, no evidence export.**

Why narrow:

- A small write surface is the cheapest way to validate the
  configurable-twin write path end-to-end (request body →
  service → repository → audit row).
- It keeps the boundary scan honest: each new route has a
  dedicated contract doc and dedicated tests, the same as M3.6b /
  M5.4.2 / M5.5.2.
- It defers the harder vocabulary / shape decisions
  (`cost_parameters_json`, `priority_segment`,
  `incidents.network_id` FK) to slices that have a forcing
  function.

---

## 11. Final status

- **M6.1 complete.**
- The original M6.1 Roadmap scope is now satisfied at the
  **schema-foundation level**.
- Configurable-twin runtime (CRUD, imports, twin-driven
  generation, twin-context recommendation, configuration UI) is
  **not** runtime-ready yet — this is the first step, not the
  whole milestone.
- **Ready for `M6.2 — Network CRUD API Foundation`** as scoped in
  §10.

---

*End of M6.1 Closeout Audit. The configurable-twin schema
foundation is locked; the next slice introduces the first write
surface against it.*
