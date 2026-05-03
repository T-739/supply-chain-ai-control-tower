# M3 Closeout Audit

**Workspace:** `supply-chain-ai-control-tower` (productization workspace
copied from the final course baseline `supply-chain-twin-D3_pathc`).
**Audit date:** 2026-05-03.
**HEAD at audit time:** `b558791 feat: add M3 LLM call log persistence
placeholder`.
**Working tree:** clean (no tracked or untracked changes after the
M3.10a commit landed).
**Companion documents:**
[M3_TRUTH_RECOMMENDATION_CONTRACT.md](M3_TRUTH_RECOMMENDATION_CONTRACT.md)
(M3.1a contract),
[M3_1B_SCHEMA_MAPPING.md](M3_1B_SCHEMA_MAPPING.md),
[M3_2_FIELD_MAPPING.md](M3_2_FIELD_MAPPING.md),
[M3_7_EVIDENCE_REF_CONTRACT.md](M3_7_EVIDENCE_REF_CONTRACT.md),
[M3_9_PROMPT_VERSION_FIELD_MAPPING.md](M3_9_PROMPT_VERSION_FIELD_MAPPING.md),
[M3_10_LLM_CALL_LOG_FIELD_MAPPING.md](M3_10_LLM_CALL_LOG_FIELD_MAPPING.md),
[M2_CLOSEOUT_AUDIT.md](M2_CLOSEOUT_AUDIT.md),
[PRODUCTIZATION_BOUNDARY.md](PRODUCTIZATION_BOUNDARY.md),
[PRODUCT_ACCEPTANCE_MATRIX.md](PRODUCT_ACCEPTANCE_MATRIX.md).

This document is the read-only evidence record for the M3 closeout.
Every claim below cites a command output collected during the audit;
no application or test code was modified.

---

## 1. Executive verdict

- **M3 is complete.** All slices M3.1a → M3.10a are landed and
  reflected in the route surface, alembic chain, model registry,
  and test suites.
- **M3 is ready for M4** (Operator Console MVP — `frontend_ops/`).
- **No blockers.** The follow-ups in §11 (`human_decisions` /
  `prompt_versions` / `llm_call_logs` DB-level append-only triggers,
  optional M3.10b no-op LLM seam, audit `after_json` extension
  deciding whether to carry `prompt_version_id` /
  `llm_call_log_id`, `policy_decisions.reason_code` DB CHECK) are
  hardening niceties, not M3 acceptance gates.
- **Boundary intact.** B5 stays GET-only, no L1 research-core
  import / read / write, no Path B/C runtime import, no LLM
  provider SDK import, no action / outcome / evidence-export
  leakage.
- **1200 normal `backend_ops` tests pass (1 skipped — the
  env-var-gated live module). 16 gated live-DB tests pass against
  a real Postgres on `localhost:5432`. B5 GET-only route scan
  (2 tests) passes.**

---

## 2. Audit scope

This audit covers, with command-level evidence:

- **M3 slice sequence** — M3.1a through M3.10a, one commit per
  slice.
- **`/ops` route surface** — exact 9-route inventory; HTTP method
  set; no PUT/PATCH/DELETE.
- **B5 / L1 boundary** — read-only B5 BFF unchanged; runtime
  imports do not touch the L1 research core.
- **Alembic chain** — eight linear revisions from `0001_baseline`
  to `0008_llm_call_logs`; live downgrade-then-upgrade rebuild.
- **Truth / record-type separation** — OracleTruth /
  GovernanceTruth / EffectiveDecision / HumanSignedDecision /
  ObservedOutcome / AuditLog.
- **Recommendation run end-to-end behavior** — service composes
  M3.4 kernel + M3.5 policy gate + M3.6a service + M3.6b route +
  M3.9b prompt-version binding; one recommendation + one policy
  decision + one `audit_logs` row per call.
- **Append-only DB hardening** — M2.10 `audit_logs` trigger
  preserved; M3.8 triggers added on `recommendations` and
  `policy_decisions`.
- **Prompt registry + LLM placeholder** — `prompt_versions`
  registry, default seed row, and the `llm_call_logs` placeholder
  with no service binding.
- **Future-milestone leak check** — confirmation that M5 (action /
  outcome), M7 (evidence export), and `frontend_ops/` are not
  partially implemented.

---

## 3. Command evidence

Each subsection includes the command and the relevant excerpt of
its output. All commands were re-run against the current tree on
the audit date.

### 3.1 Git state

