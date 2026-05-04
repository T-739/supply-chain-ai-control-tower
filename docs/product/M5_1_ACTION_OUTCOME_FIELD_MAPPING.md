# M5.1a DB Field Mapping — `action_attempts` & `observed_outcomes`

**Slice:** M5.1a — Action / Outcome DB Schema Foundation.
**Status:** DB persistence schema only. **No execute-action endpoint,
no record-outcome endpoint, no execution simulator, no Action Monitor
UI, no evidence export, no real LLM provider, no bundle writing, and
no L1 research-core read/import/write are introduced in this slice.**
**Date:** 2026-05-04.
**Source of truth:** RFC §10.4 minimal field drafts;
[PRODUCTIZATION_BOUNDARY.md](PRODUCTIZATION_BOUNDARY.md);
[PRODUCT_ACCEPTANCE_MATRIX.md](PRODUCT_ACCEPTANCE_MATRIX.md);
[PRODUCTIZATION_ROADMAP_v1_1.md](PRODUCTIZATION_ROADMAP_v1_1.md);
[ADR/ADR-003-database-layer-strategy.md](ADR/ADR-003-database-layer-strategy.md)
(SQLAlchemy 2.0 + Alembic + separate Pydantic schemas);
[ADR/ADR-004-event-append-strategy.md](ADR/ADR-004-event-append-strategy.md);
[M3_TRUTH_RECOMMENDATION_CONTRACT.md](M3_TRUTH_RECOMMENDATION_CONTRACT.md)
§4 (truth-type semantics that this slice must respect).
**Companion:** [M3_2_FIELD_MAPPING.md](M3_2_FIELD_MAPPING.md) (M3.2
mapping precedent).

This file satisfies the RFC §10.4 mapping obligation
(`PRODUCT_ACCEPTANCE_MATRIX.md` §4) for the **SQLAlchemy models +
Alembic migration** introduced in M5.1a.

---

## 1. Scope

What this slice adds:

- `backend_ops/app/models/action_outcomes.py` — SQLAlchemy 2.0 typed
  declarative models `ActionAttempt` and `ObservedOutcome`.
- `backend_ops/app/schemas/action_outcomes.py` — Pydantic v2 read
  schemas `ActionAttemptRead` and `ObservedOutcomeRead`.
- `backend_ops/alembic/versions/0010_action_outcomes.py` — Alembic
  migration creating the two tables, FKs, CHECK constraints, and
  the documented indexes.
- Updates to `backend_ops/app/models/__init__.py` so Alembic
  `Base.metadata` reflects the new tables.
- Updates to existing model / Alembic invariant tests that previously
  enumerated `action_attempts` / `observed_outcomes` as forbidden
  future tables — those entries are removed because M5.1a
  legitimately introduces them.
- New tests under `backend_ops/tests/`:
  - `test_action_outcomes_models_m5.py`
  - `test_action_outcomes_migration_m5.py`
  - `test_action_outcomes_schemas_m5.py`

**This slice adds tables only.**

What this slice does **not** add (explicit non-scope):

- No `POST /ops/incidents/{incident_id}/execute-action` route.
- No `POST /ops/incidents/{incident_id}/record-outcome` route.
- No execution simulator or worker.
- No Action Monitor UI in `frontend_ops/`.
- No evidence export, no bundle writing.
- No real LLM provider, no API-key configuration.
- No L1 research-core read / import / write — `data/cases/`,
  `evaluation.py`, `src/evaluation.py`, `action_code_mapper.py`,
  `src/action_code_mapper.py` are untouched.
- No `frontend_ops/` change, no `frontend/` change, no `backend/`
  write-route change.
- No DB role/grant hardening.
- No DB-level append-only / immutability triggers on
  `action_attempts` or `observed_outcomes`. M2.10 / M3.8 / pre-M4
  trigger patterns exist for governance / audit tables; no existing
  M5 contract requires the same on action / outcome tables yet, and
  the slice instructions explicitly defer that hardening.

---

## 2. `action_attempts` ↔ RFC §10.4

