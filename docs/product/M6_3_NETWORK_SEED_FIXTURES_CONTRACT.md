# M6.3 Network Seed Data + Readiness Fixtures — Contract

**Slice:** M6.3 — Network Seed Data + Readiness Fixtures.
**Status:** Seed / readiness fixture data only.
**Scope shape:** No new HTTP route, no new migration, no new
runtime behavior; the existing M5 supervised stockout loop and
the M6.2 supply-network API surface stay exactly as they were.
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
[M6_2_CLOSEOUT_AUDIT.md](M6_2_CLOSEOUT_AUDIT.md),
[ADR/ADR-003-database-layer-strategy.md](ADR/ADR-003-database-layer-strategy.md),
[ADR/ADR-005-demo-identity-strategy.md](ADR/ADR-005-demo-identity-strategy.md),
[ADR/ADR-007-demo-incident-strategy.md](ADR/ADR-007-demo-incident-strategy.md).

---

## 1. Reason for this slice

The M6.2 closeout (§10) recommended a deliberately narrow seed
slice as the next step — not another API surface — so that:

- A reviewer or contributor running `python3 -m backend_ops.scripts.seed_demo`
  from a fresh checkout sees the configurable-twin schema
  populated alongside the existing M1–M5 stockout demo.
- A future M6.6 stockout-generation slice has deterministic
  inventory and warehouses to reason against.
- A future M6.7 twin-context recommendation slice has
  deterministic cost / SLA policies to consume.
- A future M6.2.x supplier / warehouse / carrier CRUD slice
  inherits a real configurable twin to mutate, not an empty one.

M6.3 ships only the data. It writes nothing to incidents, does
not touch the recommendation kernel, and adds no new HTTP route.

## 2. Decision

Use the existing seed style (deterministic IDs, fixed timestamps,
`session.merge()` upserts, returned count summary). Add one
deterministic supply network for the existing demo organization,
plus minimal child rows across all seven configurable-twin tables.

## 3. What is seeded

All rows are scoped to the existing demo organization
`org_demo_control_tower` and the new demo network
`net_demo_stockout`. Child-row IDs are deterministic and unique.

| Table | Count | Rows |
|---|---|---|
| `supply_networks` | 1 | `net_demo_stockout` ("Demo Stockout Network", `is_active=true`) |
| `suppliers` | 2 | `sup_demo_primary` (`SUP_PRIMARY`), `sup_demo_backup` (`SUP_BACKUP`) |
| `warehouses` | 2 | `wh_demo_east` (`WH_EAST`), `wh_demo_west` (`WH_WEST`) |
| `carriers` | 2 | `car_demo_standard` (`CAR_STANDARD`), `car_demo_expedite` (`CAR_EXPEDITE`) |
| `customer_zones` | 2 | `zone_demo_urban` (`ZONE_URBAN`, `priority_segment=STANDARD`), `zone_demo_priority` (`ZONE_PRIORITY`, `priority_segment=PRIORITY`) |
| `inventory` | 2 | `inv_demo_east_low` — `SKU_DEMO_LOW` at `wh_demo_east` (low stock); `inv_demo_west_healthy` — `SKU_DEMO_HEALTHY` at `wh_demo_west` (healthy stock) |
| `cost_policies` | 4 | One row per closed v0.1 `action_type` — `EXPEDITE`, `TRANSFER`, `COMPENSATE`, `NO_ACTION` |
| `sla_policies` | 2 | Zone-scoped `sla_demo_priority_zone` (`PRIORITY` segment, `target_hours=4`); global `sla_demo_global_standard` (`STANDARD`, `target_hours=24`, `customer_zone_id=NULL`) |

All numeric fields satisfy the M6.1 CHECK constraints
(non-negative `quantity_on_hand`, `reorder_point`, `safety_stock`,
`capacity_units`, `lead_time_days`, `avg_delay_hours`,
`target_hours`; `reliability_score` in `[0, 1]`). Every FK points
at a row also created by this seed; nothing references rows that
do not yet exist.

`cost_policies.cost_parameters_json` carries simple deterministic
numeric values (e.g. `{"per_unit": 5.0, "flat_fee": 50.0}`). The
final closed JSON contract for `cost_parameters_json` is **not**
locked here; it lands with M6.7 once twin-context recommendation
actually consumes the values. Keeping the shape permissive in
M6.3 avoids re-locking it once the consumer arrives.

