# M5.5.1 Outcome Recording Service Contract — Route-Free

**Slice:** M5.5.1 — Record-observed-outcome service + repository,
route-free.
**Status:** Service + repository write path only. **No HTTP route,
no DB migration, no incident-status mutation, no `action_attempts`
mutation, no evidence export, no real LLM call are introduced in
this slice.**
**Date:** 2026-05-04.
**Source of truth:** RFC §6.5 (`ObservedOutcome`), §10.4
(`observed_outcomes`, `audit_logs` field drafts), §11 (API surface),
§13 (runtime mode), §15.3 #3 (`ObservedOutcome ≠ OracleTruth`);
[PRODUCTIZATION_BOUNDARY.md](PRODUCTIZATION_BOUNDARY.md) §2.4
(L1 isolation), §2.7 (supervised execution), §2.8 (audit
append-only), §4 (B5 read-only, `/ops` POST-only);
[PRODUCT_ACCEPTANCE_MATRIX.md](PRODUCT_ACCEPTANCE_MATRIX.md);
[PRODUCTIZATION_ROADMAP_v1_1.md](PRODUCTIZATION_ROADMAP_v1_1.md);
[M3_TRUTH_RECOMMENDATION_CONTRACT.md](M3_TRUTH_RECOMMENDATION_CONTRACT.md)
§4 (truth-type semantics);
[M5_1_ACTION_OUTCOME_FIELD_MAPPING.md](M5_1_ACTION_OUTCOME_FIELD_MAPPING.md)
(M5.1 tables this service writes);
[M5_4_EXECUTE_ACTION_SERVICE_CONTRACT.md](M5_4_EXECUTE_ACTION_SERVICE_CONTRACT.md)
(M5.4.1 service that produces the `action_attempts` rows this
slice records outcomes for);
[M5_4_EXECUTE_ACTION_ROUTE_CONTRACT.md](M5_4_EXECUTE_ACTION_ROUTE_CONTRACT.md)
(M5.4.2 route).

---

## 1. Scope

What this slice adds:

- `backend_ops/app/repositories/observed_outcomes.py` —
  append-only repository (`add` / `get_by_id` /
  `list_for_incident` / `list_for_action_attempt`).
- `backend_ops/app/services/outcome_recording.py` — route-free
  `record_observed_outcome_for_action_attempt(...)` service plus
  the frozen `RecordOutcomeResult` dataclass.
- A closed audit-event vocabulary entry
  (`OUTCOME_OBSERVED_RECORDED_AUDIT_NAME = "outcome.observed.recorded"`).
- Closed reason-code constants for the deterministic block paths
  (`OUTCOME_INCIDENT_MISMATCH`, `OUTCOME_INVALID_COST`,
  `OUTCOME_INVALID_DELAY`, `OUTCOME_INVALID_STATUS`,
  `OUTCOME_ATTEMPT_NOT_TERMINAL`,
  `OUTCOME_ALREADY_RECORDED`).
- `backend_ops/tests/test_outcome_recording_service_m5.py` —
  focused tests using the M5.4.1 fake-session pattern.
- This document.

**This slice is service + repository only.** Explicit non-scope:

- **No HTTP route.** No
  `POST /ops/incidents/{incident_id}/record-outcome`,
  no `GET /ops/incidents/{incident_id}/observed-outcomes`,
  no preview / dry-run endpoint. M5.5.2 owns the record-outcome
  route.
- **No execute-action change.** The M5.4.2 route is unchanged;
  the M5.4.1 service does not import this module.
- **No `action_attempts` mutation.** The attempt's `status`,
  `request_payload_json`, `response_payload_json`, and
  `completed_at` are immutable from the M5.5 surface.
- **No incident-status change.** Recording an outcome is pure
  evidence; the lifecycle transition (e.g.
  `ACTION_SUBMITTED → RESOLVED`) belongs to a later slice.
- **No DB migration.** Alembic head remains
  `0010_action_outcomes`.
- **No new model, no new schema, no new repository beyond the
  one above.**
