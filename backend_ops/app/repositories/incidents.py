"""Incident repository — insert / read / status-only update.

Per `PRODUCTIZATION_BOUNDARY.md` §4 the operations evidence tables
(`events`, `audit_logs`, `human_decisions`) are append-only and have
no update / delete helpers anywhere in this package. Incidents are
the lone exception: M2.6 lifecycle transitions need a single,
narrowly-scoped mutation surface (`set_status`) that rewrites only
`status` and `updated_at`. No generic `update_incident` helper
exists or should be added — wider mutation belongs in a future
slice that owns its own ADR.

Repositories never commit or roll back; the request-time DB
dependency owns transaction boundaries.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime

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


def list_for_network_and_statuses(
    session: Session,
    *,
    network_id: str,
    statuses: Sequence[str],
) -> Sequence[Incident]:
    """List incidents whose `network_id == network_id` and whose
    `status` is one of `statuses`.

    Added in M6.6 so the route-free stockout-incident generation
    service can ask "does this network already have an active
    incident for this candidate?" without scanning the entire
    `incidents` table. The seeded M1-M5 incidents all carry
    `network_id IS NULL`, so this query is naturally scoped to the
    incidents M6.6 itself has generated.

    Ordering is deterministic: `created_at DESC, id ASC`.
    """
    if not statuses:
        return []
    stmt = (
        select(Incident)
        .where(Incident.network_id == network_id)
        .where(Incident.status.in_(tuple(statuses)))
        .order_by(Incident.created_at.desc(), Incident.id.asc())
    )
    return session.execute(stmt).scalars().all()


def set_status(
    session: Session,
    incident: Incident,
    *,
    target_status: str,
    updated_at: datetime,
) -> Incident:
    """Mutate `incident.status` and `incident.updated_at` only.

    The single allowed mutation helper for `incidents`. This helper
    deliberately does NOT touch any other column and does not return
    a fresh ORM instance — the caller already holds the row from
    `get_by_id` / `get_incident_or_raise`. Callers are responsible
    for validating the transition (`services/incidents.py` enforces
    the legal graph) and for providing a UTC timestamp. The
    surrounding FastAPI dependency owns commit / rollback.
    """
    incident.status = target_status
    incident.updated_at = updated_at
    return incident