```
$ git status --short
(empty)

$ git log --oneline -15
b558791 feat: add M3 LLM call log persistence placeholder
d00bc59 feat: bind M3 recommendations to prompt versions
741850a feat: add M3 prompt version registry schema
3013b2a feat: harden M3 recommendation records append-only
a6d64ab test: harden M3 recommendation evidence contract
6cd8c70 feat: add M3 run recommendation endpoint
4396a18 feat: add M3 recommendation run service
c047e22 feat: add M3 stockout policy gate
d0847eb feat: add M3 stockout rules kernel
c91c2ef feat: add M3 recommendation repositories
781de8b feat: add M3 recommendation persistence schema
906df78 feat: add M3 recommendation truth schemas
62fb3fb docs: add M3 truth recommendation contract
e133678 docs: add M2 closeout documentation
e01d55a feat: harden audit logs append-only at DB level
```

The 13 visible M3 commits land in the documented M3.1a → M3.10a
order on top of M2's closeout.

### 3.2 Alembic chain

```
$ ls -1 backend_ops/alembic/versions/*.py | xargs -n1 basename
0001_baseline.py
0002_identity_tables.py
0003_initial_ops_tables.py
0004_audit_logs_append_only.py
0005_recommendations.py
0006_recommendation_guards.py
0007_prompt_versions.py
0008_llm_call_logs.py

$ alembic -c backend_ops/alembic.ini heads
0008_llm_call_logs (head)
```

Linear chain, head `0008_llm_call_logs`. Locked statically by
`test_alembic_revisions.py::test_revision_chain_is_linear_baseline_to_llm_call_logs`
and `test_alembic_heads_reports_llm_call_logs_as_head`.

### 3.3 Route surface

```
$ python3 - <<'PY'
from backend_ops.app.main import app
from starlette.routing import Route
for r in app.routes:
    if isinstance(r, Route) and r.path.startswith("/ops"):
        for m in sorted(r.methods or set()):
            if m in {"GET","POST","PUT","PATCH","DELETE"}:
                print(f"{m:6s} {r.path}")
PY
GET    /ops/health
GET    /ops/incidents
POST   /ops/incidents
GET    /ops/incidents/{incident_id}
GET    /ops/incidents/{incident_id}/audit
POST   /ops/incidents/{incident_id}/events
POST   /ops/incidents/{incident_id}/human-decision
POST   /ops/incidents/{incident_id}/run-recommendation
POST   /ops/incidents/{incident_id}/status-transition
TOTAL: 9 routes
```

Nine routes total: 4 `GET`, 5 `POST`, 0 PUT/PATCH/DELETE. Matches
§4 below.

### 3.4 `Base.metadata` table set

```
$ python3 -c "from backend_ops.app import models; from backend_ops.app.db.base import Base; print(sorted(Base.metadata.tables))"
['audit_logs', 'events', 'human_decisions', 'incidents',
 'llm_call_logs', 'organizations', 'policy_decisions',
 'prompt_versions', 'recommendations', 'roles', 'users']
```

11 product tables. No `action_attempts` / `observed_outcomes` /
`evidence_exports` / supply-network tables. Locked statically by
`test_models.py::test_metadata_contains_exactly_the_allowed_tables`.

### 3.5 Static tests

Live-DB env vars explicitly unset before the run.

```
$ unset OPS_RUN_LIVE_DB_TESTS
$ unset OPS_DATABASE_URL
$ python3 -m pytest backend_ops/tests -q
... [100%]
1200 passed, 1 skipped in 1.54s

$ python3 -m pytest backend/tests/test_route_scan_get_only.py -q
.. [100%]
2 passed in 0.15s
```

The single skip is the env-var-gated module
`backend_ops/tests/test_live_db_infra.py`; this is by design.

### 3.6 Boundary grep — L1 / Path B-C

```
$ grep -RInE "^\\s*(from|import)\\s+(data\\.cases|evaluation|src\\.evaluation|\
action_code_mapper|src\\.action_code_mapper|src\\.event_loop_c|src\\.session)" \
    backend_ops/app
(no offenders)
```

No runtime import of L1 research core or Path B/C runtime modules
from anything under `backend_ops/app/`. Locked at every milestone
by `backend_ops/tests/test_runtime_boundary.py`'s parametrized AST
sweep.

### 3.7 Boundary grep — LLM provider SDKs

```
$ grep -RInE "^\\s*(from|import)\\s+(openai|anthropic|google\\.genai|cohere|mistralai)" \
    backend_ops/app
(no LLM SDK imports)
```

Confirmed: M3 is rules-first per ADR-006. No provider SDK is
imported anywhere in the runtime path. The M3.10a `llm_call_logs`
table is a persistence placeholder only.

### 3.8 Future-milestone leak grep