| RFC §10.4 field | Migration column (`0010_action_outcomes.py`) | SQLAlchemy attribute (`ActionAttempt`) | DB type / nullability | Notes |
|---|---|---|---|---|
| `id` | `id` | `id: Mapped[str]` | `String(64)` PK, NOT NULL | Same shape as `incidents.id`. Service-chosen prefix string. |
| `incident_id` | `incident_id` | `incident_id: Mapped[str]` | `String(64)`, NOT NULL, FK → `incidents.id` `ON DELETE RESTRICT`, indexed (`ix_action_attempts_incident_id`) | RESTRICT preserves operational evidence — incidents cannot be deleted while action attempts attach to them. **Not unique:** an incident may have multiple attempts (retry, cancel-and-retry). |
| `action_type: EXPEDITE \| TRANSFER \| COMPENSATE \| NO_ACTION` | `action_type` | `action_type: Mapped[str]` | `String(32)`, NOT NULL, CHECK `action_type IN ('EXPEDITE','TRANSFER','COMPENSATE','NO_ACTION')` (`ck_action_attempts_action_type`) | Closed at the schema layer (`ActionAttemptType` Literal) and at the DB layer (CHECK). Vocabulary mirrors `human_decisions.selected_action_type` and `STOCKOUT_ACTIONS` so a recommended → human-approved → executed action chain stays type-stable end-to-end. |
| `status: PENDING \| EXECUTED \| FAILED \| CANCELLED` | `status` | `status: Mapped[str]` | `String(32)`, NOT NULL, CHECK `status IN ('PENDING','EXECUTED','FAILED','CANCELLED')` (`ck_action_attempts_status`), indexed (`ix_action_attempts_status`) | Closed at both layers. The index supports M5.3+ queue filters ("show me PENDING attempts"). The four-value vocabulary is what RFC §10.4 specifies; no `IN_PROGRESS` / `RETRY` is introduced. |
| `request_payload_json` | `request_payload_json` | `request_payload_json: Mapped[dict]` | `JSONB`, NOT NULL | Always populated: every attempt records what was attempted. Shape will be pinned by the M5.3 execute-action endpoint. |
| `response_payload_json` | `response_payload_json` | `response_payload_json: Mapped[dict \| None]` | `JSONB`, **nullable** | A `PENDING` attempt has not produced a response yet. M5.3 service-layer rules will require this to be populated when status transitions to `EXECUTED` / `FAILED`. |
| `created_at` | `created_at` | `created_at: Mapped[datetime]` | `DateTime(timezone=True)`, NOT NULL, server default `CURRENT_TIMESTAMP` | UTC. |
| `completed_at` | `completed_at` | `completed_at: Mapped[datetime \| None]` | `DateTime(timezone=True)`, **nullable** | A `PENDING` attempt has no completion timestamp. M5.3 service-layer rules will require this to be populated when status leaves `PENDING`. |

**Beyond-RFC fields on `action_attempts`:** *none*. No FK to
`recommendations`, `policy_decisions`, or `human_decisions` is added
in this slice — those linkage decisions belong to M5.3+ and are
deferred per the slice instructions ("do not add extra FKs silently").

**Indexes on `action_attempts`:**

| Index name | Columns | Purpose |
|---|---|---|
| `ix_action_attempts_incident_id` | `(incident_id)` | "Find all action attempts for incident X" — primary read path. |
| `ix_action_attempts_status` | `(status)` | M5.3+ queue filtering by status (e.g. `WHERE status = 'PENDING'`). |

---

## 3. `observed_outcomes` ↔ RFC §10.4

