"""M2.1 service foundation tests.

Concerns:

1. Service modules must not commit / rollback (the request-time DB
   dependency owns transaction boundaries).
2. The audit service must not expose update or delete helpers.
3. `build_incident` is a pure constructor: no DB IO, just returns an
   Incident ORM instance with the supplied fields.
4. `append_audit_log` validates `actor_type` and `event_name` and
   produces an `AuditLog` row attached to a session.
5. `get_incident_or_raise` raises `NotFoundError` when the row is
   absent, returns the row when present.
6. No HTTP routes are registered in this slice — `GET /ops/health`
   remains the only route.

Tests use a hand-rolled fake session rather than SQLite because the
operations models pin `payload_json`, `before_json`, and `after_json`
to PostgreSQL's `JSONB` type, which does not compile on SQLite.
"""

from __future__ import annotations

import ast
import importlib
from datetime import datetime, timezone
from typing import Any

import pytest
from starlette.routing import Route

from backend_ops.app.core.exceptions import NotFoundError
from backend_ops.app.main import app
from backend_ops.app.models.operations import AuditLog, Incident
from backend_ops.app.services import audit as audit_service
from backend_ops.app.services import incidents as incidents_service

SERVICE_MODULES = (
    "backend_ops.app.services.audit",
    "backend_ops.app.services.incidents",
    "backend_ops.app.services.events",
    "backend_ops.app.services.human_decisions",
    # M3.6a — recommendation run service.
    "backend_ops.app.services.recommendations",
)


def _module_source(module_name: str) -> str:
    mod = importlib.import_module(module_name)
    return open(mod.__file__, encoding="utf-8").read()


@pytest.mark.parametrize("module_name", SERVICE_MODULES)
def test_service_modules_do_not_commit_or_rollback(module_name: str) -> None:
    tree = ast.parse(_module_source(module_name))
    offenders: list[tuple[int, str]] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute):
            if node.attr in {"commit", "rollback"}:
                offenders.append((node.lineno, node.attr))
    assert not offenders, (
        f"{module_name} must not call session.commit() / rollback(); "
        f"found: {offenders}."
    )


def test_audit_service_exposes_only_append_helper() -> None:
    tree = ast.parse(_module_source("backend_ops.app.services.audit"))
    names = {
        node.name
        for node in tree.body
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        and not node.name.startswith("_")
    }
    forbidden = {"update", "delete", "remove", "patch", "drop"}
    assert not (names & forbidden), (
        f"audit service must expose append-only helpers; got {names}."
    )
    assert "append_audit_log" in names


def test_build_incident_is_pure() -> None:
    incident = incidents_service.build_incident(
        incident_id="inc_test_001",
        organization_id="org_test",
        title="Test stockout",
        incident_type="STOCKOUT",
        severity="HIGH",
        status="OPEN",
        sla_deadline_at=datetime(2026, 6, 1, tzinfo=timezone.utc),
    )
    assert isinstance(incident, Incident)
    assert incident.id == "inc_test_001"
    assert incident.organization_id == "org_test"
    assert incident.network_id is None
    assert incident.title == "Test stockout"
    assert incident.incident_type == "STOCKOUT"
    assert incident.severity == "HIGH"
    assert incident.status == "OPEN"
    assert incident.sla_deadline_at == datetime(
        2026, 6, 1, tzinfo=timezone.utc
    )


class _FakeSession:
    """Minimal stand-in for `sqlalchemy.orm.Session`.

    Only the surface the M2.1 services touch is implemented (`add`,
    `get`). The fake records every call so tests can assert on the
    interaction. It deliberately does NOT implement `commit` or
    `rollback`: the services must not call them.
    """

    def __init__(
        self, *, get_lookup: dict[tuple[type, str], Any] | None = None
    ) -> None:
        self.added: list[Any] = []
        self._get_lookup = get_lookup or {}

    def add(self, instance: Any) -> None:
        self.added.append(instance)

    def get(self, model: type, ident: str) -> Any | None:
        return self._get_lookup.get((model, ident))


def test_get_incident_or_raise_returns_incident() -> None:
    incident = Incident(
        id="inc_svc_001",
        organization_id="org_demo",
        title="seeded",
        incident_type="STOCKOUT",
        severity="LOW",
        status="OPEN",
    )
    session = _FakeSession(get_lookup={(Incident, "inc_svc_001"): incident})
    result = incidents_service.get_incident_or_raise(session, "inc_svc_001")
    assert result is incident


