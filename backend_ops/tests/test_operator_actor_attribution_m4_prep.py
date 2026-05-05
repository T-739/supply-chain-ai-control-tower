"""M3.11 / M4.0 operator actor-attribution hardening tests.

Per the M3 closeout audit risk M-1, the three remaining
operator-triggered M2 write routes — `POST /ops/incidents`,
`POST /ops/incidents/{id}/events`, `POST /ops/incidents/{id}/status-transition`
— now require demo identity (`X-Demo-User-Email`) and record
`actor_type="USER"` / `actor_id=user.id` on every audit row they
append. This module:

A. Creates incident: missing / unknown / inactive header → 401;
   valid → 201 + USER audit row.
B. Appends event: same identity surface; valid → 201 + USER audit
   row.
C. Status transition: same identity surface; valid → 200 + USER
   audit row + only `incident.status` and `incident.updated_at`
   mutated.
D. Already-hardened routes (human-decision, run-recommendation)
   re-asserted: still require demo identity, still emit USER
   audit rows.
E. Route surface + boundary unchanged.
"""

from __future__ import annotations

import ast
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi.testclient import TestClient
from starlette.routing import Route

from backend_ops.app.db.dependencies import get_db_session
from backend_ops.app.main import app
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

SEED_USER_EMAIL = "ops_manager@example.com"
SEED_USER_ID = "user_ops_manager"


# --- Fake session ---------------------------------------------------------