- **No evidence export, no bundle write.** M7 territory.
- **No real LLM provider, no API key, no SDK import.**
- **No L1 research-core read or import** — `data/cases/`,
  `evaluation.py`, `src/evaluation.py`, `action_code_mapper.py`,
  `src/action_code_mapper.py` are not touched.
  `ObservedOutcome` is operational evidence and **never**
  becomes `OracleTruth` (RFC §15.3 #3).
- **No Path B / Path C runtime import** into `backend_ops/app/`.
- **No `frontend_ops/`, `frontend/`, `backend/` change.** B5
  stays GET-only.

---

## 2. How the service works

```
record_observed_outcome_for_action_attempt(
    session, *,
    incident_id, action_attempt_id,
    cost_actual, sla_preserved, delay_hours,
    outcome_status, customer_impact=None,
    actor_type="SYSTEM", actor_id=None,
    observed_outcome_id=None, audit_log_id=None,
    recorded_at=None,
):
    # 1. Validate actor + payload up-front so the DB never sees
    #    a negative cost or empty status.
    _validate_actor(actor_type, actor_id)
    _validate_outcome_payload(cost_actual, sla_preserved,
                              delay_hours, outcome_status)

    # 2. Validate incident + action_attempt exist and are paired.
    incident = incidents_service.get_incident_or_raise(...)   # 404
    attempt  = action_attempts_repo.get_by_id(...)             # 404
    if attempt.incident_id != incident.id:
        raise ConflictError("OUTCOME_INCIDENT_MISMATCH")       # 409

    # 3. Validate the attempt is in a terminal status
    #    (EXECUTED / FAILED). PENDING / CANCELLED block.
    if attempt.status not in {"EXECUTED", "FAILED"}:
        raise ConflictError("OUTCOME_ATTEMPT_NOT_TERMINAL")    # 409

    # 4. Enforce v0.1 one-outcome-per-attempt rule.
    if observed_outcomes_repo.list_for_action_attempt(attempt.id):
        raise ConflictError("OUTCOME_ALREADY_RECORDED")        # 409

    # 5. Insert exactly one observed_outcomes row + one audit row.
    observed_outcomes_repo.add(session, ObservedOutcome(...))
    audit_service.append_audit_log(
        session,
        event_name="outcome.observed.recorded",
        before_json=None,
        after_json={...},
    )
    session.flush()
    return RecordOutcomeResult(observed_outcome, audit_log)
```

The function is purely evidence-recording: same inputs → same
shape, same row counts. It does not call the simulator, the
precondition contract, the policy gate, or the recommendation
kernel; it only consumes the `action_attempts` row produced by
M5.4.

---

## 3. Duplicate-outcome policy (v0.1)

**Service-layer block (option B from the slice prompt).**

The first `record_observed_outcome_for_action_attempt(...)` call
for a given `action_attempt_id` writes a row. A second call
raises `ConflictError("OUTCOME_ALREADY_RECORDED")` and writes
**nothing** (no observed_outcome, no audit row).

Why option B:

- v0.1 only needs a single, definitive observation per attempt.
  Interim+final observations (option A) are a richer model that
  the M5.6 UI / M7 evidence export do not yet need.
- A duplicate would produce a second audit row, which the
  outcome-monitor read paths would have to disambiguate. Blocking
  at the service layer keeps the audit timeline single-rowed per
  attempt.
- A DB-level UNIQUE constraint on
  `observed_outcomes.action_attempt_id` is intentionally **not**
  introduced in this slice (and was deferred from M5.1a). If
  M5.5.2 / M5.6 / M5.7 product feedback shifts to option A
  ("interim observations are useful"), the migration to admit
  multiple rows is non-trivial; deferring the DB UNIQUE keeps
  that escape hatch open without a follow-up
  `drop constraint` migration. The service-layer rule is the
  current source of truth.

The M5.5.2 route handler will translate
`ConflictError("OUTCOME_ALREADY_RECORDED")` to **409** via the
existing `ConflictError` handler.

---

## 4. Audit row shape

```
event_name = "outcome.observed.recorded"
actor_type = caller-supplied ("SYSTEM" / "USER" / "CONNECTOR")
actor_id   = caller-supplied
before_json = None
after_json = {
    "incident_id":          str,
    "action_attempt_id":    str,
    "observed_outcome_id":  str,
    "cost_actual":          float,
    "sla_preserved":        bool,
    "delay_hours":           float,
    "customer_impact":      str | None,
    "outcome_status":       str,
}
```

`before_json` is `None` because nothing is being mutated — the
observation is created from scratch. The closed
`event_name` `"outcome.observed.recorded"` deliberately does not
match the `^(?:incident|recommendation)\.…$` regex used by the
M2/M3 closed-vocabulary scan and so falls into the `outcome.*`
namespace owned by M5.

The audit row's `actor_id` is the caller's responsibility. The
M5.5.2 route handler will resolve the demo user via the existing
`api/dependencies.resolve_demo_user` and pass
`actor_type="USER"` / `actor_id=user.id`, mirroring the M3.6b /
M5.4.2 pattern. M5.5.1 itself accepts any of the audit-vocabulary
actor types so that a system-triggered or test-fixture-triggered
call can also exercise the service.

Per `PRODUCTIZATION_BOUNDARY.md` §2.8 the audit log is
append-only.

---

## 5. Validation matrix

| Failure | Raises | Reason code |
|---|---|---|
| Incident does not exist | `NotFoundError` (-> 404) | n/a |
| `action_attempt_id` does not exist | `NotFoundError` (-> 404) | n/a |
| `action_attempt.incident_id != incident_id` | `ConflictError` (-> 409) | `OUTCOME_INCIDENT_MISMATCH` |
| Attempt status not in `{EXECUTED, FAILED}` | `ConflictError` (-> 409) | `OUTCOME_ATTEMPT_NOT_TERMINAL` |
| `cost_actual < 0` | `ConflictError` (-> 409) | `OUTCOME_INVALID_COST` |
| `delay_hours < 0` | `ConflictError` (-> 409) | `OUTCOME_INVALID_DELAY` |
| `sla_preserved` not a `bool` | `ConflictError` (-> 409) | `OUTCOME_INVALID_STATUS` |
| `outcome_status` empty / whitespace / non-string | `ConflictError` (-> 409) | `OUTCOME_INVALID_STATUS` |
| Duplicate outcome for same `action_attempt_id` | `ConflictError` (-> 409) | `OUTCOME_ALREADY_RECORDED` |
| Invalid actor combination | `ConflictError` (-> 409) | n/a — surfaces actor message |

Numeric non-negativity is also enforced at the DB layer by the
M5.1a CHECK constraints
(`ck_observed_outcomes_cost_actual_non_negative`,
`ck_observed_outcomes_delay_hours_non_negative`); the service
checks first so the DB never receives a doomed insert.

---

## 6. Append-only / no-mutation invariants

- The repository exposes **only** `add` / `get_by_id` /
  `list_for_incident` / `list_for_action_attempt`. No
  `update_*` / `delete_*` / `set_*` / `patch_*` helpers exist or
  may be added (locked by AST test).
- The service writes **only** new `observed_outcomes` and
  `audit_logs` rows. It does not modify the `action_attempts`
  row or any prior row of any other table.
- The service does not call `commit()` or `rollback()`; the
  request-time DB dependency owns transaction boundaries (locked
  by grep + AST test).
- No `data/cases/`, `evaluation.py`, `action_code_mapper.py`,
  or `OracleTruth` reference appears in the new service or
  repository (locked by grep test).

---

## 7. Truth-type boundary

This slice closes the M5 truth loop without violating RFC §15.3:

- `GovernanceTruth` is unchanged.
- `HumanSignedDecision` is unchanged.
- `EffectiveDecision` is unchanged — that was finalised by
  M5.4.1 / M5.4.2.
- `ObservedOutcome` is **finally written** by this service. It
  lives in `observed_outcomes` (M5.1a) and is rolled up into
  `audit_logs` (this slice).
- `ObservedOutcome` is **never** an `OracleTruth`. The service
  does not import, write to, or otherwise reference
  `data/cases/`, `evaluation.py`, `src/evaluation.py`,
  `action_code_mapper.py`, or `src/action_code_mapper.py`
  (`PRODUCTIZATION_BOUNDARY.md` §2.4, RFC §15.3 #3).
- `OracleTruth` lives only in `data/cases/` and is not read.
- `AuditLog` remains append-only.

---

## 8. Test coverage added in M5.5.1

| Test file | What it locks |
|---|---|
| `test_outcome_recording_service_m5.py` | Validation paths: missing incident → `NotFoundError`; missing action_attempt → `NotFoundError`; incident/attempt mismatch → `ConflictError("OUTCOME_INCIDENT_MISMATCH")`; non-terminal attempt status → `ConflictError("OUTCOME_ATTEMPT_NOT_TERMINAL")`; negative cost / delay → `OUTCOME_INVALID_COST` / `OUTCOME_INVALID_DELAY`; empty `outcome_status` → `OUTCOME_INVALID_STATUS`; invalid actor → `ConflictError`. All blocked paths write zero `observed_outcomes` and zero `audit_logs` rows. Allowed path: writes exactly one `observed_outcomes` row plus one `audit_logs` row with `event_name="outcome.observed.recorded"` and the documented `after_json`. Result invariants: `RecordOutcomeResult` is frozen. Side effects: incident.status is unchanged; the action_attempt row is unchanged; no second audit row is written. Duplicate-outcome rule: a second call for the same `action_attempt_id` raises `ConflictError("OUTCOME_ALREADY_RECORDED")` and writes nothing. Repository surface: only `add` / `get_by_id` / `list_for_incident` / `list_for_action_attempt` (AST scan). Service / repository module imports: no L1 / Path B/C / LLM SDK; no `commit(` / `rollback(`; no `data/cases` / `evaluation.py` / `action_code_mapper` / `OracleTruth` reference. Route surface: `/ops` is unchanged; `/record-outcome` route fragment is still absent; no PUT/PATCH/DELETE under `/ops`. B5 GET-only scan still passes. |

---

## 9. Follow-ups for M5.5.2

The future M5.5.2 route slice will:

- Add `POST /ops/incidents/{incident_id}/record-outcome` to
  `backend_ops/app/api/incidents.py`.
- Resolve the demo user via `api/dependencies.resolve_demo_user`
  and call
  `record_observed_outcome_for_action_attempt(...)` with
  `actor_type="USER"` / `actor_id=user.id`.
- Translate `RecordOutcomeResult` into a response shape using
  the existing `ObservedOutcomeRead` Pydantic schema (M5.1a).
- Update `EXPECTED_ROUTE_SURFACE` and the per-test expected
  route lists to admit the new route, mirroring the M5.4.2
  pattern.
- Optionally finalise the `outcome_status` closed vocabulary
  (deferred from M5.1a / M5.5.1).

None of those concerns are part of this slice.

---

*End of M5.5.1 Outcome Recording Service Contract. The next
slice (M5.5.2) introduces the
`POST /ops/incidents/{incident_id}/record-outcome` HTTP endpoint
that wraps the service implemented here.*
