"""Operations API incident routes.

Surface as of M2.4:
- `POST /ops/incidents`                — create incident (+ optional initial event,
                                          + audit row(s)). M2.2.
- `GET  /ops/incidents`                — queue list with simple equality filters. M2.3.
- `GET  /ops/incidents/{incident_id}`  — incident detail + event history. M2.4.

Routes stay thin — they generate IDs, call `incidents_service`, and
translate ORM rows into Pydantic response schemas. All business
logic lives in the service layer; the FastAPI dependency
(`backend_ops.app.db.dependencies.get_db_session`) owns transaction
boundaries (commit on success, rollback on exception, close).

Per ADR-005, demo identity (`X-Demo-User-Email` → seeded user) is
M2.7 work; until then the audit row records `actor_type="SYSTEM"`,
`actor_id=None`. M2.7 will resolve a real user and populate
`actor_id`.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from backend_ops.app.core import ids
from backend_ops.app.db.dependencies import get_db_session
from backend_ops.app.schemas.operations import (
    EventRead,
    IncidentCreateRequest,
    IncidentCreateResponse,
    IncidentDetailResponse,
    IncidentListResponse,
    IncidentRead,
    IncidentStatus,
)
from backend_ops.app.services import incidents as incidents_service

router = APIRouter(prefix="/ops/incidents", tags=["incidents"])


@router.post(
    "",
    response_model=IncidentCreateResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_incident(
    request: IncidentCreateRequest,
    session: Session = Depends(get_db_session),
) -> IncidentCreateResponse:
    incident_id = request.id or ids.generate_incident_id()
    incident_audit_log_id = ids.generate_audit_log_id()

    initial_event_payload: dict | None = None
    initial_event_id: str | None = None
    initial_event_audit_log_id: str | None = None
    if request.initial_event is not None:
        initial_event_id = (
            request.initial_event.id or ids.generate_event_id()
        )
        initial_event_audit_log_id = ids.generate_audit_log_id()
        initial_event_payload = {
            "event_type": request.initial_event.event_type,
            "source_type": request.initial_event.source_type,
            "payload_json": request.initial_event.payload_json,
        }

    created = incidents_service.create_incident(
        session,
        incident_id=incident_id,
        organization_id=request.organization_id,
        title=request.title,
        incident_type=request.incident_type,
        severity=request.severity,
        status=request.status,
        network_id=request.network_id,
        sla_deadline_at=request.sla_deadline_at,
        initial_event=initial_event_payload,
        initial_event_id=initial_event_id,
        incident_audit_log_id=incident_audit_log_id,
        initial_event_audit_log_id=initial_event_audit_log_id,
    )

    return IncidentCreateResponse(
        incident=IncidentRead.model_validate(created.incident),
        initial_event_id=(
            created.initial_event.id
            if created.initial_event is not None
            else None
        ),
        audit_log_ids=[row.id for row in created.audit_logs],
    )


@router.get("", response_model=IncidentListResponse)
def list_incidents(
    organization_id: str | None = Query(default=None),
    status: IncidentStatus | None = Query(default=None),
    severity: str | None = Query(default=None),
    incident_type: str | None = Query(default=None),
    session: Session = Depends(get_db_session),
) -> IncidentListResponse:
    """Return the incident queue with simple equality filters.

    Filters are AND-combined; a `None` filter is ignored. Ordering is
    `created_at DESC, id ASC` (handled by the repo). Invalid `status`
    values are rejected as 422 by FastAPI's `Literal` validation
    before the request reaches the DB.
    """
    rows = incidents_service.list_incidents(
        session,
        organization_id=organization_id,
        status=status,
        severity=severity,
        incident_type=incident_type,
    )
    items = [IncidentRead.model_validate(row) for row in rows]
    return IncidentListResponse(items=items, count=len(items))


@router.get("/{incident_id}", response_model=IncidentDetailResponse)
def get_incident(
    incident_id: str,
    session: Session = Depends(get_db_session),
) -> IncidentDetailResponse:
    """Return one incident plus its event history.

    Events are ordered ascending by `received_at` (then `id` as
    tiebreaker) so the M4.x detail page renders them as a forward
    timeline. Audit logs / human decisions / recommendations are
    NOT included — each gets its own dedicated read endpoint
    (M2.7 / M2.8 / M3).

    Raises `NotFoundError` (mapped to 404 by the app-level handler)
    when no incident with the given id exists.
    """
    detail = incidents_service.get_incident_detail(session, incident_id)
    return IncidentDetailResponse(
        incident=IncidentRead.model_validate(detail.incident),
        events=[EventRead.model_validate(e) for e in detail.events],
    )
