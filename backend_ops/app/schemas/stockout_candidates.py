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

- a future M6.6 incident-generation slice can validate the closed
  shape via `StockoutCandidateRead.model_validate(...)` before
  lifting a candidate into an `incidents` row;
- a future API slice (read-only) can return
  `ListStockoutCandidatesResponse` directly without re-defining
  the shape.

M6.5 is route-free, so neither shape is exposed over HTTP yet. The
schema lives now so the contract is auditable today.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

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
