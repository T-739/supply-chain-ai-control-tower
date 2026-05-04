"""Action-attempts repository — append-only.

Per `M5_1_ACTION_OUTCOME_FIELD_MAPPING.md` §6 (deferred concerns) the
M5.1 hardening posture is: insert + read only. Mutation of an
`action_attempts` row's `status` (e.g. PENDING → EXECUTED) belongs
to a later M5 hardening slice that mirrors M2.10 / M3.8 trigger
patterns; this repository deliberately does **not** expose any
update / delete / set helper, so the M5.4.1 service-layer write
path cannot accidentally rewrite history.

Repositories never commit or roll back; the request-time DB
dependency owns transaction boundaries.
"""

from __future__ import annotations

from collections.abc import Sequence

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend_ops.app.models.action_outcomes import ActionAttempt


def add(session: Session, attempt: ActionAttempt) -> ActionAttempt:
    session.add(attempt)
    return attempt


def get_by_id(
    session: Session, attempt_id: str
) -> ActionAttempt | None:
    return session.get(ActionAttempt, attempt_id)


def list_for_incident(
    session: Session, incident_id: str
) -> Sequence[ActionAttempt]:
    """Return action attempts for one incident, newest first.

    Same `created_at DESC, id ASC` ordering as the recommendation
    repository's `list_for_incident`, so a future M5.4.2 / M5.6 read
    path can render attempts in the same shape as recommendations
    without each caller re-sorting.
    """
    stmt = (
        select(ActionAttempt)
        .where(ActionAttempt.incident_id == incident_id)
        .order_by(
            ActionAttempt.created_at.desc(), ActionAttempt.id.asc()
        )
    )
    return session.execute(stmt).scalars().all()
