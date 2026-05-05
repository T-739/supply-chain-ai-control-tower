"""M5.5.1 tests for the route-free outcome-recording service.

The service writes exactly one `observed_outcomes` row + one
`audit_logs` row per call when validation passes, and writes nothing
on any error path. Tests use the M5.4.1 fake-session pattern (SQLite
cannot back the M2 / M3 / M5 ORM models because `payload_json` is
JSONB-only).
"""

from __future__ import annotations

import ast
from datetime import datetime, timezone
from pathlib import Path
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
from backend_ops.app.services.outcome_recording import (
    OBSERVED_OUTCOME_ID_PREFIX,
    OUTCOME_OBSERVED_RECORDED_AUDIT_NAME,
    REASON_OUTCOME_ALREADY_RECORDED,
    REASON_OUTCOME_ATTEMPT_NOT_TERMINAL,
    REASON_OUTCOME_INCIDENT_MISMATCH,
    REASON_OUTCOME_INVALID_COST,
    REASON_OUTCOME_INVALID_DELAY,
    REASON_OUTCOME_INVALID_STATUS,
    RecordOutcomeResult,
    record_observed_outcome_for_action_attempt,
)


# --- Fake session ---------------------------------------------------------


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
    """Session stand-in for the outcome-recording service.

    Mirrors `test_action_execution_service_m5.FakeSession`. The
    service touches `session.add`, `session.get`, `session.flush`,
    and `session.execute(Select(...))` for the
    `observed_outcomes_repo.list_for_action_attempt` lookup. The
    service must NOT call `commit` or `rollback`: this fake
    deliberately omits both methods.
    """

    def __init__(self) -> None:
        self.added: list[Any] = []
        self._rows_by_pk: dict[tuple[type, str], Any] = {}
        self.flush_count = 0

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
        now = datetime(2026, 5, 4, 12, 0, 0, tzinfo=timezone.utc)
        for obj in self.added:
            if isinstance(obj, AuditLog) and obj.created_at is None:
                obj.created_at = now
            elif (
                isinstance(obj, ObservedOutcome)
                and obj.recorded_at is None
            ):
                obj.recorded_at = now

    def execute(self, stmt: Any) -> _FakeResult:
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
        return _FakeResult(rows)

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


# --- Row factories --------------------------------------------------------


INCIDENT_ID = "inc_m5_5_probe"
T0 = datetime(2026, 5, 4, tzinfo=timezone.utc)


def _make_incident(*, status: str = "OPEN") -> Incident:
    inc = Incident(
        id=INCIDENT_ID,
        organization_id="org_demo",
        title="seeded test incident",
        incident_type="stockout",
        severity="MEDIUM",
        status=status,
    )
    inc.created_at = T0
    inc.updated_at = T0
    return inc


def _make_attempt(
    *,
    attempt_id: str = "act_001",
    incident_id: str = INCIDENT_ID,
    action_type: str = "TRANSFER",
    status: str = "EXECUTED",
    response_payload: dict[str, Any] | None = None,
    completed_at: datetime | None = T0,
) -> ActionAttempt:
    return ActionAttempt(
        id=attempt_id,
        incident_id=incident_id,
        action_type=action_type,
        status=status,
        request_payload_json={"action_type": action_type},
        response_payload_json=response_payload
        or {"action_type": action_type, "executed": True},
        completed_at=completed_at,
        created_at=T0,
    )


def _seed(
    *,
    incident: Incident | None = None,
    attempt: ActionAttempt | None = None,
    outcomes: list[ObservedOutcome] | None = None,
) -> tuple[FakeSession, Incident, ActionAttempt | None]:
    session = FakeSession()
    inc = incident or _make_incident()
    session.seed(inc)
    if attempt is not None:
        session.seed(attempt)
    if outcomes:
        session.seed(*outcomes)
    return session, inc, attempt


def _by_type(session: FakeSession, cls: type) -> list[Any]:
    return [obj for obj in session.added if isinstance(obj, cls)]


def _valid_payload(**overrides: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "cost_actual": 100.0,
        "sla_preserved": True,
        "delay_hours": 4.0,
        "outcome_status": "RESOLVED",
        "customer_impact": "transferred_fulfilment",
    }
    base.update(overrides)
    return base


# --- 1. Missing incident → NotFoundError --------------------------------


