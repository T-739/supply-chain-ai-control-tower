"""M5.2 tests for the execution-precondition pure service.

Pure-Python tests — no DB session, no FastAPI client. Construct
`PolicyDecision` and `HumanDecision` instances directly and call
`evaluate_execution_preconditions(...)`.
"""

from __future__ import annotations

import ast
import dataclasses
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from starlette.routing import Route

from backend_ops.app.main import app
from backend_ops.app.models.operations import HumanDecision
from backend_ops.app.models.recommendations import PolicyDecision
from backend_ops.app.services.execution_preconditions import (
    DECISION_SOURCE_HUMAN_DECISION,
    DECISION_SOURCE_NONE,
    DECISION_SOURCE_POLICY_ROUTE,
    EXECUTION_PRECONDITION_DECISION_SOURCES,
    EXECUTION_PRECONDITION_REASON_CODES,
    ExecutionPreconditionResult,
    REASON_HUMAN_APPROVED_ALLOWED,
    REASON_HUMAN_DECISION_REQUIRED,
    REASON_HUMAN_MORE_INFO_BLOCKED,
    REASON_HUMAN_OVERRIDE_ALLOWED,
    REASON_HUMAN_REJECTED_BLOCKED,
    REASON_POLICY_AUTO_EXECUTE_ALLOWED,
    REASON_POLICY_DECISION_REQUIRED,
    REASON_UNSUPPORTED_HUMAN_DECISION_BLOCKED,
    REASON_UNSUPPORTED_POLICY_ROUTE_BLOCKED,
    evaluate_execution_preconditions,
)

INCIDENT_ID = "inc_m5_2_probe"
T0 = datetime(2026, 5, 4, tzinfo=timezone.utc)


# --- Construction helpers --------------------------------------------------


def _policy(*, route: str, pol_id: str = "pdec_001") -> PolicyDecision:
    """Build a `PolicyDecision` instance without a DB session.

    The unique / CHECK constraints are DB-side; SQLAlchemy lets us
    instantiate the model in memory without enforcing them, which is
    fine for a pure-service unit test. Field set mirrors the M3.2
    model.
    """
    return PolicyDecision(
        id=pol_id,
        incident_id=INCIDENT_ID,
        recommendation_id="rec_001",
        route=route,
        risk_level="MEDIUM",
        reason_code="HIGH_SEVERITY",
        policy_version="stockout_policy_v1",
        created_at=T0,
    )


def _human(
    *,
    decision_type: str,
    signed_at: datetime,
    hd_id: str = "hdec_001",
    selected_action_type: str | None = "TRANSFER",
    rationale: str | None = "ok",
) -> HumanDecision:
    return HumanDecision(
        id=hd_id,
        incident_id=INCIDENT_ID,
        user_id="user_ops_manager",
        role="OPS_MANAGER",
        decision_type=decision_type,
        selected_action_type=selected_action_type,
        rationale=rationale,
        signed_at=signed_at,
    )


# --- 1. No policy decision blocks ------------------------------------------


def test_no_policy_decision_blocks() -> None:
    result = evaluate_execution_preconditions(
        policy_decision=None,
        human_decisions=[],
    )
    assert result.allowed is False
    assert result.reason_code == REASON_POLICY_DECISION_REQUIRED
    assert result.policy_route is None
    assert result.policy_decision_id is None
    assert result.human_decision_id is None
    assert result.human_decision_type is None
    assert result.decision_source == DECISION_SOURCE_NONE


def test_no_policy_decision_blocks_even_with_approve_history() -> None:
    """A pre-existing APPROVE row does not bypass the missing-policy
    gate. Without a policy decision, execution is blocked."""
    result = evaluate_execution_preconditions(
        policy_decision=None,
        human_decisions=[
            _human(decision_type="APPROVE", signed_at=T0),
        ],
    )
    assert result.allowed is False
    assert result.reason_code == REASON_POLICY_DECISION_REQUIRED


# --- 2. AUTO_EXECUTE allows ------------------------------------------------


