"""Pydantic v2 schemas for the M3.5 policy gate kernel.

Two schemas:

- `StockoutPolicyGateInput` — what the policy gate consumes. The M3.6
  service will build this from the M3.4 kernel draft + live incident
  context (currently just `incident_id` and the optional incident-side
  `sla_hours_remaining`). The schema is `extra="forbid"` and
  `frozen=True` so a typo or rogue caller cannot smuggle extra fields
  into the gate.
- `PolicyGateDecision` — what the policy gate emits. A pure kernel
  output, **not a DB row**: no id, no `recommendation_id`, no
  `incident_id`, no `created_at`, no audit fields, no execution /
  outcome fields. The M3.6 service will combine the decision with
  the run-pair ids when persisting the `policy_decisions` row.

Closed-vocabulary fields use `Literal[...]` mirroring the constants
in `backend_ops.app.core.recommendation_constants` so the kernel and
the DB CHECK constraints (M3.2) cannot drift.
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from backend_ops.app.core.recommendation_constants import (
    STOCKOUT_POLICY_VERSION,
)
from backend_ops.app.schemas.recommendations import PolicyRoute, RiskLevel

__all__ = [
    "StockoutPolicyGateInput",
    "PolicyGateDecision",
    "PolicyReasonCode",
    "StockoutAction",
]

PolicyReasonCode = Literal[
    "HIGH_SEVERITY",
    "SLA_RISK",
    "COST_RISK",
    "NO_FEASIBLE_ACTION",
    "WITHIN_AUTO_THRESHOLD",
]

StockoutAction = Literal["EXPEDITE", "TRANSFER", "COMPENSATE", "NO_ACTION"]


class StockoutPolicyGateInput(BaseModel):
    """Inputs to the M3.5 stockout policy gate.

    The gate reads this struct and nothing else — no DB, no env, no
    clock, no LLM. `incident_id` is carried so the future service
    layer can build the matching `policy_decisions.incident_id` from
    the same input that drove the gate; the gate itself does not use
    `incident_id` for routing logic.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    incident_id: str = Field(min_length=1, max_length=64)
    risk_level: RiskLevel
    recommended_action: StockoutAction
    rationale_code: str = Field(min_length=1, max_length=64)
    selected_estimated_cost: float | None = None
    sla_hours_remaining: float | None = None
    stockout_units: int = Field(default=0, ge=0)
    affected_order_count: int = Field(default=0, ge=0)
    has_feasible_action: bool = True
    model_version: str = Field(min_length=1, max_length=64)
    policy_version: str = Field(
        default=STOCKOUT_POLICY_VERSION, min_length=1, max_length=64
    )


class PolicyGateDecision(BaseModel):
    """Output of the M3.5 stockout policy gate.

    A *decision* — not a persisted row. The M3.6 service will combine
    this with a generated id, `incident_id`, and `recommendation_id`
    to construct the final `policy_decisions` row.

    Fields deliberately absent from the decision:

    - `id`, `incident_id`, `recommendation_id`, `created_at` —
      owned by the M3.6 service / DB.
    - any audit / execution / outcome field — those belong to M5
      (and audit_logs is owned by the audit service).

    `decision_basis` is a deterministic free-form dict the gate uses
    to surface the inputs that triggered the matched rule
    (e.g. `{"sla_hours_remaining": 4.0}` for the SLA_RISK branch).
    Keeping it inside `PolicyGateDecision` rather than echoing the
    full input keeps the audit `after_json` for `recommendation.run`
    small.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    route: PolicyRoute
    risk_level: RiskLevel
    reason_code: PolicyReasonCode
    policy_version: str = Field(min_length=1, max_length=64)
    decision_basis: dict[str, Any] = Field(default_factory=dict)
