"""Human-decision repository — append-only.

Per RFC §6.4 and ADR-005, `human_decisions` rows are signed
operational records. M0_M1 boundary §2.8/§4 forbid mutating prior
decisions; new decisions append a new row. This module therefore
exposes insert and read methods only.
"""

from __future__ import annotations

from collections.abc import Sequence

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend_ops.app.models.operations import HumanDecision


def add(session: Session, decision: HumanDecision) -> HumanDecision:
    session.add(decision)
    return decision


def get_by_id(session: Session, decision_id: str) -> HumanDecision | None:
    return session.get(HumanDecision, decision_id)


def list_for_incident(
    session: Session, incident_id: str
) -> Sequence[HumanDecision]:
    stmt = (
        select(HumanDecision)
        .where(HumanDecision.incident_id == incident_id)
        .order_by(HumanDecision.signed_at.asc(), HumanDecision.id.asc())
    )
    return session.execute(stmt).scalars().all()
