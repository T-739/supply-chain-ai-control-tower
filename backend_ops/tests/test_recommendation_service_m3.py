"""M3.6a recommendation run service tests.

The service composes the M3.4 stockout kernel and the M3.5 policy
gate into a single transactional write that produces 1
recommendation + 1 policy decision + 1 audit row. Tests use a
hand-rolled fake session that supports `add` / `get` / `flush` plus
the small `select(...)` surface the events repository touches —
SQLite cannot be used because the M2 / M3 ORM models pin
`payload_json` and friends to PostgreSQL JSONB.
"""

from __future__ import annotations

import ast
import copy
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy.sql import Select

from backend_ops.app.core.exceptions import ConflictError, NotFoundError
from backend_ops.app.core.prompt_version_constants import (
    PROMPT_REGRESSION_PASSING,
    STOCKOUT_RECOMMENDER_CHANGE_NOTE,
    STOCKOUT_RECOMMENDER_PROMPT_ID,
    STOCKOUT_RECOMMENDER_PROMPT_VERSION,
    STOCKOUT_RECOMMENDER_PROMPT_VERSION_ID,
    STOCKOUT_RECOMMENDER_TARGET_AGENT,
)
from backend_ops.app.models.operations import AuditLog, Event, Incident
from backend_ops.app.models.prompt_versions import PromptVersion
from backend_ops.app.models.recommendations import (
    PolicyDecision,
    Recommendation,
)
from backend_ops.app.services import recommendations as rec_service
from backend_ops.app.services.recommendations import (
    RECOMMENDATION_RUN_AUDIT_NAME,
    RunRecommendationResult,
    build_stockout_input_from_incident_and_events,
    run_stockout_recommendation,
)


def _default_prompt_version() -> PromptVersion:
    return PromptVersion(
        id=STOCKOUT_RECOMMENDER_PROMPT_VERSION_ID,
        prompt_id=STOCKOUT_RECOMMENDER_PROMPT_ID,
        prompt_version=STOCKOUT_RECOMMENDER_PROMPT_VERSION,
        target_agent=STOCKOUT_RECOMMENDER_TARGET_AGENT,
        change_note=STOCKOUT_RECOMMENDER_CHANGE_NOTE,
        regression_status=PROMPT_REGRESSION_PASSING,
        created_at=datetime(2026, 5, 1, 0, 0, 0, tzinfo=timezone.utc),
    )


