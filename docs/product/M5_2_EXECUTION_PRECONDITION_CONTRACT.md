# M5.2 Execution Precondition Contract — Pure Service

**Slice:** M5.2 — Execution preconditions contract + pure service.
**Status:** Pure service / contract only. **No HTTP route, no DB
migration, no `action_attempts` write, no `observed_outcomes` write,
no audit row, no incident-status mutation, no commit / rollback, and
no LLM call are introduced in this slice.**
**Date:** 2026-05-04.
**Source of truth:** RFC §6.3 (`EffectiveDecision`), §6.4
(`HumanSignedDecision`), §11 (API surface), §13 (runtime mode);
[PRODUCTIZATION_BOUNDARY.md](PRODUCTIZATION_BOUNDARY.md) §2.7
(supervised-execution invariant) and §4 (B5 read-only,
`/ops` POST-only);
[PRODUCT_ACCEPTANCE_MATRIX.md](PRODUCT_ACCEPTANCE_MATRIX.md);
[PRODUCTIZATION_ROADMAP_v1_1.md](PRODUCTIZATION_ROADMAP_v1_1.md);
[M3_TRUTH_RECOMMENDATION_CONTRACT.md](M3_TRUTH_RECOMMENDATION_CONTRACT.md)
§4 (truth-type semantics; `EffectiveDecision` execution side is
M5);
[M5_1_ACTION_OUTCOME_FIELD_MAPPING.md](M5_1_ACTION_OUTCOME_FIELD_MAPPING.md)
(M5.1a tables this contract will eventually feed).

---

## 1. Scope

What this slice adds:

- `backend_ops/app/services/execution_preconditions.py` — a pure
  deterministic service exposing
  `evaluate_execution_preconditions(...)` and a frozen
  `ExecutionPreconditionResult` dataclass.
- A closed reason-code vocabulary
  (`EXECUTION_PRECONDITION_REASON_CODES`).
- A closed decision-source vocabulary
  (`EXECUTION_PRECONDITION_DECISION_SOURCES`).
- `backend_ops/tests/test_execution_preconditions_m5.py` — focused
  pure-Python tests; no DB session, no FastAPI client.
- This document.

**This slice adds a pure service only.** Explicit non-scope:

- **No HTTP route.** No `POST /ops/incidents/{id}/execute-action`,
  no `POST /ops/incidents/{id}/record-outcome`, no GET helper,
  no preview / dry-run endpoint.
- **No action execution.** The service does not call any execution
  worker, simulator, or external system.
- **No `action_attempts` row** is created, updated, or deleted.
- **No `observed_outcomes` row** is created, updated, or deleted.
- **No audit row** is written. The audit append for "action
  attempted" is a later M5 execute-action endpoint slice's responsibility, not M5.2's.
- **No incident status change.** `WAITING_HUMAN ↔ ACTION_SUBMITTED`
  transitions remain owned by M2.6 / M5.3.
- **No DB migration.** Alembic head remains `0010_action_outcomes`.
- **No new model, no new schema, no new repository.** The service
  consumes already-loaded ORM rows (`PolicyDecision`,
  `HumanDecision`); persistence shape was finalised in M2 / M3.
- **No real LLM provider, no API key, no SDK import.**
- **No L1 research-core read or import** — `data/cases/`,
  `evaluation.py`, `src/evaluation.py`, `action_code_mapper.py`,
  `src/action_code_mapper.py` are not touched.
- **No Path B / Path C runtime import** into `backend_ops/app/`.
- **No `frontend_ops/`, `frontend/`, `backend/` change.** B5 stays
  GET-only; the Operator Console is unaffected (later slices will
  surface the precondition outcome).

---

## 2. Why a pure service, not an endpoint

The execution-precondition decision must be:

1. **Deterministic.** Same inputs → same `ExecutionPreconditionResult`,
   every time, in any thread, on any host.
2. **Side-effect free.** It must be safe to evaluate the
   preconditions multiple times — for a UI banner, for a dry-run,
   inside the later M5 execute-action endpoint slice immediately before the actual write —
   without producing duplicate audit rows or duplicate
   `action_attempts`.
3. **Locally testable.** No FastAPI app, no DB fixture, no seed
   data; just construct rows in memory and call the function.
