"""M3.5 stockout policy gate tests.

Pure-Python tests for `backend_ops/app/kernels/policy_gate.py` and
its schemas. The gate is deterministic and side-effect-free, so no
fixtures, no DB, no time mocking required.

Coverage areas (mirroring the M3.5 prompt §6):

A. Schema validation
B. Routing behavior
C. Draft adapter behavior
D. Output shape
E. Determinism / boundary
"""

from __future__ import annotations

import ast
import copy
import json
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from backend_ops.app.core.recommendation_constants import (
    POLICY_REASON_CODES,
    POLICY_REASON_COST_RISK,
    POLICY_REASON_HIGH_SEVERITY,
    POLICY_REASON_NO_FEASIBLE_ACTION,
    POLICY_REASON_SLA_RISK,
    POLICY_REASON_WITHIN_AUTO_THRESHOLD,
    POLICY_ROUTE_AUTO_EXECUTE,
    POLICY_ROUTE_HUMAN_REQUIRED,
    STOCKOUT_COST_RISK_THRESHOLD,
    STOCKOUT_POLICY_SLA_RISK_HOURS,
    STOCKOUT_POLICY_VERSION,
    STOCKOUT_RULES_MODEL_VERSION,
)
from backend_ops.app.kernels import policy_gate
from backend_ops.app.kernels.policy_gate import (
    build_stockout_policy_input_from_draft,
    route_stockout_policy,
)
from backend_ops.app.kernels.stockout_rules import recommend_for_stockout
from backend_ops.app.schemas.policy_gate import (
    PolicyGateDecision,
    StockoutPolicyGateInput,
)
from backend_ops.app.schemas.recommendation_kernel import (
    StockoutRecommendationInput,
)


# --- Helpers ---------------------------------------------------------------


def _input(**overrides: Any) -> StockoutPolicyGateInput:
    base: dict[str, Any] = {
        "incident_id": "inc_test",
        "risk_level": "LOW",
        "recommended_action": "TRANSFER",
        "rationale_code": "transfer_feasible",
        "selected_estimated_cost": 100.0,
        "sla_hours_remaining": None,
        "stockout_units": 5,
        "affected_order_count": 0,
        "has_feasible_action": True,
        "model_version": STOCKOUT_RULES_MODEL_VERSION,
    }
    base.update(overrides)
    return StockoutPolicyGateInput(**base)


def _kernel_input(**overrides: Any) -> StockoutRecommendationInput:
    base: dict[str, Any] = {
        "incident_id": "inc_test",
        "severity": "MEDIUM",
        "stockout_units": 10,
        "affected_order_count": 0,
        "sla_hours_remaining": None,
        "has_alternate_warehouse": True,
        "transfer_eta_hours": 4.0,
        "expedite_available": False,
    }
    base.update(overrides)
    return StockoutRecommendationInput(**base)


# --- A. Schema validation -------------------------------------------------


def test_policy_input_rejects_invalid_risk_level() -> None:
    with pytest.raises(ValidationError):
        StockoutPolicyGateInput(
            incident_id="inc_a",
            risk_level="CRITICAL",  # type: ignore[arg-type]
            recommended_action="TRANSFER",
            rationale_code="x",
            model_version="m",
        )


def test_policy_input_rejects_invalid_recommended_action() -> None:
    with pytest.raises(ValidationError):
        StockoutPolicyGateInput(
            incident_id="inc_a",
            risk_level="LOW",
            recommended_action="DEFER",  # type: ignore[arg-type]
            rationale_code="x",
            model_version="m",
        )


def test_policy_input_rejects_unknown_extra_fields() -> None:
    with pytest.raises(ValidationError):
        StockoutPolicyGateInput(
            incident_id="inc_a",
            risk_level="LOW",
            recommended_action="NO_ACTION",
            rationale_code="x",
            model_version="m",
            sneaky="should_be_rejected",  # type: ignore[call-arg]
        )


