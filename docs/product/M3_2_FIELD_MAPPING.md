# M3.2 DB Field Mapping — `recommendations` & `policy_decisions`

**Slice:** M3.2 — Recommendation / PolicyDecision DB Tables.
**Status:** DB persistence schema only. **No runtime endpoint, no
service, no repository, no kernel, no policy gate, no prompt
registry, no LLM call log, no action execution, no observed outcome
is implemented in this slice.**
**Date:** 2026-05-03.
**Source of truth:** RFC §10.4 minimal field drafts;
[M3_TRUTH_RECOMMENDATION_CONTRACT.md](M3_TRUTH_RECOMMENDATION_CONTRACT.md)
(M3.1a contract);
[M3_1B_SCHEMA_MAPPING.md](M3_1B_SCHEMA_MAPPING.md) (M3.1b Pydantic
schema mapping);
[ADR/ADR-003-database-layer-strategy.md](ADR/ADR-003-database-layer-strategy.md)
(SQLAlchemy 2.0 + Alembic + separate Pydantic schemas);
[ADR/ADR-006-recommendation-strategy.md](ADR/ADR-006-recommendation-strategy.md)
(rules-first kernel; LLM seam optional).
**Companion:** [M1_5_M1_6_FIELD_MAPPING.md](M1_5_M1_6_FIELD_MAPPING.md)
(M1.5/M1.6 mapping precedent).

This file satisfies the RFC §10.4 mapping obligation
(`PRODUCT_ACCEPTANCE_MATRIX.md` §4) for the **SQLAlchemy models +
Alembic migration** introduced in M3.2. The earlier M3.1b mapping
covered the Pydantic schemas; this file covers the persistence layer.

---

## 1. Scope

What this slice adds:

- `backend_ops/app/models/recommendations.py` — SQLAlchemy 2.0 typed
  declarative models `Recommendation` and `PolicyDecision`.
- `backend_ops/alembic/versions/0005_recommendations.py` — Alembic
  migration creating the two tables, FKs, CHECK constraints, the
  unique constraint on `policy_decisions.recommendation_id`, and the
  documented indexes.
- Updates to `backend_ops/app/models/__init__.py` so Alembic
  `Base.metadata` reflects the new tables.
- Updates to existing alembic / model invariant tests that previously
  enumerated `recommendations` / `policy_decisions` as forbidden
  future tables — those entries are removed because M3.2 legitimately
  introduces them.
- New tests under `backend_ops/tests/`:
  - `test_recommendation_models_m3.py`
  - `test_recommendation_migration_m3.py`

What this slice does **not** add:

- No repository, service, or HTTP route.
- No recommendation rules kernel, no policy gate runtime, no audit
  writing logic.
- No `prompt_versions`, `llm_call_logs`, `action_attempts`,
  `observed_outcomes`, `evidence_exports`, or supply-network tables.
- No DB trigger to enforce `recommendations.governance_truth_json`
  immutability — that hardening belongs to a later M3 invariant /
  hardening slice. Today the immutability rule is enforced at the
  (forthcoming) service layer only, mirroring the
  M1.6 → M2.10 pattern for `audit_logs`.

---

## 2. `recommendations` ↔ RFC §10.4

