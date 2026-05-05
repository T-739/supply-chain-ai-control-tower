"""M5.6 close-incident lifecycle guard tests.

Service-level tests covering the M5.6 invariant: an incident may
only enter the operational-close status `RESOLVED` after at least
one `action_attempts` row + one `observed_outcomes` row exist for
the incident. Also covers a full supervised stockout chain
asserting the audit timeline order.

The matching graph-mechanics test in `test_incidents_api.py`
already exercises the M2.6 transition graph; the lifecycle
invariant is locked here.
"""

from __future__ import annotations

import ast
import re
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
from backend_ops.app.services import incidents as incidents_service
from backend_ops.app.services.incidents import (
    CLOSE_INCIDENT_TERMINAL_STATUS,
    REASON_CLOSE_INCIDENT_REQUIRES_ACTION_ATTEMPT,
    REASON_CLOSE_INCIDENT_REQUIRES_OBSERVED_OUTCOME,
    STATUS_TRANSITIONED_AUDIT_NAME,
    transition_incident_status,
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
    """Session stand-in for the M5.6 lifecycle guard.

    Mirrors the M5.4.1 / M5.5.1 fake-session pattern. Implements
    `add` / `get` / `flush` / `execute(Select(...))` for the
    surface the M2.6 service + the M5 repositories touch. The
    service must NOT call `commit` / `rollback`: this fake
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


INCIDENT_ID = "inc_m5_6_probe"
ATTEMPT_ID = "act_m5_6_001"
OUTCOME_ID = "out_m5_6_001"
T0 = datetime(2026, 5, 4, tzinfo=timezone.utc)


def _make_incident(*, status: str = "ACTION_SUBMITTED") -> Incident:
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
    attempt_id: str = ATTEMPT_ID,
    incident_id: str = INCIDENT_ID,
    status: str = "EXECUTED",
) -> ActionAttempt:
    return ActionAttempt(
        id=attempt_id,
        incident_id=incident_id,
        action_type="TRANSFER",
        status=status,
        request_payload_json={"action_type": "TRANSFER"},
        response_payload_json={"executed": True},
        completed_at=T0,
        created_at=T0,
    )


def _make_outcome(
    *,
    outcome_id: str = OUTCOME_ID,
    incident_id: str = INCIDENT_ID,
    attempt_id: str = ATTEMPT_ID,
) -> ObservedOutcome:
    return ObservedOutcome(
        id=outcome_id,
        incident_id=incident_id,
        action_attempt_id=attempt_id,
        cost_actual=100.0,
        sla_preserved=True,
        delay_hours=4.0,
        customer_impact="transferred_fulfilment",
        outcome_status="RESOLVED",
        recorded_at=T0,
    )


def _by_type(session: FakeSession, cls: type) -> list[Any]:
    return [obj for obj in session.added if isinstance(obj, cls)]


def _seed(
    *,
    incident: Incident | None = None,
    attempt: ActionAttempt | None = None,
    outcome: ObservedOutcome | None = None,
) -> tuple[FakeSession, Incident]:
    session = FakeSession()
    inc = incident or _make_incident()
    session.seed(inc)
    if attempt is not None:
        session.seed(attempt)
    if outcome is not None:
        session.seed(outcome)
    return session, inc


# --- 1. Cannot RESOLVED with no action_attempt ---------------------------


def test_cannot_resolve_without_action_attempt() -> None:
    session, incident = _seed()  # no attempt, no outcome
    with pytest.raises(ConflictError) as exc:
        transition_incident_status(
            session,
            incident_id=INCIDENT_ID,
            target_status="RESOLVED",
            audit_log_id="aud_m5_6_a",
        )
    assert REASON_CLOSE_INCIDENT_REQUIRES_ACTION_ATTEMPT in str(exc.value)
    # No mutation, no audit row.
    assert incident.status == "ACTION_SUBMITTED"
    assert _by_type(session, AuditLog) == []


# --- 2. Cannot RESOLVED with action_attempt but no observed_outcome ----


def test_cannot_resolve_with_attempt_but_no_outcome() -> None:
    session, incident = _seed(attempt=_make_attempt())
    with pytest.raises(ConflictError) as exc:
        transition_incident_status(
            session,
            incident_id=INCIDENT_ID,
            target_status="RESOLVED",
            audit_log_id="aud_m5_6_b",
        )
    assert REASON_CLOSE_INCIDENT_REQUIRES_OBSERVED_OUTCOME in str(exc.value)
    assert incident.status == "ACTION_SUBMITTED"
    assert _by_type(session, AuditLog) == []


# --- 3. Can RESOLVED once both exist ------------------------------------


def test_can_resolve_after_attempt_and_outcome() -> None:
    session, incident = _seed(
        attempt=_make_attempt(),
        outcome=_make_outcome(),
    )
    result = transition_incident_status(
        session,
        incident_id=INCIDENT_ID,
        target_status="RESOLVED",
        audit_log_id="aud_m5_6_c",
        actor_type="USER",
        actor_id="user_ops_manager",
    )
    assert incident.status == CLOSE_INCIDENT_TERMINAL_STATUS == "RESOLVED"
    assert result.audit_log.event_name == STATUS_TRANSITIONED_AUDIT_NAME


# --- 4. Successful resolve writes exactly one status-transition audit ---


def test_resolve_writes_exactly_one_status_transition_audit() -> None:
    session, _ = _seed(attempt=_make_attempt(), outcome=_make_outcome())
    transition_incident_status(
        session,
        incident_id=INCIDENT_ID,
        target_status="RESOLVED",
        audit_log_id="aud_m5_6_d",
    )
    audits = _by_type(session, AuditLog)
    assert len(audits) == 1
    assert audits[0].event_name == STATUS_TRANSITIONED_AUDIT_NAME


# --- 5. Resolve does not mutate action_attempt rows --------------------


def test_resolve_does_not_mutate_action_attempt() -> None:
    attempt = _make_attempt()
    snapshot = {
        "status": attempt.status,
        "action_type": attempt.action_type,
        "request_payload_json": dict(attempt.request_payload_json),
        "response_payload_json": dict(attempt.response_payload_json),
        "completed_at": attempt.completed_at,
    }
    session, _ = _seed(attempt=attempt, outcome=_make_outcome())
    transition_incident_status(
        session,
        incident_id=INCIDENT_ID,
        target_status="RESOLVED",
        audit_log_id="aud_m5_6_e",
    )
    assert attempt.status == snapshot["status"]
    assert attempt.action_type == snapshot["action_type"]
    assert attempt.request_payload_json == snapshot["request_payload_json"]
    assert attempt.response_payload_json == snapshot["response_payload_json"]
    assert attempt.completed_at == snapshot["completed_at"]


# --- 6. Resolve does not mutate observed_outcome rows ------------------


def test_resolve_does_not_mutate_observed_outcome() -> None:
    outcome = _make_outcome()
    snapshot = {
        "cost_actual": outcome.cost_actual,
        "sla_preserved": outcome.sla_preserved,
        "delay_hours": outcome.delay_hours,
        "customer_impact": outcome.customer_impact,
        "outcome_status": outcome.outcome_status,
        "recorded_at": outcome.recorded_at,
    }
    session, _ = _seed(attempt=_make_attempt(), outcome=outcome)
    transition_incident_status(
        session,
        incident_id=INCIDENT_ID,
        target_status="RESOLVED",
        audit_log_id="aud_m5_6_f",
    )
    assert outcome.cost_actual == snapshot["cost_actual"]
    assert outcome.sla_preserved == snapshot["sla_preserved"]
    assert outcome.delay_hours == snapshot["delay_hours"]
    assert outcome.customer_impact == snapshot["customer_impact"]
    assert outcome.outcome_status == snapshot["outcome_status"]
    assert outcome.recorded_at == snapshot["recorded_at"]


# --- 7. Full supervised HUMAN_REQUIRED chain timeline ------------------


def test_full_human_required_chain_audit_timeline_in_order() -> None:
    """Synthesize the supervised audit chain row-by-row in the
    same session and confirm the M5.6 RESOLVED transition lands
    at the end. The lifecycle guard runs as part of the final
    status-transition call. Earlier audit rows are pre-seeded
    rather than re-running the full M3.6 / M2.7 / M5.4.1 / M5.5.1
    services, since each of those is locked by its own dedicated
    test file. Here we verify that:

    - `recommendation.run` → `incident.human_decision.signed` →
      `action.execution.attempted` → `outcome.observed.recorded` →
      `incident.status.transitioned`
      is the audit timeline ordering after the full chain;
    - the M5.6 guard fires only at the final step;
    - no second `incident.status.transitioned` row is written.
    """
    incident = _make_incident(status="ACTION_SUBMITTED")
    pre_seeded_audits = [
        AuditLog(
            id="aud_chain_rec",
            incident_id=INCIDENT_ID,
            actor_type="USER",
            actor_id="user_ops_manager",
            event_name="recommendation.run",
            before_json=None,
            after_json={"incident_id": INCIDENT_ID},
            created_at=T0,
        ),
        AuditLog(
            id="aud_chain_human",
            incident_id=INCIDENT_ID,
            actor_type="USER",
            actor_id="user_ops_manager",
            event_name="incident.human_decision.signed",
            before_json=None,
            after_json={"incident_id": INCIDENT_ID},
            created_at=T0.replace(minute=1),
        ),
        AuditLog(
            id="aud_chain_action",
            incident_id=INCIDENT_ID,
            actor_type="USER",
            actor_id="user_ops_manager",
            event_name="action.execution.attempted",
            before_json=None,
            after_json={"incident_id": INCIDENT_ID},
            created_at=T0.replace(minute=2),
        ),
        AuditLog(
            id="aud_chain_outcome",
            incident_id=INCIDENT_ID,
            actor_type="USER",
            actor_id="user_ops_manager",
            event_name="outcome.observed.recorded",
            before_json=None,
            after_json={"incident_id": INCIDENT_ID},
            created_at=T0.replace(minute=3),
        ),
    ]
    session = FakeSession()
    session.seed(incident, _make_attempt(), _make_outcome())
    for row in pre_seeded_audits:
        session.seed(row)

    # Final M5.6 transition. With seeded action_attempt + outcome
    # the guard passes and the audit row appends.
    transition_incident_status(
        session,
        incident_id=INCIDENT_ID,
        target_status="RESOLVED",
        audit_log_id="aud_chain_resolve",
        actor_type="USER",
        actor_id="user_ops_manager",
        now=T0.replace(minute=4),
    )

    # Read the timeline from the audit_logs repository.
    from backend_ops.app.repositories import (
        audit_logs as audit_logs_repo,
    )

    timeline = list(audit_logs_repo.list_for_incident(session, INCIDENT_ID))
    names = [row.event_name for row in timeline]
    assert names == [
        "recommendation.run",
        "incident.human_decision.signed",
        "action.execution.attempted",
        "outcome.observed.recorded",
        "incident.status.transitioned",
    ], names
    assert incident.status == "RESOLVED"


# --- 8. Full AUTO_EXECUTE chain timeline -------------------------------


def test_full_auto_execute_chain_audit_timeline_in_order() -> None:
    """Same as the HUMAN_REQUIRED test but without the
    `incident.human_decision.signed` row. AUTO_EXECUTE skips the
    human-gate step but still produces the rest of the chain.
    """
    incident = _make_incident(status="ACTION_SUBMITTED")
    pre_seeded_audits = [
        AuditLog(
            id="aud_auto_rec",
            incident_id=INCIDENT_ID,
            actor_type="USER",
            actor_id="user_ops_manager",
            event_name="recommendation.run",
            before_json=None,
            after_json={"incident_id": INCIDENT_ID},
            created_at=T0,
        ),
        AuditLog(
            id="aud_auto_action",
            incident_id=INCIDENT_ID,
            actor_type="USER",
            actor_id="user_ops_manager",
            event_name="action.execution.attempted",
            before_json=None,
            after_json={"incident_id": INCIDENT_ID},
            created_at=T0.replace(minute=2),
        ),
        AuditLog(
            id="aud_auto_outcome",
            incident_id=INCIDENT_ID,
            actor_type="USER",
            actor_id="user_ops_manager",
            event_name="outcome.observed.recorded",
            before_json=None,
            after_json={"incident_id": INCIDENT_ID},
            created_at=T0.replace(minute=3),
        ),
    ]
    session = FakeSession()
    session.seed(incident, _make_attempt(), _make_outcome())
    for row in pre_seeded_audits:
        session.seed(row)

    transition_incident_status(
        session,
        incident_id=INCIDENT_ID,
        target_status="RESOLVED",
        audit_log_id="aud_auto_resolve",
        actor_type="USER",
        actor_id="user_ops_manager",
        now=T0.replace(minute=4),
    )

    from backend_ops.app.repositories import (
        audit_logs as audit_logs_repo,
    )

    timeline = list(audit_logs_repo.list_for_incident(session, INCIDENT_ID))
    names = [row.event_name for row in timeline]
    assert names == [
        "recommendation.run",
        "action.execution.attempted",
        "outcome.observed.recorded",
        "incident.status.transitioned",
    ], names
    assert incident.status == "RESOLVED"


# --- Resolve from earlier statuses still requires evidence -----------


@pytest.mark.parametrize("from_status", ["OPEN", "WAITING_HUMAN"])
def test_earlier_statuses_to_resolved_still_require_evidence(
    from_status: str,
) -> None:
    session, incident = _seed(incident=_make_incident(status=from_status))
    with pytest.raises(ConflictError) as exc:
        transition_incident_status(
            session,
            incident_id=INCIDENT_ID,
            target_status="RESOLVED",
            audit_log_id=f"aud_m5_6_{from_status.lower()}",
        )
    assert REASON_CLOSE_INCIDENT_REQUIRES_ACTION_ATTEMPT in str(exc.value)
    assert incident.status == from_status


# --- RESOLVED → CLOSED is not re-guarded -----------------------------


def test_resolved_to_closed_does_not_require_re_evidence() -> None:
    """The archival `RESOLVED → CLOSED` step does not re-fire the
    guard. By design: operational evidence is append-only, so by
    the time the incident sits at RESOLVED the rows already
    exist (and the test seeds them anyway for parity)."""
    session, incident = _seed(
        incident=_make_incident(status="RESOLVED"),
        attempt=_make_attempt(),
        outcome=_make_outcome(),
    )
    transition_incident_status(
        session,
        incident_id=INCIDENT_ID,
        target_status="CLOSED",
        audit_log_id="aud_m5_6_archive",
    )
    assert incident.status == "CLOSED"


def test_resolved_to_closed_with_no_evidence_also_succeeds() -> None:
    """Defensive: if a future migration somehow seeds an incident
    in `RESOLVED` without evidence, archival to `CLOSED` still
    works — the guard intentionally does not re-fire here."""
    session, incident = _seed(
        incident=_make_incident(status="RESOLVED"),
    )  # no attempt / no outcome
    transition_incident_status(
        session,
        incident_id=INCIDENT_ID,
        target_status="CLOSED",
        audit_log_id="aud_m5_6_archive_2",
    )
    assert incident.status == "CLOSED"


# --- Reason-code vocabulary is closed --------------------------------


def test_reason_code_vocabulary_is_closed_and_exact() -> None:
    assert (
        REASON_CLOSE_INCIDENT_REQUIRES_ACTION_ATTEMPT
        == "CLOSE_INCIDENT_REQUIRES_ACTION_ATTEMPT"
    )
    assert (
        REASON_CLOSE_INCIDENT_REQUIRES_OBSERVED_OUTCOME
        == "CLOSE_INCIDENT_REQUIRES_OBSERVED_OUTCOME"
    )
    assert CLOSE_INCIDENT_TERMINAL_STATUS == "RESOLVED"


# --- Unknown incident still 404 even before guard --------------------


def test_unknown_incident_raises_not_found_before_guard() -> None:
    session = FakeSession()
    with pytest.raises(NotFoundError):
        transition_incident_status(
            session,
            incident_id="inc_does_not_exist",
            target_status="RESOLVED",
            audit_log_id="aud_unused",
        )
    assert _by_type(session, AuditLog) == []


# --- 9. Module-level boundary checks --------------------------------


_SERVICE_PATH = (
    Path(__file__).resolve().parent.parent
    / "app"
    / "services"
    / "incidents.py"
)


def test_service_module_does_not_call_commit_or_rollback() -> None:
    body = _SERVICE_PATH.read_text(encoding="utf-8")
    no_doc = re.sub(r'^\s*""".*?"""', "", body, count=1, flags=re.DOTALL)
    for forbidden in (".commit(", ".rollback("):
        assert forbidden not in no_doc, (
            f"services/incidents.py must not call {forbidden!r}; "
            "transaction boundaries belong to the FastAPI dependency."
        )


def test_service_module_does_not_import_l1_or_path_bc_or_llm_sdks() -> None:
    tree = ast.parse(_SERVICE_PATH.read_text(encoding="utf-8"))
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
        f"services/incidents.py imports forbidden module(s): "
        f"{offenders}"
    )


def test_service_module_executable_has_no_l1_or_oracle_truth_references() -> None:
    """AST scan: no `OracleTruth` symbol or `data/cases` /
    `evaluation.py` / `action_code_mapper` string appears in the
    service's executable code. Module / function docstrings are
    allowed to mention these for boundary documentation.
    """
    tree = ast.parse(_SERVICE_PATH.read_text(encoding="utf-8"))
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
        elif isinstance(node, ast.ImportFrom):
            module = node.module or ""
            for sub in forbidden_string_substrings:
                if sub in module:
                    offenders.append(
                        f"ImportFrom {module} at line {node.lineno}"
                    )

    assert not offenders, (
        f"services/incidents.py executable code references L1 / "
        f"OracleTruth: {offenders}"
    )


# --- 10-11. Route surface unchanged; B5 GET-only preserved -----------


def test_route_surface_unchanged_after_m5_6() -> None:
    """M5.6 historical pin — kept and extended to admit the M6.2
    supply-network foundation routes (M6.2 was scoped to add three
    new entries deliberately; this assertion is the canonical
    record that nothing else slipped in alongside them).
    """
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
        f"M5.6 must not register any new /ops route beyond the "
        f"M6.2 supply-network foundation; unexpected diff: "
        f"{actual ^ expected}"
    )


@pytest.mark.parametrize("forbidden_method", ["PUT", "PATCH", "DELETE"])
def test_no_put_patch_delete_under_ops_after_m5_6(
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
