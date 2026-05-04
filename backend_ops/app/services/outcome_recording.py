"""M5.5.1 outcome-recording service — route-free.

Records what was *observed* after an action attempt, by inserting:

- one `observed_outcomes` row, and
- one `audit_logs` row with
  `event_name = "outcome.observed.recorded"`.

This is a service-layer slice. The matching HTTP endpoint
(`POST /ops/incidents/{incident_id}/record-outcome`) is M5.5.2 and
deliberately does NOT exist yet.

Per `PRODUCTIZATION_BOUNDARY.md` §2.7 / §2.8 every product write
also appends an audit row in the same transaction; this service
honors that here.

This module deliberately does NOT:

- commit / rollback (the request-time DB dependency owns transaction
  boundaries; the future M5.5.2 route will be the caller);
- mutate `incident.status` — observation is pure evidence-recording;
- mutate the `action_attempts` row (status / payload / completed_at
  are owned by M5.4 and are immutable from the M5.5 surface);
- write any second `audit_logs` row (the contract is one outcome →
  one audit row);
- write any evidence-export bundle (M7);
- read the L1 research core (`data/cases/`, `evaluation.py`,
  `src/evaluation.py`, `action_code_mapper.py`,
  `src/action_code_mapper.py`) — `ObservedOutcome` is operational
  evidence, **not** `OracleTruth` (RFC §15.3 #3,
  `PRODUCTIZATION_BOUNDARY.md` §2.4 / §2.7);
- call an LLM, read prompt files, or import any Path B / Path C
  runtime.

The service raises:

- `NotFoundError` (-> 404) when the incident or the action_attempt
  does not exist;
- `ConflictError` (-> 409) on incident/attempt mismatch, on negative
  `cost_actual` / `delay_hours`, on empty `outcome_status`, on a
  non-terminal `action_attempts.status`, on a duplicate outcome
  for the same attempt, or on invalid actor combinations.

Duplicate-outcome policy (v0.1 — see
`docs/product/M5_5_OUTCOME_RECORDING_SERVICE_CONTRACT.md` §3):
**block at the service layer**. The first
`record_observed_outcome_for_action_attempt(...)` call for a given
`action_attempt_id` writes a row; a second call raises
`ConflictError("OUTCOME_ALREADY_RECORDED")` and writes nothing. A
DB-level UNIQUE constraint is intentionally **not** introduced in
M5.1 / M5.5.1 because M5.5 may later admit interim+final outcomes
(option A in the contract); deferring the constraint keeps that
option open without a migration.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from sqlalchemy.orm import Session

from backend_ops.app.core.exceptions import ConflictError, NotFoundError
from backend_ops.app.core.ids import generate_audit_log_id, generate_id
from backend_ops.app.models.action_outcomes import (
    ActionAttempt,
    ObservedOutcome,
)
from backend_ops.app.models.operations import AuditLog
from backend_ops.app.repositories import action_attempts as action_attempts_repo
from backend_ops.app.repositories import (
    observed_outcomes as observed_outcomes_repo,
)
from backend_ops.app.services import audit as audit_service
from backend_ops.app.services import incidents as incidents_service

# --- Audit + reason-code vocabulary ---------------------------------------

# String literal so the closed-vocabulary scan in
# `test_product_invariants_m2.py::test_invariant_7_audit_event_vocabulary_is_closed`
# (which only matches `^(?:incident|recommendation)\.…$`) does not
# flag this M5 event name. Out-of-scope for that scan by design.
OUTCOME_OBSERVED_RECORDED_AUDIT_NAME: str = "outcome.observed.recorded"

# Reason codes for the deterministic block paths.
REASON_OUTCOME_INCIDENT_MISMATCH: str = "OUTCOME_INCIDENT_MISMATCH"
REASON_OUTCOME_INVALID_COST: str = "OUTCOME_INVALID_COST"
REASON_OUTCOME_INVALID_DELAY: str = "OUTCOME_INVALID_DELAY"
REASON_OUTCOME_INVALID_STATUS: str = "OUTCOME_INVALID_STATUS"
REASON_OUTCOME_ATTEMPT_NOT_TERMINAL: str = "OUTCOME_ATTEMPT_NOT_TERMINAL"
REASON_OUTCOME_ALREADY_RECORDED: str = "OUTCOME_ALREADY_RECORDED"

OBSERVED_OUTCOME_ID_PREFIX: str = "out"

# Mirrors the audit service / recommendation service / execute-action
# service closed actor set so the outcome service rejects bad actor
# types up-front instead of waiting for the audit service's
# `ValueError`.
_ALLOWED_ACTOR_TYPES = ("SYSTEM", "USER", "CONNECTOR")

# Terminal `action_attempts.status` values for which an outcome may
# be recorded. PENDING / CANCELLED attempts have not produced an
# observation yet (PENDING is owned by M5.3+ lifecycle; CANCELLED
# means no real-world side effect happened) — recording an outcome
# for those would conflate "observation" with "intent".
_TERMINAL_ATTEMPT_STATUSES = ("EXECUTED", "FAILED")


# --- Result -------------------------------------------------------------


@dataclass(frozen=True)
class RecordOutcomeResult:
    """Bundle returned by `record_observed_outcome_for_action_attempt`.

    Carries the two ORM rows the call wrote, in insert order.
    """

    observed_outcome: ObservedOutcome
    audit_log: AuditLog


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


def _validate_outcome_payload(
    *,
    cost_actual: float,
    sla_preserved: bool,
    delay_hours: float,
    outcome_status: str,
) -> None:
    if not isinstance(sla_preserved, bool):
        # Defensive — `bool` is the only valid type. The DB column is
        # `Boolean` NOT NULL; a non-bool from the caller would land
        # as IntegrityError later, so surface a clearer error here.
        raise ConflictError(REASON_OUTCOME_INVALID_STATUS)
    if cost_actual < 0:
        raise ConflictError(REASON_OUTCOME_INVALID_COST)
    if delay_hours < 0:
        raise ConflictError(REASON_OUTCOME_INVALID_DELAY)
    if not isinstance(outcome_status, str) or not outcome_status.strip():
        raise ConflictError(REASON_OUTCOME_INVALID_STATUS)


def _get_action_attempt_or_raise(
    session: Session, action_attempt_id: str
) -> ActionAttempt:
    attempt = action_attempts_repo.get_by_id(session, action_attempt_id)
    if attempt is None:
        raise NotFoundError(
            f"action_attempt {action_attempt_id!r} not found"
        )
    return attempt


# --- Public API ---------------------------------------------------------


def record_observed_outcome_for_action_attempt(
    session: Session,
    *,
    incident_id: str,
    action_attempt_id: str,
    cost_actual: float,
    sla_preserved: bool,
    delay_hours: float,
    outcome_status: str,
    customer_impact: str | None = None,
    actor_type: str = "SYSTEM",
    actor_id: str | None = None,
    observed_outcome_id: str | None = None,
    audit_log_id: str | None = None,
    recorded_at: datetime | None = None,
) -> RecordOutcomeResult:
    """Record one observed outcome for an action attempt.

    Writes one `observed_outcomes` row and one `audit_logs` row
    (`event_name="outcome.observed.recorded"`) in the current
    session. Does NOT commit or roll back — the future M5.5.2
    route handler (or a test fixture) owns transaction boundaries.

    Behaviour:

    - Validates the incident exists (`NotFoundError` -> 404).
    - Validates the action_attempt exists (`NotFoundError` -> 404).
    - Validates the action_attempt belongs to the incident
      (`ConflictError("OUTCOME_INCIDENT_MISMATCH")` -> 409).
    - Validates the action_attempt is in a terminal status
      (`EXECUTED` / `FAILED`); PENDING / CANCELLED raise
      `ConflictError("OUTCOME_ATTEMPT_NOT_TERMINAL")`.
    - Validates the numeric / status payload
      (`OUTCOME_INVALID_COST`, `OUTCOME_INVALID_DELAY`,
      `OUTCOME_INVALID_STATUS`).
    - Enforces the v0.1 one-outcome-per-attempt rule
      (`OUTCOME_ALREADY_RECORDED`).
    - Inserts exactly one `observed_outcomes` row.
    - Appends exactly one `audit_logs` row.
    - Does NOT mutate the incident's `status`.
    - Does NOT mutate the action_attempt row.
    - Does NOT write any second audit row.
    - Does NOT touch `data/cases/`, `evaluation.py`, or
      `action_code_mapper.py` — `ObservedOutcome` is operational
      evidence, **never** `OracleTruth`.

    Raises:
    - `NotFoundError` if the incident or the action_attempt does
      not exist (-> 404).
    - `ConflictError` for incident/attempt mismatch, non-terminal
      attempt status, invalid payload, duplicate outcome, or
      invalid actor combinations (-> 409).
    """
    _validate_actor(actor_type, actor_id)
    _validate_outcome_payload(
        cost_actual=cost_actual,
        sla_preserved=sla_preserved,
        delay_hours=delay_hours,
        outcome_status=outcome_status,
    )

    incident = incidents_service.get_incident_or_raise(session, incident_id)
    attempt = _get_action_attempt_or_raise(session, action_attempt_id)

    if attempt.incident_id != incident.id:
        raise ConflictError(REASON_OUTCOME_INCIDENT_MISMATCH)

    if attempt.status not in _TERMINAL_ATTEMPT_STATUSES:
        raise ConflictError(REASON_OUTCOME_ATTEMPT_NOT_TERMINAL)

    # Duplicate-outcome guard. Service-layer only — see module
    # docstring and the M5.5 contract doc for why a DB UNIQUE is
    # intentionally deferred.
    existing = observed_outcomes_repo.list_for_action_attempt(
        session, attempt.id
    )
    if existing:
        raise ConflictError(REASON_OUTCOME_ALREADY_RECORDED)

    new_outcome_id = observed_outcome_id or generate_id(
        OBSERVED_OUTCOME_ID_PREFIX
    )
    new_audit_log_id = audit_log_id or generate_audit_log_id()
    recorded_ts = recorded_at or _utc_now()

    outcome = ObservedOutcome(
        id=new_outcome_id,
        incident_id=incident.id,
        action_attempt_id=attempt.id,
        cost_actual=float(cost_actual),
        sla_preserved=bool(sla_preserved),
        delay_hours=float(delay_hours),
        customer_impact=customer_impact,
        outcome_status=outcome_status,
        recorded_at=recorded_ts,
    )
    observed_outcomes_repo.add(session, outcome)

    audit_after_json: dict[str, Any] = {
        "incident_id": incident.id,
        "action_attempt_id": attempt.id,
        "observed_outcome_id": new_outcome_id,
        "cost_actual": float(cost_actual),
        "sla_preserved": bool(sla_preserved),
        "delay_hours": float(delay_hours),
        "customer_impact": customer_impact,
        "outcome_status": outcome_status,
    }
    audit_log = audit_service.append_audit_log(
        session,
        audit_log_id=new_audit_log_id,
        incident_id=incident.id,
        actor_type=actor_type,
        actor_id=actor_id,
        event_name=OUTCOME_OBSERVED_RECORDED_AUDIT_NAME,
        before_json=None,
        after_json=audit_after_json,
    )

    session.flush()
    return RecordOutcomeResult(
        observed_outcome=outcome,
        audit_log=audit_log,
    )