| RFC §10.4 field | Migration column (`0005_recommendations.py`) | SQLAlchemy attribute (`Recommendation`) | DB type / nullability | Notes |
|---|---|---|---|---|
| `id` | `id` | `id: Mapped[str]` | `String(64)` PK, NOT NULL | UUID4 hex string with prefix (chosen by service layer in M3.3); same shape as `incidents.id`. |
| `incident_id` | `incident_id` | `incident_id: Mapped[str]` | `String(64)`, NOT NULL, FK → `incidents.id` `ON DELETE RESTRICT`, indexed (`ix_recommendations_incident_id`) | RESTRICT preserves operational evidence — incidents cannot be deleted while recommendations attach to them. **Not unique**: rerun must create new rows for the same incident. |
| `governance_truth_json` | `governance_truth_json` | `governance_truth_json: Mapped[dict]` | `JSONB`, NOT NULL | Holds the immutable GovernanceTruth snapshot whose Pydantic shape is `backend_ops.app.schemas.recommendations.GovernanceTruth` (M3.1b). DB-level immutability trigger deferred (see §6). |
| `operations_output_json` | `operations_output_json` | `operations_output_json: Mapped[dict]` | `JSONB`, NOT NULL | Operations-side recommendation payload. Shape is M3.3's responsibility. |
| `cost_output_json` | `cost_output_json` | `cost_output_json: Mapped[dict]` | `JSONB`, NOT NULL | Cost-side payload. Shape is M3.3's responsibility. |
| `retrieval_evidence_json` | `retrieval_evidence_json` | `retrieval_evidence_json: Mapped[dict]` | `JSONB`, NOT NULL | Evidence refs per ADR-006: stockout context, inventory gap by SKU/warehouse, candidate warehouses, customer-zone impact, cost / SLA assumptions. Shape pinned by M3.7. |
| `model_version` | `model_version` | `model_version: Mapped[str]` | `String(128)`, NOT NULL | E.g. `"rules-stockout-1"` in rules-first mode; LLM model identifier when M3.10 lights up. Length matches `audit_logs.event_name` for consistency. |
| `policy_version` | `policy_version` | `policy_version: Mapped[str]` | `String(128)`, NOT NULL | Mirrors `policy_decisions.policy_version` for the same run-pair. |
| `created_at` | `created_at` | `created_at: Mapped[datetime]` | `DateTime(timezone=True)`, NOT NULL, server default `CURRENT_TIMESTAMP`, indexed (`ix_recommendations_created_at`) | UTC. The index supports "latest recommendation for incident X" lookups. |

**Beyond-RFC fields on `recommendations`:** *none*. The M3.1a contract
§5.3 design candidates (`recommendation_rule_version`,
`recommendation_status`, `prompt_version_id`, `llm_call_log_id`)
remain **deferred**. The kernel-iteration identifier is encoded inside
`model_version`; status is implicit (recommendations are written
all-at-once and immutable); prompt / LLM ids belong to M3.9 / M3.10.

**Indexes on `recommendations`:**

| Index name | Columns | Purpose |
|---|---|---|
| `ix_recommendations_incident_id` | `(incident_id)` | "Find all recommendations for incident X" — primary read path. |
| `ix_recommendations_created_at` | `(created_at)` | Supports "latest recommendation" ordering for the M4 UI / future dedicated read route (M3.1a contract §7). |

---

## 3. `policy_decisions` ↔ RFC §10.4

| RFC §10.4 field | Migration column (`0005_recommendations.py`) | SQLAlchemy attribute (`PolicyDecision`) | DB type / nullability | Notes |
|---|---|---|---|---|
| `id` | `id` | `id: Mapped[str]` | `String(64)` PK, NOT NULL | Same shape as `recommendations.id`. |
| `incident_id` | `incident_id` | `incident_id: Mapped[str]` | `String(64)`, NOT NULL, FK → `incidents.id` `ON DELETE RESTRICT`, indexed (`ix_policy_decisions_incident_id`) | RESTRICT preserves evidence. **Not unique** — multiple run-pairs per incident. |
| *(none — added beyond §10.4)* | **`recommendation_id`** | `recommendation_id: Mapped[str]` | `String(64)`, NOT NULL, FK → `recommendations.id` `ON DELETE RESTRICT`, **UNIQUE** (`uq_policy_decisions_recommendation_id`) | **N/A — added beyond RFC §10.4 to preserve atomic recommendation/policy run-pair provenance.** Each `policy_decisions` row is the right-hand side of a single `POST /ops/incidents/{id}/run-recommendation` call (M3.1a contract §6). The explicit FK + UNIQUE constraint locks the 1:1 pairing in the DB so a `policy_decisions` row alone is enough to recover its recommendation. The Pydantic counterpart is already pinned in `PolicyDecisionRead.recommendation_id` (M3.1b mapping §4). The unique B-tree index Postgres builds for the UNIQUE constraint covers point lookups on this column, so no separate `Index` is added. |
| `route` | `route` | `route: Mapped[str]` | `String(32)`, NOT NULL, CHECK `route IN ('AUTO_EXECUTE','HUMAN_REQUIRED')` (`ck_policy_decisions_route`), indexed (`ix_policy_decisions_route`) | Closed at the Pydantic layer (`PolicyRoute` Literal in M3.1b) and at the DB layer (CHECK). The index supports M4 queue filtering ("show me HUMAN_REQUIRED only"). |
| `risk_level` | `risk_level` | `risk_level: Mapped[str]` | `String(32)`, NOT NULL, CHECK `risk_level IN ('LOW','MEDIUM','HIGH')` (`ck_policy_decisions_risk_level`) | Closed at both layers. |
| `reason_code` | `reason_code` | `reason_code: Mapped[str]` | `String(64)`, NOT NULL | **No CHECK constraint in M3.2.** The closed reason-code vocabulary (e.g. `SLA_RISK`, `COST_RISK`, `HIGH_SEVERITY`, `WITHIN_AUTO_THRESHOLD`) is owned by M3.5 (policy gate) and may be added then either as a CHECK or as an enum table — that decision belongs to M3.5. |
| `policy_version` | `policy_version` | `policy_version: Mapped[str]` | `String(128)`, NOT NULL | Mirrors `recommendations.policy_version`. |
| `created_at` | `created_at` | `created_at: Mapped[datetime]` | `DateTime(timezone=True)`, NOT NULL, server default `CURRENT_TIMESTAMP` | UTC. |

