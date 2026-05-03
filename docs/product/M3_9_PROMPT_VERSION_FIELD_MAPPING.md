# M3.9a DB Field Mapping — `prompt_versions` & nullable `recommendations.prompt_version_id`

**Slice:** M3.9a — Prompt Version Registry persistence schema only.
**Status:** DB schema only. **No service binding, no LLM provider
call, no `llm_call_logs`, no API route, no frontend.**
**Date:** 2026-05-03.
**Source of truth:** RFC §13.3 ("Prompt Versioning") +
`PRODUCT_ACCEPTANCE_MATRIX.md` §M3 + the M3.1a contract §3 / §10.
**Companion documents:**
[M3_TRUTH_RECOMMENDATION_CONTRACT.md](M3_TRUTH_RECOMMENDATION_CONTRACT.md),
[M3_2_FIELD_MAPPING.md](M3_2_FIELD_MAPPING.md),
[M3_7_EVIDENCE_REF_CONTRACT.md](M3_7_EVIDENCE_REF_CONTRACT.md),
[ADR/ADR-006-recommendation-strategy.md](ADR/ADR-006-recommendation-strategy.md).

---

## 1. Scope

What this slice adds:

- New SQLAlchemy model `PromptVersion` in
  `backend_ops/app/models/prompt_versions.py`.
- New Alembic migration `0007_prompt_versions` creating
  `prompt_versions` plus a nullable
  `recommendations.prompt_version_id` FK.
- Updates to `backend_ops/app/models/__init__.py` so Alembic
  `Base.metadata` reflects the new table.
- Updates to existing alembic / model invariant tests so the linear
  chain ends at `0007_prompt_versions` and `prompt_versions` is in
  the allowed-tables set.
- New focused tests:
  `backend_ops/tests/test_prompt_versions_model_m3.py` and
  `backend_ops/tests/test_prompt_versions_migration_m3.py`.

What this slice does **not** add:

- No `llm_call_logs` table (M3.10).
- No service binding to prompt versions (M3.9b).
- No prompt text, prompt template, system_prompt, API key, or any
  other secret-bearing field. M3.9a stores prompt-version
  *metadata* only.
- No HTTP route. The 9-route M3.6b surface is unchanged.
- No `action_attempts` / `observed_outcomes` (M5).
- No `evidence_exports` / bundle writing (M7).
- No `frontend_ops/`. No `IncidentDetailResponse` change.
- No DB-level append-only trigger on `prompt_versions` in this
  slice. The table is intended to be append-only at the service
  layer (M3.9b), but the DB-level trigger pattern from M3.8 can be
  added in a follow-up if desired.

---

## 2. `prompt_versions` ↔ RFC §13.3

RFC §13.3 fixes the minimum prompt-versioning field set: `prompt_id`,
`prompt_version`, `target_agent`, `created_at`, `change_note`,
`regression_status`. M3.9a adds those plus a primary key.

| RFC §13.3 field | Migration column (`0007_prompt_versions.py`) | SQLAlchemy attribute (`PromptVersion`) | DB type / nullability | Notes |
|---|---|---|---|---|
| *(none — DB id)* | `id` | `id: Mapped[str]` | `String(64)` PK, NOT NULL | UUID4 hex string with prefix (chosen by future M3.9b service). Same shape as `recommendations.id`. |
| `prompt_id` | `prompt_id` | `prompt_id: Mapped[str]` | `String(128)`, NOT NULL, indexed (`ix_prompt_versions_prompt_id`) | Stable identifier for a prompt, e.g. `"stockout_recommender_v1"`. The same `prompt_id` may have many `prompt_version` rows — the unique constraint is on the triple. |
| `prompt_version` | `prompt_version` | `prompt_version: Mapped[str]` | `String(64)`, NOT NULL | Free-form version label (e.g. `"2026-05-03"`, `"v3-tightened-rationale"`). |
| `target_agent` | `target_agent` | `target_agent: Mapped[str]` | `String(128)`, NOT NULL, indexed (`ix_prompt_versions_target_agent`) | Identifier for the agent / kernel the prompt feeds (e.g. `"stockout_recommender"`). The future M3.10 LLM seam will read `target_agent` to pick the right prompt. |
| `change_note` | `change_note` | `change_note: Mapped[str]` | `String(512)`, NOT NULL | One-line human-readable note describing what changed in this version. **Not** a chain-of-thought field (per the M3.7 contract); 512 chars is enough for a commit-message-shaped note. |
| `regression_status` | `regression_status` | `regression_status: Mapped[str]` | `String(32)`, NOT NULL, CHECK `regression_status IN ('PASSING','FAILING','UNKNOWN')` (`ck_prompt_versions_regression_status`), indexed (`ix_prompt_versions_regression_status`) | Closed three-value vocabulary; the CHECK locks it at the DB layer. M3.9b service will decide whether to allow `FAILING` versions to be referenced from new recommendations. |
| `created_at` | `created_at` | `created_at: Mapped[datetime]` | `DateTime(timezone=True)`, NOT NULL, server default `CURRENT_TIMESTAMP`, indexed (`ix_prompt_versions_created_at`) | UTC. The index supports "latest registered prompt version" lookups. |

