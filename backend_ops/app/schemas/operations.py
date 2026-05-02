"""Pydantic v2 read schemas for the initial operations tables.

Per ADR-003, schemas are independent of SQLAlchemy models. This module
MUST NOT import from `backend_ops.app.models.*` or any SQLAlchemy
class. The string `Literal[...]` enums mirror the model-level CHECK
constraints; the duplication is intentional — the constraint guards
the DB, the literal guards the API.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict

IncidentStatus = Literal[
    "OPEN", "WAITING_HUMAN", "ACTION_SUBMITTED", "RESOLVED", "CLOSED"
]
EventSourceType = Literal["CSV", "WEBHOOK", "MANUAL", "MOCK_CONNECTOR"]
AuditActorType = Literal["SYSTEM", "USER", "CONNECTOR"]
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
    id: str
    incident_id: str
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
