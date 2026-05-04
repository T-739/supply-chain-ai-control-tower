# M5.5.2 Record Outcome Route Contract

**Slice:** M5.5.2 — `POST /ops/incidents/{incident_id}/record-outcome`.
**Status:** Single HTTP route + request/response schemas. **No DB
migration, no execute-action change, no `action_attempts`
mutation, no incident-status mutation, no evidence export, no real
LLM call, no L1 research-core write are introduced in this slice.**
**Date:** 2026-05-04.
**Source of truth:** RFC §6.5 (`ObservedOutcome`), §10.4
(`observed_outcomes`, `audit_logs` field drafts), §11 (API
surface), §13 (runtime mode), §15.3 #3
(`ObservedOutcome ≠ OracleTruth`);
[PRODUCTIZATION_BOUNDARY.md](PRODUCTIZATION_BOUNDARY.md) §2.4
(L1 isolation), §2.7 (supervised execution), §2.8 (audit
append-only), §4 (B5 read-only, `/ops` POST-only);
[PRODUCT_ACCEPTANCE_MATRIX.md](PRODUCT_ACCEPTANCE_MATRIX.md);
[PRODUCTIZATION_ROADMAP_v1_1.md](PRODUCTIZATION_ROADMAP_v1_1.md);
[ADR/ADR-005-demo-identity-strategy.md](ADR/ADR-005-demo-identity-strategy.md)
(demo identity);
[M5_1_ACTION_OUTCOME_FIELD_MAPPING.md](M5_1_ACTION_OUTCOME_FIELD_MAPPING.md)
(M5.1 tables this route writes);
[M5_4_EXECUTE_ACTION_SERVICE_CONTRACT.md](M5_4_EXECUTE_ACTION_SERVICE_CONTRACT.md)
(M5.4.1 service that produces the `action_attempts` rows this
route consumes);
[M5_4_EXECUTE_ACTION_ROUTE_CONTRACT.md](M5_4_EXECUTE_ACTION_ROUTE_CONTRACT.md)
(M5.4.2 sibling route);
[M5_5_OUTCOME_RECORDING_SERVICE_CONTRACT.md](M5_5_OUTCOME_RECORDING_SERVICE_CONTRACT.md)
(M5.5.1 service this route wraps).

---

## 1. Scope

What this slice adds:

- A single new HTTP route in
  `backend_ops/app/api/incidents.py`:
  `POST /ops/incidents/{incident_id}/record-outcome`.
- Request schema `RecordOutcomeRequest` and response schema
  `RecordOutcomeResponse` in
  `backend_ops/app/schemas/action_outcomes.py`.
- Route surface updates across the M2 / M3 / M5 invariant tests
  so the new route is admitted exactly once.
- API tests in
  `backend_ops/tests/test_record_outcome_api_m5.py`.
- This document.

**This slice adds exactly one HTTP route.** Explicit non-scope:

- **No execute-action change.** The M5.4.2 route is unchanged.
- **No `action_attempts` mutation.** The referenced attempt's
  `status`, `request_payload_json`, `response_payload_json`, and
  `completed_at` are immutable from the M5.5 surface (the API
  test snapshots the row before the call and re-asserts every
  field after).
- **No incident-status mutation.** The route does not call
  `transition_incident_status`; `incidents.status` is unchanged
  across a record-outcome call.
- **No evidence-export route, no bundle write.** M7 territory.
- **No DB migration.** Alembic head remains
  `0010_action_outcomes`.
