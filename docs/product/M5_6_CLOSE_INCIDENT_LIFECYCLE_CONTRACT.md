# M5.6 Close-Incident Lifecycle Guard Contract

**Slice:** M5.6 — Close-incident lifecycle guard + full backend
chain test.
**Status:** Service-layer guard only. **No HTTP route, no DB
migration, no `action_attempts` mutation, no `observed_outcomes`
mutation, no evidence export, no real LLM call were introduced
in this slice.**
**Date:** 2026-05-04.
**Source of truth:** RFC §6.3 / §6.5 (truth-type semantics);
[PRODUCTIZATION_BOUNDARY.md](PRODUCTIZATION_BOUNDARY.md) §2.7
(supervised execution), §2.8 (audit append-only), §4 (B5
read-only, `/ops` POST-only);
[PRODUCT_ACCEPTANCE_MATRIX.md](PRODUCT_ACCEPTANCE_MATRIX.md);
[PRODUCTIZATION_ROADMAP_v1_1.md](PRODUCTIZATION_ROADMAP_v1_1.md);
[M5_BACKEND_CLOSEOUT_AUDIT.md](M5_BACKEND_CLOSEOUT_AUDIT.md);
[M5_4_EXECUTE_ACTION_ROUTE_CONTRACT.md](M5_4_EXECUTE_ACTION_ROUTE_CONTRACT.md);
[M5_5_OUTCOME_RECORDING_ROUTE_CONTRACT.md](M5_5_OUTCOME_RECORDING_ROUTE_CONTRACT.md).

---

## 1. Scope

What this slice adds:

- A pure read-only **lifecycle guard helper**
  `_assert_close_incident_evidence(...)` inside
  `backend_ops/app/services/incidents.py`.
- A guard call inside the existing
  `transition_incident_status(...)` service so any transition
  whose `target_status == "RESOLVED"` first verifies operational
  evidence exists.
- Two closed reason-code constants on the service module:
  - `CLOSE_INCIDENT_REQUIRES_ACTION_ATTEMPT`
  - `CLOSE_INCIDENT_REQUIRES_OBSERVED_OUTCOME`
- `backend_ops/tests/test_close_incident_lifecycle_m5.py` —
  focused service-level tests covering both directly-called
  service paths and the full M5 supervised chain.
- A small monkeypatch update in
  `test_status_transition_all_legal_edges`
  (`backend_ops/tests/test_incidents_api.py`) so the existing
  M2.6 graph-mechanics test seeds sentinel evidence rows when
  the parametrised target is `RESOLVED`. The graph-mechanics
  test continues to pass; the lifecycle invariant is verified
  by the dedicated M5.6 test file.
- This document.

**No new HTTP route was added.** The existing
`POST /ops/incidents/{incident_id}/status-transition` is reused.
Explicit non-scope:

- **No new HTTP route, no new audit event name.** The successful
  RESOLVED transition still writes
  `event_name="incident.status.transitioned"` exactly once.
- **No DB migration.** Alembic head remains
  `0010_action_outcomes`.
- **No `action_attempts` mutation.** The guard only reads.
- **No `observed_outcomes` mutation.** The guard only reads.
- **No `recommendations` / `policy_decisions` /
  `human_decisions` mutation.**
