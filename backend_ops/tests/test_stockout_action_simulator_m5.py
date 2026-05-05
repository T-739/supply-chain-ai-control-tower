"""M5.3 tests for the deterministic stockout action simulator.

Pure-Python tests — no DB session, no FastAPI client. Construct
event payload dicts directly and call `simulate_stockout_action(...)`.
"""

from __future__ import annotations

import ast
import dataclasses
import re
from copy import deepcopy
from pathlib import Path
from typing import Any

import pytest
from starlette.routing import Route

from backend_ops.app.core.recommendation_constants import STOCKOUT_ACTIONS
from backend_ops.app.main import app
from backend_ops.app.services.stockout_action_simulator import (
    ACTION_TYPE_COMPENSATE,
    ACTION_TYPE_EXPEDITE,
    ACTION_TYPE_NO_ACTION,
    ACTION_TYPE_TRANSFER,
    INCIDENT_TYPE_STOCKOUT,
    OUTCOME_CANDIDATE_DEGRADED,
    OUTCOME_CANDIDATE_MITIGATED,
    OUTCOME_CANDIDATE_RESOLVED,
    REASON_EXPEDITE_UNAVAILABLE,
    REASON_INVALID_STOCKOUT_PAYLOAD,
    REASON_STOCKOUT_SIMULATION_EXECUTED,
    REASON_TRANSFER_UNAVAILABLE,
    REASON_UNSUPPORTED_ACTION_TYPE,
    REASON_UNSUPPORTED_INCIDENT_TYPE,
    SIMULATOR_VERSION,
    STATUS_EXECUTED,
    STATUS_FAILED,
    STOCKOUT_SIMULATOR_ACTIONS,
    STOCKOUT_SIMULATOR_REASON_CODES,
    STOCKOUT_SIMULATOR_STATUSES,
    StockoutSimulationResult,
    simulate_stockout_action,
)

INCIDENT_ID = "inc_m5_3_probe"


def _payload(**overrides: Any) -> dict[str, Any]:
    """Baseline stockout payload with M3.4 kernel keys."""
    base: dict[str, Any] = {
        "stockout_units": 10,
        "affected_order_count": 3,
        "sla_hours_remaining": 24.0,
        "has_alternate_warehouse": False,
        "expedite_available": True,
        "revenue_at_risk": 500.0,
    }
    base.update(overrides)
    return base


def _call(action: str, payload: dict[str, Any] | None) -> StockoutSimulationResult:
    return simulate_stockout_action(
        incident_id=INCIDENT_ID,
        incident_type=INCIDENT_TYPE_STOCKOUT,
        action_type=action,
        latest_event_payload=payload,
    )


# --- 1. EXPEDITE succeeds when expedite is available ----------------------


def test_expedite_succeeds_when_available() -> None:
    result = _call(
        ACTION_TYPE_EXPEDITE,
        _payload(expedite_available=True, expedite_eta_hours=4.0),
    )
    assert result.status == STATUS_EXECUTED
    assert result.reason_code == REASON_STOCKOUT_SIMULATION_EXECUTED
    assert result.outcome_candidate_json is not None
    assert result.outcome_candidate_json["sla_preserved"] is True
    assert result.outcome_candidate_json["delay_hours"] == 4.0
    assert result.outcome_candidate_json["cost_actual"] == 250.0
    assert result.outcome_candidate_json["outcome_status"] == (
        OUTCOME_CANDIDATE_RESOLVED
    )
    assert result.response_payload_json["executed"] is True
    assert result.response_payload_json["expedite_eta_hours"] == 4.0


def test_expedite_uses_payload_cost_when_provided() -> None:
    result = _call(
        ACTION_TYPE_EXPEDITE,
        _payload(estimated_expedite_cost=600.0),
    )
    assert result.status == STATUS_EXECUTED
    assert result.outcome_candidate_json["cost_actual"] == 600.0


def test_expedite_breaches_sla_when_eta_exceeds_remaining() -> None:
    result = _call(
        ACTION_TYPE_EXPEDITE,
        _payload(expedite_eta_hours=8.0, sla_hours_remaining=4.0),
    )
    assert result.status == STATUS_EXECUTED
    assert result.outcome_candidate_json["sla_preserved"] is False