- **No new model.** Persistence shape stays the M5.1a contract.
- **No real LLM provider, no API key, no SDK import.**
- **No L1 research-core read or import or write** —
  `data/cases/`, `evaluation.py`, `src/evaluation.py`,
  `action_code_mapper.py`, `src/action_code_mapper.py` are
  not touched. `ObservedOutcome` is operational evidence and
  **never** becomes `OracleTruth` (RFC §15.3 #3).
- **No Path B / Path C runtime import** into
  `backend_ops/app/`.
- **No `frontend_ops/`, `frontend/`, `backend/` change.** B5
  stays GET-only.

---

## 2. Request

```
POST /ops/incidents/{incident_id}/record-outcome
Headers:
    X-Demo-User-Email: <seeded operator email>
Content-Type: application/json
Body (RecordOutcomeRequest, extra="forbid"):
{
  "action_attempt_id": "act_<hex>",
  "cost_actual":       100.0,         // float, ge=0
  "sla_preserved":     true,          // bool (strict)
  "delay_hours":       4.0,           // float, ge=0
  "outcome_status":    "RESOLVED",    // 1..64 chars, non-blank
  "customer_impact":   "transferred_fulfilment"  // optional, ≤255
}
```

Schema-layer rules (caught with HTTP 422 *before* the request
reaches the service):

- `cost_actual` must satisfy `Field(ge=0)`.
- `delay_hours` must satisfy `Field(ge=0)`.
- `outcome_status` must satisfy `Field(min_length=1, max_length=64)`
  *and* be non-blank after `.strip()` (a `field_validator`
  rejects whitespace-only).
- `sla_preserved` must be a `bool` (Pydantic v2's strict-bool
  default rejects `"yes"`/`"no"` strings).
- `extra="forbid"` rejects any stray field — including
  `oracle_truth_id`, `case_id`, `evaluation_id`,
  `llm_call_log_id`, `chain_of_thought`, `reasoning`, `prompt`,
  `llm_response`. A parametrized API test exercises each.

Demo identity is resolved via the existing M2.7 / M5.4.2
dependency `api/dependencies.resolve_demo_user` (ADR-005). Missing
/ unknown / inactive users get **401**. The resolved user's id is
recorded as `actor_id` on the audit row with `actor_type="USER"`.

---

## 3. Response

`201 Created` on success, with body shape `RecordOutcomeResponse`:

```jsonc
{
  "observed_outcome": {
    "id":                 "out_<hex>",
    "incident_id":        "inc_<hex>",
    "action_attempt_id":  "act_<hex>",
    "cost_actual":        100.0,
    "sla_preserved":      true,
    "delay_hours":        4.0,
    "customer_impact":    "transferred_fulfilment" | null,
    "outcome_status":     "RESOLVED",
    "recorded_at":        "2026-05-04T12:00:00Z"
  },
  "audit_event_name": "outcome.observed.recorded",
  "audit_log_id":     "aud_<hex>"
}
```

The response is `extra="forbid"`-validated, so `oracle_truth_id`,
`case_id`, `evaluation_id`, `llm_call_log_id`, `chain_of_thought`,
`reasoning`, `prompt`, `llm_response`, etc. **cannot** appear. A
test in `test_record_outcome_api_m5.py` walks the response tree
to enforce this at runtime.

---

## 4. Errors

| Status | Source | Cases |
|---|---|---|
| **401** | `resolve_demo_user` | Missing `X-Demo-User-Email`; unknown email; inactive user. |
| **404** | `NotFoundError` handler | The `incident_id` does not exist in `incidents`; the `action_attempt_id` does not exist in `action_attempts`. |
| **409** | `ConflictError` handler | `OUTCOME_INCIDENT_MISMATCH`: the action_attempt belongs to a different incident. `OUTCOME_ATTEMPT_NOT_TERMINAL`: attempt status is not in `{EXECUTED, FAILED}`. `OUTCOME_ALREADY_RECORDED`: a prior outcome already exists for this `action_attempt_id` (M5.5.1 one-outcome-per-attempt rule). Invalid actor combinations. |
| **422** | Pydantic | `cost_actual < 0`, `delay_hours < 0`, empty / whitespace `outcome_status`, missing required field, wrong type, or any `extra="forbid"` stray field. |
| **201** | success | One `observed_outcomes` row + one `audit_logs` row written; `incidents.status` unchanged; `action_attempts` row unchanged. |

The error JSON shape matches the existing app-level
`ConflictError` / `NotFoundError` handlers
(`{"detail": "<reason_code or message>"}`).

---

## 5. Side effects

On success the route writes:

- exactly one `observed_outcomes` row, and
- exactly one `audit_logs` row with
  `event_name = "outcome.observed.recorded"`.

It does **not** write:

- any `action_attempts` row (insert or update);
- any second `audit_logs` row;
- any `recommendations`, `policy_decisions`, or
  `human_decisions` row;
- any evidence-export bundle;
- any L1 research-core artifact (`data/cases/`,
  `evaluation.py`, `src/evaluation.py`, `action_code_mapper.py`,
  `src/action_code_mapper.py`).

The audit row's `before_json` is `null`; the `after_json` carries
the keys documented in
[M5_5_OUTCOME_RECORDING_SERVICE_CONTRACT.md](M5_5_OUTCOME_RECORDING_SERVICE_CONTRACT.md)
§4: `incident_id`, `action_attempt_id`, `observed_outcome_id`,
`cost_actual`, `sla_preserved`, `delay_hours`, `customer_impact`,
`outcome_status`.

`incidents.status` is **not** mutated. The referenced
`action_attempts` row is **not** mutated. Both invariants are
asserted by API tests
(`test_incident_status_remains_unchanged`,
`test_action_attempt_remains_unchanged`).

---

## 6. Duplicate-outcome policy

Per
[M5_5_OUTCOME_RECORDING_SERVICE_CONTRACT.md](M5_5_OUTCOME_RECORDING_SERVICE_CONTRACT.md)
§3, the M5.5.1 service-layer rule is **one outcome per
action_attempt** in v0.1. A second
`POST /ops/incidents/{id}/record-outcome` call for the same
`action_attempt_id` returns **409** with
`detail="OUTCOME_ALREADY_RECORDED"` and writes nothing. This is
asserted end-to-end by
`test_first_call_succeeds_then_second_is_blocked`.

A DB-level UNIQUE constraint on
`observed_outcomes.action_attempt_id` is intentionally **not**
introduced in M5.1a / M5.5.1 / M5.5.2 — the deferral keeps open
a future option-A path (interim+final outcomes) without a
follow-up `drop constraint` migration.

---

## 7. Truth-type boundary

This slice closes the M5 truth loop over HTTP without violating
RFC §15.3:

- `GovernanceTruth` is unchanged.
- `HumanSignedDecision` is unchanged.
- `EffectiveDecision` is unchanged — that was finalised by
  M5.4.1 / M5.4.2.
- `ObservedOutcome` is finally **persisted by an HTTP route**.
  It lives in `observed_outcomes` (M5.1a) and is rolled up into
  `audit_logs` (this slice).
- `ObservedOutcome` is **never** `OracleTruth`. The route does
  not import, write to, or otherwise reference `data/cases/`,
  `evaluation.py`, `src/evaluation.py`, `action_code_mapper.py`,
  or `src/action_code_mapper.py`. A grep + AST scan in
  `test_outcome_recording_service_m5.py` proves this for the
  service / repository; an analogous scan in the route file
  passes for the API surface (no new L1 import was added).
- `OracleTruth` lives only in `data/cases/` and is not read.
- `AuditLog` remains append-only (M2.10 trigger continues to
  enforce this at the DB layer).

---

## 8. Test coverage added in M5.5.2

| Test file | What it locks |
|---|---|
| `test_record_outcome_api_m5.py` | Route registration; demo identity (missing / unknown / inactive → 401); missing incident → 404; missing action_attempt → 404; incident/attempt mismatch → 409 with `OUTCOME_INCIDENT_MISMATCH`; non-terminal attempt → 409 with `OUTCOME_ATTEMPT_NOT_TERMINAL`; duplicate outcome → 409 with `OUTCOME_ALREADY_RECORDED`; valid request → 201 with exactly one `observed_outcomes` + one `audit_logs` row; schema-layer validation for negative cost / delay, empty / whitespace `outcome_status`, and stray fields (`chain_of_thought`, `oracle_truth_id`, `case_id`, `evaluation_id`, `llm_call_log_id`, `prompt`, `llm_response`) → 422 with zero rows written; response shape carries `observed_outcome` / `audit_event_name` / `audit_log_id` and no forbidden keys; `audit_event_name` = `"outcome.observed.recorded"`; `audit.after_json` carries the documented keys; `incident.status` unchanged; `action_attempts` row unchanged; `/ops` route surface has exactly 11 (path, method) entries after M5.5.2; no PUT/PATCH/DELETE under `/ops`; first call succeeds and a second is blocked end-to-end. |
| `test_outcome_recording_service_m5.py` (extended) | M5.5.1 service test no longer asserts `/record-outcome` is absent. Replaced with: the M5.5.2 route exists exactly once and is POST-only; service / repository module imports nothing from `fastapi`; the `EXPECTED_ROUTE_SURFACE` pin is the source of truth. |
| `test_action_execution_service_m5.py` (extended) | `/record-outcome` is no longer asserted absent; the M5.5.2 route is admitted via a sibling parity check. |
| `test_action_outcomes_models_m5.py` (extended) | Route surface admits the new `/record-outcome` route. The `/record-outcome` "absent" assertion is replaced with an evidence-export / observed-outcomes-listing forbidden-fragment scan. |
| `test_execute_action_api_m5.py` (extended) | The `/record-outcome` "absent" assertion is replaced with an exists-once-and-POST-only sibling check. |
| `test_execution_preconditions_m5.py`, `test_stockout_action_simulator_m5.py` (extended) | Route surface admits the new `/record-outcome` route. The "absent" assertions are replaced with exists-once-and-POST-only checks (or evidence-export forbidden-fragment scans). |
| `test_product_invariants_m2.py` (extended) | `EXPECTED_ROUTE_SURFACE` now includes `("/ops/incidents/{incident_id}/record-outcome", "POST")`. `_FUTURE_ROUTE_PATH_FRAGMENTS` drops `/record-outcome` (the `EXPECTED_ROUTE_SURFACE` pin is now the source of truth) and keeps the remaining future-slice fragments. |
| `test_health.py`, `test_run_recommendation_api_m3.py`, `test_recommendation_evidence_contract_m3.py`, `test_operator_actor_attribution_m4_prep.py`, `test_noop_llm_provider_m3.py`, `test_prompt_versions_model_m3.py`, `test_prompt_version_binding_m3.py`, `test_recommendation_models_m3.py`, `test_recommendation_repositories_m3.py`, `test_policy_gate_kernel_m3.py`, `test_recommendation_service_m3.py`, `test_stockout_rules_kernel_m3.py`, `test_services.py`, `test_seed_script_boundary.py`, `test_llm_call_logs_model_m3.py` (extended) | All route-surface assertions now admit `/ops/incidents/{incident_id}/record-outcome`. The B5 GET-only scan in `backend/tests/test_route_scan_get_only.py` is unchanged. |

---

## 9. Follow-ups

The future M5.6 / M7 slices may:

- Render the M5.5.2 response in the Operator Console
  (`frontend_ops/`).
- Add a dedicated GET read endpoint
  (`GET /ops/incidents/{id}/observed-outcomes`) — currently
  forbidden by the future-fragment guard.
- Lock the closed `outcome_status` vocabulary at the M5.5
  endpoint layer (deferred from M5.1a / M5.5.1).
- Add the M7 evidence-export route + bundle pipeline.

Neither concern is part of this slice.

---

*End of M5.5.2 Record Outcome Route Contract. M5 is now complete:
the EffectiveDecision / ObservedOutcome write surface is live and
the truth loop closes without violating
`ObservedOutcome ≠ OracleTruth`.*
