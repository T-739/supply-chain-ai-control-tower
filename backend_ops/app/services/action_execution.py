"""M5.4.1 action-execution service — route-free.

Composes M5.2 preconditions and the M5.3 stockout simulator into a
single transactional write that produces:

- one `action_attempts` row, and
- one `audit_logs` row with
  `event_name = "action.execution.attempted"`.

This is a service-layer slice. The matching HTTP endpoint
(`POST /ops/incidents/{incident_id}/execute-action`) is M5.4.2 and
deliberately does NOT exist yet.

Per `PRODUCTIZATION_BOUNDARY.md` §2.7 / §2.8 every product write
also appends an audit row in the same transaction; the execute
service honors that here.

This module deliberately does NOT:

- commit / rollback (the request-time DB dependency owns transaction
  boundaries; the future M5.4.2 route will be the caller);
- mutate `incident.status` — keeping the lifecycle transition out
  of M5.4.1 keeps the slice's audit footprint at exactly one row
  (`action.execution.attempted`). M2.6's `transition_incident_status`
  itself appends an `incident.status.transitioned` row, so wiring
  it in here would produce two audit rows per call. Whether
  `WAITING_HUMAN → ACTION_SUBMITTED` should fire alongside this
  service is an M5.4.2 / M5.6 product decision, not an M5.4.1 one;
- write any `observed_outcomes` row (M5.5);
- write any evidence-export bundle (M7);
- modify any prior `recommendations`, `policy_decisions`, or
  `human_decisions` row;
- call an LLM, read prompt files, or read the L1 research core;
- access wall-clock time except via the same `_utc_now` helper used
  by `services/incidents.py` for `completed_at`. The kernels and
  simulator remain pure.

The service raises `ConflictError` (-> 409 in the future M5.4.2
route handler) when:

- preconditions block (carries the precondition reason code);
- the action source cannot be determined (`ACTION_TYPE_REQUIRED`);
- the actor combination is invalid.

It does NOT raise on a deterministic simulator FAILED — instead it
inserts an `action_attempts` row with `status='FAILED'` plus the
matching audit row, so the failure is recoverable evidence.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from sqlalchemy.orm import Session

from backend_ops.app.core.exceptions import ConflictError
from backend_ops.app.core.ids import generate_audit_log_id, generate_id
from backend_ops.app.models.action_outcomes import ActionAttempt
from backend_ops.app.models.operations import AuditLog, Event, HumanDecision
from backend_ops.app.models.recommendations import (
    PolicyDecision,
    Recommendation,
)
from backend_ops.app.repositories import action_attempts as action_attempts_repo
from backend_ops.app.repositories import events as events_repo
from backend_ops.app.repositories import (
    human_decisions as human_decisions_repo,
)
from backend_ops.app.repositories import (
    policy_decisions as policy_decisions_repo,
)
from backend_ops.app.repositories import recommendations as recommendations_repo
from backend_ops.app.services import audit as audit_service
from backend_ops.app.services import incidents as incidents_service
from backend_ops.app.services.execution_preconditions import (
    DECISION_SOURCE_HUMAN_DECISION,
    DECISION_SOURCE_POLICY_ROUTE,
    ExecutionPreconditionResult,
    evaluate_execution_preconditions,
)
from backend_ops.app.services.stockout_action_simulator import (
    INCIDENT_TYPE_STOCKOUT,
    StockoutSimulationResult,
    simulate_stockout_action,
)

# --- Audit + reason-code vocabulary ---------------------------------------

# String literal so the closed-vocabulary scan in
# `test_product_invariants_m2.py::test_invariant_7_audit_event_vocabulary_is_closed`
# (which only matches `^(?:incident|recommendation)\.…$`) does not
# flag this M5 event name. Out-of-scope for that scan by design.
ACTION_EXECUTION_ATTEMPTED_AUDIT_NAME: str = "action.execution.attempted"

REASON_ACTION_TYPE_REQUIRED: str = "ACTION_TYPE_REQUIRED"

ACTION_ATTEMPT_ID_PREFIX: str = "act"

# Mirrors the audit service / recommendation service closed actor set
# so the execute service rejects bad actor types up-front instead of
# waiting for the audit service's `ValueError`.
_ALLOWED_ACTOR_TYPES = ("SYSTEM", "USER", "CONNECTOR")


# --- Result -------------------------------------------------------------


@dataclass(frozen=True)
class ExecuteActionResult:
    """Bundle returned by `execute_action_for_incident`.

    Carries the two ORM rows the call wrote, plus the precondition
    and simulation results that drove the verdict. The future
    M5.4.2 route will translate this into a response shape; M5.4.1
    is route-free.
    """

    action_attempt: ActionAttempt
    audit_log: AuditLog
    precondition_result: ExecutionPreconditionResult
    simulation_result: StockoutSimulationResult


# --- Helpers ------------------------------------------------------------


def _validate_actor(actor_type: str, actor_id: str | None) -> None:
    if actor_type not in _ALLOWED_ACTOR_TYPES:
        raise ConflictError(
            f"actor_type must be one of {_ALLOWED_ACTOR_TYPES!r}; "
            f"got {actor_type!r}"
        )
    if actor_type == "USER" and not actor_id:
        raise ConflictError(
            "actor_type='USER' requires a non-empty actor_id"
        )


def _utc_now() -> datetime:
    """Tiny UTC-now seam, mirroring `services/incidents._utc_now`.

    Path P (operational) code may read wall-clock time, but routing
    it through one helper keeps tests deterministic via monkeypatch.
    Path C / research code must NOT use this helper.
    """
    return datetime.now(timezone.utc)


def _latest_event(events: Sequence[Event]) -> Event | None:
    """Pick the latest event by `received_at ASC, id ASC`.

    Mirrors `services/recommendations._latest_event`. The events
    repository already returns rows in the right order, but this
    re-sorts defensively so callers passing a different sequence
    still get a deterministic latest pick.
    """
    if not events:
        return None
    sortable = [e for e in events if e.received_at is not None]
    unsorted = [e for e in events if e.received_at is None]
    sortable.sort(key=lambda e: (e.received_at, e.id))
    if sortable:
        return sortable[-1]
    if unsorted:
        unsorted.sort(key=lambda e: e.id)
        return unsorted[-1]
    return None


def _latest_event_payload(events: Sequence[Event]) -> dict[str, Any]:
    latest = _latest_event(events)
    if latest is not None and isinstance(latest.payload_json, dict):
        return dict(latest.payload_json)
    return {}


def _resolve_latest_recommendation_and_policy(
    session: Session, incident_id: str
) -> tuple[Recommendation | None, PolicyDecision | None]:
    """Return the latest (recommendation, policy_decision) pair.

    Per M3.6a the run service inserts both rows atomically with a
    1:1 unique constraint (`uq_policy_decisions_recommendation_id`),
    so chasing the policy decision through its FK to the latest
    recommendation gives a paired-by-construction result. If the
    latest recommendation has no policy decision yet (only possible
    if the M3.6a run was interrupted mid-flush, which the FastAPI
    dependency does not allow), the pair returns
    `(recommendation, None)` and the precondition contract handles
    the missing policy as `POLICY_DECISION_REQUIRED`.
    """
    latest_rec = recommendations_repo.get_latest_for_incident(
        session, incident_id
    )
    if latest_rec is None:
        return None, None
    latest_pol = policy_decisions_repo.get_by_recommendation_id(
        session, latest_rec.id
    )
    return latest_rec, latest_pol


def _resolve_action_type(
    *,
    precondition: ExecutionPreconditionResult,
    human_decisions: Sequence[HumanDecision],
    latest_recommendation: Recommendation | None,
) -> str:
    """Pick the action type that should be simulated and persisted.

    Rules:

    - `decision_source == HUMAN_DECISION`: use the
      `selected_action_type` of the *same* `human_decisions` row the
      precondition contract picked (matched by id). The DB
      CHECK on `human_decisions.selected_action_type` already closes
      the vocabulary, but the row may still carry NULL — `APPROVE`
      and `REQUEST_MORE_INFO` are allowed to omit the action.
      A missing action raises `ConflictError("ACTION_TYPE_REQUIRED")`.
    - `decision_source == POLICY_ROUTE` (i.e. `AUTO_EXECUTE`): use
      `recommendations.governance_truth_json.recommended_action`.
      Missing or empty → `ACTION_TYPE_REQUIRED`.
    - Anything else here means the precondition contract widened
      its decision-source vocabulary without updating this resolver.
      That's a programming error — `ConflictError`.
    """
    if precondition.decision_source == DECISION_SOURCE_HUMAN_DECISION:
        target_id = precondition.human_decision_id
        for d in human_decisions:
            if d.id == target_id:
                if not d.selected_action_type:
                    raise ConflictError(REASON_ACTION_TYPE_REQUIRED)
                return d.selected_action_type
        raise ConflictError(REASON_ACTION_TYPE_REQUIRED)

    if precondition.decision_source == DECISION_SOURCE_POLICY_ROUTE:
        if latest_recommendation is None:
            raise ConflictError(REASON_ACTION_TYPE_REQUIRED)
        truth = latest_recommendation.governance_truth_json or {}
        recommended = truth.get("recommended_action")
        if not isinstance(recommended, str) or not recommended:
            raise ConflictError(REASON_ACTION_TYPE_REQUIRED)
        return recommended

    raise ConflictError(REASON_ACTION_TYPE_REQUIRED)


# --- Public API ---------------------------------------------------------


def execute_action_for_incident(
    session: Session,
    incident_id: str,
    *,
    actor_type: str = "SYSTEM",
    actor_id: str | None = None,
    action_attempt_id: str | None = None,
    audit_log_id: str | None = None,
    completed_at: datetime | None = None,
) -> ExecuteActionResult:
    """Execute a stockout action attempt for one incident.

    Writes one `action_attempts` row and one `audit_logs` row
    (`event_name="action.execution.attempted"`) in the current
    session. Does NOT commit or roll back — the future M5.4.2
    route handler (or a test fixture) owns transaction boundaries.

    Behaviour:

    - Loads the incident, latest event, latest recommendation /
      policy_decision pair, and human-decision history.
    - Calls `evaluate_execution_preconditions(...)`. If it blocks,
      raises `ConflictError(precondition.reason_code)` and writes
      nothing.
    - Resolves the action type from the precondition's decision
      source (human-decision vs policy-route). Missing action type
      raises `ConflictError("ACTION_TYPE_REQUIRED")` and writes
      nothing.
    - Calls `simulate_stockout_action(...)`. The simulator may
      return EXECUTED or FAILED; both produce an `action_attempts`
      row plus an audit row. A FAILED simulation is recoverable
      operational evidence, not a transactional rollback.
    - Inserts exactly one `action_attempts` row.
    - Appends exactly one `audit_logs` row.
    - Does NOT mutate `incident.status` (see module docstring).
    - Does NOT write any `observed_outcomes` row (M5.5).

    Raises:
    - `NotFoundError` if the incident does not exist (-> 404).
    - `ConflictError` for preconditions block, missing action type,
      or invalid actor (-> 409).
    """
    _validate_actor(actor_type, actor_id)

    incident = incidents_service.get_incident_or_raise(session, incident_id)

    # Load every input the precondition + simulator need, in one
    # place so the test layer can audit exactly what was read.
    events = list(events_repo.list_for_incident(session, incident_id))
    human_decisions = list(
        human_decisions_repo.list_for_incident(session, incident_id)
    )
    latest_rec, latest_pol = _resolve_latest_recommendation_and_policy(
        session, incident_id
    )

    precondition = evaluate_execution_preconditions(
        policy_decision=latest_pol,
        human_decisions=human_decisions,
    )
    if not precondition.allowed:
        raise ConflictError(precondition.reason_code)

    action_type = _resolve_action_type(
        precondition=precondition,
        human_decisions=human_decisions,
        latest_recommendation=latest_rec,
    )

    # Stockout-only in M5.3. Non-stockout incidents fall through to
    # the simulator which returns FAILED + UNSUPPORTED_INCIDENT_TYPE;
    # the service still records the FAILED attempt as evidence.
    simulation = simulate_stockout_action(
        incident_id=incident.id,
        incident_type=incident.incident_type,
        action_type=action_type,
        latest_event_payload=_latest_event_payload(events),
    )

    new_attempt_id = action_attempt_id or generate_id(
        ACTION_ATTEMPT_ID_PREFIX
    )
    new_audit_log_id = audit_log_id or generate_audit_log_id()
    completion_ts = completed_at or _utc_now()

    attempt = ActionAttempt(
        id=new_attempt_id,
        incident_id=incident.id,
        action_type=simulation.action_type,
        status=simulation.status,
        request_payload_json=dict(simulation.request_payload_json),
        response_payload_json=(
            dict(simulation.response_payload_json)
            if simulation.response_payload_json is not None
            else None
        ),
        completed_at=completion_ts,
    )
    action_attempts_repo.add(session, attempt)

    audit_after_json: dict[str, Any] = {
        "incident_id": incident.id,
        "action_attempt_id": new_attempt_id,
        "action_type": simulation.action_type,
        "status": simulation.status,
        "reason_code": simulation.reason_code,
        "simulator_version": simulation.simulator_version,
        "policy_decision_id": precondition.policy_decision_id,
    }
    if precondition.human_decision_id is not None:
        audit_after_json["human_decision_id"] = (
            precondition.human_decision_id
        )

    audit_log = audit_service.append_audit_log(
        session,
        audit_log_id=new_audit_log_id,
        incident_id=incident.id,
        actor_type=actor_type,
        actor_id=actor_id,
        event_name=ACTION_EXECUTION_ATTEMPTED_AUDIT_NAME,
        before_json=None,
        after_json=audit_after_json,
    )

    session.flush()
    return ExecuteActionResult(
        action_attempt=attempt,
        audit_log=audit_log,
        precondition_result=precondition,
        simulation_result=simulation,
    )
