"""Pydantic v2 schemas for the initial operations tables.

Per ADR-003, schemas are independent of SQLAlchemy models. This module
MUST NOT import from `backend_ops.app.models.*` or any SQLAlchemy
class. The string `Literal[...]` enums mirror the model-level CHECK
constraints; the duplication is intentional — the constraint guards
the DB, the literal guards the API.

Read schemas (M1.5/M1.6) and create request schemas (M2.2) live side
by side here. Update / delete request schemas are deliberately absent
for `events`, `audit_logs`, and `human_decisions` — those tables are
append-only per ADR-004 and `PRODUCTIZATION_BOUNDARY.md` §2.8.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

IncidentStatus = Literal[
    "OPEN", "WAITING_HUMAN", "ACTION_SUBMITTED", "RESOLVED", "CLOSED"
]
EventSourceType = Literal["CSV", "WEBHOOK", "MANUAL", "MOCK_CONNECTOR"]
AuditActorType = Literal["SYSTEM", "USER", "CONNECTOR"]
# M6.2.0 — closed entity-type vocabulary for the generalised
# `audit_logs` table. Mirrors `AUDIT_ENTITY_TYPES` in
# `backend_ops.app.models.operations`.
AuditEntityType = Literal["INCIDENT", "SUPPLY_NETWORK"]
HumanDecisionType = Literal["APPROVE", "REJECT", "OVERRIDE", "REQUEST_MORE_INFO"]
SelectedActionType = Literal["EXPEDITE", "TRANSFER", "COMPENSATE", "NO_ACTION"]


class _ReadModel(BaseModel):
    model_config = ConfigDict(from_attributes=True, frozen=True)


class IncidentRead(_ReadModel):
    id: str
    organization_id: str
    network_id: str | None = None
    title: str
    incident_type: str
    severity: str
    status: IncidentStatus
    created_at: datetime
    updated_at: datetime
    sla_deadline_at: datetime | None = None


class EventRead(_ReadModel):
    id: str
    incident_id: str
    event_type: str
    source_type: EventSourceType
    payload_json: dict[str, Any] | None = None
    received_at: datetime


class AuditLogRead(_ReadModel):
    # M6.2.0 — `incident_id` is nullable so non-incident audit
    # rows (entity_type != 'INCIDENT') can serialise without a
    # value. Existing incident audit rows continue to populate it.
    id: str
    incident_id: str | None = None
    entity_type: AuditEntityType
    entity_id: str | None = None
    actor_type: AuditActorType
    actor_id: str | None = None
    event_name: str
    before_json: dict[str, Any] | None = None
    after_json: dict[str, Any] | None = None
    created_at: datetime


class HumanDecisionRead(_ReadModel):
    id: str
    incident_id: str
    user_id: str
    role: str
    decision_type: HumanDecisionType
    selected_action_type: SelectedActionType | None = None
    rationale: str | None = None
    signed_at: datetime


# --- Write schemas (M2.2) ---------------------------------------------------
#
# These are intentionally NOT frozen and do NOT carry `from_attributes`:
# they describe API request bodies, not ORM rows. The `Literal[...]`
# enums catch invalid `status` / `source_type` at the schema layer
# before any DB IO happens.


class _WriteModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class InitialEventCreateRequest(_WriteModel):
    """Body for the optional `initial_event` field on incident create.

    Per ADR-004, `POST /ops/incidents` MAY create an initial event in
    the same transaction. The dedicated append endpoint
    (`POST /ops/incidents/{id}/events`, M2.5) reuses the same shape.
    """

    id: str | None = None
    event_type: str = Field(min_length=1, max_length=64)
    source_type: EventSourceType
    payload_json: dict[str, Any] | None = None


class IncidentCreateRequest(_WriteModel):
    id: str | None = None
    organization_id: str = Field(min_length=1, max_length=64)
    network_id: str | None = None
    title: str = Field(min_length=1, max_length=255)
    incident_type: str = Field(min_length=1, max_length=64)
    severity: str = Field(min_length=1, max_length=32)
    status: IncidentStatus = "OPEN"
    sla_deadline_at: datetime | None = None
    initial_event: InitialEventCreateRequest | None = None


class IncidentCreateResponse(BaseModel):
    """Response body for `POST /ops/incidents`.

    Carries the persisted incident plus the IDs of the rows the
    create operation wrote alongside it. The audit-log IDs are
    surfaced so future M2.4 / M2.7 tests can assert that exactly
    the expected audit rows landed.
    """

    model_config = ConfigDict(frozen=True)

    incident: IncidentRead
    initial_event_id: str | None = None
    audit_log_ids: list[str]


class IncidentListResponse(BaseModel):
    """Response body for `GET /ops/incidents` (M2.3).

    Carries the queue rows plus a count. Pagination is deferred —
    the v0.1 demo dataset is small (≤ 10s of incidents at a time)
    so a single-page response is acceptable. M4.1 will revisit
    this if the Operator Console queue ever needs paging.
    """

    model_config = ConfigDict(frozen=True)

    items: list[IncidentRead]
    count: int


class AuditTimelineResponse(BaseModel):
    """Response body for `GET /ops/incidents/{incident_id}/audit`
    (M2.8).

    Carries the append-only audit rows for one incident in
    chronological order (`created_at ASC`, then `id ASC` as
    tiebreaker). The audit timeline is the single source of truth
    for `audit_logs`; the M2.4 detail response deliberately
    excludes them so callers can choose whether to fetch the
    timeline alongside the detail page.

    Per `PRODUCTIZATION_BOUNDARY.md` §2.8 / §4 the audit log is
    append-only — there is no PUT/PATCH/DELETE counterpart for
    these rows. M2.10 adds DB-level enforcement via a trigger.
    """

    model_config = ConfigDict(frozen=True)

    items: list[AuditLogRead]
    count: int


class IncidentDetailResponse(BaseModel):
    """Response body for `GET /ops/incidents/{incident_id}` (M2.4).

    Carries the incident plus its event history ordered ascending by
    `received_at` (then `id` as tiebreaker). Per the M2.4 slice
    boundary this response deliberately does NOT include audit logs
    (M2.8), human decisions (M2.7), recommendations / policy
    decisions (M3), action attempts (M5), or observed outcomes
    (M5). Future slices add their own dedicated read endpoints.
    """

    model_config = ConfigDict(frozen=True)

    incident: IncidentRead
    events: list[EventRead]


class EventAppendRequest(_WriteModel):
    """Body for `POST /ops/incidents/{incident_id}/events` (M2.5).

    Same shape as `InitialEventCreateRequest` (used inline by the
    create-incident path). The two are kept distinct so M2.5 can
    evolve the dedicated append endpoint independently if a future
    importer (M6.3 / M6.4) needs a different surface.
    """

    id: str | None = None
    event_type: str = Field(min_length=1, max_length=64)
    source_type: EventSourceType
    payload_json: dict[str, Any] | None = None


class EventAppendResponse(BaseModel):
    """Response body for `POST /ops/incidents/{incident_id}/events`."""

    model_config = ConfigDict(frozen=True)

    event: EventRead
    audit_log_id: str


class IncidentStatusTransitionRequest(_WriteModel):
    """Body for `POST /ops/incidents/{incident_id}/status-transition`
    (M2.6).

    `target_status` is constrained to the existing `IncidentStatus`
    Literal so invalid values fail at the schema layer with 422
    before any DB IO. The legal transition graph
    (`services/incidents.ALLOWED_INCIDENT_TRANSITIONS`) is enforced
    by the service and surfaces as 409 for illegal transitions.
    `reason` is optional but, when supplied, lands in the audit
    row's `after_json.reason`.
    """

    target_status: IncidentStatus
    reason: str | None = None


class IncidentStatusTransitionResponse(BaseModel):
    """Response body for the status-transition endpoint."""

    model_config = ConfigDict(frozen=True)

    incident: IncidentRead
    audit_log_id: str


class HumanDecisionCreateRequest(_WriteModel):
    """Body for `POST /ops/incidents/{incident_id}/human-decision`
    (M2.7).

    Demo identity (the signing user) comes from the
    `X-Demo-User-Email` header — see `api/dependencies.resolve_demo_user`.
    Per RFC §6.4 service-layer rules, REJECT and OVERRIDE require a
    non-empty `rationale`; APPROVE and REQUEST_MORE_INFO may omit it.
    The service raises `ConflictError` (-> 409) if the rule is
    violated. Schema-level Literal types catch invalid
    `decision_type` / `selected_action_type` with 422.
    """

    id: str | None = None
    decision_type: HumanDecisionType
    selected_action_type: SelectedActionType | None = None
    rationale: str | None = None


class HumanDecisionCreateResponse(BaseModel):
    """Response body for the human-decision endpoint."""

    model_config = ConfigDict(frozen=True)

    human_decision: HumanDecisionRead
    audit_log_id: str