# --- 2. EXPEDITE fails when unavailable -----------------------------------


def test_expedite_fails_when_unavailable() -> None:
    result = _call(
        ACTION_TYPE_EXPEDITE,
        _payload(expedite_available=False),
    )
    assert result.status == STATUS_FAILED
    assert result.reason_code == REASON_EXPEDITE_UNAVAILABLE
    assert result.outcome_candidate_json is None
    assert result.response_payload_json["executed"] is False


# --- 3. TRANSFER succeeds when alternate warehouse exists -----------------


def test_transfer_succeeds_when_alternate_warehouse_present() -> None:
    result = _call(
        ACTION_TYPE_TRANSFER,
        _payload(has_alternate_warehouse=True, transfer_eta_hours=8.0),
    )
    assert result.status == STATUS_EXECUTED
    assert result.reason_code == REASON_STOCKOUT_SIMULATION_EXECUTED
    assert result.outcome_candidate_json is not None
    assert result.outcome_candidate_json["delay_hours"] == 8.0
    assert result.outcome_candidate_json["cost_actual"] == 100.0
    assert result.outcome_candidate_json["sla_preserved"] is True
    assert result.outcome_candidate_json["outcome_status"] == (
        OUTCOME_CANDIDATE_RESOLVED
    )


def test_transfer_breaches_sla_when_eta_exceeds_remaining() -> None:
    result = _call(
        ACTION_TYPE_TRANSFER,
        _payload(
            has_alternate_warehouse=True,
            transfer_eta_hours=24.0,
            sla_hours_remaining=8.0,
        ),
    )
    assert result.status == STATUS_EXECUTED
    assert result.outcome_candidate_json["sla_preserved"] is False


# --- 4. TRANSFER fails when alternate warehouse is absent ----------------


def test_transfer_fails_when_alternate_warehouse_absent() -> None:
    result = _call(
        ACTION_TYPE_TRANSFER,
        _payload(has_alternate_warehouse=False),
    )
    assert result.status == STATUS_FAILED
    assert result.reason_code == REASON_TRANSFER_UNAVAILABLE
    assert result.outcome_candidate_json is None
    assert result.response_payload_json["executed"] is False


# --- 5. COMPENSATE executes deterministically -----------------------------


def test_compensate_executes_with_default_cost_rule() -> None:
    # default cost: 75 + 10 * 3 + 2 * 10 = 125
    result = _call(
        ACTION_TYPE_COMPENSATE,
        _payload(
            stockout_units=10,
            affected_order_count=3,
            estimated_compensation_cost=None,
        ),
    )
    assert result.status == STATUS_EXECUTED
    assert result.reason_code == REASON_STOCKOUT_SIMULATION_EXECUTED
    assert result.outcome_candidate_json is not None
    assert result.outcome_candidate_json["cost_actual"] == 125.0
    assert result.outcome_candidate_json["sla_preserved"] is False
    assert result.outcome_candidate_json["outcome_status"] == (
        OUTCOME_CANDIDATE_MITIGATED
    )


def test_compensate_uses_payload_cost_when_provided() -> None:
    result = _call(
        ACTION_TYPE_COMPENSATE,
        _payload(estimated_compensation_cost=42.0),
    )
    assert result.status == STATUS_EXECUTED
    assert result.outcome_candidate_json["cost_actual"] == 42.0


# --- 6. NO_ACTION executes deterministically ------------------------------


def test_no_action_executes_when_no_stockout_units() -> None:
    result = _call(
        ACTION_TYPE_NO_ACTION,
        _payload(stockout_units=0, affected_order_count=0),
    )
    assert result.status == STATUS_EXECUTED
    assert result.reason_code == REASON_STOCKOUT_SIMULATION_EXECUTED
    outcome = result.outcome_candidate_json
    assert outcome is not None
    assert outcome["cost_actual"] == 0.0
    assert outcome["delay_hours"] == 0.0
    assert outcome["sla_preserved"] is True
    assert outcome["outcome_status"] == OUTCOME_CANDIDATE_RESOLVED