## 4. Why incidents are not linked to the network yet

Per the M6.1 closeout (§3) and the M6.2 closeout (§9), the
`incidents.network_id` FK and any backfill of seeded incidents
are **deferred**. M6.3 honours that decision:

- Existing M1–M5 seeded incident IDs and event IDs are unchanged.
- `incidents.network_id` continues to be `None` for every seeded
  incident.
- No new audit row is written for the seeded network rows
  themselves — the existing `incident.seeded` audit name is
  incident-scoped, and M6.2's `network.created` is reserved for
  operator-driven HTTP creates (not seed writes).

Linking seeded incidents to the network is a follow-on slice with
its own contract; doing it here would either (a) require a FK
backfill plus a migration this slice deliberately avoids, or (b)
quietly couple the seeded stockout demo to the configurable-twin
state before the M6.6 / M6.7 slices that should drive that
coupling.

## 5. Why no child APIs are added yet

M6.2 was deliberately scoped to top-level `supply_networks` only
so the first configurable-twin write surface had a small,
demonstrably-tested blast radius. Child-resource CRUD (`suppliers`,
`warehouses`, `carriers`, `customer_zones`, `inventory`,
`cost_policies`, `sla_policies`) is real product surface that
deserves its own slices — each adds a router, repository, service,
schemas, audit event, route-surface invariant updates across
~21 mirror tests, and a contract doc. Bundling them into M6.3
would be a multi-slice change, not a "narrow seed-first" slice.

## 6. Why no stockout generation happens yet

Stockout generation from inventory is original Roadmap M6.6 — a
real product slice that needs:

- A deterministic mapping from `(warehouse_id, sku, quantity_on_hand,
  reorder_point, safety_stock)` to a synthetic stockout incident.
- A clear ownership story for who triggers generation (CLI,
  scheduled job, mock webhook, operator-driven endpoint?).
- An audit-event-name decision (`incident.generated_from_twin`?
  reuse `incident.seeded`?).

M6.3 just provides the **data** that M6.6 will eventually consume.
The new low-stock fixture (`SKU_DEMO_LOW` at `wh_demo_east`,
`quantity_on_hand=5`, `reorder_point=20`) is intentionally below
the reorder point so a future M6.6 slice has a deterministic
"this should generate a stockout" candidate.

## 7. Why no recommendation network context happens yet

Twin-context recommendation is original Roadmap M6.7. The M3.4
stockout rules kernel and the M3.5 policy gate are unchanged in
M6.3; they continue to operate on the synthetic incident payload
exactly as they did at the M5 closeout. M6.7 will add the
twin-context branch (cost-policy lookup, SLA-policy lookup,
inventory join) — at which point the seeded `cost_policies` and
`sla_policies` rows become real inputs.

Until then, the seed-only fixture is intentionally inert at the
recommendation layer. A live demo today still drives the M5
supervised stockout loop end-to-end without consulting the
configurable twin.

## 8. Explicit non-scope

This slice deliberately does NOT add:

- **No CSV import** (original Roadmap M6.3 alternative was an
  API-first split; this slice picks the seed-first path).
- **No JSON import** (original Roadmap M6.4).
- **No mock webhook** (original Roadmap M6.5).
- **No twin-driven incident generation** (original Roadmap M6.6).
- **No recommendation logic change.** No twin-context branch in
  the M3.4 kernel.
- **No frontend UI** (original Roadmap M6.8).
- **No carrier-delay incident type** (deferred per ADR-007).
- **No real LLM** — no SDK import, no API key, no provider config.
- **No production auth** — demo identity continues via the seeded
  `X-Demo-User-Email` header (ADR-005).
- **No evidence-export route, no bundle write.** M7 territory.
- **No L1 research-core read or import or write.** No reference
  to `data/cases/`, `evaluation.py`, `src/evaluation.py`,
  `action_code_mapper.py`, or `src/action_code_mapper.py`.
- **No new migration.** The Alembic head remains
  `0012_audit_log_scope_gen` (M6.2.0). The configurable-twin
  tables themselves were created by `0011_network_tables`
  (M6.1).
- **No new HTTP route.** The `/ops` route surface remains the
  exact 14-route shape that closed M6.2.
- **No PUT, no PATCH, no DELETE** anywhere on `/ops`.
- **No supplier / warehouse / carrier / customer-zone / inventory
  / cost-policy / SLA-policy CRUD.**
