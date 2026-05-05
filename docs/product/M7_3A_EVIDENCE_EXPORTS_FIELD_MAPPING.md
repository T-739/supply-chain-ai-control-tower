# M7.3a `evidence_exports` Field Mapping

**Slice:** M7.3a — `evidence_exports` Persistence.
**Status:** Persistence-only. **No HTTP route, no exporter
composition, no bundle write, no audit-log append, no frontend
wiring, no B5 change.**
**Date:** 2026-05-05.
**Companion documents:**
[PRODUCT_EVIDENCE_EXPORT_CONTRACT.md](PRODUCT_EVIDENCE_EXPORT_CONTRACT.md)
(M7.1 contract — DB → bundle mapping, B5 compatibility
posture);
[PRODUCTIZATION_BOUNDARY.md](PRODUCTIZATION_BOUNDARY.md)
(B5 GET-only, Postgres ≠ bundle, ObservedOutcome ≠ OracleTruth);
[PRODUCT_ACCEPTANCE_MATRIX.md](PRODUCT_ACCEPTANCE_MATRIX.md);
[PRODUCTIZATION_ROADMAP_v1_1.md](../PRODUCTIZATION_ROADMAP_v1_1.md)
§10 (M7 sequence);
[ADR/ADR-003-database-layer-strategy.md](ADR/ADR-003-database-layer-strategy.md)
(SQLAlchemy 2.0 + Alembic + separate Pydantic schemas).

---

## 1. Slice identity

- **Slice:** `M7.3a — evidence_exports Persistence`.
- **Type:** Persistence-only (SQLAlchemy model + Alembic
  migration + Pydantic read schema + tests).
- **Out of scope for M7.3a:**
  - No HTTP route. `POST /ops/incidents/{incident_id}/export-bundle`
    belongs to M7.3b.
  - No call to the M7.2a snapshot collector
    (`backend_ops.app.services.evidence_snapshot.collect_single_incident_evidence_snapshot`).
  - No call to the M7.2b bundle writer
    (`backend_ops.app.exporters.evidence_bundle.write_single_incident_evidence_bundle`).
  - No bundle filesystem write under `bundles/`.
  - No `audit_logs` row append. The future M7.3b route writes
    the audit row.
  - No `frontend_ops/` wiring. M7.7 owns the operator UI.
  - No `backend/` (B5) model or route change.

The only allowed file changes for this slice are the new
model, the new schema, the new migration, the new tests, the
new field-mapping doc, and the small invariant-test edits
required to admit the new table on `Base.metadata` and the new
revision in the Alembic chain.

---

## 2. Source-of-truth hierarchy

| Document | Authority for M7.3a |
|---|---|
| **RFC §10.4** | Owns the minimum field set for `evidence_exports`: `id`, `incident_id`, `bundle_id`, `export_status`, `bundle_path`, `created_at`. |
| **Roadmap v1.1 §10** | Owns the sequence — M7.3a is split out of the original Roadmap M7.3 so the persistence row lands before the route (M7.3b). |
| **Boundary docs** | M7.3a must not break B5 GET-only (§2.1), Postgres ≠ bundle (§2.5), ObservedOutcome ≠ OracleTruth (§2.7), or audit append-only (§2.8). |
| **M7.1 Product Evidence Export Contract** | Pins the M7 export contract; §13 places `evidence_exports` persistence at M7.3a; §11.3 pins the no-overwrite invariant that motivates the `bundle_id` UNIQUE. |
| **ADR-003** | Pins SQLAlchemy 2.0 + Alembic + separate Pydantic schemas; this slice follows that pattern. |

If any of the above conflict on product meaning, the RFC wins
(`PRODUCTIZATION_BOUNDARY.md` §1).

---

## 3. Field mapping table

The minimum field set comes from RFC §10.4. Every column is
non-null. No JSONB column is introduced — `evidence_exports`
records pointers, not payloads.