```
$ grep -RInE "execute-action|record-outcome|export-bundle|\
action_attempts|observed_outcomes|evidence_exports" \
    backend_ops/app/api backend_ops/app/services \
    backend_ops/app/repositories backend_ops/app/models
backend_ops/app/models/recommendations.py:16:- an `action_attempts` \
or `observed_outcomes` table (M5);
```

The single match is a docstring comment in
`models/recommendations.py` framing those tables as out-of-scope
for M3. No live route, schema, model, repo, or service implements
or references these concepts at runtime.

### 3.9 Live DB result

Local Postgres was reachable on the audit host (`nc -z localhost
5432` succeeded; existing Compose container left over from M3.8 /
M3.9b / M3.10a verification).

```
$ OPS_RUN_LIVE_DB_TESTS=1 \
  OPS_DATABASE_URL=postgresql+psycopg://control_tower:control_tower@localhost:5432/control_tower \
  python3 -m pytest backend_ops/tests/test_live_db_infra.py -v
... [100%]
16 passed in 23.82s
```

Test breakdown:

- **M1.9 baseline (5)** — `alembic downgrade base` + `upgrade head`
  reaches `0008_llm_call_logs`; seed runs idempotently; ADR-005
  emails present; ADR-007 stockout-only; every-incident-has-
  event-and-audit.
- **M2.10 `audit_logs` trigger (3)** — UPDATE rejected; DELETE
  rejected; INSERT still works.
- **M3.6 / M3.8 recommendation pipeline (5)** — full run-pair +
  audit insert; `recommendations` / `policy_decisions` UPDATE
  rejected; `recommendations` / `policy_decisions` DELETE
  rejected.
- **M3.9b prompt-version binding (2)** — seed writes the default
  stockout-recommender prompt version; real recommendation run
  binds `prompt_version_id` to the seeded row.
- **M3.10a LLM call log placeholder (1)** — `llm_call_logs`
  accepts a valid INSERT referencing the seeded prompt version;
  a fresh recommendation run still leaves
  `recommendations.llm_call_log_id = NULL`.

---

## 4. M3 scope completed (slice-by-slice)

| Slice | One-line summary |
|---|---|
| **M3.1a** Truth/Recommendation Contract | Pinned the M3 truth-type semantics, RFC §10.4 field-mapping plan, audit event name, and read-shape decision before any M3 schema work. (Doc only.) |
| **M3.1b** Product Truth / Recommendation Schemas | Added Pydantic v2 read / response schemas (`OracleTruthRef`, `GovernanceTruth`, `PolicyDecisionRef`, `EffectiveDecisionRef`, `ObservedOutcomeRef`, `RecommendationRead`, `PolicyDecisionRead`, `RunRecommendationResponse`) + closed-vocabulary constants. No DB tables. |
| **M3.2** Recommendation / PolicyDecision Tables | Created `recommendations` and `policy_decisions` SQLAlchemy models + Alembic migration `0005_recommendations`. `policy_decisions.recommendation_id` UNIQUE FK preserves the 1:1 run-pair contract. |
| **M3.3** Recommendation / PolicyDecision Repositories | Insert/read-only repositories: `add` / `get_by_id` / `list_for_incident` / `get_latest_for_incident` / `get_by_recommendation_id`. No `update` / `delete` / `set_*` helpers. |
| **M3.4** Stockout Rules Kernel | Pure deterministic kernel: `classify_risk`, `select_action`, `recommend_for_stockout`. No DB / clock / random / network. |
| **M3.5** Policy Gate Kernel | Pure deterministic gate: `route_stockout_policy` plus `build_stockout_policy_input_from_draft` adapter. Closed five-value `POLICY_REASON_CODES`. |
| **M3.6a** Recommendation Run Service | Service composing kernel + gate + repos + audit service. Exactly one recommendation + one policy decision + one `audit_logs` row per call (event `recommendation.run`). Service does not commit / rollback / mutate prior rows. |
| **M3.6b** Run Recommendation API | `POST /ops/incidents/{id}/run-recommendation`. Requires `X-Demo-User-Email`; passes `actor_type="USER"` + `actor_id=user.id` to the service; returns `RunRecommendationResponse`. |
| **M3.7** Evidence-Ref / Payload Contract | Pinned the four `recommendations` JSONB minimum shapes + the `audit_logs.after_json` shape; added `operations_output_json.rationale_summary` (closed mapping). No payload duplication, no chain-of-thought, no L1 / LLM text. |
| **M3.8** DB Append-Only Hardening | PostgreSQL `BEFORE UPDATE OR DELETE` triggers on `recommendations` and `policy_decisions`. Mirrors M2.10 pattern. UPDATE / DELETE rejected with explicit messages. |
| **M3.9a** Prompt Version Registry Schema | `prompt_versions` table + nullable `recommendations.prompt_version_id` FK. Closed three-value `regression_status` CHECK. Metadata only — no prompt text / templates / secrets. |
| **M3.9b** Prompt Version Seed + Binding | Default `pv_stockout_recommender_1_0` seeded via insert-if-missing. M3.6a service now looks up the latest PASSING prompt version and raises `ConflictError` if none — no silent NULL. API surfaces `recommendation.prompt_version_id`. |
| **M3.10a** LLM Call Log Placeholder | `llm_call_logs` table + nullable `recommendations.llm_call_log_id` FK. Closed three-value `call_status` CHECK. No service binding — every fresh recommendation leaves `llm_call_log_id = NULL`. No LLM provider SDK imported. |

