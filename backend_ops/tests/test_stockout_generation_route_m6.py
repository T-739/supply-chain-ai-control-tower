"""M6.7 — `POST /ops/networks/{network_id}/stockout-incidents` tests.

Mirrors the existing M5/M6.2 API-test pattern: hand-rolled
in-memory `FakeSession` injected via FastAPI dependency override,
plus monkeypatched repos so the route exercises the real M6.6
service against deterministic seeds without a live Postgres.

Coverage areas (mirroring the M6.7 prompt):

A. Route surface
B. Auth
C. Successful generation
D. Candidate / network errors
E. Validation
F. No extra writes
G. Existing workflows
"""

from __future__ import annotations

from datetime import datetime, timezone
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.sql import Select
from starlette.routing import Route

from backend_ops.app.api.dependencies import DEMO_USER_HEADER_NAME
from backend_ops.app.db.dependencies import get_db_session
from backend_ops.app.main import app
from backend_ops.app.models.action_outcomes import (
    ActionAttempt,
    ObservedOutcome,
)
from backend_ops.app.models.network import (
    Carrier,
    CostPolicy,
    CustomerZone,
    Inventory,
    SlaPolicy,
    Supplier,
    SupplyNetwork,
    Warehouse,
)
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
from backend_ops.app.services.stockout_generation import (
    GENERATED_EVENT_SOURCE_TYPE,
    GENERATED_FROM_STOCKOUT_CANDIDATE_AUDIT_NAME,
    GENERATION_DETECTOR_VERSION,
    REASON_STOCKOUT_CANDIDATE_ALREADY_HAS_ACTIVE_INCIDENT,
    REASON_STOCKOUT_CANDIDATE_NOT_FOUND,
    STOCKOUT_CANDIDATE_DETECTED_EVENT_TYPE,
)


ROUTE_PATH_TEMPLATE = "/ops/networks/{network_id}/stockout-incidents"
SEED_USER_EMAIL = "ops_manager@example.com"
SEED_USER_ID = "user_ops_manager"
ORG_ID = "org_demo_control_tower"
NETWORK_ID = "net_demo_stockout"
LOW_STOCK_CANDIDATE_ID = (
    "stockout_candidate_net_demo_stockout_wh_demo_east_SKU_DEMO_LOW"
)
T0 = datetime(2026, 5, 4, 12, 0, 0, tzinfo=timezone.utc)


# ---------------------------------------------------------------------------
# Fake session — supports add / get / flush / commit / rollback / close
# plus `execute(Select)` for the duplicate-guard scan.
# ---------------------------------------------------------------------------


class _FakeResult:
    def __init__(self, rows: list[Any]) -> None:
        self._rows = rows

    def scalars(self) -> "_FakeScalars":
        return _FakeScalars(self._rows)


class _FakeScalars:
    def __init__(self, rows: list[Any]) -> None:
        self._rows = rows

    def all(self) -> list[Any]:
        return list(self._rows)

    def first(self) -> Any | None:
        return self._rows[0] if self._rows else None


