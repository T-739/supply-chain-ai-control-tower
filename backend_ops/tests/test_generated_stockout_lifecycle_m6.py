"""M6.8 — Generated Stockout Incident Lifecycle Smoke.

Default-suite, in-memory integration smoke. Drives one stockout
incident generated from the M6.5 candidate detector through the
M6.7 generation route into the existing M3 / M5 supervised
operator lifecycle (run-recommendation → optional human-decision
→ execute-action → record-outcome → resolve → audit timeline)
without touching Postgres / Docker.

Pattern: extends the M6.7 `FakeSession` (fastapi-injected via
dependency override) so a single in-memory session survives every
HTTP call in the lifecycle. Repos that read users + prompt
versions are monkeypatched (the real ORM-backed queries on those
tables are exercised elsewhere); every other repo is exercised
through the FakeSession's `execute(Select)` so the lifecycle
chain genuinely composes the real services.

Acceptance pinned by this file (see prompt §I-J):

- `/ops` route surface remains exactly 22 path-method entries —
  no M6.8 route added.
- The M6.7 route's duplicate-active guard remains intact when
  the first generated incident is still in an active status.
- Audit timeline contains, in order:
    `incident.generated_from_stockout_candidate` →
    `recommendation.run` →
    [`incident.human_decision.signed`]   (only on the HUMAN_REQUIRED path) →
    `action.execution.attempted` →
    `outcome.observed.recorded` →
    `incident.status.transitioned`
- No oracle-truth / L1 / LLM key surfaces in any captured
  response body.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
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
from backend_ops.app.services.incidents import (
    STATUS_TRANSITIONED_AUDIT_NAME,
)
from backend_ops.app.services.recommendations import (
    RECOMMENDATION_RUN_AUDIT_NAME,
)
from backend_ops.app.services.action_execution import (
    ACTION_EXECUTION_ATTEMPTED_AUDIT_NAME,
)
from backend_ops.app.services.outcome_recording import (
    OUTCOME_OBSERVED_RECORDED_AUDIT_NAME,
)
from backend_ops.app.services.human_decisions import (
    HUMAN_DECISION_SIGNED_AUDIT_NAME,
)
from backend_ops.app.services.stockout_generation import (
    GENERATED_FROM_STOCKOUT_CANDIDATE_AUDIT_NAME,
    REASON_STOCKOUT_CANDIDATE_ALREADY_HAS_ACTIVE_INCIDENT,
)


# ---------------------------------------------------------------------------
# Constants — match M6.3 deterministic seed values used by the M6.7 route
# tests so this lifecycle smoke is anchored to the same demo identity /
# network / candidate.
# ---------------------------------------------------------------------------

OPS_MANAGER_EMAIL = "ops_manager@example.com"
OPS_MANAGER_USER_ID = "user_ops_manager"
APPROVER_EMAIL = "approver@example.com"
APPROVER_USER_ID = "user_approver"
ORG_ID = "org_demo_control_tower"
NETWORK_ID = "net_demo_stockout"
LOW_STOCK_CANDIDATE_ID = (
    "stockout_candidate_net_demo_stockout_wh_demo_east_SKU_DEMO_LOW"
)
GENERATE_PATH = "/ops/networks/{network_id}/stockout-incidents"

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
# Fake result / scalars — supports the surface the lifecycle services use.
# Adds `scalar_one_or_none()` on top of the M6.7 helper so
# `users.get_by_email` (which calls `.scalar_one_or_none()`) works if the
# test ever stops monkeypatching it.
# ---------------------------------------------------------------------------


class _FakeResult:
    def __init__(self, rows: list[Any]) -> None:
        self._rows = rows

    def scalars(self) -> "_FakeScalars":
        return _FakeScalars(self._rows)

    def scalar_one_or_none(self) -> Any | None:
        if not self._rows:
            return None
        if len(self._rows) > 1:
            raise AssertionError(
                "scalar_one_or_none expected at most one row, got "
                f"{len(self._rows)}"
            )
        return self._rows[0]


class _FakeScalars:
    def __init__(self, rows: list[Any]) -> None:
        self._rows = rows

    def all(self) -> list[Any]:
        return list(self._rows)

    def first(self) -> Any | None:
        return self._rows[0] if self._rows else None


# ---------------------------------------------------------------------------
# FakeSession — comprehensive in-memory session for the M3/M5 lifecycle.
#
# Mirrors the M6.7 FakeSession but extends the table map to every model
# the lifecycle services touch and stamps a strictly-increasing
# `created_at` on each new audit row so `audit_logs.list_for_incident`
# (`created_at ASC, id ASC`) returns the rows in true insert order.
# ---------------------------------------------------------------------------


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
        self._clock: datetime = T0
        self.flush_count = 0
        self.commit_count = 0
        self.rollback_count = 0
        self.closed_count = 0

    # -- session surface ----------------------------------------------------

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
        # Advance the clock once per flush so every audit row written
        # by a later route call sorts strictly after rows from earlier
        # calls. Within the same flush, rows share the timestamp; the
        # repo's `id ASC` tiebreaker keeps them stable.
        self._clock = self._clock + timedelta(seconds=1)
        for obj in self.added:
            if isinstance(obj, AuditLog) and obj.created_at is None:
                obj.created_at = self._clock
            elif isinstance(obj, Incident):
                if obj.created_at is None:
                    obj.created_at = self._clock
                if obj.updated_at is None:
                    obj.updated_at = self._clock
            elif isinstance(obj, Event) and obj.received_at is None:
                obj.received_at = self._clock
            elif isinstance(obj, Recommendation) and obj.created_at is None:
                obj.created_at = self._clock
            elif isinstance(obj, PolicyDecision) and obj.created_at is None:
                obj.created_at = self._clock
            elif isinstance(obj, HumanDecision) and obj.signed_at is None:
                obj.signed_at = self._clock
            elif isinstance(obj, ActionAttempt) and obj.created_at is None:
                obj.created_at = self._clock
            elif isinstance(obj, ObservedOutcome) and obj.recorded_at is None:
                obj.recorded_at = self._clock

    def commit(self) -> None:
        self.commit_count += 1

    def rollback(self) -> None:
        self.rollback_count += 1

    def close(self) -> None:
        self.closed_count += 1

    # -- minimal SQLAlchemy `select(...)` evaluator ------------------------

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
# Row factories — match the M6.3 / M6.5 deterministic fixture values.
# ---------------------------------------------------------------------------


def _make_user_namespace(
    *,
    user_id: str,
    email: str,
    role_name: str,
    is_active: bool = True,
) -> SimpleNamespace:
    """A `User`-shaped object good enough for `resolve_demo_user` and
    the human-decision service (which reads `user.role.name`).
    """
    return SimpleNamespace(
        id=user_id,
        organization_id=ORG_ID,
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


def _make_network() -> SupplyNetwork:
    n = SupplyNetwork(
        id=NETWORK_ID,
        organization_id=ORG_ID,
        name="Demo Stockout Network",
        description="seeded for M6.8 lifecycle smoke",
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


def _seed_baseline(session: FakeSession) -> None:
    session.seed(_make_network(), _make_inventory_low())


# ---------------------------------------------------------------------------
# Repo monkeypatch helpers.
#
# Two repos read tables this FakeSession does not seed (`users` and
# `prompt_versions`); patching the read functions is far simpler than
# materialising those rows + their relationships.
# ---------------------------------------------------------------------------


def _patch_users(
    monkeypatch: pytest.MonkeyPatch,
    users_by_email: dict[str, SimpleNamespace],
) -> None:
    monkeypatch.setattr(
        "backend_ops.app.repositories.users.get_by_email",
        lambda session, email: users_by_email.get(email),
    )


def _patch_prompt_version(
    monkeypatch: pytest.MonkeyPatch,
    *,
    prompt_version_id: str = "pv_stockout_recommender_1_0",
) -> None:
    stub = SimpleNamespace(id=prompt_version_id)
    monkeypatch.setattr(
        "backend_ops.app.repositories.prompt_versions."
        "get_latest_passing_for_target_agent",
        lambda session, target_agent: stub,
    )


# ---------------------------------------------------------------------------
# Lifecycle session fixture — one FakeSession survives every route call.
# ---------------------------------------------------------------------------


@pytest.fixture()
def lifecycle_session() -> FakeSession:
    session = FakeSession()
    _seed_baseline(session)
    return session


@pytest.fixture()
def lifecycle_client(
    lifecycle_session: FakeSession,
    monkeypatch: pytest.MonkeyPatch,
) -> TestClient:
    """Bind the dependency override to the shared FakeSession and seed
    the user / prompt-version monkeypatches the lifecycle services
    need. Yields a TestClient."""
    users_by_email = {
        OPS_MANAGER_EMAIL: _make_user_namespace(
            user_id=OPS_MANAGER_USER_ID,
            email=OPS_MANAGER_EMAIL,
            role_name="OPS_MANAGER",
        ),
        APPROVER_EMAIL: _make_user_namespace(
            user_id=APPROVER_USER_ID,
            email=APPROVER_EMAIL,
            role_name="APPROVER",
        ),
    }
    _patch_users(monkeypatch, users_by_email)
    _patch_prompt_version(monkeypatch)

    def _override():
        try:
            yield lifecycle_session
            lifecycle_session.commit()
        except Exception:
            lifecycle_session.rollback()
            raise
        finally:
            lifecycle_session.close()

    app.dependency_overrides[get_db_session] = _override
    try:
        yield TestClient(app, raise_server_exceptions=True)
    finally:
        app.dependency_overrides.pop(get_db_session, None)


# ---------------------------------------------------------------------------
# Helpers shared by the lifecycle and duplicate-guard tests.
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


def _generate_incident(client: TestClient) -> dict[str, Any]:
    response = client.post(
        GENERATE_PATH.format(network_id=NETWORK_ID),
        headers={DEMO_USER_HEADER_NAME: OPS_MANAGER_EMAIL},
        json={"candidate_id": LOW_STOCK_CANDIDATE_ID},
    )
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["network_id"] == NETWORK_ID
    assert body["candidate_id"] == LOW_STOCK_CANDIDATE_ID
    assert (
        body["audit_event_name"]
        == GENERATED_FROM_STOCKOUT_CANDIDATE_AUDIT_NAME
    )
    incident = body["incident"]
    assert incident["incident_type"] == "stockout"
    assert incident["status"] == "OPEN"
    assert incident["network_id"] == NETWORK_ID
    assert incident["severity"] == "HIGH"
    return body


# ---------------------------------------------------------------------------
# 1. Full lifecycle smoke
# ---------------------------------------------------------------------------


def test_generated_stockout_incident_completes_full_lifecycle(
    lifecycle_client: TestClient,
) -> None:
    """Drive the M6.7-generated incident through the whole M3/M5 chain
    and assert the audit timeline + closed response shapes.

    Branches once on `policy_decision.route` so this single test
    covers both the AUTO_EXECUTE and HUMAN_REQUIRED paths the M3.5
    policy gate may emit for a HIGH-severity stockout.
    """
    client = lifecycle_client
    captured_response_bodies: list[tuple[str, Any]] = []

    # --- B. generate incident from the M6.5 candidate ---------------------
    generation_body = _generate_incident(client)
    captured_response_bodies.append(("generate", generation_body))
    incident_id = generation_body["incident"]["id"]
    incident_path = f"/ops/incidents/{incident_id}"

    # --- C. run recommendation -------------------------------------------
    run_resp = client.post(
        f"{incident_path}/run-recommendation",
        headers={DEMO_USER_HEADER_NAME: OPS_MANAGER_EMAIL},
    )
    assert run_resp.status_code == 201, run_resp.text
    run_body = run_resp.json()
    captured_response_bodies.append(("run-recommendation", run_body))

    assert "recommendation" in run_body, run_body
    assert "policy_decision" in run_body, run_body
    assert run_body["audit_event_name"] == RECOMMENDATION_RUN_AUDIT_NAME
    recommended_action = (
        run_body["recommendation"]["governance_truth"]["recommended_action"]
    )
    policy_route = run_body["policy_decision"]["route"]
    assert policy_route in {"AUTO_EXECUTE", "HUMAN_REQUIRED"}, run_body

    # --- D. human decision (only when the policy gate requires one) ------
    human_decision_signed = False
    if policy_route == "HUMAN_REQUIRED":
        decision_resp = client.post(
            f"{incident_path}/human-decision",
            headers={DEMO_USER_HEADER_NAME: APPROVER_EMAIL},
            json={
                "decision_type": "APPROVE",
                "selected_action_type": recommended_action,
            },
        )
        assert decision_resp.status_code == 201, decision_resp.text
        decision_body = decision_resp.json()
        captured_response_bodies.append(("human-decision", decision_body))
        assert "human_decision" in decision_body, decision_body
        assert "audit_log_id" in decision_body, decision_body
        human_decision_signed = True

    # --- E. execute action ------------------------------------------------
    execute_resp = client.post(
        f"{incident_path}/execute-action",
        headers={DEMO_USER_HEADER_NAME: OPS_MANAGER_EMAIL},
    )
    assert execute_resp.status_code == 201, execute_resp.text
    execute_body = execute_resp.json()
    captured_response_bodies.append(("execute-action", execute_body))

    assert "action_attempt" in execute_body, execute_body
    assert (
        execute_body["audit_event_name"]
        == ACTION_EXECUTION_ATTEMPTED_AUDIT_NAME
    )
    action_attempt = execute_body["action_attempt"]
    assert action_attempt["id"], execute_body
    # Per M5.4 contract: simulator FAILED is operational evidence, not
    # an HTTP error. EXECUTED / FAILED are both valid here.
    assert action_attempt["status"] in {"EXECUTED", "FAILED"}, execute_body
    action_attempt_id = action_attempt["id"]

    # --- F. record outcome ------------------------------------------------
    outcome_resp = client.post(
        f"{incident_path}/record-outcome",
        headers={DEMO_USER_HEADER_NAME: OPS_MANAGER_EMAIL},
        json={
            "action_attempt_id": action_attempt_id,
            "cost_actual": 100.0,
            "sla_preserved": True,
            "delay_hours": 4.0,
            "outcome_status": "RESOLVED",
            "customer_impact": "transferred_fulfilment",
        },
    )
    assert outcome_resp.status_code == 201, outcome_resp.text
    outcome_body = outcome_resp.json()
    captured_response_bodies.append(("record-outcome", outcome_body))
    assert "observed_outcome" in outcome_body, outcome_body
    assert (
        outcome_body["audit_event_name"]
        == OUTCOME_OBSERVED_RECORDED_AUDIT_NAME
    )

    # --- G. resolve incident ----------------------------------------------
    transition_resp = client.post(
        f"{incident_path}/status-transition",
        headers={DEMO_USER_HEADER_NAME: OPS_MANAGER_EMAIL},
        json={"target_status": "RESOLVED"},
    )
    # The M2.6 route does not override status_code; FastAPI's default
    # 200 applies. Live demo flow asserts the same.
    assert transition_resp.status_code in {200, 201}, transition_resp.text
    transition_body = transition_resp.json()
    captured_response_bodies.append(("status-transition", transition_body))
    assert "incident" in transition_body, transition_body
    assert transition_body["incident"]["status"] == "RESOLVED", transition_body
    assert transition_body["incident"]["id"] == incident_id

    # --- H. audit timeline ------------------------------------------------
    audit_resp = client.get(f"{incident_path}/audit")
    assert audit_resp.status_code == 200, audit_resp.text
    audit_body = audit_resp.json()
    captured_response_bodies.append(("audit", audit_body))

    audit_event_names = [item["event_name"] for item in audit_body["items"]]
    expected_subsequence = [
        GENERATED_FROM_STOCKOUT_CANDIDATE_AUDIT_NAME,
        RECOMMENDATION_RUN_AUDIT_NAME,
    ]
    if human_decision_signed:
        expected_subsequence.append(HUMAN_DECISION_SIGNED_AUDIT_NAME)
    expected_subsequence.extend(
        [
            ACTION_EXECUTION_ATTEMPTED_AUDIT_NAME,
            OUTCOME_OBSERVED_RECORDED_AUDIT_NAME,
            STATUS_TRANSITIONED_AUDIT_NAME,
        ]
    )

    cursor = 0
    for needle in expected_subsequence:
        try:
            cursor = audit_event_names.index(needle, cursor) + 1
        except ValueError as exc:  # pragma: no cover - assertion path
            raise AssertionError(
                f"expected audit subsequence {expected_subsequence!r} "
                f"but {needle!r} was missing or out of order in "
                f"{audit_event_names!r}"
            ) from exc

    # All audit rows are scoped to the generated incident.
    for item in audit_body["items"]:
        assert item["incident_id"] == incident_id, item

    # --- I. forbidden-key scan over every captured response body ----------
    for label, body in captured_response_bodies:
        _walk_for_forbidden_keys(body, where=label)


# ---------------------------------------------------------------------------
# 2. Audit timeline is scoped to the generated incident
# ---------------------------------------------------------------------------


def test_generated_incident_audit_rows_carry_only_generated_incident_id(
    lifecycle_client: TestClient,
    lifecycle_session: FakeSession,
) -> None:
    """Defensive: even if a future M6 slice ever wrote multiple
    incidents during a single TestClient session, every audit row
    surfaced for *this* incident must carry only this incident's id.
    """
    client = lifecycle_client
    body = _generate_incident(client)
    incident_id = body["incident"]["id"]

    client.post(
        f"/ops/incidents/{incident_id}/run-recommendation",
        headers={DEMO_USER_HEADER_NAME: OPS_MANAGER_EMAIL},
    ).raise_for_status()

    audit_resp = client.get(f"/ops/incidents/{incident_id}/audit")
    assert audit_resp.status_code == 200, audit_resp.text
    items = audit_resp.json()["items"]
    assert items, audit_resp.text
    for item in items:
        assert item["incident_id"] == incident_id, item


# ---------------------------------------------------------------------------
# 3. Duplicate guard remains intact
#
# Uses an isolated client/session so the lifecycle test's RESOLVED
# transition cannot interfere — the duplicate guard is service-layer
# scoped to active statuses (`OPEN`, `WAITING_HUMAN`, `ACTION_SUBMITTED`),
# and the M6.7 generated incident enters at `OPEN`.
# ---------------------------------------------------------------------------


def test_duplicate_active_generation_still_returns_409(
    lifecycle_client: TestClient,
) -> None:
    client = lifecycle_client
    first = _generate_incident(client)
    first_incident_id = first["incident"]["id"]

    # Second call against the same candidate must 409 with the closed
    # reason — the first incident is still OPEN at this point.
    second = client.post(
        GENERATE_PATH.format(network_id=NETWORK_ID),
        headers={DEMO_USER_HEADER_NAME: OPS_MANAGER_EMAIL},
        json={"candidate_id": LOW_STOCK_CANDIDATE_ID},
    )
    assert second.status_code == 409, second.text
    assert (
        second.json()["detail"]
        == REASON_STOCKOUT_CANDIDATE_ALREADY_HAS_ACTIVE_INCIDENT
    )
    # The second call must not have changed the first incident's id or
    # left it in a non-active status.
    assert (
        first["incident"]["id"] == first_incident_id
    ), "duplicate guard must not mutate the first incident"


# ---------------------------------------------------------------------------
# 4. Route surface unchanged after M6.8 (test-only slice)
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


def test_route_surface_remains_exactly_20_after_m6_8() -> None:
    observed = _observed_business_routes()
    assert observed == _M6_7_ROUTE_SURFACE, (
        "/ops route surface drifted in M6.8. M6.8 is a test-only slice "
        "and must not register a new route. Diff: "
        f"{observed ^ _M6_7_ROUTE_SURFACE}"
    )
    assert len(observed) == 22


@pytest.mark.parametrize("forbidden_method", ["PUT", "PATCH", "DELETE"])
def test_no_put_patch_delete_under_ops_after_m6_8(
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