- **No evidence-export route, no bundle write.** M7 territory.
- **No new model, no new schema.**
- **No real LLM provider, no API key, no SDK import.**
- **No L1 research-core read or write** —
  `data/cases/`, `evaluation.py`, `src/evaluation.py`,
  `action_code_mapper.py`, `src/action_code_mapper.py` are not
  touched. `ObservedOutcome` is operational evidence and never
  becomes `OracleTruth` (RFC §15.3 #3).
- **No Path B / Path C runtime import** into
  `backend_ops/app/`.
- **No `frontend_ops/`, `frontend/`, `backend/` change.** B5
  GET-only invariant is preserved.

---

## 2. Status vocabulary — already sufficient

The existing M2.6 incident-status vocabulary covers the M5.6
need without modification:

```
INCIDENT_STATUSES = ("OPEN", "WAITING_HUMAN", "ACTION_SUBMITTED",
                     "RESOLVED", "CLOSED")
```

The existing M2.6 transition graph
(`services.incidents.ALLOWED_INCIDENT_TRANSITIONS`) is also
unchanged:

| From | Allowed targets |
|---|---|
| `OPEN` | `WAITING_HUMAN`, `RESOLVED` |
| `WAITING_HUMAN` | `ACTION_SUBMITTED`, `RESOLVED` |
| `ACTION_SUBMITTED` | `RESOLVED` |
| `RESOLVED` | `CLOSED` |
| `CLOSED` | (terminal) |

**`RESOLVED` is the operational close.** It is the status into
which the supervised chain ends. `CLOSED` is the *archival*
follow-up: the incident has already passed the lifecycle gate
at `RESOLVED`, and `CLOSED` is bookkeeping over append-only
evidence rows. M5.6 therefore guards the `RESOLVED` transition
and leaves the `RESOLVED → CLOSED` step untouched.

No new status was introduced. No edge was added or removed in
the graph.

---

## 3. The guard

Inside `transition_incident_status(...)`:

```python
incident = get_incident_or_raise(session, incident_id)

previous_status = incident.status
_validate_transition(previous_status, target_status)  # M2.6 graph

if target_status == CLOSE_INCIDENT_TERMINAL_STATUS:    # "RESOLVED"
    _assert_close_incident_evidence(session, incident_id)

# … existing in-place status mutation + audit append unchanged.
```

```python
def _assert_close_incident_evidence(session, incident_id):
    attempts = action_attempts_repo.list_for_incident(session, incident_id)
    if not attempts:
        raise ConflictError("CLOSE_INCIDENT_REQUIRES_ACTION_ATTEMPT")
    outcomes = observed_outcomes_repo.list_for_incident(session, incident_id)
    if not outcomes:
        raise ConflictError("CLOSE_INCIDENT_REQUIRES_OBSERVED_OUTCOME")
```

Properties:

- **Pure read.** No `add` / `flush` / `commit` / `rollback`. The
  guard does not touch `action_attempts` or `observed_outcomes`
  rows; it only checks that at least one row of each exists
  for the incident.
- **Closed reason codes.** The two constants are exported so
  callers / tests can match against them without string
  fragility.
- **Order is deterministic.** The action-attempt check fires
  first; the outcome check fires only when an attempt exists,
  matching the natural M5 chain order.
- **No circular imports.**
  `services.incidents` imports from
  `repositories.action_attempts` and
  `repositories.observed_outcomes`; neither of those imports
  any service. No cycle.

The `RESOLVED → CLOSED` transition is **not** re-guarded:
operational evidence is append-only, so by the time an incident
sits in `RESOLVED`, the rows already exist (and remain).

Other transitions
(`OPEN → WAITING_HUMAN`, `WAITING_HUMAN → ACTION_SUBMITTED`)
are unchanged.

---

## 4. Why the guard fires on RESOLVED, not CLOSED

The product intent is "an incident is closable only after the
supervised chain has produced operational evidence." The
operational close is `RESOLVED` — that is when an incident
leaves the active workflow. Putting the guard there:

1. **Catches every entry into the closed state.** The four
   legal incoming edges to `RESOLVED` (`OPEN`, `WAITING_HUMAN`,
   `ACTION_SUBMITTED` → `RESOLVED`) all pass through the same
   service path; one guard covers all three.
2. **Avoids re-checking on archival.** `RESOLVED → CLOSED` is
   bookkeeping; re-checking would either double-cost the
   queries or duplicate the audit row count.
3. **Aligns with the audit timeline.** The
   `incident.status.transitioned` row recorded at `RESOLVED`
   is the operational "incident is done" signal that the
   audit reviewer reads first; pinning the evidence
   requirement to that step matches the timeline shape.

---

## 5. Audit chain after the full M5 backend flow

The full supervised chain produces this audit timeline (in
`audit_logs.created_at ASC, id ASC` order):

| # | Event | Producer | When |
|---|---|---|---|
| 1 | `incident.created` | M2.2 service | Incident is created. |
| 2 | `incident.event.appended` | M2.5 service | Each event appended (initial, follow-ups). |
| 3 | `recommendation.run` | M3.6a service | Operator runs recommendation. |
| 4 | `incident.human_decision.signed` | M2.7 service | Only on the `HUMAN_REQUIRED` path. |
| 5 | `action.execution.attempted` | M5.4.1 service | Operator executes the action. |
| 6 | `outcome.observed.recorded` | M5.5.1 service | Operator records the outcome. |
| 7 | `incident.status.transitioned` | M2.6 service | Operator transitions the incident to `RESOLVED` (the M5.6 guard fires here). |

`AUTO_EXECUTE` paths skip step 4 but still produce steps 1–3,
5–7. `RESOLVED → CLOSED` adds an additional step-7 audit row;
the guard does not re-fire on that edge.

No new audit event name was introduced in M5.6.

---

## 6. Errors

| HTTP status | Source | Cases |
|---|---|---|
| **401** | `resolve_demo_user` | Missing `X-Demo-User-Email`, unknown email, inactive user (unchanged). |
| **404** | `NotFoundError` handler | Unknown `incident_id` (unchanged). |
| **409** | `ConflictError` handler | M2.6 graph violations (`not allowed`, `same-status`) — unchanged. **NEW**: `target_status == "RESOLVED"` but no `action_attempts` row exists for the incident → `CLOSE_INCIDENT_REQUIRES_ACTION_ATTEMPT`. **NEW**: `target_status == "RESOLVED"` but no `observed_outcomes` row exists for the incident → `CLOSE_INCIDENT_REQUIRES_OBSERVED_OUTCOME`. |
| **422** | Pydantic | Invalid `target_status` value (unchanged). |
| **200** | success | Successful transition; one `incidents.status` mutation + one `audit_logs` row written (unchanged). |

The error JSON shape matches the existing app-level handler
(`{"detail": "<reason_code or message>"}`).

---

## 7. Truth-type boundary

The guard preserves the truth-type separation from RFC §15.3:

- `GovernanceTruth` is unchanged.
- `HumanSignedDecision` is unchanged.
- `EffectiveDecision` (the `action_attempts` row plus its
  audit row) is **read** by the guard — never mutated.
- `ObservedOutcome` (the `observed_outcomes` row plus its
  audit row) is **read** by the guard — never mutated.
- The incident-status transition itself is an **operational
  lifecycle projection**: it is a label for "the incident has
  passed through the supervised chain," not a research-truth
  signal. It does not write to `data/cases/`, modify
  `evaluation.py`, or modify `action_code_mapper.py`.
- `ObservedOutcome` remains operational evidence, **never**
  `OracleTruth`. The lifecycle guard is the last backend step
  before an incident is "done," and it adds no L1 promotion.
- `OracleTruth` lives only in `data/cases/` and is not read.
- `AuditLog` remains append-only.

---

## 8. Test coverage added in M5.6

| Test file | What it locks |
|---|---|
| `test_close_incident_lifecycle_m5.py` | (1) Cannot `RESOLVED` an incident with no action attempt — `CLOSE_INCIDENT_REQUIRES_ACTION_ATTEMPT`. (2) Cannot `RESOLVED` an incident with an attempt but no outcome — `CLOSE_INCIDENT_REQUIRES_OBSERVED_OUTCOME`. (3) Can `RESOLVED` once both exist; produces exactly one status-transition audit row. (4) Closing/resolving does not mutate any `action_attempts` row. (5) Closing/resolving does not mutate any `observed_outcomes` row. (6) Full HUMAN_REQUIRED supervised stockout chain: a real `transition_incident_status` call after seeded action_attempt + observed_outcome flips the incident to `RESOLVED` and yields the expected audit timeline ordering (`recommendation.run` → `incident.human_decision.signed` → `action.execution.attempted` → `outcome.observed.recorded` → `incident.status.transitioned`). (7) Full AUTO_EXECUTE chain: same as (6) but the `incident.human_decision.signed` row is absent. (8) Service module imports nothing from L1 / Path B/C / LLM SDKs (AST scan); no `commit(` / `rollback(` calls; no `OracleTruth` / `data/cases/` / `evaluation.py` / `action_code_mapper` reference in executable code. (9) Route surface unchanged (still 11 `/ops` routes); no PUT/PATCH/DELETE under `/ops`. (10) Reason-code vocabulary is closed and exported. |
| `test_incidents_api.py` (extended) | The parametrised `test_status_transition_all_legal_edges` now monkeypatches the M5 repos to return non-empty sentinel lists when the target is `RESOLVED`, so the existing graph-mechanics test stays green. The dedicated lifecycle invariant is locked by the M5.6 file above. No other M2.6 test (the same-status, illegal, missing-incident, invalid-target cases) needs updating: they either don't reach the guard or assert blocking before it. |

---

## 9. Known limitations

- **No HTTP-level direct test in M5.6** for the close
  transition. The lifecycle invariant is service-level, the
  M5.6 tests exercise the service directly with a fake
  session, and the existing M2.6 API tests already cover the
  HTTP surface for `status-transition` (incl. the seeded-
  evidence path). Adding a third API-level path would
  duplicate fixtures without adding coverage.
- **No automatic `RESOLVED` transition** is fired by
  M5.4.2 / M5.5.2 routes. The guard requires the operator to
  call the existing `status-transition` route after recording
  the outcome — matching the supervised-system intent. A
  future slice may compose a "execute + record + resolve"
  helper, but that is not M5.6's concern.
- **No new audit event name**, deliberately. The audit
  timeline reads cleanly without one — `incident.status.transitioned`
  carries the previous and target statuses, and the order
  with the action / outcome rows tells the full story.
- **DB-level uniqueness / append-only** for `action_attempts`
  and `observed_outcomes` is still service-layer only. The
  guard does not strengthen those invariants; that hardening
  remains a deferred follow-up (see
  [M5_BACKEND_CLOSEOUT_AUDIT.md](M5_BACKEND_CLOSEOUT_AUDIT.md)
  §9).
- **No `frontend_ops/` integration**: the Operator Console
  does not yet show the lifecycle gate failure mode. A
  future M5 frontend slice may render the two reason codes
  alongside an "incident not closable yet" banner.
- **`outcome_status` vocabulary** is still service-layer only
  (deferred from M5.1a / M5.5.1); the guard does not consult
  it.

---

## 10. Next slice recommendation

Two clean exits, matching the M5 closeout audit's options:

- **Option A — frontend_ops integration**: render the
  Action Panel / Outcome Panel / lifecycle banner so an
  operator can drive the full chain from the UI. The
  closed reason codes
  (`CLOSE_INCIDENT_REQUIRES_ACTION_ATTEMPT`,
  `CLOSE_INCIDENT_REQUIRES_OBSERVED_OUTCOME`) are
  already typed for direct surfacing in a "cannot close yet"
  banner.
- **Option B — backend hardening**: run the gated
  `OPS_RUN_LIVE_DB_TESTS=1` suite against real Postgres,
  decide whether to extend the M2.10 trigger pattern to
  `action_attempts` and `observed_outcomes`, and decide
  whether to lock the `outcome_status` vocabulary at the DB
  layer.

Both leave the supervised chain end-to-end testable.

---

*End of M5.6 Close-Incident Lifecycle Guard Contract. The M5
backend backbone is now lifecycle-complete: the supervised
chain runs, records evidence, and an operator can close the
incident only when that evidence exists.*
