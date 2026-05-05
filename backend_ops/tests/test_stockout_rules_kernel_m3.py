"""M3.4 stockout rules kernel tests.

Pure-Python unit tests for the M3.4 kernel and its input/output
schemas. The kernel is deterministic and side-effect-free, so no
fixtures, no DB, no network, no time mocking required.

Coverage areas (mirroring the M3.4 prompt §8):

A. Input validation
B. Risk classification
C. Action recommendation
D. Output shape
E. Determinism / boundary
"""

from __future__ import annotations

import ast
import json
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from backend_ops.app.core.recommendation_constants import (
    STOCKOUT_ACTIONS,
    STOCKOUT_ACTION_COMPENSATE,
    STOCKOUT_ACTION_EXPEDITE,
    STOCKOUT_ACTION_NO_ACTION,
    STOCKOUT_ACTION_TRANSFER,
    STOCKOUT_DEFAULT_EXPEDITE_COST,
    STOCKOUT_DEFAULT_TRANSFER_COST,
    STOCKOUT_RECOMMENDED_CANDIDATE_TYPE,
    STOCKOUT_RETRIEVAL_MODE_RULES_ONLY,
    STOCKOUT_RULES_MODEL_VERSION,
)
from backend_ops.app.kernels import stockout_rules
from backend_ops.app.kernels.stockout_rules import (
    classify_risk,
    recommend_for_stockout,
    select_action,
)
from backend_ops.app.models.operations import SELECTED_ACTION_TYPES
from backend_ops.app.schemas.recommendation_kernel import (
    StockoutRecommendationDraft,
    StockoutRecommendationInput,
)
from backend_ops.app.schemas.recommendations import GovernanceTruth


# --- Helpers --------------------------------------------------------------


def _input(**overrides: Any) -> StockoutRecommendationInput:
    base: dict[str, Any] = {
        "incident_id": "inc_test",
        "severity": "MEDIUM",
        "stockout_units": 10,
        "affected_order_count": 0,
        "sla_hours_remaining": None,
        "has_alternate_warehouse": False,
        "transfer_eta_hours": None,
        "expedite_available": True,
        "expedite_eta_hours": None,
        "estimated_transfer_cost": None,
        "estimated_expedite_cost": None,
        "estimated_compensation_cost": None,
        "revenue_at_risk": None,
        "evidence_refs": [],
    }
    base.update(overrides)
    return StockoutRecommendationInput(**base)


# --- A. Input validation ---------------------------------------------------


@pytest.mark.parametrize("bad_severity", ["low", "high", "Critical", "", "NONE"])
def test_input_rejects_invalid_severity(bad_severity: str) -> None:
    with pytest.raises(ValidationError):
        StockoutRecommendationInput(
            incident_id="inc_a",
            severity=bad_severity,  # type: ignore[arg-type]
            stockout_units=1,
        )


def test_input_rejects_negative_stockout_units() -> None:
    with pytest.raises(ValidationError):
        StockoutRecommendationInput(
            incident_id="inc_a", severity="LOW", stockout_units=-1
        )


def test_input_rejects_negative_affected_order_count() -> None:
    with pytest.raises(ValidationError):
        StockoutRecommendationInput(
            incident_id="inc_a",
            severity="LOW",
            stockout_units=0,
            affected_order_count=-1,
        )


def test_input_rejects_unknown_extra_fields() -> None:
    with pytest.raises(ValidationError):
        StockoutRecommendationInput(
            incident_id="inc_a",
            severity="LOW",
            stockout_units=0,
            sneaky_field="should_be_rejected",  # type: ignore[call-arg]
        )


def test_input_evidence_refs_default_list_is_unshared() -> None:
    a = StockoutRecommendationInput(
        incident_id="inc_a", severity="LOW", stockout_units=0
    )
    b = StockoutRecommendationInput(
        incident_id="inc_b", severity="LOW", stockout_units=0
    )
    assert a.evidence_refs == []
    assert b.evidence_refs == []
    assert a.evidence_refs is not b.evidence_refs


def test_input_is_frozen() -> None:
    inp = _input()
    with pytest.raises(ValidationError):
        inp.stockout_units = 999  # type: ignore[misc]


