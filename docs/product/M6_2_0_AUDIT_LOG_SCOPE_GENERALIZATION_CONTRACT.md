# M6.2.0 Audit Log Scope Generalization — Contract

**Slice:** M6.2.0 — Audit Log Scope Generalization.
**Status:** Prerequisite for **M6.2 — Network CRUD API Foundation**.
**Date:** 2026-05-04.
**Companion documents:**
[PRODUCTIZATION_BOUNDARY.md](PRODUCTIZATION_BOUNDARY.md),
[PRODUCT_ACCEPTANCE_MATRIX.md](PRODUCT_ACCEPTANCE_MATRIX.md),
[M2_CLOSEOUT_AUDIT.md](M2_CLOSEOUT_AUDIT.md),
[M5_CLOSEOUT_AUDIT.md](M5_CLOSEOUT_AUDIT.md),
[M6_1_NETWORK_TABLES_FIELD_MAPPING.md](M6_1_NETWORK_TABLES_FIELD_MAPPING.md),
[M6_1_CLOSEOUT_AUDIT.md](M6_1_CLOSEOUT_AUDIT.md),
[ADR/ADR-004-event-append-strategy.md](ADR/ADR-004-event-append-strategy.md).

---

## 1. Reason for this slice

M6.2 (Network CRUD API Foundation) requires that
`POST /ops/networks` write **exactly one audit row** with
`event_name = "network.created"`. The existing audit table is
**strictly incident-scoped**:

- [backend_ops/app/models/operations.py](../../backend_ops/app/models/operations.py)
  declares `audit_logs.incident_id` as `nullable=False` with FK
  `incidents.id` ON DELETE RESTRICT.
- [backend_ops/alembic/versions/0003_initial_ops_tables.py](../../backend_ops/alembic/versions/0003_initial_ops_tables.py)
  creates `incident_id` as `NOT NULL` with the named FK
  `fk_audit_logs_incident_id`.
- [backend_ops/app/services/audit.py](../../backend_ops/app/services/audit.py)
  required `incident_id: str` on every call site.

A network-creation audit row has no associated incident. Without
this slice, M6.2 would have to either (a) reject the audit-row
requirement of its own contract, (b) introduce a parallel
non-incident audit table, or (c) attach a fake incident id. None
of those is acceptable. M6.2.0 generalises the existing
`audit_logs` table so future non-incident product writes —
starting with `SUPPLY_NETWORK` — can be audited in the same
table without breaking the incident audit timeline or the M2.10 /
M3.8 / pre-M4 append-only triggers.

## 2. Decision

**Single generalised `audit_logs` table.** No parallel
`system_audit_logs` table is introduced.

- `audit_logs.incident_id` becomes **nullable**. The FK to
  `incidents.id` ON DELETE RESTRICT is preserved.
- New column `audit_logs.entity_type` (`String(64)`, NOT NULL,
  server default `'INCIDENT'`).
- New column `audit_logs.entity_id` (`String(64)`, nullable).
- Two new named CHECK constraints:
  - `ck_audit_logs_entity_type` — closed vocabulary
    `('INCIDENT', 'SUPPLY_NETWORK')`.
  - `ck_audit_logs_scope_consistency` — incident rows must carry
    `incident_id`; non-incident rows must carry `entity_id` and
    must have `incident_id IS NULL`.
- New composite index `ix_audit_logs_entity` on
  `(entity_type, entity_id)`.

## 3. Semantics

After this slice, every `audit_logs` row falls into one of two
shapes:

| Shape | `entity_type` | `incident_id` | `entity_id` | Used by |
|---|---|---|---|---|
| Legacy incident row (M2 → M5, written before M6.2.0) | `'INCIDENT'` (via server default) | non-NULL | NULL | Untouched by this slice. |
| New incident row (M2 → M5 services after M6.2.0) | `'INCIDENT'` | non-NULL | equal to `incident_id` | All existing M2/M3/M5 service paths via the updated `append_audit_log` helper. |
| Non-incident row (M6.2 onward, e.g. `SUPPLY_NETWORK`) | `'SUPPLY_NETWORK'` | NULL | non-NULL | Future M6.2 `network.created` writes. |

Both legacy incident rows and new incident rows pass the
scope-consistency CHECK via the first OR-branch
(`entity_type = 'INCIDENT' AND incident_id IS NOT NULL`). New
non-incident rows pass via the second OR-branch
(`entity_type <> 'INCIDENT' AND incident_id IS NULL AND
entity_id IS NOT NULL`).