class FakeSession:
    _MODELS_BY_TABLE = {
        "incidents": Incident,
        "events": Event,
        "audit_logs": AuditLog,
        "human_decisions": HumanDecision,
        "recommendations": Recommendation,
        "policy_decisions": PolicyDecision,
        "action_attempts": ActionAttempt,
        "observed_outcomes": ObservedOutcome,
        "supply_networks": SupplyNetwork,
        "suppliers": Supplier,
        "warehouses": Warehouse,
        "carriers": Carrier,
        "customer_zones": CustomerZone,
        "inventory": Inventory,
        "cost_policies": CostPolicy,
        "sla_policies": SlaPolicy,
    }

    def __init__(self) -> None:
        self.added: list[Any] = []
        self._rows_by_pk: dict[tuple[type, str], Any] = {}
        self.flush_count = 0
        self.commit_count = 0
        self.rollback_count = 0
        self.closed = False

    def seed(self, *rows: Any) -> None:
        for row in rows:
            self._rows_by_pk[(type(row), row.id)] = row

    def add(self, obj: Any) -> None:
        self.added.append(obj)
        if hasattr(obj, "id") and obj.id:
            self._rows_by_pk[(type(obj), obj.id)] = obj

    def get(self, model: type, ident: str) -> Any | None:
        return self._rows_by_pk.get((model, ident))

    def flush(self) -> None:
        self.flush_count += 1
        for obj in self.added:
            if isinstance(obj, Incident):
                if obj.created_at is None:
                    obj.created_at = T0
                if obj.updated_at is None:
                    obj.updated_at = T0
            elif isinstance(obj, Event) and obj.received_at is None:
                obj.received_at = T0
            elif isinstance(obj, AuditLog) and obj.created_at is None:
                obj.created_at = T0

    def commit(self) -> None:
        self.commit_count += 1

    def rollback(self) -> None:
        self.rollback_count += 1

    def close(self) -> None:
        self.closed = True

    def execute(self, stmt: Any) -> _FakeResult:
        assert isinstance(stmt, Select)
        entities = list(stmt.get_final_froms())
        assert len(entities) == 1
        table = entities[0]
        model = self._MODELS_BY_TABLE[table.name]
        rows = [
            row
            for (cls, _pk), row in self._rows_by_pk.items()
            if cls is model and self._matches_where(row, stmt)
        ]
        rows = self._apply_order_by(rows, stmt)
        if stmt._limit_clause is not None:
            rows = rows[: int(stmt._limit_clause.value)]
        return _FakeResult(rows)

    @staticmethod
    def _matches_where(row: Any, stmt: Any) -> bool:
        from sqlalchemy.sql.elements import (
            BinaryExpression,
            BooleanClauseList,
        )
        from sqlalchemy.sql.operators import eq, in_op

        where = stmt.whereclause
        if where is None:
            return True
        clauses = (
            list(where.clauses)
            if isinstance(where, BooleanClauseList)
            else [where]
        )
        for clause in clauses:
            if not isinstance(clause, BinaryExpression):
                raise AssertionError(f"unsupported predicate {clause!r}")
            attr = clause.left.key
            if clause.operator is eq:
                if getattr(row, attr) != clause.right.value:
                    return False
            elif clause.operator is in_op:
                right = clause.right
                if hasattr(right, "clauses"):
                    values = tuple(elem.value for elem in right.clauses)
                else:
                    values = tuple(right.value)
                if getattr(row, attr) not in values:
                    return False
            else:
                raise AssertionError(
                    f"unsupported operator {clause.operator!r}"
                )
        return True

    @staticmethod
    def _apply_order_by(rows: list[Any], stmt: Any) -> list[Any]:
        if not stmt._order_by_clauses:
            return rows
        ordered = list(rows)
        for clause in reversed(stmt._order_by_clauses):
            column = clause.element
            descending = clause.modifier is not None and "desc" in str(
                clause.modifier
            )
            ordered.sort(
                key=lambda r, col=column: getattr(r, col.key),
                reverse=descending,
            )
        return ordered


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


# ---------------------------------------------------------------------------
# Row factories — match the M6.3 deterministic fixture values
# ---------------------------------------------------------------------------


def _make_user(
    *,
    user_id: str = SEED_USER_ID,
    email: str = SEED_USER_EMAIL,
    organization_id: str = ORG_ID,
    is_active: bool = True,
) -> SimpleNamespace:
    return SimpleNamespace(
        id=user_id,
        organization_id=organization_id,
        role_id="role_ops_manager",
        email=email,
        display_name="Ops Manager",
        is_active=is_active,
        role=SimpleNamespace(
            id="role_ops_manager", name="OPS_MANAGER", description=None
        ),
    )


def _make_network(*, network_id: str = NETWORK_ID) -> SupplyNetwork:
    n = SupplyNetwork(
        id=network_id,
        organization_id=ORG_ID,
        name="Demo Stockout Network",
        description="seeded for M6.7 tests",
        is_active=True,
    )
    n.created_at = T0
    n.updated_at = T0
    return n


def _make_inventory_low() -> Inventory:
    row = Inventory(
        id="inv_demo_east_low",
        network_id=NETWORK_ID,
        warehouse_id="wh_demo_east",
        sku="SKU_DEMO_LOW",
        quantity_on_hand=5.0,
        reorder_point=20.0,
        safety_stock=10.0,
    )
    row.created_at = T0
    row.updated_at = T0
    return row


def _make_inventory_healthy() -> Inventory:
    row = Inventory(
        id="inv_demo_west_healthy",
        network_id=NETWORK_ID,
        warehouse_id="wh_demo_west",
        sku="SKU_DEMO_HEALTHY",
        quantity_on_hand=200.0,
        reorder_point=50.0,
        safety_stock=25.0,
    )
    row.created_at = T0
    row.updated_at = T0
    return row


def _seed_low_inventory_session(session: FakeSession) -> None:
    session.seed(
        _make_network(),
        _make_inventory_low(),
        _make_inventory_healthy(),
    )