def test_auto_execute_allows_without_human_decision() -> None:
    pol = _policy(route="AUTO_EXECUTE", pol_id="pdec_auto")
    result = evaluate_execution_preconditions(
        policy_decision=pol,
        human_decisions=[],
    )
    assert result.allowed is True
    assert result.reason_code == REASON_POLICY_AUTO_EXECUTE_ALLOWED
    assert result.policy_route == "AUTO_EXECUTE"
    assert result.policy_decision_id == "pdec_auto"
    assert result.human_decision_id is None
    assert result.human_decision_type is None
    assert result.decision_source == DECISION_SOURCE_POLICY_ROUTE


def test_auto_execute_ignores_human_decisions() -> None:
    """The contract trusts the policy route. A REJECT history must
    not block an AUTO_EXECUTE incident — that combination is
    pathological and should be caught earlier in the pipeline."""
    pol = _policy(route="AUTO_EXECUTE")
    result = evaluate_execution_preconditions(
        policy_decision=pol,
        human_decisions=[
            _human(decision_type="REJECT", signed_at=T0, rationale="no"),
        ],
    )
    assert result.allowed is True
    assert result.reason_code == REASON_POLICY_AUTO_EXECUTE_ALLOWED
    # No human decision was inspected.
    assert result.human_decision_id is None
    assert result.human_decision_type is None


# --- 3. HUMAN_REQUIRED with no human decision blocks ----------------------


def test_human_required_with_no_human_decision_blocks() -> None:
    pol = _policy(route="HUMAN_REQUIRED", pol_id="pdec_hr")
    result = evaluate_execution_preconditions(
        policy_decision=pol,
        human_decisions=[],
    )
    assert result.allowed is False
    assert result.reason_code == REASON_HUMAN_DECISION_REQUIRED
    assert result.policy_route == "HUMAN_REQUIRED"
    assert result.policy_decision_id == "pdec_hr"
    assert result.human_decision_id is None
    assert result.human_decision_type is None
    assert result.decision_source == DECISION_SOURCE_HUMAN_DECISION


# --- 4. HUMAN_REQUIRED + APPROVE allows -----------------------------------


def test_human_required_with_latest_approve_allows() -> None:
    pol = _policy(route="HUMAN_REQUIRED")
    result = evaluate_execution_preconditions(
        policy_decision=pol,
        human_decisions=[
            _human(
                decision_type="APPROVE",
                signed_at=T0,
                hd_id="hdec_approve",
            ),
        ],
    )
    assert result.allowed is True
    assert result.reason_code == REASON_HUMAN_APPROVED_ALLOWED
    assert result.human_decision_id == "hdec_approve"
    assert result.human_decision_type == "APPROVE"
    assert result.decision_source == DECISION_SOURCE_HUMAN_DECISION


# --- 5. HUMAN_REQUIRED + OVERRIDE allows ----------------------------------


def test_human_required_with_latest_override_allows() -> None:
    pol = _policy(route="HUMAN_REQUIRED")
    result = evaluate_execution_preconditions(
        policy_decision=pol,
        human_decisions=[
            _human(
                decision_type="OVERRIDE",
                signed_at=T0,
                hd_id="hdec_override",
                rationale="manager override",
            ),
        ],
    )
    assert result.allowed is True
    assert result.reason_code == REASON_HUMAN_OVERRIDE_ALLOWED
    assert result.human_decision_id == "hdec_override"
    assert result.human_decision_type == "OVERRIDE"


# --- 6. HUMAN_REQUIRED + REJECT blocks ------------------------------------


def test_human_required_with_latest_reject_blocks() -> None:
    pol = _policy(route="HUMAN_REQUIRED")
    result = evaluate_execution_preconditions(
        policy_decision=pol,
        human_decisions=[
            _human(
                decision_type="REJECT",
                signed_at=T0,
                hd_id="hdec_reject",
                rationale="not safe",
            ),
        ],
    )
    assert result.allowed is False
    assert result.reason_code == REASON_HUMAN_REJECTED_BLOCKED
    assert result.human_decision_id == "hdec_reject"
    assert result.human_decision_type == "REJECT"


# --- 7. HUMAN_REQUIRED + REQUEST_MORE_INFO blocks -------------------------


