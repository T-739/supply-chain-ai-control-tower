# M3.10a DB Field Mapping — `llm_call_logs` & nullable `recommendations.llm_call_log_id`

**Slice:** M3.10a — LLM Call Log persistence placeholder only.
**Status:** DB schema only. **No LLM provider call, no service /
repository / route, no prompt text / template / response storage,
no API keys / secrets, no recommendation runtime change.**
**Date:** 2026-05-03.
**Source of truth:** RFC §13.2 ("LLM Call Logging") +
`PRODUCT_ACCEPTANCE_MATRIX.md` §M3 (M3.10) + the M3.1a contract
§3 / §10.
**Companion documents:**
[M3_TRUTH_RECOMMENDATION_CONTRACT.md](M3_TRUTH_RECOMMENDATION_CONTRACT.md),
[M3_2_FIELD_MAPPING.md](M3_2_FIELD_MAPPING.md),
[M3_7_EVIDENCE_REF_CONTRACT.md](M3_7_EVIDENCE_REF_CONTRACT.md),
[M3_9_PROMPT_VERSION_FIELD_MAPPING.md](M3_9_PROMPT_VERSION_FIELD_MAPPING.md),
[ADR/ADR-006-recommendation-strategy.md](ADR/ADR-006-recommendation-strategy.md).

---

## 1. Scope

What this slice adds:

- New SQLAlchemy model `LLMCallLog` in
  `backend_ops/app/models/llm_call_logs.py`.
- New Alembic migration `0008_llm_call_logs` creating
  `llm_call_logs` plus a nullable
  `recommendations.llm_call_log_id` FK.
- Updates to `backend_ops/app/models/__init__.py` so Alembic
  `Base.metadata` reflects the new table.
- Updates to existing alembic / model invariant tests so the linear
  chain ends at `0008_llm_call_logs` and `llm_call_logs` is in the
  allowed-tables set.
- New focused tests:
  `backend_ops/tests/test_llm_call_logs_model_m3.py` and
  `backend_ops/tests/test_llm_call_logs_migration_m3.py`.

What this slice does **not** add:

- **No LLM provider call.** No `openai`/`anthropic`/Azure/Vertex
  SDK import, no HTTP client, no API key handling.
- **No service / repository / API route.** The M3.6/M3.9b service
  is unchanged; the run-recommendation endpoint surface is
  unchanged.
- **No service binding.** Every fresh recommendation continues to
  insert `llm_call_log_id = NULL`.
- **No prompt text / rendered prompt / LLM response / chain-of-thought
  storage.** The table stores call *metadata* only.
- **No API keys / secrets / credentials.** Deployment-time secret
  stores own those.
- **No `RecommendationRead` / `RunRecommendationResponse` change.**
  The endpoint response does not surface `llm_call_log_id` in
  M3.10a.
- **No audit `after_json` change.** The closed M3.7 audit shape is
  intact; M3.10b+ may add `llm_call_log_id` to the required-keys
  list with a contract update.
- **No DB-level append-only trigger on `llm_call_logs`** in this
  slice. Could be added in a follow-up mirroring the M3.8 pattern
  if desired.
- **No `frontend_ops/`. No `IncidentDetailResponse` change.**

---

## 2. `llm_call_logs` ↔ RFC §13.2

RFC §13.2 fixes the minimum LLM-call-log field set: `model`,
`prompt_version`, `token_estimate`, `latency_ms`. M3.10a adds those
plus a primary key, an FK to the prompt registry (so each call ties
to a registered prompt), a closed `call_status`, and a `created_at`.

| RFC §13.2 field | Migration column (`0008_llm_call_logs.py`) | SQLAlchemy attribute (`LLMCallLog`) | DB type / nullability | Notes |
|---|---|---|---|---|
| *(none — DB id)* | `id` | `id: Mapped[str]` | `String(64)` PK, NOT NULL | UUID4 hex string with prefix (chosen by future M3.10b service if it lands). |
| `prompt_version` | `prompt_version_id` | `prompt_version_id: Mapped[str]` | `String(64)`, NOT NULL, FK → `prompt_versions.id` `ON DELETE RESTRICT`, indexed (`ix_llm_call_logs_prompt_version_id`) | Real FK rather than a free-form `prompt_version` string — keeps referential integrity honest and lets a reviewer recover the prompt's `change_note` / `regression_status` from the M3.9a registry. RESTRICT preserves the registry row while any LLM call references it. |
| `model` | `model` | `model: Mapped[str]` | `String(128)`, NOT NULL, indexed (`ix_llm_call_logs_model`) | Provider model identifier as a string (e.g. `"claude-opus-4-7"`, `"gpt-5"`). No SDK type, no provider config. |
| `token_estimate` | `token_estimate` | `token_estimate: Mapped[int \| None]` | `Integer`, **nullable** | NULL when the provider did not surface a token count or when the seam ran in a no-op mode. |
| `latency_ms` | `latency_ms` | `latency_ms: Mapped[int \| None]` | `Integer`, **nullable** | NULL when latency was not measured (e.g. SKIPPED rows). |
| *(none — beyond §13.2 closed status)* | `call_status` | `call_status: Mapped[str]` | `String(32)`, NOT NULL, server default `'RECORDED'`, CHECK `call_status IN ('RECORDED','FAILED','SKIPPED')` (`ck_llm_call_logs_call_status`), indexed (`ix_llm_call_logs_call_status`) | **N/A — added beyond RFC §13.2.** Closed three-value vocabulary. `RECORDED` = the call ran and metadata was captured. `FAILED` = the call attempted but errored. `SKIPPED` = the seam intentionally bypassed the LLM (e.g. rules-first fallback). Closed at the schema layer AND at the DB layer. |
| *(none — DB created_at)* | `created_at` | `created_at: Mapped[datetime]` | `DateTime(timezone=True)`, NOT NULL, server default `CURRENT_TIMESTAMP`, indexed (`ix_llm_call_logs_created_at`) | UTC. The index supports "latest LLM call" / time-window lookups. |