# ---------------------------------------------------------------------------
# Repo / dependency monkeypatch helpers
# ---------------------------------------------------------------------------


def _patch_user(
    monkeypatch: pytest.MonkeyPatch, user: SimpleNamespace | None
) -> None:
    monkeypatch.setattr(
        "backend_ops.app.repositories.users.get_by_email",
        lambda session, email: (
            user if user is not None and email == user.email else None
        ),
    )


# ---------------------------------------------------------------------------
# A. Route surface
# ---------------------------------------------------------------------------


_M6_7_ROUTE_SURFACE: set[tuple[str, str]] = {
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
    ("/ops/networks/{network_id}/warehouses", "GET"),
    ("/ops/networks/{network_id}/inventory", "GET"),
    ("/ops/networks/{network_id}/suppliers", "GET"),
    ("/ops/networks/{network_id}/carriers", "GET"),
    ("/ops/networks/{network_id}/customer-zones", "GET"),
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


def test_ops_route_surface_has_exactly_20_entries_after_m6_7() -> None:
    observed = _observed_business_routes()
    assert observed == _M6_7_ROUTE_SURFACE, (
        "/ops route surface drifted. Expected (M6.7):\n  "
        + "\n  ".join(f"{m} {p}" for p, m in sorted(_M6_7_ROUTE_SURFACE))
        + "\nObserved:\n  "
        + "\n  ".join(f"{m} {p}" for p, m in sorted(observed))
    )
    assert len(observed) == 22


def test_m6_7_introduces_exactly_one_new_route() -> None:
    """The M6.7 route exists exactly once and is POST-only."""
    matches: list[tuple[str, str]] = []
    for route in app.routes:
        if not isinstance(route, Route):
            continue
        if route.path != "/ops/networks/{network_id}/stockout-incidents":
            continue
        for method in route.methods or set():
            if method in {"GET", "POST", "PUT", "PATCH", "DELETE"}:
                matches.append((route.path, method))
    assert matches == [
        ("/ops/networks/{network_id}/stockout-incidents", "POST")
    ], matches


def test_only_m6_9_stockout_candidates_get_route_exists() -> None:
    """M6.7 ships only the generation POST. M6.9 added exactly one
    read-only `GET /ops/networks/{id}/stockout-candidates` companion;
    no other `/stockout-candidates`, `/from-candidate`, or
    `/generate` fragment is allowed anywhere on `/ops`.
    """
    matches: list[tuple[str, str]] = []
    for route in app.routes:
        if not isinstance(route, Route):
            continue
        if route.path != "/ops/networks/{network_id}/stockout-candidates":
            continue
        for method in route.methods or set():
            if method in {"GET", "POST", "PUT", "PATCH", "DELETE"}:
                matches.append((route.path, method))
    assert matches == [
        ("/ops/networks/{network_id}/stockout-candidates", "GET")
    ], matches

    paths = {
        route.path for route in app.routes if isinstance(route, Route)
    }
    # Other stockout-candidate-shaped fragments remain entirely absent.
    forbidden = (
        "/from-candidate",
        "/generate",
    )
    for fragment in forbidden:
        for path in paths:
            assert fragment not in path, (
                f"M6.7 / M6.9 must not expose {fragment!r}; saw {path!r}"
            )


@pytest.mark.parametrize("forbidden_method", ["PUT", "PATCH", "DELETE"])
def test_no_put_patch_delete_under_ops_after_m6_7(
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
    assert not illegal, illegal


# ---------------------------------------------------------------------------
# B. Auth
# ---------------------------------------------------------------------------


def test_missing_demo_user_header_returns_401(client: TestClient) -> None:
    response = client.post(
        ROUTE_PATH_TEMPLATE.format(network_id=NETWORK_ID),
        json={"candidate_id": LOW_STOCK_CANDIDATE_ID},
    )
    assert response.status_code == 401, response.text
    assert DEMO_USER_HEADER_NAME in response.json()["detail"]


def test_unknown_demo_user_returns_401(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    _patch_user(monkeypatch, None)
    response = client.post(
        ROUTE_PATH_TEMPLATE.format(network_id=NETWORK_ID),
        headers={DEMO_USER_HEADER_NAME: "ghost@example.com"},
        json={"candidate_id": LOW_STOCK_CANDIDATE_ID},
    )
    assert response.status_code == 401, response.text


def test_inactive_demo_user_returns_401(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    _patch_user(monkeypatch, _make_user(is_active=False))
    response = client.post(
        ROUTE_PATH_TEMPLATE.format(network_id=NETWORK_ID),
        headers={DEMO_USER_HEADER_NAME: SEED_USER_EMAIL},
        json={"candidate_id": LOW_STOCK_CANDIDATE_ID},
    )
    assert response.status_code == 401, response.text


# ---------------------------------------------------------------------------
# C. Successful generation
# ---------------------------------------------------------------------------


def test_successful_generation_returns_201_with_full_shape(
    client: TestClient,
    fake_session_holder: dict,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session: FakeSession = fake_session_holder["session"] or FakeSession()
    # The fixture builds a fresh FakeSession on dependency override —
    # we need to seed *that* one. The dependency override fires when
    # the route is called, so we patch the override to seed the
    # session it produces.
    user = _make_user()
    _patch_user(monkeypatch, user)

    # Re-bind the dependency to a session we can pre-seed.
    seeded_session = FakeSession()
    _seed_low_inventory_session(seeded_session)

    def _override():
        try:
            yield seeded_session
            seeded_session.commit()
        except Exception:
            seeded_session.rollback()
            raise
        finally:
            seeded_session.close()

    app.dependency_overrides[get_db_session] = _override
    try:
        response = client.post(
            ROUTE_PATH_TEMPLATE.format(network_id=NETWORK_ID),
            headers={DEMO_USER_HEADER_NAME: SEED_USER_EMAIL},
            json={"candidate_id": LOW_STOCK_CANDIDATE_ID},
        )
    finally:
        app.dependency_overrides[get_db_session] = (
            fake_session_holder.get("__rebind__")  # type: ignore[arg-type]
            or _override
        )

    assert response.status_code == 201, response.text
    body = response.json()

    # Closed response shape.
    assert body["network_id"] == NETWORK_ID
    assert body["candidate_id"] == LOW_STOCK_CANDIDATE_ID
    assert (
        body["audit_event_name"]
        == "incident.generated_from_stockout_candidate"
    )
    assert body["incident"]["id"].startswith("inc_")
    assert body["event_id"].startswith("evt_")
    assert body["audit_log_id"].startswith("aud_")
    assert body["incident"]["incident_type"] == "stockout"
    assert body["incident"]["status"] == "OPEN"
    assert body["incident"]["severity"] == "HIGH"
    assert body["incident"]["organization_id"] == ORG_ID
    assert body["incident"]["network_id"] == NETWORK_ID
    assert "SKU_DEMO_LOW" in body["incident"]["title"]
    assert "wh_demo_east" in body["incident"]["title"]

    incidents = [o for o in seeded_session.added if isinstance(o, Incident)]
    events = [o for o in seeded_session.added if isinstance(o, Event)]
    audits = [o for o in seeded_session.added if isinstance(o, AuditLog)]
    assert len(incidents) == 1
    assert len(events) == 1
    assert len(audits) == 1

    # Event payload mirror.
    payload = events[0].payload_json
    assert events[0].event_type == STOCKOUT_CANDIDATE_DETECTED_EVENT_TYPE
    assert events[0].source_type == GENERATED_EVENT_SOURCE_TYPE
    assert payload["candidate_id"] == LOW_STOCK_CANDIDATE_ID
    assert payload["network_id"] == NETWORK_ID
    assert payload["warehouse_id"] == "wh_demo_east"
    assert payload["sku"] == "SKU_DEMO_LOW"
    assert payload["quantity_on_hand"] == 5.0
    assert payload["reorder_point"] == 20.0
    assert payload["safety_stock"] == 10.0
    assert payload["shortage_units"] == 15.0
    assert payload["severity_hint"] == "HIGH"
    assert payload["reason_code"] == "INVENTORY_BELOW_REORDER_POINT"
    assert payload["detector_version"] == GENERATION_DETECTOR_VERSION
    forbidden_keys = {
        "oracle_truth_id",
        "case_id",
        "evaluation_id",
        "llm_response",
        "chain_of_thought",
        "prompt",
    }
    assert set(payload.keys()).isdisjoint(forbidden_keys)

    # Incident-scoped audit row (M6.2.0 generalised tuple).
    audit = audits[0]
    assert (
        audit.event_name
        == GENERATED_FROM_STOCKOUT_CANDIDATE_AUDIT_NAME
    )
    assert audit.incident_id == incidents[0].id
    assert audit.entity_type == "INCIDENT"
    assert audit.entity_id == incidents[0].id
    assert audit.actor_type == "USER"
    assert audit.actor_id == user.id
    assert audit.before_json is None
    assert audit.after_json["incident_id"] == incidents[0].id
    assert audit.after_json["network_id"] == NETWORK_ID
    assert audit.after_json["candidate_id"] == LOW_STOCK_CANDIDATE_ID
    assert audit.after_json["event_id"] == events[0].id
    assert audit.after_json["incident_type"] == "stockout"
    assert audit.after_json["status"] == "OPEN"
    assert audit.after_json["severity"] == "HIGH"


# ---------------------------------------------------------------------------
# D. Candidate / network errors
# ---------------------------------------------------------------------------


def _seed_route_session(monkeypatch: pytest.MonkeyPatch) -> FakeSession:
    """Helper: rebind the dependency to a session we can pre-seed
    and return that session for the test to inspect."""
    seeded = FakeSession()
    _seed_low_inventory_session(seeded)

    def _override():
        try:
            yield seeded
            seeded.commit()
        except Exception:
            seeded.rollback()
            raise
        finally:
            seeded.close()

    app.dependency_overrides[get_db_session] = _override
    return seeded


@pytest.fixture()
def seeded_client(monkeypatch: pytest.MonkeyPatch) -> tuple[TestClient, FakeSession]:
    seeded = _seed_route_session(monkeypatch)
    _patch_user(monkeypatch, _make_user())
    client = TestClient(app, raise_server_exceptions=False)
    try:
        yield client, seeded
    finally:
        app.dependency_overrides.pop(get_db_session, None)


def test_unknown_network_returns_404(
    seeded_client: tuple[TestClient, FakeSession],
) -> None:
    client, _ = seeded_client
    response = client.post(
        ROUTE_PATH_TEMPLATE.format(network_id="net_missing"),
        headers={DEMO_USER_HEADER_NAME: SEED_USER_EMAIL},
        json={"candidate_id": LOW_STOCK_CANDIDATE_ID},
    )
    assert response.status_code == 404, response.text


def test_unknown_candidate_returns_409_with_closed_reason(
    seeded_client: tuple[TestClient, FakeSession],
) -> None:
    client, session = seeded_client
    response = client.post(
        ROUTE_PATH_TEMPLATE.format(network_id=NETWORK_ID),
        headers={DEMO_USER_HEADER_NAME: SEED_USER_EMAIL},
        json={"candidate_id": "stockout_candidate_does_not_exist"},
    )
    assert response.status_code == 409, response.text
    assert (
        response.json()["detail"] == REASON_STOCKOUT_CANDIDATE_NOT_FOUND
    )
    assert all(
        not isinstance(o, (Incident, Event, AuditLog))
        for o in session.added
    )


def test_healthy_sku_candidate_id_returns_409(
    seeded_client: tuple[TestClient, FakeSession],
) -> None:
    """`SKU_DEMO_HEALTHY` is not a candidate; asking for its
    candidate_id must surface the closed reason code."""
    client, _ = seeded_client
    healthy_id = (
        "stockout_candidate_net_demo_stockout_wh_demo_west_SKU_DEMO_HEALTHY"
    )
    response = client.post(
        ROUTE_PATH_TEMPLATE.format(network_id=NETWORK_ID),
        headers={DEMO_USER_HEADER_NAME: SEED_USER_EMAIL},
        json={"candidate_id": healthy_id},
    )
    assert response.status_code == 409, response.text
    assert (
        response.json()["detail"] == REASON_STOCKOUT_CANDIDATE_NOT_FOUND
    )


def test_duplicate_active_returns_409_with_closed_reason(
    seeded_client: tuple[TestClient, FakeSession],
) -> None:
    client, session = seeded_client
    # First call succeeds.
    first = client.post(
        ROUTE_PATH_TEMPLATE.format(network_id=NETWORK_ID),
        headers={DEMO_USER_HEADER_NAME: SEED_USER_EMAIL},
        json={"candidate_id": LOW_STOCK_CANDIDATE_ID},
    )
    assert first.status_code == 201, first.text
    first_incident_id = first.json()["incident"]["id"]

    pre_added = list(session.added)

    # Second call must 409.
    second = client.post(
        ROUTE_PATH_TEMPLATE.format(network_id=NETWORK_ID),
        headers={DEMO_USER_HEADER_NAME: SEED_USER_EMAIL},
        json={"candidate_id": LOW_STOCK_CANDIDATE_ID},
    )
    assert second.status_code == 409, second.text
    assert (
        second.json()["detail"]
        == REASON_STOCKOUT_CANDIDATE_ALREADY_HAS_ACTIVE_INCIDENT
    )

    # The duplicate path staged no new ORM row.
    assert session.added == pre_added
    # The first incident is still OPEN.
    first_incident = session.get(Incident, first_incident_id)
    assert first_incident is not None
    assert first_incident.status == "OPEN"


# ---------------------------------------------------------------------------
# E. Validation
# ---------------------------------------------------------------------------


def test_blank_candidate_id_returns_422(
    seeded_client: tuple[TestClient, FakeSession],
) -> None:
    client, _ = seeded_client
    response = client.post(
        ROUTE_PATH_TEMPLATE.format(network_id=NETWORK_ID),
        headers={DEMO_USER_HEADER_NAME: SEED_USER_EMAIL},
        json={"candidate_id": ""},
    )
    assert response.status_code == 422, response.text


def test_missing_candidate_id_returns_422(
    seeded_client: tuple[TestClient, FakeSession],
) -> None:
    client, _ = seeded_client
    response = client.post(
        ROUTE_PATH_TEMPLATE.format(network_id=NETWORK_ID),
        headers={DEMO_USER_HEADER_NAME: SEED_USER_EMAIL},
        json={},
    )
    assert response.status_code == 422, response.text


@pytest.mark.parametrize(
    "stray_field,stray_value",
    [
        ("incident_id", "inc_client_supplied"),
        ("event_id", "evt_client_supplied"),
        ("audit_log_id", "aud_client_supplied"),
        ("organization_id", "org_other"),
        ("network_id", "net_other"),
        ("oracle_truth_id", "ot_x"),
        ("case_id", "case_x"),
        ("evaluation_id", "ev_x"),
        ("llm_response", {"text": "hi"}),
        ("chain_of_thought", "leak"),
        ("prompt", "leak"),
    ],
)
def test_stray_request_fields_return_422(
    seeded_client: tuple[TestClient, FakeSession],
    stray_field: str,
    stray_value: Any,
) -> None:
    client, _ = seeded_client
    response = client.post(
        ROUTE_PATH_TEMPLATE.format(network_id=NETWORK_ID),
        headers={DEMO_USER_HEADER_NAME: SEED_USER_EMAIL},
        json={"candidate_id": LOW_STOCK_CANDIDATE_ID, stray_field: stray_value},
    )
    assert response.status_code == 422, response.text


# ---------------------------------------------------------------------------
# F. No extra writes
# ---------------------------------------------------------------------------


def test_route_writes_no_action_outcome_recommendation_or_child_rows(
    seeded_client: tuple[TestClient, FakeSession],
) -> None:
    client, session = seeded_client
    response = client.post(
        ROUTE_PATH_TEMPLATE.format(network_id=NETWORK_ID),
        headers={DEMO_USER_HEADER_NAME: SEED_USER_EMAIL},
        json={"candidate_id": LOW_STOCK_CANDIDATE_ID},
    )
    assert response.status_code == 201, response.text
    forbidden_types = (
        ActionAttempt,
        ObservedOutcome,
        Recommendation,
        PolicyDecision,
        HumanDecision,
        SupplyNetwork,
        Supplier,
        Warehouse,
        Carrier,
        CustomerZone,
        Inventory,
        CostPolicy,
        SlaPolicy,
    )
    leaks = [o for o in session.added if isinstance(o, forbidden_types)]
    assert leaks == []


def test_route_writes_exactly_one_audit_row(
    seeded_client: tuple[TestClient, FakeSession],
) -> None:
    client, session = seeded_client
    response = client.post(
        ROUTE_PATH_TEMPLATE.format(network_id=NETWORK_ID),
        headers={DEMO_USER_HEADER_NAME: SEED_USER_EMAIL},
        json={"candidate_id": LOW_STOCK_CANDIDATE_ID},
    )
    assert response.status_code == 201, response.text
    audits = [o for o in session.added if isinstance(o, AuditLog)]
    assert len(audits) == 1


def test_route_commits_exactly_once_on_success(
    seeded_client: tuple[TestClient, FakeSession],
) -> None:
    client, session = seeded_client
    response = client.post(
        ROUTE_PATH_TEMPLATE.format(network_id=NETWORK_ID),
        headers={DEMO_USER_HEADER_NAME: SEED_USER_EMAIL},
        json={"candidate_id": LOW_STOCK_CANDIDATE_ID},
    )
    assert response.status_code == 201, response.text
    assert session.commit_count == 1
    assert session.rollback_count == 0
    assert session.closed is True