def test_no_action_executes_with_persisting_stockout() -> None:
    result = _call(
        ACTION_TYPE_NO_ACTION,
        _payload(stockout_units=10),
    )
    assert result.status == STATUS_EXECUTED
    outcome = result.outcome_candidate_json
    assert outcome is not None
    assert outcome["cost_actual"] == 0.0
    assert outcome["sla_preserved"] is False
    assert outcome["delay_hours"] == 48.0
    assert outcome["outcome_status"] == OUTCOME_CANDIDATE_DEGRADED


# --- 7. Unsupported incident type ----------------------------------------


def test_unsupported_incident_type_returns_failed_deterministically() -> None:
    result = simulate_stockout_action(
        incident_id=INCIDENT_ID,
        incident_type="carrier_delay",
        action_type=ACTION_TYPE_EXPEDITE,
        latest_event_payload=_payload(),
    )
    assert result.status == STATUS_FAILED
    assert result.reason_code == REASON_UNSUPPORTED_INCIDENT_TYPE
    assert result.outcome_candidate_json is None
    assert result.incident_type == "carrier_delay"


# --- 8. Unsupported action type ------------------------------------------


def test_unsupported_action_type_returns_failed_deterministically() -> None:
    result = simulate_stockout_action(
        incident_id=INCIDENT_ID,
        incident_type=INCIDENT_TYPE_STOCKOUT,
        action_type="REFUND",
        latest_event_payload=_payload(),
    )
    assert result.status == STATUS_FAILED
    assert result.reason_code == REASON_UNSUPPORTED_ACTION_TYPE
    assert result.outcome_candidate_json is None
    assert result.action_type == "REFUND"


# --- 9. Invalid / missing stockout payload --------------------------------


@pytest.mark.parametrize(
    "key,bad_value",
    [
        ("stockout_units", -1),
        ("affected_order_count", -5),
        ("sla_hours_remaining", -1.0),
        ("transfer_eta_hours", -1.0),
        ("expedite_eta_hours", -1.0),
        ("estimated_transfer_cost", -10.0),
        ("estimated_expedite_cost", -10.0),
        ("estimated_compensation_cost", -10.0),
        ("revenue_at_risk", -10.0),
    ],
)
def test_negative_payload_fields_yield_invalid_payload(
    key: str, bad_value: Any
) -> None:
    result = _call(
        ACTION_TYPE_EXPEDITE,
        _payload(**{key: bad_value}),
    )
    assert result.status == STATUS_FAILED
    assert result.reason_code == REASON_INVALID_STOCKOUT_PAYLOAD
    assert result.outcome_candidate_json is None


def test_missing_payload_falls_through_to_defaults_and_executes() -> None:
    """An empty / None payload must not crash. The simulator picks
    deterministic defaults (`expedite_available=True` by default,
    so EXPEDITE succeeds with the default eta and cost)."""
    for empty in ({}, None):
        result = simulate_stockout_action(
            incident_id=INCIDENT_ID,
            incident_type=INCIDENT_TYPE_STOCKOUT,
            action_type=ACTION_TYPE_EXPEDITE,
            latest_event_payload=empty,
        )
        assert result.status == STATUS_EXECUTED
        assert result.outcome_candidate_json["cost_actual"] == 250.0
        assert result.outcome_candidate_json["delay_hours"] == 4.0
        # `sla_hours_remaining` unknown ⇒ assume preserved.
        assert result.outcome_candidate_json["sla_preserved"] is True


# --- 10. Result is frozen / immutable ------------------------------------


def test_result_is_a_frozen_dataclass() -> None:
    assert dataclasses.is_dataclass(StockoutSimulationResult)
    params = StockoutSimulationResult.__dataclass_params__  # type: ignore[attr-defined]
    assert params.frozen is True


def test_result_mutation_raises() -> None:
    result = _call(ACTION_TYPE_NO_ACTION, _payload(stockout_units=0))
    with pytest.raises(dataclasses.FrozenInstanceError):
        result.status = STATUS_FAILED  # type: ignore[misc]
    with pytest.raises(dataclasses.FrozenInstanceError):
        result.reason_code = "TAMPERED"  # type: ignore[misc]