def test_missing_incident_raises_not_found_and_writes_nothing() -> None:
    session = FakeSession()
    with pytest.raises(NotFoundError):
        record_observed_outcome_for_action_attempt(
            session,
            incident_id="inc_does_not_exist",
            action_attempt_id="act_001",
            **_valid_payload(),
        )
    assert _by_type(session, ObservedOutcome) == []
    assert _by_type(session, AuditLog) == []


# --- 2. Missing action_attempt → NotFoundError --------------------------


def test_missing_action_attempt_raises_not_found_and_writes_nothing() -> None:
    session, _, _ = _seed()  # incident only
    with pytest.raises(NotFoundError):
        record_observed_outcome_for_action_attempt(
            session,
            incident_id=INCIDENT_ID,
            action_attempt_id="act_does_not_exist",
            **_valid_payload(),
        )
    assert _by_type(session, ObservedOutcome) == []
    assert _by_type(session, AuditLog) == []


# --- 3. Incident / attempt mismatch -------------------------------------


def test_incident_attempt_mismatch_blocks_and_writes_nothing() -> None:
    other_attempt = _make_attempt(
        attempt_id="act_other",
        incident_id="inc_someone_else",
    )
    session, _, _ = _seed(attempt=other_attempt)
    with pytest.raises(ConflictError) as exc:
        record_observed_outcome_for_action_attempt(
            session,
            incident_id=INCIDENT_ID,
            action_attempt_id="act_other",
            **_valid_payload(),
        )
    assert REASON_OUTCOME_INCIDENT_MISMATCH in str(exc.value)
    assert _by_type(session, ObservedOutcome) == []
    assert _by_type(session, AuditLog) == []


# --- 4-6. Payload validation -------------------------------------------


def test_negative_cost_actual_blocks() -> None:
    session, _, _ = _seed(attempt=_make_attempt())
    with pytest.raises(ConflictError) as exc:
        record_observed_outcome_for_action_attempt(
            session,
            incident_id=INCIDENT_ID,
            action_attempt_id="act_001",
            **_valid_payload(cost_actual=-1.0),
        )
    assert REASON_OUTCOME_INVALID_COST in str(exc.value)
    assert _by_type(session, ObservedOutcome) == []
    assert _by_type(session, AuditLog) == []


def test_negative_delay_hours_blocks() -> None:
    session, _, _ = _seed(attempt=_make_attempt())
    with pytest.raises(ConflictError) as exc:
        record_observed_outcome_for_action_attempt(
            session,
            incident_id=INCIDENT_ID,
            action_attempt_id="act_001",
            **_valid_payload(delay_hours=-0.5),
        )
    assert REASON_OUTCOME_INVALID_DELAY in str(exc.value)
    assert _by_type(session, ObservedOutcome) == []
    assert _by_type(session, AuditLog) == []


@pytest.mark.parametrize("bad_status", ["", "   ", "\n\t"])
def test_empty_or_whitespace_outcome_status_blocks(bad_status: str) -> None:
    session, _, _ = _seed(attempt=_make_attempt())
    with pytest.raises(ConflictError) as exc:
        record_observed_outcome_for_action_attempt(
            session,
            incident_id=INCIDENT_ID,
            action_attempt_id="act_001",
            **_valid_payload(outcome_status=bad_status),
        )
    assert REASON_OUTCOME_INVALID_STATUS in str(exc.value)
    assert _by_type(session, ObservedOutcome) == []
    assert _by_type(session, AuditLog) == []


def test_non_bool_sla_preserved_blocks() -> None:
    session, _, _ = _seed(attempt=_make_attempt())
    with pytest.raises(ConflictError) as exc:
        record_observed_outcome_for_action_attempt(
            session,
            incident_id=INCIDENT_ID,
            action_attempt_id="act_001",
            **_valid_payload(sla_preserved="yes"),  # type: ignore[arg-type]
        )
    assert REASON_OUTCOME_INVALID_STATUS in str(exc.value)


def test_non_terminal_attempt_status_blocks() -> None:
    session, _, _ = _seed(
        attempt=_make_attempt(status="PENDING", completed_at=None),
    )
    with pytest.raises(ConflictError) as exc:
        record_observed_outcome_for_action_attempt(
            session,
            incident_id=INCIDENT_ID,
            action_attempt_id="act_001",
            **_valid_payload(),
        )
    assert REASON_OUTCOME_ATTEMPT_NOT_TERMINAL in str(exc.value)
    assert _by_type(session, ObservedOutcome) == []
    assert _by_type(session, AuditLog) == []


