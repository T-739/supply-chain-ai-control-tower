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
deterministic. M2.6 adds lifecycle transitions through
`transition_incident_status`; the only allowed incident mutation is
status + updated_at.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from sqlalchemy.orm import Session

from backend_ops.app.core.exceptions import ConflictError, NotFoundError
from backend_ops.app.models.operations import AuditLog, Event, Incident
from backend_ops.app.repositories import action_attempts as action_attempts_repo
from backend_ops.app.repositories import audit_logs as audit_logs_repo
from backend_ops.app.repositories import events as events_repo
from backend_ops.app.repositories import incidents as incidents_repo
from backend_ops.app.repositories import (
    observed_outcomes as observed_outcomes_repo,
)
from backend_ops.app.services import audit as audit_service
from backend_ops.app.services import events as events_service

STATUS_TRANSITIONED_AUDIT_NAME = "incident.status.transitioned"

# --- M5.6 close-incident lifecycle guard ----------------------------------
#
# Per `docs/product/M5_6_CLOSE_INCIDENT_LIFECYCLE_CONTRACT.md`,
# entering the operational-close status `RESOLVED` requires
# evidence that the supervised chain produced operational
# consequences:
#
#   - at least one `action_attempts` row for the incident, AND
#   - at least one `observed_outcomes` row for the incident.
#
# The guard does NOT fire on the archival `RESOLVED → CLOSED`
# transition; that step is bookkeeping after the lifecycle
# invariant has already been satisfied at the RESOLVED step, and
# operational evidence is append-only so the rows still exist.
#
# Non-CLOSED / non-RESOLVED transitions
# (`OPEN → WAITING_HUMAN`, `WAITING_HUMAN → ACTION_SUBMITTED`)
# are unchanged.

CLOSE_INCIDENT_TERMINAL_STATUS = "RESOLVED"

REASON_CLOSE_INCIDENT_REQUIRES_ACTION_ATTEMPT = (
    "CLOSE_INCIDENT_REQUIRES_ACTION_ATTEMPT"
)
REASON_CLOSE_INCIDENT_REQUIRES_OBSERVED_OUTCOME = (
    "CLOSE_INCIDENT_REQUIRES_OBSERVED_OUTCOME"
)

# Strict v0.1 lifecycle graph. RFC §10.4 lists five statuses:
# OPEN, WAITING_HUMAN, ACTION_SUBMITTED, RESOLVED, CLOSED. The
# transitions below are a deliberate subset — no auto-reopens, no
# direct OPEN → CLOSED, no skip from WAITING_HUMAN to CLOSED. Every
# attempted transition outside this graph raises `ConflictError`,
# which the M2.4 error handler maps to 409. Same-status transitions
# are also rejected to keep the audit trail meaningful.
ALLOWED_INCIDENT_TRANSITIONS: dict[str, frozenset[str]] = {
    "OPEN": frozenset({"WAITING_HUMAN", "RESOLVED"}),
    "WAITING_HUMAN": frozenset({"ACTION_SUBMITTED", "RESOLVED"}),
    "ACTION_SUBMITTED": frozenset({"RESOLVED"}),
    "RESOLVED": frozenset({"CLOSED"}),
    # Terminal: CLOSED has no outgoing transitions in v0.1.
    "CLOSED": frozenset(),
}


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