**Constraints:**

- **CHECK** on `call_status` (closed three-value vocabulary).
- **FK** `fk_llm_call_logs_prompt_version_id` → `prompt_versions.id`
  with `ON DELETE RESTRICT`.

**Indexes:**

| Index name | Columns | Purpose |
|---|---|---|
| `ix_llm_call_logs_prompt_version_id` | `(prompt_version_id)` | "Find all LLM calls for prompt version X" lookups; supports the FK. |
| `ix_llm_call_logs_model` | `(model)` | Cost / volume analytics by model identifier. |
| `ix_llm_call_logs_call_status` | `(call_status)` | "Show me all currently-FAILED calls" filtering. |
| `ix_llm_call_logs_created_at` | `(created_at)` | Time-window queries. |

---

## 3. `recommendations.llm_call_log_id` (beyond RFC §10.4)

| Field | Type | Notes |
|---|---|---|
| `llm_call_log_id` | `String(64)`, **nullable**, FK → `llm_call_logs.id` `ON DELETE RESTRICT`, indexed (`ix_recommendations_llm_call_log_id`) | **N/A — added beyond RFC §10.4 to bind a recommendation to the LLM call (if any) that influenced it.** Nullable in M3.10a — the rules-first M3.6/M3.9b service does not invoke an LLM, so every fresh recommendation inserts `NULL`. FK uses RESTRICT so a referenced log row cannot be deleted while any recommendation points at it. Mirrors the M3.9a `prompt_version_id` pattern exactly. |

### Why nullable in M3.10a

1. **No service binding.** Per the slice scope the M3.6/M3.9b
   service is intentionally untouched. No code path writes to
   `llm_call_log_id`; every M3.10a-era insert leaves it NULL.
2. **No backfill.** Existing recommendation rows stay valid (column
   defaults to NULL).
3. **Rules-first remains the default** (ADR-006). The kernel runs
   without an LLM; an optional LLM seam — when it lands in M3.10b+
   on explicit request — would write an `llm_call_logs` row first
   and then bind the recommendation to it.

### Why a real FK (not just a string column)

- DB-level referential integrity catches typos and orphan ids.
- `ON DELETE RESTRICT` is the correct contract: an LLM call log
  that has been used by any recommendation must be retained for
  audit replay (mirrors the M3.9a `prompt_version_id` and M3.2
  `policy_decisions.recommendation_id` patterns).

---

## 4. Why prompt text / templates / responses / secrets are NOT stored

Same posture as the M3.9a registry, with extra emphasis because the
LLM-call log table is the place a future careless slice would be
tempted to dump rendered prompts and raw responses:

- **Prompt text / templates / rendered prompts** belong in source
  code (or a future immutable config store), not in a frequently-
  written log table. Storing the body would also conflict with the
  M3.7 evidence-ref contract (which forbids chain-of-thought / LLM
  prompt text in the evidence payload). If a future slice genuinely
  needs an audit-shaped record of the rendered prompt, store a
  hash, not the body — and document the decision in a fresh ADR
  plus an M3.7 contract update.
- **LLM responses / completion text** carry the same risks (PII,
  secret context interpolated into prompts, large blobs that bloat
  audit timelines). Future slices that need response text for
  audit should hash it, sample structured fields, or store it in a
  separate object store with explicit retention.
- **API keys / API secrets / credentials** belong in deployment-time
  secret stores (env vars, Kubernetes secrets, Vault), never in the
  DB. The seam (when it ships) reads keys from env at startup, not
  from `llm_call_logs`.

The M3.10a model + migration tests both lock these absences via
parametrized substring scans.

---

## 5. Runtime behavior

**M3.10a does not change recommendation runtime behavior.**

- The M3.6/M3.9b service (`run_stockout_recommendation`) is
  untouched — the recommendation still binds to the seeded
  `prompt_versions` row (M3.9b) and inserts
  `llm_call_log_id = NULL`.
- The M3.6b route (`POST /run-recommendation`) is untouched.
- The M3.7 evidence-ref contract is unchanged; the response shape
  (`RunRecommendationResponse`) is unchanged.
