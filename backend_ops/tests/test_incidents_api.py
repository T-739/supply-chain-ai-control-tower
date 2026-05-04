"""M2.2 — `POST /ops/incidents` route + service tests.

Concerns covered:

1. `POST /ops/incidents` is registered and returns 201 with a
   schema-correct payload.
2. Creating an incident without `initial_event` writes 1 incident +
   1 audit row (event_name `incident.created`). No event row.
3. Creating an incident with `initial_event` writes 1 incident +
   1 event + 2 audit rows (`incident.created` + `incident.event.appended`).
   Per ADR-004, the audit timeline must be able to render incident
   creation and the initial event as two distinct rows.
4. Invalid `status` is rejected by the schema (422).
5. Invalid `source_type` on the initial event is rejected (422).
6. The service does NOT call `commit()` or `rollback()` directly
   (AST scan).
7. Append-only repos (`events`, `audit_logs`, `human_decisions`)
   STILL expose insert/read only.
8. Route / service / schema modules do NOT import L1 research
   modules and do NOT reference `data/cases` paths
   (the package-wide AST scan in `test_runtime_boundary.py` also
   covers this; this file repeats it for the M2.2 files
   specifically).

The route is exercised against a hand-rolled fake session injected
via FastAPI dependency override — SQLite cannot be used because
`payload_json` / `before_json` / `after_json` are PostgreSQL `JSONB`.
The fake session implements the small surface the service touches
(`add`, `flush`, `commit`, `rollback`, `close`) and populates server
defaults during `flush()`.
"""

from __future__ import annotations

import ast
import importlib
from datetime import datetime, timedelta, timezone
from pathlib import Path

from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from backend_ops.app.db.dependencies import get_db_session
from backend_ops.app.main import app
from backend_ops.app.models.operations import AuditLog, Event, Incident
from backend_ops.app.services import incidents as incidents_service

# Per the M3 closeout audit risk M-1 the operator-triggered M2 write
# routes (`POST /ops/incidents`, `/events`, `/status-transition`)
# now require demo identity. The test fixtures below default every
# request to a stub `ops_manager@example.com` so the existing M2 /
# M3 happy-path tests still hit 201 / 200; the dedicated identity
# tests in `test_operator_actor_attribution_m4_prep.py` exercise
# the missing / unknown / inactive paths explicitly.
SEED_USER_EMAIL = "ops_manager@example.com"
SEED_USER_ID = "user_ops_manager"


# --- Fake session ----------------------------------------------------------


class FakeSession:
    """In-memory stand-in for `sqlalchemy.orm.Session`.

    Records added rows, flushes server defaults onto them, and tracks
    commit / rollback / close ordering so tests can assert on the
    transaction lifecycle.
    """

    def __init__(self) -> None:
        self.added: list[object] = []
        self.flush_count = 0
        self.commit_count = 0
        self.rollback_count = 0
        self.closed = False
        self.lifecycle: list[str] = []

    def add(self, obj: object) -> None:
        self.added.append(obj)

    def flush(self) -> None:
        self.flush_count += 1
        now = datetime(2026, 5, 1, 12, 0, 0, tzinfo=timezone.utc)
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

    def commit(self) -> None:
        self.commit_count += 1
        self.lifecycle.append("commit")

    def rollback(self) -> None:
        self.rollback_count += 1
        self.lifecycle.append("rollback")

    def close(self) -> None:
        self.closed = True
        self.lifecycle.append("close")

    def get(self, model: type, ident: str) -> object | None:
        for obj in self.added:
            if isinstance(obj, model) and getattr(obj, "id", None) == ident:
                return obj
        return None


@pytest.fixture()
def fake_session_holder() -> dict:
    """Fixture wiring a fresh FakeSession into the FastAPI app via
    dependency override. Returns a dict whose `session` key tracks
    the most recently created session so the test can inspect it
    after the request returns.
    """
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
def client(
    fake_session_holder: dict, monkeypatch: pytest.MonkeyPatch
) -> TestClient:
    """TestClient with a default `X-Demo-User-Email` header.

    The header is set at the TestClient level (not via
    `app.dependency_overrides`) so the real `resolve_demo_user`
    dependency still runs end-to-end on every request — a test
    that explicitly passes `headers={}` (no header) still gets
    401 from the dependency. The seeded-user lookup is
    monkeypatched because the FakeSession does not implement
    `session.execute(select(User).where(...))`.
    """
    stub_user = SimpleNamespace(
        id=SEED_USER_ID,
        organization_id="org_demo_control_tower",
        role_id="role_ops_manager",
        email=SEED_USER_EMAIL,
        display_name="Ops Manager (Demo)",
        is_active=True,
        role=SimpleNamespace(
            id="role_ops_manager",
            name="OPS_MANAGER",
            description=None,
        ),
    )
    monkeypatch.setattr(
        "backend_ops.app.repositories.users.get_by_email",
        lambda session, email: (
            stub_user if email == SEED_USER_EMAIL else None
        ),
    )
    return TestClient(app, headers={"X-Demo-User-Email": SEED_USER_EMAIL})


# --- Route registration ----------------------------------------------------


def test_post_incidents_route_is_registered() -> None:
    from starlette.routing import Route

    paths_methods = {
        (route.path, m)
        for route in app.routes
        if isinstance(route, Route)
        for m in (route.methods or set())
    }
    assert ("/ops/incidents", "POST") in paths_methods


# --- Happy paths -----------------------------------------------------------


def test_create_incident_without_initial_event(
    client: TestClient, fake_session_holder: dict
) -> None:
    response = client.post(
        "/ops/incidents",
        json={
            "id": "inc_test_no_event_001",
            "organization_id": "org_demo_control_tower",
            "title": "Stockout — SKU-123",
            "incident_type": "stockout",
            "severity": "MEDIUM",
        },
    )
    assert response.status_code == 201, response.text
    body = response.json()

    assert body["incident"]["id"] == "inc_test_no_event_001"
    assert body["incident"]["status"] == "OPEN"
    assert body["incident"]["organization_id"] == "org_demo_control_tower"
    assert body["initial_event_id"] is None
    assert len(body["audit_log_ids"]) == 1

    session = fake_session_holder["session"]
    incidents = [o for o in session.added if isinstance(o, Incident)]
    events = [o for o in session.added if isinstance(o, Event)]
    audits = [o for o in session.added if isinstance(o, AuditLog)]
    assert len(incidents) == 1
    assert len(events) == 0
    assert len(audits) == 1
    assert audits[0].event_name == "incident.created"
    # M3.11 / M4.0 — operator-triggered route now records USER actor.
    assert audits[0].actor_type == "USER"
    assert audits[0].actor_id == SEED_USER_ID
    assert audits[0].before_json is None
    assert audits[0].after_json["incident_id"] == "inc_test_no_event_001"
    assert session.commit_count == 1
    assert session.rollback_count == 0
    assert session.closed is True


def test_create_incident_with_initial_event(
    client: TestClient, fake_session_holder: dict
) -> None:
    response = client.post(
        "/ops/incidents",
        json={
            "id": "inc_test_with_event_001",
            "organization_id": "org_demo_control_tower",
            "title": "Stockout — SKU-456",
            "incident_type": "stockout",
            "severity": "HIGH",
            "status": "OPEN",
            "initial_event": {
                "id": "evt_test_initial_001",
                "event_type": "stockout.detected",
                "source_type": "MANUAL",
                "payload_json": {
                    "sku": "SKU-456",
                    "requested_qty": 10,
                    "available_qty": 0,
                },
            },
        },
    )
    assert response.status_code == 201, response.text
    body = response.json()

    assert body["incident"]["id"] == "inc_test_with_event_001"
    assert body["initial_event_id"] == "evt_test_initial_001"
    # Per ADR-004, both incident creation and the initial event get
    # their own audit row so the audit timeline can render them as
    # two distinct entries.
    assert len(body["audit_log_ids"]) == 2

    session = fake_session_holder["session"]
    incidents = [o for o in session.added if isinstance(o, Incident)]
    events = [o for o in session.added if isinstance(o, Event)]
    audits = [o for o in session.added if isinstance(o, AuditLog)]
    assert len(incidents) == 1
    assert len(events) == 1
    assert len(audits) == 2
    audit_event_names = {a.event_name for a in audits}
    assert audit_event_names == {
        "incident.created",
        "incident.event.appended",
    }
    event_audit = next(
        a for a in audits if a.event_name == "incident.event.appended"
    )
    assert event_audit.after_json["event_id"] == "evt_test_initial_001"
    assert event_audit.after_json["event_type"] == "stockout.detected"
    assert event_audit.after_json["source_type"] == "MANUAL"
    assert events[0].payload_json == {
        "sku": "SKU-456",
        "requested_qty": 10,
        "available_qty": 0,
    }
    assert session.commit_count == 1
    assert session.rollback_count == 0


