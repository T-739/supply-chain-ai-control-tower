"""M6.6 stockout-incident generation service tests.

Pure-Python — no live Postgres. Uses the M5 / M6.5 fake-session
pattern: a session double that supports `add` / `get` / `flush`
plus `execute(Select(...))` for the small set of repo queries the
service issues.

Coverage areas (mirroring the M6.6 prompt):

A. Successful generation
B. Candidate not found (and unknown network)
C. Duplicate guard
D. No extra writes
E. Transaction boundary
F. Route surface
G. Boundary
"""

from __future__ import annotations

import ast
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from sqlalchemy.sql import Select
from starlette.routing import Route

from backend_ops.app.core.exceptions import ConflictError, NotFoundError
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
from backend_ops.app.schemas.operations import IncidentRead
from backend_ops.app.schemas.stockout_candidates import (
    GeneratedStockoutIncidentRead,
)
from backend_ops.app.services.stockout_generation import (
    ACTIVE_INCIDENT_STATUSES,
    GENERATED_EVENT_SOURCE_TYPE,
    GENERATED_FROM_STOCKOUT_CANDIDATE_AUDIT_NAME,
    GENERATION_DETECTOR_VERSION,
    REASON_STOCKOUT_CANDIDATE_ALREADY_HAS_ACTIVE_INCIDENT,
    REASON_STOCKOUT_CANDIDATE_NOT_FOUND,
    STOCKOUT_CANDIDATE_DETECTED_EVENT_TYPE,
    GenerateStockoutIncidentResult,
    generate_stockout_incident_from_candidate,
)


T0 = datetime(2026, 5, 4, 12, 0, 0, tzinfo=timezone.utc)
NETWORK_ID = "net_demo_stockout"
ORG_ID = "org_demo_control_tower"
SEED_USER_ID = "user_ops_manager"
SEED_USER_EMAIL = "ops_manager@example.com"
LOW_STOCK_CANDIDATE_ID = (
    "stockout_candidate_net_demo_stockout_wh_demo_east_SKU_DEMO_LOW"
)

GENERATION_MODULE_PATH = (
    Path(__file__).resolve().parent.parent
    / "app"
    / "services"
    / "stockout_generation.py"
)


