"""M3.9b prompt-version binding tests.

Service-level: `run_stockout_recommendation` populates
`recommendations.prompt_version_id` from the latest PASSING prompt
version, and raises `ConflictError` if none exists.

Endpoint-level: `POST /run-recommendation` surfaces
`recommendation.prompt_version_id` in the response body and never
exposes prompt text / templates / LLM call log fields.

Boundary: no migration added, alembic head unchanged, no new route,
no `llm_call_logs` / action / outcome leakage, B5 GET-only intact.
"""

from __future__ import annotations

import copy
from datetime import datetime, timezone
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi.testclient import TestClient
from starlette.routing import Route

from backend_ops.app.core.exceptions import ConflictError
from backend_ops.app.core.prompt_version_constants import (
    PROMPT_REGRESSION_PASSING,
    STOCKOUT_RECOMMENDER_CHANGE_NOTE,
    STOCKOUT_RECOMMENDER_PROMPT_ID,
    STOCKOUT_RECOMMENDER_PROMPT_VERSION,
    STOCKOUT_RECOMMENDER_PROMPT_VERSION_ID,
    STOCKOUT_RECOMMENDER_TARGET_AGENT,
)
from backend_ops.app.db.dependencies import get_db_session
from backend_ops.app.main import app
from backend_ops.app.models.operations import AuditLog, Event, Incident
from backend_ops.app.models.prompt_versions import PromptVersion
from backend_ops.app.models.recommendations import (
    PolicyDecision,
    Recommendation,
)
from backend_ops.app.services.recommendations import (
    run_stockout_recommendation,
)

# Reuse the M3.6a service-test FakeSession + helpers.
from backend_ops.tests.test_recommendation_service_m3 import (
    FakeSession,
    _make_event,
    _seed_with_incident,
    _utc,
)

ROUTE_PATH = "/ops/incidents/{incident_id}/run-recommendation"
SEED_USER_EMAIL = "ops_manager@example.com"


def _default_pv() -> PromptVersion:
    return PromptVersion(
        id=STOCKOUT_RECOMMENDER_PROMPT_VERSION_ID,
        prompt_id=STOCKOUT_RECOMMENDER_PROMPT_ID,
        prompt_version=STOCKOUT_RECOMMENDER_PROMPT_VERSION,
        target_agent=STOCKOUT_RECOMMENDER_TARGET_AGENT,
        change_note=STOCKOUT_RECOMMENDER_CHANGE_NOTE,
        regression_status=PROMPT_REGRESSION_PASSING,
        created_at=datetime(2026, 5, 1, 0, 0, 0, tzinfo=timezone.utc),
    )


def _patch_pv_lookup(
    monkeypatch: pytest.MonkeyPatch,
    pv: PromptVersion | None,
) -> None:
    monkeypatch.setattr(
        "backend_ops.app.repositories.prompt_versions."
        "get_latest_passing_for_target_agent",
        lambda session, target_agent: pv,
    )


# --- Service-level binding ------------------------------------------------


def test_service_writes_prompt_version_id_on_recommendation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    pv = _default_pv()
    _patch_pv_lookup(monkeypatch, pv)
    session, _ = _seed_with_incident(
        events=[
            _make_event(
                event_id="evt_1",
                incident_id="inc_a",
                received_at=_utc(2026, 5, 1),
                payload={"stockout_units": 5},
            )
        ],
    )
    result = run_stockout_recommendation(session, "inc_a")
    assert result.recommendation.prompt_version_id == pv.id
    assert (
        result.recommendation.prompt_version_id
        == STOCKOUT_RECOMMENDER_PROMPT_VERSION_ID
    )


