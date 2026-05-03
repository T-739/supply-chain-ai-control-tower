# M3.1b Schema Mapping

**Slice:** M3.1b — Product Truth / Recommendation Schemas (Pydantic v2 only).
**Status:** Implemented as schemas-only. **No DB tables, migrations,
repositories, services, or HTTP routes are created in this slice.**
**Date:** 2026-05-03.
**Companion documents:**
[M3_TRUTH_RECOMMENDATION_CONTRACT.md](M3_TRUTH_RECOMMENDATION_CONTRACT.md),
[PRODUCT_ACCEPTANCE_MATRIX.md](PRODUCT_ACCEPTANCE_MATRIX.md) §4 (RFC §10.4
field-mapping requirement),
[M1_5_M1_6_FIELD_MAPPING.md](M1_5_M1_6_FIELD_MAPPING.md) (M1.5 / M1.6
mapping precedent),
[ADR/ADR-003-database-layer-strategy.md](ADR/ADR-003-database-layer-strategy.md)
(SQLAlchemy / Pydantic separation),
[ADR/ADR-006-recommendation-strategy.md](ADR/ADR-006-recommendation-strategy.md)
(rules-first kernel; LLM seam optional).

This file satisfies the RFC §10.4 mapping obligation
(`PRODUCT_ACCEPTANCE_MATRIX.md` §4) for the **Pydantic schemas
introduced in M3.1b**. The matching obligation for the M3.2 SQLAlchemy
models + Alembic migration will be filled by a separate mapping table
in that slice's PR; the column shapes in M3.2 must agree with this
file or amend it explicitly.

---

## 1. Scope

What this slice adds:

- `backend_ops/app/core/recommendation_constants.py` — closed-vocabulary
  string constants (policy routes, risk levels, recommendation status,
  audit event name, M3 execution sentinel, OracleTruth source).
- `backend_ops/app/schemas/recommendations.py` — Pydantic v2 schemas:
  - Truth / decision references: `OracleTruthRef`, `GovernanceTruth`,
    `PolicyDecisionRef`, `EffectiveDecisionRef`, `ObservedOutcomeRef`.
  - Read / response: `RecommendationRead`, `PolicyDecisionRead`,
    `RunRecommendationResponse`.
- `backend_ops/tests/test_recommendation_schemas_m3.py` — schema
  validation tests + a small import-isolation check on the new module.

What this slice does **not** add:

- No `recommendations` or `policy_decisions` SQLAlchemy model.
- No Alembic migration. Current head remains
  `0004_audit_logs_append_only`.
- No HTTP route. The M2 8-route surface is unchanged.
- No repository, service, or seed change.
- No frontend code.

---

## 2. Truth / decision reference schemas

These mirror RFC §6.1–§6.5. They are `frozen=True` and `extra="forbid"`
so the closed shapes cannot be silently mutated or extended by a
caller. None of them is persisted by M3.1b — they pin the **shape of
the JSONB snapshot** that M3.2 will store
(`recommendations.governance_truth_json`) and the shapes of internal
contracts.