# ---------------------------------------------------------------------------
# Fake session — extends the M5/M6.5 pattern so the service can run
# its parent-existence + duplicate-guard reads against it.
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
    """Session stand-in for the M6.6 generation service.

    Implements `add` / `get` / `flush` plus the `execute(Select)`
    surface the existing repos use. Deliberately omits `commit` and
    `rollback`: the service must not call them — any attempt would
    raise `AttributeError` and fail the test.
    """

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

    # Test-side seeding ----------------------------------------------------

    def seed(self, *rows: Any) -> None:
        for row in rows:
            self._rows_by_pk[(type(row), row.id)] = row

    # Session surface ------------------------------------------------------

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

    def execute(self, stmt: Any) -> _FakeResult:
        assert isinstance(stmt, Select), (
            f"FakeSession only supports Select; got {type(stmt).__name__}"
        )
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

    # WHERE / ORDER BY support --------------------------------------------

    @staticmethod
    def _matches_where(row: Any, stmt: Any) -> bool:
        from sqlalchemy.sql.elements import BinaryExpression, BooleanClauseList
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
                raise AssertionError(
                    f"FakeSession only supports BinaryExpression "
                    f"predicates; got {clause!r}"
                )
            column = clause.left
            attr = column.key
            if clause.operator is eq:
                expected = clause.right.value
                if getattr(row, attr) != expected:
                    return False
            elif clause.operator is in_op:
                # `Column.in_((...))` — SQLAlchemy emits the right
                # side as either a single expanding `BindParameter`
                # whose `.value` is the literal sequence, or a
                # `ClauseList` of bind parameters depending on the
                # version. Handle both.
                right = clause.right
                if hasattr(right, "clauses"):
                    values = tuple(elem.value for elem in right.clauses)
                else:
                    values = tuple(right.value)
                if getattr(row, attr) not in values:
                    return False
            else:
                raise AssertionError(
                    f"FakeSession only supports eq / in_ predicates; "
                    f"got {clause.operator!r}"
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


# ---------------------------------------------------------------------------
# Row factories — match M6.3 deterministic fixture values
# ---------------------------------------------------------------------------


def _make_user(
    *,
    user_id: str = SEED_USER_ID,
    organization_id: str = ORG_ID,
) -> SimpleNamespace:
    return SimpleNamespace(
        id=user_id,
        organization_id=organization_id,
        role_id="role_ops_manager",
        email=SEED_USER_EMAIL,
        display_name="Ops Manager",
        is_active=True,
        role=SimpleNamespace(
            id="role_ops_manager", name="OPS_MANAGER", description=None
        ),
    )


def _make_network(*, network_id: str = NETWORK_ID) -> SupplyNetwork:
    network = SupplyNetwork(
        id=network_id,
        organization_id=ORG_ID,
        name="Demo Stockout Network",
        description="seeded for M6.6 tests",
        is_active=True,
    )
    network.created_at = T0
    network.updated_at = T0
    return network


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


def _make_existing_incident(
    *,
    incident_id: str,
    status: str,
    network_id: str = NETWORK_ID,
    organization_id: str = ORG_ID,
    created_offset_minutes: int = 0,
) -> Incident:
    inc = Incident(
        id=incident_id,
        organization_id=organization_id,
        network_id=network_id,
        title="seeded existing",
        incident_type="stockout",
        severity="MEDIUM",
        status=status,
    )
    inc.created_at = T0 + timedelta(minutes=created_offset_minutes)
    inc.updated_at = inc.created_at
    return inc


def _make_existing_event(
    *,
    event_id: str,
    incident_id: str,
    candidate_id: str = LOW_STOCK_CANDIDATE_ID,
    payload_extra: dict[str, Any] | None = None,
) -> Event:
    payload: dict[str, Any] = {"candidate_id": candidate_id}
    if payload_extra:
        payload.update(payload_extra)
    event = Event(
        id=event_id,
        incident_id=incident_id,
        event_type=STOCKOUT_CANDIDATE_DETECTED_EVENT_TYPE,
        source_type=GENERATED_EVENT_SOURCE_TYPE,
        payload_json=payload,
    )
    event.received_at = T0
    return event


def _seed_with_low_inventory() -> FakeSession:
    """Standard seed: one network + the M6.3 low-stock + healthy
    inventory rows."""
    session = FakeSession()
    session.seed(
        _make_network(),
        _make_inventory_low(),
        _make_inventory_healthy(),
    )
    return session


# ---------------------------------------------------------------------------
# A. Successful generation
# ---------------------------------------------------------------------------


def test_successful_generation_writes_incident_event_audit() -> None:
    session = _seed_with_low_inventory()
    user = _make_user()

    result = generate_stockout_incident_from_candidate(
        session,
        network_id=NETWORK_ID,
        candidate_id=LOW_STOCK_CANDIDATE_ID,
        actor_user=user,
    )

    assert isinstance(result, GenerateStockoutIncidentResult)

    incidents = [o for o in session.added if isinstance(o, Incident)]
    events = [o for o in session.added if isinstance(o, Event)]
    audits = [o for o in session.added if isinstance(o, AuditLog)]
    assert len(incidents) == 1
    assert len(events) == 1
    assert len(audits) == 1

    incident, event, audit = incidents[0], events[0], audits[0]

    # Incident shape.
    assert incident.incident_type == "stockout"
    assert incident.status == "OPEN"
    assert incident.severity == "HIGH"
    assert incident.organization_id == ORG_ID
    assert incident.network_id == NETWORK_ID
    assert "SKU_DEMO_LOW" in incident.title
    assert "wh_demo_east" in incident.title

    # Event shape.
    assert event.incident_id == incident.id
    assert event.event_type == STOCKOUT_CANDIDATE_DETECTED_EVENT_TYPE
    assert event.source_type == GENERATED_EVENT_SOURCE_TYPE
    assert event.payload_json["candidate_id"] == LOW_STOCK_CANDIDATE_ID
    assert event.payload_json["network_id"] == NETWORK_ID
    assert event.payload_json["warehouse_id"] == "wh_demo_east"
    assert event.payload_json["sku"] == "SKU_DEMO_LOW"
    assert event.payload_json["quantity_on_hand"] == 5.0
    assert event.payload_json["reorder_point"] == 20.0
    assert event.payload_json["safety_stock"] == 10.0
    assert event.payload_json["shortage_units"] == 15.0
    assert event.payload_json["severity_hint"] == "HIGH"
    assert (
        event.payload_json["reason_code"]
        == "INVENTORY_BELOW_REORDER_POINT"
    )
    assert (
        event.payload_json["detector_version"] == GENERATION_DETECTOR_VERSION
    )

    # Audit shape — incident-scoped, M6.2.0 generalized scope tuple.
    assert (
        audit.event_name == GENERATED_FROM_STOCKOUT_CANDIDATE_AUDIT_NAME
    )
    assert audit.incident_id == incident.id
    assert audit.entity_type == "INCIDENT"
    assert audit.entity_id == incident.id
    assert audit.actor_type == "USER"
    assert audit.actor_id == user.id
    assert audit.before_json is None
    assert audit.after_json == {
        "incident_id": incident.id,
        "network_id": NETWORK_ID,
        "candidate_id": LOW_STOCK_CANDIDATE_ID,
        "event_id": event.id,
        "incident_type": "stockout",
        "status": "OPEN",
        "severity": "HIGH",
    }


def test_successful_generation_id_prefixes() -> None:
    """The service mints fresh ids via the project id helpers; the
    `inc_` / `evt_` / `aud_` prefixes match the rest of the project.
    """
    session = _seed_with_low_inventory()
    result = generate_stockout_incident_from_candidate(
        session,
        network_id=NETWORK_ID,
        candidate_id=LOW_STOCK_CANDIDATE_ID,
        actor_user=_make_user(),
    )
    assert result.incident.id.startswith("inc_")
    assert result.event.id.startswith("evt_")
    assert result.audit_log.id.startswith("aud_")


def test_explicit_ids_round_trip() -> None:
    """Caller-supplied ids are used verbatim — useful for the
    future deterministic route slice."""
    session = _seed_with_low_inventory()
    result = generate_stockout_incident_from_candidate(
        session,
        network_id=NETWORK_ID,
        candidate_id=LOW_STOCK_CANDIDATE_ID,
        actor_user=_make_user(),
        incident_id="inc_explicit",
        event_id="evt_explicit",
        audit_log_id="aud_explicit",
    )
    assert result.incident.id == "inc_explicit"
    assert result.event.id == "evt_explicit"
    assert result.audit_log.id == "aud_explicit"


def test_generation_result_round_trips_through_pydantic_read() -> None:
    """The closed `GeneratedStockoutIncidentRead` shape validates
    against the live ORM rows — this is the contract the future
    HTTP-route slice will adopt.
    """
    session = _seed_with_low_inventory()
    result = generate_stockout_incident_from_candidate(
        session,
        network_id=NETWORK_ID,
        candidate_id=LOW_STOCK_CANDIDATE_ID,
        actor_user=_make_user(),
    )
    read = GeneratedStockoutIncidentRead(
        incident=IncidentRead.model_validate(result.incident),
        event_id=result.event.id,
        candidate_id=result.candidate.candidate_id,
        audit_log_id=result.audit_log.id,
    )
    assert (
        read.audit_event_name
        == "incident.generated_from_stockout_candidate"
    )
    assert read.incident.network_id == NETWORK_ID


def test_generated_payload_has_no_l1_or_llm_fields() -> None:
    session = _seed_with_low_inventory()
    result = generate_stockout_incident_from_candidate(
        session,
        network_id=NETWORK_ID,
        candidate_id=LOW_STOCK_CANDIDATE_ID,
        actor_user=_make_user(),
    )
    payload_keys = set(result.event.payload_json.keys())
    forbidden = {
        "oracle_truth_id",
        "case_id",
        "evaluation_id",
        "llm_response",
        "chain_of_thought",
        "prompt",
    }
    assert payload_keys.isdisjoint(forbidden)


# ---------------------------------------------------------------------------
# B. Candidate not found
# ---------------------------------------------------------------------------


def test_unknown_candidate_id_raises_conflict() -> None:
    session = _seed_with_low_inventory()
    with pytest.raises(ConflictError) as exc_info:
        generate_stockout_incident_from_candidate(
            session,
            network_id=NETWORK_ID,
            candidate_id="stockout_candidate_does_not_exist",
            actor_user=_make_user(),
        )
    assert (
        str(exc_info.value)
        == REASON_STOCKOUT_CANDIDATE_NOT_FOUND
    )
    # Nothing was staged.
    assert all(
        not isinstance(o, (Incident, Event, AuditLog))
        for o in session.added
    )


def test_unknown_network_id_raises_not_found() -> None:
    session = _seed_with_low_inventory()
    # No network with the requested id exists in the seeded rows
    # other than `NETWORK_ID`; the lookup must raise NotFoundError.
    with pytest.raises(NotFoundError):
        generate_stockout_incident_from_candidate(
            session,
            network_id="net_missing",
            candidate_id=LOW_STOCK_CANDIDATE_ID,
            actor_user=_make_user(),
        )
    assert session.added == []


def test_candidate_id_for_a_healthy_sku_raises_conflict() -> None:
    """`SKU_DEMO_HEALTHY` is not a candidate (qty > reorder).
    Asking for its candidate_id must raise the closed reason
    code, not silently generate."""
    session = _seed_with_low_inventory()
    healthy_id = (
        "stockout_candidate_net_demo_stockout_wh_demo_west_SKU_DEMO_HEALTHY"
    )
    with pytest.raises(ConflictError) as exc_info:
        generate_stockout_incident_from_candidate(
            session,
            network_id=NETWORK_ID,
            candidate_id=healthy_id,
            actor_user=_make_user(),
        )
    assert (
        str(exc_info.value)
        == REASON_STOCKOUT_CANDIDATE_NOT_FOUND
    )


# ---------------------------------------------------------------------------
# C. Duplicate guard
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("blocking_status", list(ACTIVE_INCIDENT_STATUSES))
def test_duplicate_active_incident_blocks_generation(
    blocking_status: str,
) -> None:
    session = _seed_with_low_inventory()
    # Pre-existing active incident referencing the same candidate.
    existing_incident = _make_existing_incident(
        incident_id="inc_existing_active", status=blocking_status
    )
    existing_event = _make_existing_event(
        event_id="evt_existing_active",
        incident_id=existing_incident.id,
    )
    session.seed(existing_incident, existing_event)

    with pytest.raises(ConflictError) as exc_info:
        generate_stockout_incident_from_candidate(
            session,
            network_id=NETWORK_ID,
            candidate_id=LOW_STOCK_CANDIDATE_ID,
            actor_user=_make_user(),
        )
    assert (
        str(exc_info.value)
        == REASON_STOCKOUT_CANDIDATE_ALREADY_HAS_ACTIVE_INCIDENT
    )

    new_writes = [
        o
        for o in session.added
        if isinstance(o, (Incident, Event, AuditLog))
    ]
    assert new_writes == []


@pytest.mark.parametrize("non_blocking_status", ["RESOLVED", "CLOSED"])
def test_resolved_or_closed_incident_does_not_block(
    non_blocking_status: str,
) -> None:
    session = _seed_with_low_inventory()
    prior = _make_existing_incident(
        incident_id="inc_prior_done",
        status=non_blocking_status,
    )
    prior_event = _make_existing_event(
        event_id="evt_prior_done",
        incident_id=prior.id,
    )
    session.seed(prior, prior_event)

    result = generate_stockout_incident_from_candidate(
        session,
        network_id=NETWORK_ID,
        candidate_id=LOW_STOCK_CANDIDATE_ID,
        actor_user=_make_user(),
    )
    assert result.incident.id != prior.id
    assert result.incident.status == "OPEN"


def test_active_incident_for_different_candidate_does_not_block() -> None:
    """A different candidate's active incident must not collide
    with the one we're generating now — the duplicate guard
    matches on `candidate_id`, not on network alone."""
    session = _seed_with_low_inventory()
    other = _make_existing_incident(
        incident_id="inc_other_candidate", status="OPEN"
    )
    other_event = _make_existing_event(
        event_id="evt_other_candidate",
        incident_id=other.id,
        candidate_id="stockout_candidate_other_candidate",
    )
    session.seed(other, other_event)

    result = generate_stockout_incident_from_candidate(
        session,
        network_id=NETWORK_ID,
        candidate_id=LOW_STOCK_CANDIDATE_ID,
        actor_user=_make_user(),
    )
    assert result.incident.id != other.id


def test_duplicate_check_is_scoped_to_network() -> None:
    """An active incident with a matching candidate_id on a
    DIFFERENT network must not block generation on this network."""
    session = _seed_with_low_inventory()
    other = _make_existing_incident(
        incident_id="inc_other_net",
        status="OPEN",
        network_id="net_other",
    )
    other_event = _make_existing_event(
        event_id="evt_other_net",
        incident_id=other.id,
    )
    session.seed(other, other_event)

    result = generate_stockout_incident_from_candidate(
        session,
        network_id=NETWORK_ID,
        candidate_id=LOW_STOCK_CANDIDATE_ID,
        actor_user=_make_user(),
    )
    assert result.incident.network_id == NETWORK_ID


# ---------------------------------------------------------------------------
# D. No extra writes
# ---------------------------------------------------------------------------


def test_generation_writes_no_action_attempt_or_outcome_or_recommendation() -> None:
    session = _seed_with_low_inventory()
    generate_stockout_incident_from_candidate(
        session,
        network_id=NETWORK_ID,
        candidate_id=LOW_STOCK_CANDIDATE_ID,
        actor_user=_make_user(),
    )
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
    assert leaks == [], leaks


def test_generation_writes_exactly_one_audit_row() -> None:
    session = _seed_with_low_inventory()
    generate_stockout_incident_from_candidate(
        session,
        network_id=NETWORK_ID,
        candidate_id=LOW_STOCK_CANDIDATE_ID,
        actor_user=_make_user(),
    )
    audits = [o for o in session.added if isinstance(o, AuditLog)]
    assert len(audits) == 1
    assert (
        audits[0].event_name
        == GENERATED_FROM_STOCKOUT_CANDIDATE_AUDIT_NAME
    )


# ---------------------------------------------------------------------------
# E. Transaction boundary
# ---------------------------------------------------------------------------


def test_service_does_not_call_session_commit_or_rollback() -> None:
    """The FakeSession deliberately omits `commit` and `rollback`;
    a happy-path generation must not raise `AttributeError`."""
    session = _seed_with_low_inventory()
    generate_stockout_incident_from_candidate(
        session,
        network_id=NETWORK_ID,
        candidate_id=LOW_STOCK_CANDIDATE_ID,
        actor_user=_make_user(),
    )
    # Sanity: flush is allowed and is what populates server defaults.
    assert session.flush_count >= 1


def test_generation_module_source_does_not_call_commit_or_rollback() -> None:
    source = GENERATION_MODULE_PATH.read_text(encoding="utf-8")
    code = "\n".join(
        line for line in source.splitlines()
        if not line.lstrip().startswith("#")
    )
    assert "session.commit(" not in code
    assert "session.rollback(" not in code


# ---------------------------------------------------------------------------
# F. Route surface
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


def test_m6_6_does_not_change_route_surface() -> None:
    observed = _observed_business_routes()
    assert observed == _M6_4_ROUTE_SURFACE, (
        "After M6.9 the /ops surface is 21; the M6.6 service did "
        "not register a route in this slice. "
        f"diff={observed ^ _M6_4_ROUTE_SURFACE}"
    )
    assert len(observed) == 22


def test_only_m6_7_stockout_generation_route_and_m6_9_candidates_route_exist() -> None:
    """Historical M6.6 "route-free" pin — M6.6 itself remains route-
    free (the generation service module declares no router); M6.7
    added exactly one wrapping route at
    `POST /ops/networks/{network_id}/stockout-incidents`, and M6.9
    added exactly one read-only companion at
    `GET /ops/networks/{network_id}/stockout-candidates`. No
    `/from-candidate` or `/generate` fragment may appear anywhere
    on `/ops`.
    """
    paths = {
        route.path for route in app.routes if isinstance(route, Route)
    }

    # /stockout-incidents is allowed at exactly one path: the M6.7
    # generation route. No other /stockout-incidents path may
    # exist.
    stockout_incident_paths = {
        p for p in paths if "/stockout-incidents" in p
    }
    assert stockout_incident_paths == {
        "/ops/networks/{network_id}/stockout-incidents"
    }, stockout_incident_paths

    # /stockout-candidates is allowed at exactly one path: the M6.9
    # read-only candidate list route.
    stockout_candidate_paths = {
        p for p in paths if "/stockout-candidates" in p
    }
    assert stockout_candidate_paths == {
        "/ops/networks/{network_id}/stockout-candidates"
    }, stockout_candidate_paths

    # Other forbidden fragments remain entirely absent.
    forbidden_fragments = (
        "/from-candidate",
        "/generate",
    )
    for fragment in forbidden_fragments:
        for path in paths:
            assert fragment not in path, (
                f"M6.6 / M6.7 / M6.9 surface must not contain "
                f"{fragment!r}; saw {path!r}"
            )


@pytest.mark.parametrize("forbidden_method", ["PUT", "PATCH", "DELETE"])
def test_no_put_patch_delete_under_ops_after_m6_6(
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
# G. Boundary
# ---------------------------------------------------------------------------


_FORBIDDEN_TOP_LEVELS = {
    "backend",
    "src",
    "scripts",
    "tools",
    "data",
    "evaluation",
    "action_code_mapper",
    "openai",
    "anthropic",
    "cohere",
    "mistralai",
}


def test_generation_module_does_not_import_forbidden_top_levels() -> None:
    tree = ast.parse(GENERATION_MODULE_PATH.read_text(encoding="utf-8"))
    offenders: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                top = alias.name.split(".", 1)[0]
                if top in _FORBIDDEN_TOP_LEVELS:
                    offenders.append(alias.name)
        elif isinstance(node, ast.ImportFrom):
            if node.level and node.level > 0:
                continue
            if node.module is None:
                continue
            top = node.module.split(".", 1)[0]
            if top in _FORBIDDEN_TOP_LEVELS:
                offenders.append(node.module)
    assert not offenders, offenders


def test_generation_module_does_not_register_a_router() -> None:
    source = GENERATION_MODULE_PATH.read_text(encoding="utf-8")
    forbidden = (
        "APIRouter",
        "@router.get",
        "@router.post",
        "@router.put",
        "@router.patch",
        "@router.delete",
        "FastAPI(",
        "include_router",
    )
    for token in forbidden:
        assert token not in source, (
            f"M6.6 generation module must not register routes; "
            f"saw {token!r}."
        )
