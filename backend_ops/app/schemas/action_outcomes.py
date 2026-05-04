"""Pydantic v2 read + response schemas for the M5 action / outcome surface.

Per ADR-003, schemas are independent of SQLAlchemy models. This module
MUST NOT import from `backend_ops.app.models.*` or any SQLAlchemy
class. The string `Literal[...]` enums mirror the model-level CHECK
constraints; the duplication is intentional — the constraint guards
the DB, the literal guards the API.

Sections:

- M5.1a: ORM-row read schemas (`ActionAttemptRead`,
  `ObservedOutcomeRead`).
- M5.4.2: response shape for
  `POST /ops/incidents/{incident_id}/execute-action`
  (`PreconditionRead`, `SimulationRead`,
  `ExecuteActionResponse`). The M5.4.2 endpoint is the only
  place those response shapes are consumed; the matching M5.5
  record-outcome endpoint is still deferred.

`outcome_status` remains a free-form `str` in M5.1a; the closed
vocabulary is owned by the M5.5 endpoint and is not locked here.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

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


# --- M5.4.2 response shapes ------------------------------------------------
#
# These mirror the `ExecuteActionResult` dataclass from
# `services.action_execution`. They are response-only — the route
# does not accept a request body in M5.4.2 (the operator's intent is
# encoded by the existing `human_decisions.selected_action_type` row,
# or by `recommendations.governance_truth_json["recommended_action"]`
# on the AUTO_EXECUTE path).
#
# `extra="forbid"` keeps the closed shape honest: a stray
# `chain_of_thought`, `prompt`, or `llm_response` key on the dataclass
# side would fail Pydantic validation here.


PolicyRoute = Literal["AUTO_EXECUTE", "HUMAN_REQUIRED"]
ExecutionDecisionSource = Literal["NONE", "POLICY_ROUTE", "HUMAN_DECISION"]
HumanDecisionType = Literal[
    "APPROVE", "REJECT", "OVERRIDE", "REQUEST_MORE_INFO"
]


class PreconditionRead(_ReadModel):
    """Wire shape for the M5.2 precondition contract result.

    Mirrors `ExecutionPreconditionResult` field-for-field. The
    decision-source vocabulary is closed here (`Literal[...]`)
    so the API contract surfaces the full closed set at the schema
    layer.
    """

    model_config = ConfigDict(
        from_attributes=True, frozen=True, extra="forbid"
    )

    allowed: bool
    reason_code: str = Field(min_length=1, max_length=64)
    policy_route: PolicyRoute | None = None
    policy_decision_id: str | None = None
    human_decision_id: str | None = None
    human_decision_type: HumanDecisionType | None = None
    decision_source: ExecutionDecisionSource


class SimulationRead(_ReadModel):
    """Wire shape for the M5.3 simulator result.

    Mirrors `StockoutSimulationResult` field-for-field. `status`
    is the closed M5.4.1 / M5.3 subset of the M5.1a
    `action_attempts.status` vocabulary — the simulator only ever
    emits `EXECUTED` or `FAILED`. PENDING / CANCELLED are M5.4.2 /
    M5.6 lifecycle states owned outside the simulator and so are
    deliberately excluded here.
    """

    model_config = ConfigDict(
        from_attributes=True, frozen=True, extra="forbid"
    )

    incident_id: str
    incident_type: str = Field(min_length=1, max_length=64)
    action_type: str = Field(min_length=1, max_length=64)
    status: Literal["EXECUTED", "FAILED"]
    request_payload_json: dict[str, Any]
    response_payload_json: dict[str, Any]
    outcome_candidate_json: dict[str, Any] | None = None
    reason_code: str = Field(min_length=1, max_length=64)
    simulator_version: str = Field(min_length=1, max_length=64)


class ExecuteActionResponse(BaseModel):
    """Response body for `POST /ops/incidents/{incident_id}/execute-action`
    (M5.4.2).

    Shape:

    - `action_attempt`  — the `action_attempts` row that was inserted.
    - `audit_event_name` — closed literal `"action.execution.attempted"`.
    - `audit_log_id`    — id of the matching `audit_logs` row.
    - `precondition`    — the M5.2 verdict that authorised execution.
    - `simulation`      — the M5.3 simulator output. The simulator's
      `outcome_candidate_json` is surfaced here as a *candidate*; it
      is **not** an `ObservedOutcome` and the M5.4.2 route does NOT
      persist it. `observed_outcomes` writes are owned by M5.5.

    Deliberately omits any `observed_outcome_id`, `llm_call_log_id`,
    `chain_of_thought`, `reasoning`, `prompt`, or `llm_response`
    field. `extra="forbid"` rejects stray keys at the schema layer.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    action_attempt: ActionAttemptRead
    audit_event_name: Literal["action.execution.attempted"]
    audit_log_id: str
    precondition: PreconditionRead
    simulation: SimulationRead