# --- 7-8. Valid path inserts one outcome + one audit -------------------


def test_valid_outcome_inserts_one_outcome_and_one_audit() -> None:
    session, incident, attempt = _seed(attempt=_make_attempt())

    result = record_observed_outcome_for_action_attempt(
        session,
        incident_id=INCIDENT_ID,
        action_attempt_id="act_001",
        **_valid_payload(),
    )

    outcomes = _by_type(session, ObservedOutcome)
    audits = _by_type(session, AuditLog)
    assert len(outcomes) == 1
    assert len(audits) == 1
    outcome = outcomes[0]
    assert outcome.incident_id == incident.id
    assert outcome.action_attempt_id == attempt.id
    assert outcome.cost_actual == 100.0
    assert outcome.sla_preserved is True
    assert outcome.delay_hours == 4.0
    assert outcome.outcome_status == "RESOLVED"
    assert outcome.customer_impact == "transferred_fulfilment"
    assert outcome.id.startswith(OBSERVED_OUTCOME_ID_PREFIX + "_")

    assert isinstance(result, RecordOutcomeResult)
    assert result.observed_outcome is outcome
    assert result.audit_log is audits[0]


def test_valid_outcome_works_for_failed_attempt_too() -> None:
    session, _, _ = _seed(
        attempt=_make_attempt(
            status="FAILED",
            response_payload={
                "action_type": "EXPEDITE",
                "executed": False,
                "reason_code": "EXPEDITE_UNAVAILABLE",
            },
        ),
    )
    record_observed_outcome_for_action_attempt(
        session,
        incident_id=INCIDENT_ID,
        action_attempt_id="act_001",
        **_valid_payload(
            sla_preserved=False,
            delay_hours=24.0,
            outcome_status="DEGRADED",
            customer_impact="stockout_persists",
        ),
    )
    assert len(_by_type(session, ObservedOutcome)) == 1
    assert len(_by_type(session, AuditLog)) == 1


# --- 9. Audit event name ----------------------------------------------


def test_audit_event_name_is_outcome_observed_recorded() -> None:
    session, _, _ = _seed(attempt=_make_attempt())
    record_observed_outcome_for_action_attempt(
        session,
        incident_id=INCIDENT_ID,
        action_attempt_id="act_001",
        **_valid_payload(),
    )
    audit = _by_type(session, AuditLog)[0]
    assert audit.event_name == OUTCOME_OBSERVED_RECORDED_AUDIT_NAME
    assert audit.event_name == "outcome.observed.recorded"


# --- 10. Audit after_json shape ---------------------------------------


def test_audit_after_json_carries_required_fields() -> None:
    session, incident, attempt = _seed(attempt=_make_attempt())
    record_observed_outcome_for_action_attempt(
        session,
        incident_id=INCIDENT_ID,
        action_attempt_id="act_001",
        **_valid_payload(),
    )
    audit = _by_type(session, AuditLog)[0]
    after = audit.after_json
    outcome = _by_type(session, ObservedOutcome)[0]
    assert after["incident_id"] == incident.id
    assert after["action_attempt_id"] == attempt.id
    assert after["observed_outcome_id"] == outcome.id
    assert after["cost_actual"] == 100.0
    assert after["sla_preserved"] is True
    assert after["delay_hours"] == 4.0
    assert after["customer_impact"] == "transferred_fulfilment"
    assert after["outcome_status"] == "RESOLVED"
    assert audit.before_json is None


# --- 11. Incident status remains unchanged ----------------------------


def test_service_does_not_mutate_incident_status() -> None:
    session, incident, _ = _seed(attempt=_make_attempt())
    original_status = incident.status

    record_observed_outcome_for_action_attempt(
        session,
        incident_id=INCIDENT_ID,
        action_attempt_id="act_001",
        **_valid_payload(),
    )

    assert incident.status == original_status


# --- 12. ActionAttempt row remains unchanged --------------------------