def test_service_lookup_uses_stockout_recommender_target_agent(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seen_agents: list[str] = []

    def _spy(session: Any, target_agent: str) -> PromptVersion:
        seen_agents.append(target_agent)
        return _default_pv()

    monkeypatch.setattr(
        "backend_ops.app.repositories.prompt_versions."
        "get_latest_passing_for_target_agent",
        _spy,
    )
    session, _ = _seed_with_incident()
    run_stockout_recommendation(session, "inc_a")
    assert seen_agents == [STOCKOUT_RECOMMENDER_TARGET_AGENT]


def test_service_raises_conflict_when_no_passing_prompt_version(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Per the M3.9b contract the service does NOT silently fall
    back to NULL when the registry is empty."""
    _patch_pv_lookup(monkeypatch, None)
    session, _ = _seed_with_incident()
    with pytest.raises(ConflictError, match="prompt version"):
        run_stockout_recommendation(session, "inc_a")
    # Nothing was written.
    assert not any(isinstance(o, Recommendation) for o in session.added)
    assert not any(isinstance(o, PolicyDecision) for o in session.added)
    assert not any(isinstance(o, AuditLog) for o in session.added)


def test_service_rerun_keeps_same_prompt_version_id_and_does_not_mutate_first(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    pv = _default_pv()
    _patch_pv_lookup(monkeypatch, pv)
    session, _ = _seed_with_incident(
        events=[
            _make_event(
                event_id="evt_1",
                incident_id="inc_a",
                received_at=_utc(2026, 5, 1),
                payload={"stockout_units": 5},
            )
        ],
    )
    first = run_stockout_recommendation(session, "inc_a")
    snapshot = copy.deepcopy(first.recommendation.governance_truth_json)
    second = run_stockout_recommendation(session, "inc_a")

    # Two distinct recommendation rows, both bound to the same
    # prompt version row.
    assert first.recommendation.id != second.recommendation.id
    assert (
        first.recommendation.prompt_version_id
        == second.recommendation.prompt_version_id
        == pv.id
    )
    # Prior GovernanceTruth unchanged.
    assert first.recommendation.governance_truth_json == snapshot


# --- Endpoint-level binding -----------------------------------------------


class _ApiFakeSession:
    def __init__(self) -> None:
        self.added: list[Any] = []
        self.committed = False
        self.rolled_back = False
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
        self.rolled_back = True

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


def _orm_incident() -> Incident:
    inc = Incident(
        id="inc_a",
        organization_id="org_demo_control_tower",
        title="Stockout inc_a",
        incident_type="stockout",
        severity="MEDIUM",
        status="OPEN",
    )
    base = datetime(2026, 5, 1, 12, 0, 0, tzinfo=timezone.utc)
    inc.created_at = base
    inc.updated_at = base
    return inc


def _orm_event() -> Event:
    return Event(
        id="evt_1",
        incident_id="inc_a",
        event_type="stockout.detected",
        source_type="MANUAL",
        payload_json={
            "stockout_units": 10,
            "has_alternate_warehouse": True,
            "transfer_eta_hours": 4.0,
        },
        received_at=datetime(2026, 5, 1, 12, 0, 0, tzinfo=timezone.utc),
    )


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


_PV_DEFAULT_SENTINEL = object()


def _wire_api_repos(
    monkeypatch: pytest.MonkeyPatch,
    *,
    prompt_version: Any = _PV_DEFAULT_SENTINEL,
) -> None:
    """Wire all four repos for the run endpoint. `prompt_version`
    defaults to a freshly-built `_default_pv()`. Pass `None`
    explicitly to simulate "no PASSING prompt version registered"
    and prove the endpoint surfaces the resulting `ConflictError`
    as 409.
    """
    monkeypatch.setattr(
        "backend_ops.app.repositories.incidents.get_by_id",
        lambda session, ident: _orm_incident(),
    )
    monkeypatch.setattr(
        "backend_ops.app.repositories.events.list_for_incident",
        lambda session, incident_id: [_orm_event()],
    )
    monkeypatch.setattr(
        "backend_ops.app.repositories.users.get_by_email",
        lambda session, email: _make_user(),
    )
    if prompt_version is _PV_DEFAULT_SENTINEL:
        pv: PromptVersion | None = _default_pv()
    else:
        pv = prompt_version
    monkeypatch.setattr(
        "backend_ops.app.repositories.prompt_versions."
        "get_latest_passing_for_target_agent",
        lambda session, target_agent: pv,
    )


def _post_run(client: TestClient, incident_id: str = "inc_a"):
    return client.post(
        ROUTE_PATH.format(incident_id=incident_id),
        headers={"X-Demo-User-Email": SEED_USER_EMAIL},
    )


def test_endpoint_response_includes_prompt_version_id(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    _wire_api_repos(monkeypatch)
    response = _post_run(client)
    assert response.status_code == 201, response.text
    body = response.json()
    assert (
        body["recommendation"]["prompt_version_id"]
        == STOCKOUT_RECOMMENDER_PROMPT_VERSION_ID
    )


def test_endpoint_response_does_not_include_full_prompt_version_object(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    _wire_api_repos(monkeypatch)
    body = _post_run(client).json()
    rec = body["recommendation"]
    forbidden_keys = {
        "prompt_version",  # full object
        "prompt_text",
        "prompt_template",
        "system_prompt",
        "rendered_prompt",
        "llm_call_log",
        "llm_call_logs",
        "llm_call_log_id",
        "llm_response",
    }
    assert not (set(rec) & forbidden_keys), (
        f"recommendation must not expose prompt/LLM internals; "
        f"leaked: {set(rec) & forbidden_keys}"
    )
    assert not (set(body) & forbidden_keys)


def test_endpoint_still_writes_one_recommendation_one_policy_one_audit(
    client: TestClient,
    api_session_holder,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _wire_api_repos(monkeypatch)
    _post_run(client)
    session = api_session_holder["session"]
    recs = [o for o in session.added if isinstance(o, Recommendation)]
    pols = [o for o in session.added if isinstance(o, PolicyDecision)]
    audits = [o for o in session.added if isinstance(o, AuditLog)]
    assert len(recs) == 1
    assert len(pols) == 1
    assert len(audits) == 1
    assert recs[0].prompt_version_id == STOCKOUT_RECOMMENDER_PROMPT_VERSION_ID


def test_endpoint_returns_409_when_no_passing_prompt_version(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    _wire_api_repos(monkeypatch, prompt_version=None)
    response = _post_run(client)
    assert response.status_code == 409, response.text
    assert "prompt version" in response.json()["detail"]


# --- Boundary -------------------------------------------------------------


def test_alembic_head_unchanged_after_m3_9b() -> None:
    """M3.9b adds no migration. Live `alembic_version` head check
    lives in `test_live_db_infra.py`; here we just inspect the
    on-disk revision file list to confirm nothing new landed.
    """
    from pathlib import Path

    versions = sorted(
        p.name
        for p in (
            Path(__file__).resolve().parent.parent / "alembic" / "versions"
        ).iterdir()
        if p.is_file() and p.suffix == ".py" and not p.name.startswith("_")
    )
    # M5.1a appended `0010_action_outcomes.py` (schema foundation
    # only — no new route). M6.1 appended
    # `0011_network_tables.py` (configurable-twin schema foundation
    # only — no new route). M6.2.0 appended
    # `0012_audit_log_scope_generalization.py` (audit-table
    # generalization only — no new route). M7.3a appended
    # `0013_evidence_exports.py` (evidence-export persistence
    # foundation only — no new route).
    assert versions == [
        "0001_baseline.py",
        "0002_identity_tables.py",
        "0003_initial_ops_tables.py",
        "0004_audit_logs_append_only.py",
        "0005_recommendations.py",
        "0006_recommendation_guards.py",
        "0007_prompt_versions.py",
        "0008_llm_call_logs.py",
        "0009_pre_m4_guards.py",
        "0010_action_outcomes.py",
        "0011_network_tables.py",
        "0012_audit_log_scope_generalization.py",
        "0013_evidence_exports.py",
    ]


def test_no_new_route_after_m3_9b() -> None:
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
        route.path for route in app.routes
        if isinstance(route, Route) and route.path.startswith("/ops")
    }
    assert actual == expected


def test_evidence_exports_admitted_after_m7_3a() -> None:
    """M3.10a registered `llm_call_logs` as a placeholder, and
    M5.1a registered `action_attempts` and `observed_outcomes`
    as schema foundation. M7.3a now also registers
    `evidence_exports` as the export-pointer schema foundation;
    the matching `POST /export-bundle` route is still deferred
    to M7.3b."""
    from backend_ops.app import models  # noqa: F401  registers metadata
    from backend_ops.app.db.base import Base

    assert "evidence_exports" in Base.metadata.tables


def test_service_module_does_not_import_llm_provider_or_path_bc_or_l1() -> None:
    import ast
    from pathlib import Path

    svc = (
        Path(__file__).resolve().parent.parent
        / "app"
        / "services"
        / "recommendations.py"
    )
    src = svc.read_text(encoding="utf-8")
    for forbidden in (
        "anthropic",
        "openai",
        "src.event_loop_c",
        "src.session",
        "data.cases",
        "src.evaluation",
    ):
        assert forbidden not in src
    tree = ast.parse(src)
    forbidden_tops = {"data", "evaluation", "src", "scripts", "tools", "backend"}
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module:
            assert node.module.split(".", 1)[0] not in forbidden_tops