The audit timeline endpoint `GET /ops/incidents/{incident_id}/audit`
continues to read by `incident_id` and is unaffected: incident
rows still populate `incident_id`, so the existing repo query
(`audit_logs_repo.list_for_incident`) returns the same rows in the
same order.

## 4. Backward compatibility

- **Existing M2/M3/M5 call sites are not rewritten.** Every
  service that currently calls `append_audit_log(session, ...,
  incident_id="inc_X", ...)` continues to work unchanged. The
  helper detects "incident_id provided, no entity_type provided"
  and writes `entity_type="INCIDENT"`, `entity_id=incident_id`
  automatically.
- **Existing audit timeline reads are unchanged.** Rows still
  carry `incident_id` for incident scope; the
  `ix_audit_logs_incident_id` index is preserved.
- **Existing append-only triggers are unchanged.** The M2.10
  `BEFORE UPDATE OR DELETE` trigger on `audit_logs` is not
  dropped or recreated. ALTER TABLE / ADD COLUMN / ADD
  CONSTRAINT statements do not fire row triggers; the migration
  performs no per-row UPDATE.
- **Existing migrations and tests stay in place.** Tests that
  inspect column subsets (`<=` checks) are unaffected. Tests
  that assert exact column sets are updated to include the two
  new columns.

## 5. Scope

This slice changes:

- `backend_ops/app/models/operations.py` — `AuditLog` model gets
  `entity_type` / `entity_id`, `incident_id` is nullable, two
  new CHECK constraints, and a composite index.
- `backend_ops/alembic/versions/0012_audit_log_scope_generalization.py`
  — new forward migration. The on-disk file name is descriptive;
  the in-file `revision` id is the shortened
  `0012_audit_log_scope_gen` (25 chars) so it fits in
  Postgres' default `alembic_version.version_num` VARCHAR(32)
  column.
- `backend_ops/app/services/audit.py` — `append_audit_log`
  accepts the new `entity_type` / `entity_id` keyword-only
  arguments, validates the closed vocabulary and the per-shape
  invariants, and remains backward-compatible for legacy
  incident-scoped callers.
- `backend_ops/app/schemas/operations.py` — `AuditLogRead` adds
  `entity_type` and `entity_id`; `incident_id` becomes optional.
- `backend_ops/tests/test_audit_scope_generalization_m6.py` —
  new model / migration / service tests.
- Existing invariant tests (`test_alembic_revisions.py`,
  `test_alembic_scaffold.py`, `test_live_db_infra.py`, the few
  on-disk version-list pins, and `test_models.py`) — head pin
  bumped, version-list extended, audit column subset extended.

## 6. Non-scope

Deliberately NOT in this slice:

- **No `/ops/networks` route.** That is M6.2.
- **No Network CRUD service or repository code.** That is M6.2.
- **No supplier / warehouse / carrier / customer-zone / inventory
  / cost-policy / SLA-policy APIs.**
- **No frontend.**
- **No CSV / JSON import or mock webhook.**
- **No recommendation / runtime change.**
- **No carrier-delay support.**
- **No evidence export.**
- **No real LLM SDK import.**
- **No production auth.**
- **No data backfill on existing `audit_logs` rows.** The
  migration writes no rows; legacy incident audit rows keep
  `entity_id IS NULL`. The CHECK accepts that.
- **No new entity-type beyond `INCIDENT` and `SUPPLY_NETWORK`.**
  Future entity types (e.g. `SUPPLIER`, `WAREHOUSE`, `CARRIER`,
  `CUSTOMER_ZONE`, `INVENTORY`, `COST_POLICY`, `SLA_POLICY`)
  are added when their CRUD slices land.
- **No Path B / C runtime import.** No L1 research-core read.
- **No bundle write.**

## 7. Migration safety

The M2.10 / M3.8 / pre-M4 hardening installs `BEFORE UPDATE OR
DELETE` triggers on `audit_logs`, `recommendations`,
`policy_decisions`, `human_decisions`, `prompt_versions`, and
`llm_call_logs`. These triggers fire **only on row UPDATE or
DELETE**, never on schema-level `ALTER TABLE`, `ADD COLUMN`, or
`ADD CONSTRAINT` statements. The 0012 migration performs only:

- `ALTER TABLE audit_logs ALTER COLUMN incident_id DROP NOT NULL;`
- `ALTER TABLE audit_logs ADD COLUMN entity_type VARCHAR(64) NOT
  NULL DEFAULT 'INCIDENT';` — Postgres 11+ stores the default in
  `pg_catalog` without rewriting existing rows, so no per-row
  UPDATE fires.
