"""M2.7 — `POST /ops/incidents/{incident_id}/human-decision` tests.

Concerns covered:

1. Demo identity (`X-Demo-User-Email`):
   - missing header -> 401
   - unknown user -> 401
   - inactive user -> 401
   - active seeded user -> 200/201 with the resolved user piped
     into the audit row (`actor_type="USER"`, `actor_id=user.id`)
2. Append-only contract:
   - one `human_decisions` row + one `audit_logs` row per request
   - audit `event_name="incident.human_decision.signed"`
   - audit `before_json=None`; `after_json` carries
     incident_id / human_decision_id / user_id / role /
     decision_type / selected_action_type / rationale_present
   - prior decisions on the same incident are not modified
   - existing repos / services do not gain update / delete helpers
3. Service rules:
   - REJECT and OVERRIDE require non-empty rationale -> 409
   - APPROVE and REQUEST_MORE_INFO may omit rationale
   - whitespace-only rationale is treated as missing
4. Validation:
   - invalid `decision_type` / `selected_action_type` -> 422
   - unknown extra fields -> 422
5. Boundary checks:
   - service does not call commit / rollback (AST scan)
   - signing a decision does not mutate the incident's status
   - no L1 imports / `data/cases` references in M2.7-touched files

Tests use a hand-rolled FakeSession that flushes server defaults
onto `HumanDecision` rows; SQLite is unavailable for these tables
because `audit_logs.before_json/after_json` and `events.payload_json`
use PostgreSQL `JSONB`.
"""

from __future__ import annotations

import ast
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from backend_ops.app.api.dependencies import DEMO_USER_HEADER_NAME
from backend_ops.app.db.dependencies import get_db_session
from backend_ops.app.main import app
from backend_ops.app.models.identity import User
from backend_ops.app.models.operations import (
    AuditLog,
    Event,
    HumanDecision,
    Incident,
)
from backend_ops.app.services import human_decisions as human_decisions_service


# --- Fake session ----------------------------------------------------------


class FakeSession:
    """Minimal in-memory `Session` substitute for human-decision tests."""

    def __init__(self) -> None:
        self.added: list[object] = []
        self.flush_count = 0
        self.commit_count = 0
        self.rollback_count = 0
        self.closed = False

    def add(self, obj: object) -> None:
        self.added.append(obj)

    def flush(self) -> None:
        self.flush_count += 1
        now = datetime(2026, 5, 3, 9, 0, 0, tzinfo=timezone.utc)
        for obj in self.added:
            if isinstance(obj, Incident):
                if obj.created_at is None:
                    obj.created_at = now
                if obj.updated_at is None:
                    obj.updated_at = now
            elif isinstance(obj, Event):
                if obj.received_at is None:
                    obj.received_at = now
            elif isinstance(obj, AuditLog):
                if obj.created_at is None:
                    obj.created_at = now
            elif isinstance(obj, HumanDecision):
                if getattr(obj, "signed_at", None) is None:
                    obj.signed_at = now

    def commit(self) -> None:
        self.commit_count += 1

    def rollback(self) -> None:
        self.rollback_count += 1

    def close(self) -> None:
        self.closed = True

    def get(self, model: type, ident: str) -> object | None:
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
    return TestClient(app)


# --- Helpers ---------------------------------------------------------------


def _make_user(
    *,
    user_id: str = "user_ops_manager",
    email: str = "ops_manager@example.com",
    role_name: str = "OPS_MANAGER",
    is_active: bool = True,
):
    """Return a duck-typed user with the attributes the service reads.

    Constructing a real ORM `User` and then assigning a fake `role`
    relationship trips SQLAlchemy's instrumented setter (it expects
    a mapped instance). The service / dependency only read
    `user.id`, `user.email`, `user.is_active`, `user.role.name`, so
    a `SimpleNamespace` is sufficient and keeps the test free of
    ORM coupling.
    """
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
    id: str,
    status: str = "OPEN",
) -> Incident:
    inc = Incident(
        id=id,
        organization_id="org_demo_control_tower",
        title=f"Stockout {id}",
        incident_type="stockout",
        severity="HIGH",
        status=status,
    )
    base = datetime(2026, 5, 1, 12, 0, 0, tzinfo=timezone.utc)
    inc.created_at = base
    inc.updated_at = base
    return inc


