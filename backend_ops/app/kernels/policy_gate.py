"""M3.5 stockout policy gate — deterministic, rules-first.

Per the M3.1a contract §4 ("EffectiveDecision" row) the policy gate
maps a stockout recommendation into one of two routes:

- `AUTO_EXECUTE` — the policy permits acting on the recommendation
  without human signature. (Note: M3 does not actually execute
  anything; execution is M5. `AUTO_EXECUTE` here means "the gate did
  not require human signature".)
- `HUMAN_REQUIRED` — a human signature is required before action.

The gate is pure: same input → same output, no DB, no clock, no
network. Live in `kernels/` (not `services/`) to mirror the M3.4
stockout rules kernel and to keep the rules-first product layer free
of persistence concerns.

Routing priority (top match wins):

1. HIGH risk → `HUMAN_REQUIRED`, reason `HIGH_SEVERITY`.
2. SLA risk (`sla_hours_remaining <= 6`) → `HUMAN_REQUIRED`, reason
   `SLA_RISK`.
3. Cost risk (`selected_estimated_cost >= 500`) →
   `HUMAN_REQUIRED`, reason `COST_RISK`.
4. No feasible action with unresolved stockout
   (`has_feasible_action is False and stockout_units > 0`) →
   `HUMAN_REQUIRED`, reason `NO_FEASIBLE_ACTION`. Without this rule
   the M3.4 kernel's `NO_ACTION` fallback for "stockout exists but
   no feasible action" would silently AUTO_EXECUTE a no-op while a
   real stockout sits open.
5. Otherwise → `AUTO_EXECUTE`, reason `WITHIN_AUTO_THRESHOLD`.

Priority matters: HIGH risk + cost risk routes as `HIGH_SEVERITY`,
not `COST_RISK`. The matching tests in
`backend_ops/tests/test_policy_gate_kernel_m3.py` lock every priority
edge.
"""

from __future__ import annotations

from typing import Any

from backend_ops.app.core.recommendation_constants import (
    POLICY_REASON_COST_RISK,
    POLICY_REASON_HIGH_SEVERITY,
    POLICY_REASON_NO_FEASIBLE_ACTION,
    POLICY_REASON_SLA_RISK,
    POLICY_REASON_WITHIN_AUTO_THRESHOLD,
    POLICY_ROUTE_AUTO_EXECUTE,
    POLICY_ROUTE_HUMAN_REQUIRED,
    RISK_LEVEL_HIGH,
    STOCKOUT_ACTION_NO_ACTION,
    STOCKOUT_COST_RISK_THRESHOLD,
    STOCKOUT_POLICY_SLA_RISK_HOURS,
    STOCKOUT_POLICY_VERSION,
)
from backend_ops.app.schemas.policy_gate import (
    PolicyGateDecision,
    StockoutPolicyGateInput,
)
from backend_ops.app.schemas.recommendation_kernel import (
    StockoutRecommendationDraft,
)