def test_human_required_with_latest_request_more_info_blocks() -> None:
    pol = _policy(route="HUMAN_REQUIRED")
    result = evaluate_execution_preconditions(
        policy_decision=pol,
        human_decisions=[
            _human(
                decision_type="REQUEST_MORE_INFO",
                signed_at=T0,
                hd_id="hdec_more_info",
                rationale=None,
            ),
        ],
    )
    assert result.allowed is False
    assert result.reason_code == REASON_HUMAN_MORE_INFO_BLOCKED
    assert result.human_decision_id == "hdec_more_info"
    assert result.human_decision_type == "REQUEST_MORE_INFO"


# --- 8. Latest human decision wins ----------------------------------------


def test_older_approve_then_newer_request_more_info_blocks() -> None:
    """An older APPROVE followed by a newer REQUEST_MORE_INFO must
    block — the latest decision is what counts.
    """
    pol = _policy(route="HUMAN_REQUIRED")
    older = _human(
        decision_type="APPROVE",
        signed_at=T0,
        hd_id="hdec_001_approve",
    )
    newer = _human(
        decision_type="REQUEST_MORE_INFO",
        signed_at=T0 + timedelta(minutes=5),
        hd_id="hdec_002_more_info",
        rationale=None,
    )
    # Order in the input list must not matter.
    result_a = evaluate_execution_preconditions(
        policy_decision=pol, human_decisions=[older, newer]
    )
    result_b = evaluate_execution_preconditions(
        policy_decision=pol, human_decisions=[newer, older]
    )
    for result in (result_a, result_b):
        assert result.allowed is False
        assert result.reason_code == REASON_HUMAN_MORE_INFO_BLOCKED
        assert result.human_decision_id == "hdec_002_more_info"
        assert result.human_decision_type == "REQUEST_MORE_INFO"


def test_older_reject_then_newer_override_allows() -> None:
    """An older REJECT followed by a newer OVERRIDE must allow."""
    pol = _policy(route="HUMAN_REQUIRED")
    older = _human(
        decision_type="REJECT",
        signed_at=T0,
        hd_id="hdec_001_reject",
        rationale="risky",
    )
    newer = _human(
        decision_type="OVERRIDE",
        signed_at=T0 + timedelta(hours=1),
        hd_id="hdec_002_override",
        rationale="approved by senior ops",
    )
    result = evaluate_execution_preconditions(
        policy_decision=pol, human_decisions=[older, newer]
    )
    assert result.allowed is True
    assert result.reason_code == REASON_HUMAN_OVERRIDE_ALLOWED
    assert result.human_decision_id == "hdec_002_override"
    assert result.human_decision_type == "OVERRIDE"


# --- 9. Tie-break is deterministic ----------------------------------------


def test_tie_break_by_id_when_signed_at_matches() -> None:
    """When two human decisions share the same `signed_at`, the
    contract picks the lexicographically-greater `id`.
    """
    pol = _policy(route="HUMAN_REQUIRED")
    a = _human(
        decision_type="REJECT",
        signed_at=T0,
        hd_id="hdec_aaa",
        rationale="no",
    )
    b = _human(
        decision_type="APPROVE",
        signed_at=T0,
        hd_id="hdec_zzz",
    )
    # In any input order, hdec_zzz wins (lexicographically greater).
    result_ab = evaluate_execution_preconditions(
        policy_decision=pol, human_decisions=[a, b]
    )
    result_ba = evaluate_execution_preconditions(
        policy_decision=pol, human_decisions=[b, a]
    )
    for result in (result_ab, result_ba):
        assert result.allowed is True
        assert result.reason_code == REASON_HUMAN_APPROVED_ALLOWED
        assert result.human_decision_id == "hdec_zzz"


def test_repeated_calls_are_deterministic() -> None:
    pol = _policy(route="HUMAN_REQUIRED")
    history = [
        _human(
            decision_type="REJECT",
            signed_at=T0,
            hd_id="hdec_a",
            rationale="x",
        ),
        _human(
            decision_type="APPROVE",
            signed_at=T0 + timedelta(minutes=1),
            hd_id="hdec_b",
        ),
        _human(
            decision_type="REQUEST_MORE_INFO",
            signed_at=T0 + timedelta(minutes=2),
            hd_id="hdec_c",
            rationale=None,
        ),
    ]
    results = {
        evaluate_execution_preconditions(
            policy_decision=pol, human_decisions=list(history)
        )
        for _ in range(5)
    }
    assert len(results) == 1, (
        f"expected one canonical result over five calls; got {results}"
    )