def test_service_does_not_mutate_action_attempt() -> None:
    attempt = _make_attempt()
    snapshot = {
        "status": attempt.status,
        "action_type": attempt.action_type,
        "request_payload_json": dict(attempt.request_payload_json),
        "response_payload_json": dict(attempt.response_payload_json),
        "completed_at": attempt.completed_at,
    }
    session, _, _ = _seed(attempt=attempt)

    record_observed_outcome_for_action_attempt(
        session,
        incident_id=INCIDENT_ID,
        action_attempt_id=attempt.id,
        **_valid_payload(),
    )

    assert attempt.status == snapshot["status"]
    assert attempt.action_type == snapshot["action_type"]
    assert attempt.request_payload_json == snapshot["request_payload_json"]
    assert attempt.response_payload_json == snapshot["response_payload_json"]
    assert attempt.completed_at == snapshot["completed_at"]


# --- 13. Duplicate outcome policy: block ------------------------------


def test_duplicate_outcome_for_same_attempt_is_blocked() -> None:
    attempt = _make_attempt()
    existing = ObservedOutcome(
        id="out_existing",
        incident_id=INCIDENT_ID,
        action_attempt_id=attempt.id,
        cost_actual=10.0,
        sla_preserved=True,
        delay_hours=1.0,
        customer_impact=None,
        outcome_status="RESOLVED",
        recorded_at=T0,
    )
    session, _, _ = _seed(attempt=attempt, outcomes=[existing])

    with pytest.raises(ConflictError) as exc:
        record_observed_outcome_for_action_attempt(
            session,
            incident_id=INCIDENT_ID,
            action_attempt_id=attempt.id,
            **_valid_payload(),
        )
    assert REASON_OUTCOME_ALREADY_RECORDED in str(exc.value)
    # No new rows on the duplicate path.
    assert _by_type(session, ObservedOutcome) == []
    assert _by_type(session, AuditLog) == []


def test_first_call_succeeds_then_second_is_blocked() -> None:
    """End-to-end: first call writes; a second identical call is
    rejected and writes nothing further."""
    session, _, _ = _seed(attempt=_make_attempt())

    record_observed_outcome_for_action_attempt(
        session,
        incident_id=INCIDENT_ID,
        action_attempt_id="act_001",
        **_valid_payload(),
    )
    assert len(_by_type(session, ObservedOutcome)) == 1
    assert len(_by_type(session, AuditLog)) == 1

    with pytest.raises(ConflictError) as exc:
        record_observed_outcome_for_action_attempt(
            session,
            incident_id=INCIDENT_ID,
            action_attempt_id="act_001",
            **_valid_payload(outcome_status="REOBSERVED"),
        )
    assert REASON_OUTCOME_ALREADY_RECORDED in str(exc.value)
    # Counts are unchanged after the rejected duplicate.
    assert len(_by_type(session, ObservedOutcome)) == 1
    assert len(_by_type(session, AuditLog)) == 1


# --- Result invariants ------------------------------------------------


def test_record_outcome_result_is_frozen() -> None:
    import dataclasses

    assert dataclasses.is_dataclass(RecordOutcomeResult)
    params = RecordOutcomeResult.__dataclass_params__  # type: ignore[attr-defined]
    assert params.frozen is True


def test_record_outcome_result_mutation_raises() -> None:
    import dataclasses

    session, _, _ = _seed(attempt=_make_attempt())
    result = record_observed_outcome_for_action_attempt(
        session,
        incident_id=INCIDENT_ID,
        action_attempt_id="act_001",
        **_valid_payload(),
    )
    with pytest.raises(dataclasses.FrozenInstanceError):
        result.observed_outcome = None  # type: ignore[misc]


# --- Actor validation ------------------------------------------------


def test_invalid_actor_type_blocks() -> None:
    session, _, _ = _seed(attempt=_make_attempt())
    with pytest.raises(ConflictError):
        record_observed_outcome_for_action_attempt(
            session,
            incident_id=INCIDENT_ID,
            action_attempt_id="act_001",
            actor_type="ROBOT",
            **_valid_payload(),
        )
    assert _by_type(session, ObservedOutcome) == []


def test_user_actor_without_id_blocks() -> None:
    session, _, _ = _seed(attempt=_make_attempt())
    with pytest.raises(ConflictError):
        record_observed_outcome_for_action_attempt(
            session,
            incident_id=INCIDENT_ID,
            action_attempt_id="act_001",
            actor_type="USER",
            **_valid_payload(),
        )