@pytest.fixture(autouse=True)
def _patch_prompt_version_lookup(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Autouse: stub the M3.9b prompt-version lookup for every M3.6a
    service test so the run service finds a default PromptVersion.

    Tests that want to exercise the "no PASSING prompt version
    registered → ConflictError" path can re-patch the lookup to
    return `None`.
    """
    pv = _default_prompt_version()
    monkeypatch.setattr(
        "backend_ops.app.repositories.prompt_versions."
        "get_latest_passing_for_target_agent",
        lambda session, target_agent: pv,
    )


# --- Fake session ----------------------------------------------------------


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
    """Session stand-in for the recommendation run service.

    Implements the surface the service touches:

    - `add(obj)` — capture inserted ORM objects.
    - `get(model, id)` — point lookup.
    - `flush()` — populate server-default timestamps so callers can
      serialize the new rows.
    - `execute(select(Event)...)` — return seeded events for the
      `events_repo.list_for_incident` path. The events are sorted
      against the statement's `order_by` clause in Python so the
      service sees the same ordering it would see against Postgres.

    Deliberately does NOT implement `commit` or `rollback`: the
    service must not call them. Any attempt would raise
    `AttributeError` and fail the test.
    """

    def __init__(self) -> None:
        self.added: list[Any] = []
        self._rows_by_pk: dict[tuple[type, str], Any] = {}
        self.flush_count = 0

    # Test-side helpers ----------------------------------------------------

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
        now = datetime(2026, 5, 1, 12, 0, 0, tzinfo=timezone.utc)
        for obj in self.added:
            if isinstance(obj, Incident):
                if obj.created_at is None:
                    obj.created_at = now
                if obj.updated_at is None:
                    obj.updated_at = now
            elif isinstance(obj, Event):
                if obj.received_at is None:
                    obj.received_at = now
            elif isinstance(obj, AuditLog):
                if obj.created_at is None:
                    obj.created_at = now
            elif isinstance(obj, Recommendation):
                if obj.created_at is None:
                    obj.created_at = now
            elif isinstance(obj, PolicyDecision):
                if obj.created_at is None:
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
            "recommendations": Recommendation,
            "policy_decisions": PolicyDecision,
            "audit_logs": AuditLog,
            "incidents": Incident,
        }[table.name]
        rows = [
            row for (cls, _pk), row in self._rows_by_pk.items()
            if cls is model and self._matches_where(row, stmt)
        ]
        rows = self._apply_order_by(rows, stmt)
        if stmt._limit_clause is not None:
            rows = rows[: int(stmt._limit_clause.value)]
        return _FakeResult(rows)

    # Internals -----------------------------------------------------------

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


# --- Row factories ---------------------------------------------------------


def _utc(year: int, month: int, day: int, *, hour: int = 0) -> datetime:
    return datetime(year, month, day, hour, tzinfo=timezone.utc)


def _make_incident(
    *,
    incident_id: str = "inc_a",
    incident_type: str = "stockout",
    severity: str = "MEDIUM",
    status: str = "OPEN",
) -> Incident:
    return Incident(
        id=incident_id,
        organization_id="org_demo",
        title="seeded test incident",
        incident_type=incident_type,
        severity=severity,
        status=status,
    )


def _make_event(
    *,
    event_id: str,
    incident_id: str,
    received_at: datetime,
    payload: dict[str, Any] | None,
) -> Event:
    return Event(
        id=event_id,
        incident_id=incident_id,
        event_type="stockout.detected",
        source_type="MANUAL",
        payload_json=payload,
        received_at=received_at,
    )


def _seed_with_incident(
    *,
    incident_id: str = "inc_a",
    severity: str = "MEDIUM",
    incident_type: str = "stockout",
    events: list[Event] | None = None,
) -> tuple[FakeSession, Incident]:
    session = FakeSession()
    incident = _make_incident(
        incident_id=incident_id,
        severity=severity,
        incident_type=incident_type,
    )
    session.seed(incident)
    if events:
        session.seed(*events)
    return session, incident


# --- A. Happy path --------------------------------------------------------


def test_run_creates_exactly_one_recommendation_one_policy_decision_one_audit() -> None:
    session, _ = _seed_with_incident(
        events=[
            _make_event(
                event_id="evt_1",
                incident_id="inc_a",
                received_at=_utc(2026, 5, 1),
                payload={
                    "stockout_units": 10,
                    "affected_order_count": 2,
                    "has_alternate_warehouse": True,
                    "transfer_eta_hours": 4.0,
                    "sla_hours_remaining": 12.0,
                },
            )
        ],
    )
    result = run_stockout_recommendation(session, "inc_a")

    recs = [o for o in session.added if isinstance(o, Recommendation)]
    pols = [o for o in session.added if isinstance(o, PolicyDecision)]
    audits = [o for o in session.added if isinstance(o, AuditLog)]
    assert len(recs) == 1
    assert len(pols) == 1
    assert len(audits) == 1
    assert isinstance(result, RunRecommendationResult)
    assert result.recommendation is recs[0]
    assert result.policy_decision is pols[0]
    assert result.audit_log is audits[0]


def test_recommendation_fields_map_from_kernel_draft() -> None:
    session, _ = _seed_with_incident(
        events=[
            _make_event(
                event_id="evt_1",
                incident_id="inc_a",
                received_at=_utc(2026, 5, 1),
                payload={
                    "stockout_units": 10,
                    "has_alternate_warehouse": True,
                    "transfer_eta_hours": 4.0,
                },
            )
        ],
    )
    result = run_stockout_recommendation(session, "inc_a")
    rec = result.recommendation

    assert rec.incident_id == "inc_a"
    assert rec.id.startswith("rec_")
    assert isinstance(rec.governance_truth_json, dict)
    assert "risk_level" in rec.governance_truth_json
    assert rec.governance_truth_json["recommended_action"] == "TRANSFER"
    assert rec.operations_output_json["incident_type"] == "stockout"
    assert rec.operations_output_json["recommended_action"] == "TRANSFER"
    assert "candidate_costs" in rec.cost_output_json
    assert (
        rec.retrieval_evidence_json["mode"]
        == "rules_only_no_retrieval"
    )
    assert rec.model_version == "stockout_rules_v1"
    assert rec.policy_version == "stockout_policy_v1"


def test_policy_decision_fields_map_from_policy_gate() -> None:
    session, _ = _seed_with_incident(
        severity="HIGH",
        events=[
            _make_event(
                event_id="evt_1",
                incident_id="inc_a",
                received_at=_utc(2026, 5, 1),
                payload={
                    "stockout_units": 10,
                    "has_alternate_warehouse": True,
                    "transfer_eta_hours": 4.0,
                },
            )
        ],
    )
    result = run_stockout_recommendation(session, "inc_a")
    pol = result.policy_decision

    assert pol.id.startswith("pdec_")
    assert pol.incident_id == "inc_a"
    assert pol.recommendation_id == result.recommendation.id
    assert pol.route == "HUMAN_REQUIRED"
    assert pol.risk_level == "HIGH"
    assert pol.reason_code == "HIGH_SEVERITY"
    assert pol.policy_version == "stockout_policy_v1"


def test_audit_after_json_contains_required_keys() -> None:
    session, _ = _seed_with_incident()
    result = run_stockout_recommendation(session, "inc_a")
    audit = result.audit_log

    assert audit.event_name == "recommendation.run"
    assert audit.event_name == RECOMMENDATION_RUN_AUDIT_NAME
    assert audit.incident_id == "inc_a"
    assert audit.id.startswith("aud_")
    assert isinstance(audit.after_json, dict)
    for required_key in (
        "recommendation_id",
        "policy_decision_id",
        "policy_route",
        "risk_level",
        "policy_version",
    ):
        assert required_key in audit.after_json, (
            f"audit after_json must include {required_key!r}; got "
            f"{sorted(audit.after_json)}"
        )
    assert (
        audit.after_json["recommendation_id"] == result.recommendation.id
    )
    assert (
        audit.after_json["policy_decision_id"] == result.policy_decision.id
    )


def test_run_flushes_session_once() -> None:
    session, _ = _seed_with_incident()
    run_stockout_recommendation(session, "inc_a")
    # `flush` is allowed (it just populates server defaults); commit
    # and rollback are not — the FakeSession would have raised had
    # the service called them.
    assert session.flush_count == 1


# --- B. Actor behavior ----------------------------------------------------


def test_actor_system_with_none_actor_id_is_accepted() -> None:
    session, _ = _seed_with_incident()
    result = run_stockout_recommendation(
        session, "inc_a", actor_type="SYSTEM", actor_id=None
    )
    assert result.audit_log.actor_type == "SYSTEM"
    assert result.audit_log.actor_id is None


def test_actor_user_with_actor_id_is_accepted_and_recorded_in_audit() -> None:
    session, _ = _seed_with_incident()
    result = run_stockout_recommendation(
        session,
        "inc_a",
        actor_type="USER",
        actor_id="user_ops_manager",
    )
    assert result.audit_log.actor_type == "USER"
    assert result.audit_log.actor_id == "user_ops_manager"


def test_actor_user_without_actor_id_is_rejected() -> None:
    session, _ = _seed_with_incident()
    with pytest.raises(ConflictError, match="actor_id"):
        run_stockout_recommendation(
            session, "inc_a", actor_type="USER", actor_id=None
        )
    # Nothing was written.
    assert session.added == []


def test_unsupported_actor_type_is_rejected() -> None:
    session, _ = _seed_with_incident()
    with pytest.raises(ConflictError, match="actor_type"):
        run_stockout_recommendation(
            session, "inc_a", actor_type="ROBOT"
        )
    assert session.added == []


# --- C. Error handling ----------------------------------------------------


def test_missing_incident_raises_not_found_and_writes_nothing() -> None:
    session = FakeSession()
    with pytest.raises(NotFoundError, match="inc_missing"):
        run_stockout_recommendation(session, "inc_missing")
    assert session.added == []


def test_non_stockout_incident_raises_conflict_and_writes_nothing() -> None:
    session, _ = _seed_with_incident(
        incident_type="carrier_delay", incident_id="inc_carrier"
    )
    with pytest.raises(ConflictError, match="stockout"):
        run_stockout_recommendation(session, "inc_carrier")
    assert session.added == []


def test_invalid_severity_raises_conflict_and_writes_nothing() -> None:
    session, _ = _seed_with_incident(severity="CRITICAL")
    with pytest.raises(ConflictError, match="severity"):
        run_stockout_recommendation(session, "inc_a")
    assert session.added == []


# --- D. Stockout input extraction -----------------------------------------


def test_latest_event_payload_is_used_for_input() -> None:
    session, incident = _seed_with_incident(
        events=[
            _make_event(
                event_id="evt_old",
                incident_id="inc_a",
                received_at=_utc(2026, 5, 1),
                payload={
                    "stockout_units": 1,
                    "has_alternate_warehouse": False,
                },
            ),
            _make_event(
                event_id="evt_new",
                incident_id="inc_a",
                received_at=_utc(2026, 5, 5),
                payload={
                    "stockout_units": 75,  # HIGH-risk threshold
                    "has_alternate_warehouse": True,
                    "transfer_eta_hours": 2.0,
                },
            ),
        ],
    )
    result = run_stockout_recommendation(session, "inc_a")
    assert result.recommendation.operations_output_json["stockout_units"] == 75
    # 75 >= 50 → kernel HIGH risk → policy HIGH_SEVERITY route.
    assert result.policy_decision.risk_level == "HIGH"


def test_missing_payload_fields_use_schema_defaults() -> None:
    session, incident = _seed_with_incident(
        events=[
            _make_event(
                event_id="evt_1",
                incident_id="inc_a",
                received_at=_utc(2026, 5, 1),
                payload={"stockout_units": 5},
            )
        ],
    )
    result = run_stockout_recommendation(session, "inc_a")
    rec = result.recommendation
    assert rec.operations_output_json["stockout_units"] == 5
    assert rec.operations_output_json["affected_order_count"] == 0
    # No SLA in payload → no SLA pressure → MEDIUM (units > 0).
    assert rec.governance_truth_json["risk_level"] == "MEDIUM"


def test_no_payload_at_all_falls_back_to_zero_stockout() -> None:
    session, _ = _seed_with_incident(
        events=[
            _make_event(
                event_id="evt_1",
                incident_id="inc_a",
                received_at=_utc(2026, 5, 1),
                payload=None,
            )
        ],
    )
    result = run_stockout_recommendation(session, "inc_a")
    assert result.recommendation.operations_output_json["stockout_units"] == 0
    assert (
        result.recommendation.governance_truth_json["recommended_action"]
        == "NO_ACTION"
    )


def test_no_events_at_all_falls_back_to_zero_stockout() -> None:
    session, _ = _seed_with_incident()
    result = run_stockout_recommendation(session, "inc_a")
    assert result.recommendation.operations_output_json["stockout_units"] == 0


def test_evidence_refs_include_incident_and_latest_event_ids() -> None:
    session, _ = _seed_with_incident(
        events=[
            _make_event(
                event_id="evt_1",
                incident_id="inc_a",
                received_at=_utc(2026, 5, 1),
                payload={"stockout_units": 5},
            ),
            _make_event(
                event_id="evt_2",
                incident_id="inc_a",
                received_at=_utc(2026, 5, 5),
                payload={"stockout_units": 5},
            ),
        ],
    )
    result = run_stockout_recommendation(session, "inc_a")
    refs = result.recommendation.governance_truth_json["evidence_refs"]
    assert "incident:inc_a" in refs
    assert "event:evt_2" in refs
    assert "event:evt_1" not in refs  # latest only


def test_build_helper_does_not_call_clock() -> None:
    """The pure builder must accept whatever the input provides for
    `sla_hours_remaining` (here `None`) and must NOT compute it from
    the wall clock. Asserted indirectly: with no SLA in payload, the
    risk classification uses only severity / units / orders signals.
    """
    incident = _make_incident()
    events = [
        _make_event(
            event_id="evt_1",
            incident_id="inc_a",
            received_at=_utc(2026, 5, 1),
            payload={"stockout_units": 1},
        )
    ]
    inp = build_stockout_input_from_incident_and_events(incident, events)
    assert inp.sla_hours_remaining is None


# --- E. Rerun / immutability ----------------------------------------------


def test_rerun_creates_two_separate_recommendations_and_pairs() -> None:
    session, _ = _seed_with_incident(
        events=[
            _make_event(
                event_id="evt_1",
                incident_id="inc_a",
                received_at=_utc(2026, 5, 1),
                payload={"stockout_units": 5},
            )
        ],
    )
    first = run_stockout_recommendation(session, "inc_a")
    second = run_stockout_recommendation(session, "inc_a")

    recs = [o for o in session.added if isinstance(o, Recommendation)]
    pols = [o for o in session.added if isinstance(o, PolicyDecision)]
    audits = [o for o in session.added if isinstance(o, AuditLog)]
    assert len(recs) == 2
    assert len(pols) == 2
    assert len(audits) == 2
    assert first.recommendation.id != second.recommendation.id
    assert first.policy_decision.id != second.policy_decision.id
    assert first.audit_log.id != second.audit_log.id


def test_rerun_does_not_mutate_first_governance_truth() -> None:
    session, _ = _seed_with_incident(
        events=[
            _make_event(
                event_id="evt_1",
                incident_id="inc_a",
                received_at=_utc(2026, 5, 1),
                payload={"stockout_units": 5},
            )
        ],
    )
    first = run_stockout_recommendation(session, "inc_a")
    snapshot = copy.deepcopy(first.recommendation.governance_truth_json)
    run_stockout_recommendation(session, "inc_a")
    assert first.recommendation.governance_truth_json == snapshot


def test_rerun_also_does_not_mutate_first_operations_or_cost_or_evidence_json() -> None:
    session, _ = _seed_with_incident(
        events=[
            _make_event(
                event_id="evt_1",
                incident_id="inc_a",
                received_at=_utc(2026, 5, 1),
                payload={"stockout_units": 5},
            )
        ],
    )
    first = run_stockout_recommendation(session, "inc_a")
    snapshots = (
        copy.deepcopy(first.recommendation.operations_output_json),
        copy.deepcopy(first.recommendation.cost_output_json),
        copy.deepcopy(first.recommendation.retrieval_evidence_json),
    )
    run_stockout_recommendation(session, "inc_a")
    assert first.recommendation.operations_output_json == snapshots[0]
    assert first.recommendation.cost_output_json == snapshots[1]
    assert first.recommendation.retrieval_evidence_json == snapshots[2]


def test_two_runs_with_identical_input_produce_identical_dump_modulo_ids() -> None:
    """Different ids each time, but the JSONB payloads should match
    byte-for-byte across reruns of identical input.
    """
    session, _ = _seed_with_incident(
        events=[
            _make_event(
                event_id="evt_1",
                incident_id="inc_a",
                received_at=_utc(2026, 5, 1),
                payload={"stockout_units": 5},
            )
        ],
    )
    a = run_stockout_recommendation(session, "inc_a")
    b = run_stockout_recommendation(session, "inc_a")
    assert json.dumps(
        a.recommendation.governance_truth_json, sort_keys=True
    ) == json.dumps(
        b.recommendation.governance_truth_json, sort_keys=True
    )


# --- F. Boundary / discipline ---------------------------------------------


_SERVICE_PATH = Path(rec_service.__file__).resolve()


def _module_top_level(name: str) -> str:
    return name.split(".", 1)[0]


def test_service_does_not_call_commit_or_rollback() -> None:
    tree = ast.parse(_SERVICE_PATH.read_text(encoding="utf-8"))
    offenders: list[tuple[int, str]] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute):
            if node.attr in {"commit", "rollback"}:
                offenders.append((node.lineno, node.attr))
    assert not offenders, (
        f"recommendations service must not call commit/rollback; "
        f"found: {offenders}"
    )


_SERVICE_FORBIDDEN_TOPS = {
    "data",
    "evaluation",
    "src",
    "scripts",
    "tools",
    "backend",  # B5 BFF
    "action_code_mapper",
}
_SERVICE_FORBIDDEN_FULL = {
    "data.cases",
    "src.evaluation",
    "src.action_code_mapper",
    "src.event_loop_c",
    "src.session",
}
_SERVICE_FORBIDDEN_PREFIXES = (
    "backend_ops.app.api",
    "backend_ops.app.db",
)


def test_service_does_not_import_api_or_db_dependency_or_research_or_l1() -> None:
    tree = ast.parse(_SERVICE_PATH.read_text(encoding="utf-8"))
    offenders: list[tuple[int, str]] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                top = _module_top_level(alias.name)
                if (
                    top in _SERVICE_FORBIDDEN_TOPS
                    or alias.name in _SERVICE_FORBIDDEN_FULL
                    or any(
                        alias.name.startswith(p + ".") or alias.name == p
                        for p in _SERVICE_FORBIDDEN_PREFIXES
                    )
                ):
                    offenders.append((node.lineno, alias.name))
        elif isinstance(node, ast.ImportFrom):
            if node.level and node.level > 0:
                continue
            if node.module is None:
                continue
            top = _module_top_level(node.module)
            if (
                top in _SERVICE_FORBIDDEN_TOPS
                or node.module in _SERVICE_FORBIDDEN_FULL
                or any(
                    node.module.startswith(p + ".") or node.module == p
                    for p in _SERVICE_FORBIDDEN_PREFIXES
                )
            ):
                offenders.append((node.lineno, node.module))
    assert not offenders, (
        f"recommendations service imports forbidden modules: {offenders}"
    )


def test_service_does_not_use_clock_random_or_uuid_directly() -> None:
    """The service composes the kernels (which are deterministic) and
    delegates ID generation to `core.ids` (which is the centralized
    UUID seam). The service module itself must not import `random`,
    `uuid`, `time`, or call `datetime.now` / `datetime.utcnow`.
    """
    tree = ast.parse(_SERVICE_PATH.read_text(encoding="utf-8"))
    forbidden_imports = {"random", "uuid", "secrets", "time", "os", "socket"}
    forbidden_attrs = {"now", "utcnow", "uuid4", "uuid1", "monotonic"}

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                assert alias.name not in forbidden_imports, (
                    f"recommendations service imports {alias.name!r}; "
                    "the kernels are deterministic — the service must not "
                    "introduce non-determinism either."
                )
        elif isinstance(node, ast.ImportFrom):
            if node.module in forbidden_imports:
                pytest.fail(
                    f"recommendations service from-imports {node.module!r}"
                )
        elif isinstance(node, ast.Attribute):
            if node.attr in forbidden_attrs:
                pytest.fail(
                    f"recommendations service references {node.attr!r}"
                )


# --- Route surface: M3.6a must not register a new HTTP route --------------


def test_no_new_route_registered_in_m3_6a() -> None:
    from starlette.routing import Route

    from backend_ops.app.main import app

    expected_paths = {
        "/ops/health",
        "/ops/incidents",
        "/ops/incidents/{incident_id}",
        "/ops/incidents/{incident_id}/events",
        "/ops/incidents/{incident_id}/status-transition",
        "/ops/incidents/{incident_id}/human-decision",
        "/ops/incidents/{incident_id}/audit",
        "/ops/incidents/{incident_id}/run-recommendation",
        # M5.4.2 — operator-triggered execute-action endpoint.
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
    actual_paths = {
        route.path for route in app.routes
        if isinstance(route, Route) and route.path.startswith("/ops")
    }
    assert actual_paths == expected_paths, (
        "M3.6a must leave the surface intact (now M5 + M6.2 routes). "
        f"Extra: {actual_paths - expected_paths}; "
        f"Missing: {expected_paths - actual_paths}"
    )


@pytest.mark.parametrize("forbidden_method", ["PUT", "PATCH", "DELETE"])
def test_no_put_patch_delete_under_ops_in_m3_6a(forbidden_method: str) -> None:
    from starlette.routing import Route

    from backend_ops.app.main import app

    offenders: list[str] = []
    for route in app.routes:
        if not isinstance(route, Route):
            continue
        if not route.path.startswith("/ops"):
            continue
        if forbidden_method in (route.methods or set()):
            offenders.append(route.path)
    assert not offenders, (
        f"M3.6a must not introduce {forbidden_method} under /ops; "
        f"offenders: {offenders}"
    )
