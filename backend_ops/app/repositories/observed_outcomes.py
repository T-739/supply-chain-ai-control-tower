"""Observed-outcomes repository — append-only.

Per `M5_1_ACTION_OUTCOME_FIELD_MAPPING.md` §6 the M5.1 hardening
posture is: insert + read only. An `observed_outcomes` row is
operational evidence; once recorded, mutation is forbidden at the
service-layer contract today, and a later M5 hardening slice may add
a DB-level append-only trigger that mirrors M2.10 / M3.8. This
module therefore exposes only `add` / `get_by_id` /
`list_for_incident` / `list_for_action_attempt` — no
`update_*`, `delete_*`, `set_*`, or `patch_*` helpers exist or may
be added.

Repositories never commit or roll back; the request-time DB
dependency owns transaction boundaries.
"""

from __future__ import annotations

from collections.abc import Sequence

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend_ops.app.models.action_outcomes import ObservedOutcome


def add(session: Session, outcome: ObservedOutcome) -> ObservedOutcome:
    session.add(outcome)
    return outcome


def get_by_id(
    session: Session, outcome_id: str
) -> ObservedOutcome | None:
    return session.get(ObservedOutcome, outcome_id)


def list_for_incident(
    session: Session, incident_id: str
) -> Sequence[ObservedOutcome]:
    """Return observed outcomes for one incident, newest first.

    Ordering mirrors the M5.4.1 `action_attempts` repository
    (`recorded_at DESC, id ASC`) so a future M5.5.2 / M5.6 read
    path can render outcomes alongside attempts without each
    caller re-sorting.
    """
    stmt = (
        select(ObservedOutcome)
        .where(ObservedOutcome.incident_id == incident_id)
        .order_by(
            ObservedOutcome.recorded_at.desc(),
            ObservedOutcome.id.asc(),
        )
    )
    return session.execute(stmt).scalars().all()


def list_for_action_attempt(
    session: Session, action_attempt_id: str
) -> Sequence[ObservedOutcome]:
    """Return observed outcomes for one action attempt, newest first.

    Backed by the index on `observed_outcomes.action_attempt_id`
    (`ix_observed_outcomes_action_attempt_id`) from M5.1a. The
    M5.5.1 service uses this lookup to enforce the v0.1
    "one outcome per attempt" service-layer rule (see
    `docs/product/M5_5_OUTCOME_RECORDING_SERVICE_CONTRACT.md` §3
    "Duplicate outcome policy").
    """
    stmt = (
        select(ObservedOutcome)
        .where(ObservedOutcome.action_attempt_id == action_attempt_id)
        .order_by(
            ObservedOutcome.recorded_at.desc(),
            ObservedOutcome.id.asc(),
        )
    )
    return session.execute(stmt).scalars().all()