def test_kernel_action_constants_match_m2_selected_action_types() -> None:
    """The kernel's `STOCKOUT_ACTIONS` and the M2 model's
    `SELECTED_ACTION_TYPES` must agree — they describe the same
    bounded action set per ADR-006. Drift would let the kernel
    recommend an action that the M2.7 human-decision CHECK
    constraint would reject.
    """
    assert set(STOCKOUT_ACTIONS) == set(SELECTED_ACTION_TYPES)


# --- B. Risk classification ------------------------------------------------


def test_risk_high_severity_routes_to_high() -> None:
    assert classify_risk(_input(severity="HIGH", stockout_units=1)) == "HIGH"


def test_risk_sla_at_or_below_six_hours_routes_to_high() -> None:
    assert (
        classify_risk(_input(severity="LOW", sla_hours_remaining=6.0))
        == "HIGH"
    )
    assert (
        classify_risk(_input(severity="LOW", sla_hours_remaining=2.5))
        == "HIGH"
    )


def test_risk_sla_just_above_six_hours_does_not_route_to_high() -> None:
    # 6.1h is HIGH-clear but still <= 24, so MEDIUM.
    assert (
        classify_risk(_input(severity="LOW", sla_hours_remaining=6.1))
        == "MEDIUM"
    )


def test_risk_stockout_units_at_or_above_fifty_routes_to_high() -> None:
    assert classify_risk(_input(severity="LOW", stockout_units=50)) == "HIGH"
    assert classify_risk(_input(severity="LOW", stockout_units=999)) == "HIGH"


def test_risk_affected_orders_at_or_above_twenty_routes_to_high() -> None:
    assert (
        classify_risk(_input(severity="LOW", stockout_units=1, affected_order_count=20))
        == "HIGH"
    )


def test_risk_revenue_at_risk_at_or_above_5000_routes_to_high() -> None:
    assert (
        classify_risk(_input(severity="LOW", stockout_units=1, revenue_at_risk=5000.0))
        == "HIGH"
    )
    assert (
        classify_risk(_input(severity="LOW", stockout_units=1, revenue_at_risk=10_000.0))
        == "HIGH"
    )


def test_risk_medium_severity_routes_to_medium_when_no_high_signal() -> None:
    assert (
        classify_risk(_input(severity="MEDIUM", stockout_units=1)) == "MEDIUM"
    )


def test_risk_sla_at_or_below_24_routes_to_medium() -> None:
    assert (
        classify_risk(_input(severity="LOW", sla_hours_remaining=24.0))
        == "MEDIUM"
    )
    assert (
        classify_risk(_input(severity="LOW", sla_hours_remaining=12.0))
        == "MEDIUM"
    )


def test_risk_any_stockout_units_routes_to_at_least_medium() -> None:
    assert classify_risk(_input(severity="LOW", stockout_units=1)) == "MEDIUM"


def test_risk_any_affected_orders_routes_to_at_least_medium() -> None:
    assert (
        classify_risk(_input(severity="LOW", stockout_units=0, affected_order_count=1))
        == "MEDIUM"
    )


def test_risk_zero_stockout_low_severity_no_signals_routes_to_low() -> None:
    assert (
        classify_risk(_input(severity="LOW", stockout_units=0))
        == "LOW"
    )


# --- C. Action recommendation ---------------------------------------------


def test_action_zero_stockout_recommends_no_action() -> None:
    inp = _input(stockout_units=0, severity="LOW")
    action, _ = select_action(inp, classify_risk(inp))
    assert action == STOCKOUT_ACTION_NO_ACTION


def test_action_feasible_transfer_only_recommends_transfer() -> None:
    inp = _input(
        stockout_units=10,
        has_alternate_warehouse=True,
        transfer_eta_hours=4.0,
        sla_hours_remaining=12.0,
        expedite_available=False,
    )
    action, _ = select_action(inp, classify_risk(inp))
    assert action == STOCKOUT_ACTION_TRANSFER


def test_action_feasible_expedite_only_recommends_expedite() -> None:
    inp = _input(
        stockout_units=10,
        has_alternate_warehouse=False,
        expedite_available=True,
        expedite_eta_hours=4.0,
        sla_hours_remaining=12.0,
    )
    action, _ = select_action(inp, classify_risk(inp))
    assert action == STOCKOUT_ACTION_EXPEDITE