# --- 10. Reason codes from closed vocabulary ------------------------------


def test_reason_code_vocabulary_is_exact() -> None:
    assert set(EXECUTION_PRECONDITION_REASON_CODES) == {
        REASON_POLICY_DECISION_REQUIRED,
        REASON_POLICY_AUTO_EXECUTE_ALLOWED,
        REASON_HUMAN_DECISION_REQUIRED,
        REASON_HUMAN_APPROVED_ALLOWED,
        REASON_HUMAN_OVERRIDE_ALLOWED,
        REASON_HUMAN_REJECTED_BLOCKED,
        REASON_HUMAN_MORE_INFO_BLOCKED,
        REASON_UNSUPPORTED_POLICY_ROUTE_BLOCKED,
        REASON_UNSUPPORTED_HUMAN_DECISION_BLOCKED,
    }


def test_decision_source_vocabulary_is_exact() -> None:
    assert set(EXECUTION_PRECONDITION_DECISION_SOURCES) == {
        DECISION_SOURCE_NONE,
        DECISION_SOURCE_POLICY_ROUTE,
        DECISION_SOURCE_HUMAN_DECISION,
    }


@pytest.mark.parametrize(
    "policy_decision,human_decisions",
    [
        (None, []),
        (_policy(route="AUTO_EXECUTE"), []),
        (_policy(route="HUMAN_REQUIRED"), []),
        (
            _policy(route="HUMAN_REQUIRED"),
            [_human(decision_type="APPROVE", signed_at=T0)],
        ),
        (
            _policy(route="HUMAN_REQUIRED"),
            [
                _human(
                    decision_type="OVERRIDE",
                    signed_at=T0,
                    rationale="ok",
                )
            ],
        ),
        (
            _policy(route="HUMAN_REQUIRED"),
            [
                _human(
                    decision_type="REJECT",
                    signed_at=T0,
                    rationale="no",
                )
            ],
        ),
        (
            _policy(route="HUMAN_REQUIRED"),
            [
                _human(
                    decision_type="REQUEST_MORE_INFO",
                    signed_at=T0,
                    rationale=None,
                )
            ],
        ),
    ],
)
def test_every_returned_reason_code_is_in_closed_vocabulary(
    policy_decision: PolicyDecision | None,
    human_decisions: list[HumanDecision],
) -> None:
    result = evaluate_execution_preconditions(
        policy_decision=policy_decision,
        human_decisions=human_decisions,
    )
    assert result.reason_code in EXECUTION_PRECONDITION_REASON_CODES
    assert result.decision_source in EXECUTION_PRECONDITION_DECISION_SOURCES


# --- Defensive fallthroughs -----------------------------------------------


def test_unsupported_policy_route_blocks() -> None:
    """A widened `policy_decisions.route` value (which the DB CHECK
    currently forbids) must be treated as a block, not silently
    allowed.
    """
    pol = _policy(route="WIDENED_FUTURE_ROUTE", pol_id="pdec_wide")
    result = evaluate_execution_preconditions(
        policy_decision=pol,
        human_decisions=[],
    )
    assert result.allowed is False
    assert result.reason_code == REASON_UNSUPPORTED_POLICY_ROUTE_BLOCKED
    assert result.policy_route == "WIDENED_FUTURE_ROUTE"
    assert result.policy_decision_id == "pdec_wide"


def test_unsupported_human_decision_blocks() -> None:
    pol = _policy(route="HUMAN_REQUIRED")
    bad = _human(
        decision_type="WIDENED_FUTURE_DECISION",
        signed_at=T0,
        hd_id="hdec_wide",
        rationale="x",
    )
    result = evaluate_execution_preconditions(
        policy_decision=pol,
        human_decisions=[bad],
    )
    assert result.allowed is False
    assert result.reason_code == REASON_UNSUPPORTED_HUMAN_DECISION_BLOCKED
    assert result.human_decision_id == "hdec_wide"
    assert result.human_decision_type == "WIDENED_FUTURE_DECISION"