| RFC §10.4 field | Migration column (`0010_action_outcomes.py`) | SQLAlchemy attribute (`ObservedOutcome`) | DB type / nullability | Notes |
|---|---|---|---|---|
| `id` | `id` | `id: Mapped[str]` | `String(64)` PK, NOT NULL | Same shape as `action_attempts.id`. |
| `incident_id` | `incident_id` | `incident_id: Mapped[str]` | `String(64)`, NOT NULL, FK → `incidents.id` `ON DELETE RESTRICT`, indexed (`ix_observed_outcomes_incident_id`) | RESTRICT preserves operational evidence. **Not unique** — an incident may accumulate multiple outcomes over time (one per attempt). |
| `action_attempt_id` | `action_attempt_id` | `action_attempt_id: Mapped[str]` | `String(64)`, NOT NULL, FK → `action_attempts.id` `ON DELETE RESTRICT`, indexed (`ix_observed_outcomes_action_attempt_id`) | RESTRICT preserves operational evidence. **Not unique in M5.1a** — closing the 1:1 attempt↔outcome rule, if desired, is M5.5 service-layer or a later hardening migration's call (the slice instructions say "do not add extra FKs / constraints silently"). |
| `cost_actual` | `cost_actual` | `cost_actual: Mapped[float]` | `Float`, NOT NULL, CHECK `cost_actual >= 0` (`ck_observed_outcomes_cost_actual_non_negative`) | Non-negative locked at the DB *and* at the schema (`Field(ge=0)`). A bypassed schema layer cannot persist a negative cost. |
| `sla_preserved` | `sla_preserved` | `sla_preserved: Mapped[bool]` | `Boolean`, NOT NULL | Boolean — every outcome explicitly records whether the SLA was preserved. No nullable third state (deferred to M5.5 if required). |
| `delay_hours` | `delay_hours` | `delay_hours: Mapped[float]` | `Float`, NOT NULL, CHECK `delay_hours >= 0` (`ck_observed_outcomes_delay_hours_non_negative`) | Non-negative locked at both layers. `0.0` is the on-time case. |
| `customer_impact` | `customer_impact` | `customer_impact: Mapped[str \| None]` | `String(255)`, **nullable** | Free-form short string; the closed customer-impact vocabulary (if any) is owned by the M5.5 record-outcome endpoint. No DB CHECK in M5.1a. |
| `outcome_status` | `outcome_status` | `outcome_status: Mapped[str]` | `String(64)`, NOT NULL | **Plain string field. The closed `outcome_status` vocabulary is deferred to M5.5 endpoint validation per the M5.1a slice scope.** No enum, no `Literal`, and no DB CHECK is introduced in this slice — the project does not already carry a product-wide `outcome_status` vocabulary, so locking one here would force a follow-up migration the moment M5.5 finalises the values. The Pydantic schema accepts any non-empty string ≤ 64 characters. |
| `recorded_at` | `recorded_at` | `recorded_at: Mapped[datetime]` | `DateTime(timezone=True)`, NOT NULL, server default `CURRENT_TIMESTAMP`, indexed (`ix_observed_outcomes_recorded_at`) | UTC. The index supports "latest outcome" ordering for the future M5.5 read path / Action Monitor UI. |

**Beyond-RFC fields on `observed_outcomes`:** *none*.

**Indexes on `observed_outcomes`:**

| Index name | Columns | Purpose |
|---|---|---|
| `ix_observed_outcomes_incident_id` | `(incident_id)` | "Find all outcomes for incident X". |
| `ix_observed_outcomes_action_attempt_id` | `(action_attempt_id)` | Recover the outcome row for a given attempt by indexed lookup. |
| `ix_observed_outcomes_recorded_at` | `(recorded_at)` | "Latest outcome" ordering and time-range filters in the future M5.5 read path / Action Monitor UI. |

---

## 4. Truth-type boundary (M3.1a contract §4)

This slice **must not** turn `ObservedOutcome` into `OracleTruth`.
The boundary is preserved here as follows:

- `ObservedOutcome` is an **operational** record. It lives in
  `observed_outcomes` (this slice), it is rolled up into
  `audit_logs` (later, by M5.5 service layer), and that is all.
- It does **not** automatically become `OracleTruth`. The operations
  store does not promote any operational row into the L1 benchmark.
- It does **not** write to `data/cases/`. `backend_ops/app/` does
  not import any L1 research-core artifact.
- It does **not** modify `evaluation.py`, `src/evaluation.py`,
  `action_code_mapper.py`, or `src/action_code_mapper.py`. Those
  files are L1 research core and are out of scope per
  `PRODUCTIZATION_BOUNDARY.md` §2.4.