**Constraints:**

- **Unique** on `(prompt_id, prompt_version, target_agent)`
  (`uq_prompt_versions_prompt_version_target`). One prompt may have
  many version rows; one (prompt, version, target_agent) triple is
  unique. The same `prompt_version` label may legitimately attach to
  different prompts or different target agents.
- **CHECK** on `regression_status` (closed three-value vocabulary).

**Indexes:**

| Index name | Columns | Purpose |
|---|---|---|
| `ix_prompt_versions_prompt_id` | `(prompt_id)` | "Find all versions for prompt X" lookups. |
| `ix_prompt_versions_target_agent` | `(target_agent)` | M3.10 LLM seam picks the right prompt by target agent. |
| `ix_prompt_versions_regression_status` | `(regression_status)` | "Show me all currently-PASSING prompts" filtering. |
| `ix_prompt_versions_created_at` | `(created_at)` | "Latest prompt registered" / time-window queries. |
| *(implicit via UNIQUE)* | `(prompt_id, prompt_version, target_agent)` | Postgres builds a unique B-tree index from `uq_prompt_versions_prompt_version_target`. |

---

## 3. `recommendations.prompt_version_id` (beyond RFC §10.4)

| Field | Type | Notes |
|---|---|---|
| `prompt_version_id` | `String(64)`, **nullable**, FK → `prompt_versions.id` `ON DELETE RESTRICT`, indexed (`ix_recommendations_prompt_version_id`) | **N/A — added beyond RFC §10.4 to bind a recommendation to the prompt version that produced it.** Nullable in M3.9a so existing M3.6 recommendation rows remain valid and so the M3.6 service is **not** changed in this slice (M3.9b owns the binding). FK uses RESTRICT so a referenced prompt version cannot be deleted while any recommendation points at it. |

### Why nullable in M3.9a

1. **No backfill.** The M3.2 / M3.6 recommendation rows that already
   exist (in any deployed instance, in any seeded demo) were written
   before the registry existed. Nullability lets the migration land
   cleanly without a data-migration step.
2. **No service change in M3.9a.** Per the slice scope the M3.6
   service is intentionally untouched. M3.9b will populate
   `prompt_version_id` on new recommendation rows; M3.9a leaves
   every M3.9a-era insert at NULL.
3. **No "default prompt version" in M3.9a.** Picking a default
   requires a service-layer policy decision (which prompt? when?
   regression status check?) — that decision belongs to M3.9b.

### Why a real FK (not just a string column)

- DB-level referential integrity catches typos and orphan ids before
  they pollute the audit trail.
- `ON DELETE RESTRICT` is the correct contract: a prompt version
  that has been used by any recommendation must be retained for
  audit replay (mirrors the M3.2 `policy_decisions.recommendation_id`
  RESTRICT pattern).

---

## 4. Why `llm_call_logs` is deferred to M3.10

`llm_call_logs` records per-call telemetry (`model`,
`prompt_version`, `token_estimate`, `latency_ms` per RFC §13.2).
That table only makes sense once the LLM seam itself exists; M3.10
owns the seam. Adding `llm_call_logs` in M3.9a would produce an
empty table that nothing writes to — not useful, and would force
premature decisions about model ids, token-counting strategy, and
latency-recording boundaries.

When M3.10 lands:

- A new migration `0008_llm_call_logs` (or similar) creates the
  table with its own field set per RFC §13.2.
- A nullable `recommendations.llm_call_log_id` FK may be added then
  (also beyond RFC §10.4, mirroring the `prompt_version_id` pattern
  from M3.9a).
- The closed audit `after_json` shape from the M3.7 contract may be
  extended to include `llm_call_log_id` if useful.

---

## 5. Why `prompt_text` / provider secrets are not stored in M3.9a

- The M3.9a registry is **metadata**, not the prompt itself. The
  prompt body lives in source code (or in a future config store);
  the registry rows describe *which* prompt version was used at run
  time.
- Storing the rendered prompt body in the DB would create a write
  surface for arbitrary text, complicate the M3.7 evidence-ref
  contract (which forbids chain-of-thought / LLM prompt text in the
  evidence payload), and risk leaking PII or secret context if
  prompts ever interpolate user input.
- Storing API keys / API secrets / auth tokens in the DB is out of
  scope for v0.1; deployment-time secret stores (env vars,
  Kubernetes secrets, etc.) are the right home.

If a future slice genuinely needs to record the rendered prompt for
audit, it should:

1. Store a stable hash (`sha256`) of the rendered prompt — not the
   prompt body itself.
