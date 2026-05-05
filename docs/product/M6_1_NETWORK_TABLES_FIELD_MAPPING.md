# M6.1 Network Tables — Field Mapping & Contract

**Slice:** M6.1 — Network Tables Foundation.
**Status:** DB persistence schema only.
**Date:** 2026-05-04.
**Source of truth:**
- RFC §10.2 — Configurable Twin Tables.
- RFC §12 — Configurable Twin user-configurable objects.
- Roadmap v1.1 §9 — Milestone 6 / M6.1 Network Tables.
- [PRODUCTIZATION_BOUNDARY.md](PRODUCTIZATION_BOUNDARY.md).
- [PRODUCT_ACCEPTANCE_MATRIX.md](PRODUCT_ACCEPTANCE_MATRIX.md).
- [ADR/ADR-003-database-layer-strategy.md](ADR/ADR-003-database-layer-strategy.md).
- [ADR/ADR-004-event-append-strategy.md](ADR/ADR-004-event-append-strategy.md).
- [ADR/ADR-005-demo-identity-strategy.md](ADR/ADR-005-demo-identity-strategy.md).
- [ADR/ADR-007-demo-incident-strategy.md](ADR/ADR-007-demo-incident-strategy.md).
- [PRODUCTIZATION_ROADMAP_ADDENDUM_M6_0.md](PRODUCTIZATION_ROADMAP_ADDENDUM_M6_0.md).
- [M6_0_DEMO_READINESS_CLOSEOUT.md](M6_0_DEMO_READINESS_CLOSEOUT.md).
- [M5_CLOSEOUT_AUDIT.md](M5_CLOSEOUT_AUDIT.md).

---

## 1. Scope

What this slice adds:

- SQLAlchemy 2.0 typed models in `backend_ops/app/models/network.py`
  for the eight configurable-twin tables.
- One Alembic migration,
  `backend_ops/alembic/versions/0011_network_tables.py`.
- Pydantic v2 read schemas in
  `backend_ops/app/schemas/network.py` (`SupplyNetworkRead`,
  `SupplierRead`, `WarehouseRead`, `CarrierRead`,
  `CustomerZoneRead`, `InventoryRead`, `CostPolicyRead`,
  `SlaPolicyRead`).
- Per-table tests under `backend_ops/tests/`.
- Updates to existing invariant tests so the new tables are
  admitted by the metadata / Alembic-chain pins.

After this slice the Alembic head is `0011_network_tables` and
`Base.metadata` carries the eight new tables alongside the M1–M5
tables.

## 2. Explicit non-scope

This slice deliberately does **not** add:

- CRUD routes (`/ops/networks` etc.) — original Roadmap M6.2.
- CSV import — original Roadmap M6.3.
- JSON import — original Roadmap M6.4.
- Mock webhook — original Roadmap M6.5.
- Twin-driven incident generation — original Roadmap M6.6.
- Twin-context recommendation kernel update — original Roadmap M6.7.
- Frontend UI — original Roadmap M6.8.
- Seeded network data — original Roadmap M6.9 (the seed CLI is
  unchanged in M6.1; no `supply_networks` row is created at seed
  time).
- Carrier-delay incident type — deferred per ADR-007 until the
  stockout configurable-twin foundation is stable.
- Real LLM provider, API key, or SDK import.
- Production authentication.
- DB-level append-only / immutability triggers on the new tables.
  Configurable-twin state is intentionally mutable; the M2.10 /
  M3.8 / pre-M4 hardening pattern protects audit / governance
  tables, not twin state.
- Any L1 research-core read, import, or write. The new module set
  imports nothing from `backend/`, `src/`, `tools/`, `data/`,
  `evaluation.py`, `src/evaluation.py`, `action_code_mapper.py`,
  or `src/action_code_mapper.py`.

The 11-route `/ops` surface is unchanged.

## 3. Why `inventory` is part of M6.1