- `GovernanceTruth`, `HumanSignedDecision`, `EffectiveDecision`,
  `ObservedOutcome`, and `AuditLog` remain semantically separate;
  this slice introduces tables for `ObservedOutcome` (and its
  precondition `ActionAttempt`) and changes nothing about the other
  four.

The M3 typing-only `ObservedOutcomeRef` schema in
`backend_ops/app/schemas/recommendations.py` is **not** repurposed by
this slice — it remains a typing-only reference for M3 callers, while
the new `ObservedOutcomeRead` is the actual read shape for the M5.1a
table. Both schemas may coexist; M5.5 will decide whether to retire
the M3 reference in favor of the M5 read shape.

---

## 5. Why both numeric fields use a DB `CHECK >= 0`

The schema-layer `Field(ge=0)` covers the API contract path. A direct
`INSERT` (or any future service that bypasses the Pydantic boundary)
must not be able to persist a negative cost or a negative delay,
because both columns are operational evidence consumed downstream
(audit replay, Action Monitor UI, future evidence export). Locking
the invariant at the DB layer makes it survive any path that reaches
the column, including service bugs and direct SQL.

---

## 6. Deferred concerns (and why)

| Concern | Owned by | Why not in M5.1a |
|---|---|---|
| `POST /ops/incidents/{id}/execute-action` route | M5.3 | M5.1a is schema foundation only. |
| `POST /ops/incidents/{id}/record-outcome` route | M5.5 | M5.1a is schema foundation only. |
| Closed `outcome_status` vocabulary (DB CHECK or Literal) | M5.5 | Vocabulary not yet finalised; locking it here would force a follow-up migration when M5.5 picks the values. |
| Closed `customer_impact` vocabulary | M5.5 (or later) | Same; free-form string in M5.1a. |
| FK `action_attempts → recommendations / policy_decisions / human_decisions` | M5.3 | Each link is a separate design decision — auto-execute attempts may bind to `policy_decisions`, human-approved attempts to `human_decisions`. Adding one FK now without that decision would force premature shape lock-in. |
| 1:1 UNIQUE on `observed_outcomes.action_attempt_id` | M5.5 (or later hardening) | Whether a single attempt may produce multiple outcome rows (e.g. interim and final) is an M5.5 concern. |
| DB-level append-only / immutability triggers on `action_attempts` and `observed_outcomes` | Later M5 hardening slice if required | The M2.10 / M3.8 / pre-M4 trigger pattern can be extended later. M5.1a follows the same incremental-hardening posture (table first, trigger later) used for `audit_logs` and `recommendations`. |
| Repository / service / API code for the new tables | M5.3 / M5.5 | Out of scope. M5.1a stops at persistence. |
| Action Monitor UI | M5.6 (or `frontend_ops/` follow-up) | M5.1a does not modify `frontend_ops/`. |
| Evidence export, bundle writing | M7 | Out of scope per the M5.1a slice instructions. |
| Real LLM provider, secret/config key | Not in M5 at all | Per `PRODUCTIZATION_BOUNDARY.md`. |

---

## 7. Test coverage added in M5.1a

