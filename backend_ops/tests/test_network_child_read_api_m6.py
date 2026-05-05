"""M6.4 — `GET /ops/networks/{network_id}/<child>` route tests.

Mirrors the M6.2 API-test pattern: hand-rolled in-memory
`FakeSession` injected via FastAPI dependency override, plus
monkeypatched repository helpers so the routes exercise the real
M6.4 service layer against deterministic seed-style fixtures
without needing Postgres.

Coverage areas:
A. Exact `/ops` route surface is now 19 entries.
B. The five new routes return the seeded fixture rows.
C. Unknown parent network → 404 on every child route.
D. Reads do NOT require `X-Demo-User-Email`.
E. Reads write no audit row, mutate nothing.
F. Response shape — only the closed M6.1 read schemas leak through.
G. Route order: `/ops/networks/{network_id}` still returns the
   network detail; child suffixes do not collide with the detail.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

import pytest
from fastapi.testclient import TestClient
from starlette.routing import Route

from backend_ops.app.api.dependencies import DEMO_USER_HEADER_NAME
from backend_ops.app.db.dependencies import get_db_session
from backend_ops.app.main import app
from backend_ops.app.models.network import (
    Carrier,
    CustomerZone,
    Inventory,
    Supplier,
    SupplyNetwork,
    Warehouse,
)
from backend_ops.app.models.operations import AuditLog, Event, Incident


T0 = datetime(2026, 5, 4, 12, 0, 0, tzinfo=timezone.utc)
NETWORK_ID = "net_demo_stockout"
ORG_ID = "org_demo_control_tower"


# ---------------------------------------------------------------------------
# Fake session
# ---------------------------------------------------------------------------


class FakeSession:
    """In-memory session double for the M6.4 read routes.

    The routes call the service which calls the repository helpers.
    Each repo helper is monkeypatched to consult a per-test fixture
    set; the FakeSession just tracks `add` / `commit` / `rollback` /
    `close` so tests can assert "reads do not write".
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


# ---------------------------------------------------------------------------
# Row factories — match the M6.3 deterministic fixture values
# ---------------------------------------------------------------------------


def _make_network(*, network_id: str = NETWORK_ID) -> SupplyNetwork:
    network = SupplyNetwork(
        id=network_id,
        organization_id=ORG_ID,
        name="Demo Stockout Network",
        description="seeded for M6.4 tests",
        is_active=True,
    )
    network.created_at = T0
    network.updated_at = T0
    return network


def _make_warehouses() -> list[Warehouse]:
    rows = [
        Warehouse(
            id="wh_demo_east",
            network_id=NETWORK_ID,
            warehouse_code="WH_EAST",
            name="Demo East Warehouse",
            region="East",
            capacity_units=5000.0,
        ),
        Warehouse(
            id="wh_demo_west",
            network_id=NETWORK_ID,
            warehouse_code="WH_WEST",
            name="Demo West Warehouse",
            region="West",
            capacity_units=4000.0,
        ),
    ]
    for row in rows:
        row.created_at = T0
    return rows


def _make_inventory() -> list[Inventory]:
    rows = [
        Inventory(
            id="inv_demo_east_low",
            network_id=NETWORK_ID,
            warehouse_id="wh_demo_east",
            sku="SKU_DEMO_LOW",
            quantity_on_hand=5.0,
            reorder_point=20.0,
            safety_stock=10.0,
        ),
        Inventory(
            id="inv_demo_west_healthy",
            network_id=NETWORK_ID,
            warehouse_id="wh_demo_west",
            sku="SKU_DEMO_HEALTHY",
            quantity_on_hand=200.0,
            reorder_point=50.0,
            safety_stock=25.0,
        ),
    ]
    for row in rows:
        row.created_at = T0
        row.updated_at = T0
    return rows


def _make_suppliers() -> list[Supplier]:
    rows = [
        Supplier(
            id="sup_demo_primary",
            network_id=NETWORK_ID,
            supplier_code="SUP_PRIMARY",
            name="Demo Primary Supplier",
            region="East",
            lead_time_days=3.0,
            reliability_score=0.9,
        ),
        Supplier(
            id="sup_demo_backup",
            network_id=NETWORK_ID,
            supplier_code="SUP_BACKUP",
            name="Demo Backup Supplier",
            region="West",
            lead_time_days=5.0,
            reliability_score=0.7,
        ),
    ]
    for row in rows:
        row.created_at = T0
    return rows


