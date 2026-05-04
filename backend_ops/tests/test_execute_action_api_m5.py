"""M5.4.2 — `POST /ops/incidents/{incident_id}/execute-action` tests.

Mirrors the M3.6b API-test pattern (`test_run_recommendation_api_m3.py`):
hand-rolled in-memory `FakeSession` injected via FastAPI dependency
override, plus monkeypatched repositories for incidents / events /
users / recommendations / policy_decisions / human_decisions so the
route exercises the real M5.4.1 service against deterministic seeds
without needing Postgres.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi.testclient import TestClient
from starlette.routing import Route

from backend_ops.app.api.dependencies import DEMO_USER_HEADER_NAME
from backend_ops.app.db.dependencies import get_db_session
from backend_ops.app.main import app
from backend_ops.app.models.action_outcomes import (
    ActionAttempt,
    ObservedOutcome,
)
from backend_ops.app.models.identity import User
from backend_ops.app.models.operations import (
    AuditLog,
    Event,
    HumanDecision,
    Incident,
)
from backend_ops.app.models.recommendations import (
    PolicyDecision,
    Recommendation,
)


ROUTE_PATH_TEMPLATE = "/ops/incidents/{incident_id}/execute-action"
SEED_USER_EMAIL = "ops_manager@example.com"
INCIDENT_ID = "inc_a"
T0 = datetime(2026, 5, 4, 12, 0, 0, tzinfo=timezone.utc)


# --- Fake session ----------------------------------------------------------


class FakeSession:
    """In-memory `Session` substitute for the execute-action route.

    Implements the surface the M5.4.1 service touches via repository
    monkeypatches — no SQL evaluation needed because we patch the
    repo functions directly.
    """

    def __init__(self) -> None:
        self.added: list[Any] = []
        self.flush_count = 0
        self.commit_count = 0
        self.rollback_count = 0
        self.closed = False

    def add(self, obj: Any) -> None:
        self.added.append(obj)

    def flush(self) -> None:
        self.flush_count += 1
        now = T0
        for obj in self.added:
            if isinstance(obj, ActionAttempt) and obj.created_at is None:
                obj.created_at = now
            elif isinstance(obj, AuditLog) and obj.created_at is None:
                obj.created_at = now

    def commit(self) -> None:
        self.commit_count += 1

    def rollback(self) -> None:
        self.rollback_count += 1

    def close(self) -> None:
        self.closed = True

    def get(self, model: type, ident: str) -> Any | None:
        for obj in self.added:
            if isinstance(obj, model) and getattr(obj, "id", None) == ident:
                return obj
        return None


@pytest.fixture()
def fake_session_holder() -> dict:
    holder: dict = {"session": None}

    def _override():
        session = FakeSession()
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
def client(fake_session_holder: dict) -> TestClient:
    return TestClient(app, raise_server_exceptions=False)


# --- Row factories --------------------------------------------------------


def _make_user(
    *,
    user_id: str = "user_ops_manager",
    email: str = SEED_USER_EMAIL,
    role_name: str = "OPS_MANAGER",
    is_active: bool = True,
) -> SimpleNamespace:
    return SimpleNamespace(
        id=user_id,
        organization_id="org_demo_control_tower",
        role_id=f"role_{role_name.lower()}",
        email=email,
        display_name=email.split("@")[0],
        is_active=is_active,
        role=SimpleNamespace(
            id=f"role_{role_name.lower()}",
            name=role_name,
            description=None,
        ),
    )


def _orm_incident(
    *,
    incident_id: str = INCIDENT_ID,
    incident_type: str = "stockout",
    severity: str = "MEDIUM",
    status: str = "OPEN",
) -> Incident:
    inc = Incident(
        id=incident_id,
        organization_id="org_demo_control_tower",
        title=f"Stockout {incident_id}",
        incident_type=incident_type,
        severity=severity,
        status=status,
    )
    inc.created_at = T0
    inc.updated_at = T0
    return inc


def _orm_event(
    *,
    event_id: str = "evt_1",
    incident_id: str = INCIDENT_ID,
    payload: dict[str, Any] | None = None,
    received_at: datetime = T0,
) -> Event:
    return Event(
        id=event_id,
        incident_id=incident_id,
        event_type="stockout.detected",
        source_type="MANUAL",
        payload_json=payload
        if payload is not None
        else {
            "stockout_units": 10,
            "affected_order_count": 2,
            "has_alternate_warehouse": True,
            "transfer_eta_hours": 4.0,
            "expedite_available": True,
            "sla_hours_remaining": 12.0,
        },
        received_at=received_at,
    )


def _orm_recommendation(
    *,
    rec_id: str = "rec_001",
    recommended_action: str = "TRANSFER",
    incident_id: str = INCIDENT_ID,
) -> Recommendation:
    rec = Recommendation(
        id=rec_id,
        incident_id=incident_id,
        governance_truth_json={
            "risk_level": "LOW",
            "recommended_action": recommended_action,
            "recommended_candidate_type": "RULE_BASED_STOCKOUT_ACTION",
            "governance_version": "stockout_rules_v1",
            "evidence_refs": [],
        },
        operations_output_json={},
        cost_output_json={},
        retrieval_evidence_json={},
        model_version="stockout_rules_v1",
        policy_version="stockout_policy_v1",
        prompt_version_id=None,
    )
    rec.created_at = T0
    return rec


def _orm_policy_decision(
    *,
    pol_id: str = "pdec_001",
    rec_id: str = "rec_001",
    incident_id: str = INCIDENT_ID,
    route: str = "AUTO_EXECUTE",
    risk_level: str = "LOW",
    reason_code: str = "WITHIN_AUTO_THRESHOLD",
) -> PolicyDecision:
    pol = PolicyDecision(
        id=pol_id,
        incident_id=incident_id,
        recommendation_id=rec_id,
        route=route,
        risk_level=risk_level,
        reason_code=reason_code,
        policy_version="stockout_policy_v1",
    )
    pol.created_at = T0
    return pol


def _orm_human_decision(
    *,
    hd_id: str = "hdec_001",
    incident_id: str = INCIDENT_ID,
    decision_type: str = "APPROVE",
    selected_action_type: str | None = "TRANSFER",
    rationale: str | None = "ok",
    signed_at: datetime = T0,
) -> HumanDecision:
    return HumanDecision(
        id=hd_id,
        incident_id=incident_id,
        user_id="user_ops_manager",
        role="OPS_MANAGER",
        decision_type=decision_type,
        selected_action_type=selected_action_type,
        rationale=rationale,
        signed_at=signed_at,
    )


def _patch_user(
    monkeypatch: pytest.MonkeyPatch, user: User | None
) -> None:
    monkeypatch.setattr(
        "backend_ops.app.repositories.users.get_by_email",
        lambda session, email: user if email == SEED_USER_EMAIL else None,
    )


def _patch_incident(
    monkeypatch: pytest.MonkeyPatch, incident: Incident | None
) -> None:
    monkeypatch.setattr(
        "backend_ops.app.repositories.incidents.get_by_id",
        lambda session, ident: (
            incident if incident is not None and incident.id == ident else None
        ),
    )


def _patch_events(
    monkeypatch: pytest.MonkeyPatch, events: list[Event]
) -> None:
    monkeypatch.setattr(
        "backend_ops.app.repositories.events.list_for_incident",
        lambda session, incident_id: list(events),
    )


def _patch_human_decisions(
    monkeypatch: pytest.MonkeyPatch, decisions: list[HumanDecision]
) -> None:
    monkeypatch.setattr(
        "backend_ops.app.repositories.human_decisions.list_for_incident",
        lambda session, incident_id: list(decisions),
    )


def _patch_recommendation(
    monkeypatch: pytest.MonkeyPatch, recommendation: Recommendation | None
) -> None:
    monkeypatch.setattr(
        "backend_ops.app.repositories.recommendations."
        "get_latest_for_incident",
        lambda session, incident_id: recommendation,
    )


def _patch_policy_decision(
    monkeypatch: pytest.MonkeyPatch, pol: PolicyDecision | None
) -> None:
    monkeypatch.setattr(
        "backend_ops.app.repositories.policy_decisions."
        "get_by_recommendation_id",
        lambda session, recommendation_id: pol,
    )


def _seed_auto_execute(
    monkeypatch: pytest.MonkeyPatch,
    *,
    recommended_action: str = "TRANSFER",
    payload: dict[str, Any] | None = None,
    incident_type: str = "stockout",
) -> dict:
    """Wire a stockout incident with an AUTO_EXECUTE policy decision."""
    user = _make_user()
    incident = _orm_incident(incident_type=incident_type)
    rec = _orm_recommendation(recommended_action=recommended_action)
    pol = _orm_policy_decision(route="AUTO_EXECUTE")
    _patch_user(monkeypatch, user)
    _patch_incident(monkeypatch, incident)
    _patch_events(monkeypatch, [_orm_event(payload=payload)])
    _patch_human_decisions(monkeypatch, [])
    _patch_recommendation(monkeypatch, rec)
    _patch_policy_decision(monkeypatch, pol)
    return {
        "user": user,
        "incident": incident,
        "recommendation": rec,
        "policy_decision": pol,
    }


def _seed_human_required(
    monkeypatch: pytest.MonkeyPatch,
    *,
    decision_type: str = "APPROVE",
    selected_action_type: str | None = "TRANSFER",
    rationale: str | None = "ok",
    payload: dict[str, Any] | None = None,
) -> dict:
    user = _make_user()
    incident = _orm_incident()
    rec = _orm_recommendation(recommended_action="EXPEDITE")
    pol = _orm_policy_decision(route="HUMAN_REQUIRED")
    hd = _orm_human_decision(
        decision_type=decision_type,
        selected_action_type=selected_action_type,
        rationale=rationale,
    )
    _patch_user(monkeypatch, user)
    _patch_incident(monkeypatch, incident)
    _patch_events(monkeypatch, [_orm_event(payload=payload)])
    _patch_human_decisions(monkeypatch, [hd])
    _patch_recommendation(monkeypatch, rec)
    _patch_policy_decision(monkeypatch, pol)
    return {
        "user": user,
        "incident": incident,
        "recommendation": rec,
        "policy_decision": pol,
        "human_decision": hd,
    }


def _post_execute(
    client: TestClient,
    *,
    incident_id: str = INCIDENT_ID,
    headers: dict | None = None,
):
    full_headers = {DEMO_USER_HEADER_NAME: SEED_USER_EMAIL}
    if headers is not None:
        full_headers = headers
    return client.post(
        ROUTE_PATH_TEMPLATE.format(incident_id=incident_id),
        headers=full_headers,
    )


def _by_type(session: FakeSession, cls: type) -> list[Any]:
    return [obj for obj in session.added if isinstance(obj, cls)]


# --- Route registration ---------------------------------------------------


def test_execute_action_route_is_registered() -> None:
    paths_methods = {
        (route.path, m)
        for route in app.routes
        if isinstance(route, Route)
        for m in (route.methods or set())
    }
    assert (
        "/ops/incidents/{incident_id}/execute-action",
        "POST",
    ) in paths_methods


# --- 1-2. Demo identity --------------------------------------------------


def test_missing_demo_identity_returns_401(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _seed_auto_execute(monkeypatch)
    response = client.post(
        ROUTE_PATH_TEMPLATE.format(incident_id=INCIDENT_ID),
        headers={},  # no demo header
    )
    assert response.status_code == 401


def test_unknown_demo_identity_returns_401(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _seed_auto_execute(monkeypatch)
    response = _post_execute(
        client,
        headers={DEMO_USER_HEADER_NAME: "stranger@example.com"},
    )
    assert response.status_code == 401


def test_inactive_demo_identity_returns_401(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _seed_auto_execute(monkeypatch)
    inactive = _make_user(is_active=False)
    monkeypatch.setattr(
        "backend_ops.app.repositories.users.get_by_email",
        lambda session, email: inactive,
    )
    response = _post_execute(client)
    assert response.status_code == 401


# --- 3. Missing incident → 404 ------------------------------------------


def test_missing_incident_returns_404(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _patch_user(monkeypatch, _make_user())
    _patch_incident(monkeypatch, None)
    _patch_events(monkeypatch, [])
    _patch_human_decisions(monkeypatch, [])
    _patch_recommendation(monkeypatch, None)
    _patch_policy_decision(monkeypatch, None)

    response = _post_execute(client)
    assert response.status_code == 404


# --- 4. No policy decision → 409 ---------------------------------------


def test_no_policy_decision_returns_409_and_writes_no_attempt(
    client: TestClient,
    fake_session_holder: dict,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _patch_user(monkeypatch, _make_user())
    _patch_incident(monkeypatch, _orm_incident())
    _patch_events(monkeypatch, [_orm_event()])
    _patch_human_decisions(monkeypatch, [])
    _patch_recommendation(monkeypatch, None)
    _patch_policy_decision(monkeypatch, None)

    response = _post_execute(client)
    assert response.status_code == 409, response.text
    body = response.json()
    assert "POLICY_DECISION_REQUIRED" in body["detail"]

    session = fake_session_holder["session"]
    assert _by_type(session, ActionAttempt) == []
    assert _by_type(session, AuditLog) == []
    assert _by_type(session, ObservedOutcome) == []


# --- 5. HUMAN_REQUIRED + no human decision → 409 -----------------------


def test_human_required_without_human_decision_returns_409(
    client: TestClient,
    fake_session_holder: dict,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _patch_user(monkeypatch, _make_user())
    _patch_incident(monkeypatch, _orm_incident())
    _patch_events(monkeypatch, [_orm_event()])
    _patch_human_decisions(monkeypatch, [])
    _patch_recommendation(monkeypatch, _orm_recommendation())
    _patch_policy_decision(
        monkeypatch, _orm_policy_decision(route="HUMAN_REQUIRED")
    )

    response = _post_execute(client)
    assert response.status_code == 409
    assert "HUMAN_DECISION_REQUIRED" in response.json()["detail"]
    session = fake_session_holder["session"]
    assert _by_type(session, ActionAttempt) == []
    assert _by_type(session, AuditLog) == []


# --- 6. HUMAN_REQUIRED + REJECT → 409 ----------------------------------


def test_human_required_with_reject_returns_409(
    client: TestClient,
    fake_session_holder: dict,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _seed_human_required(
        monkeypatch,
        decision_type="REJECT",
        selected_action_type=None,
        rationale="not safe",
    )
    response = _post_execute(client)
    assert response.status_code == 409
    assert "HUMAN_REJECTED_BLOCKED" in response.json()["detail"]
    session = fake_session_holder["session"]
    assert _by_type(session, ActionAttempt) == []
    assert _by_type(session, AuditLog) == []


# --- 7. HUMAN_REQUIRED + APPROVE → 201 ----------------------------------


def test_human_required_with_approve_returns_201_and_writes_one_attempt(
    client: TestClient,
    fake_session_holder: dict,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seeds = _seed_human_required(
        monkeypatch,
        decision_type="APPROVE",
        selected_action_type="TRANSFER",
    )
    response = _post_execute(client)
    assert response.status_code == 201, response.text

    session = fake_session_holder["session"]
    attempts = _by_type(session, ActionAttempt)
    audits = _by_type(session, AuditLog)
    assert len(attempts) == 1
    assert len(audits) == 1
    assert attempts[0].action_type == "TRANSFER"
    assert attempts[0].status == "EXECUTED"
    assert _by_type(session, ObservedOutcome) == []

    body = response.json()
    assert body["action_attempt"]["incident_id"] == seeds["incident"].id
    assert body["action_attempt"]["action_type"] == "TRANSFER"
    assert body["action_attempt"]["status"] == "EXECUTED"


# --- 8. HUMAN_REQUIRED + OVERRIDE → 201 ---------------------------------


def test_human_required_with_override_returns_201(
    client: TestClient,
    fake_session_holder: dict,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _seed_human_required(
        monkeypatch,
        decision_type="OVERRIDE",
        selected_action_type="EXPEDITE",
        rationale="manager override",
    )
    response = _post_execute(client)
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["action_attempt"]["action_type"] == "EXPEDITE"
    assert body["action_attempt"]["status"] == "EXECUTED"


# --- 9. AUTO_EXECUTE → 201 using governance recommended_action ---------


def test_auto_execute_uses_governance_recommended_action(
    client: TestClient,
    fake_session_holder: dict,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _seed_auto_execute(monkeypatch, recommended_action="TRANSFER")
    response = _post_execute(client)
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["action_attempt"]["action_type"] == "TRANSFER"
    assert body["action_attempt"]["status"] == "EXECUTED"
    # No human decision was inspected on the AUTO_EXECUTE path.
    assert body["precondition"]["human_decision_id"] is None


# --- 10. Simulator FAILED still returns 201 with FAILED attempt --------


def test_expedite_unavailable_returns_201_with_failed_attempt(
    client: TestClient,
    fake_session_holder: dict,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _seed_auto_execute(
        monkeypatch,
        recommended_action="EXPEDITE",
        payload={
            "stockout_units": 5,
            "expedite_available": False,
            "has_alternate_warehouse": True,
            "sla_hours_remaining": 12.0,
        },
    )
    response = _post_execute(client)
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["action_attempt"]["action_type"] == "EXPEDITE"
    assert body["action_attempt"]["status"] == "FAILED"
    assert body["simulation"]["reason_code"] == "EXPEDITE_UNAVAILABLE"


# --- 11. Response shape contains all required fields -------------------


def test_response_contains_all_required_fields(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _seed_human_required(monkeypatch)
    body = _post_execute(client).json()
    assert set(body.keys()) == {
        "action_attempt",
        "audit_event_name",
        "audit_log_id",
        "precondition",
        "simulation",
    }
    assert body["audit_event_name"] == "action.execution.attempted"
    assert isinstance(body["audit_log_id"], str) and body["audit_log_id"]
    # action_attempt fields
    assert set(body["action_attempt"].keys()) >= {
        "id",
        "incident_id",
        "action_type",
        "status",
        "request_payload_json",
        "response_payload_json",
        "created_at",
        "completed_at",
    }
    # precondition fields
    assert set(body["precondition"].keys()) >= {
        "allowed",
        "reason_code",
        "policy_route",
        "policy_decision_id",
        "human_decision_id",
        "human_decision_type",
        "decision_source",
    }
    # simulation fields
    assert set(body["simulation"].keys()) >= {
        "incident_id",
        "incident_type",
        "action_type",
        "status",
        "request_payload_json",
        "response_payload_json",
        "outcome_candidate_json",
        "reason_code",
        "simulator_version",
    }


# --- 12. No forbidden / LLM-shaped fields in response ------------------


def test_response_contains_no_chain_of_thought_or_llm_or_observed_keys(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _seed_human_required(monkeypatch)
    body = _post_execute(client).json()

    forbidden = {
        "observed_outcome_id",
        "observed_outcome",
        "llm_call_log_id",
        "llm_call_log",
        "chain_of_thought",
        "reasoning",
        "thought_process",
        "prompt",
        "llm_response",
        "completion",
    }

    def _walk_keys(obj: Any) -> set[str]:
        keys: set[str] = set()
        if isinstance(obj, dict):
            for k, v in obj.items():
                keys.add(str(k))
                keys |= _walk_keys(v)
        elif isinstance(obj, list):
            for item in obj:
                keys |= _walk_keys(item)
        return keys

    seen = _walk_keys(body)
    leak = seen & forbidden
    assert not leak, f"forbidden keys present in response: {leak}"


# --- 13. No observed_outcomes row is written --------------------------


def test_no_observed_outcomes_row_is_written(
    client: TestClient,
    fake_session_holder: dict,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _seed_auto_execute(monkeypatch)
    response = _post_execute(client)
    assert response.status_code == 201
    session = fake_session_holder["session"]
    assert _by_type(session, ObservedOutcome) == []


# --- 14. Audit event name --------------------------------------------


def test_audit_event_name_is_action_execution_attempted(
    client: TestClient,
    fake_session_holder: dict,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _seed_auto_execute(monkeypatch)
    response = _post_execute(client)
    assert response.status_code == 201
    session = fake_session_holder["session"]
    audit = _by_type(session, AuditLog)[0]
    assert audit.event_name == "action.execution.attempted"


# --- 15. Audit after_json shape --------------------------------------


def test_audit_after_json_shape_for_human_required_path(
    client: TestClient,
    fake_session_holder: dict,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seeds = _seed_human_required(monkeypatch)
    response = _post_execute(client)
    assert response.status_code == 201
    session = fake_session_holder["session"]
    audit = _by_type(session, AuditLog)[0]
    after = audit.after_json
    assert after["incident_id"] == seeds["incident"].id
    assert after["action_attempt_id"] == _by_type(
        session, ActionAttempt
    )[0].id
    assert after["action_type"] == seeds["human_decision"].selected_action_type
    assert after["status"] == "EXECUTED"
    assert after["reason_code"] == "STOCKOUT_SIMULATION_EXECUTED"
    assert after["simulator_version"] == "stockout-simulator-v1"
    assert after["policy_decision_id"] == seeds["policy_decision"].id
    assert after["human_decision_id"] == seeds["human_decision"].id
    # actor attribution
    assert audit.actor_type == "USER"
    assert audit.actor_id == seeds["user"].id


def test_audit_after_json_omits_human_decision_id_for_auto_execute(
    client: TestClient,
    fake_session_holder: dict,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seeds = _seed_auto_execute(monkeypatch)
    response = _post_execute(client)
    assert response.status_code == 201
    session = fake_session_holder["session"]
    audit = _by_type(session, AuditLog)[0]
    after = audit.after_json
    assert "human_decision_id" not in after
    assert after["policy_decision_id"] == seeds["policy_decision"].id


# --- 16. Incident status remains unchanged ---------------------------


def test_incident_status_remains_unchanged(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seeds = _seed_auto_execute(monkeypatch)
    incident: Incident = seeds["incident"]
    original_status = incident.status

    response = _post_execute(client)
    assert response.status_code == 201

    assert incident.status == original_status


# --- 17. record-outcome route exists exactly once and is POST only ---


def test_record_outcome_route_exists_exactly_once_and_is_post_only() -> None:
    """Sibling check: after M5.5.2 the `/record-outcome` route is
    registered exactly once and is POST-only. The M5.4.2 route
    surface tests above already pin the full /ops surface; this
    parallel check makes the M5.4.2 / M5.5.2 sibling pair explicit
    in the execute-action test file.
    """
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


# --- 18. No PUT/PATCH/DELETE on the new path -------------------------


@pytest.mark.parametrize("forbidden_method", ["PUT", "PATCH", "DELETE"])
def test_no_put_patch_delete_under_ops_after_m5_4_2(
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


# --- Latest human decision selection on HTTP path -------------------


def test_latest_human_decision_drives_action_when_multiple_exist(
    client: TestClient,
    fake_session_holder: dict,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    user = _make_user()
    incident = _orm_incident()
    rec = _orm_recommendation(recommended_action="EXPEDITE")
    pol = _orm_policy_decision(route="HUMAN_REQUIRED")
    older = _orm_human_decision(
        hd_id="hdec_old",
        decision_type="APPROVE",
        selected_action_type="EXPEDITE",
        signed_at=T0,
    )
    newer = _orm_human_decision(
        hd_id="hdec_new",
        decision_type="OVERRIDE",
        selected_action_type="COMPENSATE",
        rationale="late override",
        signed_at=T0 + timedelta(hours=1),
    )
    _patch_user(monkeypatch, user)
    _patch_incident(monkeypatch, incident)
    _patch_events(monkeypatch, [_orm_event()])
    _patch_human_decisions(monkeypatch, [older, newer])
    _patch_recommendation(monkeypatch, rec)
    _patch_policy_decision(monkeypatch, pol)

    response = _post_execute(client)
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["action_attempt"]["action_type"] == "COMPENSATE"
    assert body["precondition"]["human_decision_id"] == "hdec_new"


# --- Action source missing → 409 -------------------------------------


def test_human_required_with_approve_but_no_action_returns_409(
    client: TestClient,
    fake_session_holder: dict,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _seed_human_required(
        monkeypatch,
        decision_type="APPROVE",
        selected_action_type=None,
    )
    response = _post_execute(client)
    assert response.status_code == 409
    assert "ACTION_TYPE_REQUIRED" in response.json()["detail"]
    session = fake_session_holder["session"]
    assert _by_type(session, ActionAttempt) == []