def test_user_actor_with_id_records_attribution() -> None:
    session, _, _ = _seed(attempt=_make_attempt())
    record_observed_outcome_for_action_attempt(
        session,
        incident_id=INCIDENT_ID,
        action_attempt_id="act_001",
        actor_type="USER",
        actor_id="user_ops_manager",
        **_valid_payload(),
    )
    audit = _by_type(session, AuditLog)[0]
    assert audit.actor_type == "USER"
    assert audit.actor_id == "user_ops_manager"


# --- 14. Repository surface ------------------------------------------


_REPO_PATH = (
    Path(__file__).resolve().parent.parent
    / "app"
    / "repositories"
    / "observed_outcomes.py"
)
_SERVICE_PATH = (
    Path(__file__).resolve().parent.parent
    / "app"
    / "services"
    / "outcome_recording.py"
)


def test_repository_exposes_only_append_only_helpers() -> None:
    tree = ast.parse(_REPO_PATH.read_text(encoding="utf-8"))
    public_funcs = sorted(
        node.name
        for node in ast.iter_child_nodes(tree)
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        and not node.name.startswith("_")
    )
    assert public_funcs == [
        "add",
        "get_by_id",
        "list_for_action_attempt",
        "list_for_incident",
    ], (
        f"observed_outcomes repo must expose only append-only helpers; "
        f"saw {public_funcs}"
    )

    forbidden_substrings = (
        "update",
        "delete",
        "set_",
        "patch",
        "remove",
        "drop",
    )
    for name in public_funcs:
        for sub in forbidden_substrings:
            assert sub not in name.lower(), (
                f"forbidden helper {name!r} matches {sub!r}"
            )


# --- 15. No commit / rollback ----------------------------------------


@pytest.mark.parametrize("path", [_REPO_PATH, _SERVICE_PATH])
def test_module_does_not_call_commit_or_rollback(path: Path) -> None:
    body = path.read_text(encoding="utf-8")
    import re

    no_doc = re.sub(r'^\s*""".*?"""', "", body, count=1, flags=re.DOTALL)
    for forbidden in (".commit(", ".rollback("):
        assert forbidden not in no_doc, (
            f"{path.name} must not call {forbidden!r}; transaction "
            "boundaries belong to the FastAPI dependency."
        )


# --- 16-17. Route surface unchanged; /record-outcome still absent ---


def test_m5_5_1_service_did_not_register_a_new_route() -> None:
    """M5.5.1 is route-free. The live surface today is the M5.4.2
    set plus the M5.5.2 `/record-outcome` route; the M5.5.1 service
    module must remain importable without changing the surface."""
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
        # M5.5.2 — operator-triggered record-outcome endpoint.
        "/ops/incidents/{incident_id}/record-outcome",
        # M6.2 — top-level supply-network CRUD foundation.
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
    actual = {
        route.path
        for route in app.routes
        if isinstance(route, Route) and route.path.startswith("/ops")
    }
    assert actual == expected, (
        f"unexpected /ops route diff: {actual ^ expected}"
    )


def test_record_outcome_route_exists_exactly_once_and_is_post_only() -> None:
    """The M5.5.2 route is registered exactly once on
    `/ops/incidents/{incident_id}/record-outcome` with method POST.
    PUT/PATCH/DELETE on the same path are forbidden."""
    matches: list[tuple[str, str]] = []
    for route in app.routes:
        if not isinstance(route, Route):
            continue
        if route.path != "/ops/incidents/{incident_id}/record-outcome":
            continue
        for method in route.methods or set():
            if method in {"GET", "POST", "PUT", "PATCH", "DELETE"}:
                matches.append((route.path, method))
    assert matches == [
        ("/ops/incidents/{incident_id}/record-outcome", "POST")
    ], f"unexpected record-outcome registrations: {matches}"