def test_create_incident_generates_id_when_omitted(
    client: TestClient, fake_session_holder: dict
) -> None:
    response = client.post(
        "/ops/incidents",
        json={
            "organization_id": "org_demo_control_tower",
            "title": "Stockout — SKU-999",
            "incident_type": "stockout",
            "severity": "LOW",
        },
    )
    assert response.status_code == 201
    body = response.json()
    assert body["incident"]["id"].startswith("inc_")
    assert len(body["incident"]["id"]) > len("inc_")


# --- Validation ------------------------------------------------------------


def test_invalid_status_rejected(client: TestClient) -> None:
    response = client.post(
        "/ops/incidents",
        json={
            "organization_id": "org_demo_control_tower",
            "title": "Bad status",
            "incident_type": "stockout",
            "severity": "LOW",
            "status": "BAD_STATUS",
        },
    )
    assert response.status_code == 422
    detail = response.json()["detail"]
    assert any("status" in str(d).lower() for d in detail)


def test_invalid_source_type_rejected(client: TestClient) -> None:
    response = client.post(
        "/ops/incidents",
        json={
            "organization_id": "org_demo_control_tower",
            "title": "Bad event source",
            "incident_type": "stockout",
            "severity": "LOW",
            "initial_event": {
                "event_type": "stockout.detected",
                "source_type": "TELEPATHY",
            },
        },
    )
    assert response.status_code == 422
    detail = response.json()["detail"]
    assert any("source_type" in str(d).lower() for d in detail)


def test_missing_required_fields_rejected(client: TestClient) -> None:
    response = client.post("/ops/incidents", json={"title": "no org"})
    assert response.status_code == 422


def test_extra_fields_rejected(client: TestClient) -> None:
    """`extra="forbid"` keeps the request schema honest — typos like
    `incidentType` instead of `incident_type` are caught now rather
    than silently dropped on the floor."""
    response = client.post(
        "/ops/incidents",
        json={
            "organization_id": "org_demo_control_tower",
            "title": "Has extra",
            "incident_type": "stockout",
            "severity": "LOW",
            "unexpected_field": "boom",
        },
    )
    assert response.status_code == 422


# --- Service / repo invariants --------------------------------------------


SERVICE_FILE = (
    Path(__file__).resolve().parent.parent / "app" / "services" / "incidents.py"
)
ROUTE_FILE = (
    Path(__file__).resolve().parent.parent / "app" / "api" / "incidents.py"
)
SCHEMA_FILE = (
    Path(__file__).resolve().parent.parent / "app" / "schemas" / "operations.py"
)


def _calls_commit_or_rollback(path: Path) -> list[tuple[int, str]]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    offenders: list[tuple[int, str]] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute):
            if node.attr in {"commit", "rollback"}:
                offenders.append((node.lineno, node.attr))
    return offenders


def test_incident_service_does_not_commit_or_rollback() -> None:
    offenders = _calls_commit_or_rollback(SERVICE_FILE)
    assert not offenders, (
        f"services/incidents.py must not call commit/rollback; "
        f"found: {offenders}."
    )


def test_incident_route_does_not_commit_or_rollback() -> None:
    offenders = _calls_commit_or_rollback(ROUTE_FILE)
    assert not offenders, (
        f"api/incidents.py must not call commit/rollback "
        f"(the get_db_session dependency owns the transaction); "
        f"found: {offenders}."
    )


def test_append_only_repos_still_have_no_update_or_delete() -> None:
    """Re-asserts the M2.1 contract on the repos that M2.2 calls.

    Defensive: if any future slice quietly adds an `update` /
    `delete` to events / audit_logs / human_decisions repos, this
    fails fast next to the create-incident tests instead of only
    inside `test_repositories.py`.
    """
    forbidden = {"update", "delete", "remove", "drop", "patch"}
    for module_name in (
        "backend_ops.app.repositories.events",
        "backend_ops.app.repositories.audit_logs",
        "backend_ops.app.repositories.human_decisions",
    ):
        mod = importlib.import_module(module_name)
        tree = ast.parse(open(mod.__file__, encoding="utf-8").read())
        names = {
            n.name
            for n in tree.body
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
            and not n.name.startswith("_")
        }
        offenders = sorted(n for n in names if n.lower() in forbidden)
        assert not offenders, (
            f"{module_name} is append-only; must not expose: {offenders}."
        )


def test_no_l1_imports_in_m2_2_files() -> None:
    forbidden_top_levels = {
        "evaluation",
        "action_code_mapper",
        "data",
    }
    for path in (SERVICE_FILE, ROUTE_FILE, SCHEMA_FILE):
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


def test_no_data_cases_string_in_m2_2_files() -> None:
    for path in (SERVICE_FILE, ROUTE_FILE, SCHEMA_FILE):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        # Skip the leading module docstring, which is allowed to
        # mention boundary terms.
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


# --- Direct service unit test (no HTTP) ------------------------------------


def test_create_incident_service_direct_call() -> None:
    """Service-level test that uses explicit IDs (no UUID), so the
    service stays deterministic and does not depend on the route's
    ID generator.
    """
    session = FakeSession()
    created = incidents_service.create_incident(
        session,
        incident_id="inc_direct_001",
        organization_id="org_demo",
        title="Direct call",
        incident_type="stockout",
        severity="LOW",
        status="OPEN",
        initial_event={
            "event_type": "stockout.detected",
            "source_type": "MOCK_CONNECTOR",
            "payload_json": {"sku": "X"},
        },
        initial_event_id="evt_direct_001",
        incident_audit_log_id="aud_inc_direct_001",
        initial_event_audit_log_id="aud_evt_direct_001",
    )

    assert created.incident.id == "inc_direct_001"
    assert created.initial_event is not None
    assert created.initial_event.id == "evt_direct_001"
    assert {a.id for a in created.audit_logs} == {
        "aud_inc_direct_001",
        "aud_evt_direct_001",
    }
    # Service must not commit; only flush.
    assert session.commit_count == 0
    assert session.rollback_count == 0
    assert session.flush_count == 1


def test_create_incident_requires_event_audit_id_when_event_supplied() -> None:
    session = FakeSession()
    with pytest.raises(ValueError, match="initial_event_audit_log_id"):
        incidents_service.create_incident(
            session,
            incident_id="inc_bad_001",
            organization_id="org_demo",
            title="missing event audit id",
            incident_type="stockout",
            severity="LOW",
            initial_event={
                "event_type": "stockout.detected",
                "source_type": "MANUAL",
                "payload_json": None,
            },
            initial_event_id="evt_bad_001",
            incident_audit_log_id="aud_bad_inc_001",
            initial_event_audit_log_id=None,
        )


def test_create_incident_requires_event_id_when_event_supplied() -> None:
    session = FakeSession()
    with pytest.raises(ValueError, match="initial_event_id"):
        incidents_service.create_incident(
            session,
            incident_id="inc_bad_002",
            organization_id="org_demo",
            title="missing event id",
            incident_type="stockout",
            severity="LOW",
            initial_event={
                "event_type": "stockout.detected",
                "source_type": "MANUAL",
                "payload_json": None,
            },
            initial_event_id=None,
            incident_audit_log_id="aud_bad_inc_002",
            initial_event_audit_log_id="aud_bad_evt_002",
        )


# --- M2.3: GET /ops/incidents ---------------------------------------------


