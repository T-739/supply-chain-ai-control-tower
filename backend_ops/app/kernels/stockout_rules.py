"""M3.4 stockout rules kernel — deterministic, rules-first.

Per ADR-006 the first product recommendation kernel is rules-first
(no LLM, no Path B/C runtime). This module is pure: it consumes a
`StockoutRecommendationInput` and returns a
`StockoutRecommendationDraft`. The M3.6 service will combine the
draft with the M3.5 policy gate decision and persist a row.

Three small helpers, all deterministic:

- `classify_risk(input)` — closed risk vocabulary
  (`LOW` / `MEDIUM` / `HIGH`).
- `select_action(input, risk)` — closed action vocabulary
  (`EXPEDITE` / `TRANSFER` / `COMPENSATE` / `NO_ACTION`).
- `recommend_for_stockout(input)` — composes the above and emits a
  full `StockoutRecommendationDraft` whose four JSON dicts will land
  in the matching JSONB columns of the `recommendations` row.

Risk thresholds and selector edge cases are documented inline; the
matching tests in
`backend_ops/tests/test_stockout_rules_kernel_m3.py` lock every
threshold so the kernel cannot drift silently.
"""

from __future__ import annotations

from typing import Any, Literal

from backend_ops.app.core.recommendation_constants import (
    RISK_LEVEL_HIGH,
    RISK_LEVEL_LOW,
    RISK_LEVEL_MEDIUM,
    STOCKOUT_ACTION_COMPENSATE,
    STOCKOUT_ACTION_EXPEDITE,
    STOCKOUT_ACTION_NO_ACTION,
    STOCKOUT_ACTION_TRANSFER,
    STOCKOUT_DEFAULT_COMPENSATE_COST,
    STOCKOUT_DEFAULT_EXPEDITE_COST,
    STOCKOUT_DEFAULT_NO_ACTION_COST,
    STOCKOUT_DEFAULT_TRANSFER_COST,
    STOCKOUT_EVIDENCE_REF_AFFECTED_ORDERS,
    STOCKOUT_EVIDENCE_REF_ALTERNATE_WAREHOUSE,
    STOCKOUT_EVIDENCE_REF_COST_ESTIMATE,
    STOCKOUT_EVIDENCE_REF_EXPEDITE_AVAILABLE,
    STOCKOUT_EVIDENCE_REF_REVENUE_AT_RISK,
    STOCKOUT_EVIDENCE_REF_SLA_HOURS_REMAINING,
    STOCKOUT_EVIDENCE_REF_STOCKOUT_UNITS,
    STOCKOUT_RATIONALE_COMPENSATE_FALLBACK,
    STOCKOUT_RATIONALE_EXPEDITE_FEASIBLE,
    STOCKOUT_RATIONALE_LOWER_COST_EXPEDITE,
    STOCKOUT_RATIONALE_LOWER_COST_TRANSFER,
    STOCKOUT_RATIONALE_NO_ACTION_FALLBACK,
    STOCKOUT_RATIONALE_NO_STOCKOUT,
    STOCKOUT_RATIONALE_TRANSFER_FEASIBLE,
    STOCKOUT_RECOMMENDED_CANDIDATE_TYPE,
    STOCKOUT_RETRIEVAL_MODE_RULES_ONLY,
    STOCKOUT_RULES_MODEL_VERSION,
)
from backend_ops.app.schemas.recommendation_kernel import (
    GovernanceTruth,
    StockoutRecommendationDraft,
    StockoutRecommendationInput,
)

RiskLevel = Literal["LOW", "MEDIUM", "HIGH"]
StockoutAction = Literal["EXPEDITE", "TRANSFER", "COMPENSATE", "NO_ACTION"]

# --- Risk thresholds (single source of truth) ------------------------------
#
# Threshold values are constants so a future change has one obvious
# place to land and the matching test asserts the exact value. Every
# threshold here is documented in the prompt; do NOT silently move
# them.

_HIGH_RISK_SLA_HOURS = 6.0
_HIGH_RISK_STOCKOUT_UNITS = 50
_HIGH_RISK_AFFECTED_ORDERS = 20
_HIGH_RISK_REVENUE_AT_RISK = 5000.0

_MEDIUM_RISK_SLA_HOURS = 24.0


