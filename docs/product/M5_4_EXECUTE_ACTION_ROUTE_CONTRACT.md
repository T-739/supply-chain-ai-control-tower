# M5.4.2 Execute Action Route Contract

**Slice:** M5.4.2 — `POST /ops/incidents/{incident_id}/execute-action`.
**Status:** Single HTTP route + response schemas. **No DB migration,
no `record-outcome` route, no `observed_outcomes` write, no evidence
export, no incident-status mutation, no real LLM call are introduced
in this slice.**
**Date:** 2026-05-04.
**Source of truth:** RFC §6.3 (`EffectiveDecision`), §10.4
(`action_attempts`, `audit_logs` field drafts), §11 (API surface),
§13 (runtime mode), §15.3 (product invariants);
[PRODUCTIZATION_BOUNDARY.md](PRODUCTIZATION_BOUNDARY.md) §2.7
(supervised execution), §2.8 (audit append-only), §4 (B5 read-only,
`/ops` POST-only);
[PRODUCT_ACCEPTANCE_MATRIX.md](PRODUCT_ACCEPTANCE_MATRIX.md);
[PRODUCTIZATION_ROADMAP_v1_1.md](PRODUCTIZATION_ROADMAP_v1_1.md);
[ADR/ADR-005-demo-identity-strategy.md](ADR/ADR-005-demo-identity-strategy.md)
(demo identity);
[M5_1_ACTION_OUTCOME_FIELD_MAPPING.md](M5_1_ACTION_OUTCOME_FIELD_MAPPING.md)
(M5.1 tables this route writes);
[M5_2_EXECUTION_PRECONDITION_CONTRACT.md](M5_2_EXECUTION_PRECONDITION_CONTRACT.md)
(precondition contract);
[M5_3_STOCKOUT_ACTION_SIMULATOR_CONTRACT.md](M5_3_STOCKOUT_ACTION_SIMULATOR_CONTRACT.md)
(simulator);
[M5_4_EXECUTE_ACTION_SERVICE_CONTRACT.md](M5_4_EXECUTE_ACTION_SERVICE_CONTRACT.md)
(M5.4.1 service this route wraps).

---

## 1. Scope

What this slice adds:

- A single new HTTP route in
  `backend_ops/app/api/incidents.py`:
  `POST /ops/incidents/{incident_id}/execute-action`.
- Response schemas in
  `backend_ops/app/schemas/action_outcomes.py`:
  `ExecuteActionResponse`, `PreconditionRead`, `SimulationRead`.
- Route surface updates across the M2 / M3 / M5 invariant tests so
  the new route is admitted exactly once.
- API tests in
  `backend_ops/tests/test_execute_action_api_m5.py`.
- This document.

**This slice adds exactly one HTTP route.** Explicit non-scope:

- **No `record-outcome` endpoint.** Owned by M5.5.
- **No `observed_outcomes` row** is created, updated, or deleted.
  Outcome recording is M5.5 territory.
- **No evidence export, no bundle write.** M7 territory.
- **No DB migration.** Alembic head remains
  `0010_action_outcomes`.
- **No new model.** Persistence shape stays the M5.1a contract.
- **No incident-status mutation.** The route does not call
  `transition_incident_status`; the `incidents.status` value is
  unchanged across an execute-action call (matches the M5.4.1
  service posture documented in
  [M5_4_EXECUTE_ACTION_SERVICE_CONTRACT.md](M5_4_EXECUTE_ACTION_SERVICE_CONTRACT.md)
  §5).
- **No real LLM provider, no API key, no SDK import.**
- **No L1 research-core read or import** — `data/cases/`,
  `evaluation.py`, `src/evaluation.py`, `action_code_mapper.py`,
  `src/action_code_mapper.py` are not touched.
- **No Path B / Path C runtime import** into `backend_ops/app/`.
- **No `frontend_ops/`, `frontend/`, `backend/` change.** B5
  stays GET-only.
- **No request body.** The route currently takes no body — the
  operator's intent is encoded by the existing
  `human_decisions.selected_action_type` row (HUMAN_REQUIRED path)
  or by `recommendations.governance_truth_json["recommended_action"]`
  (AUTO_EXECUTE path). A request body is not invented in this
  slice.

---

## 2. Request

```
POST /ops/incidents/{incident_id}/execute-action
Headers:
    X-Demo-User-Email: <seeded operator email>
Body: (none)
```

