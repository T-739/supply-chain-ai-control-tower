# M5.4.1 Execute Action Service Contract — Route-Free

**Slice:** M5.4.1 — Execute action service + repository, route-free.
**Status:** Service + repository write path only. **No HTTP route, no
DB migration, no `observed_outcomes` write, no evidence export, no
incident-status change, no real LLM call are introduced in this
slice.**
**Date:** 2026-05-04.
**Source of truth:** RFC §6.3 (`EffectiveDecision`), §10.4
(`action_attempts`, `audit_logs` field drafts), §11 (API surface),
§13 (runtime mode), §15.3 (product invariants);
[PRODUCTIZATION_BOUNDARY.md](PRODUCTIZATION_BOUNDARY.md) §2.7
(supervised execution), §2.8 (audit append-only), §4 (B5 read-only,
`/ops` POST-only);
[PRODUCT_ACCEPTANCE_MATRIX.md](PRODUCT_ACCEPTANCE_MATRIX.md);
[PRODUCTIZATION_ROADMAP_v1_1.md](PRODUCTIZATION_ROADMAP_v1_1.md);
[M3_TRUTH_RECOMMENDATION_CONTRACT.md](M3_TRUTH_RECOMMENDATION_CONTRACT.md)
§4 (truth-type semantics);
[M5_1_ACTION_OUTCOME_FIELD_MAPPING.md](M5_1_ACTION_OUTCOME_FIELD_MAPPING.md)
(M5.1 tables this service writes);
[M5_2_EXECUTION_PRECONDITION_CONTRACT.md](M5_2_EXECUTION_PRECONDITION_CONTRACT.md)
(precondition contract this service consumes);
[M5_3_STOCKOUT_ACTION_SIMULATOR_CONTRACT.md](M5_3_STOCKOUT_ACTION_SIMULATOR_CONTRACT.md)
(simulator this service consumes).

---

## 1. Scope

What this slice adds:

- `backend_ops/app/repositories/action_attempts.py` — append-only
  repository with `add` / `get_by_id` / `list_for_incident` only.
- `backend_ops/app/services/action_execution.py` — route-free
  service exposing `execute_action_for_incident(...)` and a frozen
  `ExecuteActionResult` dataclass.
- A closed audit-event vocabulary entry
  (`ACTION_EXECUTION_ATTEMPTED_AUDIT_NAME = "action.execution.attempted"`).
- A closed reason-code constant for the missing-action case
  (`ACTION_TYPE_REQUIRED`).
- `backend_ops/tests/test_action_execution_service_m5.py` — focused
  tests using a fake session (no live DB), mirroring
  `test_recommendation_service_m3.py`.
- This document.

**This slice is service + repository only.** Explicit non-scope:

- **No HTTP route.** No `POST /ops/incidents/{id}/execute-action`
  is registered. M5.4.2 owns that route.
- **No `record-outcome` endpoint and no `observed_outcomes`
  write.** M5.5 owns outcome recording.
- **No evidence export, no bundle write.** M7 territory.
- **No DB migration.** Alembic head remains
  `0010_action_outcomes`.
- **No incident-status change** — see §5 below for the rationale.
- **No real LLM provider, no API key, no SDK import.**
- **No L1 research-core read or import** — `data/cases/`,
  `evaluation.py`, `src/evaluation.py`, `action_code_mapper.py`,
  `src/action_code_mapper.py` are not touched.
- **No Path B / Path C runtime import** into `backend_ops/app/`.
- **No `frontend_ops/`, `frontend/`, `backend/` change.**
- **No mutation of prior `recommendations`, `policy_decisions`,
  `human_decisions`, `events`, or `audit_logs`** rows. Append-only
  posture for governance / decision evidence is preserved.
- **No `observed_outcomes` import** in the new service or
  repository (locked by grep + AST tests).

---

## 2. How the service composes M5.2 + M5.3

```
execute_action_for_incident(session, incident_id):
    incident       = incidents_service.get_incident_or_raise(...)
    events         = events_repo.list_for_incident(...)
    human_decs     = human_decisions_repo.list_for_incident(...)
    latest_rec     = recommendations_repo.get_latest_for_incident(...)
    latest_pol     = policy_decisions_repo.get_by_recommendation_id(
                         latest_rec.id) if latest_rec else None

    precondition = evaluate_execution_preconditions(    # M5.2
        policy_decision=latest_pol,
        human_decisions=human_decs,
    )
    if not precondition.allowed:
        raise ConflictError(precondition.reason_code)   # 409

    action_type = _resolve_action_type(precondition, …)  # see §3

    sim = simulate_stockout_action(                      # M5.3
        incident_id=incident.id,
        incident_type=incident.incident_type,
        action_type=action_type,
        latest_event_payload=latest_event_payload,
    )

    # Insert exactly one action_attempts row + one audit row.
    attempt = ActionAttempt(
        id=…, incident_id=…, action_type=sim.action_type,
        status=sim.status,                # EXECUTED or FAILED
        request_payload_json=sim.request_payload_json,
        response_payload_json=sim.response_payload_json,
        completed_at=_utc_now(),
    )
    action_attempts_repo.add(session, attempt)
    audit_log = audit_service.append_audit_log(
        session,
        event_name="action.execution.attempted",
        actor_type=…, actor_id=…,
        before_json=None,
        after_json=audit_after_json,
    )
    session.flush()
    return ExecuteActionResult(...)
```