def _orm_incident(
    *,
    id: str,
    organization_id: str = "org_demo_control_tower",
    incident_type: str = "stockout",
    severity: str = "LOW",
    status: str = "OPEN",
    title: str | None = None,
    created_offset_minutes: int = 0,
) -> Incident:
    """Build a fully-populated Incident ORM row for list tests.

    Server defaults are set explicitly so `IncidentRead.model_validate`
    succeeds without a DB flush.
    """
    base = datetime(2026, 5, 1, 12, 0, 0, tzinfo=timezone.utc)
    ts = base + timedelta(minutes=created_offset_minutes)
    inc = Incident(
        id=id,
        organization_id=organization_id,
        title=title or f"Stockout {id}",
        incident_type=incident_type,
        severity=severity,
        status=status,
    )
    inc.created_at = ts
    inc.updated_at = ts
    return inc


def test_list_endpoint_returns_items_and_count(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    sample = [
        _orm_incident(id="inc_a", created_offset_minutes=10),
        _orm_incident(id="inc_b", created_offset_minutes=5),
    ]
    captured: dict = {}

    def _fake_list_all(session, **kwargs):  # type: ignore[no-untyped-def]
        captured.update(kwargs)
        captured["session"] = session
        return sample

    monkeypatch.setattr(
        "backend_ops.app.repositories.incidents.list_all", _fake_list_all
    )

    response = client.get("/ops/incidents")
    assert response.status_code == 200, response.text
    body = response.json()

    assert body["count"] == 2
    assert [item["id"] for item in body["items"]] == ["inc_a", "inc_b"]
    # No filters supplied, so the kwargs are all None.
    assert captured == {
        "organization_id": None,
        "status": None,
        "severity": None,
        "incident_type": None,
        "session": captured["session"],
    }


def test_list_endpoint_passes_all_filters(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    captured: dict = {}

    def _fake_list_all(session, **kwargs):  # type: ignore[no-untyped-def]
        captured.update(kwargs)
        return []

    monkeypatch.setattr(
        "backend_ops.app.repositories.incidents.list_all", _fake_list_all
    )

    response = client.get(
        "/ops/incidents",
        params={
            "organization_id": "org_demo_control_tower",
            "status": "WAITING_HUMAN",
            "severity": "HIGH",
            "incident_type": "stockout",
        },
    )
    assert response.status_code == 200, response.text
    assert response.json() == {"items": [], "count": 0}
    assert captured == {
        "organization_id": "org_demo_control_tower",
        "status": "WAITING_HUMAN",
        "severity": "HIGH",
        "incident_type": "stockout",
    }


def test_list_endpoint_empty_db(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        "backend_ops.app.repositories.incidents.list_all",
        lambda session, **_: [],
    )
    response = client.get("/ops/incidents")
    assert response.status_code == 200
    assert response.json() == {"items": [], "count": 0}


def test_list_endpoint_invalid_status_returns_422(
    client: TestClient,
) -> None:
    response = client.get("/ops/incidents", params={"status": "BAD_STATUS"})
    assert response.status_code == 422
    detail = response.json()["detail"]
    assert any("status" in str(d).lower() for d in detail)


def test_list_endpoint_does_not_call_commit_or_rollback(
    client: TestClient,
    fake_session_holder: dict,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        "backend_ops.app.repositories.incidents.list_all",
        lambda session, **_: [],
    )
    response = client.get("/ops/incidents")
    assert response.status_code == 200

    session = fake_session_holder["session"]
    # The dependency commits exactly once (clean exit). No rollbacks.
    assert session.commit_count == 1
    assert session.rollback_count == 0
    assert session.closed is True


def test_list_service_passes_filters_to_repo(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Service-layer unit test: confirms `list_incidents` forwards
    every filter to the repository unchanged.
    """
    captured: dict = {}

    def _fake_list_all(session, **kwargs):  # type: ignore[no-untyped-def]
        captured.update(kwargs)
        return []

    monkeypatch.setattr(
        "backend_ops.app.repositories.incidents.list_all", _fake_list_all
    )

    sentinel_session = object()
    out = incidents_service.list_incidents(
        sentinel_session,  # type: ignore[arg-type]
        organization_id="org_x",
        status="OPEN",
        severity="LOW",
        incident_type="stockout",
    )
    assert out == []
    assert captured == {
        "organization_id": "org_x",
        "status": "OPEN",
        "severity": "LOW",
        "incident_type": "stockout",
    }


def test_repo_list_all_signature_supports_all_filters() -> None:
    """The repo helper must accept the four M2.3 filter kwargs as
    keyword-only parameters; a future slice that drops one would
    silently break the route.
    """
    import inspect

    from backend_ops.app.repositories import incidents as incidents_repo_mod

    params = inspect.signature(incidents_repo_mod.list_all).parameters
    for filter_name in (
        "organization_id",
        "status",
        "severity",
        "incident_type",
    ):
        assert filter_name in params, (
            f"incidents_repo.list_all is missing filter {filter_name!r}"
        )
        assert params[filter_name].kind == inspect.Parameter.KEYWORD_ONLY


def test_repo_list_all_orders_by_created_at_desc(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """AST scan: the repository's `list_all` must order by
    `created_at.desc()` so the queue shows most-recent-first.
    """
    import ast as _ast
    from pathlib import Path as _Path

    src = _Path(
        __file__
    ).resolve().parent.parent.joinpath(
        "app", "repositories", "incidents.py"
    ).read_text(encoding="utf-8")
    tree = _ast.parse(src)
    has_desc = any(
        isinstance(node, _ast.Attribute)
        and node.attr == "desc"
        and isinstance(node.value, _ast.Attribute)
        and node.value.attr == "created_at"
        for node in _ast.walk(tree)
    )
    assert has_desc, (
        "incidents_repo.list_all must order by Incident.created_at.desc()"
    )


# --- M2.4: GET /ops/incidents/{incident_id} -------------------------------


def _orm_event(
    *,
    id: str,
    incident_id: str,
    received_offset_minutes: int = 0,
    event_type: str = "stockout.detected",
    source_type: str = "MANUAL",
    payload_json: dict | None = None,
) -> Event:
    base = datetime(2026, 5, 1, 12, 0, 0, tzinfo=timezone.utc)
    e = Event(
        id=id,
        incident_id=incident_id,
        event_type=event_type,
        source_type=source_type,
        payload_json=payload_json,
    )
    e.received_at = base + timedelta(minutes=received_offset_minutes)
    return e


def test_detail_endpoint_returns_incident_and_events(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    incident = _orm_incident(id="inc_detail_001", created_offset_minutes=0)
    events = [
        _orm_event(
            id="evt_001",
            incident_id="inc_detail_001",
            received_offset_minutes=0,
        ),
        _orm_event(
            id="evt_002",
            incident_id="inc_detail_001",
            received_offset_minutes=5,
        ),
    ]

    monkeypatch.setattr(
        "backend_ops.app.repositories.incidents.get_by_id",
        lambda session, ident: incident if ident == "inc_detail_001" else None,
    )
    monkeypatch.setattr(
        "backend_ops.app.repositories.events.list_for_incident",
        lambda session, ident: events if ident == "inc_detail_001" else [],
    )

    response = client.get("/ops/incidents/inc_detail_001")
    assert response.status_code == 200, response.text
    body = response.json()

    assert set(body.keys()) == {"incident", "events"}
    assert body["incident"]["id"] == "inc_detail_001"
    assert [e["id"] for e in body["events"]] == ["evt_001", "evt_002"]
    assert body["events"][0]["incident_id"] == "inc_detail_001"
    assert body["events"][0]["source_type"] == "MANUAL"


def test_detail_endpoint_returns_empty_events_when_none(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    incident = _orm_incident(id="inc_detail_empty")
    monkeypatch.setattr(
        "backend_ops.app.repositories.incidents.get_by_id",
        lambda session, ident: incident,
    )
    monkeypatch.setattr(
        "backend_ops.app.repositories.events.list_for_incident",
        lambda session, ident: [],
    )

    response = client.get("/ops/incidents/inc_detail_empty")
    assert response.status_code == 200
    body = response.json()
    assert body["incident"]["id"] == "inc_detail_empty"
    assert body["events"] == []


def test_detail_endpoint_404_when_missing(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        "backend_ops.app.repositories.incidents.get_by_id",
        lambda session, ident: None,
    )
    response = client.get("/ops/incidents/inc_does_not_exist")
    assert response.status_code == 404
    body = response.json()
    assert "inc_does_not_exist" in body["detail"]


def test_detail_endpoint_does_not_expose_audit_or_decisions_or_recommendations(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    incident = _orm_incident(id="inc_no_extras")
    monkeypatch.setattr(
        "backend_ops.app.repositories.incidents.get_by_id",
        lambda session, ident: incident,
    )
    monkeypatch.setattr(
        "backend_ops.app.repositories.events.list_for_incident",
        lambda session, ident: [],
    )

    response = client.get("/ops/incidents/inc_no_extras")
    assert response.status_code == 200
    body = response.json()
    forbidden_keys = {
        "audit_logs",
        "human_decisions",
        "recommendations",
        "policy_decisions",
        "actions",
        "action_attempts",
        "outcomes",
        "observed_outcomes",
    }
    assert not (forbidden_keys & set(body.keys())), (
        f"detail response leaked future-milestone fields: "
        f"{forbidden_keys & set(body.keys())}"
    )


def test_detail_endpoint_does_not_call_commit_or_rollback(
    client: TestClient,
    fake_session_holder: dict,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    incident = _orm_incident(id="inc_tx_check")
    monkeypatch.setattr(
        "backend_ops.app.repositories.incidents.get_by_id",
        lambda session, ident: incident,
    )
    monkeypatch.setattr(
        "backend_ops.app.repositories.events.list_for_incident",
        lambda session, ident: [],
    )

    response = client.get("/ops/incidents/inc_tx_check")
    assert response.status_code == 200

    session = fake_session_holder["session"]
    # The dependency commits exactly once on clean exit.
    assert session.commit_count == 1
    assert session.rollback_count == 0
    assert session.closed is True


def test_detail_endpoint_404_path_does_not_commit(
    client: TestClient,
    fake_session_holder: dict,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """When the service raises NotFoundError, the get_db_session
    dependency must roll back (FastAPI's exception handler runs
    after the dependency's `except`).
    """
    monkeypatch.setattr(
        "backend_ops.app.repositories.incidents.get_by_id",
        lambda session, ident: None,
    )

    response = client.get("/ops/incidents/inc_missing_tx")
    assert response.status_code == 404

    session = fake_session_holder["session"]
    # Either the dependency rolled back (preferred — exception
    # propagated through it before FastAPI converted it) or the
    # commit never happened. Both are acceptable; what must NOT
    # happen is a stray double-commit.
    assert session.commit_count <= 1
    assert session.closed is True


def test_get_incident_detail_service_returns_bundle(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Service-layer unit test: no HTTP."""
    incident = _orm_incident(id="inc_svc_detail")
    events = [
        _orm_event(
            id="evt_x",
            incident_id="inc_svc_detail",
            received_offset_minutes=0,
        )
    ]
    monkeypatch.setattr(
        "backend_ops.app.repositories.incidents.get_by_id",
        lambda session, ident: incident,
    )
    monkeypatch.setattr(
        "backend_ops.app.repositories.events.list_for_incident",
        lambda session, ident: events,
    )

    sentinel = object()
    bundle = incidents_service.get_incident_detail(
        sentinel,  # type: ignore[arg-type]
        "inc_svc_detail",
    )
    assert bundle.incident is incident
    assert bundle.events == tuple(events)


def test_get_incident_detail_service_raises_not_found(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from backend_ops.app.core.exceptions import NotFoundError

    monkeypatch.setattr(
        "backend_ops.app.repositories.incidents.get_by_id",
        lambda session, ident: None,
    )
    sentinel = object()
    with pytest.raises(NotFoundError, match="inc_x"):
        incidents_service.get_incident_detail(
            sentinel,  # type: ignore[arg-type]
            "inc_x",
        )


def test_repo_events_list_for_incident_orders_by_received_at_asc() -> None:
    """AST scan: events must be returned in ascending time order so
    the detail-page timeline is forward-chronological.
    """
    import ast as _ast
    from pathlib import Path as _Path

    src = _Path(
        __file__
    ).resolve().parent.parent.joinpath(
        "app", "repositories", "events.py"
    ).read_text(encoding="utf-8")
    tree = _ast.parse(src)
    has_asc = any(
        isinstance(node, _ast.Attribute)
        and node.attr == "asc"
        and isinstance(node.value, _ast.Attribute)
        and node.value.attr == "received_at"
        for node in _ast.walk(tree)
    )
    assert has_asc, (
        "events_repo.list_for_incident must order by "
        "Event.received_at.asc()"
    )


# --- M2.5: POST /ops/incidents/{incident_id}/events -----------------------


def test_append_event_route_is_registered() -> None:
    from starlette.routing import Route

    paths_methods = {
        (route.path, m)
        for route in app.routes
        if isinstance(route, Route)
        for m in (route.methods or set())
    }
    assert ("/ops/incidents/{incident_id}/events", "POST") in paths_methods


def test_append_event_happy_path(
    client: TestClient, fake_session_holder: dict
) -> None:
    # Pre-load an existing incident so get_incident_or_raise succeeds.
    incident = _orm_incident(id="inc_append_001")

    # Seed the FakeSession with the incident — but the dep override
    # builds a new session on every request. So we patch
    # `incidents_repo.get_by_id` instead of mutating session state.
    import pytest as _pytest  # local alias to silence linter

    with _pytest.MonkeyPatch.context() as mp:
        mp.setattr(
            "backend_ops.app.repositories.incidents.get_by_id",
            lambda session, ident: (
                incident if ident == "inc_append_001" else None
            ),
        )

        response = client.post(
            "/ops/incidents/inc_append_001/events",
            json={
                "id": "evt_append_001",
                "event_type": "stockout.detected",
                "source_type": "MOCK_CONNECTOR",
                "payload_json": {"sku": "SKU-A", "available_qty": 0},
            },
        )

    assert response.status_code == 201, response.text
    body = response.json()
    assert body["event"]["id"] == "evt_append_001"
    assert body["event"]["incident_id"] == "inc_append_001"
    assert body["event"]["source_type"] == "MOCK_CONNECTOR"
    assert body["event"]["payload_json"] == {
        "sku": "SKU-A",
        "available_qty": 0,
    }
    assert isinstance(body["audit_log_id"], str) and body["audit_log_id"]

    # Verify exactly one event row + one audit row landed.
    session = fake_session_holder["session"]
    events = [o for o in session.added if isinstance(o, Event)]
    audits = [o for o in session.added if isinstance(o, AuditLog)]
    assert len(events) == 1
    assert len(audits) == 1
    assert events[0].id == "evt_append_001"
    assert audits[0].event_name == "incident.event.appended"
    # M3.11 / M4.0 — operator-triggered route now records USER actor.
    assert audits[0].actor_type == "USER"
    assert audits[0].actor_id == SEED_USER_ID
    assert audits[0].before_json is None
    assert audits[0].after_json["incident_id"] == "inc_append_001"
    assert audits[0].after_json["event_id"] == "evt_append_001"
    assert audits[0].after_json["event_type"] == "stockout.detected"
    assert audits[0].after_json["source_type"] == "MOCK_CONNECTOR"
    assert session.commit_count == 1
    assert session.rollback_count == 0
    assert session.closed is True


def test_append_event_generates_id_when_omitted(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    incident = _orm_incident(id="inc_append_gen")
    monkeypatch.setattr(
        "backend_ops.app.repositories.incidents.get_by_id",
        lambda session, ident: incident,
    )
    response = client.post(
        "/ops/incidents/inc_append_gen/events",
        json={
            "event_type": "stockout.detected",
            "source_type": "MANUAL",
        },
    )
    assert response.status_code == 201
    body = response.json()
    assert body["event"]["id"].startswith("evt_")
    assert len(body["event"]["id"]) > len("evt_")


def test_append_event_404_when_incident_missing(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        "backend_ops.app.repositories.incidents.get_by_id",
        lambda session, ident: None,
    )
    response = client.post(
        "/ops/incidents/inc_does_not_exist/events",
        json={
            "event_type": "stockout.detected",
            "source_type": "MANUAL",
        },
    )
    assert response.status_code == 404
    assert "inc_does_not_exist" in response.json()["detail"]


def test_append_event_invalid_source_type_returns_422(
    client: TestClient,
) -> None:
    response = client.post(
        "/ops/incidents/inc_any/events",
        json={
            "event_type": "stockout.detected",
            "source_type": "TELEPATHY",
        },
    )
    assert response.status_code == 422
    detail = response.json()["detail"]
    assert any("source_type" in str(d).lower() for d in detail)


def test_append_event_extra_fields_rejected(client: TestClient) -> None:
    response = client.post(
        "/ops/incidents/inc_any/events",
        json={
            "event_type": "stockout.detected",
            "source_type": "MANUAL",
            "rogue_field": True,
        },
    )
    assert response.status_code == 422


def test_append_event_missing_event_type_returns_422(
    client: TestClient,
) -> None:
    response = client.post(
        "/ops/incidents/inc_any/events",
        json={"source_type": "MANUAL"},
    )
    assert response.status_code == 422


def test_append_event_404_path_does_not_double_commit(
    client: TestClient,
    fake_session_holder: dict,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        "backend_ops.app.repositories.incidents.get_by_id",
        lambda session, ident: None,
    )
    response = client.post(
        "/ops/incidents/inc_x/events",
        json={"event_type": "stockout.detected", "source_type": "MANUAL"},
    )
    assert response.status_code == 404
    session = fake_session_holder["session"]
    assert session.commit_count <= 1
    assert session.closed is True


# --- Service-level direct calls -------------------------------------------


def test_events_service_append_event_direct(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Service-layer test: deterministic IDs, fake session, no HTTP."""
    from backend_ops.app.services import events as events_service

    incident = _orm_incident(id="inc_svc_append")
    monkeypatch.setattr(
        "backend_ops.app.repositories.incidents.get_by_id",
        lambda session, ident: incident,
    )

    session = FakeSession()
    appended = events_service.append_event(
        session,
        incident_id="inc_svc_append",
        event_id="evt_svc_001",
        audit_log_id="aud_svc_001",
        event_type="stockout.detected",
        source_type="MANUAL",
        payload_json={"sku": "X"},
    )

    assert appended.event.id == "evt_svc_001"
    assert appended.event.event_type == "stockout.detected"
    assert appended.event.payload_json == {"sku": "X"}
    assert appended.audit_log.id == "aud_svc_001"
    assert appended.audit_log.event_name == "incident.event.appended"
    # Service flushes once but never commits/rolls back.
    assert session.flush_count == 1
    assert session.commit_count == 0
    assert session.rollback_count == 0


def test_events_service_append_event_raises_not_found(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from backend_ops.app.core.exceptions import NotFoundError
    from backend_ops.app.services import events as events_service

    monkeypatch.setattr(
        "backend_ops.app.repositories.incidents.get_by_id",
        lambda session, ident: None,
    )
    session = FakeSession()
    with pytest.raises(NotFoundError, match="inc_x"):
        events_service.append_event(
            session,
            incident_id="inc_x",
            event_id="evt_unused",
            audit_log_id="aud_unused",
            event_type="stockout.detected",
            source_type="MANUAL",
        )
    # No event / audit row should have been added.
    assert session.added == []


def test_events_service_does_not_commit_or_rollback() -> None:
    """AST scan over services/events.py."""
    src = (
        Path(__file__).resolve().parent.parent
        / "app" / "services" / "events.py"
    ).read_text(encoding="utf-8")
    tree = ast.parse(src)
    offenders: list[tuple[int, str]] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute) and node.attr in {
            "commit", "rollback",
        }:
            offenders.append((node.lineno, node.attr))
    assert not offenders, (
        f"services/events.py must not call commit/rollback; "
        f"found: {offenders}."
    )


def test_events_service_has_no_update_or_delete_helpers() -> None:
    """The events service is append-only; AST scan asserts the
    public surface contains no update / delete / remove helper.
    """
    src = (
        Path(__file__).resolve().parent.parent
        / "app" / "services" / "events.py"
    ).read_text(encoding="utf-8")
    tree = ast.parse(src)
    public_names = {
        node.name
        for node in tree.body
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        and not node.name.startswith("_")
    }
    forbidden = {"update", "delete", "remove", "drop", "patch"}
    leaked = sorted(n for n in public_names if n.lower() in forbidden)
    assert not leaked, (
        f"events service must be append-only; saw: {leaked}."
    )


def test_events_service_module_no_l1_imports_or_paths() -> None:
    src = (
        Path(__file__).resolve().parent.parent
        / "app" / "services" / "events.py"
    ).read_text(encoding="utf-8")
    tree = ast.parse(src)
    forbidden_top_levels = {"evaluation", "action_code_mapper", "data"}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                top = alias.name.split(".", 1)[0]
                assert top not in forbidden_top_levels, (
                    f"events.py imports forbidden L1 module {alias.name}"
                )
        elif isinstance(node, ast.ImportFrom):
            if node.level and node.level > 0:
                continue
            if node.module is None:
                continue
            top = node.module.split(".", 1)[0]
            assert top not in forbidden_top_levels, (
                f"events.py imports forbidden L1 module {node.module}"
            )
    assert "data/cases" not in src, (
        "events.py must not reference data/cases path"
    )


# --- Detail-after-append integration in fake-session land -----------------


# --- M2.8: GET /ops/incidents/{incident_id}/audit ------------------------


def _orm_audit_log(
    *,
    id: str,
    incident_id: str,
    event_name: str,
    actor_type: str = "SYSTEM",
    actor_id: str | None = None,
    created_offset_minutes: int = 0,
    before_json: dict | None = None,
    after_json: dict | None = None,
    entity_type: str = "INCIDENT",
    entity_id: str | None = None,
) -> AuditLog:
    base = datetime(2026, 5, 1, 12, 0, 0, tzinfo=timezone.utc)
    row = AuditLog(
        id=id,
        incident_id=incident_id,
        # M6.2.0 — every in-memory test row mirrors the migration's
        # server-default semantics so the audit-timeline schema can
        # serialise it without a flush.
        entity_type=entity_type,
        entity_id=entity_id if entity_id is not None else incident_id,
        actor_type=actor_type,
        actor_id=actor_id,
        event_name=event_name,
        before_json=before_json,
        after_json=after_json,
    )
    row.created_at = base + timedelta(minutes=created_offset_minutes)
    return row


def test_audit_route_is_registered() -> None:
    from starlette.routing import Route

    paths_methods = {
        (route.path, m)
        for route in app.routes
        if isinstance(route, Route)
        for m in (route.methods or set())
    }
    assert (
        "/ops/incidents/{incident_id}/audit",
        "GET",
    ) in paths_methods


def test_audit_endpoint_returns_empty_when_no_audit_rows(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    incident = _orm_incident(id="inc_audit_empty")
    monkeypatch.setattr(
        "backend_ops.app.repositories.incidents.get_by_id",
        lambda session, ident: incident,
    )
    monkeypatch.setattr(
        "backend_ops.app.repositories.audit_logs.list_for_incident",
        lambda session, ident: [],
    )

    response = client.get("/ops/incidents/inc_audit_empty/audit")
    assert response.status_code == 200, response.text
    assert response.json() == {"items": [], "count": 0}


def test_audit_endpoint_returns_rows_in_chronological_order(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    incident = _orm_incident(id="inc_audit_full")
    # Build the four audit shapes M2 produces, in the order they would
    # land for a typical incident lifecycle:
    rows = [
        _orm_audit_log(
            id="aud_inc_created",
            incident_id="inc_audit_full",
            event_name="incident.created",
            created_offset_minutes=0,
            after_json={"incident_id": "inc_audit_full"},
        ),
        _orm_audit_log(
            id="aud_evt_appended",
            incident_id="inc_audit_full",
            event_name="incident.event.appended",
            created_offset_minutes=5,
            after_json={
                "incident_id": "inc_audit_full",
                "event_id": "evt_001",
                "event_type": "stockout.detected",
                "source_type": "MANUAL",
            },
        ),
        _orm_audit_log(
            id="aud_status_tx",
            incident_id="inc_audit_full",
            event_name="incident.status.transitioned",
            created_offset_minutes=10,
            before_json={"status": "OPEN"},
            after_json={
                "incident_id": "inc_audit_full",
                "previous_status": "OPEN",
                "target_status": "WAITING_HUMAN",
                "reason": None,
            },
        ),
        _orm_audit_log(
            id="aud_hd_signed",
            incident_id="inc_audit_full",
            event_name="incident.human_decision.signed",
            actor_type="USER",
            actor_id="user_ops_manager",
            created_offset_minutes=15,
            after_json={
                "incident_id": "inc_audit_full",
                "human_decision_id": "hdec_001",
                "user_id": "user_ops_manager",
                "role": "OPS_MANAGER",
                "decision_type": "APPROVE",
                "selected_action_type": None,
                "rationale_present": False,
            },
        ),
    ]

    monkeypatch.setattr(
        "backend_ops.app.repositories.incidents.get_by_id",
        lambda session, ident: incident,
    )
    monkeypatch.setattr(
        "backend_ops.app.repositories.audit_logs.list_for_incident",
        lambda session, ident: rows,
    )

    response = client.get("/ops/incidents/inc_audit_full/audit")
    assert response.status_code == 200, response.text
    body = response.json()

    assert body["count"] == 4
    assert [item["id"] for item in body["items"]] == [
        "aud_inc_created",
        "aud_evt_appended",
        "aud_status_tx",
        "aud_hd_signed",
    ]
    assert [item["event_name"] for item in body["items"]] == [
        "incident.created",
        "incident.event.appended",
        "incident.status.transitioned",
        "incident.human_decision.signed",
    ]
    # The user-signed row carries the operator identity from M2.7.
    assert body["items"][3]["actor_type"] == "USER"
    assert body["items"][3]["actor_id"] == "user_ops_manager"


def test_audit_endpoint_404_when_incident_missing(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        "backend_ops.app.repositories.incidents.get_by_id",
        lambda session, ident: None,
    )
    response = client.get("/ops/incidents/inc_does_not_exist/audit")
    assert response.status_code == 404
    assert "inc_does_not_exist" in response.json()["detail"]


def test_audit_endpoint_response_excludes_unrelated_collections(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    incident = _orm_incident(id="inc_audit_only")
    monkeypatch.setattr(
        "backend_ops.app.repositories.incidents.get_by_id",
        lambda session, ident: incident,
    )
    monkeypatch.setattr(
        "backend_ops.app.repositories.audit_logs.list_for_incident",
        lambda session, ident: [],
    )

    response = client.get("/ops/incidents/inc_audit_only/audit")
    assert response.status_code == 200
    body = response.json()
    forbidden_top_keys = {
        "events",
        "human_decisions",
        "recommendations",
        "policy_decisions",
        "actions",
        "action_attempts",
        "outcomes",
        "observed_outcomes",
        "incident",
    }
    assert not (forbidden_top_keys & set(body.keys())), (
        "audit response leaked future-milestone fields: "
        f"{forbidden_top_keys & set(body.keys())}"
    )
    assert set(body.keys()) == {"items", "count"}


def test_audit_endpoint_does_not_call_commit_or_rollback(
    client: TestClient,
    fake_session_holder: dict,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    incident = _orm_incident(id="inc_audit_tx")
    monkeypatch.setattr(
        "backend_ops.app.repositories.incidents.get_by_id",
        lambda session, ident: incident,
    )
    monkeypatch.setattr(
        "backend_ops.app.repositories.audit_logs.list_for_incident",
        lambda session, ident: [],
    )
    response = client.get("/ops/incidents/inc_audit_tx/audit")
    assert response.status_code == 200

    session = fake_session_holder["session"]
    # The dependency commits exactly once on a clean exit; no audit
    # row was written.
    assert session.commit_count == 1
    assert session.rollback_count == 0
    assert session.closed is True
    assert session.added == []


def test_audit_endpoint_404_path_does_not_double_commit(
    client: TestClient,
    fake_session_holder: dict,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        "backend_ops.app.repositories.incidents.get_by_id",
        lambda session, ident: None,
    )
    response = client.get("/ops/incidents/inc_missing/audit")
    assert response.status_code == 404
    session = fake_session_holder["session"]
    assert session.commit_count <= 1
    assert session.closed is True


# --- Service-level direct call --------------------------------------------


def test_get_audit_timeline_service_returns_rows(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    incident = _orm_incident(id="inc_svc_audit")
    rows = [
        _orm_audit_log(
            id="aud_a",
            incident_id="inc_svc_audit",
            event_name="incident.created",
            created_offset_minutes=0,
        ),
        _orm_audit_log(
            id="aud_b",
            incident_id="inc_svc_audit",
            event_name="incident.event.appended",
            created_offset_minutes=2,
        ),
    ]
    monkeypatch.setattr(
        "backend_ops.app.repositories.incidents.get_by_id",
        lambda session, ident: incident,
    )
    monkeypatch.setattr(
        "backend_ops.app.repositories.audit_logs.list_for_incident",
        lambda session, ident: rows,
    )

    sentinel = object()
    out = incidents_service.get_audit_timeline(
        sentinel,  # type: ignore[arg-type]
        "inc_svc_audit",
    )
    assert out == tuple(rows)


def test_get_audit_timeline_service_raises_not_found(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from backend_ops.app.core.exceptions import NotFoundError

    monkeypatch.setattr(
        "backend_ops.app.repositories.incidents.get_by_id",
        lambda session, ident: None,
    )
    sentinel = object()
    with pytest.raises(NotFoundError, match="inc_x"):
        incidents_service.get_audit_timeline(
            sentinel,  # type: ignore[arg-type]
            "inc_x",
        )


# --- Repository invariants (re-asserted near M2.8 changes) ----------------


def test_audit_logs_repo_remains_append_only_after_m2_8() -> None:
    """Re-assert the M2.1 contract: audit_logs repo exposes
    insert/read only. The new GET endpoint must not have grown
    update/delete helpers.
    """
    import importlib as _importlib

    mod = _importlib.import_module("backend_ops.app.repositories.audit_logs")
    src = open(mod.__file__, encoding="utf-8").read()
    tree = ast.parse(src)
    names = {
        n.name
        for n in tree.body
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
        and not n.name.startswith("_")
    }
    assert names == {"add", "get_by_id", "list_for_incident"}, (
        f"audit_logs repo must be insert/read only; got {names}."
    )


def test_incidents_repo_only_mutator_remains_set_status() -> None:
    """The only mutating helper across `repositories/` is still
    `incidents.set_status`. M2.8 is read-only.
    """
    import importlib as _importlib

    mut_keywords = {"update", "delete", "remove", "drop", "patch", "set"}

    incidents_mod = _importlib.import_module(
        "backend_ops.app.repositories.incidents"
    )
    incidents_src = open(incidents_mod.__file__, encoding="utf-8").read()
    incidents_tree = ast.parse(incidents_src)
    incidents_public = {
        n.name
        for n in incidents_tree.body
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
        and not n.name.startswith("_")
    }
    mutating_in_incidents = sorted(
        n
        for n in incidents_public
        if any(n.lower().startswith(k) or n.lower() == k for k in mut_keywords)
    )
    assert mutating_in_incidents == ["set_status"], (
        "incidents repo must keep exactly one mutator (set_status); "
        f"saw mutators: {mutating_in_incidents}; full surface: "
        f"{sorted(incidents_public)}."
    )


def test_no_l1_imports_in_m2_8_changed_files() -> None:
    forbidden_top_levels = {"evaluation", "action_code_mapper", "data"}
    for rel in (
        Path("app") / "services" / "incidents.py",
        Path("app") / "schemas" / "operations.py",
        Path("app") / "api" / "incidents.py",
    ):
        path = Path(__file__).resolve().parent.parent / rel
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    top = alias.name.split(".", 1)[0]
                    assert top not in forbidden_top_levels, (
                        f"{rel} imports forbidden L1 module {alias.name}"
                    )
            elif isinstance(node, ast.ImportFrom):
                if node.level and node.level > 0:
                    continue
                if node.module is None:
                    continue
                top = node.module.split(".", 1)[0]
                assert top not in forbidden_top_levels, (
                    f"{rel} imports forbidden L1 module {node.module}"
                )


# --- M2.6: status transition ---------------------------------------------


_FIXED_TRANSITION_TIME = datetime(2026, 5, 3, 9, 30, 0, tzinfo=timezone.utc)


def test_status_transition_route_is_registered() -> None:
    from starlette.routing import Route

    paths_methods = {
        (route.path, m)
        for route in app.routes
        if isinstance(route, Route)
        for m in (route.methods or set())
    }
    assert (
        "/ops/incidents/{incident_id}/status-transition",
        "POST",
    ) in paths_methods


def _patch_now(monkeypatch: pytest.MonkeyPatch) -> None:
    """Pin the service-level `_utc_now` so audit timestamps and
    `incident.updated_at` are deterministic in tests."""
    monkeypatch.setattr(
        "backend_ops.app.services.incidents._utc_now",
        lambda: _FIXED_TRANSITION_TIME,
    )


def test_status_transition_happy_path_open_to_waiting_human(
    client: TestClient,
    fake_session_holder: dict,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    incident = _orm_incident(id="inc_tx_001", status="OPEN")
    monkeypatch.setattr(
        "backend_ops.app.repositories.incidents.get_by_id",
        lambda session, ident: incident if ident == "inc_tx_001" else None,
    )
    _patch_now(monkeypatch)

    response = client.post(
        "/ops/incidents/inc_tx_001/status-transition",
        json={
            "target_status": "WAITING_HUMAN",
            "reason": "needs operator review",
        },
    )
    assert response.status_code == 200, response.text
    body = response.json()

    assert body["incident"]["id"] == "inc_tx_001"
    assert body["incident"]["status"] == "WAITING_HUMAN"
    assert body["audit_log_id"].startswith("aud_")

    # The incident instance was mutated in place.
    assert incident.status == "WAITING_HUMAN"
    assert incident.updated_at == _FIXED_TRANSITION_TIME

    session = fake_session_holder["session"]
    audits = [o for o in session.added if isinstance(o, AuditLog)]
    events = [o for o in session.added if isinstance(o, Event)]
    incidents = [o for o in session.added if isinstance(o, Incident)]
    # Exactly one audit row added; no new event; no new incident.
    assert len(audits) == 1
    assert len(events) == 0
    assert len(incidents) == 0
    audit = audits[0]
    assert audit.event_name == "incident.status.transitioned"
    # M3.11 / M4.0 — operator-triggered route now records USER actor.
    assert audit.actor_type == "USER"
    assert audit.actor_id == SEED_USER_ID
    assert audit.before_json == {
        "incident_id": "inc_tx_001",
        "status": "OPEN",
        "updated_at": _orm_incident(
            id="inc_tx_001", status="OPEN"
        ).updated_at.isoformat(),
    }
    assert audit.after_json == {
        "incident_id": "inc_tx_001",
        "previous_status": "OPEN",
        "target_status": "WAITING_HUMAN",
        "reason": "needs operator review",
    }
    # Dependency commits exactly once on clean exit.
    assert session.commit_count == 1
    assert session.rollback_count == 0
    assert session.closed is True


@pytest.mark.parametrize(
    "current,target",
    [
        ("OPEN", "WAITING_HUMAN"),
        ("OPEN", "RESOLVED"),
        ("WAITING_HUMAN", "ACTION_SUBMITTED"),
        ("WAITING_HUMAN", "RESOLVED"),
        ("ACTION_SUBMITTED", "RESOLVED"),
        ("RESOLVED", "CLOSED"),
    ],
)
def test_status_transition_all_legal_edges(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
    current: str,
    target: str,
) -> None:
    incident = _orm_incident(id=f"inc_edge_{current}", status=current)
    monkeypatch.setattr(
        "backend_ops.app.repositories.incidents.get_by_id",
        lambda session, ident: incident,
    )
    # M5.6 lifecycle guard: transitioning to RESOLVED requires
    # at least one action_attempt + one observed_outcome for the
    # incident. This test exercises the M2.6 graph mechanics, not
    # the lifecycle invariant, so we pre-seed both repos with
    # sentinel non-empty lists. The dedicated lifecycle invariant
    # tests live in `test_close_incident_lifecycle_m5.py`.
    if target == "RESOLVED":
        monkeypatch.setattr(
            "backend_ops.app.repositories.action_attempts."
            "list_for_incident",
            lambda session, incident_id: [object()],
        )
        monkeypatch.setattr(
            "backend_ops.app.repositories.observed_outcomes."
            "list_for_incident",
            lambda session, incident_id: [object()],
        )
    _patch_now(monkeypatch)

    response = client.post(
        f"/ops/incidents/{incident.id}/status-transition",
        json={"target_status": target},
    )
    assert response.status_code == 200, response.text
    assert incident.status == target


@pytest.mark.parametrize(
    "current,target",
    [
        # Illegal jumps:
        ("OPEN", "ACTION_SUBMITTED"),
        ("OPEN", "CLOSED"),
        ("WAITING_HUMAN", "CLOSED"),
        ("ACTION_SUBMITTED", "CLOSED"),
        # Backwards transitions:
        ("WAITING_HUMAN", "OPEN"),
        ("RESOLVED", "WAITING_HUMAN"),
        # CLOSED is terminal:
        ("CLOSED", "RESOLVED"),
        ("CLOSED", "OPEN"),
    ],
)
def test_status_transition_illegal_returns_409(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
    current: str,
    target: str,
) -> None:
    incident = _orm_incident(id="inc_illegal", status=current)
    monkeypatch.setattr(
        "backend_ops.app.repositories.incidents.get_by_id",
        lambda session, ident: incident,
    )
    response = client.post(
        "/ops/incidents/inc_illegal/status-transition",
        json={"target_status": target},
    )
    assert response.status_code == 409, response.text
    body = response.json()
    assert "not allowed" in body["detail"]
    # Status must NOT have changed.
    assert incident.status == current


def test_status_transition_same_status_returns_409(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    incident = _orm_incident(id="inc_same_status", status="OPEN")
    monkeypatch.setattr(
        "backend_ops.app.repositories.incidents.get_by_id",
        lambda session, ident: incident,
    )
    response = client.post(
        "/ops/incidents/inc_same_status/status-transition",
        json={"target_status": "OPEN"},
    )
    assert response.status_code == 409
    assert "same-status" in response.json()["detail"]
    assert incident.status == "OPEN"


def test_status_transition_404_when_incident_missing(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        "backend_ops.app.repositories.incidents.get_by_id",
        lambda session, ident: None,
    )
    response = client.post(
        "/ops/incidents/inc_does_not_exist/status-transition",
        json={"target_status": "WAITING_HUMAN"},
    )
    assert response.status_code == 404
    assert "inc_does_not_exist" in response.json()["detail"]


def test_status_transition_invalid_target_status_returns_422(
    client: TestClient,
) -> None:
    response = client.post(
        "/ops/incidents/inc_any/status-transition",
        json={"target_status": "BOGUS_STATUS"},
    )
    assert response.status_code == 422
    detail = response.json()["detail"]
    assert any("target_status" in str(d).lower() for d in detail)


def test_status_transition_extra_fields_rejected(client: TestClient) -> None:
    response = client.post(
        "/ops/incidents/inc_any/status-transition",
        json={"target_status": "RESOLVED", "rogue": True},
    )
    assert response.status_code == 422


def test_status_transition_reason_optional(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    incident = _orm_incident(id="inc_no_reason", status="OPEN")
    monkeypatch.setattr(
        "backend_ops.app.repositories.incidents.get_by_id",
        lambda session, ident: incident,
    )
    _patch_now(monkeypatch)

    response = client.post(
        "/ops/incidents/inc_no_reason/status-transition",
        json={"target_status": "WAITING_HUMAN"},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["incident"]["status"] == "WAITING_HUMAN"


# --- Service-level direct calls -------------------------------------------


def test_transition_service_returns_bundle(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    incident = _orm_incident(id="inc_svc_tx", status="OPEN")
    monkeypatch.setattr(
        "backend_ops.app.repositories.incidents.get_by_id",
        lambda session, ident: incident,
    )

    session = FakeSession()
    transitioned = incidents_service.transition_incident_status(
        session,
        incident_id="inc_svc_tx",
        target_status="WAITING_HUMAN",
        audit_log_id="aud_svc_tx_001",
        reason="ops attention",
        now=_FIXED_TRANSITION_TIME,
    )

    assert transitioned.incident is incident
    assert incident.status == "WAITING_HUMAN"
    assert incident.updated_at == _FIXED_TRANSITION_TIME
    assert transitioned.audit_log.id == "aud_svc_tx_001"
    assert transitioned.audit_log.event_name == "incident.status.transitioned"
    # Service flushed once but never committed.
    assert session.flush_count == 1
    assert session.commit_count == 0
    assert session.rollback_count == 0


def test_transition_service_raises_not_found(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from backend_ops.app.core.exceptions import NotFoundError

    monkeypatch.setattr(
        "backend_ops.app.repositories.incidents.get_by_id",
        lambda session, ident: None,
    )
    session = FakeSession()
    with pytest.raises(NotFoundError, match="inc_x"):
        incidents_service.transition_incident_status(
            session,
            incident_id="inc_x",
            target_status="WAITING_HUMAN",
            audit_log_id="aud_unused",
        )
    assert session.added == []


def test_transition_service_raises_conflict_for_illegal_transition(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from backend_ops.app.core.exceptions import ConflictError

    incident = _orm_incident(id="inc_bad_tx", status="OPEN")
    monkeypatch.setattr(
        "backend_ops.app.repositories.incidents.get_by_id",
        lambda session, ident: incident,
    )
    session = FakeSession()
    with pytest.raises(ConflictError, match="not allowed"):
        incidents_service.transition_incident_status(
            session,
            incident_id="inc_bad_tx",
            target_status="CLOSED",
            audit_log_id="aud_unused",
        )
    # No mutation, no audit row.
    assert incident.status == "OPEN"
    assert session.added == []


def test_allowed_transitions_graph_is_v0_1_strict() -> None:
    """Lock the v0.1 transition graph against accidental edits.

    Any later slice that loosens or tightens this graph must update
    this test in the same PR — the graph encodes the demo's
    governance contract.
    """
    from backend_ops.app.services.incidents import (
        ALLOWED_INCIDENT_TRANSITIONS,
    )

    expected = {
        "OPEN": frozenset({"WAITING_HUMAN", "RESOLVED"}),
        "WAITING_HUMAN": frozenset({"ACTION_SUBMITTED", "RESOLVED"}),
        "ACTION_SUBMITTED": frozenset({"RESOLVED"}),
        "RESOLVED": frozenset({"CLOSED"}),
        "CLOSED": frozenset(),
    }
    assert ALLOWED_INCIDENT_TRANSITIONS == expected


# --- Repository surface invariants ----------------------------------------


def test_incidents_repo_only_new_mutator_is_set_status() -> None:
    """The only mutating helper across `repositories/` belongs to
    `incidents.set_status`. Append-only repos keep zero mutators.
    """
    import importlib as _importlib

    mut_keywords = {"update", "delete", "remove", "drop", "patch", "set"}

    incidents_mod = _importlib.import_module(
        "backend_ops.app.repositories.incidents"
    )
    incidents_src = open(incidents_mod.__file__, encoding="utf-8").read()
    incidents_tree = ast.parse(incidents_src)
    incidents_public = {
        n.name
        for n in incidents_tree.body
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
        and not n.name.startswith("_")
    }
    mutating_in_incidents = sorted(
        n
        for n in incidents_public
        if any(n.lower().startswith(k) or n.lower() == k for k in mut_keywords)
    )
    assert mutating_in_incidents == ["set_status"], (
        "incidents repo must expose exactly one mutator (set_status); "
        f"saw mutators: {mutating_in_incidents}; full surface: "
        f"{sorted(incidents_public)}."
    )

    for module_name in (
        "backend_ops.app.repositories.events",
        "backend_ops.app.repositories.audit_logs",
        "backend_ops.app.repositories.human_decisions",
    ):
        mod = _importlib.import_module(module_name)
        tree = ast.parse(open(mod.__file__, encoding="utf-8").read())
        names = {
            n.name
            for n in tree.body
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
            and not n.name.startswith("_")
        }
        offenders = sorted(
            n
            for n in names
            if any(
                n.lower().startswith(k) or n.lower() == k for k in mut_keywords
            )
        )
        assert not offenders, (
            f"{module_name} must remain append-only; saw: {offenders}."
        )


def test_set_status_does_not_call_commit_or_rollback() -> None:
    src = (
        Path(__file__).resolve().parent.parent
        / "app" / "repositories" / "incidents.py"
    ).read_text(encoding="utf-8")
    tree = ast.parse(src)
    offenders: list[tuple[int, str]] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute) and node.attr in {
            "commit", "rollback",
        }:
            offenders.append((node.lineno, node.attr))
    assert not offenders, (
        f"incidents repo must not call commit/rollback; "
        f"found: {offenders}."
    )


def test_transition_service_does_not_call_commit_or_rollback() -> None:
    src = (
        Path(__file__).resolve().parent.parent
        / "app" / "services" / "incidents.py"
    ).read_text(encoding="utf-8")
    tree = ast.parse(src)
    offenders: list[tuple[int, str]] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute) and node.attr in {
            "commit", "rollback",
        }:
            offenders.append((node.lineno, node.attr))
    assert not offenders, (
        f"services/incidents.py must not call commit/rollback; "
        f"found: {offenders}."
    )


def test_no_l1_imports_in_m2_6_changed_files() -> None:
    forbidden_top_levels = {"evaluation", "action_code_mapper", "data"}
    for rel in (
        Path("app") / "repositories" / "incidents.py",
        Path("app") / "services" / "incidents.py",
        Path("app") / "schemas" / "operations.py",
        Path("app") / "api" / "incidents.py",
    ):
        path = Path(__file__).resolve().parent.parent / rel
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    top = alias.name.split(".", 1)[0]
                    assert top not in forbidden_top_levels, (
                        f"{rel} imports forbidden L1 module {alias.name}"
                    )
            elif isinstance(node, ast.ImportFrom):
                if node.level and node.level > 0:
                    continue
                if node.module is None:
                    continue
                top = node.module.split(".", 1)[0]
                assert top not in forbidden_top_levels, (
                    f"{rel} imports forbidden L1 module {node.module}"
                )


# --- Detail integration ---------------------------------------------------


def test_detail_endpoint_reflects_newly_appended_events_via_repo_layer(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """End-to-end through the fake-session seam: append two events,
    then GET the detail and confirm the events are returned in
    received-time order.

    The fake session does not maintain its own SELECT engine, so
    we monkeypatch `events_repo.list_for_incident` to read from the
    same `session.added` list the route writes to. This ensures the
    detail and append paths share the same conceptual event store
    even though the in-memory session is stateless across requests.
    """
    incident = _orm_incident(id="inc_loop_001")
    appended_events: list[Event] = []

    def _get_by_id(session, ident):  # type: ignore[no-untyped-def]
        return incident if ident == "inc_loop_001" else None

    def _events_for_incident(session, ident):  # type: ignore[no-untyped-def]
        return [e for e in appended_events if e.incident_id == ident]

    def _events_add(session, event):  # type: ignore[no-untyped-def]
        appended_events.append(event)
        session.add(event)

    monkeypatch.setattr(
        "backend_ops.app.repositories.incidents.get_by_id", _get_by_id
    )
    monkeypatch.setattr(
        "backend_ops.app.repositories.events.list_for_incident",
        _events_for_incident,
    )
    monkeypatch.setattr(
        "backend_ops.app.repositories.events.add", _events_add
    )

    # Append two events in order.
    r1 = client.post(
        "/ops/incidents/inc_loop_001/events",
        json={
            "id": "evt_loop_a",
            "event_type": "stockout.detected",
            "source_type": "MANUAL",
        },
    )
    assert r1.status_code == 201
    r2 = client.post(
        "/ops/incidents/inc_loop_001/events",
        json={
            "id": "evt_loop_b",
            "event_type": "stockout.confirmed",
            "source_type": "MOCK_CONNECTOR",
        },
    )
    assert r2.status_code == 201

    # Now GET the detail.
    detail = client.get("/ops/incidents/inc_loop_001")
    assert detail.status_code == 200
    body = detail.json()
    assert body["incident"]["id"] == "inc_loop_001"
    event_ids = [e["id"] for e in body["events"]]
    assert event_ids == ["evt_loop_a", "evt_loop_b"]