Demo identity is resolved via the existing M2.7 dependency
`api/dependencies.resolve_demo_user` (ADR-005). Missing / unknown /
inactive users get **401**. The resolved user's id is recorded as
`actor_id` on the audit row with `actor_type="USER"` (matching
M3.6b's pattern for operator-triggered writes).

---

## 3. Response

`201 Created` on success, with body shape `ExecuteActionResponse`:

```jsonc
{
  "action_attempt": {
    "id": "act_<hex>",
    "incident_id": "inc_a",
    "action_type": "TRANSFER",
    "status": "EXECUTED",      // or "FAILED"
    "request_payload_json":  { ... },
    "response_payload_json": { ... } | null,
    "created_at": "2026-05-04T12:00:00Z",
    "completed_at": "2026-05-04T12:00:00Z" | null
  },
  "audit_event_name": "action.execution.attempted",
  "audit_log_id": "aud_<hex>",
  "precondition": {
    "allowed": true,
    "reason_code": "POLICY_AUTO_EXECUTE_ALLOWED",
    "policy_route": "AUTO_EXECUTE" | "HUMAN_REQUIRED" | null,
    "policy_decision_id": "pdec_<hex>" | null,
    "human_decision_id":  "hdec_<hex>" | null,
    "human_decision_type":
        "APPROVE" | "REJECT" | "OVERRIDE" | "REQUEST_MORE_INFO" | null,
    "decision_source": "POLICY_ROUTE" | "HUMAN_DECISION" | "NONE"
  },
  "simulation": {
    "incident_id":         "inc_a",
    "incident_type":       "stockout",
    "action_type":         "TRANSFER",
    "status":              "EXECUTED" | "FAILED",
    "request_payload_json":  { ... },
    "response_payload_json": { ... },
    "outcome_candidate_json": { ... } | null,
    "reason_code":         "STOCKOUT_SIMULATION_EXECUTED" | …,
    "simulator_version":   "stockout-simulator-v1"
  }
}
```

The response is `extra="forbid"`-validated, so `observed_outcome_id`,
`llm_call_log_id`, `chain_of_thought`, `reasoning`,
`thought_process`, `prompt`, `llm_response`, etc. **cannot** appear.
A test in `test_execute_action_api_m5.py` walks the response tree
to enforce this at runtime.

`simulation.outcome_candidate_json` is a **candidate**, not an
`ObservedOutcome`. It is **not** persisted to `observed_outcomes`
by this route — that is M5.5's job. Surfacing the candidate lets
M4 / M5.6 UI render a preview without re-running the simulator.

---

## 4. Errors

| Status | Source | Cases |
|---|---|---|
| **401** | `resolve_demo_user` | Missing `X-Demo-User-Email` header; unknown email; inactive user. |
| **404** | `NotFoundError` handler | The `incident_id` does not exist in `incidents`. |
| **409** | `ConflictError` handler | Preconditions block (`POLICY_DECISION_REQUIRED`, `HUMAN_DECISION_REQUIRED`, `HUMAN_REJECTED_BLOCKED`, `HUMAN_MORE_INFO_BLOCKED`, `UNSUPPORTED_POLICY_ROUTE_BLOCKED`, `UNSUPPORTED_HUMAN_DECISION_BLOCKED`). Action source missing (`ACTION_TYPE_REQUIRED`). Invalid actor combinations. |
| **201** | success | Both `EXECUTED` and `FAILED` simulator results return 201. A simulator-side FAILED is operational evidence (the failed attempt is recorded with status `FAILED`), not an HTTP error. |

The error JSON shape matches the existing app-level `ConflictError`
/ `NotFoundError` handlers
(`{"detail": "<reason_code or message>"}`).

---

## 5. Side effects

On success the route writes:

- exactly one `action_attempts` row, and
- exactly one `audit_logs` row with
  `event_name = "action.execution.attempted"`.

It does **not** write:

- any `observed_outcomes` row;
- any second `audit_logs` row (incident-status transition is
  intentionally not invoked — see
  [M5_4_EXECUTE_ACTION_SERVICE_CONTRACT.md](M5_4_EXECUTE_ACTION_SERVICE_CONTRACT.md)
  §5);
- any `recommendations`, `policy_decisions`, or `human_decisions`
  row;
- any evidence-export bundle.

The audit row's `before_json` is `null`; the `after_json` carries
the keys documented in
[M5_4_EXECUTE_ACTION_SERVICE_CONTRACT.md](M5_4_EXECUTE_ACTION_SERVICE_CONTRACT.md)
§4: `incident_id`, `action_attempt_id`, `action_type`, `status`,
`reason_code`, `simulator_version`, `policy_decision_id`, plus
`human_decision_id` only when the precondition's
`decision_source` is `HUMAN_DECISION`.

`incidents.status` is **not** mutated. M5.4.2 keeps the lifecycle
posture documented in the M5.4.1 contract; if a later slice
decides `WAITING_HUMAN → ACTION_SUBMITTED` should fire alongside
this route, that slice will compose `transition_incident_status`
explicitly and surface the second audit row in the response.

---

## 6. Truth-type boundary

This slice preserves the truth-type separation from RFC §15.3:

- `GovernanceTruth` is **read** (the AUTO_EXECUTE path inspects
  the latest recommendation's
  `governance_truth_json["recommended_action"]`) but **never
  modified**.
- `HumanSignedDecision` is **read** (the HUMAN_REQUIRED path
  forwards the decision history to the M5.2 precondition contract);
  never modified.
- `EffectiveDecision` is finally surfaced over HTTP: the response
  carries `precondition.decision_source` plus the
  `action_attempts` row that records what the system actually
  did.
- `ObservedOutcome` is **not** produced by this route. The
  simulator's `outcome_candidate_json` is informational; it is
  **never** auto-promoted to `observed_outcomes` and is **never**
  promoted to `OracleTruth`. That boundary remains
  `PRODUCTIZATION_BOUNDARY.md` §2.4 / RFC §15.3 #3.
- `OracleTruth` lives only in `data/cases/` and is not read.
- `AuditLog` remains append-only (M2.10 trigger continues to
  enforce this at the DB layer).

---

## 7. Test coverage added in M5.4.2

| Test file | What it locks |
|---|---|
| `test_execute_action_api_m5.py` | Route registration; demo identity (missing / unknown / inactive → 401); missing incident → 404; preconditions block paths (no policy decision, HUMAN_REQUIRED + no human decision, REJECT) → 409 with reason code preserved and zero rows written; allowed paths (AUTO_EXECUTE, HUMAN_REQUIRED + APPROVE / OVERRIDE) → 201 with exactly one `action_attempts` + one `audit_logs` row; simulator-FAILED still returns 201 with `status="FAILED"`; response shape carries the full `action_attempt` / `precondition` / `simulation` / `audit_event_name` / `audit_log_id` set; response carries no `observed_outcome_id` / `llm_call_log_id` / `chain_of_thought` / `prompt` / `llm_response` keys; zero `observed_outcomes` rows are ever written; audit `event_name` = `"action.execution.attempted"`; audit `after_json` carries the documented keys (with `human_decision_id` present only on the HUMAN_REQUIRED path); incident status is unchanged; `/record-outcome` route remains absent; no PUT/PATCH/DELETE under `/ops`; latest human decision wins when multiple exist; missing action source returns 409 with `ACTION_TYPE_REQUIRED`. |
| `test_action_execution_service_m5.py` (extended) | M5.4.1 service test no longer asserts `/execute-action` is absent. Replaced with: service / repository modules declare no router and import nothing from `fastapi`; the new `/execute-action` route exists exactly once and is POST-only; `/record-outcome` remains absent. |
| `test_product_invariants_m2.py` (extended) | `EXPECTED_ROUTE_SURFACE` now includes `("/ops/incidents/{incident_id}/execute-action", "POST")`. `_FUTURE_ROUTE_PATH_FRAGMENTS` drops `/execute-action` (the `EXPECTED_ROUTE_SURFACE` pin is now the source of truth) and keeps `/record-outcome`. |
| `test_health.py`, `test_run_recommendation_api_m3.py`, `test_recommendation_evidence_contract_m3.py`, `test_operator_actor_attribution_m4_prep.py`, `test_noop_llm_provider_m3.py`, `test_prompt_versions_model_m3.py`, `test_prompt_version_binding_m3.py`, `test_recommendation_models_m3.py`, `test_recommendation_repositories_m3.py`, `test_policy_gate_kernel_m3.py`, `test_recommendation_service_m3.py`, `test_stockout_rules_kernel_m3.py`, `test_services.py`, `test_seed_script_boundary.py`, `test_action_outcomes_models_m5.py`, `test_execution_preconditions_m5.py`, `test_stockout_action_simulator_m5.py` (extended) | All route-surface assertions now admit `/ops/incidents/{incident_id}/execute-action`. The B5 GET-only scan in `backend/tests/test_route_scan_get_only.py` is unchanged. |

---

## 8. Follow-ups for M5.5 and M5.6

The future M5.5 record-outcome slice will:

- Add `POST /ops/incidents/{incident_id}/record-outcome`.
- Persist a row in `observed_outcomes` keyed by
  `action_attempts.id`.
- Lock the closed `outcome_status` vocabulary at the M5.5
  endpoint layer (deferred from M5.1a).
- Append exactly one `audit_logs` row with a new
  `action.outcome.recorded` event name.

The future M5.6 UI slice (`frontend_ops/`) will surface the
M5.4.2 response in the Operator Console and let an operator
trigger the route from a button.

Neither concern is part of this slice.

---

*End of M5.4.2 Execute Action Route Contract. The next slice
(M5.5) introduces the record-outcome endpoint that closes the
truth loop with a persisted `ObservedOutcome`.*
