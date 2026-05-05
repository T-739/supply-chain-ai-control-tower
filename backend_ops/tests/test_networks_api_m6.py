"""M6.2 — `POST/GET /ops/networks` API tests.

Mirrors the existing M5.4.2 / M5.5.2 API-test pattern: hand-rolled
in-memory `FakeSession` injected via FastAPI dependency override,
plus monkeypatched repositories for users / networks so the route
exercises the real M6.2 service against deterministic seeds without
needing Postgres.
"""

from __future__ import annotations

from datetime import datetime, timezone
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi.testclient import TestClient
from starlette.routing import Route

from backend_ops.app.api.dependencies import DEMO_USER_HEADER_NAME
from backend_ops.app.db.dependencies import get_db_session
from backend_ops.app.main import app
from backend_ops.app.models.network import SupplyNetwork
from backend_ops.app.models.operations import AuditLog


SEED_USER_EMAIL = "ops_manager@example.com"
SEED_USER_ID = "user_ops_manager"
SEED_ORG_ID = "org_demo"
T0 = datetime(2026, 5, 4, 12, 0, 0, tzinfo=timezone.utc)


# --- Fake session ----------------------------------------------------------


class FakeSession:
    """In-memory `Session` substitute for the network routes.

    The network service / repository drives `add()`, `flush()`,
    `commit()`, `rollback()`, `close()`, `get(...)`,
    `execute(...)`. We monkeypatch the repo functions in tests so
    the FakeSession only needs to hold the staged objects and
    surface them by id when asked.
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
        for obj in self.added:
            if isinstance(obj, SupplyNetwork) and obj.created_at is None:
                obj.created_at = T0
                obj.updated_at = T0
            elif isinstance(obj, AuditLog) and obj.created_at is None:
                obj.created_at = T0

    def commit(self) -> None:
        self.commit_count += 1

    def rollback(self) -> None:
        self.rollback_count += 1

    def close(self) -> None:
        self.closed = True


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
    user_id: str = SEED_USER_ID,
    email: str = SEED_USER_EMAIL,
    organization_id: str = SEED_ORG_ID,
    role_name: str = "OPS_MANAGER",
    is_active: bool = True,
) -> SimpleNamespace:
    role = SimpleNamespace(name=role_name)
    return SimpleNamespace(
        id=user_id,
        email=email,
        organization_id=organization_id,
        role_id="role_ops_manager",
        role=role,
        is_active=is_active,
    )


def _orm_network(
    *,
    id: str = "net_existing",
    organization_id: str = SEED_ORG_ID,
    name: str = "Existing Network",
    description: str | None = None,
    is_active: bool = True,
) -> SupplyNetwork:
    network = SupplyNetwork(
        id=id,
        organization_id=organization_id,
        name=name,
        description=description,
        is_active=is_active,
    )
    network.created_at = T0
    network.updated_at = T0
    return network


# --- Repo monkeypatch helpers ---------------------------------------------


def _patch_user(
    monkeypatch: pytest.MonkeyPatch, user: SimpleNamespace | None
) -> None:
    monkeypatch.setattr(
        "backend_ops.app.repositories.users.get_by_email",
        lambda session, email: user
        if user is not None and email == user.email
        else None,
    )


def _patch_no_duplicate(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "backend_ops.app.repositories.networks.get_supply_network_by_org_and_name",
        lambda session, organization_id, name: None,
    )


def _patch_existing_duplicate(
    monkeypatch: pytest.MonkeyPatch, existing: SupplyNetwork
) -> None:
    monkeypatch.setattr(
        "backend_ops.app.repositories.networks.get_supply_network_by_org_and_name",
        lambda session, organization_id, name: (
            existing
            if (organization_id, name)
            == (existing.organization_id, existing.name)
            else None
        ),
    )


def _patch_add_network(monkeypatch: pytest.MonkeyPatch) -> None:
    """The real repo simply calls session.add — keep that semantics
    so the test can inspect the in-memory `FakeSession.added`."""
    def _impl(session, network):
        session.add(network)
        return network

    monkeypatch.setattr(
        "backend_ops.app.repositories.networks.add_supply_network", _impl
    )
    # The audit-log repo also delegates to session.add; mirror it.
    monkeypatch.setattr(
        "backend_ops.app.repositories.audit_logs.add",
        lambda session, row: (session.add(row) or row),
    )


def _patch_get_by_id(
    monkeypatch: pytest.MonkeyPatch, network: SupplyNetwork | None
) -> None:
    monkeypatch.setattr(
        "backend_ops.app.repositories.networks.get_supply_network_by_id",
        lambda session, network_id: (
            network
            if network is not None and network.id == network_id
            else None
        ),
    )


def _patch_list(
    monkeypatch: pytest.MonkeyPatch, rows: list[SupplyNetwork]
) -> None:
    def _impl(session, *, organization_id=None, include_inactive=True):
        out = list(rows)
        if organization_id is not None:
            out = [n for n in out if n.organization_id == organization_id]
        if not include_inactive:
            out = [n for n in out if n.is_active]
        return out

    monkeypatch.setattr(
        "backend_ops.app.repositories.networks.list_supply_networks", _impl
    )


# ---------------------------------------------------------------------------
# A. Route surface — exact 14-route pin
# ---------------------------------------------------------------------------


_M6_2_ROUTE_SURFACE: set[tuple[str, str]] = {
    ("/ops/health", "GET"),
    ("/ops/incidents", "POST"),
    ("/ops/incidents", "GET"),
    ("/ops/incidents/{incident_id}", "GET"),
    ("/ops/incidents/{incident_id}/events", "POST"),
    ("/ops/incidents/{incident_id}/status-transition", "POST"),
    ("/ops/incidents/{incident_id}/human-decision", "POST"),
    ("/ops/incidents/{incident_id}/audit", "GET"),
    ("/ops/incidents/{incident_id}/run-recommendation", "POST"),
    ("/ops/incidents/{incident_id}/execute-action", "POST"),
    ("/ops/incidents/{incident_id}/record-outcome", "POST"),
    ("/ops/networks", "POST"),
    ("/ops/networks", "GET"),
    ("/ops/networks/{network_id}", "GET"),
    # M6.4 — top-level supply-network read-only child resource list
    # routes (warehouses / inventory / suppliers / carriers /
    # customer-zones).
    ("/ops/networks/{network_id}/warehouses", "GET"),
    ("/ops/networks/{network_id}/inventory", "GET"),
    ("/ops/networks/{network_id}/suppliers", "GET"),
    ("/ops/networks/{network_id}/carriers", "GET"),
    ("/ops/networks/{network_id}/customer-zones", "GET"),
    # M6.7 — operator-triggered stockout-incident generation
    # route. Wraps the M6.6 route-free service.
    ("/ops/networks/{network_id}/stockout-incidents", "POST"),
        # M6.9 — read-only stockout candidate list route.
        ("/ops/networks/{network_id}/stockout-candidates", "GET"),
        ("/ops/incidents/{incident_id}/export-bundle", "POST"),
}


def _observed_business_routes() -> set[tuple[str, str]]:
    business_methods = {"GET", "POST", "PUT", "PATCH", "DELETE"}
    framework_paths = {
        "/docs", "/redoc", "/openapi.json", "/docs/oauth2-redirect",
    }
    observed: set[tuple[str, str]] = set()
    for route in app.routes:
        if not isinstance(route, Route):
            continue
        if route.path in framework_paths:
            continue
        for method in route.methods or set():
            if method in business_methods:
                observed.add((route.path, method))
    return observed


def test_ops_route_surface_has_exactly_14_entries_after_m6_2() -> None:
    """Historical M6.2 pin — extended in M6.4 to the 19-route shape.

    The original assertion was "after M6.2 the surface is 14 routes";
    M6.4 added the five read-only child routes
    (`/ops/networks/{network_id}/warehouses` etc.) bringing the
    canonical surface to 19. The pin name is preserved for grep
    continuity but the expected size now reflects the M6.4 surface.
    """
    observed = _observed_business_routes()
    assert observed == _M6_2_ROUTE_SURFACE, (
        "/ops route surface drifted. Expected (M6.4):\n  "
        + "\n  ".join(f"{m} {p}" for p, m in sorted(_M6_2_ROUTE_SURFACE))
        + "\nObserved:\n  "
        + "\n  ".join(f"{m} {p}" for p, m in sorted(observed))
    )
    assert len(observed) == 22


def test_m6_2_introduces_exactly_three_network_routes() -> None:
    """M6.2 introduced exactly three top-level network routes; M6.4
    added five GET child-list routes; M6.7 added one POST
    stockout-incident generation route. This assertion locks the
    full union of the supply-network surface so a future slice that
    adds a stray network route fails here with one diagnostic.
    """
    observed = _observed_business_routes()
    network_routes = {
        (path, method) for (path, method) in observed
        if path.startswith("/ops/networks")
    }
    assert network_routes == {
        # M6.2 — top-level supply-network CRUD foundation.
        ("/ops/networks", "POST"),
        ("/ops/networks", "GET"),
        ("/ops/networks/{network_id}", "GET"),
        # M6.4 — read-only child-resource list routes.
        ("/ops/networks/{network_id}/warehouses", "GET"),
        ("/ops/networks/{network_id}/inventory", "GET"),
        ("/ops/networks/{network_id}/suppliers", "GET"),
        ("/ops/networks/{network_id}/carriers", "GET"),
        ("/ops/networks/{network_id}/customer-zones", "GET"),
        # M6.7 — operator-triggered stockout-incident generation
        # route. Wraps the M6.6 route-free service.
        ("/ops/networks/{network_id}/stockout-incidents", "POST"),
        # M6.9 — read-only stockout candidate list route.
        ("/ops/networks/{network_id}/stockout-candidates", "GET"),
    }


@pytest.mark.parametrize("forbidden_method", ["PUT", "PATCH", "DELETE"])
def test_no_put_patch_delete_under_ops_after_m6_2(
    forbidden_method: str,
) -> None:
    illegal: list[tuple[str, str]] = []
    for route in app.routes:
        if not isinstance(route, Route):
            continue
        if not route.path.startswith("/ops"):
            continue
        for method in route.methods or set():
            if method == forbidden_method:
                illegal.append((route.path, method))
    assert not illegal, (
        f"backend_ops must not register {forbidden_method} under /ops; "
        f"saw: {illegal}"
    )


# ---------------------------------------------------------------------------
# B. Create network — happy path + audit row shape
# ---------------------------------------------------------------------------


def test_create_network_succeeds_with_valid_demo_user(
    client: TestClient,
    fake_session_holder: dict,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    user = _make_user()
    _patch_user(monkeypatch, user)
    _patch_no_duplicate(monkeypatch)
    _patch_add_network(monkeypatch)

    response = client.post(
        "/ops/networks",
        headers={DEMO_USER_HEADER_NAME: SEED_USER_EMAIL},
        json={"name": "Demo Net", "description": "Demo only"},
    )
    assert response.status_code == 201, response.text
    body = response.json()

    assert "network" in body
    assert "audit_log_id" in body
    assert body["network"]["organization_id"] == SEED_ORG_ID
    assert body["network"]["name"] == "Demo Net"
    assert body["network"]["description"] == "Demo only"
    assert body["network"]["is_active"] is True
    assert body["network"]["id"].startswith("net_"), (
        f"id should start with `net_`; got {body['network']['id']!r}"
    )

    session = fake_session_holder["session"]
    networks = [o for o in session.added if isinstance(o, SupplyNetwork)]
    audits = [o for o in session.added if isinstance(o, AuditLog)]
    assert len(networks) == 1
    assert len(audits) == 1

    network = networks[0]
    audit = audits[0]
    # The audit row is the M6.2.0 generalized non-incident scope.
    assert audit.event_name == "network.created"
    assert audit.incident_id is None
    assert audit.entity_type == "SUPPLY_NETWORK"
    assert audit.entity_id == network.id
    assert audit.actor_type == "USER"
    assert audit.actor_id == user.id
    assert audit.after_json == {
        "network_id": network.id,
        "organization_id": SEED_ORG_ID,
        "name": "Demo Net",
        "description": "Demo only",
        "is_active": True,
    }
    # `audit_log_id` in the response is the audit row's id.
    assert body["audit_log_id"] == audit.id


def test_create_network_default_is_active_is_true(
    client: TestClient,
    fake_session_holder: dict,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    user = _make_user()
    _patch_user(monkeypatch, user)
    _patch_no_duplicate(monkeypatch)
    _patch_add_network(monkeypatch)

    response = client.post(
        "/ops/networks",
        headers={DEMO_USER_HEADER_NAME: SEED_USER_EMAIL},
        json={"name": "Default Active"},
    )
    assert response.status_code == 201, response.text
    assert response.json()["network"]["is_active"] is True


def test_create_network_preserves_explicit_is_active_false(
    client: TestClient,
    fake_session_holder: dict,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    user = _make_user()
    _patch_user(monkeypatch, user)
    _patch_no_duplicate(monkeypatch)
    _patch_add_network(monkeypatch)

    response = client.post(
        "/ops/networks",
        headers={DEMO_USER_HEADER_NAME: SEED_USER_EMAIL},
        json={"name": "Inactive Net", "is_active": False},
    )
    assert response.status_code == 201, response.text
    assert response.json()["network"]["is_active"] is False


# ---------------------------------------------------------------------------
# B (cont). Demo identity rejection
# ---------------------------------------------------------------------------


def test_create_network_requires_demo_user_header(
    client: TestClient,
) -> None:
    response = client.post(
        "/ops/networks", json={"name": "Whatever"}
    )
    assert response.status_code == 401, response.text
    assert DEMO_USER_HEADER_NAME in response.json()["detail"]


def test_create_network_unknown_demo_user_returns_401(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    _patch_user(monkeypatch, None)
    response = client.post(
        "/ops/networks",
        headers={DEMO_USER_HEADER_NAME: "ghost@example.com"},
        json={"name": "Whatever"},
    )
    assert response.status_code == 401, response.text


def test_create_network_inactive_demo_user_returns_401(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    _patch_user(monkeypatch, _make_user(is_active=False))
    response = client.post(
        "/ops/networks",
        headers={DEMO_USER_HEADER_NAME: SEED_USER_EMAIL},
        json={"name": "Whatever"},
    )
    assert response.status_code == 401, response.text


# ---------------------------------------------------------------------------
# C. Validation
# ---------------------------------------------------------------------------


def test_create_network_rejects_blank_name(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    _patch_user(monkeypatch, _make_user())
    response = client.post(
        "/ops/networks",
        headers={DEMO_USER_HEADER_NAME: SEED_USER_EMAIL},
        json={"name": ""},
    )
    assert response.status_code == 422, response.text


def test_create_network_rejects_too_long_name(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    _patch_user(monkeypatch, _make_user())
    response = client.post(
        "/ops/networks",
        headers={DEMO_USER_HEADER_NAME: SEED_USER_EMAIL},
        json={"name": "x" * 256},
    )
    assert response.status_code == 422, response.text


def test_create_network_rejects_too_long_description(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    _patch_user(monkeypatch, _make_user())
    response = client.post(
        "/ops/networks",
        headers={DEMO_USER_HEADER_NAME: SEED_USER_EMAIL},
        json={"name": "Net", "description": "x" * 501},
    )
    assert response.status_code == 422, response.text


@pytest.mark.parametrize(
    "stray_field,stray_value",
    [
        ("id", "net_client_supplied"),
        ("organization_id", "org_other"),
        ("created_at", "2026-05-04T12:00:00Z"),
        ("updated_at", "2026-05-04T12:00:00Z"),
        ("suppliers", []),
        ("warehouses", []),
        ("carriers", []),
        ("customer_zones", []),
        ("inventory", []),
        ("cost_policies", []),
        ("sla_policies", []),
        ("oracle_truth_id", "ot_x"),
        ("case_id", "case_x"),
        ("evaluation_id", "ev_x"),
        ("llm_response", {"text": "hi"}),
        ("chain_of_thought", "leak"),
    ],
)
def test_create_network_rejects_stray_fields(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
    stray_field: str,
    stray_value: Any,
) -> None:
    _patch_user(monkeypatch, _make_user())
    response = client.post(
        "/ops/networks",
        headers={DEMO_USER_HEADER_NAME: SEED_USER_EMAIL},
        json={"name": "Demo", stray_field: stray_value},
    )
    assert response.status_code == 422, response.text


# ---------------------------------------------------------------------------
# D. Duplicate detection
# ---------------------------------------------------------------------------


def test_duplicate_org_and_name_returns_409(
    client: TestClient,
    fake_session_holder: dict,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    user = _make_user()
    _patch_user(monkeypatch, user)
    existing = _orm_network(
        id="net_existing", organization_id=SEED_ORG_ID, name="Demo Net"
    )
    _patch_existing_duplicate(monkeypatch, existing)
    _patch_add_network(monkeypatch)

    response = client.post(
        "/ops/networks",
        headers={DEMO_USER_HEADER_NAME: SEED_USER_EMAIL},
        json={"name": "Demo Net"},
    )
    assert response.status_code == 409, response.text
    assert response.json()["detail"] == "NETWORK_NAME_ALREADY_EXISTS"

    # Nothing was added — service raised before insert.
    session = fake_session_holder["session"]
    networks = [o for o in session.added if isinstance(o, SupplyNetwork)]
    audits = [o for o in session.added if isinstance(o, AuditLog)]
    assert networks == []
    assert audits == []


def test_duplicate_check_is_scoped_per_organization(
    client: TestClient,
    fake_session_holder: dict,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    user = _make_user()
    _patch_user(monkeypatch, user)
    # An existing row in a *different* organization with the same name
    # must not collide — `(organization_id, name)` is the UQ tuple.
    other_org_existing = _orm_network(
        id="net_other_org",
        organization_id="org_other",
        name="Demo Net",
    )
    _patch_existing_duplicate(monkeypatch, other_org_existing)
    _patch_add_network(monkeypatch)

    response = client.post(
        "/ops/networks",
        headers={DEMO_USER_HEADER_NAME: SEED_USER_EMAIL},
        json={"name": "Demo Net"},
    )
    assert response.status_code == 201, response.text


# ---------------------------------------------------------------------------
# E. Reads (no demo identity required)
# ---------------------------------------------------------------------------


def test_list_networks_returns_rows_without_demo_identity(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    rows = [
        _orm_network(id="net_a", name="A"),
        _orm_network(id="net_b", name="B"),
    ]
    _patch_list(monkeypatch, rows)

    response = client.get("/ops/networks")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["count"] == 2
    assert {item["id"] for item in body["items"]} == {"net_a", "net_b"}


def test_list_networks_filters_by_organization_id(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    rows = [
        _orm_network(id="net_a", organization_id="org_demo", name="A"),
        _orm_network(id="net_b", organization_id="org_other", name="B"),
    ]
    _patch_list(monkeypatch, rows)
    response = client.get("/ops/networks?organization_id=org_demo")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["count"] == 1
    assert body["items"][0]["id"] == "net_a"


def test_list_networks_excludes_inactive_when_flag_false(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    rows = [
        _orm_network(id="net_a", name="A", is_active=True),
        _orm_network(id="net_b", name="B", is_active=False),
    ]
    _patch_list(monkeypatch, rows)
    response = client.get("/ops/networks?include_inactive=false")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["count"] == 1
    assert body["items"][0]["id"] == "net_a"


def test_list_response_does_not_expose_child_resources(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    _patch_list(monkeypatch, [_orm_network(id="net_a", name="A")])
    response = client.get("/ops/networks")
    body = response.json()
    forbidden = {
        "suppliers", "warehouses", "carriers", "customer_zones",
        "inventory", "cost_policies", "sla_policies",
        "oracle_truth_id", "case_id", "evaluation_id",
        "llm_response", "chain_of_thought",
    }
    for item in body["items"]:
        assert set(item.keys()) & forbidden == set()


def test_get_network_returns_one(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    network = _orm_network(id="net_a", name="A")
    _patch_get_by_id(monkeypatch, network)
    response = client.get("/ops/networks/net_a")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["network"]["id"] == "net_a"
    forbidden = {
        "suppliers", "warehouses", "carriers", "customer_zones",
        "inventory", "cost_policies", "sla_policies",
    }
    assert set(body["network"].keys()) & forbidden == set()


def test_get_network_unknown_id_returns_404(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    _patch_get_by_id(monkeypatch, None)
    response = client.get("/ops/networks/net_missing")
    assert response.status_code == 404, response.text


# ---------------------------------------------------------------------------
# F. Boundaries
# ---------------------------------------------------------------------------


def test_create_does_not_write_incidents_or_events_or_children(
    client: TestClient,
    fake_session_holder: dict,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Importing the network model registry must not introduce any
    extra row type into the create flow."""
    from backend_ops.app.models.action_outcomes import (
        ActionAttempt, ObservedOutcome,
    )
    from backend_ops.app.models.network import (
        Carrier, CostPolicy, CustomerZone, Inventory, SlaPolicy,
        Supplier, Warehouse,
    )
    from backend_ops.app.models.operations import (
        Event, HumanDecision, Incident,
    )

    user = _make_user()
    _patch_user(monkeypatch, user)
    _patch_no_duplicate(monkeypatch)
    _patch_add_network(monkeypatch)

    response = client.post(
        "/ops/networks",
        headers={DEMO_USER_HEADER_NAME: SEED_USER_EMAIL},
        json={"name": "Boundary Net"},
    )
    assert response.status_code == 201, response.text

    session = fake_session_holder["session"]
    forbidden_types = (
        Incident,
        Event,
        HumanDecision,
        ActionAttempt,
        ObservedOutcome,
        Supplier,
        Warehouse,
        Carrier,
        CustomerZone,
        Inventory,
        CostPolicy,
        SlaPolicy,
    )
    leaks = [o for o in session.added if isinstance(o, forbidden_types)]
    assert leaks == [], (
        f"create-network must not write any other row type; saw {leaks!r}"
    )