# --- 11. Reason codes from closed vocabulary ------------------------------


def test_reason_code_vocabulary_is_exact() -> None:
    assert set(STOCKOUT_SIMULATOR_REASON_CODES) == {
        REASON_STOCKOUT_SIMULATION_EXECUTED,
        REASON_EXPEDITE_UNAVAILABLE,
        REASON_TRANSFER_UNAVAILABLE,
        REASON_UNSUPPORTED_INCIDENT_TYPE,
        REASON_UNSUPPORTED_ACTION_TYPE,
        REASON_INVALID_STOCKOUT_PAYLOAD,
    }


def test_status_vocabulary_is_exact_two_value_subset() -> None:
    assert set(STOCKOUT_SIMULATOR_STATUSES) == {
        STATUS_EXECUTED,
        STATUS_FAILED,
    }


def test_action_vocabulary_matches_canonical_m3_4_set() -> None:
    """Local mirror must equal the canonical M3.4 stockout actions
    tuple — drift would mean the simulator can simulate an action
    the kernel does not produce, or vice versa."""
    assert set(STOCKOUT_SIMULATOR_ACTIONS) == set(STOCKOUT_ACTIONS)


@pytest.mark.parametrize(
    "incident_type,action_type,payload",
    [
        (INCIDENT_TYPE_STOCKOUT, ACTION_TYPE_EXPEDITE, {}),
        (
            INCIDENT_TYPE_STOCKOUT,
            ACTION_TYPE_EXPEDITE,
            {"expedite_available": False},
        ),
        (
            INCIDENT_TYPE_STOCKOUT,
            ACTION_TYPE_TRANSFER,
            {"has_alternate_warehouse": True},
        ),
        (
            INCIDENT_TYPE_STOCKOUT,
            ACTION_TYPE_TRANSFER,
            {"has_alternate_warehouse": False},
        ),
        (
            INCIDENT_TYPE_STOCKOUT,
            ACTION_TYPE_COMPENSATE,
            {"stockout_units": 1, "affected_order_count": 1},
        ),
        (INCIDENT_TYPE_STOCKOUT, ACTION_TYPE_NO_ACTION, {"stockout_units": 0}),
        (INCIDENT_TYPE_STOCKOUT, ACTION_TYPE_NO_ACTION, {"stockout_units": 5}),
        ("carrier_delay", ACTION_TYPE_EXPEDITE, {}),
        (INCIDENT_TYPE_STOCKOUT, "REFUND", {}),
        (INCIDENT_TYPE_STOCKOUT, ACTION_TYPE_EXPEDITE, {"stockout_units": -1}),
    ],
)
def test_every_returned_reason_code_is_in_closed_vocabulary(
    incident_type: str,
    action_type: str,
    payload: dict[str, Any],
) -> None:
    result = simulate_stockout_action(
        incident_id=INCIDENT_ID,
        incident_type=incident_type,
        action_type=action_type,
        latest_event_payload=payload,
    )
    assert result.reason_code in STOCKOUT_SIMULATOR_REASON_CODES
    assert result.status in STOCKOUT_SIMULATOR_STATUSES
    assert result.simulator_version == SIMULATOR_VERSION


# --- 12. No chain-of-thought / prompt / LLM-shaped fields ----------------


_FORBIDDEN_KEY_SUBSTRINGS = (
    "chain_of_thought",
    "reasoning",
    "thought_process",
    "prompt",
    "llm_response",
    "completion",
    "tokens",
)


def _flatten_keys(obj: Any) -> list[str]:
    """Collect every key name in a nested dict/list."""
    keys: list[str] = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            keys.append(str(k))
            keys.extend(_flatten_keys(v))
    elif isinstance(obj, list):
        for item in obj:
            keys.extend(_flatten_keys(item))
    return keys