| RFC field | DB column | SQLAlchemy attr | Pydantic field | Notes |
|---|---|---|---|---|
| `id` | `id VARCHAR(64) PRIMARY KEY NOT NULL` | `EvidenceExport.id: Mapped[str]` | `EvidenceExportRead.id: str (1..64)` | Caller-supplied id (matches the `inc_*`, `aud_*`, `act_*` ULID-style convention). The future M7.3b route generates the id. |
| `incident_id` | `incident_id VARCHAR(64) NOT NULL` + FK `fk_evidence_exports_incident_id REFERENCES incidents(id) ON DELETE RESTRICT` + index `ix_evidence_exports_incident_id` + composite `ix_evidence_exports_incident_created_at` | `EvidenceExport.incident_id: Mapped[str]` (FK, not null) | `EvidenceExportRead.incident_id: str (1..64)` | RESTRICT mirrors every other operations FK to `incidents.id` (events, audit_logs, recommendations, action_attempts, observed_outcomes); an export pointer cannot be silently invalidated by an upstream incident delete. |
| `bundle_id` | `bundle_id VARCHAR(255) NOT NULL` + UNIQUE `uq_evidence_exports_bundle_id` | `EvidenceExport.bundle_id: Mapped[str]` | `EvidenceExportRead.bundle_id: str (1..255)` | UNIQUE enforces the M7.1 contract §11.3 no-overwrite invariant at the DB layer. Width 255 accommodates the M7.1 namespacing convention `ops_export_<incident_id>_<12-hex>` plus headroom for the future `demo_session` bundle prefix. |
| `export_status` | `export_status VARCHAR(32) NOT NULL` + CHECK `ck_evidence_exports_export_status` | `EvidenceExport.export_status: Mapped[str]` | `EvidenceExportRead.export_status: Literal["SUCCEEDED", "FAILED"]` | Closed vocabulary — see §4. |
| `bundle_path` | `bundle_path VARCHAR(1024) NOT NULL` | `EvidenceExport.bundle_path: Mapped[str]` | `EvidenceExportRead.bundle_path: str (1..1024)` | The relative-or-absolute path the M7.3b route hands the writer. The writer's `EvidenceBundleWriteResult.bundle_path` is the natural source of this value when the export succeeds. |
| `created_at` | `created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP` | `EvidenceExport.created_at: Mapped[datetime]` (server default) | `EvidenceExportRead.created_at: datetime` | Mirrors every other M2/M3/M5 `created_at` server default. |

### Constraints / indexes

| Name | Type | Columns / predicate |
|---|---|---|
| (implicit pk) | PRIMARY KEY | `id` |
| `fk_evidence_exports_incident_id` | FOREIGN KEY | `incident_id → incidents(id) ON DELETE RESTRICT` |
| `uq_evidence_exports_bundle_id` | UNIQUE | `bundle_id` |
| `ck_evidence_exports_export_status` | CHECK | `export_status IN ('SUCCEEDED', 'FAILED')` |
| `ix_evidence_exports_incident_id` | INDEX | `incident_id` |
| `ix_evidence_exports_incident_created_at` | INDEX | `(incident_id, created_at)` |

Postgres backs the UNIQUE on `bundle_id` with a B-tree index, so
a separate `ix_evidence_exports_bundle_id` is not added. This
matches the M3.2 `policy_decisions.recommendation_id` convention.

---

## 4. Export status vocabulary

Closed for M7.3a:

| Value | Meaning |
|---|---|
| `SUCCEEDED` | The M7.2b writer returned a successful `EvidenceBundleWriteResult`; the `bundle_path` row column comes straight from the writer's result and points at the on-disk bundle. |
| `FAILED` | A *recorded* export failure for which the future M7.3b route has already determined a safe `bundle_id` and an intended `bundle_path` to store on the row. The row is the durable evidence that *this* incident's export attempt against *that* target ended in a recorded failure. |

**`FAILED` does not mean every failed export attempt must be
persisted.** The `bundle_path` column is NOT NULL by design,
so a `FAILED` row may be written only when the future M7.3b
route has a safe `bundle_id` and an intended `bundle_path` to
store; M7.3a refuses to admit empty or fake paths into the
persistence layer. If forbidden-content rejection, an invalid
`exported_at` timestamp, an invalid caller-supplied bundle id,
or another pre-target failure happens before a safe target
path exists, the future M7.3b route may surface the error
to the caller without inserting an `evidence_exports` row.
**The exact failure-row policy is M7.3b's responsibility and
must be locked in that slice's contract / tests** — M7.3a
only defines the persistence vocabulary.