---

## 5. Final route surface (verification)

The nine `/ops` routes registered on the live FastAPI app:

| # | Method | Path | Slice |
|---|---|---|---|
| 1 | `GET`  | `/ops/health` | M1 |
| 2 | `POST` | `/ops/incidents` | M2.2 |
| 3 | `GET`  | `/ops/incidents` | M2.3 |
| 4 | `GET`  | `/ops/incidents/{incident_id}` | M2.4 |
| 5 | `POST` | `/ops/incidents/{incident_id}/events` | M2.5 |
| 6 | `POST` | `/ops/incidents/{incident_id}/status-transition` | M2.6 |
| 7 | `POST` | `/ops/incidents/{incident_id}/human-decision` | M2.7 |
| 8 | `GET`  | `/ops/incidents/{incident_id}/audit` | M2.8 |
| 9 | `POST` | `/ops/incidents/{incident_id}/run-recommendation` | M3.6b |

**Confirmed: no PUT, no PATCH, no DELETE on any `/ops` path.** This
is locked structurally by:

- `backend_ops/tests/test_health.py::test_only_expected_write_routes_registered`
- `backend_ops/tests/test_seed_script_boundary.py::test_only_expected_write_methods_on_app`
- `backend_ops/tests/test_services.py::test_route_surface_matches_m2_8_expectation`
- `backend_ops/tests/test_product_invariants_m2.py::test_invariant_1_route_surface_matches_m2_contract`
- `backend_ops/tests/test_product_invariants_m2.py::test_invariant_1_no_put_patch_delete_under_ops`
- (plus the per-slice surface-pin tests in each M3 module)

---

## 6. Final Alembic state

Linear chain through `0008_llm_call_logs`:

```
base
 └─ 0001_baseline                  (M1.4 — empty)
     └─ 0002_identity_tables        (M1.5 — organizations, roles, users)
         └─ 0003_initial_ops_tables (M1.6 — incidents, events, audit_logs, human_decisions)
             └─ 0004_audit_logs_append_only (M2.10 — audit trigger)
                 └─ 0005_recommendations (M3.2 — recommendations, policy_decisions)
                     └─ 0006_recommendation_guards (M3.8 — rec/policy triggers)
                         └─ 0007_prompt_versions (M3.9a — registry table)
                             └─ 0008_llm_call_logs ← head (M3.10a)
```

- Live `alembic upgrade head` reaches `0008_llm_call_logs` cleanly
  (§3.9 first test).
- Every revision id ≤ 32 chars (locked by
  `test_every_revision_id_fits_alembic_version_num`).
- Each `down_revision` chains directly to its predecessor
  (locked by `test_each_revisions_down_revision_pointer_is_correct`).

---

## 7. Final DB tables

**Present on `Base.metadata` after M3.10a (11 tables):**

| Table | Slice | Notes |
|---|---|---|
| `organizations` | M1.5 | Identity. |
| `roles` | M1.5 | Identity. |
| `users` | M1.5 | Identity (seeded ADR-005 demo users). |
| `incidents` | M1.6 | Operational events (RFC §10.4). |
| `events` | M1.6 | Append-only event history. |
| `audit_logs` | M1.6, hardened M2.10 | Append-only at service / repo / DB layer. |
| `human_decisions` | M1.6 / M2.7 | Append-only at service / repo. **DB trigger deferred** (§11). |
| `recommendations` | M3.2, hardened M3.8 | + nullable `prompt_version_id` (M3.9a, populated by M3.9b) + nullable `llm_call_log_id` (M3.10a, NULL). |
| `policy_decisions` | M3.2, hardened M3.8 | UNIQUE on `recommendation_id`. |
| `prompt_versions` | M3.9a | Metadata only — closed `regression_status` CHECK. |
| `llm_call_logs` | M3.10a | Placeholder; closed `call_status` CHECK. |

**Explicitly absent (future milestones):**

