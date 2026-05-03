"""Incident service — foundation for M2.2 onward.

This slice (M2.1) provides the seam later milestones plug HTTP
routes into:

- `get_incident_or_raise` — lookup + `NotFoundError` for the future
  `GET /ops/incidents/{id}` and any service that needs to assert an
  incident exists before writing children.
- `build_incident` — pure constructor that produces an `Incident`
  ORM instance from explicit inputs (no DB IO). The caller hands
  the result to the repository / session.

The service does not commit; transaction boundaries belong to the
FastAPI dependency. The service does not auto-generate IDs; v0.1
prefers explicit, deterministic IDs (matching the seed pattern in
`backend_ops/app/seed/demo_seed.py`) so re-runs and tests are
reproducible. UUID generation, if introduced later, will be isolated
in a single helper and called by routes — not by services — so the
service layer remains deterministic.

M2.6 owns lifecycle transitions (`OPEN → WAITING_HUMAN →
ACTION_SUBMITTED → RESOLVED → CLOSED`). This module deliberately
does not implement them yet.
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy.orm import Session

from backend_ops.app.core.exceptions import NotFoundError
from backend_ops.app.models.operations import Incident
from backend_ops.app.repositories import incidents as incidents_repo


def build_incident(
    *,
    incident_id: str,
    organization_id: str,
    title: str,
    incident_type: str,
    severity: str,
    status: str,
    network_id: str | None = None,
    sla_deadline_at: datetime | None = None,
) -> Incident:
    """Construct an `Incident` ORM instance from explicit inputs.

    No DB IO; the caller is expected to pass the result to a
    repository (e.g. `incidents_repo.add`). Status / severity /
    incident_type values are validated by the DB CHECK constraints
    when the row is flushed.
    """
    return Incident(
        id=incident_id,
        organization_id=organization_id,
        network_id=network_id,
        title=title,
        incident_type=incident_type,
        severity=severity,
        status=status,
        sla_deadline_at=sla_deadline_at,
    )


def get_incident_or_raise(session: Session, incident_id: str) -> Incident:
    incident = incidents_repo.get_by_id(session, incident_id)
    if incident is None:
        raise NotFoundError(f"incident {incident_id!r} not found")
    return incident
