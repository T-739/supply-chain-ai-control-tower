"""M7.4a route-free evidence report renderer tests.

Coverage:

1. Renderer writes ``review_report.md`` and ``audit_report.md``
   for a valid single-incident product bundle under ``tmp_path``.
2. Output is deterministic across repeated calls (byte-
   identical for byte-identical bundle JSON).
3. Repeated call with identical output is idempotent (no
   raise, files untouched).
4. Existing conflicting ``review_report.md`` /
   ``audit_report.md`` raises and does not overwrite.
5. Missing / malformed ``metadata.json`` is rejected.
6. ``bundle_kind`` other than ``single_incident`` is rejected.
7. Zero or multiple ``incident_ids`` is rejected.
8. Missing required incident JSON files are rejected.
9. Empty arrays render safely without fabricating decisions.
10. Audit report includes ``evidence.exported`` rows when
    present in ``audit_log.json``.
11. Audit report does not duplicate full ``before_json`` /
    ``after_json`` payloads.
12. Forbidden content in input JSON causes reject-on-render
    and writes no reports.
13. Forbidden content does not appear in generated Markdown.
14. No test writes to repo ``bundles/``; all filesystem work
    uses ``tmp_path``.
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pytest

from backend_ops.app.exporters.evidence_bundle import (
    EvidenceReportConflictError,
    EvidenceReportForbiddenContentError,
    EvidenceReportInvalidBundleError,
    EvidenceReportRenderResult,
    render_single_incident_evidence_reports,
    write_single_incident_evidence_bundle,
)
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
from backend_ops.app.services.evidence_snapshot import (
    collect_single_incident_evidence_snapshot,
)


# --- Fake session (read-only stub) ---------------------------------------


from sqlalchemy.sql import Select  # noqa: E402
from sqlalchemy.sql.elements import (  # noqa: E402
    BinaryExpression,
    BooleanClauseList,
)
from sqlalchemy.sql.operators import and_ as and_op  # noqa: E402
from sqlalchemy.sql.operators import eq as eq_op  # noqa: E402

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


class _Result:
    def __init__(self, rows: list[Any]) -> None:
        self._rows = rows

    def scalars(self) -> "_Scalars":
        return _Scalars(self._rows)


class _Scalars:
    def __init__(self, rows: list[Any]) -> None:
        self._rows = rows

    def all(self) -> list[Any]:
        return list(self._rows)

    def first(self) -> Any | None:
        return self._rows[0] if self._rows else None


class FakeSession:
    """Read-only stub session for the snapshot collector."""

    def __init__(self) -> None:
        self._rows_by_pk: dict[tuple[type, str], Any] = {}

    def seed(self, *rows: Any) -> None:
        for row in rows:
            self._rows_by_pk[(type(row), row.id)] = row

    def get(self, model: type, ident: str) -> Any | None:
        return self._rows_by_pk.get((model, ident))

    def execute(self, stmt: Any) -> _Result:
        assert isinstance(stmt, Select)
        entities = list(stmt.get_final_froms())
        assert len(entities) == 1
        model = _TABLE_TO_MODEL[entities[0].name]
        rows = [
            row
            for (cls, _pk), row in self._rows_by_pk.items()
            if cls is model and self._matches_where(row, stmt)
        ]
        return _Result(self._apply_order(rows, stmt))

    @staticmethod
    def _matches_where(row: Any, stmt: Any) -> bool:
        where = stmt.whereclause
        if where is None:
            return True
        return FakeSession._evaluate(row, where)

    @staticmethod
    def _evaluate(row: Any, expr: Any) -> bool:
        if isinstance(expr, BooleanClauseList):
            assert expr.operator is and_op
            return all(
                FakeSession._evaluate(row, c) for c in expr.clauses
            )
        if isinstance(expr, BinaryExpression):
            assert expr.operator is eq_op
            return getattr(row, expr.left.key) == expr.right.value
        raise AssertionError(f"unsupported predicate {expr!r}")

    @staticmethod
    def _apply_order(rows: list[Any], stmt: Any) -> list[Any]:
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


# --- Snapshot factory ----------------------------------------------------


INCIDENT_ID = "inc_m7_4a_probe"
ORG_ID = "org_demo"
NETWORK_ID = "net_m7_4a"
T0 = datetime(2026, 5, 5, 9, 0, 0, tzinfo=timezone.utc)
EXPORTED_AT = datetime(2026, 5, 5, 12, 0, 0, tzinfo=timezone.utc)


def _ts(offset: int) -> datetime:
    return T0 + timedelta(seconds=offset)


def _make_incident(*, status: str = "RESOLVED") -> Incident:
    inc = Incident(
        id=INCIDENT_ID,
        organization_id=ORG_ID,
        network_id=NETWORK_ID,
        title="snapshot renderer probe",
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
    *, rec_id: str, created_at: datetime
) -> Recommendation:
    rec = Recommendation(
        id=rec_id,
        incident_id=INCIDENT_ID,
        governance_truth_json={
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


def _make_policy(rec_id: str, created_at: datetime) -> PolicyDecision:
    pd = PolicyDecision(
        id=f"pol_{rec_id}",
        incident_id=INCIDENT_ID,
        recommendation_id=rec_id,
        route="HUMAN_REQUIRED",
        risk_level="MEDIUM",
        reason_code="POLICY_REQUIRES_HUMAN_REVIEW",
        policy_version="policy_v1",
    )
    pd.created_at = created_at
    return pd


def _make_human(*, signed_at: datetime) -> HumanDecision:
    hd = HumanDecision(
        id="hd_a",
        incident_id=INCIDENT_ID,
        user_id="user_ops_manager",
        role="ops_manager",
        decision_type="APPROVE",
        selected_action_type="TRANSFER",
        rationale="Aligned with kernel.",
    )
    hd.signed_at = signed_at
    return hd


def _make_attempt(*, created_at: datetime) -> ActionAttempt:
    aa = ActionAttempt(
        id="aa_a",
        incident_id=INCIDENT_ID,
        action_type="TRANSFER",
        status="EXECUTED",
        request_payload_json={"action_type": "TRANSFER"},
        response_payload_json={"executed": True},
    )
    aa.created_at = created_at
    aa.completed_at = created_at
    return aa


def _make_outcome(*, recorded_at: datetime) -> ObservedOutcome:
    oo = ObservedOutcome(
        id="oo_a",
        incident_id=INCIDENT_ID,
        action_attempt_id="aa_a",
        cost_actual=100.0,
        sla_preserved=True,
        delay_hours=2.0,
        customer_impact="transferred_fulfilment",
        outcome_status="RESOLVED",
    )
    oo.recorded_at = recorded_at
    return oo


def _make_audit(
    *,
    audit_id: str,
    created_at: datetime,
    event_name: str = "incident.created",
    after_json: Any = None,
    before_json: Any = None,
) -> AuditLog:
    al = AuditLog(
        id=audit_id,
        incident_id=INCIDENT_ID,
        entity_type="INCIDENT",
        entity_id=INCIDENT_ID,
        actor_type="USER",
        actor_id="user_ops_manager",
        event_name=event_name,
        before_json=before_json,
        after_json=after_json
        if after_json is not None
        else {"incident_id": INCIDENT_ID},
    )
    al.created_at = created_at
    return al


def _build_full_snapshot() -> SingleIncidentEvidenceSnapshot:
    session = FakeSession()
    session.seed(_make_incident(status="RESOLVED"))
    session.seed(_make_event(event_id="evt_a", received_at=_ts(10)))
    session.seed(_make_recommendation(rec_id="rec_a", created_at=_ts(20)))
    session.seed(_make_policy("rec_a", _ts(21)))
    session.seed(_make_human(signed_at=_ts(22)))
    session.seed(_make_attempt(created_at=_ts(30)))
    session.seed(_make_outcome(recorded_at=_ts(40)))
    session.seed(_make_audit(audit_id="aud_a", created_at=_ts(5)))
    session.seed(
        _make_audit(
            audit_id="aud_export",
            created_at=_ts(60),
            event_name="evidence.exported",
            after_json={
                "bundle_id": "ops_export_bundle_marker",
                "evidence_export_id": "ee_marker",
            },
        )
    )
    return collect_single_incident_evidence_snapshot(session, INCIDENT_ID)


def _build_minimal_snapshot() -> SingleIncidentEvidenceSnapshot:
    """Resolved incident with no related rows (every collection
    serialises as ``[]``)."""
    session = FakeSession()
    session.seed(_make_incident(status="RESOLVED"))
    return collect_single_incident_evidence_snapshot(session, INCIDENT_ID)


def _write_full_bundle(tmp_path: Path) -> Path:
    snapshot = _build_full_snapshot()
    res = write_single_incident_evidence_bundle(
        snapshot, tmp_path, exported_at=EXPORTED_AT
    )
    return res.bundle_path


def _write_minimal_bundle(tmp_path: Path) -> Path:
    snapshot = _build_minimal_snapshot()
    res = write_single_incident_evidence_bundle(
        snapshot, tmp_path, exported_at=EXPORTED_AT
    )
    return res.bundle_path


# --- 1. Happy path -------------------------------------------------------


def test_renderer_writes_review_and_audit_reports(tmp_path: Path) -> None:
    bundle_dir = _write_full_bundle(tmp_path)
    result = render_single_incident_evidence_reports(bundle_dir)

    assert isinstance(result, EvidenceReportRenderResult)
    assert result.bundle_dir == bundle_dir
    assert result.incident_id == INCIDENT_ID
    assert result.review_report_path == bundle_dir / "review_report.md"
    assert result.audit_report_path == bundle_dir / "audit_report.md"
    assert result.review_report_path.is_file()
    assert result.audit_report_path.is_file()
    assert result.audit_log_count == 2

    review = result.review_report_path.read_text(encoding="utf-8")
    assert review.startswith("# Evidence Review Report\n")
    assert review.endswith("\n")
    assert "## Bundle" in review
    assert "## Incident" in review
    assert "## Counts" in review
    assert INCIDENT_ID in review
    assert "snapshot renderer probe" in review
    assert "stockout" in review
    assert "MEDIUM" in review
    assert "RESOLVED" in review
    assert NETWORK_ID in review
    assert "Events: 1" in review
    assert "Recommendations: 1" in review
    assert "Policy decisions: 1" in review
    assert "Human decisions: 1" in review
    assert "Action attempts: 1" in review
    assert "Observed outcomes: 1" in review
    assert "Audit log entries: 2" in review
    assert "## Latest recommendation" in review
    assert "rec_a" in review
    assert "TRANSFER" in review
    assert "## Latest policy decision" in review
    assert "HUMAN_REQUIRED" in review
    assert "## Latest human decision" in review
    assert "user_ops_manager" in review
    assert "## Latest action attempt" in review
    assert "EXECUTED" in review
    assert "## Latest observed outcome" in review

    audit = result.audit_report_path.read_text(encoding="utf-8")
    assert audit.startswith("# Evidence Audit Report\n")
    assert audit.endswith("\n")
    assert "Total entries: 2" in audit
    assert "aud_a" in audit
    assert "incident.created" in audit
    assert "evidence.exported" in audit


def test_renderer_uses_lf_newlines_and_utf8(tmp_path: Path) -> None:
    bundle_dir = _write_full_bundle(tmp_path)
    result = render_single_incident_evidence_reports(bundle_dir)
    for path in (result.review_report_path, result.audit_report_path):
        raw = path.read_bytes()
        assert b"\r\n" not in raw, f"{path} contains CRLF"
        assert raw.endswith(b"\n"), f"{path} missing trailing newline"
        # Decodes as UTF-8 cleanly.
        raw.decode("utf-8")


# --- 2. Determinism ------------------------------------------------------


def test_output_is_deterministic_across_two_bundles(
    tmp_path: Path,
) -> None:
    root_a = tmp_path / "a"
    root_b = tmp_path / "b"
    root_a.mkdir()
    root_b.mkdir()
    bundle_a = _write_full_bundle(root_a)
    bundle_b = _write_full_bundle(root_b)
    res_a = render_single_incident_evidence_reports(bundle_a)
    res_b = render_single_incident_evidence_reports(bundle_b)

    assert res_a.review_report_path.read_bytes() == (
        res_b.review_report_path.read_bytes()
    )
    assert res_a.audit_report_path.read_bytes() == (
        res_b.audit_report_path.read_bytes()
    )


# --- 3. Idempotence ------------------------------------------------------


def test_repeated_call_is_idempotent(tmp_path: Path) -> None:
    bundle_dir = _write_full_bundle(tmp_path)
    res1 = render_single_incident_evidence_reports(bundle_dir)
    review_bytes_1 = res1.review_report_path.read_bytes()
    audit_bytes_1 = res1.audit_report_path.read_bytes()
    review_mtime_1 = res1.review_report_path.stat().st_mtime_ns

    # Second call must not raise, must not change file contents.
    res2 = render_single_incident_evidence_reports(bundle_dir)
    assert res2.review_report_path.read_bytes() == review_bytes_1
    assert res2.audit_report_path.read_bytes() == audit_bytes_1
    # mtime is unchanged because the writer skipped the write.
    assert (
        res2.review_report_path.stat().st_mtime_ns == review_mtime_1
    )


# --- 4. Conflict ---------------------------------------------------------


def test_existing_conflicting_review_report_blocks_render(
    tmp_path: Path,
) -> None:
    bundle_dir = _write_full_bundle(tmp_path)
    review_path = bundle_dir / "review_report.md"
    review_path.write_bytes(b"# Foreign content\n")
    audit_path = bundle_dir / "audit_report.md"
    assert not audit_path.exists()

    with pytest.raises(EvidenceReportConflictError):
        render_single_incident_evidence_reports(bundle_dir)

    # The conflicting report was not overwritten.
    assert review_path.read_bytes() == b"# Foreign content\n"
    # Audit report was not written either (review failed first).
    assert not audit_path.exists()


def test_existing_conflicting_audit_report_blocks_render(
    tmp_path: Path,
) -> None:
    bundle_dir = _write_full_bundle(tmp_path)
    audit_path = bundle_dir / "audit_report.md"
    audit_path.write_bytes(b"# Foreign audit\n")

    with pytest.raises(EvidenceReportConflictError):
        render_single_incident_evidence_reports(bundle_dir)

    # The conflicting audit report was not overwritten.
    assert audit_path.read_bytes() == b"# Foreign audit\n"


def test_renderer_does_not_modify_bundle_json(tmp_path: Path) -> None:
    bundle_dir = _write_full_bundle(tmp_path)
    metadata_before = (bundle_dir / "metadata.json").read_bytes()
    incident_dir = bundle_dir / "incidents" / INCIDENT_ID
    json_files_before = {
        p.name: p.read_bytes() for p in incident_dir.glob("*.json")
    }
    render_single_incident_evidence_reports(bundle_dir)
    assert (bundle_dir / "metadata.json").read_bytes() == metadata_before
    for name, blob in json_files_before.items():
        assert (incident_dir / name).read_bytes() == blob, name


# --- 5. metadata.json validation -----------------------------------------


def test_rejects_missing_metadata(tmp_path: Path) -> None:
    bundle_dir = _write_full_bundle(tmp_path)
    (bundle_dir / "metadata.json").unlink()
    with pytest.raises(EvidenceReportInvalidBundleError):
        render_single_incident_evidence_reports(bundle_dir)
    assert not (bundle_dir / "review_report.md").exists()
    assert not (bundle_dir / "audit_report.md").exists()


def test_rejects_missing_bundle_directory(tmp_path: Path) -> None:
    with pytest.raises(EvidenceReportInvalidBundleError):
        render_single_incident_evidence_reports(tmp_path / "nope")


def _patch_metadata(bundle_dir: Path, mutate: Any) -> None:
    metadata_path = bundle_dir / "metadata.json"
    metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
    mutate(metadata)
    metadata_path.write_text(
        json.dumps(metadata, sort_keys=True), encoding="utf-8"
    )


# --- 6. bundle_kind validation -------------------------------------------


def test_rejects_non_single_incident_bundle_kind(tmp_path: Path) -> None:
    bundle_dir = _write_full_bundle(tmp_path)
    _patch_metadata(
        bundle_dir, lambda m: m.__setitem__("bundle_kind", "showcase")
    )
    with pytest.raises(EvidenceReportInvalidBundleError):
        render_single_incident_evidence_reports(bundle_dir)
    assert not (bundle_dir / "review_report.md").exists()
    assert not (bundle_dir / "audit_report.md").exists()


# --- 7. incident_ids cardinality -----------------------------------------


def test_rejects_zero_incident_ids(tmp_path: Path) -> None:
    bundle_dir = _write_full_bundle(tmp_path)
    _patch_metadata(
        bundle_dir, lambda m: m.__setitem__("incident_ids", [])
    )
    with pytest.raises(EvidenceReportInvalidBundleError):
        render_single_incident_evidence_reports(bundle_dir)


def test_rejects_multiple_incident_ids(tmp_path: Path) -> None:
    bundle_dir = _write_full_bundle(tmp_path)
    _patch_metadata(
        bundle_dir,
        lambda m: m.__setitem__(
            "incident_ids", [INCIDENT_ID, "inc_extra"]
        ),
    )
    with pytest.raises(EvidenceReportInvalidBundleError):
        render_single_incident_evidence_reports(bundle_dir)


# --- 8. Required incident JSON files -------------------------------------


@pytest.mark.parametrize(
    "filename",
    [
        "incident.json",
        "events.json",
        "recommendations.json",
        "policy_decisions.json",
        "human_decisions.json",
        "action_attempts.json",
        "observed_outcomes.json",
        "audit_log.json",
    ],
)
def test_rejects_missing_required_incident_file(
    tmp_path: Path, filename: str
) -> None:
    bundle_dir = _write_full_bundle(tmp_path)
    target = bundle_dir / "incidents" / INCIDENT_ID / filename
    target.unlink()
    with pytest.raises(EvidenceReportInvalidBundleError):
        render_single_incident_evidence_reports(bundle_dir)
    assert not (bundle_dir / "review_report.md").exists()
    assert not (bundle_dir / "audit_report.md").exists()


def test_rejects_missing_incident_directory(tmp_path: Path) -> None:
    bundle_dir = _write_full_bundle(tmp_path)
    incidents_dir = bundle_dir / "incidents" / INCIDENT_ID
    for child in incidents_dir.iterdir():
        child.unlink()
    incidents_dir.rmdir()
    with pytest.raises(EvidenceReportInvalidBundleError):
        render_single_incident_evidence_reports(bundle_dir)


# --- 9. Empty arrays render safely ---------------------------------------


def test_empty_arrays_render_without_fabricated_decisions(
    tmp_path: Path,
) -> None:
    bundle_dir = _write_minimal_bundle(tmp_path)
    res = render_single_incident_evidence_reports(bundle_dir)
    review = res.review_report_path.read_text(encoding="utf-8")
    audit = res.audit_report_path.read_text(encoding="utf-8")

    assert "Events: 0" in review
    assert "Recommendations: 0" in review
    assert "Policy decisions: 0" in review
    assert "Human decisions: 0" in review
    assert "Action attempts: 0" in review
    assert "Observed outcomes: 0" in review
    assert "Audit log entries: 0" in review

    # Each "Latest …" section explicitly says nothing was recorded.
    assert review.count("None recorded.") >= 5

    # Renderer must not invent a human decision id, action id,
    # outcome id, or recommendation id.
    for fabricated in ("hd_a", "aa_a", "oo_a", "rec_a"):
        assert fabricated not in review, fabricated
        assert fabricated not in audit, fabricated

    # Audit report says zero entries and lists no rows.
    assert "Total entries: 0" in audit
    assert "No audit events recorded." in audit


# --- 10. Audit report includes evidence.exported -------------------------


def test_audit_report_includes_evidence_exported_event(
    tmp_path: Path,
) -> None:
    bundle_dir = _write_full_bundle(tmp_path)
    res = render_single_incident_evidence_reports(bundle_dir)
    audit = res.audit_report_path.read_text(encoding="utf-8")

    assert "evidence.exported" in audit
    assert "aud_export" in audit
    # Pointer-style fields the contract requires.
    assert "USER" in audit
    assert "INCIDENT" in audit
    assert INCIDENT_ID in audit
    # Sorted by created_at ASC: aud_a (offset 5) appears before
    # aud_export (offset 60).
    assert audit.index("aud_a") < audit.index("aud_export")


# --- 11. Audit report does not duplicate before/after JSON ----------------


def test_audit_report_does_not_duplicate_full_payloads(
    tmp_path: Path,
) -> None:
    """A `before_json` / `after_json` payload that carries an
    obvious sentinel string MUST NOT appear in the rendered
    audit Markdown — only pointer-style fields belong there."""
    session = FakeSession()
    session.seed(_make_incident(status="RESOLVED"))
    session.seed(
        _make_audit(
            audit_id="aud_payload",
            created_at=_ts(5),
            event_name="incident.updated",
            before_json={"sentinel_marker_alpha": "BEFORE_PAYLOAD_BLOB"},
            after_json={"sentinel_marker_omega": "AFTER_PAYLOAD_BLOB"},
        )
    )
    snapshot = collect_single_incident_evidence_snapshot(
        session, INCIDENT_ID
    )
    res = write_single_incident_evidence_bundle(
        snapshot, tmp_path, exported_at=EXPORTED_AT
    )
    bundle_dir = res.bundle_path

    render_res = render_single_incident_evidence_reports(bundle_dir)
    audit = render_res.audit_report_path.read_text(encoding="utf-8")

    for token in (
        "sentinel_marker_alpha",
        "sentinel_marker_omega",
        "BEFORE_PAYLOAD_BLOB",
        "AFTER_PAYLOAD_BLOB",
    ):
        assert token not in audit, (
            f"audit_report.md unexpectedly embeds payload token "
            f"{token!r}"
        )

    # The pointer note is present so consumers know where to look.
    assert "audit_log.json" in audit


# --- 12. Forbidden content in input JSON rejects -------------------------


def test_forbidden_content_in_input_json_rejects_render(
    tmp_path: Path,
) -> None:
    bundle_dir = _write_full_bundle(tmp_path)
    events_path = bundle_dir / "incidents" / INCIDENT_ID / "events.json"
    events = json.loads(events_path.read_text(encoding="utf-8"))
    # Inject a forbidden key into an existing event payload. We
    # bypass the writer's pre-scan by writing JSON directly.
    events[0]["payload_json"]["chain_of_thought"] = "leak"
    events_path.write_text(json.dumps(events), encoding="utf-8")

    with pytest.raises(EvidenceReportForbiddenContentError):
        render_single_incident_evidence_reports(bundle_dir)
    assert not (bundle_dir / "review_report.md").exists()
    assert not (bundle_dir / "audit_report.md").exists()


def test_forbidden_l1_path_fragment_in_string_rejects_render(
    tmp_path: Path,
) -> None:
    bundle_dir = _write_full_bundle(tmp_path)
    incident_path = (
        bundle_dir / "incidents" / INCIDENT_ID / "incident.json"
    )
    incident = json.loads(incident_path.read_text(encoding="utf-8"))
    # Splice a forbidden L1 path fragment into a string field.
    incident["title"] = "see " + "data/" + "cases/whatever.json"
    incident_path.write_text(json.dumps(incident), encoding="utf-8")

    with pytest.raises(EvidenceReportForbiddenContentError):
        render_single_incident_evidence_reports(bundle_dir)
    assert not (bundle_dir / "review_report.md").exists()
    assert not (bundle_dir / "audit_report.md").exists()


# --- 13. Forbidden content does not appear in generated Markdown ---------


def test_no_forbidden_tokens_in_generated_markdown(
    tmp_path: Path,
) -> None:
    """The renderer's own Markdown templates must not embed any
    contract §10 forbidden token. Built from a clean bundle so
    every byte in the report comes from the renderer itself."""
    bundle_dir = _write_full_bundle(tmp_path)
    res = render_single_incident_evidence_reports(bundle_dir)
    review = res.review_report_path.read_text(encoding="utf-8")
    audit = res.audit_report_path.read_text(encoding="utf-8")

    forbidden = {
        "oracle_truth_id",
        "oracle_truth",
        "case_id",
        "evaluation_id",
        "chain_of_thought",
        "thought_process",
        "thoughts",
        "prompt",
        "prompt_body",
        "prompt_text",
        "system_prompt",
        "llm_response",
        "llm_raw_response",
        "llm_completion",
        "api_key",
        "apiKey",
        "API_KEY",
        "secret",
        "client_secret",
        "provider_credentials",
        "bearer_token",
        "password",
    }
    for token in forbidden:
        assert token not in review, (
            f"review_report.md unexpectedly contains {token!r}"
        )
        assert token not in audit, (
            f"audit_report.md unexpectedly contains {token!r}"
        )


def test_value_carrying_forbidden_token_is_caught_by_markdown_scan(
    tmp_path: Path,
) -> None:
    """An incident title whose VALUE (not key) embeds a token
    from the contract list slips past the JSON key scan but is
    caught by the Markdown defence-in-depth scan, so the renderer
    still rejects and writes nothing."""
    bundle_dir = _write_full_bundle(tmp_path)
    incident_path = (
        bundle_dir / "incidents" / INCIDENT_ID / "incident.json"
    )
    incident = json.loads(incident_path.read_text(encoding="utf-8"))
    incident["title"] = "stockout - prompt injection demo"
    incident_path.write_text(json.dumps(incident), encoding="utf-8")

    with pytest.raises(EvidenceReportForbiddenContentError):
        render_single_incident_evidence_reports(bundle_dir)
    assert not (bundle_dir / "review_report.md").exists()
    assert not (bundle_dir / "audit_report.md").exists()


# --- 14. tmp_path discipline ---------------------------------------------


def test_renderer_signature_takes_caller_supplied_bundle_dir() -> None:
    """The renderer must take ``bundle_dir`` from the caller; it
    must not embed the repo ``bundles/`` path or default to it.
    This invariant lets every test confine I/O to ``tmp_path``."""
    import inspect

    sig = inspect.signature(render_single_incident_evidence_reports)
    assert "bundle_dir" in sig.parameters
    assert sig.parameters["bundle_dir"].annotation in (Path, "Path")
    # No default — caller must supply a destination.
    assert (
        sig.parameters["bundle_dir"].default is inspect.Parameter.empty
    )