def test_get_incident_or_raise_raises_not_found() -> None:
    session = _FakeSession()
    with pytest.raises(NotFoundError, match="inc_missing"):
        incidents_service.get_incident_or_raise(session, "inc_missing")


def test_append_audit_log_attaches_row_to_session() -> None:
    session = _FakeSession()

    audit_log = audit_service.append_audit_log(
        session,
        audit_log_id="aud_test_001",
        incident_id="inc_svc_001",
        actor_type="SYSTEM",
        event_name="incident.created",
        actor_id="seed_demo",
        before_json=None,
        after_json={"status": "OPEN"},
    )

    assert isinstance(audit_log, AuditLog)
    assert audit_log.id == "aud_test_001"
    assert audit_log.incident_id == "inc_svc_001"
    assert audit_log.actor_type == "SYSTEM"
    assert audit_log.event_name == "incident.created"
    assert audit_log.actor_id == "seed_demo"
    assert audit_log.before_json is None
    assert audit_log.after_json == {"status": "OPEN"}
    assert session.added == [audit_log]


def test_append_audit_log_rejects_unknown_actor_type() -> None:
    session = _FakeSession()
    with pytest.raises(ValueError, match="actor_type"):
        audit_service.append_audit_log(
            session,
            audit_log_id="aud_bad_actor",
            incident_id="inc_svc_001",
            actor_type="ROBOT",
            event_name="incident.created",
        )
    assert session.added == []


def test_append_audit_log_rejects_empty_event_name() -> None:
    session = _FakeSession()
    with pytest.raises(ValueError, match="event_name"):
        audit_service.append_audit_log(
            session,
            audit_log_id="aud_bad_name",
            incident_id="inc_svc_001",
            actor_type="SYSTEM",
            event_name="",
        )
    assert session.added == []


def test_route_surface_matches_m2_8_expectation() -> None:
    """The M3.6b product surface is exactly:

    - GET  /ops/health                                       (M1 health)
    - POST /ops/incidents                                    (M2.2 create incident)
    - GET  /ops/incidents                                    (M2.3 list incidents)
    - GET  /ops/incidents/{incident_id}                      (M2.4 incident detail)
    - POST /ops/incidents/{incident_id}/events               (M2.5 append event)
    - POST /ops/incidents/{incident_id}/status-transition    (M2.6 status transition)
    - POST /ops/incidents/{incident_id}/human-decision       (M2.7 sign decision)
    - GET  /ops/incidents/{incident_id}/audit                (M2.8 audit timeline)
    - POST /ops/incidents/{incident_id}/run-recommendation   (M3.6b run recommendation)
    - POST /ops/incidents/{incident_id}/execute-action       (M5.4.2 execute action)
    - POST /ops/incidents/{incident_id}/record-outcome       (M5.5.2 record outcome)

    FastAPI's built-in `/docs`, `/redoc`, `/openapi.json`, and
    `/docs/oauth2-redirect` routes are filtered out — they are framework
    affordances, not product surface.
    """
    business_methods = {"GET", "POST", "PUT", "PATCH", "DELETE"}
    framework_paths = {
        "/docs",
        "/redoc",
        "/openapi.json",
        "/docs/oauth2-redirect",
    }
    paths_methods: set[tuple[str, str]] = set()
    for route in app.routes:
        if isinstance(route, Route):
            if route.path in framework_paths:
                continue
            for method in route.methods or set():
                if method in business_methods:
                    paths_methods.add((route.path, method))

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
    assert paths_methods == expected, (
        "Product route surface (M2.8 + M3.6b + M5.4.2 + M5.5.2 + M6.2) "
        f"must be exactly {sorted(expected)}; saw: {sorted(paths_methods)}"
    )

    # No PUT / PATCH / DELETE anywhere.
    forbidden = {"PUT", "PATCH", "DELETE"}
    illegal: set[tuple[str, str]] = set()
    for route in app.routes:
        if isinstance(route, Route):
            for method in route.methods or set():
                if method in forbidden:
                    illegal.add((route.path, method))
    assert not illegal, (
        f"backend_ops must not register PUT/PATCH/DELETE; saw: {sorted(illegal)}"
    )