def route_stockout_policy(
    input_: StockoutPolicyGateInput,
) -> PolicyGateDecision:
    """Apply the closed routing rules to the input.

    Returns a `PolicyGateDecision`. The decision's `policy_version`
    mirrors the input's `policy_version` so a downstream audit reader
    can verify the gate ran under the policy version recorded on the
    matching `recommendations` row.
    """

    if input_.risk_level == RISK_LEVEL_HIGH:
        return PolicyGateDecision(
            route=POLICY_ROUTE_HUMAN_REQUIRED,
            risk_level=input_.risk_level,
            reason_code=POLICY_REASON_HIGH_SEVERITY,
            policy_version=input_.policy_version,
            decision_basis={"risk_level": input_.risk_level},
        )

    if (
        input_.sla_hours_remaining is not None
        and input_.sla_hours_remaining <= STOCKOUT_POLICY_SLA_RISK_HOURS
    ):
        return PolicyGateDecision(
            route=POLICY_ROUTE_HUMAN_REQUIRED,
            risk_level=input_.risk_level,
            reason_code=POLICY_REASON_SLA_RISK,
            policy_version=input_.policy_version,
            decision_basis={
                "sla_hours_remaining": input_.sla_hours_remaining,
                "sla_threshold_hours": STOCKOUT_POLICY_SLA_RISK_HOURS,
            },
        )

    if (
        input_.selected_estimated_cost is not None
        and input_.selected_estimated_cost >= STOCKOUT_COST_RISK_THRESHOLD
    ):
        return PolicyGateDecision(
            route=POLICY_ROUTE_HUMAN_REQUIRED,
            risk_level=input_.risk_level,
            reason_code=POLICY_REASON_COST_RISK,
            policy_version=input_.policy_version,
            decision_basis={
                "selected_estimated_cost": input_.selected_estimated_cost,
                "cost_threshold": STOCKOUT_COST_RISK_THRESHOLD,
            },
        )

    if not input_.has_feasible_action and input_.stockout_units > 0:
        return PolicyGateDecision(
            route=POLICY_ROUTE_HUMAN_REQUIRED,
            risk_level=input_.risk_level,
            reason_code=POLICY_REASON_NO_FEASIBLE_ACTION,
            policy_version=input_.policy_version,
            decision_basis={
                "has_feasible_action": False,
                "stockout_units": input_.stockout_units,
                "recommended_action": input_.recommended_action,
            },
        )

    return PolicyGateDecision(
        route=POLICY_ROUTE_AUTO_EXECUTE,
        risk_level=input_.risk_level,
        reason_code=POLICY_REASON_WITHIN_AUTO_THRESHOLD,
        policy_version=input_.policy_version,
        decision_basis={
            "risk_level": input_.risk_level,
            "recommended_action": input_.recommended_action,
        },
    )


def _read_int(d: dict[str, Any], key: str, default: int = 0) -> int:
    value = d.get(key, default)
    return int(value) if value is not None else default


def _read_optional_float(
    d: dict[str, Any], key: str
) -> float | None:
    value = d.get(key)
    if value is None:
        return None
    return float(value)


def build_stockout_policy_input_from_draft(
    draft: StockoutRecommendationDraft,
    *,
    incident_id: str,
    sla_hours_remaining: float | None = None,
) -> StockoutPolicyGateInput:
    """Pure adapter from a kernel draft to the policy gate input.

    Reads only fields the M3.4 kernel guarantees to emit
    (`governance_truth.risk_level` / `recommended_action` /
    `governance_version` are typed; the JSON dict keys are pinned
    by `recommend_for_stockout` and locked by
    `test_stockout_rules_kernel_m3.py`). Does not mutate the draft;
    does not touch the DB; does not generate ids.

    `has_feasible_action` is derived deterministically: `False` only
    when the kernel selected `NO_ACTION` while a stockout exists
    (`stockout_units > 0`). Otherwise `True` — including the
    intentional "zero stockout → NO_ACTION" path, which is a feasible
    action (the no-op is the right answer).
    """

    ops = draft.operations_output_json
    cost = draft.cost_output_json

    stockout_units = _read_int(ops, "stockout_units")
    affected_order_count = _read_int(ops, "affected_order_count")
    rationale_code = str(ops.get("rationale_code", ""))
    selected_estimated_cost = _read_optional_float(
        cost, "selected_estimated_cost"
    )

    recommended_action = draft.governance_truth.recommended_action
    has_feasible_action = not (
        recommended_action == STOCKOUT_ACTION_NO_ACTION
        and stockout_units > 0
    )

    return StockoutPolicyGateInput(
        incident_id=incident_id,
        risk_level=draft.governance_truth.risk_level,
        recommended_action=recommended_action,
        rationale_code=rationale_code,
        selected_estimated_cost=selected_estimated_cost,
        sla_hours_remaining=sla_hours_remaining,
        stockout_units=stockout_units,
        affected_order_count=affected_order_count,
        has_feasible_action=has_feasible_action,
        model_version=draft.model_version,
        policy_version=STOCKOUT_POLICY_VERSION,
    )