# --- 11. Result is frozen / immutable ------------------------------------


def test_result_is_a_frozen_dataclass() -> None:
    assert dataclasses.is_dataclass(ExecutionPreconditionResult)
    # `dataclasses.fields` works on the class; frozen-ness is a
    # parameter of the @dataclass decorator and shows up via the
    # internal __dataclass_params__ attribute.
    params = ExecutionPreconditionResult.__dataclass_params__  # type: ignore[attr-defined]
    assert params.frozen is True


def test_result_mutation_raises() -> None:
    result = evaluate_execution_preconditions(
        policy_decision=_policy(route="AUTO_EXECUTE"),
        human_decisions=[],
    )
    with pytest.raises(dataclasses.FrozenInstanceError):
        result.allowed = False  # type: ignore[misc]
    with pytest.raises(dataclasses.FrozenInstanceError):
        result.reason_code = "TAMPERED"  # type: ignore[misc]


# --- 12. Service module imports are clean ---------------------------------


_SERVICE_PATH = (
    Path(__file__).resolve().parent.parent
    / "app"
    / "services"
    / "execution_preconditions.py"
)


def test_service_module_does_not_import_l1_or_path_bc_or_llm_sdks() -> None:
    tree = ast.parse(_SERVICE_PATH.read_text(encoding="utf-8"))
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
        f"M5.2 service module imports forbidden module(s): "
        f"{offenders}"
    )


def test_service_module_does_not_call_commit_or_rollback() -> None:
    """Pure service: no transaction boundary call. The future M5.3
    endpoint owns commit/rollback via the FastAPI dependency."""
    body = _SERVICE_PATH.read_text(encoding="utf-8")
    for forbidden in ("commit(", "rollback("):
        assert forbidden not in body, (
            f"M5.2 service module must not call {forbidden!r}; "
            "transaction boundaries belong to the FastAPI dependency."
        )


def test_service_module_does_not_import_session_or_repositories() -> None:
    """Pure service: no SQLAlchemy session, no repository."""
    tree = ast.parse(_SERVICE_PATH.read_text(encoding="utf-8"))
    offenders: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            if node.module is None:
                continue
            if node.module.startswith("backend_ops.app.repositories"):
                offenders.append(node.module)
            if "sqlalchemy.orm" in node.module:
                # Only the model package's own typing usage is allowed
                # — and our service does not import from sqlalchemy.orm
                # directly.
                offenders.append(node.module)
    assert not offenders, (
        f"M5.2 service module must remain pure; offenders: {offenders}"
    )


# --- 13. M5.2 itself adds no route; surface is the M3.6b + M5.4.2 set ----


def test_m5_2_did_not_introduce_a_new_route() -> None:
    """M5.2 is route-free. The live surface today contains the
    M3.6b set plus the M5.4.2 `execute-action` and M5.5.2
    `record-outcome` routes; the M5.2 service module must remain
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


# --- 14. record-outcome route exists exactly once and is POST only -------


def test_record_outcome_route_exists_exactly_once_and_is_post_only() -> None:
    """The M5.5.2 route is registered exactly once on
    `/ops/incidents/{incident_id}/record-outcome` with method POST.
    PUT/PATCH/DELETE on the same path are forbidden."""
    matches: list[tuple[str, str]] = []
    for route in app.routes:
        if not isinstance(route, Route):
            continue
        if route.path != "/ops/incidents/{incident_id}/record-outcome":
            continue
        for method in route.methods or set():
            if method in {"GET", "POST", "PUT", "PATCH", "DELETE"}:
                matches.append((route.path, method))
    assert matches == [
        ("/ops/incidents/{incident_id}/record-outcome", "POST")
    ], f"unexpected record-outcome registrations: {matches}"


@pytest.mark.parametrize("forbidden_method", ["PUT", "PATCH", "DELETE"])
def test_no_put_patch_delete_under_ops_after_m5_2a(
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