| Test file | What it locks |
|---|---|
| `test_action_outcomes_models_m5.py` | Both tables present on `Base.metadata`; ActionAttempt / ObservedOutcome column sets, nullabilities, JSONB typing, FK targets and `ondelete=RESTRICT`, action-type and status CHECK vocabularies, non-negative numeric CHECKs, deliberate absence of an `outcome_status` CHECK, required indexes. Boundary checks: model module imports nothing from L1 / Path B/C / LLM SDKs; schema module imports no SQLAlchemy or model symbol (per ADR-003); `/ops` route surface unchanged in M5.1a; no `/execute-action` or `/record-outcome` route registered; no PUT/PATCH/DELETE under `/ops`. |
| `test_action_outcomes_migration_m5.py` | `0010_action_outcomes.py` exists; revision = `"0010_action_outcomes"` (length ≤ 32); `down_revision = "0009_pre_m4_guards"`; creates exactly the two M5 tables; mentions no future-milestone table; uses no CASCADE; named FKs use RESTRICT; action-type and status CHECKs list exactly the M5.1a vocabularies; non-negative CHECKs on `cost_actual` and `delay_hours`; no `outcome_status` CHECK; required indexes created; downgrade drops both tables in FK-safe order; every `create_index` has a matching `drop_index`; no L1 / Path B/C / LLM / bundles / execute-action / record-outcome reference; no DB trigger DDL. |
| `test_action_outcomes_schemas_m5.py` | `ActionAttemptRead` round-trips PENDING and EXECUTED rows, rejects invalid `action_type` / `status` Literal values, exposes the exact closed vocabularies on `ActionAttemptType` / `ActionAttemptStatus`, is `frozen`. `ObservedOutcomeRead` round-trips, rejects negative `cost_actual` / `delay_hours`, rejects empty `outcome_status`, deliberately keeps `outcome_status` as a free-form `str` (no Literal), and is `frozen`. |
| `test_alembic_revisions.py` (extended) | Head is now `0010_action_outcomes`; chain is `…  pre_m4_guards → action_outcomes`; `0010`'s `down_revision` points back to `0009_pre_m4_guards`; the future-table substring scan now also runs against `0010`. |
| `test_alembic_scaffold.py` (extended) | The on-disk revision file list now includes `0010_action_outcomes.py`. |
| `test_models.py` (extended) | `action_attempts` and `observed_outcomes` are now in `ALLOWED_TABLES` and dropped from `FORBIDDEN_FUTURE_TABLES`. |
| `test_live_db_infra.py` (extended, gated) | The live `alembic_version` head check now expects `"0010_action_outcomes"`. |
| `test_product_invariants_m2.py` (extended) | `_FUTURE_MILESTONE_TOKENS` no longer flags `action_attempt` / `observed_outcome` as future-milestone leaks (the route-fragment guard for `/execute-action` / `/record-outcome` stays in `_FUTURE_ROUTE_PATH_FRAGMENTS`). |
| `test_recommendation_models_m3.py`, `test_prompt_versions_model_m3.py`, `test_llm_call_logs_model_m3.py`, `test_prompt_version_binding_m3.py`, `test_operator_actor_attribution_m4_prep.py` (extended) | Cross-cutting "no M5 leakage on metadata" assertions narrowed to `evidence_exports` (M7) only. The M3 / M4 column-shape invariants on `recommendations` / `policy_decisions` are tightened to forbid `observed_outcome`-shaped columns leaking into the M3 tables. |
| `test_noop_llm_provider_m3.py`, `test_operator_actor_attribution_m4_prep.py`, `test_prompt_version_binding_m3.py` (extended) | The on-disk revision file list now includes `0010_action_outcomes.py`. |

---

## 8. Follow-ups for M5.3 / M5.5

1. A later action-execution **service** slice owns the
   `INSERT … RETURNING` for new `action_attempts` rows, the
   PENDING → EXECUTED / FAILED / CANCELLED state transitions
   (service-layer immutability beyond status mutation), and the
   audit-row write that pairs with each transition.
2. A later action-execution **repository** slice must mirror the M2 /
   M3 append-only repo discipline (M2 invariant 4): only `add` /
   `get_by_id` / `list_*` helpers — no `delete_*` / `set_*` /
   `patch_*`.
3. The record-outcome **service** (M5.5) owns the closed
   `outcome_status` vocabulary, the (optional) closed
   `customer_impact` vocabulary, and the audit-row write. M5.5 may
   choose to add a DB CHECK on `outcome_status` as a follow-up
   migration once the vocabulary is finalised.
4. M5.5 may also add a 1:1 UNIQUE constraint on
   `observed_outcomes.action_attempt_id` if the service rule is
   "exactly one outcome per attempt".
5. Append-only / immutability hardening for `action_attempts`
   (`status` is mutable until terminal state; once terminal,
   mutation must be rejected) and `observed_outcomes` (immutable
   once recorded) belongs to a later M5 hardening slice that
   mirrors M2.10 / M3.8.

---

*End of M5.1a DB Field Mapping. Later M5 slices will add execution
preconditions, the deterministic stockout execution simulator, the
`POST /ops/incidents/{id}/execute-action` endpoint, and the
`POST /ops/incidents/{id}/record-outcome` endpoint against the tables
introduced here.*