def test_action_both_feasible_picks_lower_cost_transfer() -> None:
    inp = _input(
        stockout_units=10,
        has_alternate_warehouse=True,
        transfer_eta_hours=4.0,
        expedite_available=True,
        expedite_eta_hours=2.0,
        sla_hours_remaining=12.0,
        estimated_transfer_cost=80.0,
        estimated_expedite_cost=300.0,
    )
    action, _ = select_action(inp, classify_risk(inp))
    assert action == STOCKOUT_ACTION_TRANSFER


def test_action_both_feasible_picks_lower_cost_expedite() -> None:
    inp = _input(
        stockout_units=10,
        has_alternate_warehouse=True,
        transfer_eta_hours=4.0,
        expedite_available=True,
        expedite_eta_hours=2.0,
        sla_hours_remaining=12.0,
        estimated_transfer_cost=500.0,
        estimated_expedite_cost=200.0,
    )
    action, _ = select_action(inp, classify_risk(inp))
    assert action == STOCKOUT_ACTION_EXPEDITE


def test_action_both_feasible_default_costs_pick_transfer() -> None:
    """Default costs (transfer 100.0 < expedite 250.0) — TRANSFER wins
    when neither cost is supplied."""
    inp = _input(
        stockout_units=10,
        has_alternate_warehouse=True,
        transfer_eta_hours=4.0,
        expedite_available=True,
        expedite_eta_hours=2.0,
        sla_hours_remaining=12.0,
    )
    action, _ = select_action(inp, classify_risk(inp))
    assert action == STOCKOUT_ACTION_TRANSFER


def test_action_neither_feasible_high_risk_recommends_compensate() -> None:
    # No alternate warehouse, no expedite → neither feasible.
    # HIGH severity → HIGH risk → COMPENSATE fallback.
    inp = _input(
        severity="HIGH",
        stockout_units=10,
        has_alternate_warehouse=False,
        expedite_available=False,
    )
    action, _ = select_action(inp, classify_risk(inp))
    assert action == STOCKOUT_ACTION_COMPENSATE


def test_action_neither_feasible_with_affected_orders_recommends_compensate() -> None:
    # MEDIUM risk via affected_orders, neither action feasible → COMPENSATE.
    inp = _input(
        severity="LOW",
        stockout_units=5,
        affected_order_count=3,
        has_alternate_warehouse=False,
        expedite_available=False,
    )
    action, _ = select_action(inp, classify_risk(inp))
    assert action == STOCKOUT_ACTION_COMPENSATE


def test_action_neither_feasible_low_no_impact_recommends_no_action() -> None:
    # stockout_units > 0 but no affected orders, low severity, neither
    # feasible. Risk is MEDIUM (stockout_units > 0) but no affected
    # orders → NO_ACTION fallback.
    inp = _input(
        severity="LOW",
        stockout_units=1,
        affected_order_count=0,
        has_alternate_warehouse=False,
        expedite_available=False,
    )
    action, _ = select_action(inp, classify_risk(inp))
    assert action == STOCKOUT_ACTION_NO_ACTION


def test_transfer_infeasible_when_eta_exceeds_sla() -> None:
    inp = _input(
        stockout_units=10,
        has_alternate_warehouse=True,
        transfer_eta_hours=20.0,
        sla_hours_remaining=8.0,
        expedite_available=False,
    )
    # Transfer ETA > SLA → infeasible. No expedite → fallback.
    action, _ = select_action(inp, classify_risk(inp))
    assert action != STOCKOUT_ACTION_TRANSFER


def test_expedite_infeasible_when_eta_exceeds_sla() -> None:
    inp = _input(
        stockout_units=10,
        has_alternate_warehouse=False,
        expedite_available=True,
        expedite_eta_hours=20.0,
        sla_hours_remaining=8.0,
    )
    action, _ = select_action(inp, classify_risk(inp))
    assert action != STOCKOUT_ACTION_EXPEDITE


def test_transfer_feasible_when_sla_unknown_and_eta_known() -> None:
    inp = _input(
        stockout_units=10,
        has_alternate_warehouse=True,
        transfer_eta_hours=4.0,
        sla_hours_remaining=None,
        expedite_available=False,
    )
    action, _ = select_action(inp, classify_risk(inp))
    assert action == STOCKOUT_ACTION_TRANSFER


