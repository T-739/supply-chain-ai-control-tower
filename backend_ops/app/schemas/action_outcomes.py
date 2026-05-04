"""Pydantic v2 read schemas for the M5.1a action / outcome tables.

Per ADR-003, schemas are independent of SQLAlchemy models. This module
MUST NOT import from `backend_ops.app.models.*` or any SQLAlchemy
class. The string `Literal[...]` enums mirror the model-level CHECK
constraints; the duplication is intentional — the constraint guards
the DB, the literal guards the API.

Read schemas only. Create / write request schemas (and the matching
write endpoints) are intentionally **not** introduced in this slice:

- `POST /ops/incidents/{id}/execute-action` is owned by M5.3.
- `POST /ops/incidents/{id}/record-outcome` is owned by M5.5.
- `outcome_status` is intentionally typed as a free-form `str`. The
  closed vocabulary is deferred to the M5.5 endpoint validation
  layer; no Literal / enum is introduced here because the project
  does not already carry a product-wide outcome-status vocabulary.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

ActionAttemptType = Literal["EXPEDITE", "TRANSFER", "COMPENSATE", "NO_ACTION"]
ActionAttemptStatus = Literal["PENDING", "EXECUTED", "FAILED", "CANCELLED"]


class _ReadModel(BaseModel):
    model_config = ConfigDict(from_attributes=True, frozen=True)


class ActionAttemptRead(_ReadModel):
    """Read-shape for a persisted `action_attempts` row.

    Field-for-field with RFC §10.4 `action_attempts`. `response_payload_json`
    and `completed_at` are nullable because PENDING attempts have not
    yet produced a response or a completion timestamp.
    """

    id: str
    incident_id: str
    action_type: ActionAttemptType
    status: ActionAttemptStatus
    request_payload_json: dict[str, Any]
    response_payload_json: dict[str, Any] | None = None
    created_at: datetime
    completed_at: datetime | None = None


class ObservedOutcomeRead(_ReadModel):
    """Read-shape for a persisted `observed_outcomes` row.

    Field-for-field with RFC §10.4 `observed_outcomes`. `cost_actual`
    and `delay_hours` are constrained to be non-negative both at the
    schema layer (`Field(ge=0)`) and at the DB layer
    (`ck_observed_outcomes_*_non_negative` CHECK constraints).

    `outcome_status` is a free-form string in M5.1a. The closed
    vocabulary will be locked at the M5.5 endpoint layer; this read
    schema deliberately does not pin a Literal so M5.5 can choose
    the vocabulary without churning the read shape.
    """

    id: str
    incident_id: str
    action_attempt_id: str
    cost_actual: float = Field(ge=0)
    sla_preserved: bool
    delay_hours: float = Field(ge=0)
    customer_impact: str | None = None
    outcome_status: str = Field(min_length=1, max_length=64)
    recorded_at: datetime