def classify_risk(input_: StockoutRecommendationInput) -> RiskLevel:
    """Closed-vocabulary risk classification.

    The thresholds match the kernel section of the M3.4 prompt and
    are pinned by the matching unit tests. Order matters: HIGH wins
    over MEDIUM wins over LOW.
    """

    if input_.severity == "HIGH":
        return RISK_LEVEL_HIGH
    if (
        input_.sla_hours_remaining is not None
        and input_.sla_hours_remaining <= _HIGH_RISK_SLA_HOURS
    ):
        return RISK_LEVEL_HIGH
    if input_.stockout_units >= _HIGH_RISK_STOCKOUT_UNITS:
        return RISK_LEVEL_HIGH
    if input_.affected_order_count >= _HIGH_RISK_AFFECTED_ORDERS:
        return RISK_LEVEL_HIGH
    if (
        input_.revenue_at_risk is not None
        and input_.revenue_at_risk >= _HIGH_RISK_REVENUE_AT_RISK
    ):
        return RISK_LEVEL_HIGH

    if input_.severity == "MEDIUM":
        return RISK_LEVEL_MEDIUM
    if (
        input_.sla_hours_remaining is not None
        and input_.sla_hours_remaining <= _MEDIUM_RISK_SLA_HOURS
    ):
        return RISK_LEVEL_MEDIUM
    if input_.stockout_units > 0:
        return RISK_LEVEL_MEDIUM
    if input_.affected_order_count > 0:
        return RISK_LEVEL_MEDIUM

    return RISK_LEVEL_LOW


def _is_transfer_feasible(input_: StockoutRecommendationInput) -> bool:
    if not input_.has_alternate_warehouse:
        return False
    if input_.transfer_eta_hours is None:
        return False
    if input_.sla_hours_remaining is None:
        return True
    return input_.transfer_eta_hours <= input_.sla_hours_remaining


def _is_expedite_feasible(input_: StockoutRecommendationInput) -> bool:
    if not input_.expedite_available:
        return False
    if input_.expedite_eta_hours is None:
        return False
    if input_.sla_hours_remaining is None:
        return True
    return input_.expedite_eta_hours <= input_.sla_hours_remaining


def _transfer_cost(input_: StockoutRecommendationInput) -> float:
    if input_.estimated_transfer_cost is not None:
        return float(input_.estimated_transfer_cost)
    return STOCKOUT_DEFAULT_TRANSFER_COST


def _expedite_cost(input_: StockoutRecommendationInput) -> float:
    if input_.estimated_expedite_cost is not None:
        return float(input_.estimated_expedite_cost)
    return STOCKOUT_DEFAULT_EXPEDITE_COST


def _compensate_cost(input_: StockoutRecommendationInput) -> float:
    if input_.estimated_compensation_cost is not None:
        return float(input_.estimated_compensation_cost)
    return STOCKOUT_DEFAULT_COMPENSATE_COST


def select_action(
    input_: StockoutRecommendationInput,
    risk: RiskLevel,
) -> tuple[StockoutAction, str]:
    """Return `(action, rationale_code)` for the given input.

    The selector follows the prompt's decision tree exactly: zero
    stockout → NO_ACTION; otherwise build the feasible set; pick the
    cheaper of TRANSFER / EXPEDITE if both feasible (default cost
    constants substitute when an estimate is missing); fall back to
    COMPENSATE on HIGH risk or any affected orders; otherwise
    NO_ACTION.
    """

    if input_.stockout_units == 0:
        return STOCKOUT_ACTION_NO_ACTION, STOCKOUT_RATIONALE_NO_STOCKOUT

    transfer_ok = _is_transfer_feasible(input_)
    expedite_ok = _is_expedite_feasible(input_)

    if transfer_ok and expedite_ok:
        if _transfer_cost(input_) <= _expedite_cost(input_):
            return (
                STOCKOUT_ACTION_TRANSFER,
                STOCKOUT_RATIONALE_LOWER_COST_TRANSFER,
            )
        return (
            STOCKOUT_ACTION_EXPEDITE,
            STOCKOUT_RATIONALE_LOWER_COST_EXPEDITE,
        )
    if transfer_ok:
        return (
            STOCKOUT_ACTION_TRANSFER,
            STOCKOUT_RATIONALE_TRANSFER_FEASIBLE,
        )
    if expedite_ok:
        return (
            STOCKOUT_ACTION_EXPEDITE,
            STOCKOUT_RATIONALE_EXPEDITE_FEASIBLE,
        )

    if risk == RISK_LEVEL_HIGH or input_.affected_order_count > 0:
        return (
            STOCKOUT_ACTION_COMPENSATE,
            STOCKOUT_RATIONALE_COMPENSATE_FALLBACK,
        )

    return STOCKOUT_ACTION_NO_ACTION, STOCKOUT_RATIONALE_NO_ACTION_FALLBACK