- **No `incidents.network_id` backfill.** Seeded incidents stay
  exactly as M5 left them.
- **No new audit row written by the seed for non-incident rows.**
  M6.2's `network.created` is reserved for the HTTP create path;
  applying it inside the seed would muddy the boundary between
  "operator did this" and "seed dropped fixtures into the demo
  org".

## 9. Expected live DB validation story

`backend_ops/tests/test_live_db_infra.py` runs `alembic downgrade
base` + `upgrade head` (reaches `0012_audit_log_scope_gen`),
then runs the seed CLI twice and re-asserts the row counts match
the M6.3 expectations. After M6.3 the expected counts include:

```
EXPECTED_SEED_COUNTS = {
    "organizations":   1,
    "roles":           3,
    "users":           3,
    "incidents":       6,
    "events":          6,
    "audit_logs":      6,
    "human_decisions": 0,
    "prompt_versions": 1,
    # M6.3 additions:
    "supply_networks": 1,
    "suppliers":       2,
    "warehouses":      2,
    "carriers":        2,
    "customer_zones":  2,
    "inventory":       2,
    "cost_policies":   4,
    "sla_policies":    2,
}
```

Idempotency: re-running the seed CLI a second time produces the
same counts (no duplicates, no errors). All FKs resolve because
`seed_database` flushes parents before children. The M2.10 / M3.8
/ pre-M4 / M6.2.0 append-only triggers continue to reject
UPDATE / DELETE on the audit / governance tables; M6.3 writes
neither.

## 10. Test coverage

| Test file | What it locks |
|---|---|
| `test_network_seed_m6.py` (new) | (1) `build_seed_objects()` returns exactly one `SupplyNetwork` and the documented child counts; (2) every child FK references the seeded `net_demo_stockout` network; inventory FKs reference the seeded warehouses; the SLA-policy row that targets a zone references a seeded `customer_zones` row; (3) deterministic IDs are unique across the entire seed set (incident / event / audit IDs included); (4) `inventory` includes both `SKU_DEMO_LOW` and `SKU_DEMO_HEALTHY`; (5) `cost_policies` covers all four closed v0.1 action types; (6) `sla_policies` includes at least one zone-scoped row and one global row; (7) seed data text contains no `data/cases`, `evaluation.py`, `action_code_mapper`, real LLM provider names, or bundle paths; (8) re-running the seed against a stub session produces exactly the same merge-call set on the new tables; (9) seeded incidents continue to have `network_id IS None` (M6.3 does not link them). |
| `test_seed_data.py` (extended) | The summary-shape assertion includes the eight new keys; `test_seed_database_merges_each_model_class` parametrises the new model classes; the parents-before-children ordering pin admits the new `flush()` between supply-networks and child fixtures. |
| `test_seed_script_boundary.py` (unchanged) | The `_FORBIDDEN_TOP_LEVELS` import scan remains unchanged; the new constants in `demo_seed.py` add no forbidden imports. |
| `test_live_db_infra.py` (extended) | `EXPECTED_SEED_COUNTS` includes the new keys; an explicit assertion confirms the seeded `net_demo_stockout` row is present after seed; an explicit assertion confirms `incidents.network_id` remains NULL for every seeded incident (M6.3 invariant). |

## 11. Boundary result

After M6.3 every product boundary set in earlier closeouts still
holds:

- **B5 `backend/` GET-only** — verified by the existing route
  scan.
- **`frontend/`, `frontend_ops/`** — untouched.
- **`bundles/`, `tools/bundler/`** — untouched.
- **L1 research core isolation** — untouched. The seed module
  imports nothing from `evaluation`, `action_code_mapper`,
  `data`, `src`, `scripts`, `tools`. The boundary tests in
  `test_seed_script_boundary.py` continue to pass.
- **No Path B / C runtime import.**
- **No real LLM SDK import.**
- **No production auth.**
- **No carrier-delay support.**
- **No evidence-export route.**
- **No new HTTP route.** `/ops` route surface remains 14
  entries; no PUT / PATCH / DELETE.
- **No new migration.** Alembic head remains
  `0012_audit_log_scope_gen`.

---

*End of M6.3 Network Seed Data + Readiness Fixtures contract.
The configurable twin is now deterministically populated; the
next slice can either (a) generate stockouts from inventory
(M6.6), (b) wire twin context into recommendation (M6.7), or
(c) start child-resource CRUD.*
