"""M7.2a evidence-snapshot collector tests.

Service-level tests for the read-only collector at
`backend_ops/app/services/evidence_snapshot.py`.

Coverage:

1. Happy path — RESOLVED stockout incident with related rows.
2. Status guard — OPEN / WAITING_HUMAN / ACTION_SUBMITTED rejected;
   RESOLVED + CLOSED accepted.
3. Missing incident — `NotFoundError`.
4. Ordering — events / recommendations / audit_logs are returned in
   the M7.1-contract ASC order regardless of insertion order.
5. Write-free invariant — collector never adds objects, flushes,
   commits, or rolls back the session.
6. Audit-log scope — only `entity_type='INCIDENT'` rows for the
   given incident are returned. SUPPLY_NETWORK rows are excluded.
7. Forbidden-content rejection — chain_of_thought, case_id, L1
   path, api_key, and secret payloads are rejected.
8. Future surface — no `evidence_exports` model / route / file is
   introduced by this slice.
9. Boundary — `backend_ops/app/services/evidence_snapshot.py` and
   `backend_ops/app/schemas/evidence_export.py` do not import any
   forbidden top-level package.
"""

from __future__ import annotations

import ast
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy.sql import Select
from sqlalchemy.sql.elements import BinaryExpression, BooleanClauseList
from sqlalchemy.sql.operators import and_ as and_op
from sqlalchemy.sql.operators import eq as eq_op
from starlette.routing import Route