| Schema | RFC reference | Notes |
|---|---|---|
| `OracleTruthRef` | RFC §6.1 | Typing-only. `source` is locked to `"L1_BENCHMARK_ONLY"`. **No `oracle_truths` table is created in `backend_ops`, ever** (M3.1a contract §4). The schema exists so other code can refer to L1 OracleTruth in a typed way; it does not authorize M3 persistence. |
| `GovernanceTruth` | RFC §6.2 | `risk_level`, `recommended_action`, `recommended_candidate_type`, `governance_version`, `evidence_refs`. This is the JSONB shape stored in `recommendations.governance_truth_json` once M3.2 lands. Immutable per recommendation row. |
| `PolicyDecisionRef` | RFC §6.3 (route side) + RFC §10.4 `policy_decisions` | Carries `route`, `risk_level`, `reason_code`, `policy_version`. No DB id / timestamps; that is `PolicyDecisionRead`. |
| `EffectiveDecisionRef` | RFC §6.3 | M3 version. `final_route`, `effective_risk`, `policy_source`, `action_taken: str | None`, `execution_status: Literal["NOT_EXECUTED_IN_M3"]`. The locked sentinel makes it impossible for M3 code to claim an action ran (M5 owns execution status). |
| `ObservedOutcomeRef` | RFC §6.5 | Typing-only reference to a future M5 row. Does not authorize an `observed_outcomes` table or route in M3, and does not authorize promotion of an outcome into OracleTruth (RFC §15.3 #3). |

---

## 3. `RecommendationRead` ↔ RFC §10.4 `recommendations`

The PR introduces `RecommendationRead` with the shape below. It will
be reused as the read-shape for the planned M3.2 `recommendations`
table (`from_attributes=True` so it can be built from an ORM row).

| RFC §10.4 field | `RecommendationRead` field | Pydantic type | Notes |
|---|---|---|---|
| `id` | `id` | `str` | UUID4 hex string. M3.2 column will be `String(64)` PK. |
| `incident_id` | `incident_id` | `str` | Future FK → `incidents.id`. |
| `governance_truth_json` | `governance_truth` | `GovernanceTruth` (typed schema) | The schema is typed; the underlying DB column will be `JSONB`. The Pydantic shape is fixed by `GovernanceTruth` so the JSONB is validated on read/write. |
| `operations_output_json` | `operations_output_json` | `dict[str, Any]` | Shape pinned by M3.3 (rules kernel). Default factory `dict` so different instances do not share state. |
| `cost_output_json` | `cost_output_json` | `dict[str, Any]` | Shape pinned by M3.3. Same default-factory rule. |
| `retrieval_evidence_json` | `retrieval_evidence_json` | `dict[str, Any]` | Shape pinned by M3.7 (evidence refs per ADR-006). Same default-factory rule. |
| `model_version` | `model_version` | `str` (1–64 chars) | Rules-mode default e.g. `"rules-stockout-1"`; LLM model id when an LLM is invoked. |
| `policy_version` | `policy_version` | `str` (1–64 chars) | Mirrors `PolicyDecisionRead.policy_version` for the same run-pair. |
| `created_at` | `created_at` | `datetime` | UTC. |

**No beyond-RFC fields on `RecommendationRead`.** The design candidates
called out by the M3.1a contract §5.3 (`recommendation_rule_version`,
`recommendation_status`, `prompt_version_id`, `llm_call_log_id`) are
**deferred**: the kernel-iteration identifier is encoded inside
`model_version`; status is implicit (recommendations are written
all-at-once and immutable); prompt / LLM ids belong to M3.9 / M3.10.

---

## 4. `PolicyDecisionRead` ↔ RFC §10.4 `policy_decisions`

| RFC §10.4 field | `PolicyDecisionRead` field | Pydantic type | Notes |
|---|---|---|---|
| `id` | `id` | `str` | UUID4 hex string. M3.2 column will be `String(64)` PK. |
| `incident_id` | `incident_id` | `str` | Future FK → `incidents.id`. |
| *(none)* | **`recommendation_id`** | `str` | **N/A — added beyond RFC §10.4 to preserve atomic recommendation/policy run-pair provenance.** Each `policy_decisions` row is created as the right-hand side of a single `POST /ops/incidents/{id}/run-recommendation` call (M3.1a contract §6); making the back-reference explicit means a `policy_decisions` row alone is enough to recover its recommendation. The schema includes the field now so the M3.2 PR can decide where to put the FK without breaking the response shape. |
| `route` | `route` | `Literal["AUTO_EXECUTE", "HUMAN_REQUIRED"]` | Closed at the schema layer; M3.2 column will additionally enforce a CHECK constraint. |
| `risk_level` | `risk_level` | `Literal["LOW", "MEDIUM", "HIGH"]` | Same: schema-closed plus future DB CHECK. |
| `reason_code` | `reason_code` | `str` (1–64 chars) | Closed reason-code vocabulary will be enumerated by M3.5 (e.g. `"SLA_RISK"`, `"COST_RISK"`, `"HIGH_SEVERITY"`, `"WITHIN_AUTO_THRESHOLD"`). |
| `policy_version` | `policy_version` | `str` (1–64 chars) | Mirrors `RecommendationRead.policy_version` for the same run-pair. |
| `created_at` | `created_at` | `datetime` | UTC. |

**Beyond-RFC field, restated:** `recommendation_id` is the only column
on this schema that does not map 1:1 to RFC §10.4. The M3.2 PR's
field-mapping table will repeat this row verbatim with the
justification above.

---

## 5. `RunRecommendationResponse`

Future M3.6 endpoint response body. Returns the atomic run-pair plus
the closed audit event name written to `audit_logs`:

| Field | Type | Notes |
|---|---|---|
| `recommendation` | `RecommendationRead` | The newly written recommendation row. |
| `policy_decision` | `PolicyDecisionRead` | The newly written policy decision row. |
| `audit_event_name` | `Literal["recommendation.run"]` | Locked at the type layer per the M3.1a contract §6. Defaulted to `RECOMMENDATION_RUN_AUDIT_EVENT_NAME` from `core/recommendation_constants.py`. |

The schema is `frozen=True` and `extra="forbid"`. The M3.6 PR will
register the route; M3.1b only pins the body shape.

---

## 6. Closed-vocabulary constants (for reuse without Pydantic)

`backend_ops/app/core/recommendation_constants.py` exposes:

| Constant | Value | Used by |
|---|---|---|
| `POLICY_ROUTE_AUTO_EXECUTE` | `"AUTO_EXECUTE"` | Future policy gate (M3.5). |
| `POLICY_ROUTE_HUMAN_REQUIRED` | `"HUMAN_REQUIRED"` | Same. |
| `POLICY_ROUTES` | `("AUTO_EXECUTE", "HUMAN_REQUIRED")` | Future DB CHECK constraint (M3.2). |
| `RISK_LEVEL_LOW` / `MEDIUM` / `HIGH` | `"LOW"` / `"MEDIUM"` / `"HIGH"` | Same. |
| `RISK_LEVELS` | tuple of the three risk levels | Future DB CHECK constraint. |
| `RECOMMENDATION_STATUS_PROPOSED` | `"PROPOSED"` | Recommendation status (M3 only knows this single value). |
| `RECOMMENDATION_STATUSES` | `("PROPOSED",)` | Closed vocabulary. |
| `RECOMMENDATION_RUN_AUDIT_EVENT_NAME` | `"recommendation.run"` | Future M3.6 service; future extension of M2 invariant 7. |
| `EFFECTIVE_DECISION_NOT_EXECUTED_IN_M3` | `"NOT_EXECUTED_IN_M3"` | `EffectiveDecisionRef.execution_status` default and lock. |
| `ORACLE_TRUTH_SOURCE_L1_BENCHMARK_ONLY` | `"L1_BENCHMARK_ONLY"` | `OracleTruthRef.source` default and lock. |

The constants module has **no Pydantic dependency** so any future
service / repository module can import the strings without pulling
schemas into its dependency graph.

---

## 7. Boundary statements (re-stated for this slice)

- **No `oracle_truths` table.** OracleTruth lives only in
  `data/cases/`. `OracleTruthRef` is a typing-only boundary schema.
- **No `observed_outcomes` table.** ObservedOutcome belongs to M5;
  `ObservedOutcomeRef` is a typing-only boundary schema and explicitly
  does not authorize promotion into OracleTruth.
- **No M2 schema rewrite.** `HumanSignedDecision` already exists from
  M2.7 (`backend_ops/app/schemas/operations.py::HumanDecisionRead`);
  M3.1b does not touch it.
- **No Path B / Path C runtime import.** The new schema module
  imports only from `pydantic`, `datetime`, `typing`, and
  `backend_ops.app.core.recommendation_constants` (locked by
  `tests/test_runtime_boundary.py` and the in-slice
  `test_recommendation_schemas_m3.py::test_module_does_not_import_research_or_l1`).
- **No L1 read.** The new schema module does not open or import
  `data/cases/`, `evaluation.py`, `src/evaluation.py`,
  `action_code_mapper.py`, or `src/action_code_mapper.py`.

---

## 8. Follow-ups for M3.2

The next slice (M3.2 — recommendation / policy DB tables + Alembic
migration) must:

1. Reproduce the `recommendations` and `policy_decisions` field
   mapping tables above as part of its PR description, and amend this
   doc if any column shape diverges (with justification).
2. Choose the migration slug (≤ 32 chars per M2 §9.3); suggested
   `0005_recommendations` (20 chars).
3. Set `down_revision = "0004_audit_logs_append_only"` so the chain
   stays linear.
4. Add CHECK constraints on `policy_decisions.route`,
   `policy_decisions.risk_level`, and (if added) on
   `recommendations.status`.
5. Decide where the cross-row FK lives (the M3.1b schema reserves
   `policy_decisions.recommendation_id`; M3.2 adds the column or
   amends this doc with the alternative plan).

---

*End of M3.1b Schema Mapping. The next slice (M3.2) implements the
DB tables and migration this file plans.*