RFC §10.2 lists the configurable twin tables as `supply_networks`,
`suppliers`, `warehouses`, `carriers`, `customer_zones`,
`cost_policies`, `sla_policies`. RFC §12 names inventory as a
user-configurable object and uses inventory CSV input as the
example for the configurable twin. Roadmap v1.1 M6.1 also names
inventory in the schema foundation list.

Adding `inventory` in this slice is therefore part of the
configurable-twin **schema foundation**, not domain expansion
beyond stockout. Without `inventory` the stockout sandbox cannot
represent on-hand quantities, reorder points, or safety stock —
the very inputs the M3.4 stockout rules kernel is supposed to read
once M6.7 wires twin context into recommendation. RFC wins for
*what*; Roadmap wins for *how / when*; the two agree here.

## 4. `supply_networks` and the existing `incidents.network_id`

`incidents.network_id` was added in M1.6 as a forward-reference
column (nullable, no FK) so that future configurable-twin work
could attach incidents to a network without an M1 migration.
`supply_networks.id` is the natural FK target.

This slice does **not** add the FK from `incidents.network_id` to
`supply_networks.id`. Reasons:

- The existing seeded incidents have `network_id = NULL`. A
  conservative FK addition is fine, but adding the FK is a
  separate decision point that affects M6.6 (twin-driven incident
  generation) and any backfill story.