4. **Reusable.** Both the later M5 execute-action endpoint slice and
   the M5.6+ Operator UI banner ("Execution blocked: human
   approval required") will call the same function, so the rule
   "HUMAN_REQUIRED needs APPROVE/OVERRIDE" lives in exactly one
   place.

A pure service satisfies all four; an endpoint would conflate the
rule with the persistence side effect.

---

## 3. Inputs and outputs

### Inputs

```
evaluate_execution_preconditions(
    *,
    policy_decision: PolicyDecision | None,
    human_decisions: Iterable[HumanDecision],
) -> ExecutionPreconditionResult
```

- `policy_decision` — the latest `policy_decisions` row for the
  incident, or `None` if none exists yet. The caller is
  responsible for selecting "the latest" (M3 / M3.6b) before
  calling this function; the precondition contract intentionally
  does not re-derive it.
- `human_decisions` — the incident's `human_decisions` rows. Order
  is irrelevant; the function picks the canonical latest itself.
  May be empty.

### Output

`ExecutionPreconditionResult` (frozen dataclass) with:

| Field | Type | Meaning |
|---|---|---|
| `allowed` | `bool` | Whether action execution is currently permitted. |
| `reason_code` | `str` | Closed vocabulary, see §5. |
| `policy_route` | `str \| None` | The `policy_decisions.route` value that drove the verdict, or `None` if no policy decision was supplied. |
| `policy_decision_id` | `str \| None` | The id of the inspected policy decision, or `None`. |
| `human_decision_id` | `str \| None` | The id of the latest human decision when one was inspected, else `None`. |
| `human_decision_type` | `str \| None` | The latest human decision's `decision_type` when inspected, else `None`. |
| `decision_source` | `str` | Closed vocabulary: `POLICY_ROUTE`, `HUMAN_DECISION`, or `NONE`. |

The result deliberately omits any `reason_text`, `explanation`,
`chain_of_thought`, or "AI rationale" field. The precondition
contract is closed and deterministic — natural-language reasoning
is **not** the source of truth and must not be encoded here.
Operator-facing UI may map `reason_code` to a short message at
render time.

---

## 4. Decision rules

```
       ┌──────────────────────────────────────────────────┐
       │  policy_decision is None                         │
       │      → BLOCK (POLICY_DECISION_REQUIRED)          │
       │                                                  │
       │  policy_decision.route == AUTO_EXECUTE           │
       │      → ALLOW (POLICY_AUTO_EXECUTE_ALLOWED)       │
       │                                                  │
       │  policy_decision.route == HUMAN_REQUIRED         │
       │      latest = max(human_decisions, by signed_at, │
       │                   tie-break id desc)             │
       │      latest is None                              │
       │          → BLOCK (HUMAN_DECISION_REQUIRED)       │
       │      latest.decision_type == APPROVE             │
       │          → ALLOW (HUMAN_APPROVED_ALLOWED)        │
       │      latest.decision_type == OVERRIDE            │
       │          → ALLOW (HUMAN_OVERRIDE_ALLOWED)        │
       │      latest.decision_type == REJECT              │
       │          → BLOCK (HUMAN_REJECTED_BLOCKED)        │
       │      latest.decision_type == REQUEST_MORE_INFO   │
       │          → BLOCK (HUMAN_MORE_INFO_BLOCKED)       │
       │      otherwise (defensive)                       │
       │          → BLOCK (UNSUPPORTED_HUMAN_DECISION_…)  │
       │                                                  │
       │  any other policy_decision.route (defensive)     │
       │      → BLOCK (UNSUPPORTED_POLICY_ROUTE_BLOCKED)  │
       └──────────────────────────────────────────────────┘
```

**"Latest human decision wins"** — if multiple human decisions exist
for the same incident, the contract picks `max(rows,
key=(signed_at, id))`. Concrete examples:

- An older `APPROVE` followed by a newer `REQUEST_MORE_INFO` blocks
  execution (latest is `REQUEST_MORE_INFO`).
- An older `REJECT` followed by a newer `OVERRIDE` allows execution
  (latest is `OVERRIDE`).
- When two decisions share an identical `signed_at`, the one with
  the lexicographically-greater `id` wins. M2.7 generates ids as
  monotonically-increasing strings, so the larger id is the
  later-inserted row at the same instant. The tie-break is purely
  deterministic; no random component.

---

## 5. Closed reason-code vocabulary

| Reason code | Allowed? | When |
|---|---|---|
| `POLICY_DECISION_REQUIRED` | block | `policy_decision is None`. |
| `POLICY_AUTO_EXECUTE_ALLOWED` | allow | Policy route is `AUTO_EXECUTE`. |
| `HUMAN_DECISION_REQUIRED` | block | Policy route is `HUMAN_REQUIRED` and no human decision exists. |
| `HUMAN_APPROVED_ALLOWED` | allow | Policy route is `HUMAN_REQUIRED` and the latest human decision is `APPROVE`. |
| `HUMAN_OVERRIDE_ALLOWED` | allow | Policy route is `HUMAN_REQUIRED` and the latest human decision is `OVERRIDE`. |
| `HUMAN_REJECTED_BLOCKED` | block | Policy route is `HUMAN_REQUIRED` and the latest human decision is `REJECT`. |
| `HUMAN_MORE_INFO_BLOCKED` | block | Policy route is `HUMAN_REQUIRED` and the latest human decision is `REQUEST_MORE_INFO`. |
| `UNSUPPORTED_POLICY_ROUTE_BLOCKED` | block | Defensive: policy route is something other than `AUTO_EXECUTE` / `HUMAN_REQUIRED`. The DB CHECK on `policy_decisions.route` already closes the vocabulary, so this branch is unreachable from a properly-configured DB; it exists so a future widening cannot silently fall through to "allow". |
| `UNSUPPORTED_HUMAN_DECISION_BLOCKED` | block | Defensive: human decision type is something outside the M2.7 four-value vocabulary. Same posture as above. |

The vocabulary is exported as `EXECUTION_PRECONDITION_REASON_CODES`.
A test in `test_execution_preconditions_m5.py` asserts every
returned `reason_code` belongs to that tuple.

---

## 6. What this contract does NOT decide

- **Whether the chosen action is feasible.** "Feasibility" lives in
  the M3.4 stockout kernel and feeds `policy_decisions.route` /
  `reason_code`; the precondition contract trusts the route and
  does not re-derive feasibility.
- **Whether the action is the *correct* one.** That belongs to the
  recommendation kernel + the human reviewer; the precondition
  contract only asks "is execution currently authorised?".
- **What action_type to use.** The action_type comes from
  `human_decisions.selected_action_type` (when human-routed) or
  `recommendations.governance_truth_json.recommended_action` (when
  auto-routed). The precondition contract neither chooses nor
  validates `action_type`.
- **Idempotency for replay.** "Has this incident already had a
  successful action attempt?" is a later M5 execute-action endpoint slice's concern (it owns the
  `action_attempts` write).