**Indexes on `policy_decisions`:**

| Index name | Columns | Purpose |
|---|---|---|
| `ix_policy_decisions_incident_id` | `(incident_id)` | "Find all policy decisions for incident X". |
| `ix_policy_decisions_route` | `(route)` | M4 queue filtering by policy route. |
| *(implicit via UNIQUE)* | `(recommendation_id)` | Postgres builds a unique B-tree index from `uq_policy_decisions_recommendation_id`; no explicit `Index()` is needed. |

---

## 4. Why `recommendations.incident_id` is **not** unique

A single incident may be re-run multiple times (operator presses the
"run recommendation" button again, or the kernel reruns after new
event evidence). Per the M3.1a contract §4 ("GovernanceTruth" row),
**rerun creates a new `recommendations` row; it does not mutate the
prior row's `governance_truth_json`.** A unique constraint on
`incident_id` would forbid that — and would force services to either
update prior rows (violating immutability) or fail the second run.

---

## 5. Why `policy_decisions.recommendation_id` **is** unique

Each `recommendations` row is paired with exactly one `policy_decisions`
row, written together in a single transaction by the future M3.6 run
endpoint (M3.1a contract §6, §7). Making `recommendation_id` UNIQUE:

- prevents accidental duplicate policy decisions for the same
  recommendation (a pure-service bug would surface as an integrity
  error, not as a silent second row);
- means a `policy_decisions` row alone can recover its
  `recommendations` row by indexed point lookup;
- gives Postgres an automatic unique B-tree index for free, removing
  the need for a separate `ix_policy_decisions_recommendation_id`.

`policy_decisions.incident_id` stays non-unique for the same reason
that `recommendations.incident_id` stays non-unique — multiple
run-pairs per incident over the incident's lifetime.

---

## 6. Deferred concerns (and why)

| Concern | Owned by | Why not in M3.2 |
|---|---|---|
| `prompt_version_id` column on `recommendations` | M3.9 | Prompt registry table does not exist yet; adding the FK column would require a forward FK to a missing table, or a nullable column that's a placeholder. M3.9 will add the table and decide whether the FK lives on `recommendations` or on a separate `llm_call_logs` row that references `recommendations`. |
| `llm_call_log_id` column on `recommendations` | M3.10 | Same reasoning. Rules-first mode does not write an LLM call log row, so M3.2's `recommendations` works fine without the column. |
| `action_attempts` table | M5 | Action execution is M5. Adding this table now would force premature decisions about action status vocabulary, retry semantics, idempotency keys, etc. |
| `observed_outcomes` table | M5 | Same; outcome recording is M5.5. The M3.1b `ObservedOutcomeRef` is typing-only and explicitly does not authorize M3 persistence. |
| DB-level immutability trigger on `recommendations` (and `human_decisions`) | Later M3 invariant / hardening slice (mirrors the M2.10 pattern for `audit_logs`) | M2.10 chose to harden one table at a time. The M3 hardening slice will add a `BEFORE UPDATE OR DELETE` trigger pattern adapted from M2.10 to `recommendations` (and probably `human_decisions` per M2 closeout audit risk M-2). Keeping it out of M3.2 keeps this migration small and auditable. Today, immutability for `governance_truth_json` is enforced only at the future service layer (M3.3), exactly as `audit_logs` was service-only between M1.6 and M2.10. |
| Closed CHECK on `reason_code` | M3.5 | The reason-code vocabulary is the policy gate's concern and will likely grow as M3.4 / M3.5 enumerate routing reasons. Locking it now would force a migration every time a new reason is added in M3.5. |
| Routes (`POST /ops/incidents/{id}/run-recommendation`) | M3.6 | M3.2 stops at persistence. The M3.6 slice will add the route, register `recommendation.run` in the audit vocabulary, and update `_FUTURE_ROUTE_PATH_FRAGMENTS` in `test_product_invariants_m2.py` so the substring guard for `/recommendation` no longer triggers on the new route. |
| Kernel logic, policy gate logic, repositories, services | M3.3 / M3.4 / M3.5 | Out of scope. M3.2 only adds the persistence shape. |