def _patch_seeded_user(
    monkeypatch: pytest.MonkeyPatch, user: User | None
) -> None:
    monkeypatch.setattr(
        "backend_ops.app.repositories.users.get_by_email",
        lambda session, email: user,
    )


def _patch_existing_incident(
    monkeypatch: pytest.MonkeyPatch, incident: Incident | None
) -> None:
    monkeypatch.setattr(
        "backend_ops.app.repositories.incidents.get_by_id",
        lambda session, ident: incident,
    )


# --- Demo identity --------------------------------------------------------


def test_human_decision_route_is_registered() -> None:
    from starlette.routing import Route

    paths_methods = {
        (route.path, m)
        for route in app.routes
        if isinstance(route, Route)
        for m in (route.methods or set())
    }
    assert (
        "/ops/incidents/{incident_id}/human-decision",
        "POST",
    ) in paths_methods


def test_missing_demo_user_header_returns_401(client: TestClient) -> None:
    response = client.post(
        "/ops/incidents/inc_x/human-decision",
        json={"decision_type": "APPROVE"},
    )
    assert response.status_code == 401
    assert DEMO_USER_HEADER_NAME in response.json()["detail"]


def test_unknown_demo_user_returns_401(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    _patch_seeded_user(monkeypatch, None)
    response = client.post(
        "/ops/incidents/inc_x/human-decision",
        json={"decision_type": "APPROVE"},
        headers={DEMO_USER_HEADER_NAME: "stranger@example.com"},
    )
    assert response.status_code == 401
    assert "stranger@example.com" in response.json()["detail"]


def test_inactive_demo_user_returns_401(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    user = _make_user(is_active=False)
    _patch_seeded_user(monkeypatch, user)
    response = client.post(
        "/ops/incidents/inc_x/human-decision",
        json={"decision_type": "APPROVE"},
        headers={DEMO_USER_HEADER_NAME: user.email},
    )
    assert response.status_code == 401
    assert "not active" in response.json()["detail"]


# --- Happy paths ----------------------------------------------------------


def test_active_user_can_sign_approve(
    client: TestClient,
    fake_session_holder: dict,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    user = _make_user()
    incident = _orm_incident(id="inc_hd_001", status="WAITING_HUMAN")
    _patch_seeded_user(monkeypatch, user)
    _patch_existing_incident(monkeypatch, incident)

    response = client.post(
        "/ops/incidents/inc_hd_001/human-decision",
        json={
            "id": "hdec_test_001",
            "decision_type": "APPROVE",
        },
        headers={DEMO_USER_HEADER_NAME: user.email},
    )
    assert response.status_code == 201, response.text
    body = response.json()

    assert body["human_decision"]["id"] == "hdec_test_001"
    assert body["human_decision"]["incident_id"] == "inc_hd_001"
    assert body["human_decision"]["user_id"] == user.id
    # Role snapshotted from user.role.name
    assert body["human_decision"]["role"] == "OPS_MANAGER"
    assert body["human_decision"]["decision_type"] == "APPROVE"
    assert body["human_decision"]["rationale"] is None
    assert body["audit_log_id"].startswith("aud_")

    session = fake_session_holder["session"]
    decisions = [o for o in session.added if isinstance(o, HumanDecision)]
    audits = [o for o in session.added if isinstance(o, AuditLog)]
    assert len(decisions) == 1
    assert len(audits) == 1
    audit = audits[0]
    assert audit.event_name == "incident.human_decision.signed"
    assert audit.actor_type == "USER"
    assert audit.actor_id == user.id
    assert audit.before_json is None
    assert audit.after_json == {
        "incident_id": "inc_hd_001",
        "human_decision_id": "hdec_test_001",
        "user_id": user.id,
        "role": "OPS_MANAGER",
        "decision_type": "APPROVE",
        "selected_action_type": None,
        "rationale_present": False,
    }
    # Existing incident status must NOT be changed by signing.
    assert incident.status == "WAITING_HUMAN"
    # Dependency commits exactly once on clean exit.
    assert session.commit_count == 1
    assert session.rollback_count == 0
    assert session.closed is True


def test_active_user_can_sign_request_more_info_without_rationale(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    user = _make_user()
    incident = _orm_incident(id="inc_hd_rmi")
    _patch_seeded_user(monkeypatch, user)
    _patch_existing_incident(monkeypatch, incident)

    response = client.post(
        "/ops/incidents/inc_hd_rmi/human-decision",
        json={"decision_type": "REQUEST_MORE_INFO"},
        headers={DEMO_USER_HEADER_NAME: user.email},
    )
    assert response.status_code == 201, response.text
    assert response.json()["human_decision"]["decision_type"] == (
        "REQUEST_MORE_INFO"
    )


@pytest.mark.parametrize("decision_type", ["REJECT", "OVERRIDE"])
def test_reject_or_override_with_rationale_succeed(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
    fake_session_holder: dict,
    decision_type: str,
) -> None:
    user = _make_user()
    incident = _orm_incident(id=f"inc_hd_{decision_type.lower()}")
    _patch_seeded_user(monkeypatch, user)
    _patch_existing_incident(monkeypatch, incident)

    response = client.post(
        f"/ops/incidents/{incident.id}/human-decision",
        json={
            "decision_type": decision_type,
            "selected_action_type": "EXPEDITE",
            "rationale": "operator-supplied reason",
        },
        headers={DEMO_USER_HEADER_NAME: user.email},
    )
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["human_decision"]["decision_type"] == decision_type
    assert body["human_decision"]["selected_action_type"] == "EXPEDITE"
    assert body["human_decision"]["rationale"] == "operator-supplied reason"

    session = fake_session_holder["session"]
    audits = [o for o in session.added if isinstance(o, AuditLog)]
    assert len(audits) == 1
    assert audits[0].after_json["rationale_present"] is True


@pytest.mark.parametrize("decision_type", ["REJECT", "OVERRIDE"])
def test_reject_or_override_without_rationale_returns_409(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
    decision_type: str,
) -> None:
    user = _make_user()
    incident = _orm_incident(id=f"inc_hd_{decision_type.lower()}_no_reason")
    _patch_seeded_user(monkeypatch, user)
    _patch_existing_incident(monkeypatch, incident)

    response = client.post(
        f"/ops/incidents/{incident.id}/human-decision",
        json={"decision_type": decision_type},
        headers={DEMO_USER_HEADER_NAME: user.email},
    )
    assert response.status_code == 409
    assert decision_type in response.json()["detail"]


@pytest.mark.parametrize("decision_type", ["REJECT", "OVERRIDE"])
def test_whitespace_only_rationale_is_treated_as_missing(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
    decision_type: str,
) -> None:
    user = _make_user()
    incident = _orm_incident(id=f"inc_hd_ws_{decision_type.lower()}")
    _patch_seeded_user(monkeypatch, user)
    _patch_existing_incident(monkeypatch, incident)

    response = client.post(
        f"/ops/incidents/{incident.id}/human-decision",
        json={"decision_type": decision_type, "rationale": "   \n\t "},
        headers={DEMO_USER_HEADER_NAME: user.email},
    )
    assert response.status_code == 409


def test_human_decision_404_when_incident_missing(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    user = _make_user()
    _patch_seeded_user(monkeypatch, user)
    _patch_existing_incident(monkeypatch, None)

    response = client.post(
        "/ops/incidents/inc_missing/human-decision",
        json={"decision_type": "APPROVE"},
        headers={DEMO_USER_HEADER_NAME: user.email},
    )
    assert response.status_code == 404
    assert "inc_missing" in response.json()["detail"]


def test_invalid_decision_type_returns_422(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    user = _make_user()
    _patch_seeded_user(monkeypatch, user)
    response = client.post(
        "/ops/incidents/inc_x/human-decision",
        json={"decision_type": "MAYBE"},
        headers={DEMO_USER_HEADER_NAME: user.email},
    )
    assert response.status_code == 422
    detail = response.json()["detail"]
    assert any("decision_type" in str(d).lower() for d in detail)


def test_invalid_selected_action_type_returns_422(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    user = _make_user()
    _patch_seeded_user(monkeypatch, user)
    response = client.post(
        "/ops/incidents/inc_x/human-decision",
        json={
            "decision_type": "APPROVE",
            "selected_action_type": "TELEPORT",
        },
        headers={DEMO_USER_HEADER_NAME: user.email},
    )
    assert response.status_code == 422
    detail = response.json()["detail"]
    assert any("selected_action_type" in str(d).lower() for d in detail)


def test_extra_fields_rejected(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    user = _make_user()
    _patch_seeded_user(monkeypatch, user)
    response = client.post(
        "/ops/incidents/inc_x/human-decision",
        json={"decision_type": "APPROVE", "rogue": True},
        headers={DEMO_USER_HEADER_NAME: user.email},
    )
    assert response.status_code == 422


def test_id_is_generated_when_omitted(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    user = _make_user()
    incident = _orm_incident(id="inc_hd_genid")
    _patch_seeded_user(monkeypatch, user)
    _patch_existing_incident(monkeypatch, incident)
    response = client.post(
        "/ops/incidents/inc_hd_genid/human-decision",
        json={"decision_type": "APPROVE"},
        headers={DEMO_USER_HEADER_NAME: user.email},
    )
    assert response.status_code == 201
    body = response.json()
    assert body["human_decision"]["id"].startswith("hdec_")
    assert len(body["human_decision"]["id"]) > len("hdec_")


# --- Service-level direct calls -------------------------------------------


def test_sign_decision_service_returns_bundle(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    user = _make_user(role_name="APPROVER")
    incident = _orm_incident(id="inc_svc_hd")
    _patch_existing_incident(monkeypatch, incident)
    session = FakeSession()

    signed = human_decisions_service.sign_decision(
        session,
        incident_id="inc_svc_hd",
        user=user,
        decision_type="APPROVE",
        selected_action_type=None,
        rationale=None,
        human_decision_id="hdec_svc_001",
        audit_log_id="aud_svc_hd_001",
    )

    assert signed.human_decision.id == "hdec_svc_001"
    assert signed.human_decision.user_id == user.id
    assert signed.human_decision.role == "APPROVER"
    assert signed.audit_log.id == "aud_svc_hd_001"
    assert signed.audit_log.actor_type == "USER"
    assert signed.audit_log.actor_id == user.id
    assert signed.audit_log.event_name == "incident.human_decision.signed"
    assert session.flush_count == 1
    assert session.commit_count == 0
    assert session.rollback_count == 0


def test_sign_decision_raises_conflict_for_reject_without_rationale(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from backend_ops.app.core.exceptions import ConflictError

    user = _make_user()
    incident = _orm_incident(id="inc_svc_hd_no_reason")
    _patch_existing_incident(monkeypatch, incident)
    session = FakeSession()

    with pytest.raises(ConflictError, match="REJECT"):
        human_decisions_service.sign_decision(
            session,
            incident_id="inc_svc_hd_no_reason",
            user=user,
            decision_type="REJECT",
            selected_action_type=None,
            rationale=None,
            human_decision_id="hdec_svc_bad",
            audit_log_id="aud_svc_bad",
        )
    # Nothing should have landed in the session.
    assert session.added == []


def test_sign_decision_service_raises_not_found(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from backend_ops.app.core.exceptions import NotFoundError

    user = _make_user()
    _patch_existing_incident(monkeypatch, None)
    session = FakeSession()

    with pytest.raises(NotFoundError, match="inc_x"):
        human_decisions_service.sign_decision(
            session,
            incident_id="inc_x",
            user=user,
            decision_type="APPROVE",
            selected_action_type=None,
            rationale=None,
            human_decision_id="hdec_unused",
            audit_log_id="aud_unused",
        )
    assert session.added == []


# --- Boundary checks -----------------------------------------------------


_BACKEND_OPS_ROOT = Path(__file__).resolve().parent.parent
_M2_7_FILES = (
    _BACKEND_OPS_ROOT / "app" / "services" / "human_decisions.py",
    _BACKEND_OPS_ROOT / "app" / "api" / "dependencies.py",
    _BACKEND_OPS_ROOT / "app" / "api" / "incidents.py",
    _BACKEND_OPS_ROOT / "app" / "schemas" / "operations.py",
    _BACKEND_OPS_ROOT / "app" / "core" / "ids.py",
)


def _calls_commit_or_rollback(path: Path) -> list[tuple[int, str]]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    return [
        (n.lineno, n.attr)
        for n in ast.walk(tree)
        if isinstance(n, ast.Attribute) and n.attr in {"commit", "rollback"}
    ]


def test_human_decision_service_does_not_commit_or_rollback() -> None:
    offenders = _calls_commit_or_rollback(
        _BACKEND_OPS_ROOT / "app" / "services" / "human_decisions.py"
    )
    assert not offenders, (
        f"services/human_decisions.py must not call commit/rollback; "
        f"found: {offenders}."
    )


def test_human_decision_service_no_update_or_delete_helpers() -> None:
    """The human-decisions service is append-only at every layer."""
    src = (
        _BACKEND_OPS_ROOT / "app" / "services" / "human_decisions.py"
    ).read_text(encoding="utf-8")
    tree = ast.parse(src)
    public_names = {
        node.name
        for node in tree.body
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        and not node.name.startswith("_")
    }
    forbidden = {"update", "delete", "remove", "drop", "patch", "set"}
    leaked = sorted(
        n
        for n in public_names
        if any(n.lower().startswith(k) or n.lower() == k for k in forbidden)
    )
    assert not leaked, (
        f"human-decisions service must be append-only; saw: {leaked}."
    )


def test_human_decisions_repo_remains_append_only() -> None:
    """Defensive: M2.7 must not add update/delete to the
    `human_decisions` repo (M2.1's append-only invariant)."""
    src = (
        _BACKEND_OPS_ROOT
        / "app"
        / "repositories"
        / "human_decisions.py"
    ).read_text(encoding="utf-8")
    tree = ast.parse(src)
    names = {
        n.name
        for n in tree.body
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
        and not n.name.startswith("_")
    }
    assert names == {"add", "get_by_id", "list_for_incident"}, (
        f"human_decisions repo must be insert/read only; got {names}."
    )


def test_no_l1_imports_in_m2_7_files() -> None:
    forbidden_top_levels = {"evaluation", "action_code_mapper", "data"}
    for path in _M2_7_FILES:
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    top = alias.name.split(".", 1)[0]
                    assert top not in forbidden_top_levels, (
                        f"{path.name} imports forbidden L1 module {alias.name}"
                    )
            elif isinstance(node, ast.ImportFrom):
                if node.level and node.level > 0:
                    continue
                if node.module is None:
                    continue
                top = node.module.split(".", 1)[0]
                assert top not in forbidden_top_levels, (
                    f"{path.name} imports forbidden L1 module {node.module}"
                )


def test_no_data_cases_string_in_m2_7_files() -> None:
    for path in _M2_7_FILES:
        tree = ast.parse(path.read_text(encoding="utf-8"))
        # Skip the leading module docstring, which is allowed to mention
        # boundary terms.
        body = tree.body
        docstring = (
            body[0].value
            if body
            and isinstance(body[0], ast.Expr)
            and isinstance(body[0].value, ast.Constant)
            and isinstance(body[0].value.value, str)
            else None
        )
        for node in ast.walk(tree):
            if not (
                isinstance(node, ast.Constant) and isinstance(node.value, str)
            ):
                continue
            if docstring is not None and node is docstring:
                continue
            assert "data/cases" not in node.value, (
                f"{path.name} references the L1 oracle path data/cases at "
                f"line {node.lineno}: {node.value!r}"
            )
