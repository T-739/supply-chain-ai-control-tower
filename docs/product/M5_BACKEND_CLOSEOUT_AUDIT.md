# M5 Backend Closeout Audit

**Scope:** M5 backend backbone — supervised action execution +
observed outcome recording for stockout incidents.
**Status:** complete. Backend slices M5.1 through M5.5.2 are landed
and locked by the test suite below.
**Date:** 2026-05-04.
**Workspace:** `supply-chain-ai-control-tower` (productization
workspace).
**Companion documents:**
[PRODUCTIZATION_BOUNDARY.md](PRODUCTIZATION_BOUNDARY.md),
[PRODUCT_ACCEPTANCE_MATRIX.md](PRODUCT_ACCEPTANCE_MATRIX.md),
[PRODUCTIZATION_ROADMAP_v1_1.md](PRODUCTIZATION_ROADMAP_v1_1.md),
[M3_TRUTH_RECOMMENDATION_CONTRACT.md](M3_TRUTH_RECOMMENDATION_CONTRACT.md),
[M4_CLOSEOUT_AUDIT.md](M4_CLOSEOUT_AUDIT.md),
[M5_1_ACTION_OUTCOME_FIELD_MAPPING.md](M5_1_ACTION_OUTCOME_FIELD_MAPPING.md),
[M5_2_EXECUTION_PRECONDITION_CONTRACT.md](M5_2_EXECUTION_PRECONDITION_CONTRACT.md),
[M5_3_STOCKOUT_ACTION_SIMULATOR_CONTRACT.md](M5_3_STOCKOUT_ACTION_SIMULATOR_CONTRACT.md),
[M5_4_EXECUTE_ACTION_SERVICE_CONTRACT.md](M5_4_EXECUTE_ACTION_SERVICE_CONTRACT.md),
[M5_4_EXECUTE_ACTION_ROUTE_CONTRACT.md](M5_4_EXECUTE_ACTION_ROUTE_CONTRACT.md),
[M5_5_OUTCOME_RECORDING_SERVICE_CONTRACT.md](M5_5_OUTCOME_RECORDING_SERVICE_CONTRACT.md),
[M5_5_OUTCOME_RECORDING_ROUTE_CONTRACT.md](M5_5_OUTCOME_RECORDING_ROUTE_CONTRACT.md).

> **This document does not implement code.** It records the M5
> backend backbone's exit state — what landed, what was deliberately
> deferred, the truth-type boundary, the observed test evidence, and
> the recommended next slice.

---

## 1. Executive verdict

- **M5 backend backbone is complete.** The Operations API now
  supports the full supervised loop for stockout incidents from
  recommendation → policy gate → human decision → action attempt
  → observed outcome.
- The backend supports **supervised action execution** and
  **observed outcome recording** through two new HTTP routes
  (`/execute-action`, `/record-outcome`) that wrap M5.4.1 / M5.5.1
  service layers.
- M5 **remains rules-first and supervised**. The M3.4 stockout
  rules kernel is still the only recommendation source, the M3.5
  policy gate is still the only routing source, and the M5.2
  precondition contract still requires a `HUMAN_REQUIRED` policy
  to ride on a latest `APPROVE` or `OVERRIDE` human decision.
- **No real LLM provider was introduced.** The M3.10a `llm_call_logs`
  table is still a placeholder; no API key, no SDK import, no
  prompt was added in M5.
