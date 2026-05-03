"""Incident repository — insert / read only in this slice.

M2.6 will own status-transition writes; this module deliberately does
not expose update or delete helpers. Repositories never commit.
"""

from __future__ import annotations

from collections.abc import Sequence

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend_ops.app.models.operations import Incident


def add(session: Session, incident: Incident) -> Incident:
    session.add(incident)
    return incident


def get_by_id(session: Session, incident_id: str) -> Incident | None:
    return session.get(Incident, incident_id)


def list_all(
    session: Session,
    *,
    organization_id: str | None = None,
    status: str | None = None,
) -> Sequence[Incident]:
    stmt = select(Incident)
    if organization_id is not None:
        stmt = stmt.where(Incident.organization_id == organization_id)
    if status is not None:
        stmt = stmt.where(Incident.status == status)
    stmt = stmt.order_by(Incident.created_at.asc(), Incident.id.asc())
    return session.execute(stmt).scalars().all()