| Table | Owned by | Status after M3 |
|---|---|---|
| `action_attempts` | M5 | Not registered, not migrated, no service / repo / route. |
| `observed_outcomes` | M5 | Not registered, not migrated, no service / repo / route. |
| `evidence_exports` | M7 | Not registered, not migrated, no exporter, no `POST /export-bundle`. |
| `supply_networks` / `suppliers` / `warehouses` / `carriers` / `customer_zones` / `inventory` / `cost_policies` / `sla_policies` | M6 | Not registered, no `/ops/networks` CRUD. |
| Bundles-as-DB-table | n/a | Bundles remain filesystem evidence packages per ADR-003 / boundary §2.5; not represented as a DB table. |

Locked by `test_models.py::test_metadata_contains_exactly_the_allowed_tables`
+ `test_metadata_does_not_contain_future_tables[*]` (parametrized
over the future-table set).

---

## 8. Truth / record separation audit

Per `M3_TRUTH_RECOMMENDATION_CONTRACT.md` §4. Each row below was
verified against the M3 implementation.

| Truth type | Storage in M3 | Audit verdict |
|---|---|---|
| **OracleTruth** | L1 only (`data/cases/`). | **PASS.** No DB table in `backend_ops/`; no runtime import or read of `data/cases/`. Locked by §3.6 grep + `test_runtime_boundary.py`. |
| **GovernanceTruth** | Immutable JSONB snapshot inside `recommendations.governance_truth_json`. | **PASS.** Per M3.7 the field is locked to the M3.1b `GovernanceTruth` Pydantic shape. M3.8 DB trigger rejects UPDATE/DELETE on the row, so the snapshot is byte-immutable at three layers (service, repo, DB). Locked by `test_recommendation_evidence_contract_m3.py` + `test_live_recommendations_update_is_rejected_by_trigger`. |
| **EffectiveDecision** | `policy_decisions` (route + risk + reason + policy_version). Action-execution status deferred to M5. | **PASS.** No execution-status fields leaked into `policy_decisions`. M3.8 DB trigger rejects UPDATE/DELETE. Locked by `test_recommendation_models_m3.py` + `test_live_policy_decisions_update_is_rejected_by_trigger`. |
| **HumanSignedDecision** | `human_decisions` (M2.7). | **PASS — unchanged by M3.** No M3 slice modifies the M2.7 schema, service, route, or invariant tests. Append-only at service / repo (DB trigger deferred — §11). |
| **ObservedOutcome** | None. M5 territory. | **PASS.** `observed_outcomes` not registered, not migrated, not referenced from any service / repo / route. M3.1b `ObservedOutcomeRef` is typing-only. |
| **AuditLog** | `audit_logs`, append-only at service / repo / DB. | **PASS.** M2.10 trigger continues to reject UPDATE / DELETE; M3 added one new event name (`recommendation.run`) per the M3.1a contract §6 — `policy.decided` was deliberately NOT introduced as a second row. Locked by `test_invariant_7_audit_event_vocabulary_is_closed` + the live trigger tests. |

**Five-truth invariants honored:** OracleTruth never derived from
production data; GovernanceTruth immutable per row; EffectiveDecision
may differ from GovernanceTruth (the divergence is auditable);
HumanSignedDecision rows append-only; ObservedOutcome (when M5
ships) never auto-promotes to OracleTruth.

---

## 9. Recommendation run audit

Verified end-to-end against real Postgres in §3.9
(`test_live_run_stockout_recommendation_inserts_one_pair_and_audit`,
`test_live_run_recommendation_binds_prompt_version_id`,
`test_live_llm_call_logs_table_accepts_insert_and_recommendation_keeps_null`)
plus the static M3.6a / M3.6b suites.

| Claim | Evidence |
|---|---|
| `POST /run-recommendation` requires `X-Demo-User-Email`; missing/unknown/inactive header → 401. | `test_run_recommendation_api_m3.py::test_missing_demo_user_header_returns_401` (+ unknown / inactive). |
| Endpoint passes `actor_type="USER"` and resolved `user.id` to the service. | `test_audit_actor_is_resolved_user`. |
| One successful run writes exactly **one** `recommendations` + **one** `policy_decisions` + **one** `audit_logs` row. | `test_run_recommendation_writes_one_recommendation_one_policy_decision_one_audit_row` (static) + `test_live_run_stockout_recommendation_inserts_one_pair_and_audit` (live). |
| Audit event is exactly `"recommendation.run"`. | `test_audit_event_is_recommendation_run` + the closed-vocabulary invariant `test_invariant_7_audit_event_vocabulary_is_closed`. |
| **No `policy.decided` audit row** is written. | `test_no_policy_decided_audit_row_is_created` + invariant 7 (the closed allowed set has 5 names; `policy.decided` is not one of them). |
| Incident status is **not** mutated by a run. | `test_run_does_not_mutate_incident_status` (the service does not import `incidents_repo.set_status` and does not call `transition_incident_status`). |
| Rerun appends new rows; prior `governance_truth_json` is byte-identical after the second run. | `test_rerun_does_not_mutate_first_governance_truth_dict` (static) + the M3.8 live UPDATE-rejection trigger guarantees byte-immutability at the DB. |
| Every recommendation binds `prompt_version_id` to the seeded `pv_stockout_recommender_1_0`. | `test_service_writes_prompt_version_id_on_recommendation` (static) + `test_live_run_recommendation_binds_prompt_version_id` (live). |
| `llm_call_log_id` remains `NULL` (M3.10a service binding deferred). | `test_recommendations_llm_call_log_id_is_nullable` (static) + `test_live_llm_call_logs_table_accepts_insert_and_recommendation_keeps_null` (live). |
| `IntegrityError` from a uniqueness collision is translated to 409 (not 500). | `test_integrity_error_is_translated_to_409` (monkeypatched). The path is practically unreachable because each call generates fresh ids. |