def _make_carriers() -> list[Carrier]:
    rows = [
        Carrier(
            id="car_demo_standard",
            network_id=NETWORK_ID,
            carrier_code="CAR_STANDARD",
            name="Demo Standard Carrier",
            service_level="STANDARD",
            reliability_score=0.85,
            avg_delay_hours=2.0,
        ),
        Carrier(
            id="car_demo_expedite",
            network_id=NETWORK_ID,
            carrier_code="CAR_EXPEDITE",
            name="Demo Expedite Carrier",
            service_level="EXPEDITE",
            reliability_score=0.95,
            avg_delay_hours=0.5,
        ),
    ]
    for row in rows:
        row.created_at = T0
    return rows


def _make_customer_zones() -> list[CustomerZone]:
    rows = [
        CustomerZone(
            id="zone_demo_urban",
            network_id=NETWORK_ID,
            zone_code="ZONE_URBAN",
            name="Demo Urban Zone",
            region="East",
            priority_segment="STANDARD",
        ),
        CustomerZone(
            id="zone_demo_priority",
            network_id=NETWORK_ID,
            zone_code="ZONE_PRIORITY",
            name="Demo Priority Zone",
            region="West",
            priority_segment="PRIORITY",
        ),
    ]
    for row in rows:
        row.created_at = T0
    return rows


# ---------------------------------------------------------------------------
# Monkeypatch helpers
# ---------------------------------------------------------------------------


def _patch_network(
    monkeypatch: pytest.MonkeyPatch, network: SupplyNetwork | None
) -> None:
    monkeypatch.setattr(
        "backend_ops.app.repositories.networks.get_supply_network_by_id",
        lambda session, network_id: (
            network if network is not None and network.id == network_id else None
        ),
    )


def _patch_seeded_fixtures(monkeypatch: pytest.MonkeyPatch) -> None:
    """Wire the M6.3 deterministic fixture rows into every M6.4 repo
    helper so the route layer returns them."""
    _patch_network(monkeypatch, _make_network())
    monkeypatch.setattr(
        "backend_ops.app.repositories.networks.list_warehouses_for_network",
        lambda session, network_id: list(_make_warehouses()),
    )
    monkeypatch.setattr(
        "backend_ops.app.repositories.networks.list_inventory_for_network",
        lambda session, network_id: list(_make_inventory()),
    )
    monkeypatch.setattr(
        "backend_ops.app.repositories.networks.list_suppliers_for_network",
        lambda session, network_id: list(_make_suppliers()),
    )
    monkeypatch.setattr(
        "backend_ops.app.repositories.networks.list_carriers_for_network",
        lambda session, network_id: list(_make_carriers()),
    )
    monkeypatch.setattr(
        "backend_ops.app.repositories.networks.list_customer_zones_for_network",
        lambda session, network_id: list(_make_customer_zones()),
    )


def _patch_no_network(monkeypatch: pytest.MonkeyPatch) -> None:
    """Parent does not exist for any id."""
    _patch_network(monkeypatch, None)


# ---------------------------------------------------------------------------
# A. Route surface
# ---------------------------------------------------------------------------