# --- M5.5.2 request + response shapes -------------------------------------
#
# Mirror the `RecordOutcomeResult` dataclass from
# `services.outcome_recording` plus the inputs accepted by
# `record_observed_outcome_for_action_attempt`. Schema-layer
# validation catches negative numerics and empty / whitespace
# `outcome_status` with 422 *before* the request reaches the
# service; the service still re-checks defensively because non-HTTP
# callers may supply hand-built inputs.
#
# `extra="forbid"` rejects `oracle_truth_id`, `case_id`,
# `evaluation_id`, `llm_call_log_id`, `chain_of_thought`,
# `reasoning`, `prompt`, `llm_response`, etc. at the schema layer.


class _WriteModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class RecordOutcomeRequest(_WriteModel):
    """Body for `POST /ops/incidents/{incident_id}/record-outcome`
    (M5.5.2).

    Per `M5_5_OUTCOME_RECORDING_SERVICE_CONTRACT.md` §5 the
    closed-input rules are:

    - `cost_actual >= 0` (Field(ge=0))
    - `delay_hours >= 0` (Field(ge=0))
    - `outcome_status` non-empty after stripping
      (Field(min_length=1, max_length=64) catches empty; a
      Pydantic `field_validator` rejects whitespace-only).
    - `sla_preserved` is a `bool`. Pydantic v2's strict-bool default
      already rejects "yes"/"no" strings here.

    No `oracle_truth_id`, `case_id`, `evaluation_id`,
    `llm_call_log_id`, `chain_of_thought`, `reasoning`, `prompt`,
    or `llm_response` field is accepted — `extra="forbid"` makes a
    stray key fail with 422.
    """

    action_attempt_id: str = Field(min_length=1, max_length=64)
    cost_actual: float = Field(ge=0)
    sla_preserved: bool
    delay_hours: float = Field(ge=0)
    customer_impact: str | None = Field(
        default=None, max_length=255
    )
    outcome_status: str = Field(min_length=1, max_length=64)

    @field_validator("outcome_status")
    @classmethod
    def _outcome_status_not_blank(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("outcome_status must not be blank")
        return v


class RecordOutcomeResponse(BaseModel):
    """Response body for `POST /ops/incidents/{incident_id}/record-outcome`
    (M5.5.2).

    Shape:

    - `observed_outcome` — the `observed_outcomes` row that was
      inserted (M5.1a `ObservedOutcomeRead`).
    - `audit_event_name` — closed literal `"outcome.observed.recorded"`.
    - `audit_log_id`    — id of the matching `audit_logs` row.

    Deliberately omits any `oracle_truth_id`, `case_id`,
    `evaluation_id`, `llm_call_log_id`, `chain_of_thought`,
    `reasoning`, `prompt`, or `llm_response` field.
    `ObservedOutcome` is operational evidence and **never** an
    `OracleTruth` (RFC §15.3 #3,
    `PRODUCTIZATION_BOUNDARY.md` §2.4 / §2.7).
    `extra="forbid"` rejects stray keys at the schema layer.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    observed_outcome: ObservedOutcomeRead
    audit_event_name: Literal["outcome.observed.recorded"]
    audit_log_id: str