- `ALTER TABLE audit_logs ADD COLUMN entity_id VARCHAR(64);`
- Two `ALTER TABLE … ADD CONSTRAINT … CHECK (…)` statements.
- One `CREATE INDEX` for the composite `(entity_type, entity_id)`
  scan.

None of those statements drives a per-row UPDATE, so the M2.10
trigger is **not** affected and remains in force. A live test
(`test_live_db_infra.py::test_live_audit_logs_update_is_rejected_by_trigger`
and the matching DELETE test) re-asserts trigger behavior after
`alembic upgrade head` reaches the new revision.

The migration writes no audit rows. The first non-incident audit
row (e.g. `network.created`) is written by **M6.2 only**.

## 8. Downgrade

`downgrade()` reverses the upgrade in safe order:

1. Drop the composite `ix_audit_logs_entity` index.
2. Drop `ck_audit_logs_scope_consistency`.
3. Drop `ck_audit_logs_entity_type`.
4. Drop `entity_id`.
5. Drop `entity_type`.
6. Restore `audit_logs.incident_id` NOT NULL.

Step 6 will fail if a downstream slice has written rows with
`incident_id IS NULL` (i.e. any `SUPPLY_NETWORK`-scoped audit row
created by M6.2 or later). The migration **does not silently
delete** such rows — the operator must remove or remap them
before attempting a downgrade. This is documented in the
migration's downgrade docstring.

## 9. Deferred

- **Actual `network.created` audit-row write** — M6.2.
- **Network audit read views** (e.g.
  `GET /ops/networks/{id}/audit`) — deferred until a future
  slice owns the network audit read surface.
- **Closed entity-type expansion** — additional configurable-twin
  audit scopes (e.g. `SUPPLIER`, `WAREHOUSE`) are added by the
  CRUD slices that introduce them.
- **`incidents.network_id` FK** — still deferred per
  [M6_1_NETWORK_TABLES_FIELD_MAPPING.md](M6_1_NETWORK_TABLES_FIELD_MAPPING.md)
  §4.

## 10. Test coverage in this slice

| Test file | What it locks |
|---|---|
| `test_audit_scope_generalization_m6.py` (new) | (1) `AuditLog.incident_id` is nullable on the model. (2) `audit_logs` table carries `entity_type` and `entity_id` columns. (3) `ck_audit_logs_entity_type` + `ck_audit_logs_scope_consistency` exist as named CHECK constraints on the model. (4) `append_audit_log(incident_id=...)` continues to write `entity_type='INCIDENT'` and `entity_id=incident_id` (legacy compatibility). (5) `append_audit_log(entity_type='SUPPLY_NETWORK', entity_id=...)` writes a non-incident row with `incident_id IS None`. (6) Invalid `entity_type` raises `ValueError`. (7) `entity_type='SUPPLY_NETWORK'` plus `incident_id` raises. (8) `entity_type='SUPPLY_NETWORK'` without `entity_id` raises. (9) Default-arg call without any scope raises (caught early). (10) Audit service does not call `commit()` / `rollback()`. |
| `test_alembic_revisions.py` (extended) | New head `0012_audit_log_scope_gen`; chain includes the new revision; down-revision pointer is `0011_network_tables`; per-revision-content scan for `0012_audit_log_scope_generalization.py` confirms exactly one ALTER TABLE / ADD COLUMN scope, the named CHECKs, and the composite index. The pre-M6.1 revision parametrize matrix does not include `0012`. |
| `test_alembic_scaffold.py` (extended) | On-disk version-list pin includes `0012_audit_log_scope_generalization.py`. |
| `test_models.py` (extended) | `audit_logs` column-subset assertion now also covers `entity_type` and `entity_id`; `incident_id` nullable assertion is added. |
| `test_live_db_infra.py` (extended) | Expected head is `0012_audit_log_scope_gen`; the M2.10 / M3.8 / pre-M4 trigger tests continue to pass against the new schema; existing M5 supervised-loop trigger tests continue to pass. |

## 11. Route surface

This slice adds **zero routes**. The `/ops` route surface stays at
the **same 11 path-method entries** that closed M5 and M6.1.

## 12. Final position

After M6.2.0, the audit table is general enough to record both
incident-scoped and (eventually) entity-scoped product writes
without breaking any existing contract. M6.2 (Network CRUD API
Foundation) can now write `network.created` rows by passing
`entity_type="SUPPLY_NETWORK"` and `entity_id=<network_id>` to
`append_audit_log`.

---

*End of M6.2.0 Audit Log Scope Generalization Contract. The
audit table is generalised; the actual `network.created` write
lands in M6.2.*