def get_audit_timeline(
    session: Session, incident_id: str
) -> tuple[AuditLog, ...]:
    """Return the audit timeline for one incident.

    Validates that the incident exists (raising `NotFoundError` ->
    404 via the M2.4 handler) before reading audit rows. Rows come
    back in chronological order (`created_at ASC, id ASC`) — that
    ordering lives in `audit_logs_repo.list_for_incident` so a
    future change to the read shape (e.g. windowing) only edits
    one place.

    Per `PRODUCTIZATION_BOUNDARY.md` §2.8 the audit log is
    append-only; this service exposes a read path only.
    """
    get_incident_or_raise(session, incident_id)
    return tuple(audit_logs_repo.list_for_incident(session, incident_id))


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
        event_obj = events_service.build_event(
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
            event_name=events_service.EVENT_APPENDED_AUDIT_NAME,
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


# --- M2.6: status transition ----------------------------------------------


@dataclass(frozen=True)
class TransitionedIncident:
    """Bundle returned by `transition_incident_status`."""

    incident: Incident
    audit_log: AuditLog


def _utc_now() -> datetime:
    """Tiny UTC-now seam.

    Path P (operational) code is allowed to read wall-clock time, but
    routing it through one helper keeps tests deterministic via
    monkeypatch. Path C / research code must NOT use this helper.
    """
    return datetime.now(timezone.utc)


def _validate_transition(current: str, target: str) -> None:
    """Raise `ConflictError` for any transition outside the M2.6
    graph (including same-status no-ops)."""
    if current == target:
        raise ConflictError(
            f"incident already in status {current!r}; "
            "same-status transitions are not allowed"
        )
    allowed = ALLOWED_INCIDENT_TRANSITIONS.get(current, frozenset())
    if target not in allowed:
        raise ConflictError(
            f"transition {current!r} -> {target!r} is not allowed"
        )


def _assert_close_incident_evidence(
    session: Session, incident_id: str
) -> None:
    """M5.6 lifecycle guard — read-only invariant check.

    Before an incident enters the operational-close status
    (`RESOLVED`), the supervised chain must have produced both
    sides of the action / outcome loop:

    - at least one `action_attempts` row, and
    - at least one `observed_outcomes` row.

    Raises `ConflictError` carrying a closed reason code when
    either side is missing. Pure read: this helper does not write,
    flush, commit, or roll back. The matching audit row stays the
    standard `incident.status.transitioned` row produced by the
    surrounding `transition_incident_status` call — no new audit
    event name is introduced.
    """
    attempts = action_attempts_repo.list_for_incident(session, incident_id)
    if not attempts:
        raise ConflictError(REASON_CLOSE_INCIDENT_REQUIRES_ACTION_ATTEMPT)
    outcomes = observed_outcomes_repo.list_for_incident(
        session, incident_id
    )
    if not outcomes:
        raise ConflictError(
            REASON_CLOSE_INCIDENT_REQUIRES_OBSERVED_OUTCOME
        )


def transition_incident_status(
    session: Session,
    *,
    incident_id: str,
    target_status: str,
    audit_log_id: str,
    reason: str | None = None,
    actor_type: str = "SYSTEM",
    actor_id: str | None = None,
    now: datetime | None = None,
) -> TransitionedIncident:
    """Transition an incident to `target_status` and audit it.

    Writes:
    - one in-place mutation of the incident's `status` and
      `updated_at` (via `incidents_repo.set_status`),
    - one new `audit_logs` row with
      `event_name="incident.status.transitioned"`.

    Raises:
    - `NotFoundError` if the incident does not exist (-> 404).
    - `ConflictError` for same-status or otherwise illegal
      transitions (-> 409).

    Does not commit / rollback. Existing events and audit rows are
    never modified or deleted.
    """
    incident = get_incident_or_raise(session, incident_id)

    previous_status = incident.status
    _validate_transition(previous_status, target_status)

    # M5.6 lifecycle guard: entering RESOLVED requires evidence
    # the supervised chain produced an action attempt and an
    # observed outcome. Other targets are unguarded.
    if target_status == CLOSE_INCIDENT_TERMINAL_STATUS:
        _assert_close_incident_evidence(session, incident_id)

    previous_updated_at = incident.updated_at
    new_updated = now or _utc_now()

    incidents_repo.set_status(
        session,
        incident,
        target_status=target_status,
        updated_at=new_updated,
    )

    audit_log = audit_service.append_audit_log(
        session,
        audit_log_id=audit_log_id,
        incident_id=incident_id,
        actor_type=actor_type,
        actor_id=actor_id,
        event_name=STATUS_TRANSITIONED_AUDIT_NAME,
        before_json={
            "incident_id": incident_id,
            "status": previous_status,
            "updated_at": (
                previous_updated_at.isoformat()
                if previous_updated_at is not None
                else None
            ),
        },
        after_json={
            "incident_id": incident_id,
            "previous_status": previous_status,
            "target_status": target_status,
            "reason": reason,
        },
    )

    session.flush()
    return TransitionedIncident(incident=incident, audit_log=audit_log)