- M6.1 is schema-foundation-only. Mutating the `incidents` table
  belongs in the slice that decides how incidents bind to the
  configurable twin (M6.6 generation, or a dedicated "wire
  incidents to networks" slice).
- The `incidents` model and migration are intentionally
  unchanged. Tests that pin the M1.6 schema continue to pass.

The FK can be added in a future slice; this is recorded as a
deferred follow-up here.

## 5. Truth-type and storage boundary

- **GovernanceTruth, HumanSignedDecision, EffectiveDecision,
  ObservedOutcome, OracleTruth** — unchanged. The new tables are
  **configurable-twin state**, not truth records. Adding a
  network row does not produce a recommendation, sign a human
  decision, execute an action, record an outcome, or write to
  `data/cases/`.
- **`audit_logs`** — unchanged. The new schema does not insert
  audit rows in M6.1; that responsibility belongs to the M6.2 CRUD
  slice when an operator writes to the configurable twin.
- **Bundles vs Postgres** — unchanged. Configurable-twin rows live
  in Postgres alongside operations state. Bundles remain evidence
  packages and are not touched.
- **L1 research core isolation** — unchanged. No model, schema,
  migration, or test in this slice imports from
  `evaluation.py`, `src/evaluation.py`, `action_code_mapper.py`,
  `src/action_code_mapper.py`, `data/cases/`, or any Path B / C
  runtime.

## 6. Read schemas only — write schemas deferred

Pydantic write/create schemas are intentionally **not** introduced
in M6.1. The reasons:

- M6.1 is schema-foundation only. There is no HTTP route in this
  slice that would consume a request body.
- M6.2 (CRUD) is the natural owner of the create/update request
  shapes. Pre-defining them now would either:
  (a) lock decisions M6.2 wants to make, or
  (b) ship dead schemas that the test suite has to keep alive.
- The existing M5 schemas for action / outcome shipped their write
  shapes alongside the matching route slice (M5.4.2 / M5.5.2).
  Following the same pattern keeps the schema module honest:
  every write schema in `backend_ops/app/schemas/` corresponds to
  a route that consumes it.

The `*Read` schemas are fully realised so future read endpoints,
or repositories that return ORM rows for downstream services, can
already validate output shapes via `model_validate(row)` once they
land.

## 7. FK delete behaviour

All FKs in this slice use `ON DELETE RESTRICT`:

| Child FK column | Target | Reason |
|---|---|---|
| `supply_networks.organization_id` | `organizations.id` | Deleting an org while networks still reference it would silently strand twin state. RESTRICT forces an explicit clean-up sequence. |
| `suppliers.network_id` | `supply_networks.id` | Twin row referencing a network must outlive its parent only via explicit deletion. |
| `warehouses.network_id` | `supply_networks.id` | Same. |
| `carriers.network_id` | `supply_networks.id` | Same. |
| `customer_zones.network_id` | `supply_networks.id` | Same. |
| `inventory.network_id` | `supply_networks.id` | Same. |
| `inventory.warehouse_id` | `warehouses.id` | Inventory rows must outlive the warehouse only via explicit deletion. |
| `cost_policies.network_id` | `supply_networks.id` | Policy rows must outlive the network only via explicit deletion. |
| `sla_policies.network_id` | `supply_networks.id` | Same. |
| `sla_policies.customer_zone_id` | `customer_zones.id` | Nullable FK; when set, deletion of the zone must be explicit. |

No model in this slice opts into ORM-level `delete` or
`delete-orphan` cascade. The configurable-twin write story (M6.2
and the import slices) will decide what update / delete
operations the Operator Console exposes; until then, RESTRICT
keeps the foundation strict.

## 8. Per-table mapping

Column-level rationale for each new table.

### 8.1 `supply_networks`

| Column | Type | Nullability | Default | Constraint | Source / Why |
|---|---|---|---|---|---|
| `id` | `String(64)` | NOT NULL | — | PK | Project-wide id shape. |
| `organization_id` | `String(64)` | NOT NULL | — | FK -> `organizations.id` ON DELETE RESTRICT, index `ix_supply_networks_organization_id` | RFC §10.2; multi-tenant marker per Roadmap M6.1. |
| `name` | `String(255)` | NOT NULL | — | unique with `organization_id` (`uq_supply_networks_organization_id_name`) | RFC §10.2 / Roadmap M6.1 — operator-facing label. |
| `description` | `String(500)` | NULL | — | — | Optional descriptive text. |
| `is_active` | `Boolean` | NOT NULL | `true` (server) | — | Operator can deactivate without deleting; matches `users.is_active` server-default convention. |
| `created_at` | `DateTime(tz)` | NOT NULL | `CURRENT_TIMESTAMP` | — | Audit-friendly. |
| `updated_at` | `DateTime(tz)` | NOT NULL | `CURRENT_TIMESTAMP` | — | Configurable-twin state is mutable; updated on writes by future M6.2 service. |

### 8.2 `suppliers`

| Column | Type | Nullability | Default | Constraint | Source / Why |
|---|---|---|---|---|---|
| `id` | `String(64)` | NOT NULL | — | PK | — |
| `network_id` | `String(64)` | NOT NULL | — | FK -> `supply_networks.id` ON DELETE RESTRICT, index `ix_suppliers_network_id` | RFC §10.2. |
| `supplier_code` | `String(64)` | NOT NULL | — | unique with `network_id` (`uq_suppliers_network_id_supplier_code`) | Operator-facing code; per-network unique. |
| `name` | `String(255)` | NOT NULL | — | — | — |
| `region` | `String(128)` | NULL | — | — | Geographic context. |
| `lead_time_days` | `Float` | NULL | — | CHECK `IS NULL OR >= 0` (`ck_suppliers_lead_time_days_non_negative`) | Negative lead time is non-physical. |
| `reliability_score` | `Float` | NULL | — | CHECK `IS NULL OR (>= 0 AND <= 1)` (`ck_suppliers_reliability_score_unit_interval`) | Score is a probability-like value in [0,1]. |
| `created_at` | `DateTime(tz)` | NOT NULL | `CURRENT_TIMESTAMP` | — | — |

### 8.3 `warehouses`

| Column | Type | Nullability | Default | Constraint | Source / Why |
|---|---|---|---|---|---|
| `id` | `String(64)` | NOT NULL | — | PK | — |
| `network_id` | `String(64)` | NOT NULL | — | FK -> `supply_networks.id` ON DELETE RESTRICT, index `ix_warehouses_network_id` | RFC §10.2. |
| `warehouse_code` | `String(64)` | NOT NULL | — | unique with `network_id` (`uq_warehouses_network_id_warehouse_code`) | Operator-facing code; per-network unique. |
| `name` | `String(255)` | NOT NULL | — | — | — |
| `region` | `String(128)` | NULL | — | — | — |
| `capacity_units` | `Float` | NULL | — | CHECK `IS NULL OR >= 0` (`ck_warehouses_capacity_units_non_negative`) | Negative capacity is non-physical. |
| `created_at` | `DateTime(tz)` | NOT NULL | `CURRENT_TIMESTAMP` | — | — |

### 8.4 `carriers`

| Column | Type | Nullability | Default | Constraint | Source / Why |
|---|---|---|---|---|---|
| `id` | `String(64)` | NOT NULL | — | PK | — |
| `network_id` | `String(64)` | NOT NULL | — | FK -> `supply_networks.id` ON DELETE RESTRICT, index `ix_carriers_network_id` | RFC §10.2 + Roadmap M6.1 note (carriers must exist even though carrier-delay incidents are deferred). |
| `carrier_code` | `String(64)` | NOT NULL | — | unique with `network_id` (`uq_carriers_network_id_carrier_code`) | Operator-facing code; per-network unique. |
| `name` | `String(255)` | NOT NULL | — | — | — |
| `service_level` | `String(64)` | NULL | — | — | Free-form for v0.1. |
| `reliability_score` | `Float` | NULL | — | CHECK `IS NULL OR (>= 0 AND <= 1)` (`ck_carriers_reliability_score_unit_interval`) | Probability-like value. |
| `avg_delay_hours` | `Float` | NULL | — | CHECK `IS NULL OR >= 0` (`ck_carriers_avg_delay_hours_non_negative`) | Negative delay is non-physical. |
| `created_at` | `DateTime(tz)` | NOT NULL | `CURRENT_TIMESTAMP` | — | — |

### 8.5 `customer_zones`

| Column | Type | Nullability | Default | Constraint | Source / Why |
|---|---|---|---|---|---|
| `id` | `String(64)` | NOT NULL | — | PK | — |
| `network_id` | `String(64)` | NOT NULL | — | FK -> `supply_networks.id` ON DELETE RESTRICT, index `ix_customer_zones_network_id` | RFC §10.2. |
| `zone_code` | `String(64)` | NOT NULL | — | unique with `network_id` (`uq_customer_zones_network_id_zone_code`) | Operator-facing code; per-network unique. |
| `name` | `String(255)` | NOT NULL | — | — | — |
| `region` | `String(128)` | NULL | — | — | — |
| `priority_segment` | `String(64)` | NULL | — | — | Operator-defined segmentation; closed vocabulary deferred. |
| `created_at` | `DateTime(tz)` | NOT NULL | `CURRENT_TIMESTAMP` | — | — |

### 8.6 `inventory`

| Column | Type | Nullability | Default | Constraint | Source / Why |
|---|---|---|---|---|---|
| `id` | `String(64)` | NOT NULL | — | PK | — |
| `network_id` | `String(64)` | NOT NULL | — | FK -> `supply_networks.id` ON DELETE RESTRICT, index `ix_inventory_network_id` | RFC §12 + Roadmap M6.1. |
| `warehouse_id` | `String(64)` | NOT NULL | — | FK -> `warehouses.id` ON DELETE RESTRICT, index `ix_inventory_warehouse_id` | Inventory belongs to a warehouse. |
| `sku` | `String(64)` | NOT NULL | — | unique with `warehouse_id` (`uq_inventory_warehouse_id_sku`) | One row per SKU per warehouse. |
| `quantity_on_hand` | `Float` | NOT NULL | — | CHECK `>= 0` (`ck_inventory_quantity_on_hand_non_negative`) | Negative stock is non-physical. |
| `reorder_point` | `Float` | NULL | — | CHECK `IS NULL OR >= 0` (`ck_inventory_reorder_point_non_negative`) | Operator-defined threshold. |
| `safety_stock` | `Float` | NULL | — | CHECK `IS NULL OR >= 0` (`ck_inventory_safety_stock_non_negative`) | Operator-defined buffer. |
| `created_at` | `DateTime(tz)` | NOT NULL | `CURRENT_TIMESTAMP` | — | — |
| `updated_at` | `DateTime(tz)` | NOT NULL | `CURRENT_TIMESTAMP` | — | Inventory is the most-mutated configurable-twin row; the column exists from day one so M6.2 / M6.3 services can stamp updates. |

### 8.7 `cost_policies`

| Column | Type | Nullability | Default | Constraint | Source / Why |
|---|---|---|---|---|---|
| `id` | `String(64)` | NOT NULL | — | PK | — |
| `network_id` | `String(64)` | NOT NULL | — | FK -> `supply_networks.id` ON DELETE RESTRICT, index `ix_cost_policies_network_id` | RFC §10.2. |
| `policy_name` | `String(255)` | NOT NULL | — | unique with `(network_id, action_type)` (`uq_cost_policies_network_id_policy_name_action_type`) | One named policy per action_type per network. |
| `action_type` | `String(32)` | NOT NULL | — | CHECK in `EXPEDITE,TRANSFER,COMPENSATE,NO_ACTION` (`ck_cost_policies_action_type`) | Closed v0.1 vocabulary — same set as `human_decisions.selected_action_type` and `action_attempts.action_type`. |
| `cost_parameters_json` | `JSONB` | NOT NULL | — | — | Free-form parameters for the cost rule (`per_unit`, `flat_fee`, etc.). M6.7 will define the closed shape; M6.1 keeps it open. |
| `created_at` | `DateTime(tz)` | NOT NULL | `CURRENT_TIMESTAMP` | — | — |

### 8.8 `sla_policies`

| Column | Type | Nullability | Default | Constraint | Source / Why |
|---|---|---|---|---|---|
| `id` | `String(64)` | NOT NULL | — | PK | — |
| `network_id` | `String(64)` | NOT NULL | — | FK -> `supply_networks.id` ON DELETE RESTRICT, index `ix_sla_policies_network_id` | RFC §10.2. |
| `policy_name` | `String(255)` | NOT NULL | — | unique with `network_id` (`uq_sla_policies_network_id_policy_name`) | — |
| `customer_zone_id` | `String(64)` | NULL | — | FK -> `customer_zones.id` ON DELETE RESTRICT, index `ix_sla_policies_customer_zone_id` | Optional zone binding; null = global. |
| `priority_segment` | `String(64)` | NULL | — | — | Operator-defined; closed vocabulary deferred. |
| `target_hours` | `Float` | NOT NULL | — | CHECK `>= 0` (`ck_sla_policies_target_hours_non_negative`) | Negative SLA target is non-physical. |
| `created_at` | `DateTime(tz)` | NOT NULL | `CURRENT_TIMESTAMP` | — | — |

## 9. Deferrals & follow-ups

- **FK on `incidents.network_id`** — deferred (see §4 above). A
  later slice that decides the incident-to-network binding story
  may add `ALTER TABLE incidents ADD CONSTRAINT
  fk_incidents_network_id ...` and migrate seeded incidents.
- **DB-level append-only triggers** — deferred. Twin state is
  mutable; any future immutability decision (e.g. on
  `cost_policies` or `sla_policies`) is its own slice.
- **Closed `priority_segment` vocabulary** — deferred. Operator
  needs are not yet known; locking a vocabulary today would have
  to be re-opened by M6.7 / M6.8.
- **Closed `cost_parameters_json` shape** — deferred to M6.7
  (twin-context recommendation). M6.1 is intentionally permissive
  so M6.3 / M6.4 imports can carry whatever the operator
  validates.
- **Pydantic write/create schemas** — deferred to M6.2 (network
  CRUD). See §6 above.
- **Network seed data** — deferred to M6.9. The existing
  `seed_demo` CLI is unchanged; running it after M6.1 still
  produces the same rows it did at the M5 closeout.

---

*End of M6.1 Network Tables Field Mapping. The configurable-twin
schema foundation is now persisted; CRUD, imports, and
twin-context recommendation are independent later slices.*
