"""Event service.

Owns the append-event flow shared by:

- M2.2 incident creation with an optional initial event
  (`POST /ops/incidents` — see `services/incidents.create_incident`).
- M2.5 dedicated append endpoint
  (`POST /ops/incidents/{incident_id}/events`).

Per ADR-004, the event history is append-only: every append writes
one `events` row plus one `audit_logs` row in the same transaction.
This module never offers update / delete helpers and never calls
`commit` / `rollback` — the request-time DB dependency owns
transaction boundaries.

Cross-service imports are kept narrow: this module reads incidents
through `incidents_repo` directly (rather than importing
`services.incidents`) to avoid a circular import with
`services.incidents.create_incident`, which composes
`build_event` from this module.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from sqlalchemy.orm import Session

from backend_ops.app.core.exceptions import NotFoundError
from backend_ops.app.models.operations import AuditLog, Event
from backend_ops.app.repositories import events as events_repo
from backend_ops.app.repositories import incidents as incidents_repo
from backend_ops.app.services import audit as audit_service

EVENT_APPENDED_AUDIT_NAME = "incident.event.appended"


@dataclass(frozen=True)
class AppendedEvent:
    """Bundle returned by `append_event` — one event + the audit row
    that records the append."""

    event: Event
    audit_log: AuditLog


def build_event(
    *,
    event_id: str,
    incident_id: str,
    event_type: str,
    source_type: str,
    payload_json: dict[str, Any] | None,
) -> Event:
    """Construct an `Event` ORM instance from explicit inputs.

    Pure: no DB IO. Callers (M2.2 create-incident, M2.5
    append-event) hand the result to `events_repo.add`. Schema-level
    Literal types validate `source_type` before this function is
    reached.
    """
    return Event(
        id=event_id,
        incident_id=incident_id,
        event_type=event_type,
        source_type=source_type,
        payload_json=payload_json,
    )


def append_event(
    session: Session,
    *,
    incident_id: str,
    event_id: str,
    audit_log_id: str,
    event_type: str,
    source_type: str,
    payload_json: dict[str, Any] | None = None,
    actor_type: str = "SYSTEM",
    actor_id: str | None = None,
) -> AppendedEvent:
    """Append one event to an existing incident.

    Writes:
    - one new `events` row (append-only),
    - one new `audit_logs` row with `event_name="incident.event.appended"`.

    Raises `NotFoundError` if the incident does not exist; the
    request-time error handler maps that to 404. Does not
    commit/rollback (the FastAPI dependency owns transaction
    boundaries) and does not modify or delete prior rows.

    The session is flushed once at the end so that server-default
    timestamps (`received_at`, `created_at`) populate on the
    returned ORM instances; the surrounding dependency still owns
    the actual commit.
    """
    if incidents_repo.get_by_id(session, incident_id) is None:
        raise NotFoundError(f"incident {incident_id!r} not found")

    event = build_event(
        event_id=event_id,
        incident_id=incident_id,
        event_type=event_type,
        source_type=source_type,
        payload_json=payload_json,
    )
    events_repo.add(session, event)

    audit_log = audit_service.append_audit_log(
        session,
        audit_log_id=audit_log_id,
        incident_id=incident_id,
        actor_type=actor_type,
        actor_id=actor_id,
        event_name=EVENT_APPENDED_AUDIT_NAME,
        before_json=None,
        after_json={
            "incident_id": incident_id,
            "event_id": event_id,
            "event_type": event_type,
            "source_type": source_type,
        },
    )

    session.flush()
    return AppendedEvent(event=event, audit_log=audit_log)
