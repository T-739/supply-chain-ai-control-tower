"""Pydantic v2 read schemas for the M6.5 stockout candidate detector.

Per ADR-003, schemas are independent of SQLAlchemy models. This
module MUST NOT import from `backend_ops.app.models.*` or any
SQLAlchemy class. Closed-vocabulary string values are encoded as
`Literal[...]` so a typo in a future caller fails at the schema
layer rather than producing silent garbage.

The matching service module
(`backend_ops/app/services/stockout_candidates.py`) returns
plain `StockoutCandidate` dataclass instances; these read shapes
exist so that:

- the M6.6 incident-generation service can validate the closed
  shape via `StockoutCandidateRead.model_validate(...)` before
  lifting a candidate into an `incidents` row;
- a future API slice (read-only) can return
  `ListStockoutCandidatesResponse` directly without re-defining
  the shape.

M6.5 was route-free; M6.6 remains route-free. The
`GeneratedStockoutIncidentRead` shape below is the future-route
contract — exposed today as a service-tests fixture and ready
for the slice that wraps M6.6 in an HTTP endpoint.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from backend_ops.app.schemas.operations import IncidentRead

# --- Closed Literals ------------------------------------------------------
#
# Mirror the plain-string constants in
# `services/stockout_candidates.py`. Tests assert the two stay in
# lockstep so a future drift fails loudly.

StockoutCandidateSeverityHint = Literal["HIGH", "MEDIUM"]
StockoutCandidateReasonCode = Literal["INVENTORY_BELOW_REORDER_POINT"]


class StockoutCandidateRead(BaseModel):
    """Closed-shape read for one stockout candidate.

    Detector rule: an inventory row is a candidate when
    `quantity_on_hand <= reorder_point`. Rows whose `reorder_point`
    is NULL are not candidates.

    Numeric fields are non-negative both at the schema layer
    (`Field(ge=0)`) and at the DB layer (M6.1 CHECK constraints).
    `safety_stock` is nullable when the inventory row does not have
    one configured.
    """

    model_config = ConfigDict(
        from_attributes=True, frozen=True, extra="forbid"
    )

    candidate_id: str = Field(min_length=1, max_length=255)
    network_id: str = Field(min_length=1, max_length=64)
    warehouse_id: str = Field(min_length=1, max_length=64)
    sku: str = Field(min_length=1, max_length=64)
    quantity_on_hand: float = Field(ge=0)
    reorder_point: float = Field(ge=0)
    safety_stock: float | None = Field(default=None, ge=0)
    shortage_units: float = Field(ge=0)
    severity_hint: StockoutCandidateSeverityHint
    reason_code: StockoutCandidateReasonCode


class ListStockoutCandidatesResponse(BaseModel):
    """Closed-shape list response for a future read route.

    M6.5 is route-free; this response model exists so the contract
    is pinned today and a future API slice can adopt it without
    re-deriving the shape.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    network_id: str = Field(min_length=1, max_length=64)
    candidates: list[StockoutCandidateRead]
    count: int = Field(ge=0)


# --- M6.6 — generation result shape -----------------------------------------
#
# `GeneratedStockoutIncidentRead` is the closed shape a future
# `POST /ops/networks/{network_id}/stockout-incidents/from-candidate/{candidate_id}`
# route would return. The service in
# `backend_ops/app/services/stockout_generation.py` returns the
# matching ORM rows + ids today; this read shape exists so that:
#
# - service tests can validate the round-trip closed shape via
#   `GeneratedStockoutIncidentRead.model_validate(result)`;
# - the future route slice can adopt it without re-deriving.
#
# `audit_event_name` is locked to the closed Literal
# `"incident.generated_from_stockout_candidate"` so a future
# refactor that quietly renames the audit event fails at the
# schema layer.

GeneratedStockoutIncidentAuditEventName = Literal[
    "incident.generated_from_stockout_candidate"
]


class GeneratedStockoutIncidentRead(BaseModel):
    """Closed shape returned by the M6.6 generation service.

    Carries the generated incident plus the deterministic ids of
    the matching event + audit row. The seeded candidate id is
    included for traceability — the audit row's `after_json` also
    carries it.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    incident: IncidentRead
    event_id: str = Field(min_length=1, max_length=64)
    candidate_id: str = Field(min_length=1, max_length=255)
    audit_log_id: str = Field(min_length=1, max_length=64)
    audit_event_name: GeneratedStockoutIncidentAuditEventName = (
        "incident.generated_from_stockout_candidate"
    )


# --- M6.7 — operator-triggered generation route -----------------------------
#
# Pydantic v2 request body for
# `POST /ops/networks/{network_id}/stockout-incidents`. The route
# wraps the existing M6.6 service; this schema rejects any field
# the operator must not be allowed to control.


class GenerateStockoutIncidentRequest(BaseModel):
    """Body for `POST /ops/networks/{network_id}/stockout-incidents`.

    Closed-input rules:

    - `candidate_id` non-empty, length-bounded (matches the M6.5
      `stockout_candidate_<network>_<warehouse>_<sku>` shape).
    - `extra="forbid"` rejects every other key with 422 — including
      `incident_id`, `event_id`, `audit_log_id`, `organization_id`,
      `network_id` (the path parameter is the source of truth),
      and any L1 / LLM key (`oracle_truth_id`, `case_id`,
      `evaluation_id`, `llm_response`, `chain_of_thought`,
      `prompt`).
    """

    model_config = ConfigDict(extra="forbid")

    candidate_id: str = Field(min_length=1, max_length=255)


class GenerateStockoutIncidentResponse(BaseModel):
    """201 response for `POST /ops/networks/{network_id}/stockout-incidents`.

    Shape mirrors `GeneratedStockoutIncidentRead` plus a redundant
    `network_id` so a callsite can check that the path param round-
    trips into the response without inspecting `incident.network_id`.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    network_id: str = Field(min_length=1, max_length=64)
    incident: IncidentRead
    event_id: str = Field(min_length=1, max_length=64)
    candidate_id: str = Field(min_length=1, max_length=255)
    audit_log_id: str = Field(min_length=1, max_length=64)
    audit_event_name: GeneratedStockoutIncidentAuditEventName = (
        "incident.generated_from_stockout_candidate"
    )
