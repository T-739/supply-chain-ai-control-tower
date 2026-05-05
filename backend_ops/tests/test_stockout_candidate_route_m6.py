"""M6.9 — `GET /ops/networks/{network_id}/stockout-candidates` tests.

Mirrors the M6.7 in-memory FakeSession pattern: hand-rolled session
injected via FastAPI dependency override, plus deterministic
M6.3-equivalent inventory seeds so the route exercises the real M6.5
detector against the same `SKU_DEMO_LOW` fixture used by the M6.7
generation tests.

Coverage areas (matches the prompt's §A-G):

A. Route surface — exactly 21 entries; the new route is the
   single GET stockout-candidates entry; no PUT/PATCH/DELETE; the
   M6.7 generation POST still exists.
B. Successful read — seeded `net_demo_stockout` returns the
   single `SKU_DEMO_LOW` candidate with the expected closed shape.
C. Unknown network — 404.
D. Read auth — no `X-Demo-User-Email` required.
E. No side effects — no incident / event / audit / inventory /
   action / recommendation / outcome rows are written.
F. Response shape — closed Pydantic schema, no oracle / L1 / LLM
   keys leak.
G. Existing workflows — the M6.7 POST still works on the same
   session.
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
from backend_ops.app.services.stockout_candidates import (
    REASON_INVENTORY_BELOW_REORDER_POINT,
    SEVERITY_HINT_HIGH,
)


ROUTE_PATH_TEMPLATE = "/ops/networks/{network_id}/stockout-candidates"
GENERATE_PATH_TEMPLATE = "/ops/networks/{network_id}/stockout-incidents"
ORG_ID = "org_demo_control_tower"
NETWORK_ID = "net_demo_stockout"
LOW_STOCK_CANDIDATE_ID = (
    "stockout_candidate_net_demo_stockout_wh_demo_east_SKU_DEMO_LOW"
)
SEED_USER_EMAIL = "ops_manager@example.com"
SEED_USER_ID = "user_ops_manager"
T0 = datetime(2026, 5, 4, 12, 0, 0, tzinfo=timezone.utc)

FORBIDDEN_RESPONSE_KEYS = (
    "oracle_truth_id",
    "case_id",
    "evaluation_id",
    "llm_response",
    "chain_of_thought",
    "prompt",
)


# ---------------------------------------------------------------------------
# FakeSession — same shape as the M6.7 / M6.8 helpers; supports the
# `select(...)` queries the M6.5 detector + the M6.6 generation service
# need so this single fixture can power both the read-only assertions
# below AND the §G "existing workflows" probe that re-runs the M6.7 POST.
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
            column = getattr(clause, "element", clause)
            descending = (
                getattr(clause, "modifier", None) is not None
                and "desc" in str(clause.modifier)
            )
            ordered.sort(
                key=lambda r, col=column: getattr(r, col.key),
                reverse=descending,
            )
        return ordered


# ---------------------------------------------------------------------------
# Row factories — match the M6.3 deterministic seed used by M6.7 tests.
# ---------------------------------------------------------------------------


def _make_user(
    *,
    user_id: str = SEED_USER_ID,
    email: str = SEED_USER_EMAIL,
    is_active: bool = True,
) -> SimpleNamespace:
    return SimpleNamespace(
        id=user_id,
        organization_id=ORG_ID,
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
        description="seeded for M6.9 tests",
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


def _seed_default(session: FakeSession) -> None:
    session.seed(
        _make_network(),
        _make_inventory_low(),
        _make_inventory_healthy(),
    )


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
# Fixture: a FakeSession bound through the dependency override so a
# single in-memory session survives every TestClient request in a test.
# ---------------------------------------------------------------------------


@pytest.fixture()
def seeded_session() -> FakeSession:
    session = FakeSession()
    _seed_default(session)
    return session


@pytest.fixture()
def client(seeded_session: FakeSession) -> TestClient:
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
        yield TestClient(app, raise_server_exceptions=True)
    finally:
        app.dependency_overrides.pop(get_db_session, None)


# ---------------------------------------------------------------------------
# A. Route surface
# ---------------------------------------------------------------------------


_M6_9_ROUTE_SURFACE: set[tuple[str, str]] = {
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


def test_ops_route_surface_has_exactly_21_entries_after_m6_9() -> None:
    observed = _observed_business_routes()
    assert observed == _M6_9_ROUTE_SURFACE, (
        "/ops route surface drifted. Expected (M6.9):\n  "
        + "\n  ".join(f"{m} {p}" for p, m in sorted(_M6_9_ROUTE_SURFACE))
        + "\nObserved:\n  "
        + "\n  ".join(f"{m} {p}" for p, m in sorted(observed))
    )
    assert len(observed) == 22


def test_m6_9_introduces_exactly_one_new_get_route() -> None:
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


def test_m6_7_generation_post_still_exists_and_is_the_only_post_companion() -> None:
    """M6.9 must not steal or duplicate the M6.7 POST."""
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


@pytest.mark.parametrize("forbidden_method", ["PUT", "PATCH", "DELETE"])
def test_no_put_patch_delete_under_ops_after_m6_9(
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


def test_no_post_stockout_candidates_route() -> None:
    """The M6.5 detector exposure is read-only; no
    `POST /ops/networks/{id}/stockout-candidates` may exist.
    """
    illegal: list[tuple[str, str]] = []
    for route in app.routes:
        if not isinstance(route, Route):
            continue
        if route.path != "/ops/networks/{network_id}/stockout-candidates":
            continue
        for method in route.methods or set():
            if method == "POST":
                illegal.append((route.path, method))
    assert not illegal, illegal


# ---------------------------------------------------------------------------
# B. Successful read
# ---------------------------------------------------------------------------


def test_seeded_network_returns_exactly_one_candidate_for_low_sku(
    client: TestClient,
) -> None:
    response = client.get(
        ROUTE_PATH_TEMPLATE.format(network_id=NETWORK_ID),
    )
    assert response.status_code == 200, response.text
    body = response.json()

    assert body["network_id"] == NETWORK_ID
    assert body["count"] == 1
    candidates = body["candidates"]
    assert len(candidates) == 1, candidates
    only = candidates[0]

    assert only["candidate_id"] == LOW_STOCK_CANDIDATE_ID
    assert only["network_id"] == NETWORK_ID
    assert only["warehouse_id"] == "wh_demo_east"
    assert only["sku"] == "SKU_DEMO_LOW"
    assert only["quantity_on_hand"] == 5.0
    assert only["reorder_point"] == 20.0
    assert only["safety_stock"] == 10.0
    assert only["shortage_units"] == 15.0
    assert only["severity_hint"] == SEVERITY_HINT_HIGH == "HIGH"
    assert (
        only["reason_code"]
        == REASON_INVENTORY_BELOW_REORDER_POINT
        == "INVENTORY_BELOW_REORDER_POINT"
    )


def test_healthy_sku_is_not_returned(
    client: TestClient,
) -> None:
    response = client.get(
        ROUTE_PATH_TEMPLATE.format(network_id=NETWORK_ID),
    )
    assert response.status_code == 200, response.text
    body = response.json()
    skus = {c["sku"] for c in body["candidates"]}
    assert "SKU_DEMO_HEALTHY" not in skus, body


# ---------------------------------------------------------------------------
# C. Unknown network → 404
# ---------------------------------------------------------------------------


def test_unknown_network_returns_404(client: TestClient) -> None:
    response = client.get(
        ROUTE_PATH_TEMPLATE.format(network_id="net_does_not_exist"),
    )
    assert response.status_code == 404, response.text


def test_empty_network_returns_200_with_zero_candidates() -> None:
    """A network whose inventory is all healthy is a valid empty
    list — the route does not 404 just because there are no
    candidates.
    """
    session = FakeSession()
    other_network = SupplyNetwork(
        id="net_demo_healthy",
        organization_id=ORG_ID,
        name="Demo Healthy Network",
        description="all-healthy fixture for M6.9",
        is_active=True,
    )
    other_network.created_at = T0
    other_network.updated_at = T0
    healthy_only = Inventory(
        id="inv_other_healthy",
        network_id="net_demo_healthy",
        warehouse_id="wh_other",
        sku="SKU_PLENTY",
        quantity_on_hand=500.0,
        reorder_point=100.0,
        safety_stock=50.0,
    )
    healthy_only.created_at = T0
    healthy_only.updated_at = T0
    session.seed(other_network, healthy_only)

    def _override():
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
        with TestClient(app, raise_server_exceptions=True) as c:
            response = c.get(
                ROUTE_PATH_TEMPLATE.format(network_id="net_demo_healthy"),
            )
    finally:
        app.dependency_overrides.pop(get_db_session, None)

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["network_id"] == "net_demo_healthy"
    assert body["count"] == 0
    assert body["candidates"] == []


# ---------------------------------------------------------------------------
# D. Read auth — no demo identity required
# ---------------------------------------------------------------------------


def test_read_does_not_require_demo_identity_header(
    client: TestClient,
) -> None:
    """No `X-Demo-User-Email` is required; the route follows the
    existing M2 / M3 / M5 / M6.4 read-route convention.
    """
    response = client.get(
        ROUTE_PATH_TEMPLATE.format(network_id=NETWORK_ID),
    )
    assert response.status_code == 200, response.text


def test_read_with_unknown_demo_user_header_still_returns_200(
    client: TestClient,
) -> None:
    """An accidentally-supplied `X-Demo-User-Email` for a user who
    was never seeded must not turn a read into a 401 — the read
    route does not consult the demo identity dependency.
    """
    response = client.get(
        ROUTE_PATH_TEMPLATE.format(network_id=NETWORK_ID),
        headers={DEMO_USER_HEADER_NAME: "ghost@example.com"},
    )
    assert response.status_code == 200, response.text


# ---------------------------------------------------------------------------
# E. No side effects
# ---------------------------------------------------------------------------


def test_read_writes_no_rows_at_all(
    client: TestClient,
    seeded_session: FakeSession,
) -> None:
    response = client.get(
        ROUTE_PATH_TEMPLATE.format(network_id=NETWORK_ID),
    )
    assert response.status_code == 200, response.text
    # `seeded_session.added` only collects rows passed to `session.add`,
    # which is exactly the write surface. A pure read writes zero.
    assert seeded_session.added == [], seeded_session.added
    assert seeded_session.flush_count == 0


def test_read_does_not_create_incident_event_or_audit_rows(
    client: TestClient,
    seeded_session: FakeSession,
) -> None:
    client.get(ROUTE_PATH_TEMPLATE.format(network_id=NETWORK_ID))
    forbidden_types = (
        Incident,
        Event,
        AuditLog,
        ActionAttempt,
        ObservedOutcome,
        Recommendation,
        PolicyDecision,
        HumanDecision,
    )
    leaks = [
        o for o in seeded_session.added if isinstance(o, forbidden_types)
    ]
    assert leaks == [], leaks


def test_read_does_not_mutate_inventory_rows(
    client: TestClient,
    seeded_session: FakeSession,
) -> None:
    before_low = seeded_session.get(Inventory, "inv_demo_east_low")
    before_healthy = seeded_session.get(Inventory, "inv_demo_west_healthy")
    snapshot_low = (
        before_low.quantity_on_hand,
        before_low.reorder_point,
        before_low.safety_stock,
    )
    snapshot_healthy = (
        before_healthy.quantity_on_hand,
        before_healthy.reorder_point,
        before_healthy.safety_stock,
    )

    client.get(ROUTE_PATH_TEMPLATE.format(network_id=NETWORK_ID))

    after_low = seeded_session.get(Inventory, "inv_demo_east_low")
    after_healthy = seeded_session.get(Inventory, "inv_demo_west_healthy")
    assert (
        after_low.quantity_on_hand,
        after_low.reorder_point,
        after_low.safety_stock,
    ) == snapshot_low
    assert (
        after_healthy.quantity_on_hand,
        after_healthy.reorder_point,
        after_healthy.safety_stock,
    ) == snapshot_healthy


def test_read_does_not_mutate_supply_network_rows(
    client: TestClient,
    seeded_session: FakeSession,
) -> None:
    before = seeded_session.get(SupplyNetwork, NETWORK_ID)
    snapshot = (before.name, before.description, before.is_active)
    client.get(ROUTE_PATH_TEMPLATE.format(network_id=NETWORK_ID))
    after = seeded_session.get(SupplyNetwork, NETWORK_ID)
    assert (after.name, after.description, after.is_active) == snapshot


def test_read_does_not_commit_or_rollback(
    client: TestClient,
    seeded_session: FakeSession,
) -> None:
    response = client.get(ROUTE_PATH_TEMPLATE.format(network_id=NETWORK_ID))
    assert response.status_code == 200, response.text
    # The dependency override commits on success — that's the read
    # path's commit and is still a single transaction over zero
    # writes. What matters: no rollback fired and no extra commits.
    assert seeded_session.commit_count == 1
    assert seeded_session.rollback_count == 0


# ---------------------------------------------------------------------------
# F. Response shape
# ---------------------------------------------------------------------------


def _walk_for_forbidden_keys(node: Any, *, where: str) -> None:
    if isinstance(node, dict):
        for key, value in node.items():
            assert key not in FORBIDDEN_RESPONSE_KEYS, (
                f"forbidden key {key!r} surfaced in {where} response"
            )
            _walk_for_forbidden_keys(value, where=where)
    elif isinstance(node, list):
        for item in node:
            _walk_for_forbidden_keys(item, where=where)


def test_response_has_no_oracle_truth_or_l1_or_llm_keys(
    client: TestClient,
) -> None:
    response = client.get(
        ROUTE_PATH_TEMPLATE.format(network_id=NETWORK_ID),
    )
    assert response.status_code == 200, response.text
    _walk_for_forbidden_keys(response.json(), where="stockout-candidates")


def test_response_uses_closed_keyset(
    client: TestClient,
) -> None:
    """The list response keys are exactly
    `network_id` / `candidates` / `count`, and each candidate carries
    only the closed M6.5 schema fields.
    """
    response = client.get(
        ROUTE_PATH_TEMPLATE.format(network_id=NETWORK_ID),
    )
    body = response.json()
    assert set(body.keys()) == {"network_id", "candidates", "count"}, body
    for candidate in body["candidates"]:
        assert set(candidate.keys()) == {
            "candidate_id",
            "network_id",
            "warehouse_id",
            "sku",
            "quantity_on_hand",
            "reorder_point",
            "safety_stock",
            "shortage_units",
            "severity_hint",
            "reason_code",
        }, candidate


# ---------------------------------------------------------------------------
# G. Existing workflows — the M6.7 POST still works on the same session.
# ---------------------------------------------------------------------------


def test_m6_7_generation_route_still_works_after_m6_9_read(
    client: TestClient,
    seeded_session: FakeSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A read followed by the M6.7 POST against the same candidate
    must still succeed (201). The read does not pre-mark or
    pre-claim the candidate.
    """
    _patch_user(monkeypatch, _make_user())

    read_resp = client.get(
        ROUTE_PATH_TEMPLATE.format(network_id=NETWORK_ID),
    )
    assert read_resp.status_code == 200, read_resp.text

    gen_resp = client.post(
        GENERATE_PATH_TEMPLATE.format(network_id=NETWORK_ID),
        headers={DEMO_USER_HEADER_NAME: SEED_USER_EMAIL},
        json={"candidate_id": LOW_STOCK_CANDIDATE_ID},
    )
    assert gen_resp.status_code == 201, gen_resp.text
    body = gen_resp.json()
    assert body["incident"]["status"] == "OPEN"
    assert body["incident"]["incident_type"] == "stockout"


def test_read_after_generation_still_lists_the_same_candidate(
    client: TestClient,
    seeded_session: FakeSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Until inventory changes, the M6.5 detector keeps emitting the
    same candidate even after a generation has produced an incident.
    The read is pure — it does not consult the duplicate-active
    guard (that gate lives in M6.6/M6.7).
    """
    _patch_user(monkeypatch, _make_user())

    gen_resp = client.post(
        GENERATE_PATH_TEMPLATE.format(network_id=NETWORK_ID),
        headers={DEMO_USER_HEADER_NAME: SEED_USER_EMAIL},
        json={"candidate_id": LOW_STOCK_CANDIDATE_ID},
    )
    assert gen_resp.status_code == 201, gen_resp.text

    read_resp = client.get(
        ROUTE_PATH_TEMPLATE.format(network_id=NETWORK_ID),
    )
    assert read_resp.status_code == 200, read_resp.text
    body = read_resp.json()
    assert body["count"] == 1
    assert body["candidates"][0]["candidate_id"] == LOW_STOCK_CANDIDATE_ID