@pytest.mark.parametrize(
    "action,payload",
    [
        (ACTION_TYPE_EXPEDITE, {}),
        (ACTION_TYPE_EXPEDITE, {"expedite_available": False}),
        (ACTION_TYPE_TRANSFER, {"has_alternate_warehouse": True}),
        (ACTION_TYPE_TRANSFER, {"has_alternate_warehouse": False}),
        (ACTION_TYPE_COMPENSATE, {"stockout_units": 1}),
        (ACTION_TYPE_NO_ACTION, {"stockout_units": 0}),
        (ACTION_TYPE_NO_ACTION, {"stockout_units": 7}),
    ],
)
def test_payloads_carry_no_chain_of_thought_or_llm_shaped_keys(
    action: str, payload: dict[str, Any]
) -> None:
    result = _call(action, payload or None)
    keys: list[str] = []
    keys.extend(_flatten_keys(result.request_payload_json))
    keys.extend(_flatten_keys(result.response_payload_json))
    if result.outcome_candidate_json is not None:
        keys.extend(_flatten_keys(result.outcome_candidate_json))
    lower_keys = [k.lower() for k in keys]
    for sub in _FORBIDDEN_KEY_SUBSTRINGS:
        for k in lower_keys:
            assert sub not in k, (
                f"forbidden key substring {sub!r} found in payload "
                f"key {k!r} for action {action}"
            )


# --- 13. Numeric outputs are non-negative --------------------------------


@pytest.mark.parametrize(
    "action,payload",
    [
        (ACTION_TYPE_EXPEDITE, {}),
        (
            ACTION_TYPE_EXPEDITE,
            _payload(expedite_eta_hours=8.0, sla_hours_remaining=4.0),
        ),
        (
            ACTION_TYPE_TRANSFER,
            _payload(has_alternate_warehouse=True, transfer_eta_hours=24.0),
        ),
        (ACTION_TYPE_COMPENSATE, _payload(stockout_units=100, affected_order_count=10)),
        (ACTION_TYPE_NO_ACTION, _payload(stockout_units=0)),
        (ACTION_TYPE_NO_ACTION, _payload(stockout_units=5)),
    ],
)
def test_numeric_outputs_are_non_negative(
    action: str, payload: dict[str, Any]
) -> None:
    result = _call(action, payload)
    if result.outcome_candidate_json is None:
        return
    assert result.outcome_candidate_json["cost_actual"] >= 0
    assert result.outcome_candidate_json["delay_hours"] >= 0
    assert isinstance(
        result.outcome_candidate_json["sla_preserved"], bool
    )


# --- 14. Determinism: same input → byte-identical dict output ------------


@pytest.mark.parametrize(
    "action,payload",
    [
        (ACTION_TYPE_EXPEDITE, _payload()),
        (
            ACTION_TYPE_TRANSFER,
            _payload(has_alternate_warehouse=True),
        ),
        (ACTION_TYPE_COMPENSATE, _payload()),
        (ACTION_TYPE_NO_ACTION, _payload(stockout_units=5)),
    ],
)
def test_same_input_gives_byte_identical_dict_output(
    action: str, payload: dict[str, Any]
) -> None:
    p1 = deepcopy(payload)
    p2 = deepcopy(payload)
    r1 = _call(action, p1)
    r2 = _call(action, p2)
    assert r1.request_payload_json == r2.request_payload_json
    assert r1.response_payload_json == r2.response_payload_json
    assert r1.outcome_candidate_json == r2.outcome_candidate_json
    assert r1.reason_code == r2.reason_code
    assert r1.status == r2.status
    assert r1.simulator_version == r2.simulator_version


# --- 15-16. Module-level boundary checks ---------------------------------


_SIMULATOR_PATH = (
    Path(__file__).resolve().parent.parent
    / "app"
    / "services"
    / "stockout_action_simulator.py"
)


