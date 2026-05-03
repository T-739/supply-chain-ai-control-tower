"""Pydantic v2 schemas for the M3.4 stockout rules kernel.

Kept in a dedicated module (not `schemas/recommendations.py`) so that
the kernel input / output shapes are kept apart from the API
response shapes shipped in M3.1b. The API response side
(`RecommendationRead`, `PolicyDecisionRead`, `RunRecommendationResponse`)
is concerned with the persisted row + the policy gate decision; the
kernel side (this module) is concerned with the **draft** that the
M3.6 service will turn into a row.

A draft does NOT carry:

- DB ids (the M3.6 service generates `recommendations.id`);
- `created_at` (DB server default);
- a `PolicyDecision` (M3.5 owns the policy gate);
- `policy_version` (the policy gate writes it);
- action execution status / observed outcome fields (M5).

The schemas below use `extra="forbid"` so a typo or rogue caller
cannot smuggle extra keys into the kernel boundary, and `frozen=True`
on the draft so the kernel's output is unambiguously immutable from
the moment it is produced.
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from backend_ops.app.schemas.recommendations import GovernanceTruth, RiskLevel

# Re-exported for convenience so the kernel's callers don't have to
# import from two places.
__all__ = [
    "StockoutRecommendationInput",
    "StockoutRecommendationDraft",
    "GovernanceTruth",
    "RiskLevel",
]


class StockoutRecommendationInput(BaseModel):
    """Inputs to the M3.4 stockout rules kernel.

    The kernel reads this struct and nothing else — no DB, no env,
    no clock, no LLM. The M3.6 service will populate this struct
    from the live `Incident` (and, post-M6, from the configurable
    twin's inventory / SLA / cost context). For M3.4 the struct
    stands on its own.

    Severity mirrors the closed `RiskLevel` Literal so that callers
    cannot pass an open-vocabulary severity into the kernel.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    incident_id: str = Field(min_length=1, max_length=64)
    severity: Literal["LOW", "MEDIUM", "HIGH"]
    stockout_units: int = Field(ge=0)
    affected_order_count: int = Field(default=0, ge=0)
    sla_hours_remaining: float | None = None
    has_alternate_warehouse: bool = False
    transfer_eta_hours: float | None = None
    expedite_available: bool = True
    expedite_eta_hours: float | None = None
    estimated_transfer_cost: float | None = None
    estimated_expedite_cost: float | None = None
    estimated_compensation_cost: float | None = None
    revenue_at_risk: float | None = None
    evidence_refs: list[str] = Field(default_factory=list)


class StockoutRecommendationDraft(BaseModel):
    """Output of the M3.4 stockout rules kernel.

    A *draft* — not a persisted row. The M3.6 service will combine
    this with a generated id, an FK to the `Incident`, and the M3.5
    `PolicyDecision` to construct the final `Recommendation` row.
    The four JSON-shaped fields below correspond 1:1 with the four
    JSONB columns on `recommendations` (see `M3_2_FIELD_MAPPING.md`
    §2): `governance_truth_json`, `operations_output_json`,
    `cost_output_json`, `retrieval_evidence_json`.

    Fields deliberately absent from the draft:

    - `id`, `incident_id`, `created_at`, `policy_version` — owned by
      the M3.6 service / DB.
    - `policy_decision`, `route`, `risk_level` (as a top-level field) —
      owned by the M3.5 policy gate. The kernel exposes the risk
      classification only via `governance_truth.risk_level`.
    - any execution / outcome field — those belong to M5.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    governance_truth: GovernanceTruth
    operations_output_json: dict[str, Any]
    cost_output_json: dict[str, Any]
    retrieval_evidence_json: dict[str, Any]
    model_version: str = Field(min_length=1, max_length=64)
