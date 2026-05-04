"""M5.4.1 tests for the route-free execute-action service.

The service composes the M5.2 precondition contract and the M5.3
stockout simulator into a single transactional write that produces
exactly one `action_attempts` row + one `audit_logs` row.

Pure tests use a hand-rolled fake session (SQLite cannot back the
M2 / M3 / M5 ORM models because `payload_json` is JSONB-only) that
mirrors the M3.6a recommendation-service test pattern. The service
must NOT call `commit` / `rollback` — the fake session deliberately
does not implement them.
"""

from __future__ import annotations

import ast
from datetime import datetime, timedelta, timezone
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
from backend_ops.app.services.action_execution import (
    ACTION_EXECUTION_ATTEMPTED_AUDIT_NAME,
    ACTION_ATTEMPT_ID_PREFIX,
    REASON_ACTION_TYPE_REQUIRED,
    ExecuteActionResult,
    execute_action_for_incident,
)
from backend_ops.app.services.execution_preconditions import (
    REASON_HUMAN_DECISION_REQUIRED,
    REASON_HUMAN_MORE_INFO_BLOCKED,
    REASON_HUMAN_REJECTED_BLOCKED,
    REASON_POLICY_DECISION_REQUIRED,
)
from backend_ops.app.services.stockout_action_simulator import (
    REASON_EXPEDITE_UNAVAILABLE,
    REASON_STOCKOUT_SIMULATION_EXECUTED,
    REASON_UNSUPPORTED_INCIDENT_TYPE,
    SIMULATOR_VERSION,
    STATUS_EXECUTED,
    STATUS_FAILED,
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
    """Session stand-in for the execute-action service.

    Mirrors `test_recommendation_service_m3.FakeSession`. Implements
    `add` / `get` / `flush` / `execute(Select(...))` for the small
    surface the service touches. Deliberately does NOT implement
    `commit` / `rollback`: the service must not call them.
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
            elif isinstance(obj, ActionAttempt) and obj.created_at is None:
                obj.created_at = now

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


INCIDENT_ID = "inc_m5_4_probe"
T0 = datetime(2026, 5, 4, tzinfo=timezone.utc)


def _utc(year: int, month: int, day: int, *, hour: int = 0) -> datetime:
    return datetime(year, month, day, hour, tzinfo=timezone.utc)


def _make_incident(
    *,
    incident_type: str = "stockout",
    severity: str = "MEDIUM",
    status: str = "OPEN",
) -> Incident:
    return Incident(
        id=INCIDENT_ID,
        organization_id="org_demo",
        title="seeded test incident",
        incident_type=incident_type,
        severity=severity,
        status=status,
    )


def _make_event(
    *,
    event_id: str = "evt_001",
    payload: dict[str, Any] | None = None,
    received_at: datetime = T0,
) -> Event:
    return Event(
        id=event_id,
        incident_id=INCIDENT_ID,
        event_type="stockout.detected",
        source_type="MANUAL",
        payload_json=payload
        if payload is not None
        else {
            "stockout_units": 10,
            "affected_order_count": 2,
            "has_alternate_warehouse": True,
            "transfer_eta_hours": 4.0,
            "expedite_available": True,
            "sla_hours_remaining": 12.0,
        },
        received_at=received_at,
    )


def _make_recommendation(
    *,
    rec_id: str = "rec_auto_001",
    recommended_action: str = "TRANSFER",
) -> Recommendation:
    return Recommendation(
        id=rec_id,
        incident_id=INCIDENT_ID,
        governance_truth_json={
            "risk_level": "LOW",
            "recommended_action": recommended_action,
            "recommended_candidate_type": "RULE_BASED_STOCKOUT_ACTION",
            "governance_version": "stockout_rules_v1",
            "evidence_refs": [],
        },
        operations_output_json={},
        cost_output_json={},
        retrieval_evidence_json={},
        model_version="stockout_rules_v1",
        policy_version="stockout_policy_v1",
        prompt_version_id=None,
        created_at=T0,
    )


def _make_policy_decision(
    *,
    pol_id: str = "pdec_001",
    rec_id: str = "rec_auto_001",
    route: str = "AUTO_EXECUTE",
    risk_level: str = "LOW",
    reason_code: str = "WITHIN_AUTO_THRESHOLD",
) -> PolicyDecision:
    return PolicyDecision(
        id=pol_id,
        incident_id=INCIDENT_ID,
        recommendation_id=rec_id,
        route=route,
        risk_level=risk_level,
        reason_code=reason_code,
        policy_version="stockout_policy_v1",
        created_at=T0,
    )


def _make_human_decision(
    *,
    hd_id: str = "hdec_001",
    decision_type: str = "APPROVE",
    selected_action_type: str | None = "TRANSFER",
    rationale: str | None = "ok",
    signed_at: datetime = T0,
) -> HumanDecision:
    return HumanDecision(
        id=hd_id,
        incident_id=INCIDENT_ID,
        user_id="user_ops_manager",
        role="OPS_MANAGER",
        decision_type=decision_type,
        selected_action_type=selected_action_type,
        rationale=rationale,
        signed_at=signed_at,
    )


def _seed_with_incident(
    *,
    incident_type: str = "stockout",
    severity: str = "MEDIUM",
    events: list[Event] | None = None,
    recommendation: Recommendation | None = None,
    policy_decision: PolicyDecision | None = None,
    human_decisions: list[HumanDecision] | None = None,
) -> tuple[FakeSession, Incident]:
    session = FakeSession()
    incident = _make_incident(
        incident_type=incident_type, severity=severity
    )
    session.seed(incident)
    if events:
        session.seed(*events)
    if recommendation is not None:
        session.seed(recommendation)
    if policy_decision is not None:
        session.seed(policy_decision)
    if human_decisions:
        session.seed(*human_decisions)
    return session, incident


def _by_type(session: FakeSession, cls: type) -> list[Any]:
    return [obj for obj in session.added if isinstance(obj, cls)]


# --- 1-3. Preconditions blocked → no row, no audit, reason preserved ----


def test_no_policy_decision_blocks_and_writes_nothing() -> None:
    session, _ = _seed_with_incident(events=[_make_event()])
    with pytest.raises(ConflictError) as exc:
        execute_action_for_incident(session, INCIDENT_ID)
    assert REASON_POLICY_DECISION_REQUIRED in str(exc.value)
    assert _by_type(session, ActionAttempt) == []
    assert _by_type(session, AuditLog) == []
    assert _by_type(session, ObservedOutcome) == []


def test_human_required_with_no_human_decision_blocks() -> None:
    rec = _make_recommendation(recommended_action="TRANSFER")
    pol = _make_policy_decision(route="HUMAN_REQUIRED")
    session, _ = _seed_with_incident(
        events=[_make_event()],
        recommendation=rec,
        policy_decision=pol,
    )
    with pytest.raises(ConflictError) as exc:
        execute_action_for_incident(session, INCIDENT_ID)
    assert REASON_HUMAN_DECISION_REQUIRED in str(exc.value)
    assert _by_type(session, ActionAttempt) == []
    assert _by_type(session, AuditLog) == []


def test_human_required_with_reject_blocks_and_writes_nothing() -> None:
    rec = _make_recommendation()
    pol = _make_policy_decision(route="HUMAN_REQUIRED")
    hd = _make_human_decision(
        decision_type="REJECT", rationale="not safe"
    )
    session, _ = _seed_with_incident(
        events=[_make_event()],
        recommendation=rec,
        policy_decision=pol,
        human_decisions=[hd],
    )
    with pytest.raises(ConflictError) as exc:
        execute_action_for_incident(session, INCIDENT_ID)
    assert REASON_HUMAN_REJECTED_BLOCKED in str(exc.value)
    assert _by_type(session, ActionAttempt) == []
    assert _by_type(session, AuditLog) == []


def test_human_required_with_request_more_info_blocks() -> None:
    rec = _make_recommendation()
    pol = _make_policy_decision(route="HUMAN_REQUIRED")
    hd = _make_human_decision(
        decision_type="REQUEST_MORE_INFO",
        selected_action_type=None,
        rationale=None,
    )
    session, _ = _seed_with_incident(
        events=[_make_event()],
        recommendation=rec,
        policy_decision=pol,
        human_decisions=[hd],
    )
    with pytest.raises(ConflictError) as exc:
        execute_action_for_incident(session, INCIDENT_ID)
    assert REASON_HUMAN_MORE_INFO_BLOCKED in str(exc.value)
    assert _by_type(session, ActionAttempt) == []
    assert _by_type(session, AuditLog) == []


# --- 4. AUTO_EXECUTE path inserts exactly one attempt -------------------


def test_auto_execute_inserts_one_attempt_using_governance_truth_action() -> None:
    rec = _make_recommendation(recommended_action="TRANSFER")
    pol = _make_policy_decision(route="AUTO_EXECUTE")
    session, incident = _seed_with_incident(
        events=[
            _make_event(
                payload={
                    "stockout_units": 10,
                    "affected_order_count": 2,
                    "has_alternate_warehouse": True,
                    "transfer_eta_hours": 4.0,
                    "sla_hours_remaining": 12.0,
                }
            )
        ],
        recommendation=rec,
        policy_decision=pol,
    )

    result = execute_action_for_incident(session, INCIDENT_ID)

    attempts = _by_type(session, ActionAttempt)
    audits = _by_type(session, AuditLog)
    outcomes = _by_type(session, ObservedOutcome)
    assert len(attempts) == 1
    assert len(audits) == 1
    assert outcomes == []
    attempt = attempts[0]
    assert attempt.incident_id == incident.id
    assert attempt.action_type == "TRANSFER"
    assert attempt.status == STATUS_EXECUTED
    assert attempt.id.startswith(ACTION_ATTEMPT_ID_PREFIX + "_")
    assert isinstance(result, ExecuteActionResult)
    assert result.action_attempt is attempt
    assert result.audit_log is audits[0]
    assert result.precondition_result.policy_decision_id == pol.id
    assert result.precondition_result.human_decision_id is None
    assert result.simulation_result.status == STATUS_EXECUTED


# --- 5. HUMAN_REQUIRED + APPROVE inserts exactly one attempt ------------


def test_human_required_with_approve_inserts_one_attempt_using_human_action() -> None:
    rec = _make_recommendation(recommended_action="EXPEDITE")
    pol = _make_policy_decision(route="HUMAN_REQUIRED")
    hd = _make_human_decision(
        decision_type="APPROVE",
        selected_action_type="TRANSFER",  # operator picked TRANSFER, not the kernel's EXPEDITE
    )
    session, _ = _seed_with_incident(
        events=[
            _make_event(
                payload={
                    "stockout_units": 8,
                    "affected_order_count": 2,
                    "has_alternate_warehouse": True,
                    "transfer_eta_hours": 4.0,
                    "sla_hours_remaining": 12.0,
                }
            )
        ],
        recommendation=rec,
        policy_decision=pol,
        human_decisions=[hd],
    )

    result = execute_action_for_incident(session, INCIDENT_ID)

    attempts = _by_type(session, ActionAttempt)
    assert len(attempts) == 1
    attempt = attempts[0]
    # Service must use the *human's* selected_action_type, not the
    # kernel's recommended_action.
    assert attempt.action_type == "TRANSFER"
    assert attempt.status == STATUS_EXECUTED
    assert result.precondition_result.human_decision_id == hd.id
    assert result.precondition_result.policy_decision_id == pol.id


# --- 6. HUMAN_REQUIRED + OVERRIDE inserts exactly one attempt -----------


def test_human_required_with_override_inserts_one_attempt() -> None:
    rec = _make_recommendation(recommended_action="NO_ACTION")
    pol = _make_policy_decision(route="HUMAN_REQUIRED")
    hd = _make_human_decision(
        decision_type="OVERRIDE",
        selected_action_type="EXPEDITE",
        rationale="manager override",
    )
    session, _ = _seed_with_incident(
        events=[_make_event()],
        recommendation=rec,
        policy_decision=pol,
        human_decisions=[hd],
    )

    result = execute_action_for_incident(session, INCIDENT_ID)

    attempts = _by_type(session, ActionAttempt)
    assert len(attempts) == 1
    assert attempts[0].action_type == "EXPEDITE"
    assert attempts[0].status == STATUS_EXECUTED
    assert result.precondition_result.human_decision_id == hd.id


# --- 7. HUMAN_REQUIRED + REJECT blocks (covered above) ------------------


# --- 8. Unsupported / missing action type --------------------------------


def test_human_required_with_approve_but_no_selected_action_blocks() -> None:
    rec = _make_recommendation()
    pol = _make_policy_decision(route="HUMAN_REQUIRED")
    hd = _make_human_decision(
        decision_type="APPROVE",
        selected_action_type=None,  # explicitly no action picked
    )
    session, _ = _seed_with_incident(
        events=[_make_event()],
        recommendation=rec,
        policy_decision=pol,
        human_decisions=[hd],
    )
    with pytest.raises(ConflictError) as exc:
        execute_action_for_incident(session, INCIDENT_ID)
    assert REASON_ACTION_TYPE_REQUIRED in str(exc.value)
    assert _by_type(session, ActionAttempt) == []
    assert _by_type(session, AuditLog) == []


def test_auto_execute_without_recommended_action_blocks() -> None:
    rec = _make_recommendation()
    # Intentionally strip the recommended action from governance truth.
    rec.governance_truth_json = {**rec.governance_truth_json}
    rec.governance_truth_json["recommended_action"] = ""
    pol = _make_policy_decision(route="AUTO_EXECUTE")
    session, _ = _seed_with_incident(
        events=[_make_event()],
        recommendation=rec,
        policy_decision=pol,
    )
    with pytest.raises(ConflictError) as exc:
        execute_action_for_incident(session, INCIDENT_ID)
    assert REASON_ACTION_TYPE_REQUIRED in str(exc.value)
    assert _by_type(session, ActionAttempt) == []


# --- 9. Non-stockout incident produces deterministic FAILED attempt -----


def test_non_stockout_incident_records_failed_attempt() -> None:
    rec = _make_recommendation(recommended_action="TRANSFER")
    pol = _make_policy_decision(route="AUTO_EXECUTE")
    session, _ = _seed_with_incident(
        incident_type="carrier_delay",
        events=[_make_event()],
        recommendation=rec,
        policy_decision=pol,
    )

    result = execute_action_for_incident(session, INCIDENT_ID)

    attempts = _by_type(session, ActionAttempt)
    audits = _by_type(session, AuditLog)
    assert len(attempts) == 1
    assert len(audits) == 1
    assert attempts[0].status == STATUS_FAILED
    assert (
        result.simulation_result.reason_code
        == REASON_UNSUPPORTED_INCIDENT_TYPE
    )
    assert result.action_attempt.action_type == "TRANSFER"


# --- 10. Failed simulator still inserts a FAILED action_attempt ---------


def test_simulator_expedite_unavailable_writes_failed_attempt() -> None:
    rec = _make_recommendation(recommended_action="EXPEDITE")
    pol = _make_policy_decision(route="AUTO_EXECUTE")
    session, _ = _seed_with_incident(
        events=[
            _make_event(
                payload={
                    "stockout_units": 5,
                    "expedite_available": False,
                    "has_alternate_warehouse": True,
                    "sla_hours_remaining": 12.0,
                }
            )
        ],
        recommendation=rec,
        policy_decision=pol,
    )

    result = execute_action_for_incident(session, INCIDENT_ID)

    attempts = _by_type(session, ActionAttempt)
    audits = _by_type(session, AuditLog)
    assert len(attempts) == 1
    assert len(audits) == 1
    assert attempts[0].status == STATUS_FAILED
    assert attempts[0].action_type == "EXPEDITE"
    assert (
        result.simulation_result.reason_code
        == REASON_EXPEDITE_UNAVAILABLE
    )


# --- 11-12. No observed_outcomes; exactly one audit per success ---------


def test_no_observed_outcomes_row_is_ever_written() -> None:
    rec = _make_recommendation()
    pol = _make_policy_decision(route="AUTO_EXECUTE")
    session, _ = _seed_with_incident(
        events=[_make_event()],
        recommendation=rec,
        policy_decision=pol,
    )

    execute_action_for_incident(session, INCIDENT_ID)

    assert _by_type(session, ObservedOutcome) == []


def test_exactly_one_audit_row_per_successful_attempt() -> None:
    rec = _make_recommendation()
    pol = _make_policy_decision(route="AUTO_EXECUTE")
    session, _ = _seed_with_incident(
        events=[_make_event()],
        recommendation=rec,
        policy_decision=pol,
    )

    execute_action_for_incident(session, INCIDENT_ID)

    assert len(_by_type(session, AuditLog)) == 1


# --- 13. Audit event name -----------------------------------------------


def test_audit_event_name_is_action_execution_attempted() -> None:
    rec = _make_recommendation()
    pol = _make_policy_decision(route="AUTO_EXECUTE")
    session, _ = _seed_with_incident(
        events=[_make_event()],
        recommendation=rec,
        policy_decision=pol,
    )

    execute_action_for_incident(session, INCIDENT_ID)

    audit = _by_type(session, AuditLog)[0]
    assert audit.event_name == ACTION_EXECUTION_ATTEMPTED_AUDIT_NAME
    assert audit.event_name == "action.execution.attempted"


# --- 14. after_json shape -----------------------------------------------


def test_audit_after_json_carries_required_fields_for_human_path() -> None:
    rec = _make_recommendation()
    pol = _make_policy_decision(route="HUMAN_REQUIRED")
    hd = _make_human_decision(
        decision_type="APPROVE",
        selected_action_type="TRANSFER",
    )
    session, incident = _seed_with_incident(
        events=[_make_event()],
        recommendation=rec,
        policy_decision=pol,
        human_decisions=[hd],
    )

    execute_action_for_incident(session, INCIDENT_ID)

    audit = _by_type(session, AuditLog)[0]
    after = audit.after_json
    assert after["incident_id"] == incident.id
    assert after["action_attempt_id"] == _by_type(session, ActionAttempt)[
        0
    ].id
    assert after["action_type"] == "TRANSFER"
    assert after["status"] == STATUS_EXECUTED
    assert after["reason_code"] == REASON_STOCKOUT_SIMULATION_EXECUTED
    assert after["simulator_version"] == SIMULATOR_VERSION
    assert after["policy_decision_id"] == pol.id
    assert after["human_decision_id"] == hd.id


def test_audit_after_json_omits_human_decision_id_for_auto_execute() -> None:
    rec = _make_recommendation()
    pol = _make_policy_decision(route="AUTO_EXECUTE")
    session, _ = _seed_with_incident(
        events=[_make_event()],
        recommendation=rec,
        policy_decision=pol,
    )

    execute_action_for_incident(session, INCIDENT_ID)

    audit = _by_type(session, AuditLog)[0]
    after = audit.after_json
    assert "human_decision_id" not in after
    assert after["policy_decision_id"] == pol.id


# --- Latest human decision selection: newest wins -----------------------


def test_latest_human_decision_drives_action_when_multiple_exist() -> None:
    rec = _make_recommendation()
    pol = _make_policy_decision(route="HUMAN_REQUIRED")
    older = _make_human_decision(
        hd_id="hdec_old",
        decision_type="APPROVE",
        selected_action_type="EXPEDITE",
        signed_at=T0,
    )
    newer = _make_human_decision(
        hd_id="hdec_new",
        decision_type="OVERRIDE",
        selected_action_type="COMPENSATE",
        rationale="late override",
        signed_at=T0 + timedelta(hours=1),
    )
    session, _ = _seed_with_incident(
        events=[_make_event()],
        recommendation=rec,
        policy_decision=pol,
        human_decisions=[older, newer],
    )

    result = execute_action_for_incident(session, INCIDENT_ID)

    attempts = _by_type(session, ActionAttempt)
    assert len(attempts) == 1
    assert attempts[0].action_type == "COMPENSATE"
    assert result.precondition_result.human_decision_id == "hdec_new"


# --- Result invariants --------------------------------------------------


def test_execute_action_result_is_frozen() -> None:
    import dataclasses

    assert dataclasses.is_dataclass(ExecuteActionResult)
    params = ExecuteActionResult.__dataclass_params__  # type: ignore[attr-defined]
    assert params.frozen is True


def test_execute_action_result_mutation_raises() -> None:
    import dataclasses

    rec = _make_recommendation()
    pol = _make_policy_decision(route="AUTO_EXECUTE")
    session, _ = _seed_with_incident(
        events=[_make_event()],
        recommendation=rec,
        policy_decision=pol,
    )
    result = execute_action_for_incident(session, INCIDENT_ID)
    with pytest.raises(dataclasses.FrozenInstanceError):
        result.action_attempt = None  # type: ignore[misc]


# --- Unknown incident → NotFoundError ----------------------------------


def test_missing_incident_raises_not_found() -> None:
    session = FakeSession()
    with pytest.raises(NotFoundError):
        execute_action_for_incident(session, "inc_does_not_exist")
    assert _by_type(session, ActionAttempt) == []
    assert _by_type(session, AuditLog) == []


# --- Actor validation --------------------------------------------------


def test_invalid_actor_type_raises_conflict_and_writes_nothing() -> None:
    rec = _make_recommendation()
    pol = _make_policy_decision(route="AUTO_EXECUTE")
    session, _ = _seed_with_incident(
        events=[_make_event()],
        recommendation=rec,
        policy_decision=pol,
    )
    with pytest.raises(ConflictError):
        execute_action_for_incident(
            session, INCIDENT_ID, actor_type="ROBOT"
        )
    assert _by_type(session, ActionAttempt) == []


def test_user_actor_without_actor_id_raises_conflict() -> None:
    rec = _make_recommendation()
    pol = _make_policy_decision(route="AUTO_EXECUTE")
    session, _ = _seed_with_incident(
        events=[_make_event()],
        recommendation=rec,
        policy_decision=pol,
    )
    with pytest.raises(ConflictError):
        execute_action_for_incident(
            session, INCIDENT_ID, actor_type="USER"
        )


def test_user_actor_with_actor_id_records_attribution() -> None:
    rec = _make_recommendation()
    pol = _make_policy_decision(route="AUTO_EXECUTE")
    session, _ = _seed_with_incident(
        events=[_make_event()],
        recommendation=rec,
        policy_decision=pol,
    )

    execute_action_for_incident(
        session,
        INCIDENT_ID,
        actor_type="USER",
        actor_id="user_ops_manager",
    )

    audit = _by_type(session, AuditLog)[0]
    assert audit.actor_type == "USER"
    assert audit.actor_id == "user_ops_manager"


# --- Incident status posture -------------------------------------------


def test_service_does_not_mutate_incident_status() -> None:
    rec = _make_recommendation()
    pol = _make_policy_decision(route="AUTO_EXECUTE")
    session, incident = _seed_with_incident(
        events=[_make_event()],
        recommendation=rec,
        policy_decision=pol,
    )
    original_status = incident.status

    execute_action_for_incident(session, INCIDENT_ID)

    assert incident.status == original_status


# --- 15. Repository surface --------------------------------------------


_REPO_PATH = (
    Path(__file__).resolve().parent.parent
    / "app"
    / "repositories"
    / "action_attempts.py"
)
_SERVICE_PATH = (
    Path(__file__).resolve().parent.parent
    / "app"
    / "services"
    / "action_execution.py"
)


def test_repository_exposes_only_append_only_helpers() -> None:
    tree = ast.parse(_REPO_PATH.read_text(encoding="utf-8"))
    public_funcs = sorted(
        node.name
        for node in ast.iter_child_nodes(tree)
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        and not node.name.startswith("_")
    )
    assert public_funcs == ["add", "get_by_id", "list_for_incident"], (
        f"action_attempts repo must expose only append-only helpers; "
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


# --- 16. No commit / rollback in service or repository -----------------


@pytest.mark.parametrize("path", [_REPO_PATH, _SERVICE_PATH])
def test_module_does_not_call_commit_or_rollback(path: Path) -> None:
    body = path.read_text(encoding="utf-8")
    # Strip the module docstring so explanatory prose ("does not
    # commit / rollback") is not flagged.
    import re

    no_doc = re.sub(r'^\s*""".*?"""', "", body, count=1, flags=re.DOTALL)
    for forbidden in (".commit(", ".rollback("):
        assert forbidden not in no_doc, (
            f"{path.name} must not call {forbidden!r}; transaction "
            "boundaries belong to the FastAPI dependency."
        )


# --- No observed_outcomes import in service or repository -------------


@pytest.mark.parametrize("path", [_REPO_PATH, _SERVICE_PATH])
def test_module_does_not_reference_observed_outcomes(path: Path) -> None:
    """AST scan: no `ObservedOutcome` / `observed_outcomes` import,
    name reference, attribute access, or function call exists in
    the module's executable code. Function and module docstrings
    are allowed to mention these symbols when documenting the M5.5
    boundary.
    """
    tree = ast.parse(path.read_text(encoding="utf-8"))
    forbidden_names = {"ObservedOutcome", "observed_outcomes"}

    def _is_docstring(node: ast.AST) -> bool:
        # An ast.Expr whose value is an ast.Constant string immediately
        # inside a module / function / class body is a docstring.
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
        # Skip docstring string constants.
        if isinstance(node, ast.Constant) and id(node) in docstring_const_ids:
            continue
        if isinstance(node, ast.Name) and node.id in forbidden_names:
            offenders.append(f"Name {node.id} at line {node.lineno}")
        elif (
            isinstance(node, ast.Attribute) and node.attr in forbidden_names
        ):
            offenders.append(
                f"Attribute .{node.attr} at line {node.lineno}"
            )
        elif isinstance(node, ast.Import):
            for alias in node.names:
                if any(
                    name in alias.name for name in forbidden_names
                ):
                    offenders.append(
                        f"Import {alias.name} at line {node.lineno}"
                    )
        elif isinstance(node, ast.ImportFrom):
            module = node.module or ""
            if any(name in module for name in forbidden_names):
                offenders.append(
                    f"ImportFrom {module} at line {node.lineno}"
                )
            for alias in node.names:
                if alias.name in forbidden_names:
                    offenders.append(
                        f"ImportFrom name {alias.name} at line "
                        f"{node.lineno}"
                    )

    assert not offenders, (
        f"{path.name} must not reference ObservedOutcome / "
        f"observed_outcomes in M5.4.1; offenders: {offenders}"
    )


# --- 20. No L1 / Path B/C / LLM imports --------------------------------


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


# --- 17-18. M5.4.1 itself adds no route; M5.4.2 owns the wrapper -------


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
        # AST-level check on imports — docstrings cannot smuggle a
        # real `from fastapi import APIRouter`.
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


def test_execute_action_route_exists_exactly_once_and_is_post_only() -> None:
    """The M5.4.2 route is registered exactly once on `/ops/incidents/
    {incident_id}/execute-action` with method POST. PUT/PATCH/DELETE
    on the same path are forbidden."""
    matches: list[tuple[str, str]] = []
    for route in app.routes:
        if not isinstance(route, Route):
            continue
        if route.path != "/ops/incidents/{incident_id}/execute-action":
            continue
        for method in route.methods or set():
            if method in {"GET", "POST", "PUT", "PATCH", "DELETE"}:
                matches.append((route.path, method))
    assert matches == [
        ("/ops/incidents/{incident_id}/execute-action", "POST")
    ], f"unexpected execute-action registrations: {matches}"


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
def test_no_put_patch_delete_under_ops_after_m5_4_1(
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