def test_policy_input_default_policy_version_is_stockout_v1() -> None:
    inp = _input()
    assert inp.policy_version == STOCKOUT_POLICY_VERSION


def test_policy_decision_rejects_invalid_route() -> None:
    with pytest.raises(ValidationError):
        PolicyGateDecision(
            route="BYPASS",  # type: ignore[arg-type]
            risk_level="LOW",
            reason_code=POLICY_REASON_WITHIN_AUTO_THRESHOLD,
            policy_version=STOCKOUT_POLICY_VERSION,
        )


def test_policy_decision_rejects_invalid_reason_code() -> None:
    with pytest.raises(ValidationError):
        PolicyGateDecision(
            route=POLICY_ROUTE_AUTO_EXECUTE,
            risk_level="LOW",
            reason_code="UNDOCUMENTED",  # type: ignore[arg-type]
            policy_version=STOCKOUT_POLICY_VERSION,
        )


def test_policy_decision_rejects_invalid_risk_level() -> None:
    with pytest.raises(ValidationError):
        PolicyGateDecision(
            route=POLICY_ROUTE_AUTO_EXECUTE,
            risk_level="URGENT",  # type: ignore[arg-type]
            reason_code=POLICY_REASON_WITHIN_AUTO_THRESHOLD,
            policy_version=STOCKOUT_POLICY_VERSION,
        )


def test_policy_decision_rejects_unknown_extra_fields() -> None:
    with pytest.raises(ValidationError):
        PolicyGateDecision(
            route=POLICY_ROUTE_AUTO_EXECUTE,
            risk_level="LOW",
            reason_code=POLICY_REASON_WITHIN_AUTO_THRESHOLD,
            policy_version=STOCKOUT_POLICY_VERSION,
            recommendation_id="rec_a",  # type: ignore[call-arg]
        )


def test_policy_decision_decision_basis_default_dict_is_unshared() -> None:
    a = PolicyGateDecision(
        route=POLICY_ROUTE_AUTO_EXECUTE,
        risk_level="LOW",
        reason_code=POLICY_REASON_WITHIN_AUTO_THRESHOLD,
        policy_version=STOCKOUT_POLICY_VERSION,
    )
    b = PolicyGateDecision(
        route=POLICY_ROUTE_AUTO_EXECUTE,
        risk_level="LOW",
        reason_code=POLICY_REASON_WITHIN_AUTO_THRESHOLD,
        policy_version=STOCKOUT_POLICY_VERSION,
    )
    assert a.decision_basis == {}
    assert b.decision_basis == {}
    assert a.decision_basis is not b.decision_basis


def test_policy_reason_codes_constant_matches_literal_args() -> None:
    from typing import get_args

    from backend_ops.app.schemas.policy_gate import PolicyReasonCode

    assert tuple(get_args(PolicyReasonCode)) == POLICY_REASON_CODES


# --- B. Routing behavior ---------------------------------------------------


def test_high_risk_routes_to_human_required_with_high_severity() -> None:
    decision = route_stockout_policy(_input(risk_level="HIGH"))
    assert decision.route == POLICY_ROUTE_HUMAN_REQUIRED
    assert decision.reason_code == POLICY_REASON_HIGH_SEVERITY


def test_sla_at_or_below_six_hours_routes_to_human_required_with_sla_risk() -> None:
    decision = route_stockout_policy(
        _input(risk_level="MEDIUM", sla_hours_remaining=4.0)
    )
    assert decision.route == POLICY_ROUTE_HUMAN_REQUIRED
    assert decision.reason_code == POLICY_REASON_SLA_RISK


def test_sla_just_above_six_hours_does_not_fire_sla_risk() -> None:
    decision = route_stockout_policy(
        _input(risk_level="MEDIUM", sla_hours_remaining=6.1)
    )
    assert decision.reason_code != POLICY_REASON_SLA_RISK


def test_cost_at_or_above_threshold_routes_to_human_required_with_cost_risk() -> None:
    decision = route_stockout_policy(
        _input(risk_level="MEDIUM", selected_estimated_cost=500.0)
    )
    assert decision.route == POLICY_ROUTE_HUMAN_REQUIRED
    assert decision.reason_code == POLICY_REASON_COST_RISK