@pytest.mark.parametrize("forbidden_method", ["PUT", "PATCH", "DELETE"])
def test_no_put_patch_delete_under_ops_after_m5_5_1(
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


def test_service_and_repository_modules_define_no_router() -> None:
    """Neither the service nor the repository module may declare an
    `APIRouter` or use `@router`/`@app` decorators. Routes belong
    in `backend_ops/app/api/`. Imports from `fastapi` are also
    forbidden in the executable code (docstring mentions are fine).
    """
    for path in (_REPO_PATH, _SERVICE_PATH):
        body = path.read_text(encoding="utf-8")
        for forbidden in ("APIRouter(", "@router.", "@app."):
            assert forbidden not in body, (
                f"{path.name} must not declare HTTP routes; saw "
                f"{forbidden!r}"
            )
        tree = ast.parse(body)
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    assert not alias.name.startswith("fastapi"), (
                        f"{path.name} imports {alias.name!r}"
                    )
            elif isinstance(node, ast.ImportFrom):
                module = node.module or ""
                assert not module.startswith("fastapi"), (
                    f"{path.name} imports from {module!r}"
                )


# --- 19-20. No L1 / Path B/C / LLM / OracleTruth references --------


@pytest.mark.parametrize("path", [_REPO_PATH, _SERVICE_PATH])
def test_module_does_not_import_l1_or_path_bc_or_llm_sdks(
    path: Path,
) -> None:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    forbidden_top_levels = {
        "data",
        "evaluation",
        "src",
        "scripts",
        "tools",
        "backend",
        "action_code_mapper",
        "openai",
        "anthropic",
    }
    forbidden_substrings = (
        "data.cases",
        "evaluation",
        "action_code_mapper",
        "src.event_loop_c",
        "src.session",
        "src.agent_memory",
        "src.adaptive",
        "src.correlator",
        "src.replan",
    )
    offenders: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                top = alias.name.split(".", 1)[0]
                if top in forbidden_top_levels:
                    offenders.append(alias.name)
                for sub in forbidden_substrings:
                    if sub in alias.name:
                        offenders.append(alias.name)
        elif isinstance(node, ast.ImportFrom):
            if node.module is None:
                continue
            top = node.module.split(".", 1)[0]
            if top in forbidden_top_levels:
                offenders.append(node.module)
            for sub in forbidden_substrings:
                if sub in node.module:
                    offenders.append(node.module)
    assert not offenders, (
        f"{path.name} imports forbidden module(s): {offenders}"
    )


@pytest.mark.parametrize("path", [_REPO_PATH, _SERVICE_PATH])
def test_module_executable_code_has_no_l1_or_oracle_truth_references(
    path: Path,
) -> None:
    """AST scan: no `data/cases`, `evaluation.py`,
    `action_code_mapper`, or `OracleTruth` symbol appears in the
    module's executable code. Function and module docstrings are
    allowed to mention these for boundary documentation.
    """
    tree = ast.parse(path.read_text(encoding="utf-8"))
    forbidden_names = {"OracleTruth"}
    forbidden_string_substrings = (
        "data/cases",
        "evaluation.py",
        "action_code_mapper",
    )

    def _is_docstring(node: ast.AST) -> bool:
        return (
            isinstance(node, ast.Expr)
            and isinstance(node.value, ast.Constant)
            and isinstance(node.value.value, str)
        )

    docstring_const_ids: set[int] = set()
    for parent in ast.walk(tree):
        if isinstance(
            parent,
            (
                ast.Module,
                ast.FunctionDef,
                ast.AsyncFunctionDef,
                ast.ClassDef,
            ),
        ):
            body = getattr(parent, "body", [])
            if body and _is_docstring(body[0]):
                docstring_const_ids.add(id(body[0].value))

    offenders: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and id(node) in docstring_const_ids:
            continue
        if isinstance(node, ast.Name) and node.id in forbidden_names:
            offenders.append(f"Name {node.id} at line {node.lineno}")
        elif (
            isinstance(node, ast.Attribute)
            and node.attr in forbidden_names
        ):
            offenders.append(
                f"Attribute .{node.attr} at line {node.lineno}"
            )
        elif (
            isinstance(node, ast.Constant)
            and isinstance(node.value, str)
        ):
            for sub in forbidden_string_substrings:
                if sub in node.value:
                    offenders.append(
                        f"string constant {node.value!r} at line "
                        f"{node.lineno}"
                    )
        elif isinstance(node, ast.Import):
            for alias in node.names:
                for sub in forbidden_string_substrings:
                    if sub in alias.name:
                        offenders.append(
                            f"Import {alias.name} at line {node.lineno}"
                        )
        elif isinstance(node, ast.ImportFrom):
            module = node.module or ""
            for sub in forbidden_string_substrings:
                if sub in module:
                    offenders.append(
                        f"ImportFrom {module} at line {node.lineno}"
                    )

    assert not offenders, (
        f"{path.name} executable code references L1 / OracleTruth: "
        f"{offenders}"
    )
