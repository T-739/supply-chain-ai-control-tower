"""M3.6b — `POST /ops/incidents/{incident_id}/run-recommendation`
route tests.

Mirrors the M2 API-test pattern (`test_human_decisions_api.py`):
hand-rolled in-memory `FakeSession` injected via FastAPI dependency
override, plus monkeypatched repositories for incidents / events /
users so the route exercises the real M3.6a service against
deterministic seeds without needing Postgres.
"""

from __future__ import annotations

import ast
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import IntegrityError
from starlette.routing import Route

from backend_ops.app.db.dependencies import get_db_session
from backend_ops.app.main import app
from backend_ops.app.models.identity import User
from backend_ops.app.models.operations import AuditLog, Event, Incident
from backend_ops.app.models.recommendations import (
    PolicyDecision,
    Recommendation,
)
from backend_ops.app.services import recommendations as recommendations_service

ROUTE_PATH_TEMPLATE = "/ops/incidents/{incident_id}/run-recommendation"
SEED_USER_EMAIL = "ops_manager@example.com"


# --- Fake session ----------------------------------------------------------


class FakeSession:
    """In-memory `Session` substitute for the run-recommendation route.

    Implements the surface the M3.6a service touches:
    `add` / `get` / `flush` / `commit` / `rollback` / `close`. Events
    are returned via `events_repo.list_for_incident`, which we
    monkeypatch directly so this fake session does not need to evaluate
    SQLAlchemy `select(...)` statements at all.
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
        now = datetime(2026, 5, 3, 9, 0, 0, tzinfo=timezone.utc)
        for obj in self.added:
            if isinstance(obj, Recommendation) and obj.created_at is None:
                obj.created_at = now
            elif isinstance(obj, PolicyDecision) and obj.created_at is None:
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


# --- Helpers --------------------------------------------------------------


def _make_user(
    *,
    user_id: str = "user_ops_manager",
    email: str = SEED_USER_EMAIL,
    role_name: str = "OPS_MANAGER",
    is_active: bool = True,
):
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
    id: str = "inc_a",
    incident_type: str = "stockout",
    severity: str = "MEDIUM",
    status: str = "OPEN",
) -> Incident:
    inc = Incident(
        id=id,
        organization_id="org_demo_control_tower",
        title=f"Stockout {id}",
        incident_type=incident_type,
        severity=severity,
        status=status,
    )
    base = datetime(2026, 5, 1, 12, 0, 0, tzinfo=timezone.utc)
    inc.created_at = base
    inc.updated_at = base
    return inc


def _orm_event(
    *,
    event_id: str = "evt_1",
    incident_id: str = "inc_a",
    payload: dict[str, Any] | None = None,
    received_at: datetime | None = None,
) -> Event:
    return Event(
        id=event_id,
        incident_id=incident_id,
        event_type="stockout.detected",
        source_type="MANUAL",
        payload_json=payload,
        received_at=received_at
        or datetime(2026, 5, 1, 12, 0, 0, tzinfo=timezone.utc),
    )


def _patch_seeded_user(
    monkeypatch: pytest.MonkeyPatch, user: User | None
) -> None:
    monkeypatch.setattr(
        "backend_ops.app.repositories.users.get_by_email",
        lambda session, email: user,
    )


def _patch_prompt_version(
    monkeypatch: pytest.MonkeyPatch,
    *,
    prompt_version_id: str = "pv_stockout_recommender_1_0",
) -> None:
    """Patch the M3.9b prompt-version lookup so the service finds a
    PASSING prompt version row for the stockout recommender.

    Tests that want the "no PASSING prompt version registered → 409"
    path should not call this helper (or should pass
    `prompt_version_id=None` via a separate explicit monkeypatch).
    """
    from types import SimpleNamespace

    stub = SimpleNamespace(id=prompt_version_id)
    monkeypatch.setattr(
        "backend_ops.app.repositories.prompt_versions."
        "get_latest_passing_for_target_agent",
        lambda session, target_agent: stub,
    )


def _patch_existing_incident(
    monkeypatch: pytest.MonkeyPatch, incident: Incident | None
) -> None:
    # Patch both surfaces — the service goes through
    # `incidents_service.get_incident_or_raise` which calls
    # `incidents_repo.get_by_id`.
    monkeypatch.setattr(
        "backend_ops.app.repositories.incidents.get_by_id",
        lambda session, ident: incident,
    )


def _patch_events(
    monkeypatch: pytest.MonkeyPatch, events: list[Event]
) -> None:
    monkeypatch.setattr(
        "backend_ops.app.repositories.events.list_for_incident",
        lambda session, incident_id: list(events),
    )


def _seed_typical_stockout(
    monkeypatch: pytest.MonkeyPatch,
    *,
    severity: str = "MEDIUM",
    payload: dict[str, Any] | None = None,
) -> Incident:
    """Wire a stockout incident + a single payload event into the
    monkey-patched repos, plus the seeded ops_manager user, plus
    the M3.9b default prompt version. Returns the incident for the
    test to refer to.
    """
    incident = _orm_incident(severity=severity)
    _patch_existing_incident(monkeypatch, incident)
    _patch_events(
        monkeypatch,
        [
            _orm_event(
                payload=payload
                or {
                    "stockout_units": 10,
                    "has_alternate_warehouse": True,
                    "transfer_eta_hours": 4.0,
                }
            )
        ],
    )
    _patch_seeded_user(monkeypatch, _make_user())
    _patch_prompt_version(monkeypatch)
    return incident


def _post_run_recommendation(
    client: TestClient, incident_id: str = "inc_a", *, headers: dict | None = None
):
    full_headers = {"X-Demo-User-Email": SEED_USER_EMAIL}
    if headers is not None:
        full_headers = headers
    return client.post(
        ROUTE_PATH_TEMPLATE.format(incident_id=incident_id),
        headers=full_headers,
    )


# --- Route registration ---------------------------------------------------


def test_run_recommendation_route_is_registered() -> None:
    paths_methods = {
        (route.path, m)
        for route in app.routes
        if isinstance(route, Route)
        for m in (route.methods or set())
    }
    assert (
        "/ops/incidents/{incident_id}/run-recommendation",
        "POST",
    ) in paths_methods


# --- A. Happy path --------------------------------------------------------


def test_run_recommendation_returns_201_with_run_pair(
    client: TestClient,
    fake_session_holder: dict,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _seed_typical_stockout(monkeypatch)

    response = _post_run_recommendation(client)
    assert response.status_code == 201, response.text

    body = response.json()
    assert body["audit_event_name"] == "recommendation.run"
    assert "recommendation" in body
    assert "policy_decision" in body
    assert "audit_log" not in body  # raw audit must not leak


def test_run_recommendation_response_recommendation_shape(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _seed_typical_stockout(monkeypatch)

    body = _post_run_recommendation(client).json()
    rec = body["recommendation"]

    assert rec["incident_id"] == "inc_a"
    assert rec["id"].startswith("rec_")
    # `governance_truth` is typed and well-formed.
    gt = rec["governance_truth"]
    assert gt["risk_level"] in {"LOW", "MEDIUM", "HIGH"}
    assert gt["recommended_action"] in {
        "EXPEDITE",
        "TRANSFER",
        "COMPENSATE",
        "NO_ACTION",
    }
    assert gt["recommended_candidate_type"] == "RULE_BASED_STOCKOUT_ACTION"
    assert gt["governance_version"] == "stockout_rules_v1"
    assert isinstance(gt["evidence_refs"], list)
    # JSONB payloads are present.
    assert rec["operations_output_json"]["incident_type"] == "stockout"
    assert "candidate_costs" in rec["cost_output_json"]
    assert (
        rec["retrieval_evidence_json"]["mode"]
        == "rules_only_no_retrieval"
    )
    assert rec["model_version"] == "stockout_rules_v1"
    assert rec["policy_version"] == "stockout_policy_v1"


def test_run_recommendation_response_policy_decision_shape(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _seed_typical_stockout(monkeypatch)

    body = _post_run_recommendation(client).json()
    rec = body["recommendation"]
    pol = body["policy_decision"]

    assert pol["incident_id"] == "inc_a"
    assert pol["recommendation_id"] == rec["id"]
    assert pol["id"].startswith("pdec_")
    assert pol["route"] in {"AUTO_EXECUTE", "HUMAN_REQUIRED"}
    assert pol["risk_level"] in {"LOW", "MEDIUM", "HIGH"}
    assert pol["reason_code"]  # non-empty
    assert pol["policy_version"] == "stockout_policy_v1"


def test_run_recommendation_response_does_not_contain_action_or_outcome_fields(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _seed_typical_stockout(monkeypatch)
    body = _post_run_recommendation(client).json()
    forbidden_keys = {
        "action_attempt",
        "action_attempts",
        "executed_at",
        "execution_status",
        "observed_outcome",
        "observed_outcomes",
        "outcome_status",
    }
    assert not (set(body) & forbidden_keys)
    assert not (set(body["recommendation"]) & forbidden_keys)
    assert not (set(body["policy_decision"]) & forbidden_keys)


def test_run_recommendation_writes_one_recommendation_one_policy_one_audit(
    client: TestClient,
    fake_session_holder: dict,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _seed_typical_stockout(monkeypatch)
    _post_run_recommendation(client)

    session = fake_session_holder["session"]
    recs = [o for o in session.added if isinstance(o, Recommendation)]
    pols = [o for o in session.added if isinstance(o, PolicyDecision)]
    audits = [o for o in session.added if isinstance(o, AuditLog)]
    assert len(recs) == 1
    assert len(pols) == 1
    assert len(audits) == 1
    assert session.commit_count == 1
    assert session.rollback_count == 0
    assert session.closed is True


# --- B. Audit behavior ----------------------------------------------------


def test_audit_event_is_recommendation_run(
    client: TestClient,
    fake_session_holder: dict,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _seed_typical_stockout(monkeypatch)
    _post_run_recommendation(client)

    audits = [
        o for o in fake_session_holder["session"].added
        if isinstance(o, AuditLog)
    ]
    assert len(audits) == 1
    assert audits[0].event_name == "recommendation.run"


def test_audit_actor_is_resolved_user(
    client: TestClient,
    fake_session_holder: dict,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _seed_typical_stockout(monkeypatch)
    _post_run_recommendation(client)

    audit = [
        o for o in fake_session_holder["session"].added
        if isinstance(o, AuditLog)
    ][0]
    assert audit.actor_type == "USER"
    assert audit.actor_id == "user_ops_manager"


def test_audit_after_json_contains_required_keys(
    client: TestClient,
    fake_session_holder: dict,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _seed_typical_stockout(monkeypatch)
    _post_run_recommendation(client)

    audit = [
        o for o in fake_session_holder["session"].added
        if isinstance(o, AuditLog)
    ][0]
    for required in (
        "recommendation_id",
        "policy_decision_id",
        "policy_route",
        "risk_level",
        "policy_version",
    ):
        assert required in audit.after_json, audit.after_json


def test_no_policy_decided_audit_row_is_created(
    client: TestClient,
    fake_session_holder: dict,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _seed_typical_stockout(monkeypatch)
    _post_run_recommendation(client)

    audits = [
        o for o in fake_session_holder["session"].added
        if isinstance(o, AuditLog)
    ]
    event_names = [a.event_name for a in audits]
    assert "policy.decided" not in event_names
    assert event_names == ["recommendation.run"]


# --- C. Identity behavior -------------------------------------------------


def test_missing_demo_user_header_returns_401(client: TestClient) -> None:
    response = client.post(
        ROUTE_PATH_TEMPLATE.format(incident_id="inc_a"),
        # no X-Demo-User-Email header
        headers={},
    )
    assert response.status_code == 401
    assert "X-Demo-User-Email" in response.json()["detail"]


def test_unknown_demo_user_returns_401(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _patch_seeded_user(monkeypatch, None)
    response = _post_run_recommendation(
        client, headers={"X-Demo-User-Email": "ghost@example.com"}
    )
    assert response.status_code == 401
    assert "unknown demo user" in response.json()["detail"]


def test_inactive_demo_user_returns_401(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _patch_seeded_user(monkeypatch, _make_user(is_active=False))
    response = _post_run_recommendation(client)
    assert response.status_code == 401
    assert "not active" in response.json()["detail"]


# --- D. Error behavior ----------------------------------------------------


def test_missing_incident_returns_404(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _patch_seeded_user(monkeypatch, _make_user())
    _patch_existing_incident(monkeypatch, None)
    response = _post_run_recommendation(client)
    assert response.status_code == 404
    assert "inc_a" in response.json()["detail"]


def test_non_stockout_incident_returns_409(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _patch_seeded_user(monkeypatch, _make_user())
    _patch_existing_incident(
        monkeypatch,
        _orm_incident(incident_type="carrier_delay"),
    )
    _patch_events(monkeypatch, [])
    response = _post_run_recommendation(client)
    assert response.status_code == 409
    assert "stockout" in response.json()["detail"]


def test_invalid_severity_returns_409(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _patch_seeded_user(monkeypatch, _make_user())
    _patch_existing_incident(
        monkeypatch, _orm_incident(severity="CRITICAL")
    )
    _patch_events(monkeypatch, [])
    response = _post_run_recommendation(client)
    assert response.status_code == 409
    assert "severity" in response.json()["detail"]


def test_integrity_error_is_translated_to_409(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """If the run service raises `IntegrityError` (e.g. the
    `uq_policy_decisions_recommendation_id` constraint fires), the
    route translates it into a 409 — never a 500.
    """
    _seed_typical_stockout(monkeypatch)

    def _raise_integrity(*args: Any, **kwargs: Any):
        raise IntegrityError("statement", {}, Exception("uq violation"))

    monkeypatch.setattr(
        recommendations_service,
        "run_stockout_recommendation",
        _raise_integrity,
    )
    response = _post_run_recommendation(client)
    assert response.status_code == 409
    assert "uniqueness" in response.json()["detail"].lower()


# --- E. Rerun behavior ----------------------------------------------------


def test_rerun_creates_two_distinct_run_pairs(
    client: TestClient,
    fake_session_holder: dict,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _seed_typical_stockout(monkeypatch)
    first = _post_run_recommendation(client).json()
    second = _post_run_recommendation(client).json()

    assert first["recommendation"]["id"] != second["recommendation"]["id"]
    assert (
        first["policy_decision"]["id"] != second["policy_decision"]["id"]
    )

    # The fake_session_holder is reset on the second request via the
    # dependency-override fixture; we instead capture the session from
    # the holder after the second request and verify both runs created
    # rows in the same session lifetime would have generated two of
    # each. To keep this test deterministic regardless of session
    # reuse, we assert on the response content above.
    assert (
        first["recommendation"]["governance_truth"]
        == second["recommendation"]["governance_truth"]
    )


def test_rerun_does_not_mutate_first_governance_truth_dict(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The service-level guarantee (M3.6a) holds at the API layer too:
    the first response's `governance_truth` is unchanged after a
    second call. Run two requests within the same monkey-patched
    setup so the test is a faithful repeat of an operator double-run.
    """
    import copy

    incident = _orm_incident()
    _patch_existing_incident(monkeypatch, incident)
    _patch_events(
        monkeypatch,
        [
            _orm_event(
                payload={
                    "stockout_units": 10,
                    "has_alternate_warehouse": True,
                    "transfer_eta_hours": 4.0,
                }
            )
        ],
    )
    _patch_seeded_user(monkeypatch, _make_user())
    _patch_prompt_version(monkeypatch)

    with TestClient(app, raise_server_exceptions=False) as client:
        # Per-request session holders to avoid cross-request state.
        first_holder: dict = {"session": None}

        def _override_first():
            session = FakeSession()
            first_holder["session"] = session
            try:
                yield session
                session.commit()
            except Exception:
                session.rollback()
                raise
            finally:
                session.close()

        app.dependency_overrides[get_db_session] = _override_first
        try:
            first = _post_run_recommendation(client).json()
            snapshot = copy.deepcopy(first["recommendation"]["governance_truth"])
            second = _post_run_recommendation(client).json()
            assert (
                first["recommendation"]["governance_truth"] == snapshot
            )
            # Different ids each call.
            assert (
                first["recommendation"]["id"]
                != second["recommendation"]["id"]
            )
        finally:
            app.dependency_overrides.pop(get_db_session, None)


