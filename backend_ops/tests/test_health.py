"""Smoke + boundary tests for the health route.

Asserts the deterministic shape of GET /ops/health and the structural
rule that backend_ops exposes no write routes in this slice. The
companion B5 GET-only route scan
(`backend/tests/test_route_scan_get_only.py`) must keep passing
unchanged.
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from starlette.routing import Route

from backend_ops.app.main import app
from backend_ops.app.core.settings import (
    DATABASE_STATUS_CONFIGURED,
    DATABASE_STATUS_NOT_CONFIGURED,
    OPS_DATABASE_URL_ENV,
)

_FORBIDDEN_METHODS = {"POST", "PUT", "PATCH", "DELETE"}


@pytest.fixture()
def client(monkeypatch: pytest.MonkeyPatch) -> TestClient:
    # Make the test deterministic regardless of the developer's shell:
    # default to "no DB configured" unless a specific test sets it.
    monkeypatch.delenv(OPS_DATABASE_URL_ENV, raising=False)
    return TestClient(app)


def test_health_returns_ok_payload_when_db_unset(client: TestClient) -> None:
    response = client.get("/ops/health")

    assert response.status_code == 200
    payload = response.json()
    assert payload["service"] == "operations_api"
    assert payload["status"] == "ok"
    assert payload["database"] == DATABASE_STATUS_NOT_CONFIGURED
    assert payload["version"] == "0.1.0"


def test_health_reports_configured_when_db_url_set(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv(
        OPS_DATABASE_URL_ENV,
        "postgresql+psycopg://u:p@localhost:5432/db",
    )
    client = TestClient(app)
    response = client.get("/ops/health")

    assert response.status_code == 200
    assert response.json()["database"] == DATABASE_STATUS_CONFIGURED


def test_only_expected_write_routes_registered() -> None:
    """M5.5.2 write surface (POST only):
    - POST /ops/incidents
    - POST /ops/incidents/{incident_id}/events
    - POST /ops/incidents/{incident_id}/status-transition
    - POST /ops/incidents/{incident_id}/human-decision
    - POST /ops/incidents/{incident_id}/run-recommendation
    - POST /ops/incidents/{incident_id}/execute-action
    - POST /ops/incidents/{incident_id}/record-outcome

    No PUT/PATCH/DELETE allowed on `backend_ops`. Future write
    routes (evidence export) belong to later slices and must arrive
    with their own surface update.
    """
    observed: set[tuple[str, str]] = set()
    for route in app.routes:
        if isinstance(route, Route):
            for method in route.methods or set():
                if method in _FORBIDDEN_METHODS:
                    observed.add((route.path, method))

    expected = {
        ("/ops/incidents", "POST"),
        ("/ops/incidents/{incident_id}/events", "POST"),
        ("/ops/incidents/{incident_id}/status-transition", "POST"),
        ("/ops/incidents/{incident_id}/human-decision", "POST"),
        ("/ops/incidents/{incident_id}/run-recommendation", "POST"),
        ("/ops/incidents/{incident_id}/execute-action", "POST"),
        # M5.5.2 — operator-triggered record-outcome endpoint.
        ("/ops/incidents/{incident_id}/record-outcome", "POST"),
        # M6.2 — top-level supply-network CRUD foundation.
        ("/ops/networks", "POST"),
        # M6.7 — operator-triggered stockout-incident generation
        # route. Wraps the M6.6 route-free service.
        ("/ops/networks/{network_id}/stockout-incidents", "POST"),
        ("/ops/incidents/{incident_id}/export-bundle", "POST"),
    }
    assert observed == expected, (
        "backend_ops write surface must be exactly "
        f"{sorted(expected)}; saw: {sorted(observed)}"
    )


def test_health_route_is_registered() -> None:
    paths = {route.path for route in app.routes if isinstance(route, Route)}
    assert "/ops/health" in paths