def test_cost_just_below_threshold_does_not_fire_cost_risk() -> None:
    decision = route_stockout_policy(
        _input(
            risk_level="MEDIUM",
            selected_estimated_cost=STOCKOUT_COST_RISK_THRESHOLD - 0.01,
        )
    )
    assert decision.reason_code != POLICY_REASON_COST_RISK


def test_no_feasible_action_with_unresolved_stockout_routes_to_human_required() -> None:
    decision = route_stockout_policy(
        _input(
            risk_level="MEDIUM",
            recommended_action="NO_ACTION",
            stockout_units=10,
            has_feasible_action=False,
        )
    )
    assert decision.route == POLICY_ROUTE_HUMAN_REQUIRED
    assert decision.reason_code == POLICY_REASON_NO_FEASIBLE_ACTION


def test_no_feasible_action_but_zero_stockout_routes_to_auto_execute() -> None:
    """Zero stockout with `NO_ACTION` is the kernel's "no-op is the
    right answer" path. The gate should NOT escalate it.
    """
    decision = route_stockout_policy(
        _input(
            risk_level="LOW",
            recommended_action="NO_ACTION",
            stockout_units=0,
            has_feasible_action=True,
        )
    )
    assert decision.route == POLICY_ROUTE_AUTO_EXECUTE
    assert decision.reason_code == POLICY_REASON_WITHIN_AUTO_THRESHOLD


def test_normal_low_risk_routes_to_auto_execute() -> None:
    decision = route_stockout_policy(_input(risk_level="LOW"))
    assert decision.route == POLICY_ROUTE_AUTO_EXECUTE
    assert decision.reason_code == POLICY_REASON_WITHIN_AUTO_THRESHOLD


def test_normal_medium_risk_with_no_other_signals_routes_to_auto_execute() -> None:
    decision = route_stockout_policy(_input(risk_level="MEDIUM"))
    assert decision.route == POLICY_ROUTE_AUTO_EXECUTE


def test_priority_high_risk_beats_sla_risk() -> None:
    decision = route_stockout_policy(
        _input(risk_level="HIGH", sla_hours_remaining=2.0)
    )
    assert decision.reason_code == POLICY_REASON_HIGH_SEVERITY


def test_priority_high_risk_beats_cost_risk() -> None:
    decision = route_stockout_policy(
        _input(risk_level="HIGH", selected_estimated_cost=10_000.0)
    )
    assert decision.reason_code == POLICY_REASON_HIGH_SEVERITY


def test_priority_sla_risk_beats_cost_risk() -> None:
    decision = route_stockout_policy(
        _input(
            risk_level="MEDIUM",
            sla_hours_remaining=4.0,
            selected_estimated_cost=10_000.0,
        )
    )
    assert decision.reason_code == POLICY_REASON_SLA_RISK


def test_priority_cost_risk_beats_no_feasible_action() -> None:
    decision = route_stockout_policy(
        _input(
            risk_level="MEDIUM",
            selected_estimated_cost=10_000.0,
            recommended_action="NO_ACTION",
            stockout_units=10,
            has_feasible_action=False,
        )
    )
    assert decision.reason_code == POLICY_REASON_COST_RISK


def test_decision_policy_version_mirrors_input_policy_version() -> None:
    decision = route_stockout_policy(
        _input(policy_version="custom_policy_v9")
    )
    assert decision.policy_version == "custom_policy_v9"


def test_decision_risk_level_mirrors_input_risk_level() -> None:
    decision = route_stockout_policy(_input(risk_level="MEDIUM"))
    assert decision.risk_level == "MEDIUM"


# --- C. Draft adapter behavior --------------------------------------------