---

## 10. Append-only hardening

Three DB-level triggers are in place and live-verified:

| Table | Trigger | Function | Live tests | Verdict |
|---|---|---|---|---|
| `audit_logs` (M2.10) | `audit_logs_append_only_trigger` | `prevent_audit_logs_update_delete()` | `test_live_audit_logs_update_is_rejected_by_trigger` / `..._delete...` / `..._insert_still_works...` | **PASS** — three live tests still green. |
| `recommendations` (M3.8) | `recommendations_append_only_trigger` | `prevent_recommendations_update_delete()` | `test_live_recommendations_update_is_rejected_by_trigger` / `..._delete...` | **PASS.** |
| `policy_decisions` (M3.8) | `policy_decisions_append_only_trigger` | `prevent_policy_decisions_update_delete()` | `test_live_policy_decisions_update_is_rejected_by_trigger` / `..._delete...` | **PASS.** |

**Deliberately deferred (mirrors the M2 closeout posture):**

- `human_decisions` — service / repo append-only since M2.7, no DB
  trigger yet (M2 closeout audit risk M-2). Cheap follow-up using
  the M3.8 pattern.
- `prompt_versions` — service-layer immutable since M3.9b
  (insert-if-missing seed; no `update_*` / `delete_*` on the
  M3.9b repo). DB trigger optional, M3.10b/hardening fodder.
- `llm_call_logs` — placeholder only (no service writes to it
  yet), so DB-level append-only enforcement is moot until a future
  optional LLM seam writes rows.

---

## 11. Boundary results

| Concern | Verdict | Evidence |
|---|---|---|
| **B5 (`backend/`) GET-only** | **PASS** | `backend/tests/test_route_scan_get_only.py` → 2 passed (§3.5). No M3 commit modifies `backend/` (verifiable via `git log -- backend/`). |
| **No L1 research-core import / read / write** from `backend_ops/app/**` | **PASS** | Tightened grep returned no real forbidden imports (§3.6); `test_runtime_boundary.py` parametrized AST sweep covers every `*.py` under `backend_ops/app/`. |
| **No Path B/C runtime import** (`src/event_loop_c.py`, `src/session/*`, `src/agent_memory/*`, `src/adaptive/*`, `src/correlator/*`, `src/replan/*`) | **PASS** | Same grep + sweep. |
| **No LLM provider SDK import** (`openai`, `anthropic`, `google.genai`, `cohere`, `mistralai`) | **PASS** | §3.7 grep (no matches) + parametrized M3.10a migration scan + the `test_recommendation_evidence_contract_m3.py` "no LLM tables in response" assertions. |
| **No action / outcome / evidence-export leak** | **PASS** | §3.8 grep (single match is a docstring framing M5 as out-of-scope) + `Base.metadata` set verification (§3.4). |
| **No `frontend_ops/` directory created** | **PASS** | Directory does not exist; M4 owns its creation. |
| **No `/ops` PUT/PATCH/DELETE** | **PASS** | §3.3 + invariant 1. |
| **`prompt_versions` carries no prompt text / template / secrets** | **PASS** | `test_prompt_versions_has_no_prompt_text_or_secret_fields` (16 forbidden field names checked). |
| **`llm_call_logs` carries no prompt text / response / secrets** | **PASS** | `test_llm_call_logs_has_no_prompt_text_response_or_secret_fields` (16 forbidden field names). M3.10a migration substring scan rejects 24 forbidden tokens. |

---

## 12. Test results

### 12.1 Static suites

| Command | Result |
|---|---|
| `python3 -m pytest backend_ops/tests -q` | **1200 passed, 1 skipped** (env-gated live module). |
| `python3 -m pytest backend/tests/test_route_scan_get_only.py -q` | **2 passed.** |