- The M2.10 / M3.8 append-only triggers (`audit_logs`,
  `recommendations`, `policy_decisions`) are unchanged. Adding a
  nullable column on `recommendations` is schema DDL
  (`ALTER TABLE ... ADD COLUMN`), not a row-level UPDATE, so the
  row triggers do not fire on the M3.10a migration's add-column
  statement.
- The rules-first kernel remains the default (ADR-006).

---

## 6. Test coverage added in M3.10a

| Test file | What it locks |
|---|---|
| `test_llm_call_logs_model_m3.py` | `LLMCallLog.__tablename__`, exact column set, NOT NULL on every required column, `token_estimate` / `latency_ms` nullable + Integer type, FK target + RESTRICT, call_status CHECK lists exactly `RECORDED`/`FAILED`/`SKIPPED`, all four indexes present, no prompt text / response / secret-bearing fields. Plus the recommendations side: `llm_call_log_id` exists, is nullable, FK target + RESTRICT, indexed. Plus a route-surface invariant + PUT/PATCH/DELETE guard. |
| `test_llm_call_logs_migration_m3.py` | `0008_llm_call_logs.py` exists; revision = `"0008_llm_call_logs"` (≤ 32 chars); `down_revision = "0007_prompt_versions"`; creates exactly the new `llm_call_logs` table; adds nullable `recommendations.llm_call_log_id` with FK + RESTRICT + index; FK from `llm_call_logs.prompt_version_id` to `prompt_versions.id`; closed `call_status` CHECK (M3.1a-locked); five expected indexes; no `action_attempts` / `observed_outcomes` / `evidence_exports` mentioned; no provider SDK / prompt body / secret references; no L1 path references; does not touch the M2.10 / M3.8 triggers; does not seed; does not alter `prompt_versions`. |
| `test_alembic_revisions.py` (extended) | Head is now `0008_llm_call_logs`; chain extended to 8 revisions; future-table substring scan now also runs against `0008`; `llm_call_logs` removed from the forbidden-future-tables set. |
| `test_alembic_scaffold.py` (extended) | The on-disk revision file list now includes `0008_llm_call_logs.py`. |
| `test_models.py` (extended) | `llm_call_logs` is now in `ALLOWED_TABLES` and dropped from `FORBIDDEN_FUTURE_TABLES`. |
| `test_recommendation_models_m3.py` (extended) | `recommendations` column set now includes `llm_call_log_id`; the previous "no llm_call_log_id" check was flipped to "llm_call_log_id is nullable"; the metadata "no llm_call_logs yet" check was flipped to "llm_call_logs is registered after M3.10a". |
| `test_recommendation_evidence_contract_m3.py` (extended) | The M3.7 "no unexpected DB table" set now includes `llm_call_logs`. |
| `test_prompt_versions_model_m3.py` (extended) | The previous "recommendations does not have llm_call_log_id yet" check was flipped to assert it exists and is nullable; the metadata check was narrowed to action / outcome / export only. |
| `test_prompt_version_binding_m3.py` (extended) | The on-disk migration list and the metadata negative check both updated to allow `llm_call_logs`. |
| `test_live_db_infra.py` (extended) | The live `alembic_version` head check now expects `"0008_llm_call_logs"`. |

---

## 7. Follow-ups after M3.10a

1. **Optional LLM seam (M3.10b on explicit request).** A small
   pure-Python `Provider` interface in `backend_ops/app/llm/`
   (no SDK dependency, default `NullProvider` that always returns
   `SKIPPED`) could be added without changing the kernel. The seam
   would write an `llm_call_logs` row when invoked and bind the
   recommendation via `llm_call_log_id`.
2. **DB-level append-only trigger on `llm_call_logs`.** Pattern is
   M3.8-shaped. LLM call logs are immutable records of what
   happened at run time; a `BEFORE UPDATE OR DELETE` trigger would
   keep the log honest. Optional but consistent.
3. **Audit `after_json` extension.** Today the
   `recommendation.run` audit row carries `model_version` and
   `policy_version` but not `prompt_version_id` or `llm_call_log_id`.
   M3.10b+ should consider adding both, with a coordinated update
   to the M3.7 evidence-ref contract.
4. **Closed `model` vocabulary.** Today `model` is a free-form
   `String(128)`. If the deployment supports a small set of
   approved models (e.g. `claude-opus-4-7`, `claude-haiku-4-5`,
   `gpt-5`), a future hardening slice could add a CHECK or a
   reference table. Not blocking M3.10b.
5. **No live-DB write test for `llm_call_logs` yet.** The M3.10a
   live test only proves the migration applies cleanly and the
   recommendation run still inserts `llm_call_log_id = NULL`.
   Inserting a real `llm_call_logs` row would have meaningful
   content only once a seam binds the column; the static tests
   plus M3.9b's live binding tests already cover the FK shape.
6. **Pre-M3.10a recommendation rows.** None exist in v0.1 demo
   flows (the seed produces no recommendations). If a future
   environment carries recommendations from before M3.10a landed,
   their `llm_call_log_id` is NULL by default — same posture as
   `prompt_version_id` after M3.9a.

---

*End of M3.10a LLM call log field mapping.*