- **Outcome recording.** M5.5 owns `record-outcome`; this contract
  has nothing to say about post-execution state.

---

## 7. Truth-type boundary

This slice preserves the truth-type separation from
`M3_TRUTH_RECOMMENDATION_CONTRACT.md` §4:

- `GovernanceTruth` (recommendation kernel output) is consulted
  *transitively* via `policy_decisions.route`; the precondition
  contract does not mutate it.
- `HumanSignedDecision` (one M2.7 row) is read but never written.
- `EffectiveDecision` is assembled by the later M5 execute-action endpoint slice that
  consumes this contract, not by this contract itself.
- `ObservedOutcome` is unrelated to preconditions and is not
  touched.
- `AuditLog` remains append-only; this contract writes nothing.
- `OracleTruth` lives only in `data/cases/` and is not read.

---

## 8. Test coverage added in M5.2

| Test file | What it locks |
|---|---|
| `test_execution_preconditions_m5.py` | The full decision matrix from §4: `None` policy → block; `AUTO_EXECUTE` → allow; `HUMAN_REQUIRED` × {none, APPROVE, OVERRIDE, REJECT, REQUEST_MORE_INFO} → expected verdict + reason code; "latest wins" with mixed-timestamp histories; deterministic tie-break when `signed_at` matches; defensive fallthrough for unsupported route / decision_type values; every returned `reason_code` is in `EXECUTION_PRECONDITION_REASON_CODES`; the result is frozen (mutation raises). Also: the service module imports nothing from `data/cases`, `evaluation`, `action_code_mapper`, `src.event_loop_c`, `src.session`, or any LLM SDK; no commit / rollback call inside the module; the FastAPI route surface is unchanged after import; `/execute-action` and `/record-outcome` route fragments are absent. |

---

## 9. Follow-ups for later M5 execute-action endpoint slice

The later M5 execute-action endpoint slice consumes this contract roughly like:

```python
# inside POST /ops/incidents/{id}/execute-action (later M5 endpoint slice, not M5.2):
preconditions = evaluate_execution_preconditions(
    policy_decision=latest_policy_decision_for(incident_id),
    human_decisions=human_decisions_for(incident_id),
)
if not preconditions.allowed:
    raise ConflictError(preconditions.reason_code)  # → 409
# … then write action_attempts row, audit row, etc.
```

That endpoint also owns:

- the `action_attempts` row insert (one per attempt, append-only);
- the matching `audit_logs` row ("incident.action.attempted");
- transactional commit boundaries;
- response shape; and
- (later) the lifecycle status transition for the incident.

None of those are this slice's concern.

---

*End of M5.2 Execution Precondition Contract. The next slice (M5.3)
introduces the `POST /ops/incidents/{incident_id}/execute-action`
endpoint that consumes this contract.*