Net test growth across M3:

| After slice | Static count |
|---|---|
| M2.10 closeout | 548 |
| M3.1b | 612 (+64) |
| M3.2 | 678 (+66) |
| M3.3 | 733 (+55) |
| M3.4 | 803 (+70) |
| M3.5 | 862 (+59) |
| M3.6a | 902 (+40) |
| M3.6b | 925 (+23) |
| M3.7 | 960 (+35) |
| M3.8 | 1009 (+49) |
| M3.9a | 1072 (+63) |
| M3.9b | 1118 (+46) |
| M3.10a | 1200 (+82) |

### 12.2 Live DB suite (gated)

```
$ OPS_RUN_LIVE_DB_TESTS=1 \
  OPS_DATABASE_URL=postgresql+psycopg://control_tower:control_tower@localhost:5432/control_tower \
  python3 -m pytest backend_ops/tests/test_live_db_infra.py -v
... 16 passed in 23.82s
```

All 16 live tests pass — see §3.9 for the breakdown.

### 12.3 Alembic head

```
$ alembic -c backend_ops/alembic.ini heads
0008_llm_call_logs (head)
```

### 12.4 Focused per-slice suites

All green within the full-suite run:

- `test_recommendation_service_m3.py`
- `test_run_recommendation_api_m3.py`
- `test_recommendation_evidence_contract_m3.py`
- `test_recommendation_immutability_m3.py`
- `test_prompt_version_binding_m3.py`
- `test_llm_call_logs_model_m3.py`
- `test_llm_call_logs_migration_m3.py`

---

## 13. Honest limitations (not blockers)

These are deliberate v0.1 scope decisions per RFC + ADRs, not
defects. M4+ inherits them.

- **Demo identity, not real auth.** `X-Demo-User-Email` resolves
  against seeded users (ADR-005). No password, session, OAuth,
  MFA, or RBAC enforcement beyond the `actor_type="USER"` audit
  attribution. Suitable for the local product demo; **not
  production-grade** and not represented as such.
- **Rules-first kernel only.** Per ADR-006 the M3.4 stockout
  kernel is deterministic; the M3.10a `llm_call_logs` table is a
  placeholder, not a working LLM seam. Any future LLM behavior
  requires an explicit M3.10b+ slice that imports a provider SDK,
  reads keys from a deployment-time secret store, and updates the
  M3.7 evidence-ref contract before storing any prompt / response
  metadata.
- **Default cost / threshold values are demo-shaped.** Transfer
  100, expedite 250, compensate 75; SLA-risk 6h; cost-risk 500.
  M3.5 documents that the policy gate could be reconfigured via a
  closed-vocabulary policy version, but no runtime
  reconfiguration path exists in v0.1.
- **No `frontend_ops/` yet.** The endpoint is operator-triggered
  via HTTP but there is no operator UI; M4 owns that.
- **`IncidentDetailResponse` does not surface the latest
  recommendation.** The M3.1a contract §7 deferred this to M4 in
  exchange for keeping the M2 detail response stable across M3
  slices.
- **No live LLM call has ever been made.** `llm_call_logs` rows
  exist only via the targeted M3.10a live test that inserts a
  no-op probe row by raw SQL. No production / demo flow writes
  to the table.

---

## 14. Risk register

### Blockers

**None.**

### Medium

| # | Risk | Why non-blocking for M4 | Recommended landing window |
|---|---|---|---|
| M-1 | (Carry-over from M2) `create_incident`, `append_event`, `status-transition`, and now `recommendation.run` audit rows record `actor_type="SYSTEM"` *only when triggered by non-HTTP callers*. The HTTP routes for `human-decision` (M2.7) and `run-recommendation` (M3.6b) correctly resolve `actor_type="USER"`. The other M2 write routes still record `SYSTEM`. | Operator-triggered M3 path correctly attributes; M4's UI will surface the mixed SYSTEM/USER actor mix. | Before **M4** (Operator Console). Wire `resolve_demo_user` into the three remaining M2 routes; the audit `after_json` shape stays unchanged. |
| M-2 | (Carry-over from M2) `human_decisions` lacks the parallel DB-level append-only trigger. Today only the M2.7 service rule + repo surface enforce immutability. | M3 writes nothing to `human_decisions`; the M3.8 trigger pattern is reusable. | Before **M5** — action execution makes decision tampering more consequential. |
| M-3 | `prompt_versions` and `llm_call_logs` lack the M3.8 trigger pattern. | The M3.9b repo / seed are insert-only; M3.10a writes nothing. Risk is purely "future code might `UPDATE` these rows by accident". | Anytime before a future slice writes to either table — could land in the same migration as M-2. |

