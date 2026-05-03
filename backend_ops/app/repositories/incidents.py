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
    severity: str | None = None,
    incident_type: str | None = None,
) -> Sequence[Incident]:
    """Read incidents with simple equality filters.

    Ordering is deterministic: most recent first
    (`created_at DESC`), then `id ASC` as a tiebreaker so two
    incidents created in the same wall-clock millisecond still
    appear in the same order on every call.

    Pagination, text search, and joins are deferred to later
    slices (M2.3 only needs the queue read).
    """
    stmt = select(Incident)
    if organization_id is not None:
        stmt = stmt.where(Incident.organization_id == organization_id)
    if status is not None:
        stmt = stmt.where(Incident.status == status)
    if severity is not None:
        stmt = stmt.where(Incident.severity == severity)
    if incident_type is not None:
        stmt = stmt.where(Incident.incident_type == incident_type)
    stmt = stmt.order_by(Incident.created_at.desc(), Incident.id.asc())
    return session.execute(stmt).scalars().all()
