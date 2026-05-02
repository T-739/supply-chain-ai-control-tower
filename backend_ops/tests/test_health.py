"""Smoke + boundary tests for the M1.1 health route.

These tests assert the deterministic shape of GET /ops/health and the
structural rule that backend_ops exposes no write routes in this slice.
The companion B5 GET-only route scan
(`backend/tests/test_route_scan_get_only.py`) must keep passing
unchanged.
"""

from __future__ import annotations

from fastapi.testclient import TestClient
from starlette.routing import Route

from backend_ops.app.main import app

_FORBIDDEN_METHODS = {"POST", "PUT", "PATCH", "DELETE"}


def test_health_returns_ok_payload() -> None:
    client = TestClient(app)
    response = client.get("/ops/health")

    assert response.status_code == 200
    payload = response.json()
    assert payload["service"] == "operations_api"
    assert payload["status"] == "ok"
    assert payload["database"] == "not_configured"
    assert payload["version"] == "0.1.0"


def test_no_write_routes_registered_yet() -> None:
    observed: list[tuple[str, str]] = []
    for route in app.routes:
        if isinstance(route, Route):
            for method in route.methods or set():
                if method in _FORBIDDEN_METHODS:
                    observed.append((route.path, method))

    assert not observed, (
        "M1.1/M1.2 must not register any POST/PUT/PATCH/DELETE route on "
        f"backend_ops; saw: {observed}"
    )


def test_health_route_is_registered() -> None:
    paths = {route.path for route in app.routes if isinstance(route, Route)}
    assert "/ops/health" in paths