def test_simulator_module_does_not_import_l1_or_path_bc_or_llm_sdks() -> None:
    tree = ast.parse(_SIMULATOR_PATH.read_text(encoding="utf-8"))
    forbidden_top_levels = {
        "data",
        "evaluation",
        "src",
        "scripts",
        "tools",
        "backend",
        "action_code_mapper",
        "openai",
        "anthropic",
    }
    forbidden_substrings = (
        "data.cases",
        "evaluation",
        "action_code_mapper",
        "src.event_loop_c",
        "src.session",
        "src.agent_memory",
        "src.adaptive",
        "src.correlator",
        "src.replan",
    )
    offenders: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                top = alias.name.split(".", 1)[0]
                if top in forbidden_top_levels:
                    offenders.append(alias.name)
                for sub in forbidden_substrings:
                    if sub in alias.name:
                        offenders.append(alias.name)
        elif isinstance(node, ast.ImportFrom):
            if node.module is None:
                continue
            top = node.module.split(".", 1)[0]
            if top in forbidden_top_levels:
                offenders.append(node.module)
            for sub in forbidden_substrings:
                if sub in node.module:
                    offenders.append(node.module)
    assert not offenders, (
        f"M5.3 simulator module imports forbidden module(s): "
        f"{offenders}"
    )


@pytest.mark.parametrize(
    "forbidden_call_pattern",
    [
        r"datetime\.now\(",
        r"datetime\.utcnow\(",
        r"\btime\.time\(",
        r"\buuid\.uuid4\(",
        r"\brandom\.",
        r"\bcommit\(",
        r"\brollback\(",
    ],
)
def test_simulator_module_has_no_clock_or_random_or_txn_calls(
    forbidden_call_pattern: str,
) -> None:
    body = _SIMULATOR_PATH.read_text(encoding="utf-8")
    # Strip the module docstring so explanatory prose ("no
    # `random`, no `commit` …") is not flagged.
    no_doc = re.sub(r'^\s*""".*?"""', "", body, count=1, flags=re.DOTALL)
    assert re.search(forbidden_call_pattern, no_doc) is None, (
        f"M5.3 simulator must not call {forbidden_call_pattern!r}; "
        "the simulator is pure / deterministic by contract."
    )


def test_simulator_module_does_not_import_session_or_repositories() -> None:
    tree = ast.parse(_SIMULATOR_PATH.read_text(encoding="utf-8"))
    offenders: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            if node.module is None:
                continue
            if node.module.startswith("backend_ops.app.repositories"):
                offenders.append(node.module)
            if "sqlalchemy" in node.module:
                offenders.append(node.module)
    assert not offenders, (
        f"M5.3 simulator must remain pure; offenders: {offenders}"
    )


# --- 17. M5.3 itself adds no route; surface is the M3.6b + M5.4.2 set ----


def test_m5_3_did_not_introduce_a_new_route() -> None:
    """M5.3 is a pure simulator. The live surface today is the
    M3.6b set plus the M5.4.2 `execute-action` and M5.5.2
    `record-outcome` routes; the simulator module must remain
    importable without changing the surface."""
    expected = {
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
    actual = {
        route.path
        for route in app.routes
        if isinstance(route, Route) and route.path.startswith("/ops")
    }
    assert actual == expected, (
        f"unexpected /ops route diff: {actual ^ expected}"
    )


# --- 18. No evidence-export / future-slice route fragments ---------------


@pytest.mark.parametrize(
    "fragment",
    ["/evidence-export", "/export-evidence", "/observed-outcomes"],
)
def test_forbidden_route_fragments_are_absent(fragment: str) -> None:
    illegal: list[tuple[str, str]] = []
    for route in app.routes:
        if not isinstance(route, Route):
            continue
        if fragment in route.path:
            for method in route.methods or set():
                illegal.append((route.path, method))
    assert not illegal, (
        f"M5.3 must not register any route containing {fragment!r}; "
        f"saw: {illegal}"
    )


@pytest.mark.parametrize("forbidden_method", ["PUT", "PATCH", "DELETE"])
def test_no_put_patch_delete_under_ops_after_m5_3(
    forbidden_method: str,
) -> None:
    illegal: list[str] = []
    for route in app.routes:
        if not isinstance(route, Route):
            continue
        if not route.path.startswith("/ops"):
            continue
        if forbidden_method in (route.methods or set()):
            illegal.append(route.path)
    assert not illegal, illegal