- **No bundle write or L1 research-core write was introduced.**
  M5 services and routes do not touch `data/cases/`,
  `evaluation.py`, `src/evaluation.py`, `action_code_mapper.py`,
  `src/action_code_mapper.py`, or any bundle path.
  `ObservedOutcome` is operational evidence and never becomes
  `OracleTruth` (RFC §15.3 #3).

---

## 2. Current git state

- **Branch:** `main`.
- **HEAD:** `6745893 feat: add record outcome route`.
- **Alembic head:** `0010_action_outcomes`.

M5 commit sequence (in landing order):

| Commit | Slice | Description |
|---|---|---|
| `22fbff0` | M5.1a   | feat: add action outcome schema foundation |
| `d1d35d0` | M5.2    | feat: add execution precondition service |
| `ab430a2` | M5.3    | feat: add deterministic stockout action simulator |
| `a960637` | M5.4.1  | feat: add route-free action execution service |
| `ea3ebbe` | M5.4.2  | feat: add execute action route |
| `96edc9f` | M5.5.1  | feat: add route-free outcome recording service |
| `6745893` | M5.5.2  | feat: add record outcome route |

No migrations were added beyond `0010_action_outcomes` (M5.1a).
M5.2 through M5.5.2 are all schema-stable.

---

## 3. Route surface after M5

The full `/ops` route surface is exactly **11 (path, method)
entries**:

| Method | Path | Slice |
|---|---|---|
| GET  | `/ops/health` | M1 |
| POST | `/ops/incidents` | M2.2 |
| GET  | `/ops/incidents` | M2.3 |
| GET  | `/ops/incidents/{incident_id}` | M2.4 |
| POST | `/ops/incidents/{incident_id}/events` | M2.5 |
| POST | `/ops/incidents/{incident_id}/status-transition` | M2.6 |
| POST | `/ops/incidents/{incident_id}/human-decision` | M2.7 |
| GET  | `/ops/incidents/{incident_id}/audit` | M2.8 |
| POST | `/ops/incidents/{incident_id}/run-recommendation` | M3.6b |
| POST | `/ops/incidents/{incident_id}/execute-action` | **M5.4.2** |
| POST | `/ops/incidents/{incident_id}/record-outcome` | **M5.5.2** |

**Closed-vocabulary invariants still hold:**

- **No PUT.** Anywhere on `backend_ops`.
- **No PATCH.** Anywhere on `backend_ops`.
- **No DELETE.** Anywhere on `backend_ops`.
- **B5 `backend/` remains GET-only.** No POST / PUT / PATCH /
  DELETE on the Evidence BFF. The
  `backend/tests/test_route_scan_get_only.py` scan still passes.

The route surface pin lives in
`backend_ops/tests/test_product_invariants_m2.py::EXPECTED_ROUTE_SURFACE`
and is mirrored across the per-slice route-surface tests so any
unauthorized addition fails the test suite immediately.

---

## 4. What M5 added

### 4.1 Tables (Alembic migration `0010_action_outcomes`, M5.1a)

| Table | Purpose | Append-only posture |
|---|---|---|
| `action_attempts` | One row per supervised action execution. Carries `action_type`, `status` (`PENDING` / `EXECUTED` / `FAILED` / `CANCELLED` — only `EXECUTED` and `FAILED` are produced today), `request_payload_json`, `response_payload_json`, `created_at`, `completed_at`. | Service-layer append-only via M5.4.1 repository (`add` / `get_by_id` / `list_for_incident` only). DB-level append-only trigger is deferred. |
| `observed_outcomes` | One row per recorded outcome for an attempt. Carries `cost_actual` (≥ 0), `sla_preserved` (bool), `delay_hours` (≥ 0), `customer_impact`, `outcome_status`, `recorded_at`. FK to `action_attempts.id`. | Service-layer append-only via M5.5.1 repository (`add` / `get_by_id` / `list_for_incident` / `list_for_action_attempt` only). DB-level append-only trigger is deferred. |

Both tables use `ON DELETE RESTRICT` FKs to `incidents` and
preserve the M5.1a CHECK constraints (cost / delay non-negativity,
action / status closed vocabularies).

### 4.2 Services (route-free)

| Service | Module | Purpose |
|---|---|---|
| Execution preconditions | `backend_ops/app/services/execution_preconditions.py` | Pure deterministic `evaluate_execution_preconditions(...)`. Decides `allowed` + `reason_code` from a policy decision and the human-decision history. **No DB IO, no commit / rollback, no audit, no row insert.** |
| Stockout action simulator | `backend_ops/app/services/stockout_action_simulator.py` | Pure deterministic `simulate_stockout_action(...)`. Produces a candidate `request_payload_json` / `response_payload_json` / `outcome_candidate_json`. **No clock, no random, no UUID, no LLM, no DB IO.** |
| Action execution | `backend_ops/app/services/action_execution.py` | `execute_action_for_incident(...)` composes preconditions + simulator and writes one `action_attempts` row + one `audit_logs` row. **Does not mutate incident status; does not write `observed_outcomes`.** |
| Outcome recording | `backend_ops/app/services/outcome_recording.py` | `record_observed_outcome_for_action_attempt(...)` validates the input + the attempt's terminal status and writes one `observed_outcomes` row + one `audit_logs` row. **Does not mutate incident status; does not mutate `action_attempts`.** Enforces v0.1 one-outcome-per-attempt at the service layer. |

### 4.3 Repositories

| Repository | Module | Surface |
|---|---|---|
| Action attempts | `backend_ops/app/repositories/action_attempts.py` | `add` / `get_by_id` / `list_for_incident`. |
| Observed outcomes | `backend_ops/app/repositories/observed_outcomes.py` | `add` / `get_by_id` / `list_for_incident` / `list_for_action_attempt`. |

Neither exposes `update_*` / `delete_*` / `set_*` / `patch_*`
helpers; AST tests lock the closed shape. Neither calls `commit()`
or `rollback()` — transaction boundaries belong to the FastAPI
dependency.

### 4.4 Routes

| Method + path | Slice | Service wrapped |
|---|---|---|
| `POST /ops/incidents/{incident_id}/execute-action` | M5.4.2 | `services.action_execution.execute_action_for_incident` |
| `POST /ops/incidents/{incident_id}/record-outcome` | M5.5.2 | `services.outcome_recording.record_observed_outcome_for_action_attempt` |

Both require demo identity (`X-Demo-User-Email`) and pass
`actor_type="USER"` / `actor_id=user.id` to their services.
Response schemas are `extra="forbid"` so stray
`oracle_truth_id` / `case_id` / `evaluation_id` /
`llm_call_log_id` / `chain_of_thought` / `prompt` /
`llm_response` keys are rejected at the schema layer.

### 4.5 Audit event names

Two new closed audit event names entered the `audit_logs.event_name`
vocabulary in M5:

| Event name | Producer | Slice |
|---|---|---|
| `action.execution.attempted` | M5.4.1 service | M5.4.1 / M5.4.2 |
| `outcome.observed.recorded` | M5.5.1 service | M5.5.1 / M5.5.2 |

Both names live outside the M2/M3
`^(?:incident\|recommendation)\.…$` closed-vocabulary regex (they
fall under `action.*` and `outcome.*` namespaces owned by M5) so
the M2 invariant scan passes without relaxation. Each event name
is written exactly once per successful service call; the matching
write-path audit invariants are tested in
`test_action_execution_service_m5.py` /
`test_outcome_recording_service_m5.py`.

---

## 5. Truth and governance boundary

M5 preserves the truth-type separation locked by the M3.1a
contract (`M3_TRUTH_RECOMMENDATION_CONTRACT.md` §4) and RFC §15.3:

- **GovernanceTruth** remains recommendation/policy evidence. M5
  reads `recommendations.governance_truth_json["recommended_action"]`
  on the AUTO_EXECUTE path; nothing in M5 mutates it.
- **HumanSignedDecision** remains human decision evidence. M5
  reads `human_decisions.selected_action_type` on the
  HUMAN_REQUIRED path; nothing in M5 mutates it.
- **EffectiveDecision** is now represented operationally by the
  pair `(action_attempts row, audit_logs row with event_name=
  "action.execution.attempted")`. The pair carries the actor, the
  policy decision id, the optional human decision id, the
  simulator reason code, and the simulator version.
- **ObservedOutcome** is operational evidence. It lives in
  `observed_outcomes` (M5.1a) plus the matching audit row
  (`event_name="outcome.observed.recorded"`).
- **ObservedOutcome is *not* OracleTruth.** No M5 code path
  promotes an observation to the L1 benchmark.
- **ObservedOutcome does not write to `data/cases/`.** Grep +
  AST tests in `test_outcome_recording_service_m5.py` confirm no
  executable reference to `data/cases/`, `evaluation.py`,
  `src/evaluation.py`, `action_code_mapper.py`, or
  `src/action_code_mapper.py` exists in the M5.5.1 service or
  repository. The remaining matches are docstring lines that
  *forbid* such writes.
- **`evaluation.py` and `action_code_mapper.py` are not
  modified.** L1 research core remains untouched by Path P
  runtime.
- **AuditLog remains append-only.** The M2.10 `audit_logs`
  trigger and M3.8 / M4 hardening triggers all continue to
  reject UPDATE / DELETE at the DB layer; the new
  `action.execution.attempted` and `outcome.observed.recorded`
  rows fall under the same protection.
- **Bundle remains evidence package; Postgres remains operations
  store.** M5 does not add bundle writes, evidence-export routes,
  or any cross-store promotion path.

---

## 6. M5 execution flow

The end-to-end supervised flow now looks like:

```
                           ┌──────────────────────────────────────┐
                           │ 1. POST /run-recommendation (M3.6b)  │
                           │    → recommendations + policy_decisions
                           │      + audit "recommendation.run"    │
                           └──────────────────────────────────────┘
                                          │
                                          ▼
              ┌────────────────────────────────────────────────────┐
              │ 2. policy_decisions.route ∈ {AUTO_EXECUTE,          │
              │                              HUMAN_REQUIRED}        │
              └────────────────────────────────────────────────────┘
                       │                              │
              AUTO_EXECUTE                     HUMAN_REQUIRED
                       │                              │
                       │             ┌────────────────┴──────────────┐
                       │             │ 3. POST /human-decision (M2.7)│
                       │             │    → human_decisions + audit  │
                       │             │      "incident.human_decision │
                       │             │       .signed"                │
                       │             └───────────────────────────────┘
                       │                              │
                       │           latest decision is APPROVE
                       │           or OVERRIDE → allow
                       │           (REJECT / REQUEST_MORE_INFO →
                       │            block, no execute-action)
                       ▼                              ▼
              ┌────────────────────────────────────────────────────┐
              │ 4. POST /execute-action (M5.4.2)                    │
              │    M5.2 precondition contract verifies the gate,    │
              │    M5.3 simulator computes EXECUTED or FAILED,      │
              │    M5.4.1 writes one action_attempts row + one      │
              │    audit row "action.execution.attempted".          │
              │    Incident status is unchanged.                    │
              └────────────────────────────────────────────────────┘
                                          │
                                          ▼
              ┌────────────────────────────────────────────────────┐
              │ 5. POST /record-outcome (M5.5.2)                    │
              │    M5.5.1 validates the attempt is terminal         │
              │    (EXECUTED or FAILED), validates payload, blocks  │
              │    duplicates, then writes one observed_outcomes    │
              │    row + one audit row "outcome.observed.recorded". │
              │    Incident status is unchanged. action_attempts is │
              │    unchanged.                                       │
              └────────────────────────────────────────────────────┘
                                          │
                                          ▼
                            (loop closes — operational record only)
```

**Key invariants enforced across the flow:**

- `HUMAN_REQUIRED` cannot bypass the human gate: only the
  *latest* `APPROVE` or `OVERRIDE` (max by `signed_at`, tie-break
  by `id`) authorises execution. `REJECT` /
  `REQUEST_MORE_INFO` / no decision blocks with a closed
  reason code.
- A simulator-side `FAILED` is **not** an HTTP error: M5.4.2
  returns 201 and records the failed attempt as evidence.
- A duplicate `record-outcome` for the same `action_attempt_id`
  returns 409 and writes nothing (M5.5.1 service-layer rule).
- **No automatic promotion to OracleTruth.** Observation is
  recorded in `observed_outcomes` and `audit_logs` only; no
  follow-up write to `data/cases/`, `evaluation.py`, or
  `action_code_mapper.py` happens at any step.

---

## 7. What M5 explicitly did not add

The slice scope was deliberately narrow. The following are
**out of scope** and remain owned by future slices:

- **No real ERP / WMS / TMS execution.** The M5.3 simulator is
  the only "execution" that runs; it does not call any external
  system, talk to a carrier, or move stock.
- **No real LLM call.** No API key, no SDK import, no prompt
  request, no `chain_of_thought` field. The M3.10a
  `llm_call_logs` table remains a placeholder.
- **No production auth.** Demo identity continues to ride on
  the seeded `X-Demo-User-Email` header (ADR-005). No password,
  session, OAuth, or MFA.
- **No evidence export, no bundle write.** `tools/bundler/`
  and `bundles/` are untouched; M7 still owns that surface.
- **No `frontend_ops/` action UI.** The Operator Console does
  not yet surface an Action Panel or Outcome Panel.
- **No Action Monitor UI.** The M5 read shapes exist in code
  but no dedicated UI page consumes them.
- **No carrier-delay execution support.** The simulator falls
  through to a deterministic FAILED with
  `UNSUPPORTED_INCIDENT_TYPE` for any non-stockout incident.
- **No GET `/observed-outcomes` route.** A read endpoint for
  observed outcomes is not registered; only the audit timeline
  GET (`/audit`) carries observation evidence over HTTP.
- **No GET recommendation history route.** Recommendation
  history is still accessible only via the audit timeline +
  `run-recommendation` response shape.
- **No append-only DB trigger for `action_attempts` /
  `observed_outcomes`.** The M2.10 / M3.8 / pre-M4 trigger
  pattern has not been extended to M5 tables; service-layer
  rules + repository surface restrictions are the current
  posture.
- **No DB UNIQUE constraint for one outcome per
  `action_attempt`.** The duplicate-outcome rule is
  service-layer only (M5.5.1 §3). Deferring the DB UNIQUE keeps
  the option-A path (interim+final outcomes) open without a
  follow-up `drop constraint` migration.

---

## 8. Test evidence

Latest known results from the M5.5.2 closeout run:

| Suite | Result |
|---|---|
| `backend/tests/test_route_scan_get_only.py` (B5 GET-only scan) | **2 passed** |
| `backend_ops/tests/test_action_outcomes_models_m5.py` + `test_action_outcomes_migration_m5.py` + `test_action_outcomes_schemas_m5.py` (M5.1) | **67 passed** |
| `backend_ops/tests/test_execution_preconditions_m5.py` (M5.2) | **35 passed** |
| `backend_ops/tests/test_stockout_action_simulator_m5.py` (M5.3) | **70 passed** |
| `backend_ops/tests/test_action_execution_service_m5.py` (M5.4.1) | **39 passed** (later updated; M5.4.2 closeout reported 37; the value rises with the M5.5.2 sibling-parity additions) |
| `backend_ops/tests/test_execute_action_api_m5.py` (M5.4.2) | **25 passed** |
| `backend_ops/tests/test_outcome_recording_service_m5.py` (M5.5.1) | **36 passed** |
| `backend_ops/tests/test_record_outcome_api_m5.py` (M5.5.2) | **33 passed** |
| Full `python3 -m pytest backend_ops/tests -q` after M5.5.2 | **1657 passed, 1 skipped** |

The skipped test is the gated live-DB suite
(`backend_ops/tests/test_live_db_infra.py`), which is opt-in via
`OPS_RUN_LIVE_DB_TESTS=1` + `OPS_DATABASE_URL=...`. Skipping it
in the default suite is intentional — running it requires a
local Postgres + Compose stack. No M5 slice rebroke its
expected head check; the live suite still pins the Alembic head
at `0010_action_outcomes`.

---

## 9. Known limitations / next risks

The following are **known limitations** at the M5 backend
backbone exit. None of them block the demo path; each is a real
follow-up.

- **No `frontend_ops/` integration yet.** The Operator Console
  does not surface execute-action / record-outcome panels, so
  the new routes are exercised today via tests + curl, not via
  the human UI.
- **`/execute-action` and `/record-outcome` are backend routes
  only.** Without the UI, a demo currently has to drive them
  via the test client or `curl` with the demo identity header.
- **No live-DB gate rerun was performed automatically as part
  of M5.5.2.** The default suite skips
  `test_live_db_infra.py`. A follow-up should run it explicitly
  (`OPS_RUN_LIVE_DB_TESTS=1 OPS_DATABASE_URL=...`) to confirm
  the new tables and routes work against real Postgres.
- **No end-to-end browser test.** No Playwright / similar
  walkthrough validates the M5 surface from a real browser yet.
- **No observed-outcome read/history route.** The audit
  timeline (`GET /audit`) carries the events, but a dedicated
  list route would help the future Operator Console / Action
  Monitor.
- **Incident status is unchanged by `execute-action` and
  `record-outcome`.** The supervised lifecycle transitions
  (`WAITING_HUMAN → ACTION_SUBMITTED → RESOLVED`) are still
  driven by the M2.6 `status-transition` route. A follow-up may
  decide to compose the transitions inside M5 routes — but only
  with explicit handling so the audit row count stays at one
  per call.
- **`outcome_status` vocabulary is schema/service constrained
  but not DB-CHECK constrained.** The `RecordOutcomeRequest`
  schema requires non-blank within 1..64 chars; the service
  trusts the schema. A future M5 hardening slice may lock a
  closed vocabulary at the DB layer once the values are
  finalised.
- **Duplicate outcome is service-layer blocked, not DB
  constrained.** A direct insert against
  `observed_outcomes` (bypassing the service) could write a
  second row for the same `action_attempt_id`. The path is not
  exposed by HTTP, but a future hardening slice may add a DB
  UNIQUE constraint *if* the product confirms option B
  (one outcome per attempt) is permanent.
- **`action_attempts` / `observed_outcomes` append-only trigger
  hardening is still deferred.** M2.10 / M3.8 / pre-M4 already
  apply the `BEFORE UPDATE OR DELETE` trigger pattern to
  `audit_logs`, `human_decisions`, `recommendations`,
  `policy_decisions`, `prompt_versions`, `llm_call_logs`. M5
  tables have only the service-layer + repository-surface
  guards today.

---

## 10. Recommended next slice

Two clean exit paths from the M5 backend backbone, both
reasonable:

### Option A — M5 frontend_ops integration

Add the **Action Panel** and **Outcome Panel** to the Operator
Console (`frontend_ops/`). Wire them to the new
`/execute-action` and `/record-outcome` routes. This closes the
demo UX loop end-to-end, lets a non-engineer drive the
supervised flow, and surfaces the audit timeline events to the
operator.

Picks up:

- the read shapes already finalised in
  `backend_ops/app/schemas/action_outcomes.py`;
- the new audit event names (`action.execution.attempted`,
  `outcome.observed.recorded`) for the timeline.

### Option B — M5 backend hardening / closeout

Run the live-DB gate explicitly
(`OPS_RUN_LIVE_DB_TESTS=1 OPS_DATABASE_URL=...
python3 -m pytest backend_ops/tests/test_live_db_infra.py -v`)
to confirm the new routes + tables work against real Postgres.
Add a route smoke check that drives the full supervised flow
end-to-end against a freshly-seeded DB. Decide whether to add
the M2.10-shaped append-only trigger to `action_attempts` /
`observed_outcomes`, and whether to lock the closed
`outcome_status` vocabulary at the DB layer.

Picks up:

- the deferred append-only trigger decision;
- the deferred `outcome_status` CHECK constraint decision;
- the deferred `observed_outcomes.action_attempt_id` UNIQUE
  decision.

### How to choose

Both paths are honest closeouts; the choice is a demo-priority
question, not a correctness question:

- **If the next priority is the demo UX**, go to **Option A
  (frontend_ops integration)**. The backend invariants are
  already locked by 1657 tests; the missing piece is what an
  operator sees.
- **If the next priority is backend invariants**, go to
  **Option B (live-DB + hardening closeout)** first. The
  service / route layer is solid; the open questions are at
  the DB-trigger and DB-UNIQUE level, and validating real
  Postgres now avoids surprises after a frontend lands on top.

A third reasonable order is **B then A** — close the backend
hardening loop first, then build the UI on a fully-locked
backbone. Either ordering is consistent with the M5 contract;
only the time-to-demo trade-off differs.

---

*End of M5 Backend Closeout Audit. The next engineering step
will be chosen based on the priority above.*