The latest recommendation and its paired policy decision are
recovered through the M3.6a 1:1 atomic-write contract (the unique
constraint `uq_policy_decisions_recommendation_id`), so the
"latest policy decision" is unambiguous.

The "latest human decision" is selected internally by the M5.2
precondition contract; this service only forwards the full history
and the contract picks `max(rows, key=(signed_at, id))`.

---

## 3. When an `action_attempts` row is inserted

| Precondition verdict | Action source | Insert? | Audit? |
|---|---|---|---|
| BLOCKED (any reason) | n/a | **No** | **No** — `ConflictError(reason_code)` is raised. |
| ALLOWED + `AUTO_EXECUTE` + recommendation has `recommended_action` | `recommendations.governance_truth_json["recommended_action"]` | **Yes** | **Yes** |
| ALLOWED + `AUTO_EXECUTE` + recommendation missing or has no `recommended_action` | n/a | **No** | **No** — `ConflictError("ACTION_TYPE_REQUIRED")`. |
| ALLOWED + `HUMAN_REQUIRED` + latest decision is `APPROVE` / `OVERRIDE` with `selected_action_type` | `human_decisions.selected_action_type` of the picked row | **Yes** | **Yes** |
| ALLOWED + `HUMAN_REQUIRED` + latest decision has `selected_action_type IS NULL` | n/a | **No** | **No** — `ConflictError("ACTION_TYPE_REQUIRED")`. |
| ALLOWED + simulator returns `EXECUTED` | (per row above) | **Yes**, `status='EXECUTED'`, with `response_payload_json` populated. | **Yes** |
| ALLOWED + simulator returns `FAILED` (e.g. `EXPEDITE_UNAVAILABLE`, non-stockout incident, invalid payload) | (per row above) | **Yes**, `status='FAILED'`, with `response_payload_json` populated and `outcome_candidate_json` not consumed. | **Yes** |

A simulator-side FAILED is **operational evidence**, not a
transactional rollback. Recording the failed attempt is what allows
the M5.4.2 endpoint and the future Action Monitor UI to show "we
tried action X and it failed because Y" without losing audit trail.

The `action_attempts.status` value comes directly from the
simulator (`EXECUTED` or `FAILED`); `PENDING` and `CANCELLED` are
M5.4.2 / M5.6 lifecycle concerns and are not produced here.

---

## 4. Audit row shape

```
event_name = "action.execution.attempted"
actor_type = caller-supplied ("SYSTEM" / "USER" / "CONNECTOR")
actor_id   = caller-supplied
before_json = None
after_json = {
    "incident_id":          str,
    "action_attempt_id":    str,
    "action_type":          str,    # mirrors the inserted row
    "status":               str,    # EXECUTED | FAILED
    "reason_code":          str,    # simulator reason code
    "simulator_version":    str,    # "stockout-simulator-v1"
    "policy_decision_id":   str,    # the precondition's pick
    "human_decision_id":    str,    # only when HUMAN_REQUIRED routed
}
```

`human_decision_id` is omitted when `precondition.decision_source`
is `POLICY_ROUTE` (i.e. AUTO_EXECUTE) so the absence is an explicit
"no human gate fired" signal rather than a `null`. The closed
`audit_event_name` is `action.execution.attempted`; it deliberately
does not match the `^(?:incident|recommendation)\.…$` regex used by
the M2/M3 closed-vocabulary scan and so falls into a new `action.*`
namespace owned by M5.

Per `PRODUCTIZATION_BOUNDARY.md` §2.8 the audit log is append-only.
No `before_json` is supplied because nothing is being mutated — the
action attempt is created from scratch.

The audit row's `actor_id` is the caller's responsibility. The
M5.4.2 route handler will resolve the demo user via the existing
`api/dependencies.resolve_demo_user` and pass
`actor_type="USER"` / `actor_id=user.id`, mirroring the M3.6a
pattern. M5.4.1 itself accepts any of the audit-vocabulary actor
types so that a system-triggered or test-fixture-triggered call
can also exercise the service.

---

## 5. Incident-status posture

**The service does not mutate `incident.status` in M5.4.1.**

Reasoning:

- M2.6's `transition_incident_status` itself appends an
  `incident.status.transitioned` audit row. Wiring it into M5.4.1
  would produce two audit rows per call instead of one, which
  breaks the closed M5.4.1 contract "exactly one
  `action.execution.attempted` audit row per call" tested below.
- Whether `WAITING_HUMAN → ACTION_SUBMITTED` should fire alongside
  this service is a product decision (when does an incident "leave"
  human triage?) that belongs to the M5.4.2 endpoint slice or the
  M5.6 UI slice, not to the route-free service. M5.4.1 is the
  smallest possible slice that records evidence for a single
  action attempt.