2. Document the decision in a fresh ADR.
3. Update the M3.7 contract's forbidden-keys list in the same PR so
   the new field is allowed without weakening the chain-of-thought
   ban.

---

## 6. Runtime behavior

**M3.9a does not change recommendation runtime behavior.**

- The M3.6a service (`run_stockout_recommendation`) is untouched.
- The M3.6b route (`POST /run-recommendation`) is untouched.
- New recommendation rows continue to leave `prompt_version_id` at
  NULL until M3.9b lands.
- The M3.7 evidence-ref contract is unchanged; the response shape
  (`RunRecommendationResponse`) is unchanged.
- The M3.8 append-only triggers on `recommendations` and
  `policy_decisions` are unchanged. Adding a nullable column is
  schema DDL, not a row-level UPDATE, so the row triggers do not
  fire on the M3.9a migration's `ALTER TABLE ... ADD COLUMN`
  statement.

---

## 7. Test coverage added in M3.9a

| Test file | What it locks |
|---|---|
| `test_prompt_versions_model_m3.py` | `PromptVersion.__tablename__`, exact column set, NOT NULL on every required column, unique constraint on `(prompt_id, prompt_version, target_agent)`, regression_status CHECK lists exactly `PASSING`/`FAILING`/`UNKNOWN`, useful indexes present, no prompt text / secret-bearing fields. Plus the recommendations side: `prompt_version_id` exists, is nullable, FK target + RESTRICT, indexed, and `llm_call_log_id` still absent. Plus a route-surface invariant + PUT/PATCH/DELETE guard. |
| `test_prompt_versions_migration_m3.py` | `0007_prompt_versions.py` exists; revision = `"0007_prompt_versions"` (≤ 32 chars); `down_revision = "0006_recommendation_guards"`; creates exactly the new `prompt_versions` table; adds nullable `recommendations.prompt_version_id` with FK + RESTRICT + index; unique + CHECK constraints present; no `llm_call_logs` / `action_attempts` / `observed_outcomes` / `evidence_exports` mentioned; no L1 path references; does not touch the M2.10 / M3.8 triggers; does not seed prompt rows. |
| `test_alembic_revisions.py` (extended) | Head is now `0007_prompt_versions`; chain is `baseline → identity → ops → audit_trigger → recommendations → recommendation_guards → prompt_versions`; future-table substring scan now also runs against `0007`; `prompt_versions` removed from the forbidden-future-tables set. |
| `test_alembic_scaffold.py` (extended) | The on-disk revision file list now includes `0007_prompt_versions.py`. |
| `test_models.py` (extended) | `prompt_versions` is now in `ALLOWED_TABLES` and dropped from `FORBIDDEN_FUTURE_TABLES`. |
| `test_recommendation_models_m3.py` (extended) | `recommendations` column set now includes `prompt_version_id`; the previous "no prompt or LLM fields" check was narrowed to "no `llm_call_log_id` yet" (M3.10's slot). The metadata "no prompt_versions / no llm_call_logs" check was narrowed similarly. |
| `test_live_db_infra.py` (extended) | The live `alembic_version` head check now expects `"0007_prompt_versions"`. |

---

## 8. Follow-ups for M3.9b / M3.10

1. **M3.9b — service binding.** The M3.6 service should:
   - read or seed a default prompt version row for the stockout
     kernel (target_agent = `"stockout_recommender"` or similar);
   - populate `recommendations.prompt_version_id` on every new
     recommendation row;
   - continue to leave the column nullable for backwards
     compatibility (or flip it to NOT NULL via a migration once
     all live rows are backfilled — explicit human decision).
2. **DB-level append-only trigger on `prompt_versions`.** Pattern is
   M3.8-shaped. Optional but consistent: prompt versions are
   immutable records ("this is the prompt as it was on date X"); a
   `BEFORE UPDATE OR DELETE` trigger keeps the registry honest.
   Could land in the same M3.9b PR or a separate hardening slice.
3. **M3.10 — `llm_call_logs` table.** Per RFC §13.2: `model`,
   `prompt_version`, `token_estimate`, `latency_ms`. The M3.10 PR
   should also extend the M3.7 evidence-ref contract's forbidden-keys
   list if the audit `after_json` is to carry `llm_call_log_id`.
4. **`recommendations.llm_call_log_id` (M3.10).** Mirror the
   `prompt_version_id` pattern: nullable, FK to `llm_call_logs.id`,
   RESTRICT on delete, indexed.
5. **Closed `target_agent` vocabulary.** Today `target_agent` is a
   free-form `String(128)`. If the agent vocabulary stays small
   (just `stockout_recommender` and a handful of future agents), a
   future hardening slice could add `ck_prompt_versions_target_agent`.
   Not blocking M3.9b.

---

*End of M3.9a prompt-version field mapping.*