from backend_ops.app.core.exceptions import NotFoundError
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
from backend_ops.app.schemas.evidence_export import (
    SingleIncidentEvidenceSnapshot,
)
from backend_ops.app.services import evidence_snapshot as snapshot_service
from backend_ops.app.services.evidence_snapshot import (
    EXPORTABLE_INCIDENT_STATUSES,
    EvidenceSnapshotForbiddenContentError,
    EvidenceSnapshotNotExportableError,
    NON_EXPORTABLE_REJECTED_STATUSES,
    collect_single_incident_evidence_snapshot,
    validate_snapshot_has_no_forbidden_export_content,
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


_TABLE_TO_MODEL = {
    "events": Event,
    "human_decisions": HumanDecision,
    "recommendations": Recommendation,
    "policy_decisions": PolicyDecision,
    "audit_logs": AuditLog,
    "incidents": Incident,
    "action_attempts": ActionAttempt,
    "observed_outcomes": ObservedOutcome,
}


class FakeSession:
    """Read-only Session stand-in for the M7.2a collector.

    Implements `get` + `execute(Select(...))` for the surface the
    collector touches. Multi-predicate `BooleanClauseList` (the
    audit-log `incident_id == ... AND entity_type == ...` shape)
    is supported.

    The collector is forbidden from calling `add` / `flush` /
    `commit` / `rollback`. This fake records every such call so
    the write-free invariant can be asserted directly.
    """

    def __init__(self) -> None:
        self.added: list[Any] = []
        self.flush_count = 0
        self.commit_count = 0
        self.rollback_count = 0
        self._rows_by_pk: dict[tuple[type, str], Any] = {}

    def seed(self, *rows: Any) -> None:
        for row in rows:
            self._rows_by_pk[(type(row), row.id)] = row

    # The collector must not touch any of these. They exist so a
    # rogue write can be detected and counted.
    def add(self, obj: Any) -> None:  # pragma: no cover - sentinel
        self.added.append(obj)

    def flush(self) -> None:  # pragma: no cover - sentinel
        self.flush_count += 1

    def commit(self) -> None:  # pragma: no cover - sentinel
        self.commit_count += 1

    def rollback(self) -> None:  # pragma: no cover - sentinel
        self.rollback_count += 1

    def get(self, model: type, ident: str) -> Any | None:
        return self._rows_by_pk.get((model, ident))

    def execute(self, stmt: Any) -> _FakeResult:
        assert isinstance(stmt, Select), (
            f"FakeSession only supports Select; got {type(stmt).__name__}"
        )
        entities = list(stmt.get_final_froms())
        assert len(entities) == 1
        table = entities[0]
        model = _TABLE_TO_MODEL[table.name]
        rows = [
            row
            for (cls, _pk), row in self._rows_by_pk.items()
            if cls is model and self._matches_where(row, stmt)
        ]
        rows = self._apply_order_by(rows, stmt)
        return _FakeResult(rows)

    @staticmethod
    def _matches_where(row: Any, stmt: Any) -> bool:
        where = stmt.whereclause
        if where is None:
            return True
        return FakeSession._evaluate_predicate(row, where)

    @staticmethod
    def _evaluate_predicate(row: Any, expr: Any) -> bool:
        if isinstance(expr, BooleanClauseList):
            assert expr.operator is and_op, (
                f"FakeSession only supports AND of equality predicates; "
                f"got {expr.operator!r}"
            )
            return all(
                FakeSession._evaluate_predicate(row, child)
                for child in expr.clauses
            )
        if isinstance(expr, BinaryExpression):
            assert expr.operator is eq_op, (
                f"FakeSession only supports equality predicates; "
                f"got {expr.operator!r}"
            )
            column = expr.left
            value = expr.right.value
            return getattr(row, column.key) == value
        raise AssertionError(
            f"FakeSession does not support predicate {expr!r}"
        )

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


INCIDENT_ID = "inc_m7_2a_probe"
ORG_ID = "org_demo"
NETWORK_ID = "net_m7_2a"
T0 = datetime(2026, 5, 4, 12, 0, 0, tzinfo=timezone.utc)


def _ts(offset_seconds: int) -> datetime:
    return T0 + timedelta(seconds=offset_seconds)


def _make_incident(*, status: str = "RESOLVED") -> Incident:
    inc = Incident(
        id=INCIDENT_ID,
        organization_id=ORG_ID,
        network_id=NETWORK_ID,
        title="seeded snapshot probe",
        incident_type="stockout",
        severity="MEDIUM",
        status=status,
    )
    inc.created_at = T0
    inc.updated_at = T0
    inc.sla_deadline_at = None
    return inc


def _make_event(*, event_id: str, received_at: datetime) -> Event:
    ev = Event(
        id=event_id,
        incident_id=INCIDENT_ID,
        event_type="stockout.observed",
        source_type="MOCK_CONNECTOR",
        payload_json={"stockout_units": 5},
    )
    ev.received_at = received_at
    return ev


def _make_recommendation(
    *,
    rec_id: str,
    created_at: datetime,
    governance_truth: dict[str, Any] | None = None,
) -> Recommendation:
    rec = Recommendation(
        id=rec_id,
        incident_id=INCIDENT_ID,
        governance_truth_json=governance_truth
        or {
            "risk_level": "MEDIUM",
            "recommended_action": "TRANSFER",
            "recommended_candidate_type": "RULE_BASED_STOCKOUT_ACTION",
            "governance_version": "stockout_rules_v1",
            "evidence_refs": [f"incident:{INCIDENT_ID}"],
        },
        operations_output_json={
            "incident_type": "stockout",
            "stockout_units": 5,
            "affected_order_count": 1,
            "recommended_action": "TRANSFER",
            "risk_level": "MEDIUM",
            "rationale_code": "STOCKOUT_TRANSFER_AVAILABLE",
            "rationale_summary": "Alternate warehouse can fulfil.",
        },
        cost_output_json={
            "candidate_costs": {
                "EXPEDITE": 250.0,
                "TRANSFER": 100.0,
                "COMPENSATE": 75.0,
                "NO_ACTION": 0.0,
            },
            "selected_action": "TRANSFER",
            "selected_estimated_cost": 100.0,
        },
        retrieval_evidence_json={
            "mode": "rules_only_no_retrieval",
            "evidence_refs": [f"incident:{INCIDENT_ID}"],
            "kernel_version": "stockout_rules_v1",
        },
        model_version="stockout_rules_v1",
        policy_version="policy_v1",
    )
    rec.created_at = created_at
    return rec


def _make_policy_decision(
    *, dec_id: str, rec_id: str, created_at: datetime
) -> PolicyDecision:
    pd = PolicyDecision(
        id=dec_id,
        incident_id=INCIDENT_ID,
        recommendation_id=rec_id,
        route="HUMAN_REQUIRED",
        risk_level="MEDIUM",
        reason_code="POLICY_REQUIRES_HUMAN_REVIEW",
        policy_version="policy_v1",
    )
    pd.created_at = created_at
    return pd


def _make_human_decision(
    *, dec_id: str, signed_at: datetime
) -> HumanDecision:
    hd = HumanDecision(
        id=dec_id,
        incident_id=INCIDENT_ID,
        user_id="user_ops_manager",
        role="ops_manager",
        decision_type="APPROVE",
        selected_action_type="TRANSFER",
        rationale="Aligned with kernel recommendation.",
    )
    hd.signed_at = signed_at
    return hd


def _make_action_attempt(
    *, attempt_id: str, created_at: datetime
) -> ActionAttempt:
    aa = ActionAttempt(
        id=attempt_id,
        incident_id=INCIDENT_ID,
        action_type="TRANSFER",
        status="EXECUTED",
        request_payload_json={"action_type": "TRANSFER"},
        response_payload_json={"executed": True},
    )
    aa.created_at = created_at
    aa.completed_at = created_at
    return aa


def _make_observed_outcome(
    *, outcome_id: str, attempt_id: str, recorded_at: datetime
) -> ObservedOutcome:
    oo = ObservedOutcome(
        id=outcome_id,
        incident_id=INCIDENT_ID,
        action_attempt_id=attempt_id,
        cost_actual=100.0,
        sla_preserved=True,
        delay_hours=2.0,
        customer_impact="transferred_fulfilment",
        outcome_status="RESOLVED",
    )
    oo.recorded_at = recorded_at
    return oo


def _make_audit_log(
    *,
    audit_id: str,
    event_name: str,
    created_at: datetime,
    entity_type: str = "INCIDENT",
    incident_id: str | None = INCIDENT_ID,
    after_json: dict[str, Any] | None = None,
) -> AuditLog:
    al = AuditLog(
        id=audit_id,
        incident_id=incident_id,
        entity_type=entity_type,
        entity_id=incident_id if entity_type == "INCIDENT" else None,
        actor_type="USER",
        actor_id="user_ops_manager",
        event_name=event_name,
        before_json=None,
        after_json=after_json,
    )
    al.created_at = created_at
    return al


def _seed_full_resolved_incident(
    session: FakeSession,
) -> tuple[Incident, list[AuditLog]]:
    """Seed one RESOLVED incident with the full M3/M5 lineage."""
    incident = _make_incident(status="RESOLVED")
    session.seed(incident)

    # Two events out of insertion order to exercise ASC sort.
    ev_b = _make_event(event_id="evt_b", received_at=_ts(20))
    ev_a = _make_event(event_id="evt_a", received_at=_ts(10))
    session.seed(ev_b, ev_a)

    rec_a = _make_recommendation(rec_id="rec_a", created_at=_ts(30))
    rec_b = _make_recommendation(rec_id="rec_b", created_at=_ts(40))
    session.seed(rec_b, rec_a)

    pd_a = _make_policy_decision(
        dec_id="pol_a", rec_id="rec_a", created_at=_ts(31)
    )
    pd_b = _make_policy_decision(
        dec_id="pol_b", rec_id="rec_b", created_at=_ts(41)
    )
    session.seed(pd_b, pd_a)

    hd_a = _make_human_decision(dec_id="hd_a", signed_at=_ts(42))
    session.seed(hd_a)

    aa_a = _make_action_attempt(attempt_id="aa_a", created_at=_ts(50))
    session.seed(aa_a)

    oo_a = _make_observed_outcome(
        outcome_id="oo_a", attempt_id="aa_a", recorded_at=_ts(60)
    )
    session.seed(oo_a)

    audit_b = _make_audit_log(
        audit_id="aud_b",
        event_name="recommendation.run",
        created_at=_ts(35),
    )
    audit_a = _make_audit_log(
        audit_id="aud_a",
        event_name="incident.created",
        created_at=_ts(5),
    )
    audit_resolved = _make_audit_log(
        audit_id="aud_resolved",
        event_name="incident.status.transitioned",
        created_at=_ts(70),
    )
    session.seed(audit_b, audit_a, audit_resolved)
    return incident, [audit_a, audit_b, audit_resolved]


# --- 1. Happy path --------------------------------------------------------


def test_happy_path_returns_full_snapshot() -> None:
    session = FakeSession()
    _seed_full_resolved_incident(session)

    snapshot = collect_single_incident_evidence_snapshot(
        session, INCIDENT_ID
    )

    assert isinstance(snapshot, SingleIncidentEvidenceSnapshot)
    assert snapshot.incident.id == INCIDENT_ID
    assert snapshot.incident.status == "RESOLVED"
    assert {e.id for e in snapshot.events} == {"evt_a", "evt_b"}
    assert {r.id for r in snapshot.recommendations} == {"rec_a", "rec_b"}
    assert {p.id for p in snapshot.policy_decisions} == {"pol_a", "pol_b"}
    assert {h.id for h in snapshot.human_decisions} == {"hd_a"}
    assert {a.id for a in snapshot.action_attempts} == {"aa_a"}
    assert {o.id for o in snapshot.observed_outcomes} == {"oo_a"}
    assert {a.id for a in snapshot.audit_logs} == {
        "aud_a",
        "aud_b",
        "aud_resolved",
    }
    assert snapshot.warnings == ()


def test_closed_incident_is_exportable() -> None:
    session = FakeSession()
    incident = _make_incident(status="CLOSED")
    session.seed(incident)
    snapshot = collect_single_incident_evidence_snapshot(
        session, INCIDENT_ID
    )
    assert snapshot.incident.status == "CLOSED"


# --- 2. Status guard ------------------------------------------------------


@pytest.mark.parametrize(
    "status", sorted(NON_EXPORTABLE_REJECTED_STATUSES)
)
def test_non_exportable_status_rejected(status: str) -> None:
    session = FakeSession()
    session.seed(_make_incident(status=status))
    with pytest.raises(EvidenceSnapshotNotExportableError) as exc:
        collect_single_incident_evidence_snapshot(session, INCIDENT_ID)
    assert status in str(exc.value)


def test_exportable_status_set_is_exactly_resolved_and_closed() -> None:
    assert EXPORTABLE_INCIDENT_STATUSES == frozenset({"RESOLVED", "CLOSED"})
    assert NON_EXPORTABLE_REJECTED_STATUSES == frozenset(
        {"OPEN", "WAITING_HUMAN", "ACTION_SUBMITTED"}
    )


# --- 3. Missing incident --------------------------------------------------


def test_missing_incident_raises_not_found() -> None:
    session = FakeSession()
    with pytest.raises(NotFoundError) as exc:
        collect_single_incident_evidence_snapshot(
            session, "inc_does_not_exist"
        )
    assert "inc_does_not_exist" in str(exc.value)


# --- 4. Ordering ----------------------------------------------------------


def test_events_are_returned_in_received_at_ascending_order() -> None:
    session = FakeSession()
    _seed_full_resolved_incident(session)
    snapshot = collect_single_incident_evidence_snapshot(
        session, INCIDENT_ID
    )
    received_ats = [e.received_at for e in snapshot.events]
    assert received_ats == sorted(received_ats)
    assert [e.id for e in snapshot.events] == ["evt_a", "evt_b"]


def test_recommendations_are_returned_in_created_at_ascending_order() -> None:
    session = FakeSession()
    _seed_full_resolved_incident(session)
    snapshot = collect_single_incident_evidence_snapshot(
        session, INCIDENT_ID
    )
    created_ats = [r.created_at for r in snapshot.recommendations]
    assert created_ats == sorted(created_ats)
    assert [r.id for r in snapshot.recommendations] == ["rec_a", "rec_b"]


def test_audit_logs_are_returned_in_created_at_ascending_order() -> None:
    session = FakeSession()
    _seed_full_resolved_incident(session)
    snapshot = collect_single_incident_evidence_snapshot(
        session, INCIDENT_ID
    )
    created_ats = [a.created_at for a in snapshot.audit_logs]
    assert created_ats == sorted(created_ats)
    assert [a.id for a in snapshot.audit_logs] == [
        "aud_a",
        "aud_b",
        "aud_resolved",
    ]


def test_policy_decisions_and_human_decisions_are_ascending() -> None:
    session = FakeSession()
    _seed_full_resolved_incident(session)
    snapshot = collect_single_incident_evidence_snapshot(
        session, INCIDENT_ID
    )
    pd_created_ats = [p.created_at for p in snapshot.policy_decisions]
    assert pd_created_ats == sorted(pd_created_ats)
    hd_signed_ats = [h.signed_at for h in snapshot.human_decisions]
    assert hd_signed_ats == sorted(hd_signed_ats)


# --- 5. Write-free invariant ---------------------------------------------


def test_collector_does_not_touch_write_apis() -> None:
    session = FakeSession()
    _seed_full_resolved_incident(session)
    collect_single_incident_evidence_snapshot(session, INCIDENT_ID)
    assert session.added == []
    assert session.flush_count == 0
    assert session.commit_count == 0
    assert session.rollback_count == 0


def test_collector_returns_immutable_snapshot() -> None:
    session = FakeSession()
    _seed_full_resolved_incident(session)
    snapshot = collect_single_incident_evidence_snapshot(
        session, INCIDENT_ID
    )
    # Pydantic v2 frozen models raise ValidationError on assignment.
    from pydantic import ValidationError

    with pytest.raises(ValidationError):
        snapshot.incident.status = "OPEN"  # type: ignore[misc]


# --- 6. Audit-log scope (M6.2.0) -----------------------------------------


def test_audit_scope_excludes_supply_network_rows() -> None:
    session = FakeSession()
    incident = _make_incident(status="RESOLVED")
    session.seed(incident)

    # INCIDENT-scoped row for this incident — kept.
    keep = _make_audit_log(
        audit_id="aud_keep",
        event_name="incident.created",
        created_at=_ts(1),
    )
    # SUPPLY_NETWORK row (incident_id is NULL) — excluded.
    network_row = _make_audit_log(
        audit_id="aud_network",
        event_name="network.created",
        created_at=_ts(2),
        entity_type="SUPPLY_NETWORK",
        incident_id=None,
    )
    network_row.entity_id = NETWORK_ID
    # INCIDENT-scoped row for a different incident — excluded.
    other_incident_row = AuditLog(
        id="aud_other",
        incident_id="inc_other",
        entity_type="INCIDENT",
        entity_id="inc_other",
        actor_type="SYSTEM",
        actor_id=None,
        event_name="incident.created",
    )
    other_incident_row.created_at = _ts(3)

    session.seed(keep, network_row, other_incident_row)

    snapshot = collect_single_incident_evidence_snapshot(
        session, INCIDENT_ID
    )
    assert {a.id for a in snapshot.audit_logs} == {"aud_keep"}


# --- 7. Forbidden-content rejection --------------------------------------


def _seed_minimal_resolved_incident(session: FakeSession) -> Incident:
    incident = _make_incident(status="RESOLVED")
    session.seed(incident)
    return incident


def test_event_payload_with_chain_of_thought_is_rejected() -> None:
    session = FakeSession()
    _seed_minimal_resolved_incident(session)
    bad = _make_event(event_id="evt_bad", received_at=_ts(1))
    bad.payload_json = {
        "stockout_units": 5,
        "chain_of_thought": "model thought ...",
    }
    session.seed(bad)
    with pytest.raises(EvidenceSnapshotForbiddenContentError) as exc:
        collect_single_incident_evidence_snapshot(session, INCIDENT_ID)
    assert "chain_of_thought" in str(exc.value)


def test_event_payload_with_case_id_is_rejected() -> None:
    session = FakeSession()
    _seed_minimal_resolved_incident(session)
    bad = _make_event(event_id="evt_bad", received_at=_ts(1))
    bad.payload_json = {"case_id": "case_42"}
    session.seed(bad)
    with pytest.raises(EvidenceSnapshotForbiddenContentError) as exc:
        collect_single_incident_evidence_snapshot(session, INCIDENT_ID)
    assert "case_id" in str(exc.value)


def test_event_payload_with_l1_path_string_is_rejected() -> None:
    session = FakeSession()
    _seed_minimal_resolved_incident(session)
    bad = _make_event(event_id="evt_bad", received_at=_ts(1))
    # Build the L1 path fragment without a literal `data/cases`
    # constant in this test source — mirrors the runtime-boundary
    # constraint enforced on `backend_ops/app/`. The collector
    # still detects the substring at scan time.
    forbidden_path = "/".join(("data", "cases", "case_42.json"))
    bad.payload_json = {"reference": forbidden_path}
    session.seed(bad)
    with pytest.raises(EvidenceSnapshotForbiddenContentError) as exc:
        collect_single_incident_evidence_snapshot(session, INCIDENT_ID)
    assert "forbidden L1 path fragment" in str(exc.value)


def test_recommendation_payload_with_api_key_is_rejected() -> None:
    session = FakeSession()
    _seed_minimal_resolved_incident(session)
    bad_truth = {
        "risk_level": "MEDIUM",
        "recommended_action": "TRANSFER",
        "recommended_candidate_type": "RULE_BASED_STOCKOUT_ACTION",
        "governance_version": "stockout_rules_v1",
        "evidence_refs": [],
        "api_key": "sk-do-not-leak",
    }
    bad = _make_recommendation(
        rec_id="rec_bad",
        created_at=_ts(1),
        governance_truth=bad_truth,
    )
    session.seed(bad)
    with pytest.raises(EvidenceSnapshotForbiddenContentError) as exc:
        collect_single_incident_evidence_snapshot(session, INCIDENT_ID)
    assert "api_key" in str(exc.value)


def test_audit_after_json_with_secret_is_rejected() -> None:
    session = FakeSession()
    _seed_minimal_resolved_incident(session)
    bad = _make_audit_log(
        audit_id="aud_bad",
        event_name="incident.created",
        created_at=_ts(1),
        after_json={"incident_id": INCIDENT_ID, "secret": "shhh"},
    )
    session.seed(bad)
    with pytest.raises(EvidenceSnapshotForbiddenContentError) as exc:
        collect_single_incident_evidence_snapshot(session, INCIDENT_ID)
    assert "secret" in str(exc.value)


def test_validate_helper_is_callable_directly_on_a_built_snapshot() -> None:
    session = FakeSession()
    _seed_full_resolved_incident(session)
    snapshot = collect_single_incident_evidence_snapshot(
        session, INCIDENT_ID
    )
    # Reaffirm the public helper is reusable post-collection (the
    # M7.2b exporter will call it after any post-processing).
    validate_snapshot_has_no_forbidden_export_content(snapshot)


def test_nested_forbidden_key_in_action_response_is_rejected() -> None:
    session = FakeSession()
    _seed_minimal_resolved_incident(session)
    bad = _make_action_attempt(attempt_id="aa_bad", created_at=_ts(1))
    bad.response_payload_json = {
        "executed": True,
        "details": {"reasoning": "model said so"},
    }
    session.seed(bad)
    with pytest.raises(EvidenceSnapshotForbiddenContentError) as exc:
        collect_single_incident_evidence_snapshot(session, INCIDENT_ID)
    assert "reasoning" in str(exc.value)


# --- 8. No future surface introduced -------------------------------------


def test_collector_does_not_register_evidence_exports_route() -> None:
    """M7.3b registered `POST /ops/incidents/{incident_id}/export-bundle`
    by composing the M7.2a snapshot collector + the M7.2b writer +
    the M7.3a persistence row + an audit-row append. The M7.2a
    collector module must remain a route-free read seam — it must
    not itself register a FastAPI route."""
    snapshot_path = (
        Path(__file__).resolve().parent.parent
        / "app"
        / "services"
        / "evidence_snapshot.py"
    )
    src = snapshot_path.read_text(encoding="utf-8")
    forbidden_fragments = (
        "@router.post",
        "@router.get",
        "@router.put",
        "@router.patch",
        "@router.delete",
        "APIRouter(",
    )
    for fragment in forbidden_fragments:
        assert fragment not in src, (
            f"snapshot collector must not register a FastAPI route; "
            f"saw {fragment!r}"
        )
    # The aggregate `/ops/evidence-exports` collection route is
    # still out of scope — only the per-incident export route is
    # added in M7.3b.
    observed_paths = {
        route.path for route in app.routes if isinstance(route, Route)
    }
    assert "/ops/evidence-exports" not in observed_paths


def test_collector_module_does_not_import_evidence_exports_model() -> None:
    """M7.3a legitimately introduces the `evidence_exports` model
    + migration. The M7.2a snapshot collector must remain a
    read-only seam over the *existing* M2/M5 tables — it must
    not import the new persistence model, since persistence
    composition is M7.3b's responsibility."""
    snapshot_path = (
        Path(__file__).resolve().parent.parent
        / "app"
        / "services"
        / "evidence_snapshot.py"
    )
    tree = ast.parse(snapshot_path.read_text(encoding="utf-8"))
    bad: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module:
            if node.module.startswith(
                "backend_ops.app.models.evidence_exports"
            ) or node.module.startswith(
                "backend_ops.app.schemas.evidence_exports"
            ):
                bad.append(node.module)
        elif isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name.startswith(
                    "backend_ops.app.models.evidence_exports"
                ) or alias.name.startswith(
                    "backend_ops.app.schemas.evidence_exports"
                ):
                    bad.append(alias.name)
    assert not bad, (
        f"snapshot collector must not import the M7.3a evidence_exports "
        f"persistence layer: {bad}"
    )


def test_collector_module_does_not_write_to_bundles_directory() -> None:
    """Static check: the collector source contains no path or
    function reference to `bundles/`, `Path("bundles")`, or
    filesystem write APIs."""
    src = Path(snapshot_service.__file__).read_text(encoding="utf-8")
    # Strip the module docstring so protective prose is ignored.
    tree = ast.parse(src)
    if (
        tree.body
        and isinstance(tree.body[0], ast.Expr)
        and isinstance(tree.body[0].value, ast.Constant)
        and isinstance(tree.body[0].value.value, str)
    ):
        # Re-parse without the docstring expression.
        tree.body = tree.body[1:]
    src_no_doc = ast.unparse(tree)
    forbidden_substrings = (
        "bundles/",
        "open(",
        "Path(",
        "shutil.",
        "os.makedirs",
    )
    for fragment in forbidden_substrings:
        assert fragment not in src_no_doc, (
            f"evidence_snapshot.py must not reference {fragment!r}; "
            "filesystem writes belong to M7.2b."
        )


# --- 9. Boundary ----------------------------------------------------------


_FORBIDDEN_TOP_LEVELS = {
    "backend",
    "src",
    "scripts",
    "tools",
    "data",
    "evaluation",
    "action_code_mapper",
}


@pytest.mark.parametrize(
    "module_path",
    [
        Path("backend_ops") / "app" / "services" / "evidence_snapshot.py",
        Path("backend_ops") / "app" / "schemas" / "evidence_export.py",
    ],
    ids=lambda p: str(p),
)
def test_module_imports_no_forbidden_top_levels(module_path: Path) -> None:
    repo_root = Path(__file__).resolve().parents[2]
    full = repo_root / module_path
    tree = ast.parse(full.read_text(encoding="utf-8"))
    offenders: list[tuple[int, str]] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                top = alias.name.split(".", 1)[0]
                if top in _FORBIDDEN_TOP_LEVELS:
                    offenders.append((node.lineno, alias.name))
        elif isinstance(node, ast.ImportFrom):
            if node.level and node.level > 0:
                continue
            if node.module is None:
                continue
            top = node.module.split(".", 1)[0]
            if top in _FORBIDDEN_TOP_LEVELS:
                offenders.append((node.lineno, node.module))
    assert not offenders, (
        f"{module_path} imports forbidden modules: {offenders}"
    )