`PENDING` is intentionally absent. The M7.3b route is
synchronous: it calls collector → writer → row insert in one
transaction; there is no in-flight state to record.
`CANCELLED` and `RETRIED` are also absent — both can be added
in a later slice with a contract update.

---

## 5. Truth / boundary statement

- **`evidence_exports` records that an export happened.** It
  is a pointer record, not the bundle itself and not an audit
  payload duplicate.
- **It is not an audit log.** The audit row is a separate
  append on the existing `audit_logs` table, written by the
  future M7.3b route (likely with
  `event_name = "evidence.exported"`). The two tables answer
  different questions: `audit_logs` answers "what happened on
  this incident's timeline?", `evidence_exports` answers
  "where is the bundle for this incident?".
- **It is not an `OracleTruth` record.** No row on
  `evidence_exports` ever contributes to `data/cases/` or any
  benchmark artifact. Per RFC §15.3 #3 and
  `PRODUCTIZATION_BOUNDARY.md` §2.7, production outcomes
  never auto-become oracle truth.
- **It does not make `ObservedOutcome` into `OracleTruth`.**
  The export pointer carries no outcome verdict; the closed
  `export_status` vocabulary describes the writer's result, not
  the operational outcome of the underlying incident.
- **It does not replace the bundle.** The bundle remains the
  read-only evidence package consumed by B5; this row is the
  Operations DB pointer at it.
- **It does not replace Postgres.** Postgres remains the live
  operations system of record; the bundle is a derived,
  immutable evidence package. M7.1 §2 ("Why M7 exists") spells
  this out.
- **It does not write to B5.** No `backend/` change, no
  `frontend/` change, no `bundles/` write in this slice.

---

## 6. Deferred to M7.3b (single incident export endpoint)

The following are out of scope for M7.3a and belong to the
M7.3b slice:

- Route registration:
  `POST /ops/incidents/{incident_id}/export-bundle`.
- Service-layer orchestration:
  collector → writer → `evidence_exports` row insert + audit
  row append, all inside one DB transaction.
- Actor identity for the audit row (the seeded
  `X-Demo-User-Email` resolved to a `users.id`; per
  ADR-005-demo-identity-strategy the M5/M6 pattern is
  reused).
- Audit event vocabulary expansion. The M7.3b prompt is the
  right place to pick the event name (e.g.
  `"evidence.exported"`) and lock it via the existing
  audit-log invariant tests.
- Decision on whether the `bundle_path` column stores the
  absolute path on the operator's host or a path relative to
  a configurable export root constant. M7.3a is path-agnostic
  — the column accepts any string up to 1024 chars; the
  decision is M7.3b's.
- Failure-mode policy. M7.3b owns the exact rule for which
  handled failures produce a `FAILED` row and which failures
  propagate to the caller without a row. Two hard rules apply
  in advance:
  - M7.3b **must not** write an empty or fake `bundle_path`.
    The column is NOT NULL precisely so that a `FAILED` row
    is also a durable pointer at the intended target, not a
    placeholder.
  - A `FAILED` row may be written only when M7.3b has a
    safe `bundle_id` and an intended `bundle_path` to store
    on the row. Pre-target failures (forbidden content,
    invalid timestamp, invalid caller-supplied bundle id, or
    any other failure that happens before a safe target
    exists) may propagate without inserting an
    `evidence_exports` row. Locking which exception class
    falls into which bucket is M7.3b's contract / test
    obligation, not M7.3a's.

---

## 7. Tests admitting this slice

Two new pytest modules:

- `backend_ops/tests/test_evidence_exports_model_m7.py` —
  metadata, columns, FK ON DELETE RESTRICT, named CHECK,
  named UNIQUE, indexes, Pydantic read-schema validation.
- `backend_ops/tests/test_evidence_exports_migration_m7.py` —
  Alembic chain (head, down_revision), upgrade `create_table`
  call, downgrade `drop_table` call, no spurious foreign
  references, revision id length under the Postgres
  VARCHAR(32) cap.

Existing invariant tests admit the new table by adding
`evidence_exports` to their `ALLOWED_TABLES` / expected sets
and dropping it from the small set of "future-table"
parametrizations on M3 / M4 / M5 modules. No route surface
test changes.

---

*End of M7.3a `evidence_exports` field mapping. Next slice:
**M7.3b — Single Incident Export Endpoint**.*