- The M5.1a `action_attempts` row already carries the lifecycle
  signal a downstream reader needs (`status`, `created_at`,
  `completed_at`); the M5.6 Operator UI can render
  "incident X is acting on attempt Y" from those fields without an
  additional `incidents.status` projection.

If a later slice decides the incident must transition, that slice
will:

1. call `transition_incident_status(...)` *before* this service so
   the M2.6 audit row lands first; or
2. extend this service with a new `transition: bool` argument that
   composes the call and emits exactly two audit rows (the
   transition row plus the attempt row).

Either path is documented in the M5.4.2 prompt; M5.4.1 makes no
change to `incidents.status`.

---

## 6. Append-only / no-mutation invariants

- The repository exposes **only** `add` / `get_by_id` /
  `list_for_incident`. No `update_*`, `delete_*`, `set_*`, or
  `patch_*` helpers exist or may be added (locked by AST test).
- The service writes **only** new `action_attempts` and
  `audit_logs` rows. It does not modify any prior row of any
  table — locked by tests that assert no `set_*` /
  `transition_incident_status` / `update` call appears in the
  service module.
- The service does not call `commit()` or `rollback()`; the
  request-time DB dependency owns transaction boundaries (locked
  by grep + AST test).
- No `observed_outcomes` import or write happens in either the
  service or the repository (locked by grep + AST test).

---

## 7. Truth-type boundary

This slice preserves the truth-type separation from RFC §15.3:

- `GovernanceTruth` is **read** (the service inspects the latest
  recommendation's `governance_truth_json["recommended_action"]`
  on the `AUTO_EXECUTE` path) but **never modified**.
- `HumanSignedDecision` is read; never modified.
- `EffectiveDecision` is now finally written: the
  `action_attempts` row carries the executed action plus its
  status, and the matching audit row records the decision source.
  M5.5 will close the loop with `ObservedOutcome`.
- `ObservedOutcome` is **not** written here. It is **never** an
  `OracleTruth` — promotion to L1 benchmark cases is forbidden by
  `PRODUCTIZATION_BOUNDARY.md` §2.4 / RFC §15.3 #3.
- `OracleTruth` lives only in `data/cases/` and is not read.
- `AuditLog` remains append-only.

---

## 8. Test coverage added in M5.4.1

| Test file | What it locks |
|---|---|
| `test_action_execution_service_m5.py` | Precondition-blocks paths: missing policy decision, REJECT, REQUEST_MORE_INFO, missing human decision — all raise `ConflictError(reason_code)` and write zero rows. Allowed paths: AUTO_EXECUTE writes exactly one `action_attempts` + one `audit_logs` row using the recommendation's `recommended_action`; HUMAN_REQUIRED + APPROVE / OVERRIDE writes exactly one of each using the human decision's `selected_action_type`. Failure paths within the simulator (e.g. EXPEDITE unavailable) still insert a FAILED `action_attempts` row + audit row. Missing action source raises `ConflictError("ACTION_TYPE_REQUIRED")` and writes nothing. Result invariants: `ExecuteActionResult` is frozen. Zero `observed_outcomes` rows are ever written. Audit row carries the full after_json (incident_id, action_attempt_id, action_type, status, reason_code, simulator_version, policy_decision_id, plus human_decision_id when applicable). Repository surface: only `add` / `get_by_id` / `list_for_incident` exist (AST scan). Service / repository module imports: no L1 / Path B/C / LLM SDK; no `commit(` / `rollback(`; no `observed_outcomes` / `ObservedOutcome` reference. Route surface: `/ops` is unchanged; `/execute-action` and `/record-outcome` route fragments are still absent; no PUT/PATCH/DELETE under `/ops`. B5 GET-only scan still passes. |

---

## 9. Follow-ups for M5.4.2 and M5.5

The future M5.4.2 slice will:

- Add `POST /ops/incidents/{incident_id}/execute-action` to
  `backend_ops/app/api/incidents.py`.
- Resolve the demo user via `api/dependencies.resolve_demo_user`
  and call `execute_action_for_incident(...)` with
  `actor_type="USER"` / `actor_id=user.id`.
- Translate `ExecuteActionResult` into a response shape using new
  Pydantic read schemas in `backend_ops/app/schemas/action_outcomes.py`.
- Update `EXPECTED_ROUTE_SURFACE` and friends in the M2 invariant
  test to admit the new route.
- Optionally append a status transition (see §5).

The future M5.5 slice will:

- Add `POST /ops/incidents/{incident_id}/record-outcome`.
- Persist a row in `observed_outcomes` keyed by
  `action_attempts.id`.
- Lock the closed `outcome_status` vocabulary at the M5.5 endpoint
  layer (deferred from M5.1a).

None of those concerns are part of this slice.

---

*End of M5.4.1 Execute Action Service Contract. The next slice
(M5.4.2) introduces the
`POST /ops/incidents/{incident_id}/execute-action` HTTP endpoint
that wraps the service implemented here.*