def test_transfer_infeasible_when_eta_unknown() -> None:
    # Transfer ETA missing → not feasible per spec.
    inp = _input(
        stockout_units=10,
        has_alternate_warehouse=True,
        transfer_eta_hours=None,
        sla_hours_remaining=12.0,
        expedite_available=False,
    )
    action, _ = select_action(inp, classify_risk(inp))
    assert action != STOCKOUT_ACTION_TRANSFER


# --- D. Output shape ------------------------------------------------------


def test_recommend_returns_stockout_recommendation_draft() -> None:
    draft = recommend_for_stockout(_input())
    assert isinstance(draft, StockoutRecommendationDraft)


def test_draft_governance_truth_is_typed() -> None:
    draft = recommend_for_stockout(_input())
    assert isinstance(draft.governance_truth, GovernanceTruth)


def test_draft_governance_truth_recommended_action_is_bounded() -> None:
    draft = recommend_for_stockout(_input())
    assert draft.governance_truth.recommended_action in STOCKOUT_ACTIONS


def test_draft_does_not_contain_route() -> None:
    draft = recommend_for_stockout(_input())
    fields = set(draft.model_fields.keys())
    assert "route" not in fields
    assert "policy_route" not in fields
    # Nor inside the JSON dicts.
    assert "route" not in draft.operations_output_json
    assert "policy_route" not in draft.operations_output_json


def test_draft_does_not_contain_policy_decision() -> None:
    draft = recommend_for_stockout(_input())
    fields = set(draft.model_fields.keys())
    assert "policy_decision" not in fields
    assert "policy_decision_id" not in fields


def test_draft_does_not_contain_created_at_or_id_fields() -> None:
    draft = recommend_for_stockout(_input())
    fields = set(draft.model_fields.keys())
    for forbidden in ("created_at", "id", "incident_id", "policy_version"):
        assert forbidden not in fields, (
            f"M3.4 draft must not include {forbidden!r}; that field is "
            "owned by M3.5 / M3.6."
        )


def test_draft_does_not_contain_execution_or_outcome_fields() -> None:
    draft = recommend_for_stockout(_input())
    forbidden_top = {
        "execution_status",
        "executed_at",
        "action_attempt_id",
        "observed_outcome",
        "outcome_status",
        "cost_actual",
        "sla_preserved",
    }
    fields = set(draft.model_fields.keys())
    assert not (fields & forbidden_top), (
        f"M3.4 draft leaked execution/outcome fields: "
        f"{fields & forbidden_top}"
    )
    # And not nested in operations_output_json either.
    assert not (set(draft.operations_output_json.keys()) & forbidden_top)


def test_draft_retrieval_evidence_mode_is_rules_only() -> None:
    draft = recommend_for_stockout(_input())
    assert (
        draft.retrieval_evidence_json["mode"]
        == STOCKOUT_RETRIEVAL_MODE_RULES_ONLY
    )
    assert draft.retrieval_evidence_json["kernel_version"] == (
        STOCKOUT_RULES_MODEL_VERSION
    )


def test_draft_governance_truth_evidence_includes_caller_refs_first() -> None:
    inp = _input(
        stockout_units=10,
        evidence_refs=["caller_ref_a", "caller_ref_b"],
    )
    draft = recommend_for_stockout(inp)
    refs = draft.governance_truth.evidence_refs
    # Caller refs preserve their order at the front.
    assert refs[:2] == ["caller_ref_a", "caller_ref_b"]
    # And kernel-derived refs follow.
    assert "stockout_units" in refs


def test_draft_evidence_refs_have_no_duplicates() -> None:
    inp = _input(
        stockout_units=10,
        evidence_refs=["stockout_units", "caller_a"],
    )
    draft = recommend_for_stockout(inp)
    refs = draft.governance_truth.evidence_refs
    assert len(refs) == len(set(refs))
    # And the caller's `stockout_units` keeps its original position
    # (first occurrence wins).
    assert refs[0] == "stockout_units"


def test_draft_governance_truth_metadata_uses_stockout_constants() -> None:
    draft = recommend_for_stockout(_input())
    assert (
        draft.governance_truth.recommended_candidate_type
        == STOCKOUT_RECOMMENDED_CANDIDATE_TYPE
    )
    assert (
        draft.governance_truth.governance_version
        == STOCKOUT_RULES_MODEL_VERSION
    )
    assert draft.model_version == STOCKOUT_RULES_MODEL_VERSION