def test_adapter_builds_input_from_real_kernel_draft() -> None:
    draft = recommend_for_stockout(_kernel_input(stockout_units=10))
    inp = build_stockout_policy_input_from_draft(
        draft, incident_id="inc_a"
    )
    assert isinstance(inp, StockoutPolicyGateInput)
    assert inp.incident_id == "inc_a"
    assert inp.risk_level == draft.governance_truth.risk_level
    assert inp.recommended_action == draft.governance_truth.recommended_action
    assert inp.model_version == draft.model_version
    assert inp.policy_version == STOCKOUT_POLICY_VERSION


def test_adapter_extracts_rationale_and_cost_from_draft_json() -> None:
    draft = recommend_for_stockout(_kernel_input(stockout_units=10))
    inp = build_stockout_policy_input_from_draft(
        draft, incident_id="inc_a"
    )
    assert inp.rationale_code == draft.operations_output_json["rationale_code"]
    assert (
        inp.selected_estimated_cost
        == draft.cost_output_json["selected_estimated_cost"]
    )
    assert inp.stockout_units == draft.operations_output_json["stockout_units"]
    assert inp.affected_order_count == (
        draft.operations_output_json["affected_order_count"]
    )


def test_adapter_passes_through_sla_hours_remaining() -> None:
    draft = recommend_for_stockout(_kernel_input(stockout_units=10))
    inp = build_stockout_policy_input_from_draft(
        draft, incident_id="inc_a", sla_hours_remaining=4.5
    )
    assert inp.sla_hours_remaining == 4.5


def test_adapter_derives_has_feasible_action_false_for_no_action_with_stockout() -> None:
    # A LOW-severity input with no alternate warehouse and no expedite
    # produces NO_ACTION (kernel fallback) while stockout_units > 0.
    draft = recommend_for_stockout(
        _kernel_input(
            severity="LOW",
            stockout_units=5,
            has_alternate_warehouse=False,
            transfer_eta_hours=None,
            expedite_available=False,
            expedite_eta_hours=None,
        )
    )
    assert draft.governance_truth.recommended_action == "NO_ACTION"
    inp = build_stockout_policy_input_from_draft(
        draft, incident_id="inc_a"
    )
    assert inp.has_feasible_action is False


def test_adapter_derives_has_feasible_action_true_for_zero_stockout_no_action() -> None:
    draft = recommend_for_stockout(
        _kernel_input(
            severity="LOW", stockout_units=0, has_alternate_warehouse=False
        )
    )
    assert draft.governance_truth.recommended_action == "NO_ACTION"
    inp = build_stockout_policy_input_from_draft(
        draft, incident_id="inc_a"
    )
    assert inp.has_feasible_action is True


def test_adapter_derives_has_feasible_action_true_for_real_action() -> None:
    draft = recommend_for_stockout(
        _kernel_input(
            severity="MEDIUM",
            stockout_units=10,
            has_alternate_warehouse=True,
            transfer_eta_hours=4.0,
        )
    )
    assert draft.governance_truth.recommended_action == "TRANSFER"
    inp = build_stockout_policy_input_from_draft(
        draft, incident_id="inc_a"
    )
    assert inp.has_feasible_action is True


def test_adapter_does_not_mutate_the_draft() -> None:
    draft = recommend_for_stockout(_kernel_input(stockout_units=10))
    snapshot = copy.deepcopy(draft.model_dump())
    build_stockout_policy_input_from_draft(draft, incident_id="inc_a")
    assert draft.model_dump() == snapshot


def test_adapter_input_does_not_carry_db_ids_or_created_at() -> None:
    draft = recommend_for_stockout(_kernel_input(stockout_units=10))
    inp = build_stockout_policy_input_from_draft(
        draft, incident_id="inc_a"
    )
    fields = set(inp.model_fields.keys())
    # incident_id is intentionally present (the future service needs
    # it). All other DB-shaped fields must be absent.
    for forbidden in (
        "id",
        "recommendation_id",
        "policy_decision_id",
        "created_at",
        "updated_at",
    ):
        assert forbidden not in fields


# --- D. Output shape -------------------------------------------------------