class FakeSession:
    """Minimal in-memory `Session` substitute for these route tests.

    Mirrors the M2 / M3.6b API-test patterns: supports `add` /
    `get` / `flush` / `commit` / `rollback` / `close`. Repos that
    use `session.execute(select(...))` (incidents lookup, events
    list, users lookup) are monkeypatched directly so this fake
    never sees a Select statement.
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
        now = datetime(2026, 5, 4, 12, 0, 0, tzinfo=timezone.utc)
        for obj in self.added:
            if isinstance(obj, Incident):
                if obj.created_at is None:
                    obj.created_at = now
                if obj.updated_at is None:
                    obj.updated_at = now
            elif isinstance(obj, Event) and obj.received_at is None:
                obj.received_at = now
            elif isinstance(obj, AuditLog) and obj.created_at is None:
                obj.created_at = now
            elif isinstance(obj, HumanDecision) and obj.signed_at is None:
                obj.signed_at = now
            elif (
                isinstance(obj, Recommendation) and obj.created_at is None
            ):
                obj.created_at = now
            elif (
                isinstance(obj, PolicyDecision) and obj.created_at is None
            ):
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


# --- Helpers --------------------------------------------------------------


def _make_user(
    *,
    user_id: str = SEED_USER_ID,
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


def _patch_seeded_user(
    monkeypatch: pytest.MonkeyPatch, user: User | None
) -> None:
    monkeypatch.setattr(
        "backend_ops.app.repositories.users.get_by_email",
        lambda session, email: user,
    )


def _orm_incident(
    *,
    id: str = "inc_attr_001",
    status: str = "OPEN",
    severity: str = "MEDIUM",
    incident_type: str = "stockout",
) -> Incident:
    inc = Incident(
        id=id,
        organization_id="org_demo_control_tower",
        title=f"Attribution test {id}",
        incident_type=incident_type,
        severity=severity,
        status=status,
    )
    base = datetime(2026, 5, 1, 12, 0, 0, tzinfo=timezone.utc)
    inc.created_at = base
    inc.updated_at = base
    return inc


def _patch_existing_incident(
    monkeypatch: pytest.MonkeyPatch, incident: Incident | None
) -> None:
    monkeypatch.setattr(
        "backend_ops.app.repositories.incidents.get_by_id",
        lambda session, ident: incident,
    )


@pytest.fixture()
def client(fake_session_holder: dict) -> TestClient:
    """TestClient with NO default header — each test sends the
    header explicitly so missing-header / unknown / inactive paths
    can be exercised cleanly.
    """
    return TestClient(app)


def _post_create_incident(
    client: TestClient, *, headers: dict | None
) -> Any:
    return client.post(
        "/ops/incidents",
        json={
            "id": "inc_attr_create_001",
            "organization_id": "org_demo_control_tower",
            "title": "Stockout — attribution test",
            "incident_type": "stockout",
            "severity": "MEDIUM",
        },
        headers=headers if headers is not None else {},
    )


def _post_append_event(
    client: TestClient, *, headers: dict | None
) -> Any:
    return client.post(
        "/ops/incidents/inc_attr_001/events",
        json={
            "id": "evt_attr_001",
            "event_type": "stockout.detected",
            "source_type": "MANUAL",
            "payload_json": {"sku": "SKU-X"},
        },
        headers=headers if headers is not None else {},
    )


def _post_status_transition(
    client: TestClient, *, headers: dict | None
) -> Any:
    return client.post(
        "/ops/incidents/inc_attr_001/status-transition",
        json={
            "target_status": "WAITING_HUMAN",
            "reason": "operator review",
        },
        headers=headers if headers is not None else {},
    )


# --- A. Create incident identity ------------------------------------------


def test_create_incident_missing_demo_user_header_returns_401(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    _patch_seeded_user(monkeypatch, _make_user())
    response = _post_create_incident(client, headers=None)
    assert response.status_code == 401
    assert "X-Demo-User-Email" in response.json()["detail"]


def test_create_incident_unknown_demo_user_returns_401(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    _patch_seeded_user(monkeypatch, None)
    response = _post_create_incident(
        client, headers={"X-Demo-User-Email": "ghost@example.com"}
    )
    assert response.status_code == 401
    assert "unknown demo user" in response.json()["detail"]


def test_create_incident_inactive_demo_user_returns_401(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    _patch_seeded_user(monkeypatch, _make_user(is_active=False))
    response = _post_create_incident(
        client, headers={"X-Demo-User-Email": SEED_USER_EMAIL}
    )
    assert response.status_code == 401
    assert "not active" in response.json()["detail"]


def test_create_incident_valid_demo_user_returns_201_with_user_audit(
    client: TestClient,
    fake_session_holder: dict,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _patch_seeded_user(monkeypatch, _make_user())
    response = _post_create_incident(
        client, headers={"X-Demo-User-Email": SEED_USER_EMAIL}
    )
    assert response.status_code == 201, response.text

    session = fake_session_holder["session"]
    audits = [o for o in session.added if isinstance(o, AuditLog)]
    incidents = [o for o in session.added if isinstance(o, Incident)]
    # No initial event in this request body; exactly one audit row.
    assert len(incidents) == 1
    assert len(audits) == 1
    assert audits[0].event_name == "incident.created"
    assert audits[0].actor_type == "USER"
    assert audits[0].actor_id == SEED_USER_ID


def test_create_incident_with_initial_event_uses_user_actor_on_both_audits(
    client: TestClient,
    fake_session_holder: dict,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _patch_seeded_user(monkeypatch, _make_user())
    response = client.post(
        "/ops/incidents",
        json={
            "id": "inc_attr_with_event_001",
            "organization_id": "org_demo_control_tower",
            "title": "Stockout — attribution + initial event",
            "incident_type": "stockout",
            "severity": "HIGH",
            "initial_event": {
                "id": "evt_attr_initial_001",
                "event_type": "stockout.detected",
                "source_type": "MANUAL",
                "payload_json": {"sku": "SKU-X"},
            },
        },
        headers={"X-Demo-User-Email": SEED_USER_EMAIL},
    )
    assert response.status_code == 201, response.text

    session = fake_session_holder["session"]
    audits = [o for o in session.added if isinstance(o, AuditLog)]
    # Two audit rows per ADR-004; both must carry USER actor.
    assert len(audits) == 2
    for audit in audits:
        assert audit.actor_type == "USER", audit.event_name
        assert audit.actor_id == SEED_USER_ID, audit.event_name


# --- B. Append event identity ---------------------------------------------


def test_append_event_missing_demo_user_header_returns_401(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    _patch_seeded_user(monkeypatch, _make_user())
    response = _post_append_event(client, headers=None)
    assert response.status_code == 401


def test_append_event_unknown_demo_user_returns_401(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    _patch_seeded_user(monkeypatch, None)
    response = _post_append_event(
        client, headers={"X-Demo-User-Email": "ghost@example.com"}
    )
    assert response.status_code == 401


def test_append_event_valid_demo_user_returns_201_with_user_audit(
    client: TestClient,
    fake_session_holder: dict,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _patch_seeded_user(monkeypatch, _make_user())
    _patch_existing_incident(monkeypatch, _orm_incident())
    response = _post_append_event(
        client, headers={"X-Demo-User-Email": SEED_USER_EMAIL}
    )
    assert response.status_code == 201, response.text

    session = fake_session_holder["session"]
    events = [o for o in session.added if isinstance(o, Event)]
    audits = [o for o in session.added if isinstance(o, AuditLog)]
    assert len(events) == 1
    assert len(audits) == 1
    assert audits[0].event_name == "incident.event.appended"
    assert audits[0].actor_type == "USER"
    assert audits[0].actor_id == SEED_USER_ID


# --- C. Status transition identity ---------------------------------------


def test_status_transition_missing_demo_user_header_returns_401(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    _patch_seeded_user(monkeypatch, _make_user())
    response = _post_status_transition(client, headers=None)
    assert response.status_code == 401


def test_status_transition_unknown_demo_user_returns_401(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    _patch_seeded_user(monkeypatch, None)
    response = _post_status_transition(
        client, headers={"X-Demo-User-Email": "ghost@example.com"}
    )
    assert response.status_code == 401


def test_status_transition_valid_demo_user_writes_user_audit_and_only_status_changes(
    client: TestClient,
    fake_session_holder: dict,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _patch_seeded_user(monkeypatch, _make_user())
    incident = _orm_incident()
    original_title = incident.title
    original_severity = incident.severity
    original_type = incident.incident_type
    _patch_existing_incident(monkeypatch, incident)

    response = _post_status_transition(
        client, headers={"X-Demo-User-Email": SEED_USER_EMAIL}
    )
    assert response.status_code == 200, response.text

    session = fake_session_holder["session"]
    audits = [o for o in session.added if isinstance(o, AuditLog)]
    assert len(audits) == 1
    assert audits[0].event_name == "incident.status.transitioned"
    assert audits[0].actor_type == "USER"
    assert audits[0].actor_id == SEED_USER_ID

    # M2.6 invariant — only `status` and `updated_at` may change on
    # the incident. Title / severity / type stay identical.
    assert incident.status == "WAITING_HUMAN"
    assert incident.title == original_title
    assert incident.severity == original_severity
    assert incident.incident_type == original_type


# --- D. Already-hardened routes (re-assertion) ---------------------------


def test_human_decision_still_requires_demo_identity_and_writes_user_audit(
    client: TestClient,
    fake_session_holder: dict,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _patch_seeded_user(monkeypatch, _make_user())
    _patch_existing_incident(monkeypatch, _orm_incident())

    # Missing header → 401.
    no_header = client.post(
        "/ops/incidents/inc_attr_001/human-decision",
        json={"decision_type": "APPROVE"},
        headers={},
    )
    assert no_header.status_code == 401

    # Valid → 201 + USER audit row.
    response = client.post(
        "/ops/incidents/inc_attr_001/human-decision",
        json={"decision_type": "APPROVE"},
        headers={"X-Demo-User-Email": SEED_USER_EMAIL},
    )
    assert response.status_code == 201, response.text
    audits = [
        o for o in fake_session_holder["session"].added
        if isinstance(o, AuditLog)
    ]
    assert any(
        a.event_name == "incident.human_decision.signed"
        and a.actor_type == "USER"
        and a.actor_id == SEED_USER_ID
        for a in audits
    )


def test_run_recommendation_still_requires_demo_identity_and_writes_user_audit(
    client: TestClient,
    fake_session_holder: dict,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _patch_seeded_user(monkeypatch, _make_user())
    _patch_existing_incident(monkeypatch, _orm_incident())
    monkeypatch.setattr(
        "backend_ops.app.repositories.events.list_for_incident",
        lambda session, incident_id: [],
    )
    monkeypatch.setattr(
        "backend_ops.app.repositories.prompt_versions."
        "get_latest_passing_for_target_agent",
        lambda session, target_agent: SimpleNamespace(
            id="pv_stockout_recommender_1_0"
        ),
    )

    # Missing header → 401.
    no_header = client.post(
        "/ops/incidents/inc_attr_001/run-recommendation",
        headers={},
    )
    assert no_header.status_code == 401

    # Valid → 201 + USER audit row with `recommendation.run`.
    response = client.post(
        "/ops/incidents/inc_attr_001/run-recommendation",
        headers={"X-Demo-User-Email": SEED_USER_EMAIL},
    )
    assert response.status_code == 201, response.text
    audits = [
        o for o in fake_session_holder["session"].added
        if isinstance(o, AuditLog)
    ]
    assert any(
        a.event_name == "recommendation.run"
        and a.actor_type == "USER"
        and a.actor_id == SEED_USER_ID
        for a in audits
    )


# --- E. Route surface / boundary -----------------------------------------


def test_ops_route_surface_unchanged_after_m4_prep() -> None:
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


@pytest.mark.parametrize("forbidden_method", ["PUT", "PATCH", "DELETE"])
def test_no_put_patch_delete_under_ops_after_m4_prep(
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


def test_alembic_head_unchanged_after_m4_prep() -> None:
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


def test_evidence_exports_admitted_after_m7_3a() -> None:
    """M5.1a registered `action_attempts` and `observed_outcomes`
    as schema foundation. M7.3a now also registers
    `evidence_exports` as the export-pointer schema foundation;
    the matching `POST /export-bundle` route is still deferred
    to M7.3b."""
    from backend_ops.app import models  # noqa: F401  registers metadata
    from backend_ops.app.db.base import Base

    assert "evidence_exports" in Base.metadata.tables


def test_incidents_api_module_does_not_import_l1_or_path_bc_or_llm() -> None:
    api_path = (
        Path(__file__).resolve().parent.parent
        / "app"
        / "api"
        / "incidents.py"
    )
    src = api_path.read_text(encoding="utf-8")
    for forbidden in (
        "anthropic",
        "openai",
        "src.event_loop_c",
        "src.session",
        "data.cases",
        "src.evaluation",
        "action_code_mapper",
    ):
        assert forbidden not in src
    tree = ast.parse(src)
    forbidden_tops = {
        "data",
        "evaluation",
        "src",
        "scripts",
        "tools",
        "backend",
    }
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module:
            assert node.module.split(".", 1)[0] not in forbidden_tops