def test_create_response_contains_no_l1_or_llm_fields(
    client: TestClient,
    fake_session_holder: dict,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    user = _make_user()
    _patch_user(monkeypatch, user)
    _patch_no_duplicate(monkeypatch)
    _patch_add_network(monkeypatch)

    response = client.post(
        "/ops/networks",
        headers={DEMO_USER_HEADER_NAME: SEED_USER_EMAIL},
        json={"name": "Truth Boundary Net"},
    )
    body_text = response.text
    for forbidden in (
        "oracle_truth_id",
        "case_id",
        "evaluation_id",
        "llm_response",
        "chain_of_thought",
        "prompt",
    ):
        assert forbidden not in body_text, (
            f"forbidden token {forbidden!r} surfaced in create response"
        )


# ---------------------------------------------------------------------------
# G. Transaction boundary — service / repository / route do not commit
# ---------------------------------------------------------------------------


def test_networks_service_repo_router_do_not_call_commit_or_rollback() -> None:
    """The FastAPI request-time DB dependency owns transaction
    boundaries. Any commit / rollback in the network service or
    repository would silently bypass that contract.
    """
    from pathlib import Path

    base = Path(__file__).resolve().parent.parent / "app"
    files = (
        base / "services" / "networks.py",
        base / "repositories" / "networks.py",
        base / "api" / "networks.py",
    )
    for path in files:
        source = path.read_text(encoding="utf-8")
        code = "\n".join(
            line for line in source.splitlines()
            if not line.lstrip().startswith("#")
        )
        assert "session.commit(" not in code, (
            f"{path.name} must not call session.commit(); the FastAPI "
            "dependency owns transaction boundaries."
        )
        assert "session.rollback(" not in code, (
            f"{path.name} must not call session.rollback(); the "
            "FastAPI dependency owns transaction boundaries."
        )


def test_create_does_not_call_session_commit_or_rollback(
    client: TestClient,
    fake_session_holder: dict,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """End-to-end: a happy-path create must commit exactly once
    (via the FastAPI dependency) and never roll back.
    """
    user = _make_user()
    _patch_user(monkeypatch, user)
    _patch_no_duplicate(monkeypatch)
    _patch_add_network(monkeypatch)

    response = client.post(
        "/ops/networks",
        headers={DEMO_USER_HEADER_NAME: SEED_USER_EMAIL},
        json={"name": "Commit Boundary Net"},
    )
    assert response.status_code == 201, response.text
    session = fake_session_holder["session"]
    assert session.commit_count == 1
    assert session.rollback_count == 0
    assert session.closed is True