def test_decision_contains_route_risk_reason_and_policy_version() -> None:
    decision = route_stockout_policy(_input(risk_level="HIGH"))
    fields = set(decision.model_fields.keys())
    assert {"route", "risk_level", "reason_code", "policy_version"} <= fields


def test_decision_does_not_contain_db_ids() -> None:
    fields = set(PolicyGateDecision.model_fields.keys())
    for forbidden in (
        "id",
        "policy_decision_id",
        "recommendation_id",
        "incident_id",
        "created_at",
    ):
        assert forbidden not in fields, (
            f"PolicyGateDecision must not carry {forbidden!r}; that is "
            "owned by the M3.6 service / DB."
        )


def test_decision_does_not_contain_audit_or_outcome_fields() -> None:
    fields = set(PolicyGateDecision.model_fields.keys())
    for forbidden in (
        "audit_log_id",
        "actor_id",
        "actor_type",
        "before_json",
        "after_json",
        "execution_status",
        "executed_at",
        "outcome_status",
        "cost_actual",
        "sla_preserved",
    ):
        assert forbidden not in fields


def test_decision_decision_basis_is_a_dict_when_present() -> None:
    decision = route_stockout_policy(
        _input(risk_level="MEDIUM", sla_hours_remaining=3.0)
    )
    assert isinstance(decision.decision_basis, dict)
    assert "sla_hours_remaining" in decision.decision_basis


# --- E. Determinism / boundary --------------------------------------------


def test_same_input_produces_byte_identical_serialized_output() -> None:
    inp = _input(
        risk_level="MEDIUM",
        recommended_action="EXPEDITE",
        rationale_code="expedite_feasible",
        selected_estimated_cost=300.0,
        sla_hours_remaining=18.0,
        stockout_units=42,
        affected_order_count=7,
    )
    a = route_stockout_policy(inp).model_dump()
    b = route_stockout_policy(inp).model_dump()
    assert json.dumps(a, sort_keys=True) == json.dumps(b, sort_keys=True)
    assert a == b


_KERNEL_ROOT = Path(policy_gate.__file__).resolve().parent
_KERNEL_FILES = sorted(_KERNEL_ROOT.rglob("*.py"))


def _module_top_level(name: str) -> str:
    return name.split(".", 1)[0]


_KERNEL_FORBIDDEN_TOPS = {
    "data",
    "evaluation",
    "src",
    "scripts",
    "tools",
    "backend",  # B5 BFF
    "action_code_mapper",
    "sqlalchemy",
}
_KERNEL_FORBIDDEN_FULL = {
    "data.cases",
    "src.evaluation",
    "src.action_code_mapper",
    "src.event_loop_c",
    "src.session",
}
_KERNEL_FORBIDDEN_PREFIXES = (
    "backend_ops.app.models",
    "backend_ops.app.repositories",
    "backend_ops.app.services",
    "backend_ops.app.api",
    "backend_ops.app.db",
)


@pytest.mark.parametrize("path", _KERNEL_FILES, ids=lambda p: p.name)
def test_policy_gate_module_does_not_import_forbidden_modules(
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
def test_policy_gate_module_does_not_use_clock_random_or_uuid(
    path: Path,
) -> None:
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
                pytest.fail(
                    f"{path.name} references attribute {node.attr!r} — "
                    "kernels must not read wall-clock time."
                )


# --- Route surface: M3.5 must not register a new HTTP route ---------------


def test_no_new_route_registered_in_m3_5() -> None:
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
        "M3.5 must leave the surface intact (now M5 + M6.2 routes). "
        f"Extra: {actual_paths - expected_paths}; "
        f"Missing: {expected_paths - actual_paths}"
    )


@pytest.mark.parametrize("forbidden_method", ["PUT", "PATCH", "DELETE"])
def test_no_put_patch_delete_under_ops_in_m3_5(forbidden_method: str) -> None:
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
        f"M3.5 must not introduce {forbidden_method} under /ops; "
        f"offenders: {offenders}"
    )
