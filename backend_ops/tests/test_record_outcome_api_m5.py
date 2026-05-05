"""M5.5.2 — `POST /ops/incidents/{incident_id}/record-outcome` tests.

Mirrors the M5.4.2 API-test pattern (`test_execute_action_api_m5.py`):
hand-rolled in-memory `FakeSession` injected via FastAPI dependency
override, plus monkeypatched repositories for incidents / users /
action_attempts / observed_outcomes so the route exercises the
real M5.5.1 service against deterministic seeds without needing
Postgres.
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
from backend_ops.app.models.action_outcomes import (
    ActionAttempt,
    ObservedOutcome,
)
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


ROUTE_PATH_TEMPLATE = "/ops/incidents/{incident_id}/record-outcome"
SEED_USER_EMAIL = "ops_manager@example.com"
INCIDENT_ID = "inc_a"
ATTEMPT_ID = "act_001"
T0 = datetime(2026, 5, 4, 12, 0, 0, tzinfo=timezone.utc)


# --- Fake session ----------------------------------------------------------


class FakeSession:
    """In-memory `Session` substitute for the record-outcome route.

    Mirrors `test_execute_action_api_m5.FakeSession`. The service
    touches `session.add`, `session.get`, `session.flush`, and
    `session.execute(Select(...))` for the
    `observed_outcomes_repo.list_for_action_attempt` lookup. The
    route must NOT call `commit` / `rollback`: the FastAPI
    dependency owns transaction boundaries.
    """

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
            if isinstance(obj, AuditLog) and obj.created_at is None:
                obj.created_at = T0
            elif (
                isinstance(obj, ObservedOutcome)
                and obj.recorded_at is None
            ):
                obj.recorded_at = T0

    def commit(self) -> None:
        self.commit_count += 1

    def rollback(self) -> None:
        self.rollback_count += 1

    def close(self) -> None:
        self.closed = True

    def execute(self, stmt: Any) -> Any:
        from sqlalchemy.sql import Select

        assert isinstance(stmt, Select), (
            f"FakeSession only supports Select; got {type(stmt).__name__}"
        )
        entities = list(stmt.get_final_froms())
        assert len(entities) == 1
        table = entities[0]
        model = {
            "events": Event,
            "human_decisions": HumanDecision,
            "recommendations": Recommendation,
            "policy_decisions": PolicyDecision,
            "audit_logs": AuditLog,
            "incidents": Incident,
            "action_attempts": ActionAttempt,
            "observed_outcomes": ObservedOutcome,
        }[table.name]
        rows = [
            row
            for (cls, _pk), row in self._rows_by_pk.items()
            if cls is model and self._matches_where(row, stmt)
        ]
        rows = self._apply_order_by(rows, stmt)
        if stmt._limit_clause is not None:
            rows = rows[: int(stmt._limit_clause.value)]

        class _Result:
            def __init__(self, rows_: list[Any]) -> None:
                self._rows = rows_

            def scalars(self) -> "_Scalars":
                return _Scalars(self._rows)

        class _Scalars:
            def __init__(self, rows_: list[Any]) -> None:
                self._rows = rows_

            def all(self) -> list[Any]:
                return list(self._rows)

            def first(self) -> Any | None:
                return self._rows[0] if self._rows else None

        return _Result(rows)

    @staticmethod
    def _matches_where(row: Any, stmt: Any) -> bool:
        from sqlalchemy.sql.elements import BinaryExpression
        from sqlalchemy.sql.operators import eq

        where = stmt.whereclause
        if where is None:
            return True
        if not isinstance(where, BinaryExpression) or where.operator is not eq:
            raise AssertionError(
                f"FakeSession only supports a single equality predicate; "
                f"got {where!r}"
            )
        column = where.left
        value = where.right.value
        return getattr(row, column.key) == value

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


# --- Row factories --------------------------------------------------------


def _make_user(
    *,
    user_id: str = "user_ops_manager",
    email: str = SEED_USER_EMAIL,
    role_name: str = "OPS_MANAGER",
    is_active: bool = True,
) -> SimpleNamespace:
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


def _make_incident(*, incident_id: str = INCIDENT_ID, status: str = "OPEN") -> Incident:
    inc = Incident(
        id=incident_id,
        organization_id="org_demo_control_tower",
        title=f"Stockout {incident_id}",
        incident_type="stockout",
        severity="MEDIUM",
        status=status,
    )
    inc.created_at = T0
    inc.updated_at = T0
    return inc


def _make_attempt(
    *,
    attempt_id: str = ATTEMPT_ID,
    incident_id: str = INCIDENT_ID,
    action_type: str = "TRANSFER",
    status: str = "EXECUTED",
) -> ActionAttempt:
    return ActionAttempt(
        id=attempt_id,
        incident_id=incident_id,
        action_type=action_type,
        status=status,
        request_payload_json={"action_type": action_type},
        response_payload_json={"executed": True},
        completed_at=T0,
        created_at=T0,
    )


def _patch_user(
    monkeypatch: pytest.MonkeyPatch, user: User | None
) -> None:
    monkeypatch.setattr(
        "backend_ops.app.repositories.users.get_by_email",
        lambda session, email: user if email == SEED_USER_EMAIL else None,
    )


def _patch_incident(
    monkeypatch: pytest.MonkeyPatch,
    incident: Incident | None,
    *,
    incident_id: str = INCIDENT_ID,
) -> None:
    monkeypatch.setattr(
        "backend_ops.app.repositories.incidents.get_by_id",
        lambda session, ident: (
            incident if incident is not None and ident == incident_id else None
        ),
    )


def _seed(
    fake_session_holder: dict,
    monkeypatch: pytest.MonkeyPatch,
    *,
    incident: Incident | None = None,
    attempt: ActionAttempt | None = None,
    existing_outcome: ObservedOutcome | None = None,
    user: User | None = None,
) -> dict:
    """Wire the repos for the route. We seed the FakeSession with
    the action_attempt + any existing outcome (so
    `action_attempts_repo.get_by_id` and the
    `observed_outcomes_repo.list_for_action_attempt` lookup find
    them through `session.get` / `session.execute`).
    """
    inc = incident or _make_incident()
    att = attempt or _make_attempt()
    seeded_user = user or _make_user()

    _patch_user(monkeypatch, seeded_user)
    _patch_incident(monkeypatch, inc)

    # Seed the FakeSession created by the dependency override.
    # The override fixture creates the session lazily on first
    # request; we need it now, so pre-create one and hand it
    # back through the holder.
    session = FakeSession()
    session.seed(att)
    if existing_outcome is not None:
        session.seed(existing_outcome)

    def _override():
        fake_session_holder["session"] = session
        try:
            yield session
            session.commit()
        except Exception:
            session.rollback()
            raise
        finally:
            session.close()

    app.dependency_overrides[get_db_session] = _override

    return {
        "incident": inc,
        "attempt": att,
        "user": seeded_user,
        "session": session,
    }


def _post_record(
    client: TestClient,
    *,
    incident_id: str = INCIDENT_ID,
    body: dict[str, Any] | None = None,
    headers: dict | None = None,
):
    full_headers = {DEMO_USER_HEADER_NAME: SEED_USER_EMAIL}
    if headers is not None:
        full_headers = headers
    return client.post(
        ROUTE_PATH_TEMPLATE.format(incident_id=incident_id),
        json=body if body is not None else _valid_body(),
        headers=full_headers,
    )


def _valid_body(**overrides: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "action_attempt_id": ATTEMPT_ID,
        "cost_actual": 100.0,
        "sla_preserved": True,
        "delay_hours": 4.0,
        "outcome_status": "RESOLVED",
        "customer_impact": "transferred_fulfilment",
    }
    base.update(overrides)
    return base


def _by_type(session: FakeSession, cls: type) -> list[Any]:
    return [obj for obj in session.added if isinstance(obj, cls)]


# --- Route registration ---------------------------------------------------


def test_record_outcome_route_is_registered() -> None:
    paths_methods = {
        (route.path, m)
        for route in app.routes
        if isinstance(route, Route)
        for m in (route.methods or set())
    }
    assert (
        "/ops/incidents/{incident_id}/record-outcome",
        "POST",
    ) in paths_methods


# --- 1-3. Demo identity --------------------------------------------------


def test_missing_demo_identity_returns_401(
    client: TestClient,
    fake_session_holder: dict,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _seed(fake_session_holder, monkeypatch)
    response = client.post(
        ROUTE_PATH_TEMPLATE.format(incident_id=INCIDENT_ID),
        json=_valid_body(),
        headers={},
    )
    assert response.status_code == 401


def test_unknown_demo_identity_returns_401(
    client: TestClient,
    fake_session_holder: dict,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _seed(fake_session_holder, monkeypatch)
    response = _post_record(
        client,
        headers={DEMO_USER_HEADER_NAME: "stranger@example.com"},
    )
    assert response.status_code == 401


def test_inactive_demo_identity_returns_401(
    client: TestClient,
    fake_session_holder: dict,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    inactive = _make_user(is_active=False)
    _seed(fake_session_holder, monkeypatch, user=inactive)
    response = _post_record(client)
    assert response.status_code == 401


# --- 4. Missing incident → 404 ------------------------------------------


def test_missing_incident_returns_404(
    client: TestClient,
    fake_session_holder: dict,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _patch_user(monkeypatch, _make_user())
    _patch_incident(monkeypatch, None)
    session = FakeSession()

    def _override():
        fake_session_holder["session"] = session
        try:
            yield session
            session.commit()
        except Exception:
            session.rollback()
            raise
        finally:
            session.close()

    app.dependency_overrides[get_db_session] = _override

    response = _post_record(client)
    assert response.status_code == 404
    assert _by_type(session, ObservedOutcome) == []
    assert _by_type(session, AuditLog) == []


# --- 5. Missing action_attempt → 404 ------------------------------------


def test_missing_action_attempt_returns_404(
    client: TestClient,
    fake_session_holder: dict,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _patch_user(monkeypatch, _make_user())
    _patch_incident(monkeypatch, _make_incident())
    session = FakeSession()  # NO action_attempt seeded

    def _override():
        fake_session_holder["session"] = session
        try:
            yield session
            session.commit()
        except Exception:
            session.rollback()
            raise
        finally:
            session.close()

    app.dependency_overrides[get_db_session] = _override

    response = _post_record(client)
    assert response.status_code == 404
    assert _by_type(session, ObservedOutcome) == []
    assert _by_type(session, AuditLog) == []


# --- 6. Incident / attempt mismatch → 409 ------------------------------


def test_incident_attempt_mismatch_returns_409_and_writes_nothing(
    client: TestClient,
    fake_session_holder: dict,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    foreign_attempt = _make_attempt(
        attempt_id="act_foreign",
        incident_id="inc_someone_else",
    )
    seeds = _seed(
        fake_session_holder, monkeypatch, attempt=foreign_attempt
    )
    response = _post_record(
        client,
        body=_valid_body(action_attempt_id="act_foreign"),
    )
    assert response.status_code == 409
    assert "OUTCOME_INCIDENT_MISMATCH" in response.json()["detail"]
    session = seeds["session"]
    assert _by_type(session, ObservedOutcome) == []
    assert _by_type(session, AuditLog) == []


# --- 7-9. Validation: schema-layer 422 ---------------------------------


@pytest.mark.parametrize("bad_field,bad_value", [
    ("cost_actual", -1.0),
    ("delay_hours", -0.5),
    ("outcome_status", ""),
    ("outcome_status", "   "),
])
def test_invalid_request_body_returns_422_and_writes_nothing(
    client: TestClient,
    fake_session_holder: dict,
    monkeypatch: pytest.MonkeyPatch,
    bad_field: str,
    bad_value: Any,
) -> None:
    seeds = _seed(fake_session_holder, monkeypatch)
    response = _post_record(
        client,
        body=_valid_body(**{bad_field: bad_value}),
    )
    assert response.status_code == 422
    session = seeds["session"]
    assert _by_type(session, ObservedOutcome) == []
    assert _by_type(session, AuditLog) == []


@pytest.mark.parametrize(
    "extra_key",
    [
        "chain_of_thought",
        "oracle_truth_id",
        "case_id",
        "evaluation_id",
        "llm_call_log_id",
        "prompt",
        "llm_response",
    ],
)
def test_extra_field_in_request_body_returns_422(
    client: TestClient,
    fake_session_holder: dict,
    monkeypatch: pytest.MonkeyPatch,
    extra_key: str,
) -> None:
    """`extra="forbid"` rejects stray fields like `chain_of_thought`,
    `oracle_truth_id`, `evaluation_id`, etc. at the schema layer."""
    seeds = _seed(fake_session_holder, monkeypatch)
    response = _post_record(
        client,
        body={**_valid_body(), extra_key: "leaked"},
    )
    assert response.status_code == 422
    session = seeds["session"]
    assert _by_type(session, ObservedOutcome) == []
    assert _by_type(session, AuditLog) == []


# --- 10. Non-terminal action_attempt status → 409 ----------------------


def test_non_terminal_attempt_status_returns_409_and_writes_nothing(
    client: TestClient,
    fake_session_holder: dict,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seeds = _seed(
        fake_session_holder,
        monkeypatch,
        attempt=_make_attempt(status="PENDING"),
    )
    response = _post_record(client)
    assert response.status_code == 409
    assert "OUTCOME_ATTEMPT_NOT_TERMINAL" in response.json()["detail"]
    session = seeds["session"]
    assert _by_type(session, ObservedOutcome) == []
    assert _by_type(session, AuditLog) == []


# --- 11. Duplicate outcome → 409 ---------------------------------------


def test_duplicate_observed_outcome_returns_409_and_writes_nothing(
    client: TestClient,
    fake_session_holder: dict,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    existing = ObservedOutcome(
        id="out_existing",
        incident_id=INCIDENT_ID,
        action_attempt_id=ATTEMPT_ID,
        cost_actual=10.0,
        sla_preserved=True,
        delay_hours=1.0,
        customer_impact=None,
        outcome_status="RESOLVED",
        recorded_at=T0,
    )
    seeds = _seed(
        fake_session_holder, monkeypatch, existing_outcome=existing
    )
    response = _post_record(client)
    assert response.status_code == 409
    assert "OUTCOME_ALREADY_RECORDED" in response.json()["detail"]
    session = seeds["session"]
    # No new rows on the duplicate path.
    assert _by_type(session, ObservedOutcome) == []
    assert _by_type(session, AuditLog) == []


# --- 12-14. Valid path → 201 + one outcome + one audit ----------------


def test_valid_request_returns_201(
    client: TestClient,
    fake_session_holder: dict,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _seed(fake_session_holder, monkeypatch)
    response = _post_record(client)
    assert response.status_code == 201, response.text


def test_valid_request_writes_exactly_one_observed_outcome_and_audit(
    client: TestClient,
    fake_session_holder: dict,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seeds = _seed(fake_session_holder, monkeypatch)
    response = _post_record(client)
    assert response.status_code == 201, response.text
    session = seeds["session"]
    outcomes = _by_type(session, ObservedOutcome)
    audits = _by_type(session, AuditLog)
    assert len(outcomes) == 1
    assert len(audits) == 1
    outcome = outcomes[0]
    assert outcome.incident_id == INCIDENT_ID
    assert outcome.action_attempt_id == ATTEMPT_ID
    assert outcome.cost_actual == 100.0
    assert outcome.sla_preserved is True
    assert outcome.delay_hours == 4.0
    assert outcome.outcome_status == "RESOLVED"
    assert outcome.customer_impact == "transferred_fulfilment"


# --- 15-16. Audit row ------------------------------------------------


def test_audit_event_name_is_outcome_observed_recorded(
    client: TestClient,
    fake_session_holder: dict,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seeds = _seed(fake_session_holder, monkeypatch)
    response = _post_record(client)
    assert response.status_code == 201
    audit = _by_type(seeds["session"], AuditLog)[0]
    assert audit.event_name == "outcome.observed.recorded"


def test_audit_after_json_carries_required_fields(
    client: TestClient,
    fake_session_holder: dict,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seeds = _seed(fake_session_holder, monkeypatch)
    response = _post_record(client)
    assert response.status_code == 201
    session = seeds["session"]
    audit = _by_type(session, AuditLog)[0]
    outcome = _by_type(session, ObservedOutcome)[0]
    after = audit.after_json
    assert after["incident_id"] == INCIDENT_ID
    assert after["action_attempt_id"] == ATTEMPT_ID
    assert after["observed_outcome_id"] == outcome.id
    assert after["cost_actual"] == 100.0
    assert after["sla_preserved"] is True
    assert after["delay_hours"] == 4.0
    assert after["customer_impact"] == "transferred_fulfilment"
    assert after["outcome_status"] == "RESOLVED"
    # Actor attribution from the demo header.
    assert audit.actor_type == "USER"
    assert audit.actor_id == seeds["user"].id


# --- 17. Response shape ----------------------------------------------


def test_response_contains_all_required_fields(
    client: TestClient,
    fake_session_holder: dict,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _seed(fake_session_holder, monkeypatch)
    body = _post_record(client).json()
    assert set(body.keys()) == {
        "observed_outcome",
        "audit_event_name",
        "audit_log_id",
    }
    assert body["audit_event_name"] == "outcome.observed.recorded"
    assert isinstance(body["audit_log_id"], str) and body["audit_log_id"]
    assert set(body["observed_outcome"].keys()) >= {
        "id",
        "incident_id",
        "action_attempt_id",
        "cost_actual",
        "sla_preserved",
        "delay_hours",
        "customer_impact",
        "outcome_status",
        "recorded_at",
    }


# --- 18. No forbidden / LLM-shaped fields in response ---------------


def test_response_contains_no_oracle_truth_or_llm_or_evaluation_keys(
    client: TestClient,
    fake_session_holder: dict,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _seed(fake_session_holder, monkeypatch)
    body = _post_record(client).json()

    forbidden = {
        "oracle_truth_id",
        "oracle_truth",
        "case_id",
        "evaluation_id",
        "llm_call_log_id",
        "llm_call_log",
        "chain_of_thought",
        "reasoning",
        "thought_process",
        "prompt",
        "llm_response",
        "completion",
    }

    def _walk_keys(obj: Any) -> set[str]:
        keys: set[str] = set()
        if isinstance(obj, dict):
            for k, v in obj.items():
                keys.add(str(k))
                keys |= _walk_keys(v)
        elif isinstance(obj, list):
            for item in obj:
                keys |= _walk_keys(item)
        return keys

    seen = _walk_keys(body)
    leak = seen & forbidden
    assert not leak, f"forbidden keys present in response: {leak}"


# --- 19. Incident status remains unchanged --------------------------


def test_incident_status_remains_unchanged(
    client: TestClient,
    fake_session_holder: dict,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seeds = _seed(fake_session_holder, monkeypatch)
    incident: Incident = seeds["incident"]
    original_status = incident.status

    response = _post_record(client)
    assert response.status_code == 201

    assert incident.status == original_status


# --- 20. action_attempt remains unchanged ---------------------------


def test_action_attempt_remains_unchanged(
    client: TestClient,
    fake_session_holder: dict,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    attempt = _make_attempt()
    snapshot = {
        "status": attempt.status,
        "action_type": attempt.action_type,
        "request_payload_json": dict(attempt.request_payload_json),
        "response_payload_json": dict(attempt.response_payload_json),
        "completed_at": attempt.completed_at,
    }
    _seed(fake_session_holder, monkeypatch, attempt=attempt)
    response = _post_record(client)
    assert response.status_code == 201

    assert attempt.status == snapshot["status"]
    assert attempt.action_type == snapshot["action_type"]
    assert attempt.request_payload_json == snapshot["request_payload_json"]
    assert attempt.response_payload_json == snapshot["response_payload_json"]
    assert attempt.completed_at == snapshot["completed_at"]


# --- 22. Route surface -------------------------------------------


def test_ops_route_surface_has_exactly_twelve_routes_after_m5_5_2() -> None:
    """M5.5.2 historical pin — kept and extended to admit the M6.2
    supply-network routes so the surface invariant remains a single
    source of truth.
    """
    paths = {
        route.path
        for route in app.routes
        if isinstance(route, Route) and route.path.startswith("/ops")
    }
    expected = {
        "/ops/health",
        "/ops/incidents",
        "/ops/incidents/{incident_id}",
        "/ops/incidents/{incident_id}/events",
        "/ops/incidents/{incident_id}/status-transition",
        "/ops/incidents/{incident_id}/human-decision",
        "/ops/incidents/{incident_id}/audit",
        "/ops/incidents/{incident_id}/run-recommendation",
        "/ops/incidents/{incident_id}/execute-action",
        "/ops/incidents/{incident_id}/record-outcome",
        # M6.2 — top-level supply-network CRUD foundation. Adds two
        # path templates ("/ops/networks", "/ops/networks/{network_id}")
        # and three (path, method) entries:
        # - POST /ops/networks
        # - GET  /ops/networks
        # - GET  /ops/networks/{network_id}
        "/ops/networks",
        "/ops/networks/{network_id}",
        # M6.4 — top-level supply-network read-only child
        # resource list routes (warehouses / inventory /
        # suppliers / carriers / customer-zones).
        "/ops/networks/{network_id}/warehouses",
        "/ops/networks/{network_id}/inventory",
        "/ops/networks/{network_id}/suppliers",
        "/ops/networks/{network_id}/carriers",
        "/ops/networks/{network_id}/customer-zones",
        # M6.7 — operator-triggered stockout-incident generation
        # route. Wraps the M6.6 route-free service.
        "/ops/networks/{network_id}/stockout-incidents",
        "/ops/networks/{network_id}/stockout-candidates",
        "/ops/incidents/{incident_id}/export-bundle",
    }
    assert paths == expected
    method_paths = {
        (route.path, m)
        for route in app.routes
        if isinstance(route, Route) and route.path.startswith("/ops")
        for m in (route.methods or set())
        if m in {"GET", "POST", "PUT", "PATCH", "DELETE"}
    }
    assert len(method_paths) == 22, (
        f"expected exactly 22 (path, method) /ops routes after M7.3b "
        f"(M6.2 + M6.4 child read routes + M6.7 stockout-incidents + "
        f"M6.9 stockout-candidates + M7.3b export-bundle); "
        f"saw {len(method_paths)}: {sorted(method_paths)}"
    )


# --- 23. No PUT/PATCH/DELETE on /ops -----------------------------


@pytest.mark.parametrize("forbidden_method", ["PUT", "PATCH", "DELETE"])
def test_no_put_patch_delete_under_ops_after_m5_5_2(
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


# --- Duplicate happy path: first call succeeds, second 409 ---------


def test_first_call_succeeds_then_second_is_blocked(
    client: TestClient,
    fake_session_holder: dict,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seeds = _seed(fake_session_holder, monkeypatch)

    response_a = _post_record(client)
    assert response_a.status_code == 201, response_a.text
    session = seeds["session"]
    assert len(_by_type(session, ObservedOutcome)) == 1
    assert len(_by_type(session, AuditLog)) == 1

    response_b = _post_record(client)
    assert response_b.status_code == 409
    assert "OUTCOME_ALREADY_RECORDED" in response_b.json()["detail"]
    # Counts unchanged — the rejected duplicate does not write.
    assert len(_by_type(session, ObservedOutcome)) == 1
    assert len(_by_type(session, AuditLog)) == 1