_M6_4_ROUTE_SURFACE: set[tuple[str, str]] = {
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


def test_ops_route_surface_has_exactly_19_entries_after_m6_4() -> None:
    observed = _observed_business_routes()
    assert observed == _M6_4_ROUTE_SURFACE, (
        "After M6.9 the /ops surface contains exactly 21 (path, method) routes:\n  "
        + "\n  ".join(f"{m} {p}" for p, m in sorted(_M6_4_ROUTE_SURFACE))
        + "\nObserved:\n  "
        + "\n  ".join(f"{m} {p}" for p, m in sorted(observed))
    )
    assert len(observed) == 22


def test_m6_4_introduces_exactly_five_child_read_routes() -> None:
    """Historical M6.4 pin — kept and extended to admit the M6.7
    `POST /ops/networks/{network_id}/stockout-incidents` write route
    that wraps the M6.6 generation service. M6.4 itself remains the
    only slice that introduced GET child reads under the network.
    """
    observed = _observed_business_routes()
    child_routes = {
        (path, method) for (path, method) in observed
        if path.startswith("/ops/networks/{network_id}/")
    }
    assert child_routes == {
        # M6.4 — read-only child resource lists.
        ("/ops/networks/{network_id}/warehouses", "GET"),
        ("/ops/networks/{network_id}/inventory", "GET"),
        ("/ops/networks/{network_id}/suppliers", "GET"),
        ("/ops/networks/{network_id}/carriers", "GET"),
        ("/ops/networks/{network_id}/customer-zones", "GET"),
        # M6.7 — operator-triggered stockout-incident generation
        # POST. The only write route under this prefix.
        ("/ops/networks/{network_id}/stockout-incidents", "POST"),
        # M6.9 — read-only stockout candidate list route.
        ("/ops/networks/{network_id}/stockout-candidates", "GET"),
    }


def test_m6_4_post_under_networks_is_only_the_m6_7_generation_route() -> None:
    """M6.4's read-only invariant evolved into "the only POST under
    `/ops/networks/{network_id}/...` is the M6.7 generation route".
    PUT / PATCH / DELETE remain forbidden everywhere on the prefix.
    """
    posts: list[tuple[str, str]] = []
    illegal: list[tuple[str, str]] = []
    for route in app.routes:
        if not isinstance(route, Route):
            continue
        if not route.path.startswith("/ops/networks/{network_id}/"):
            continue
        for method in route.methods or set():
            if method == "POST":
                posts.append((route.path, method))
            if method in {"PUT", "PATCH", "DELETE"}:
                illegal.append((route.path, method))
    assert posts == [
        ("/ops/networks/{network_id}/stockout-incidents", "POST")
    ], posts
    assert not illegal, illegal


@pytest.mark.parametrize("forbidden_method", ["PUT", "PATCH", "DELETE"])
def test_no_put_patch_delete_under_ops_after_m6_4(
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


def test_no_cost_or_sla_policy_routes_exist_yet() -> None:
    paths = {
        route.path for route in app.routes if isinstance(route, Route)
    }
    forbidden_fragments = (
        "/ops/networks/{network_id}/cost-policies",
        "/ops/networks/{network_id}/sla-policies",
        "/ops/cost-policies",
        "/ops/sla-policies",
    )
    for fragment in forbidden_fragments:
        for path in paths:
            assert fragment not in path, (
                f"M6.4 must not expose cost-policy / SLA-policy routes; "
                f"saw {path!r} containing forbidden fragment {fragment!r}"
            )


def test_no_child_post_routes_under_networks() -> None:
    """M6.4 is read-only; the only POST under
    `/ops/networks/{network_id}/...` is the M6.7 stockout-incident
    generation route. Every other path under this prefix must be
    GET-only.
    """
    allowed_post = {
        ("/ops/networks/{network_id}/stockout-incidents", "POST"),
        # M6.9 — read-only stockout candidate list route.
        ("/ops/networks/{network_id}/stockout-candidates", "GET"),
    }
    illegal: list[tuple[str, str]] = []
    for route in app.routes:
        if not isinstance(route, Route):
            continue
        if not route.path.startswith("/ops/networks/{network_id}/"):
            continue
        if "POST" in (route.methods or set()):
            entry = (route.path, "POST")
            if entry not in allowed_post:
                illegal.append(entry)
    assert not illegal, illegal


# ---------------------------------------------------------------------------
# B. Seeded fixture reads
# ---------------------------------------------------------------------------


def test_get_warehouses_returns_seeded_rows(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    _patch_seeded_fixtures(monkeypatch)
    response = client.get(f"/ops/networks/{NETWORK_ID}/warehouses")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["network_id"] == NETWORK_ID
    assert body["count"] == 2
    codes = {item["warehouse_code"] for item in body["warehouses"]}
    assert codes == {"WH_EAST", "WH_WEST"}


def test_get_inventory_returns_low_and_healthy_skus(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    _patch_seeded_fixtures(monkeypatch)
    response = client.get(f"/ops/networks/{NETWORK_ID}/inventory")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["network_id"] == NETWORK_ID
    assert body["count"] == 2
    skus = {item["sku"] for item in body["inventory"]}
    assert skus == {"SKU_DEMO_LOW", "SKU_DEMO_HEALTHY"}


def test_get_suppliers_returns_seeded_rows(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    _patch_seeded_fixtures(monkeypatch)
    response = client.get(f"/ops/networks/{NETWORK_ID}/suppliers")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["count"] == 2
    codes = {item["supplier_code"] for item in body["suppliers"]}
    assert codes == {"SUP_PRIMARY", "SUP_BACKUP"}


def test_get_carriers_returns_seeded_rows(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    _patch_seeded_fixtures(monkeypatch)
    response = client.get(f"/ops/networks/{NETWORK_ID}/carriers")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["count"] == 2
    codes = {item["carrier_code"] for item in body["carriers"]}
    assert codes == {"CAR_STANDARD", "CAR_EXPEDITE"}


def test_get_customer_zones_returns_seeded_rows(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    _patch_seeded_fixtures(monkeypatch)
    response = client.get(f"/ops/networks/{NETWORK_ID}/customer-zones")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["count"] == 2
    codes = {item["zone_code"] for item in body["customer_zones"]}
    assert codes == {"ZONE_URBAN", "ZONE_PRIORITY"}


# ---------------------------------------------------------------------------
# C. Parent-not-found
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "suffix",
    [
        "warehouses",
        "inventory",
        "suppliers",
        "carriers",
        "customer-zones",
    ],
)
def test_unknown_network_returns_404(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
    suffix: str,
) -> None:
    _patch_no_network(monkeypatch)
    response = client.get(f"/ops/networks/net_missing/{suffix}")
    assert response.status_code == 404, response.text


# ---------------------------------------------------------------------------
# D. Read auth — no demo identity required
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "suffix",
    [
        "warehouses",
        "inventory",
        "suppliers",
        "carriers",
        "customer-zones",
    ],
)
def test_child_read_does_not_require_demo_identity(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
    suffix: str,
) -> None:
    _patch_seeded_fixtures(monkeypatch)
    # Send no `X-Demo-User-Email` header at all.
    response = client.get(f"/ops/networks/{NETWORK_ID}/{suffix}")
    assert response.status_code == 200, response.text


@pytest.mark.parametrize(
    "suffix",
    [
        "warehouses",
        "inventory",
        "suppliers",
        "carriers",
        "customer-zones",
    ],
)
def test_child_read_with_unknown_header_still_returns_200(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
    suffix: str,
) -> None:
    """Passing an unknown demo header on a read route must not 401 —
    reads do not consult `resolve_demo_user`. (The header is ignored.)
    """
    _patch_seeded_fixtures(monkeypatch)
    response = client.get(
        f"/ops/networks/{NETWORK_ID}/{suffix}",
        headers={DEMO_USER_HEADER_NAME: "ghost@example.com"},
    )
    assert response.status_code == 200, response.text


# ---------------------------------------------------------------------------
# E. No side effects
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "suffix",
    [
        "warehouses",
        "inventory",
        "suppliers",
        "carriers",
        "customer-zones",
    ],
)
def test_child_read_writes_no_audit_or_orm_row(
    client: TestClient,
    fake_session_holder: dict,
    monkeypatch: pytest.MonkeyPatch,
    suffix: str,
) -> None:
    _patch_seeded_fixtures(monkeypatch)
    response = client.get(f"/ops/networks/{NETWORK_ID}/{suffix}")
    assert response.status_code == 200, response.text
    session: FakeSession = fake_session_holder["session"]
    assert session.added == [], (
        f"M6.4 read on {suffix!r} must not stage any ORM row; saw "
        f"{session.added}"
    )


def test_child_read_does_not_create_incident_or_event_or_audit(
    client: TestClient,
    fake_session_holder: dict,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _patch_seeded_fixtures(monkeypatch)
    for suffix in (
        "warehouses", "inventory", "suppliers", "carriers", "customer-zones",
    ):
        response = client.get(f"/ops/networks/{NETWORK_ID}/{suffix}")
        assert response.status_code == 200, response.text
    session: FakeSession = fake_session_holder["session"]
    forbidden_types = (Incident, Event, AuditLog)
    leaks = [obj for obj in session.added if isinstance(obj, forbidden_types)]
    assert leaks == [], leaks


def test_child_read_count_does_not_change_between_calls(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Two consecutive reads must return the same count — reads are
    idempotent and do not mutate the underlying fixture set."""
    _patch_seeded_fixtures(monkeypatch)
    counts: list[int] = []
    for _ in range(2):
        response = client.get(f"/ops/networks/{NETWORK_ID}/inventory")
        counts.append(response.json()["count"])
    assert counts[0] == counts[1] == 2


# ---------------------------------------------------------------------------
# F. Response shape — closed M6.1 read schemas only
# ---------------------------------------------------------------------------


_FORBIDDEN_RESPONSE_TOKENS = (
    "oracle_truth_id",
    "case_id",
    "evaluation_id",
    "llm_response",
    "chain_of_thought",
    "prompt",
)


@pytest.mark.parametrize(
    "suffix,key",
    [
        ("warehouses", "warehouses"),
        ("inventory", "inventory"),
        ("suppliers", "suppliers"),
        ("carriers", "carriers"),
        ("customer-zones", "customer_zones"),
    ],
)
def test_child_read_response_shape_excludes_l1_and_llm_fields(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
    suffix: str,
    key: str,
) -> None:
    _patch_seeded_fixtures(monkeypatch)
    response = client.get(f"/ops/networks/{NETWORK_ID}/{suffix}")
    body_text = response.text
    for token in _FORBIDDEN_RESPONSE_TOKENS:
        assert token not in body_text, (
            f"M6.4 {suffix} response must not contain forbidden token "
            f"{token!r}"
        )
    body = response.json()
    # Top-level keys are exactly the documented closed shape.
    assert set(body.keys()) == {"network_id", key, "count"}
    # Each item only contains keys from the matching M6.1 read shape;
    # in particular no write-only or child-of-child keys.
    forbidden_item_keys = {
        "suppliers", "warehouses", "carriers", "customer_zones",
        "inventory", "cost_policies", "sla_policies",
    }
    for item in body[key]:
        assert set(item.keys()).isdisjoint(forbidden_item_keys), (
            f"M6.4 {suffix} list item carries forbidden child key: "
            f"{set(item.keys()) & forbidden_item_keys}"
        )


def test_get_inventory_response_carries_quantity_fields_only(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    _patch_seeded_fixtures(monkeypatch)
    response = client.get(f"/ops/networks/{NETWORK_ID}/inventory")
    body = response.json()
    expected_item_keys = {
        "id", "network_id", "warehouse_id", "sku", "quantity_on_hand",
        "reorder_point", "safety_stock", "created_at", "updated_at",
    }
    for item in body["inventory"]:
        assert set(item.keys()) == expected_item_keys, (
            f"unexpected inventory item keys: "
            f"{set(item.keys()) ^ expected_item_keys}"
        )


# ---------------------------------------------------------------------------
# G. Route order — `/ops/networks/{network_id}` still returns detail
# ---------------------------------------------------------------------------


def test_network_detail_still_returns_network_not_child(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`GET /ops/networks/{network_id}` must continue to return the
    `GetSupplyNetworkResponse` shape and not be swallowed by any of
    the M6.4 child suffix routes.
    """
    network = _make_network()
    _patch_network(monkeypatch, network)
    response = client.get(f"/ops/networks/{NETWORK_ID}")
    assert response.status_code == 200, response.text
    body = response.json()
    assert "network" in body, body
    # The detail response must not silently bundle a child key.
    assert "warehouses" not in body
    assert "inventory" not in body
    assert "suppliers" not in body
    assert "carriers" not in body
    assert "customer_zones" not in body


def test_child_route_does_not_collide_with_detail_id_lookup(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A child path like `/ops/networks/{id}/warehouses` must NOT be
    routed to the detail handler with `network_id="warehouses"` —
    that would be a route-ordering bug. Confirm by patching the
    detail handler to fail loudly if it ever sees the child suffix
    string as the id.
    """
    captured_ids: list[str] = []

    def _spy(session, network_id):
        captured_ids.append(network_id)
        return _make_network(network_id=NETWORK_ID)

    monkeypatch.setattr(
        "backend_ops.app.repositories.networks.get_supply_network_by_id",
        _spy,
    )
    monkeypatch.setattr(
        "backend_ops.app.repositories.networks.list_warehouses_for_network",
        lambda session, network_id: list(_make_warehouses()),
    )
    response = client.get(f"/ops/networks/{NETWORK_ID}/warehouses")
    assert response.status_code == 200, response.text
    # The service must lookup `NETWORK_ID`, never `"warehouses"`.
    assert NETWORK_ID in captured_ids
    assert "warehouses" not in captured_ids