def test_draft_cost_output_includes_all_four_candidate_costs() -> None:
    draft = recommend_for_stockout(_input())
    candidates = draft.cost_output_json["candidate_costs"]
    assert set(candidates.keys()) == set(STOCKOUT_ACTIONS)
    # Default costs reflect the constants when no overrides are given.
    assert candidates[STOCKOUT_ACTION_TRANSFER] == STOCKOUT_DEFAULT_TRANSFER_COST
    assert candidates[STOCKOUT_ACTION_EXPEDITE] == STOCKOUT_DEFAULT_EXPEDITE_COST


def test_draft_extra_fields_are_forbidden() -> None:
    with pytest.raises(ValidationError):
        StockoutRecommendationDraft(
            governance_truth=GovernanceTruth(
                risk_level="LOW",
                recommended_action="NO_ACTION",
                recommended_candidate_type="X",
                governance_version="v1",
            ),
            operations_output_json={},
            cost_output_json={},
            retrieval_evidence_json={},
            model_version="v1",
            unexpected="should_be_rejected",  # type: ignore[call-arg]
        )


# --- E. Determinism / boundary --------------------------------------------


def test_same_input_produces_byte_identical_serialized_output() -> None:
    inp = _input(
        stockout_units=42,
        affected_order_count=7,
        sla_hours_remaining=18.0,
        has_alternate_warehouse=True,
        transfer_eta_hours=5.0,
        expedite_available=True,
        expedite_eta_hours=3.0,
        estimated_transfer_cost=110.0,
        estimated_expedite_cost=220.0,
        revenue_at_risk=1234.5,
        evidence_refs=["caller_a", "caller_b"],
    )
    a = recommend_for_stockout(inp).model_dump()
    b = recommend_for_stockout(inp).model_dump()
    # Sort-keys serialize because dicts are ordered but we want
    # tolerance to insertion-order trivia. With Pydantic v2's
    # model_dump, key ordering is stable, so a strict equality is
    # also OK.
    assert json.dumps(a, sort_keys=True) == json.dumps(b, sort_keys=True)
    assert a == b


_KERNEL_ROOT = Path(stockout_rules.__file__).resolve().parent
_KERNEL_FILES = sorted(_KERNEL_ROOT.rglob("*.py"))


def _module_top_level(name: str) -> str:
    return name.split(".", 1)[0]


_KERNEL_FORBIDDEN_TOPS = {
    "data",
    "evaluation",
    "src",
    "scripts",
    "tools",
    "backend",  # B5 BFF; matches exactly so backend_ops is allowed.
    "action_code_mapper",
    # Persistence / API / service plumbing — kernel must not depend on these.
    "sqlalchemy",
}
_KERNEL_FORBIDDEN_FULL = {
    "data.cases",
    "src.evaluation",
    "src.action_code_mapper",
    "src.event_loop_c",
    "src.session",
    # Persistence-layer modules inside backend_ops.
    "backend_ops.app.models",
    "backend_ops.app.models.recommendations",
    "backend_ops.app.models.operations",
    "backend_ops.app.models.identity",
    "backend_ops.app.repositories",
    "backend_ops.app.repositories.recommendations",
    "backend_ops.app.repositories.policy_decisions",
    "backend_ops.app.services",
    "backend_ops.app.api",
    "backend_ops.app.db",
    "backend_ops.app.db.dependencies",
    "backend_ops.app.db.session",
    "backend_ops.app.db.base",
}
_KERNEL_FORBIDDEN_PREFIXES = (
    "backend_ops.app.models",
    "backend_ops.app.repositories",
    "backend_ops.app.services",
    "backend_ops.app.api",
    "backend_ops.app.db",
)


@pytest.mark.parametrize("path", _KERNEL_FILES, ids=lambda p: p.name)
def test_kernel_module_does_not_import_forbidden_modules(
    path: Path,
) -> None:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    offenders: list[tuple[int, str]] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                top = _module_top_level(alias.name)
                if (
                    top in _KERNEL_FORBIDDEN_TOPS
                    or alias.name in _KERNEL_FORBIDDEN_FULL
                    or any(
                        alias.name.startswith(prefix + ".")
                        or alias.name == prefix
                        for prefix in _KERNEL_FORBIDDEN_PREFIXES
                    )
                ):
                    offenders.append((node.lineno, alias.name))
        elif isinstance(node, ast.ImportFrom):
            if node.level and node.level > 0:
                continue
            if node.module is None:
                continue
            top = _module_top_level(node.module)
            if (
                top in _KERNEL_FORBIDDEN_TOPS
                or node.module in _KERNEL_FORBIDDEN_FULL
                or any(
                    node.module.startswith(prefix + ".")
                    or node.module == prefix
                    for prefix in _KERNEL_FORBIDDEN_PREFIXES
                )
            ):
                offenders.append((node.lineno, node.module))

    assert not offenders, (
        f"{path.name} imports forbidden modules: {offenders}. "
        "Kernels must not depend on DB / repository / service / API code."
    )