def _selected_action_cost(
    action: StockoutAction, input_: StockoutRecommendationInput
) -> float:
    if action == STOCKOUT_ACTION_TRANSFER:
        return _transfer_cost(input_)
    if action == STOCKOUT_ACTION_EXPEDITE:
        return _expedite_cost(input_)
    if action == STOCKOUT_ACTION_COMPENSATE:
        return _compensate_cost(input_)
    return STOCKOUT_DEFAULT_NO_ACTION_COST


def _build_evidence_refs(
    input_: StockoutRecommendationInput,
) -> list[str]:
    """Combine caller-supplied refs with kernel-derived rule refs.

    Order is deterministic: the caller's refs come first (preserving
    their order), then any kernel-derived refs in the canonical
    sequence below. Duplicates are dropped while preserving first-
    occurrence order — this keeps the list stable across reruns
    with identical input.
    """

    derived: list[str] = []
    if input_.stockout_units > 0:
        derived.append(STOCKOUT_EVIDENCE_REF_STOCKOUT_UNITS)
    if input_.affected_order_count > 0:
        derived.append(STOCKOUT_EVIDENCE_REF_AFFECTED_ORDERS)
    if input_.sla_hours_remaining is not None:
        derived.append(STOCKOUT_EVIDENCE_REF_SLA_HOURS_REMAINING)
    if input_.has_alternate_warehouse:
        derived.append(STOCKOUT_EVIDENCE_REF_ALTERNATE_WAREHOUSE)
    if input_.expedite_available:
        derived.append(STOCKOUT_EVIDENCE_REF_EXPEDITE_AVAILABLE)
    if input_.revenue_at_risk is not None:
        derived.append(STOCKOUT_EVIDENCE_REF_REVENUE_AT_RISK)
    if (
        input_.estimated_transfer_cost is not None
        or input_.estimated_expedite_cost is not None
        or input_.estimated_compensation_cost is not None
    ):
        derived.append(STOCKOUT_EVIDENCE_REF_COST_ESTIMATE)

    seen: set[str] = set()
    combined: list[str] = []
    for ref in list(input_.evidence_refs) + derived:
        if ref in seen:
            continue
        seen.add(ref)
        combined.append(ref)
    return combined


def recommend_for_stockout(
    input_: StockoutRecommendationInput,
) -> StockoutRecommendationDraft:
    """Build a complete kernel draft for the M3.6 service.

    Pure function: same input → byte-identical output. The four JSON
    dicts below land in the matching JSONB columns of the
    `recommendations` row. The draft does **not** include a policy
    decision (M3.5), a row id (M3.6), or any execution / outcome
    field (M5).
    """

    risk = classify_risk(input_)
    action, rationale_code = select_action(input_, risk)
    evidence_refs = _build_evidence_refs(input_)

    governance_truth = GovernanceTruth(
        risk_level=risk,
        recommended_action=action,
        recommended_candidate_type=STOCKOUT_RECOMMENDED_CANDIDATE_TYPE,
        governance_version=STOCKOUT_RULES_MODEL_VERSION,
        evidence_refs=evidence_refs,
    )

    operations_output_json: dict[str, Any] = {
        "incident_type": "stockout",
        "stockout_units": input_.stockout_units,
        "affected_order_count": input_.affected_order_count,
        "recommended_action": action,
        "risk_level": risk,
        "rationale_code": rationale_code,
    }

    cost_output_json: dict[str, Any] = {
        "candidate_costs": {
            STOCKOUT_ACTION_TRANSFER: _transfer_cost(input_),
            STOCKOUT_ACTION_EXPEDITE: _expedite_cost(input_),
            STOCKOUT_ACTION_COMPENSATE: _compensate_cost(input_),
            STOCKOUT_ACTION_NO_ACTION: STOCKOUT_DEFAULT_NO_ACTION_COST,
        },
        "selected_action": action,
        "selected_estimated_cost": _selected_action_cost(action, input_),
    }

    retrieval_evidence_json: dict[str, Any] = {
        "mode": STOCKOUT_RETRIEVAL_MODE_RULES_ONLY,
        "evidence_refs": evidence_refs,
        "kernel_version": STOCKOUT_RULES_MODEL_VERSION,
    }

    return StockoutRecommendationDraft(
        governance_truth=governance_truth,
        operations_output_json=operations_output_json,
        cost_output_json=cost_output_json,
        retrieval_evidence_json=retrieval_evidence_json,
        model_version=STOCKOUT_RULES_MODEL_VERSION,
    )