def test_run_does_not_mutate_incident_status(
    client: TestClient,
    fake_session_holder: dict,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    incident = _seed_typical_stockout(monkeypatch)
    original_status = incident.status
    _post_run_recommendation(client)
    # The service does not call set_status; the in-memory incident
    # must still report the original status.
    assert incident.status == original_status


# --- F. Boundary behavior -------------------------------------------------


def test_no_put_patch_delete_under_ops() -> None:
    forbidden = {"PUT", "PATCH", "DELETE"}
    illegal: list[tuple[str, str]] = []
    for route in app.routes:
        if not isinstance(route, Route):
            continue
        if not route.path.startswith("/ops"):
            continue
        for m in route.methods or set():
            if m in forbidden:
                illegal.append((route.path, m))
    assert not illegal, illegal


def test_ops_route_surface_after_m3_6b_is_exact() -> None:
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


def test_route_module_does_not_import_action_or_outcome_or_llm_modules() -> None:
    """The incidents API module must not import any future M5 / M3.10
    surface — `action_attempts`, `observed_outcomes`, prompt
    registry, LLM SDKs, etc. AST-locked at the module level so a
    future edit cannot quietly land them.
    """
    api_path = (
        Path(__file__).resolve().parent.parent
        / "app"
        / "api"
        / "incidents.py"
    )
    tree = ast.parse(api_path.read_text(encoding="utf-8"))
    forbidden_substrings = (
        "action_attempts",
        "observed_outcomes",
        "prompt_versions",
        "llm_call_logs",
        "anthropic",
        "openai",
    )
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                for sub in forbidden_substrings:
                    assert sub not in alias.name, alias.name
        elif isinstance(node, ast.ImportFrom):
            if node.module is None:
                continue
            for sub in forbidden_substrings:
                assert sub not in node.module, node.module