@pytest.mark.parametrize("path", _KERNEL_FILES, ids=lambda p: p.name)
def test_kernel_module_does_not_use_clock_random_or_uuid(path: Path) -> None:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    forbidden_imports = {"random", "uuid", "secrets", "time", "os", "socket"}
    forbidden_attrs = {"now", "utcnow", "uuid4", "uuid1", "time", "monotonic"}

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                assert alias.name not in forbidden_imports, (
                    f"{path.name} imports {alias.name!r} — kernels must "
                    "be deterministic (no clock/random/uuid/network)."
                )
        elif isinstance(node, ast.ImportFrom):
            if node.module in forbidden_imports:
                pytest.fail(
                    f"{path.name} from-imports {node.module!r} — kernels "
                    "must be deterministic."
                )
        elif isinstance(node, ast.Attribute):
            if node.attr in forbidden_attrs:
                # Allow `datetime` import for type annotations only;
                # but `.now` / `.utcnow` are flagged.
                pytest.fail(
                    f"{path.name} references attribute {node.attr!r} — "
                    "kernels must not read wall-clock time."
                )


# --- Route surface: M3.4 must not register a new HTTP route ----------------


def test_no_new_route_registered_in_m3_4() -> None:
    from starlette.routing import Route

    from backend_ops.app.main import app

    expected_paths = {
        "/ops/health",
        "/ops/incidents",
        "/ops/incidents/{incident_id}",
        "/ops/incidents/{incident_id}/events",
        "/ops/incidents/{incident_id}/status-transition",
        "/ops/incidents/{incident_id}/human-decision",
        "/ops/incidents/{incident_id}/audit",
        "/ops/incidents/{incident_id}/run-recommendation",
        # M5.4.2 — operator-triggered execute-action endpoint.
        "/ops/incidents/{incident_id}/execute-action",
        # M5.5.2 — operator-triggered record-outcome endpoint.
        "/ops/incidents/{incident_id}/record-outcome",
        # M6.2 — top-level supply-network CRUD foundation.
        "/ops/networks",
        "/ops/networks/{network_id}",
        # M6.4 — top-level supply-network read-only child
        # resource list routes (warehouses / inventory /
        # suppliers / carriers / customer-zones).
        "/ops/networks/{network_id}/warehouses",
        "/ops/networks/{network_id}/inventory",
        "/ops/networks/{network_id}/suppliers",
        "/ops/networks/{network_id}/carriers",
        "/ops/networks/{network_id}/customer-zones",
        # M6.7 — operator-triggered stockout-incident generation
        # route. Wraps the M6.6 route-free service.
        "/ops/networks/{network_id}/stockout-incidents",
        "/ops/networks/{network_id}/stockout-candidates",
        "/ops/incidents/{incident_id}/export-bundle",
    }
    actual_paths = {
        route.path for route in app.routes
        if isinstance(route, Route) and route.path.startswith("/ops")
    }
    assert actual_paths == expected_paths, (
        "M3.4 must leave the surface intact (now M5 + M6.2 routes). "
        f"Extra: {actual_paths - expected_paths}; "
        f"Missing: {expected_paths - actual_paths}"
    )


@pytest.mark.parametrize("forbidden_method", ["PUT", "PATCH", "DELETE"])
def test_no_put_patch_delete_under_ops_in_m3_4(forbidden_method: str) -> None:
    from starlette.routing import Route

    from backend_ops.app.main import app

    offenders: list[str] = []
    for route in app.routes:
        if not isinstance(route, Route):
            continue
        if not route.path.startswith("/ops"):
            continue
        if forbidden_method in (route.methods or set()):
            offenders.append(route.path)
    assert not offenders, (
        f"M3.4 must not introduce {forbidden_method} under /ops; "
        f"offenders: {offenders}"
    )
