"""Human decision service.

Owns the M2.7 sign-decision flow:

- Resolve the seeded demo user via the API-layer dependency
  (`api/dependencies.resolve_demo_user`); this service receives the
  `User` directly and never reads the header.
- Ensure the incident exists.
- Enforce ADR-005 / RFC §6.4 service-layer rules:
  - REJECT and OVERRIDE require non-empty `rationale` (whitespace
    is stripped before the check); raise `ConflictError` otherwise.
  - APPROVE and REQUEST_MORE_INFO may omit `rationale`.
- Snapshot the user's role name into `human_decisions.role` so role
  rotations after the decision do not rewrite the historical record.
- Append exactly one `human_decisions` row plus exactly one
  `audit_logs` row in the same transaction.

This module does not commit / rollback (the FastAPI dependency owns
transaction boundaries) and never mutates prior decisions, events,
or audit rows. It also does NOT execute any action — action
execution is M5.
"""

from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy.orm import Session

from backend_ops.app.core.exceptions import ConflictError
from backend_ops.app.models.identity import User
from backend_ops.app.models.operations import AuditLog, HumanDecision
from backend_ops.app.repositories import human_decisions as human_decisions_repo
from backend_ops.app.services import audit as audit_service
from backend_ops.app.services import incidents as incidents_service

HUMAN_DECISION_SIGNED_AUDIT_NAME = "incident.human_decision.signed"

# Decision types that require a non-empty rationale at sign time.
# APPROVE and REQUEST_MORE_INFO may omit rationale.
DECISION_TYPES_REQUIRING_RATIONALE: frozenset[str] = frozenset(
    {"REJECT", "OVERRIDE"}
)


@dataclass(frozen=True)
class SignedDecision:
    """Bundle returned by `sign_decision`."""

    human_decision: HumanDecision
    audit_log: AuditLog


def _has_rationale(rationale: str | None) -> bool:
    return rationale is not None and bool(rationale.strip())


def sign_decision(
    session: Session,
    *,
    incident_id: str,
    user: User,
    decision_type: str,
    selected_action_type: str | None,
    rationale: str | None,
    human_decision_id: str,
    audit_log_id: str,
) -> SignedDecision:
    """Append one human-signed decision and the matching audit row.

    Raises:
    - `NotFoundError` if the incident does not exist (-> 404).
    - `ConflictError` if `decision_type` is REJECT or OVERRIDE and
      `rationale` is empty / whitespace-only (-> 409).

    Does not commit / rollback. Does not mutate the incident's
    status (M2.6 owns lifecycle transitions). Does not execute any
    action (M5 owns action execution).
    """
    # Existence check -> NotFoundError -> 404 via the M2.4 handler.
    incidents_service.get_incident_or_raise(session, incident_id)

    rationale_present = _has_rationale(rationale)
    if decision_type in DECISION_TYPES_REQUIRING_RATIONALE and not rationale_present:
        raise ConflictError(
            f"{decision_type} decisions require a non-empty rationale"
        )

    role_snapshot = user.role.name

    decision = HumanDecision(
        id=human_decision_id,
        incident_id=incident_id,
        user_id=user.id,
        role=role_snapshot,
        decision_type=decision_type,
        selected_action_type=selected_action_type,
        rationale=rationale,
    )
    human_decisions_repo.add(session, decision)

    audit_log = audit_service.append_audit_log(
        session,
        audit_log_id=audit_log_id,
        incident_id=incident_id,
        actor_type="USER",
        actor_id=user.id,
        event_name=HUMAN_DECISION_SIGNED_AUDIT_NAME,
        before_json=None,
        after_json={
            "incident_id": incident_id,
            "human_decision_id": human_decision_id,
            "user_id": user.id,
            "role": role_snapshot,
            "decision_type": decision_type,
            "selected_action_type": selected_action_type,
            "rationale_present": rationale_present,
        },
    )

    session.flush()
    return SignedDecision(human_decision=decision, audit_log=audit_log)
