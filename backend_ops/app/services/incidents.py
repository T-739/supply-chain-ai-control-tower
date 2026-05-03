"""Incident service.

M2.1 foundation:
- `get_incident_or_raise` — lookup + `NotFoundError` for future
  detail / append-event services.
- `build_incident` — pure constructor that produces an `Incident`
  ORM instance from explicit inputs (no DB IO).

M2.2 adds:
- `create_incident` — writes an incident + an optional initial
  event + the matching audit row(s) via the repository layer in a
  single session. Does NOT commit / rollback (the FastAPI
  dependency owns transaction boundaries).

ID generation lives in `backend_ops.app.core.ids`. Routes generate
IDs and pass them in; services accept explicit IDs so tests stay
deterministic. M2.6 owns lifecycle transitions
(`OPEN → WAITING_HUMAN → ACTION_SUBMITTED → RESOLVED → CLOSED`);
this module deliberately does not implement them yet.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any

from sqlalchemy.orm import Session

from backend_ops.app.core.exceptions import NotFoundError
from backend_ops.app.models.operations import AuditLog, Event, Incident
from backend_ops.app.repositories import events as events_repo
from backend_ops.app.repositories import incidents as incidents_repo
from backend_ops.app.services import audit as audit_service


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


@dataclass(frozen=True)
class IncidentDetail:
    """Bundle returned by `get_incident_detail` — one incident plus
    its event history. The route translates this into an
    `IncidentDetailResponse`.
    """

    incident: Incident
    events: tuple[Event, ...]


def get_incident_detail(
    session: Session, incident_id: str
) -> IncidentDetail:
    """Return one incident + its event history.

    Per ADR-004, event history is append-only and read in
    received-time ascending order so the M2.4 detail page can render
    it as a chronologically increasing timeline. Audit logs are
    intentionally NOT joined here — the audit timeline endpoint
    (M2.8) is the single source of truth for `audit_logs`.

    Raises `NotFoundError` when the incident does not exist; the
    M2.4 FastAPI handler maps that to 404.
    """
    incident = get_incident_or_raise(session, incident_id)
    events = tuple(events_repo.list_for_incident(session, incident_id))
    return IncidentDetail(incident=incident, events=events)


def list_incidents(
    session: Session,
    *,
    organization_id: str | None = None,
    status: str | None = None,
    severity: str | None = None,
    incident_type: str | None = None,
) -> list[Incident]:
    """Return the incident queue ordered by most-recent-first.

    Thin pass-through over `incidents_repo.list_all` so the route
    layer keeps a service seam (matching the rest of the M2 design)
    and so future filters (e.g. SLA-risk projection) have a single
    place to grow. The repo enforces ordering; this function
    materializes the result into a list.
    """
    return list(
        incidents_repo.list_all(
            session,
            organization_id=organization_id,
            status=status,
            severity=severity,
            incident_type=incident_type,
        )
    )


@dataclass(frozen=True)
class CreatedIncident:
    """Bundle returned by `create_incident`.

    Carries the incident ORM row (post-flush so server defaults are
    populated), the optional initial event, and the audit rows the
    operation appended. The route translates this into an
    `IncidentCreateResponse`.
    """

    incident: Incident
    initial_event: Event | None
    audit_logs: tuple[AuditLog, ...]


def _build_initial_event(
    *,
    event_id: str,
    incident_id: str,
    event_type: str,
    source_type: str,
    payload_json: dict[str, Any] | None,
) -> Event:
    return Event(
        id=event_id,
        incident_id=incident_id,
        event_type=event_type,
        source_type=source_type,
        payload_json=payload_json,
    )


def create_incident(
    session: Session,
    *,
    incident_id: str,
    organization_id: str,
    title: str,
    incident_type: str,
    severity: str,
    status: str = "OPEN",
    network_id: str | None = None,
    sla_deadline_at: datetime | None = None,
    initial_event: dict[str, Any] | None = None,
    initial_event_id: str | None = None,
    incident_audit_log_id: str,
    initial_event_audit_log_id: str | None = None,
    actor_type: str = "SYSTEM",
    actor_id: str | None = None,
) -> CreatedIncident:
    """Persist an incident, an optional initial event, and audit rows.

    Per ADR-004, when an initial event is supplied the service writes
    two distinct `audit_logs` rows so the M2.4 audit timeline can
    render incident creation and the initial event as separate
    rows. When no initial event is supplied, exactly one audit row
    (`incident.created`) is written.

    The session is flushed once at the end so that server-default
    timestamps (`created_at`, `updated_at`, `received_at`) populate
    on the returned ORM instances; the surrounding FastAPI
    dependency owns commit / rollback.
    """
    incident = build_incident(
        incident_id=incident_id,
        organization_id=organization_id,
        title=title,
        incident_type=incident_type,
        severity=severity,
        status=status,
        network_id=network_id,
        sla_deadline_at=sla_deadline_at,
    )
    incidents_repo.add(session, incident)

    event_obj: Event | None = None
    if initial_event is not None:
        if not initial_event_id:
            raise ValueError(
                "initial_event_id is required when initial_event is supplied"
            )
        if not initial_event_audit_log_id:
            raise ValueError(
                "initial_event_audit_log_id is required when initial_event "
                "is supplied"
            )
        event_obj = _build_initial_event(
            event_id=initial_event_id,
            incident_id=incident_id,
            event_type=initial_event["event_type"],
            source_type=initial_event["source_type"],
            payload_json=initial_event.get("payload_json"),
        )
        events_repo.add(session, event_obj)

    incident_audit = audit_service.append_audit_log(
        session,
        audit_log_id=incident_audit_log_id,
        incident_id=incident_id,
        actor_type=actor_type,
        actor_id=actor_id,
        event_name="incident.created",
        before_json=None,
        after_json={
            "incident_id": incident_id,
            "organization_id": organization_id,
            "incident_type": incident_type,
            "severity": severity,
            "status": status,
        },
    )

    audit_rows: list[AuditLog] = [incident_audit]

    if event_obj is not None:
        event_audit = audit_service.append_audit_log(
            session,
            audit_log_id=initial_event_audit_log_id,  # type: ignore[arg-type]
            incident_id=incident_id,
            actor_type=actor_type,
            actor_id=actor_id,
            event_name="incident.event.appended",
            before_json=None,
            after_json={
                "incident_id": incident_id,
                "event_id": event_obj.id,
                "event_type": event_obj.event_type,
                "source_type": event_obj.source_type,
            },
        )
        audit_rows.append(event_audit)

    # Populate server defaults (timestamps) on the ORM rows so the
    # caller can serialize them. Flush is not commit; the FastAPI
    # dependency still owns transaction boundaries.
    session.flush()

    return CreatedIncident(
        incident=incident,
        initial_event=event_obj,
        audit_logs=tuple(audit_rows),
    )
