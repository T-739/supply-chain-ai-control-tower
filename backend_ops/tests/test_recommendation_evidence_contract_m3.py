"""M3.7 evidence-ref / payload contract tests.

Locks the minimum-shape contract for the four `recommendations`
JSONB columns and the `audit_logs.after_json` shape for the
`recommendation.run` event, per
`docs/product/M3_7_EVIDENCE_REF_CONTRACT.md`.

Coverage areas (mirroring the M3.7 prompt §5):

A. Service-level evidence tests
B. Audit compactness tests
C. Endpoint response evidence tests
D. Boundary tests
"""

from __future__ import annotations

from datetime import datetime, timezone
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi.testclient import TestClient
from starlette.routing import Route

from backend_ops.app.core.recommendation_constants import (
    POLICY_REASON_CODES,
    POLICY_ROUTES,
    RISK_LEVELS,
    STOCKOUT_ACTIONS,
    STOCKOUT_DEFAULT_COMPENSATE_COST,
    STOCKOUT_DEFAULT_EXPEDITE_COST,
    STOCKOUT_DEFAULT_NO_ACTION_COST,
    STOCKOUT_DEFAULT_TRANSFER_COST,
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
from backend_ops.app.db.dependencies import get_db_session
from backend_ops.app.kernels.stockout_rules import (
    _STOCKOUT_RATIONALE_SUMMARIES,
    recommend_for_stockout,
)
from backend_ops.app.main import app
from backend_ops.app.models.operations import AuditLog, Event, Incident
from backend_ops.app.models.recommendations import (
    PolicyDecision,
    Recommendation,
)
from backend_ops.app.schemas.recommendation_kernel import (
    StockoutRecommendationInput,
)
from backend_ops.app.services.recommendations import (
    run_stockout_recommendation,
)

# Reuse the FakeSession + helpers from the M3.6a service tests.
from backend_ops.tests.test_recommendation_service_m3 import (
    FakeSession,
    _make_event,
    _make_incident,
    _seed_with_incident,
    _utc,
)

ROUTE_PATH = "/ops/incidents/{incident_id}/run-recommendation"
SEED_USER_EMAIL = "ops_manager@example.com"


@pytest.fixture(autouse=True)
def _patch_prompt_version_lookup_contract(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Autouse: stub the M3.9b prompt-version lookup so service-level
    helpers (`_service_run`) and API-level helpers (`_wire_repos`)
    both see a PASSING prompt version. The API helper re-patches it
    with a SimpleNamespace; the autouse default keeps service-level
    runs honest.
    """
    from types import SimpleNamespace

    pv_stub = SimpleNamespace(id="pv_stockout_recommender_1_0")
    monkeypatch.setattr(
        "backend_ops.app.repositories.prompt_versions."
        "get_latest_passing_for_target_agent",
        lambda session, target_agent: pv_stub,
    )


# --- Helpers (API-level) --------------------------------------------------


class _ApiFakeSession:
    """API-side fake session — mirror of the M3.6b API test shape.

    Implements `add` / `get` / `flush` / `commit` / `rollback` /
    `close`. Events / incidents / users come from monkeypatched
    repos so this fake never sees a `select(...)` statement.
    """

    def __init__(self) -> None:
        self.added: list[Any] = []
        self.committed = False
        self.closed = False

    def add(self, obj: Any) -> None:
        self.added.append(obj)

    def flush(self) -> None:
        now = datetime(2026, 5, 4, 9, 0, 0, tzinfo=timezone.utc)
        for obj in self.added:
            if isinstance(obj, Recommendation) and obj.created_at is None:
                obj.created_at = now
            elif isinstance(obj, PolicyDecision) and obj.created_at is None:
                obj.created_at = now
            elif isinstance(obj, AuditLog) and obj.created_at is None:
                obj.created_at = now

    def commit(self) -> None:
        self.committed = True

    def rollback(self) -> None:
        pass

    def close(self) -> None:
        self.closed = True

    def get(self, model: type, ident: str) -> Any | None:
        for obj in self.added:
            if isinstance(obj, model) and getattr(obj, "id", None) == ident:
                return obj
        return None


def _make_user():
    return SimpleNamespace(
        id="user_ops_manager",
        organization_id="org_demo_control_tower",
        role_id="role_ops_manager",
        email=SEED_USER_EMAIL,
        display_name="ops_manager",
        is_active=True,
        role=SimpleNamespace(
            id="role_ops_manager",
            name="OPS_MANAGER",
            description=None,
        ),
    )


def _orm_incident_and_event(payload: dict[str, Any] | None = None) -> tuple[
    Incident, Event
]:
    incident = _make_incident(severity="MEDIUM")
    event = _make_event(
        event_id="evt_1",
        incident_id=incident.id,
        received_at=_utc(2026, 5, 1),
        payload=payload
        or {
            "stockout_units": 10,
            "has_alternate_warehouse": True,
            "transfer_eta_hours": 4.0,
        },
    )
    return incident, event


@pytest.fixture()
def api_session_holder():
    holder: dict = {"session": None}

    def _override():
        session = _ApiFakeSession()
        holder["session"] = session
        try:
            yield session
            session.commit()
        except Exception:
            session.rollback()
            raise
        finally:
            session.close()

    app.dependency_overrides[get_db_session] = _override
    try:
        yield holder
    finally:
        app.dependency_overrides.pop(get_db_session, None)


@pytest.fixture()
def client(api_session_holder):
    return TestClient(app, raise_server_exceptions=False)


def _wire_repos(monkeypatch: pytest.MonkeyPatch, payload=None):
    from types import SimpleNamespace

    incident, event = _orm_incident_and_event(payload=payload)
    monkeypatch.setattr(
        "backend_ops.app.repositories.incidents.get_by_id",
        lambda session, ident: incident if ident == incident.id else None,
    )
    monkeypatch.setattr(
        "backend_ops.app.repositories.events.list_for_incident",
        lambda session, incident_id: [event],
    )
    monkeypatch.setattr(
        "backend_ops.app.repositories.users.get_by_email",
        lambda session, email: _make_user(),
    )
    # M3.9b: stub the prompt-version lookup so the run service finds
    # a PASSING row.
    pv_stub = SimpleNamespace(id="pv_stockout_recommender_1_0")
    monkeypatch.setattr(
        "backend_ops.app.repositories.prompt_versions."
        "get_latest_passing_for_target_agent",
        lambda session, target_agent: pv_stub,
    )
    return incident, event


def _post_run(client: TestClient, incident_id: str = "inc_a"):
    return client.post(
        ROUTE_PATH.format(incident_id=incident_id),
        headers={"X-Demo-User-Email": SEED_USER_EMAIL},
    )


# --- A. Service-level evidence tests --------------------------------------


def _service_run(
    *,
    payload: dict[str, Any] | None = None,
    severity: str = "MEDIUM",
    extra_events: list[Event] | None = None,
):
    events = [
        _make_event(
            event_id="evt_1",
            incident_id="inc_a",
            received_at=_utc(2026, 5, 1),
            payload=payload
            or {
                "stockout_units": 10,
                "has_alternate_warehouse": True,
                "transfer_eta_hours": 4.0,
            },
        )
    ]
    if extra_events is not None:
        events.extend(extra_events)
    session, _ = _seed_with_incident(severity=severity, events=events)
    return run_stockout_recommendation(session, "inc_a"), session


def test_governance_evidence_refs_include_incident_ref() -> None:
    result, _ = _service_run()
    refs = result.recommendation.governance_truth_json["evidence_refs"]
    assert "incident:inc_a" in refs


def test_governance_evidence_refs_include_latest_event_ref() -> None:
    older = _make_event(
        event_id="evt_old",
        incident_id="inc_a",
        received_at=_utc(2026, 4, 30),
        payload={"stockout_units": 1},
    )
    result, _ = _service_run(extra_events=[older])
    refs = result.recommendation.governance_truth_json["evidence_refs"]
    # The seeded latest event in `_service_run` is evt_1 at 2026-05-01.
    assert "event:evt_1" in refs
    assert "event:evt_old" not in refs


def test_governance_evidence_refs_no_event_when_incident_has_no_events() -> None:
    session, _ = _seed_with_incident()  # no events
    result = run_stockout_recommendation(session, "inc_a")
    refs = result.recommendation.governance_truth_json["evidence_refs"]
    assert "incident:inc_a" in refs
    # No event prefix should appear when no events exist.
    assert not any(r.startswith("event:") for r in refs)


def test_governance_evidence_refs_include_at_least_one_stockout_rule_ref() -> None:
    result, _ = _service_run()
    refs = result.recommendation.governance_truth_json["evidence_refs"]
    rule_refs = {
        "stockout_units",
        "affected_order_count",
        "sla_hours_remaining",
        "alternate_warehouse",
        "expedite_available",
        "revenue_at_risk",
        "cost_estimate",
    }
    assert (
        rule_refs & set(refs)
    ), f"expected at least one of {rule_refs}; got {refs}"


def test_governance_evidence_refs_have_no_duplicates() -> None:
    result, _ = _service_run()
    refs = result.recommendation.governance_truth_json["evidence_refs"]
    assert len(refs) == len(set(refs))


def test_latest_event_selection_is_deterministic_by_received_at_then_id() -> None:
    """Tie-broken by `id ASC`: with two events at the same
    `received_at`, the kernel picks the one with the later id."""
    same = _utc(2026, 5, 1, hour=12)
    e_a = _make_event(
        event_id="evt_a",
        incident_id="inc_a",
        received_at=same,
        payload={"stockout_units": 1},
    )
    e_b = _make_event(
        event_id="evt_b",
        incident_id="inc_a",
        received_at=same,
        payload={"stockout_units": 99},
    )
    session, _ = _seed_with_incident(events=[e_b, e_a])
    result = run_stockout_recommendation(session, "inc_a")
    # `evt_b` wins (id ASC tiebreak picks the *last* element which is "evt_b").
    refs = result.recommendation.governance_truth_json["evidence_refs"]
    assert "event:evt_b" in refs
    assert "event:evt_a" not in refs


def test_retrieval_evidence_mode_is_rules_only_no_retrieval() -> None:
    result, _ = _service_run()
    assert (
        result.recommendation.retrieval_evidence_json["mode"]
        == STOCKOUT_RETRIEVAL_MODE_RULES_ONLY
    )
    assert (
        result.recommendation.retrieval_evidence_json["mode"]
        == "rules_only_no_retrieval"
    )


def test_retrieval_evidence_kernel_version_matches_model_version() -> None:
    result, _ = _service_run()
    rec = result.recommendation
    assert (
        rec.retrieval_evidence_json["kernel_version"]
        == STOCKOUT_RULES_MODEL_VERSION
    )
    assert rec.model_version == STOCKOUT_RULES_MODEL_VERSION


def test_retrieval_evidence_refs_match_governance_evidence_refs() -> None:
    result, _ = _service_run()
    rec = result.recommendation
    assert (
        rec.retrieval_evidence_json["evidence_refs"]
        == rec.governance_truth_json["evidence_refs"]
    )


def test_governance_truth_has_required_minimum_fields() -> None:
    result, _ = _service_run()
    gt = result.recommendation.governance_truth_json
    for key in (
        "risk_level",
        "recommended_action",
        "recommended_candidate_type",
        "governance_version",
        "evidence_refs",
    ):
        assert key in gt, f"governance_truth_json missing {key!r}: {gt}"
    assert gt["risk_level"] in RISK_LEVELS
    assert gt["recommended_action"] in STOCKOUT_ACTIONS
    assert gt["recommended_candidate_type"] == STOCKOUT_RECOMMENDED_CANDIDATE_TYPE
    assert gt["governance_version"] == STOCKOUT_RULES_MODEL_VERSION


def test_operations_output_has_required_minimum_fields() -> None:
    result, _ = _service_run()
    ops = result.recommendation.operations_output_json
    for key in (
        "incident_type",
        "stockout_units",
        "affected_order_count",
        "recommended_action",
        "risk_level",
        "rationale_code",
        "rationale_summary",
    ):
        assert key in ops, f"operations_output_json missing {key!r}: {ops}"
    assert ops["incident_type"] == "stockout"
    assert ops["recommended_action"] in STOCKOUT_ACTIONS
    assert ops["risk_level"] in RISK_LEVELS


def test_rationale_summary_matches_closed_mapping() -> None:
    result, _ = _service_run()
    ops = result.recommendation.operations_output_json
    expected = _STOCKOUT_RATIONALE_SUMMARIES.get(ops["rationale_code"], "")
    assert ops["rationale_summary"] == expected
    assert ops["rationale_summary"], "summary must be non-empty for known codes"


@pytest.mark.parametrize(
    "rationale_code",
    [
        STOCKOUT_RATIONALE_NO_STOCKOUT,
        STOCKOUT_RATIONALE_TRANSFER_FEASIBLE,
        STOCKOUT_RATIONALE_EXPEDITE_FEASIBLE,
        STOCKOUT_RATIONALE_LOWER_COST_TRANSFER,
        STOCKOUT_RATIONALE_LOWER_COST_EXPEDITE,
        STOCKOUT_RATIONALE_COMPENSATE_FALLBACK,
        STOCKOUT_RATIONALE_NO_ACTION_FALLBACK,
    ],
)
def test_every_rationale_code_has_a_summary(rationale_code: str) -> None:
    """Each closed `STOCKOUT_RATIONALE_*` code must have a paired
    summary entry; otherwise `rationale_summary` would silently
    surface as the empty string in production.
    """
    assert rationale_code in _STOCKOUT_RATIONALE_SUMMARIES
    assert _STOCKOUT_RATIONALE_SUMMARIES[rationale_code]


def test_cost_output_has_candidate_costs_for_all_four_actions() -> None:
    result, _ = _service_run()
    cost = result.recommendation.cost_output_json
    candidates = cost["candidate_costs"]
    assert set(candidates) == set(STOCKOUT_ACTIONS)
    # Default cost values when caller-supplied estimates are absent.
    assert candidates["TRANSFER"] == STOCKOUT_DEFAULT_TRANSFER_COST
    assert candidates["EXPEDITE"] == STOCKOUT_DEFAULT_EXPEDITE_COST
    assert candidates["COMPENSATE"] == STOCKOUT_DEFAULT_COMPENSATE_COST
    assert candidates["NO_ACTION"] == STOCKOUT_DEFAULT_NO_ACTION_COST


def test_cost_output_selected_action_and_cost() -> None:
    result, _ = _service_run()
    cost = result.recommendation.cost_output_json
    assert cost["selected_action"] in STOCKOUT_ACTIONS
    assert (
        cost["selected_estimated_cost"]
        == cost["candidate_costs"][cost["selected_action"]]
    )


# --- B. Audit compactness tests -------------------------------------------


_REQUIRED_AUDIT_KEYS = {
    "incident_id",
    "recommendation_id",
    "policy_decision_id",
    "policy_route",
    "risk_level",
    "policy_version",
    "reason_code",
    "model_version",
}

_FORBIDDEN_AUDIT_KEYS = {
    "governance_truth_json",
    "operations_output_json",
    "cost_output_json",
    "retrieval_evidence_json",
    "chain_of_thought",
    "reasoning",
    "prompt",
    "llm_response",
    "event_payload",
}


def test_audit_after_json_has_required_compact_keys() -> None:
    result, _ = _service_run()
    after = result.audit_log.after_json
    assert isinstance(after, dict)
    missing = _REQUIRED_AUDIT_KEYS - set(after)
    assert not missing, f"audit after_json missing keys: {missing}"
    assert after["policy_route"] in POLICY_ROUTES
    assert after["risk_level"] in RISK_LEVELS
    assert after["reason_code"] in POLICY_REASON_CODES


def test_audit_after_json_does_not_contain_full_payloads() -> None:
    result, _ = _service_run()
    after = result.audit_log.after_json
    assert isinstance(after, dict)
    leaked = _FORBIDDEN_AUDIT_KEYS & set(after)
    assert not leaked, (
        f"audit after_json must stay compact; leaked: {leaked}"
    )


def test_audit_event_name_is_recommendation_run() -> None:
    result, _ = _service_run()
    assert result.audit_log.event_name == "recommendation.run"


def test_only_one_audit_row_per_run_no_policy_decided() -> None:
    result, session = _service_run()
    audits = [o for o in session.added if isinstance(o, AuditLog)]
    assert len(audits) == 1
    event_names = {a.event_name for a in audits}
    assert event_names == {"recommendation.run"}
    assert "policy.decided" not in event_names


# --- C. Endpoint response evidence tests ----------------------------------


def test_response_includes_recommendation_with_required_payload_blocks(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _wire_repos(monkeypatch)
    body = _post_run(client).json()
    assert body["audit_event_name"] == "recommendation.run"
    rec = body["recommendation"]
    assert isinstance(rec["governance_truth"], dict)
    assert isinstance(rec["operations_output_json"], dict)
    assert isinstance(rec["cost_output_json"], dict)
    assert isinstance(rec["retrieval_evidence_json"], dict)
    assert (
        rec["retrieval_evidence_json"]["mode"]
        == "rules_only_no_retrieval"
    )
    # New M3.7 field surfaces through the API.
    assert "rationale_summary" in rec["operations_output_json"]


def test_response_policy_decision_links_to_recommendation(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    _wire_repos(monkeypatch)
    body = _post_run(client).json()
    assert (
        body["policy_decision"]["recommendation_id"]
        == body["recommendation"]["id"]
    )


def test_response_does_not_expose_raw_audit_log(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    _wire_repos(monkeypatch)
    body = _post_run(client).json()
    assert "audit_log" not in body
    assert "audit_logs" not in body
    assert "audit_log_id" not in body


def test_response_does_not_expose_action_outcome_or_llm_tables(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    _wire_repos(monkeypatch)
    body = _post_run(client).json()
    forbidden = {
        "action_attempt",
        "action_attempts",
        "observed_outcome",
        "observed_outcomes",
        "prompt_versions",
        "prompt_version",
        "llm_call_logs",
        "llm_call_log",
        "bundle_path",
    }
    assert not (set(body) & forbidden)
    assert not (set(body["recommendation"]) & forbidden)
    assert not (set(body["policy_decision"]) & forbidden)


# --- D. Boundary tests ----------------------------------------------------


def test_route_surface_unchanged_after_m3_7() -> None:
    """M3.7 added no route; the surface today is the M3.6b surface
    plus M5.4.2's `execute-action`."""
    expected = {
        ("/ops/health", "GET"),
        ("/ops/incidents", "POST"),
        ("/ops/incidents", "GET"),
        ("/ops/incidents/{incident_id}", "GET"),
        ("/ops/incidents/{incident_id}/events", "POST"),
        ("/ops/incidents/{incident_id}/status-transition", "POST"),
        ("/ops/incidents/{incident_id}/human-decision", "POST"),
        ("/ops/incidents/{incident_id}/audit", "GET"),
        ("/ops/incidents/{incident_id}/run-recommendation", "POST"),
        # M5.4.2 — operator-triggered execute-action endpoint.
        ("/ops/incidents/{incident_id}/execute-action", "POST"),
        # M5.5.2 — operator-triggered record-outcome endpoint.
        ("/ops/incidents/{incident_id}/record-outcome", "POST"),
        # M6.2 — top-level supply-network CRUD foundation.
        ("/ops/networks", "POST"),
        ("/ops/networks", "GET"),
        ("/ops/networks/{network_id}", "GET"),
        # M6.4 — top-level supply-network read-only child
        # resource list routes (warehouses / inventory /
        # suppliers / carriers / customer-zones).
        ("/ops/networks/{network_id}/warehouses", "GET"),
        ("/ops/networks/{network_id}/inventory", "GET"),
        ("/ops/networks/{network_id}/suppliers", "GET"),
        ("/ops/networks/{network_id}/carriers", "GET"),
        ("/ops/networks/{network_id}/customer-zones", "GET"),
        # M6.7 — operator-triggered stockout-incident
        # generation route. Wraps the M6.6 route-free service.
        ("/ops/networks/{network_id}/stockout-incidents", "POST"),
        # M6.9 — read-only stockout candidate list route.
        ("/ops/networks/{network_id}/stockout-candidates", "GET"),
        ("/ops/incidents/{incident_id}/export-bundle", "POST"),
    }
    actual: set[tuple[str, str]] = set()
    for route in app.routes:
        if not isinstance(route, Route):
            continue
        if not route.path.startswith("/ops"):
            continue
        for m in route.methods or set():
            if m in {"GET", "POST", "PUT", "PATCH", "DELETE"}:
                actual.add((route.path, m))
    assert actual == expected


def test_no_put_patch_delete_under_ops_after_m3_7() -> None:
    illegal: list[tuple[str, str]] = []
    for route in app.routes:
        if not isinstance(route, Route):
            continue
        if not route.path.startswith("/ops"):
            continue
        for m in route.methods or set():
            if m in {"PUT", "PATCH", "DELETE"}:
                illegal.append((route.path, m))
    assert not illegal


def test_no_unexpected_db_table_after_m3_7() -> None:
    """`Base.metadata` set must be the M3.2 set plus any
    intentionally-added tables from later slices (M3.9a:
    `prompt_versions`; M3.10a: `llm_call_logs`; M5.1a:
    `action_attempts`, `observed_outcomes`). No further leakage.
    """
    from backend_ops.app import models  # noqa: F401  registers metadata
    from backend_ops.app.db.base import Base

    expected = {
        "organizations",
        "roles",
        "users",
        "incidents",
        "events",
        "audit_logs",
        "human_decisions",
        "recommendations",
        "policy_decisions",
        # M3.9a — registry metadata only, no service binding yet.
        "prompt_versions",
        # M3.10a — placeholder only; no service binding yet.
        "llm_call_logs",
        # M5.1a — action / outcome schema foundation. Schema-only,
        # no execute-action / record-outcome route is introduced.
        "action_attempts",
        "observed_outcomes",
        # M6.1 — configurable-twin schema foundation. Schema-only,
        # no /ops/networks route is introduced.
        "supply_networks",
        "suppliers",
        "warehouses",
        "carriers",
        "customer_zones",
        "inventory",
        "cost_policies",
        "sla_policies",
        # M7.3a — evidence_exports persistence. Schema-only,
        # no /export-bundle route is introduced.
        "evidence_exports",
    }
    assert set(Base.metadata.tables) == expected


def test_no_recommendation_read_route_yet() -> None:
    """Per the M3.1a contract §7, a dedicated read route is M4.
    M3.7 must not pre-implement it."""
    paths = {
        route.path for route in app.routes if isinstance(route, Route)
    }
    forbidden_read_paths = {
        "/ops/incidents/{incident_id}/recommendations",
        "/ops/incidents/{incident_id}/recommendations/latest",
        "/ops/recommendations",
    }
    assert not (paths & forbidden_read_paths)


def test_kernel_module_does_not_import_l1_or_path_bc() -> None:
    """Re-asserts the M3.4 boundary survives after the M3.7 rationale-
    summary addition. The broader `test_runtime_boundary.py` AST scan
    also covers this; this in-slice check makes the M3.7 contract
    self-contained.
    """
    import ast
    from pathlib import Path

    kernel_path = (
        Path(__file__).resolve().parent.parent
        / "app"
        / "kernels"
        / "stockout_rules.py"
    )
    forbidden_tops = {
        "data",
        "evaluation",
        "src",
        "scripts",
        "tools",
        "backend",
        "action_code_mapper",
        "sqlalchemy",
    }
    forbidden_prefixes = (
        "backend_ops.app.models",
        "backend_ops.app.repositories",
        "backend_ops.app.services",
        "backend_ops.app.api",
        "backend_ops.app.db",
    )
    tree = ast.parse(kernel_path.read_text(encoding="utf-8"))
    offenders: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            if node.module is None:
                continue
            top = node.module.split(".", 1)[0]
            if top in forbidden_tops or any(
                node.module.startswith(p + ".") or node.module == p
                for p in forbidden_prefixes
            ):
                offenders.append(node.module)
        elif isinstance(node, ast.Import):
            for alias in node.names:
                top = alias.name.split(".", 1)[0]
                if top in forbidden_tops or any(
                    alias.name.startswith(p + ".") or alias.name == p
                    for p in forbidden_prefixes
                ):
                    offenders.append(alias.name)
    assert not offenders, offenders


def test_service_module_does_not_import_l1_or_path_bc() -> None:
    """Same check for the recommendation service module."""
    import ast
    from pathlib import Path

    svc_path = (
        Path(__file__).resolve().parent.parent
        / "app"
        / "services"
        / "recommendations.py"
    )
    forbidden_tops = {
        "data",
        "evaluation",
        "src",
        "scripts",
        "tools",
        "backend",
        "action_code_mapper",
    }
    tree = ast.parse(svc_path.read_text(encoding="utf-8"))
    offenders: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            if node.module is None:
                continue
            if node.module.split(".", 1)[0] in forbidden_tops:
                offenders.append(node.module)
        elif isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name.split(".", 1)[0] in forbidden_tops:
                    offenders.append(alias.name)
    assert not offenders, offenders