### Low

| # | Risk | Notes |
|---|---|---|
| L-1 | `policy_decisions.reason_code` has no DB CHECK; the closed `POLICY_REASON_CODES` vocabulary is enforced only at the schema layer. | M3.5 deliberately deferred this; vocabulary is now stable enough to lock at the DB. Cheap follow-up. |
| L-2 | Audit `after_json` does not surface `prompt_version_id` / `llm_call_log_id`. A reviewer must join `audit_logs.after_json.recommendation_id` → `recommendations` to recover the binding. | M3.7 contract change required if the audit shape grows. Decide alongside M-2 / M-3. |
| L-3 | `RecommendationRead.llm_call_log_id` is not exposed in the API response (M3.10a deliberate). | Mirror the M3.9b `prompt_version_id` exposure when an LLM seam binds the column. |
| L-4 | The two reverse ORM relationships (`Incident.recommendations`, `Incident.policy_decisions`) are still absent. | Add when a service genuinely needs them (likely M4 for incident-detail rendering). Must avoid `cascade="all, delete-orphan"`. |
| L-5 | Default cost values (100/250/75/0) are demo defaults, not configurable. | M6 (configurable twin) introduces real cost policies. Until then, the kernel's `cost_output_json.candidate_costs` is a demo placeholder. |
| L-6 | M3 introduces test patterns that monkey-patch `prompt_versions_repo.get_latest_passing_for_target_agent` and the demo-user / incident / events repos. A future test author who forgets to patch the prompt-version lookup will see `ConflictError` instead of an obvious "missing fixture" error. | Documented inline in `test_recommendation_service_m3.py` (autouse fixture) and `test_run_recommendation_api_m3.py` (`_seed_typical_stockout` helper). M4 test authors should follow the same pattern. |

---

## 15. Follow-ups recommended before M4

In rough priority order:

1. **Wire demo identity into the three remaining M2 write routes**
   (`create_incident`, `append_event`, `status-transition`) so the
   M4 Operator Console renders consistent USER actors across the
   audit timeline. Risk M-1.
2. **DB-level append-only trigger on `human_decisions`** (mirrors
   M3.8). Optionally roll triggers for `prompt_versions` and
   `llm_call_logs` into the same migration. Risks M-2 + M-3.
3. **Closed CHECK on `policy_decisions.reason_code`** (M3.5
   vocabulary is stable). Risk L-1.
4. **Decide whether `audit_logs.after_json` should surface
   `prompt_version_id` and (post-M3.10b) `llm_call_log_id`.** If
   yes, update the M3.7 evidence-ref contract's required-keys list
   in the same PR. Risk L-2.
5. **Add a dedicated recommendation read route** (`GET
   /ops/incidents/{id}/recommendations` or
   `/recommendations/latest`) per the M3.1a contract §7. M4 owns
   the slot; this lets the Incident Detail UI render the latest
   recommendation without bloating `IncidentDetailResponse`.
6. **(Optional) M3.10b no-op LLM seam.** Pure-Python `Provider`
   protocol with a default `NullProvider` that always returns
   `SKIPPED`. No SDK dependency, no real call. Would let M5+
   slices reason about the seam without paying the SDK / secret
   complexity until a real provider lands.

---

## 16. M4 entry gate

M4 (`frontend_ops/` Next.js + TS + Tailwind) MAY start when **all**
of the following hold. This list is the gate; it is checked before
any M4 slice prompt is sent to Claude Code.

- [x] All M3 deliverables listed in §4 exist on `main`.
- [x] Working tree clean (apart from this audit doc, which is
      added by the closeout commit).
- [x] `backend/tests/test_route_scan_get_only.py` passes on `main`.
- [x] Full `backend_ops/tests` suite passes (1200 + 1 skipped).
- [x] Live DB suite passes against a reachable Postgres on the
      developer host (16 tests).
- [x] Alembic head is `0008_llm_call_logs`.
- [x] Five-truth-type separation honored end-to-end (§8).
- [x] B5 GET-only contract intact (§11).
- [x] No L1 research-core import / read / write from `backend_ops/`
      runtime (§11).
- [x] No LLM provider SDK in the runtime path (§11).
- [x] No `action_attempts` / `observed_outcomes` / `evidence_exports`
      leak (§11 + §3.8).
- [ ] Human owner has read and accepted this closeout audit.

If the human-owner-accept item flips to checked, M4 may begin.

---

*Audit document generated 2026-05-03. All cited command outputs
were captured live during this audit; the live DB section reflects
an actual `OPS_RUN_LIVE_DB_TESTS=1` run against a local Postgres
container reachable on `localhost:5432`.*