---

## 7. Test coverage added in M3.2

| Test file | What it locks |
|---|---|
| `test_recommendation_models_m3.py` | Model metadata: table names, column sets, FK targets and `ondelete=RESTRICT`, JSONB typing on the four payload columns, unique on `policy_decisions.recommendation_id`, non-unique on the two `incident_id` columns, route / risk CHECKs list exactly the M3.1a values, no `status` / `prompt_version_id` / `llm_call_log_id` / execution columns leaked, no `action_attempts` / `observed_outcomes` / `prompt_versions` / `llm_call_logs` registered on metadata. Also: the schema module does not import any forbidden top-level package, and importing the M3.2 model module does not change the `/ops` route surface. |
| `test_recommendation_migration_m3.py` | `0005_recommendations.py` exists; revision = `"0005_recommendations"`, length ≤ 32; `down_revision = "0004_audit_logs_append_only"`; creates exactly the two M3 tables; does not mention any future-milestone table; uses no CASCADE; named FKs use RESTRICT; UNIQUE on `recommendation_id` is the explicit shape; route / risk CHECKs list exactly the M3.1a values; no CHECK on `reason_code`; downgrade drops `policy_decisions` before `recommendations`; every `create_index` has a matching `drop_index`; no L1 path reference; no trigger DDL. |
| `test_alembic_revisions.py` (extended) | Head is now `0005_recommendations`; chain is `baseline → identity → ops → audit_trigger → recommendations`; `0005`'s `down_revision` points back to `0004`; the future-table substring scan now also runs against `0005`. |
| `test_alembic_scaffold.py` (extended) | The on-disk revision file list now includes `0005_recommendations.py`. |
| `test_models.py` (extended) | `recommendations` and `policy_decisions` are now in `ALLOWED_TABLES` and dropped from `FORBIDDEN_FUTURE_TABLES`. |
| `test_live_db_infra.py` (extended, gated) | The live `alembic_version` head check now expects `"0005_recommendations"`. The gated suite is opt-in via `OPS_RUN_LIVE_DB_TESTS=1`; the change keeps it correct against a real Postgres without changing what runs in CI. |

---

## 8. Follow-ups for M3.3

1. The recommendation **service** module (M3.3) owns the immutability
   rule for `governance_truth_json` (no UPDATE after insert) and owns
   the transactional 1+1+1 write contract for the M3.6 endpoint.
2. The recommendation **repository** module (M3.3) must mirror the
   M2 append-only repo discipline (M2 invariant 4): only `add` /
   `get_by_id` / `list_*` helpers. No `update_*`, `delete_*`,
   `set_*`, or `patch_*` helpers on `recommendations_repo` or
   `policy_decisions_repo`.
3. The atomic 1:1 run-pair rule is now enforced at the DB
   (`uq_policy_decisions_recommendation_id`); the service must also
   enforce it (catch `IntegrityError` and surface a `ConflictError`).
4. M3.3 may add ergonomic ORM relationships (`Incident.recommendations`,
   `Incident.policy_decisions`) if needed; M3.2 deliberately omitted
   the parent→children side to keep this migration small.

---

*End of M3.2 DB Field Mapping. The next slice (M3.3) implements the
service / repository layer that consumes these tables.*
