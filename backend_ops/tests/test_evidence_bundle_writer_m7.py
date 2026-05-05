"""M7.2b route-free evidence bundle writer tests.

Coverage:

1. Happy path — writer creates the contract layout under a
   tmp_path export root.
2. Metadata — B5-compatibility-pending shape per the M7.1
   contract (variant_tags non-empty, source.kind = "unknown",
   bundle_kind = "single_incident",
   b5_compatibility.decision_gate = "M7.5_pending", etc).
3. Per-incident files — incident, events, recommendations,
   policy_decisions, human_decisions, action_attempts,
   observed_outcomes, audit_log present; empty collections
   serialise as `[]`.
4. Determinism — same snapshot + same `exported_at` + same
   `bundle_id` → byte-identical bytes across two temp roots.
5. No-overwrite — pre-existing target raises
   `EvidenceBundleAlreadyExistsError`.
6. Bundle id validation — separators, `..`, missing prefix
   are rejected.
7. Forbidden content — defensive scan rejects before any
   directory is created.
8. No future surface — no `/export-bundle` route, no
   `evidence_exports` model / migration / file under
   `app/models/` or `alembic/versions/`.
9. Boundary — new exporter modules import no forbidden top-
   level package and do not import `tools.bundler`.
10. Repository `bundles/` untouched — every test uses
    `tmp_path`; static check confirms the writer source
    contains no `bundles/` literal pointing at the repo
    root.
"""

from __future__ import annotations

import ast
import importlib
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pytest
from starlette.routing import Route

from backend_ops.app.exporters.evidence_bundle import (
    EXPORTER_VERSION,
    EvidenceBundleAlreadyExistsError,
    EvidenceBundleInvalidIdError,
    EvidenceBundleInvalidTimestampError,
    EvidenceBundleWriteResult,
    validate_exported_at_is_utc,
    write_canonical_json,
    write_single_incident_evidence_bundle,
)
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
from backend_ops.app.services.evidence_snapshot import (
    EvidenceSnapshotForbiddenContentError,
    collect_single_incident_evidence_snapshot,
)


# Import the M7.2a FakeSession + row factories indirectly: this
# test module reimplements the small helpers it needs so that
# M7.2b stays independent of M7.2a's test internals (which are
# not a public surface).


# --- Fake session (read-only stub) ----------------------------------------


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
    """Read-only stub session for the collector."""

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


# --- Snapshot factory -----------------------------------------------------


INCIDENT_ID = "inc_m7_2b_probe"
ORG_ID = "org_demo"
NETWORK_ID = "net_m7_2b"
T0 = datetime(2026, 5, 5, 9, 0, 0, tzinfo=timezone.utc)
EXPORTED_AT = datetime(2026, 5, 5, 12, 0, 0, tzinfo=timezone.utc)


def _ts(offset: int) -> datetime:
    return T0 + timedelta(seconds=offset)


def _make_incident(*, status: str = "RESOLVED") -> Incident:
    inc = Incident(
        id=INCIDENT_ID,
        organization_id=ORG_ID,
        network_id=NETWORK_ID,
        title="snapshot writer probe",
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


def _make_audit(*, audit_id: str, created_at: datetime) -> AuditLog:
    al = AuditLog(
        id=audit_id,
        incident_id=INCIDENT_ID,
        entity_type="INCIDENT",
        entity_id=INCIDENT_ID,
        actor_type="USER",
        actor_id="user_ops_manager",
        event_name="incident.created",
        before_json=None,
        after_json={"incident_id": INCIDENT_ID},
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
    return collect_single_incident_evidence_snapshot(session, INCIDENT_ID)


def _build_minimal_snapshot() -> SingleIncidentEvidenceSnapshot:
    """Resolved incident with no related rows (every collection
    serialises as `[]`)."""
    session = FakeSession()
    session.seed(_make_incident(status="RESOLVED"))
    return collect_single_incident_evidence_snapshot(session, INCIDENT_ID)


# --- 1. Happy path --------------------------------------------------------


def test_happy_path_writes_full_layout(tmp_path: Path) -> None:
    snapshot = _build_full_snapshot()
    result = write_single_incident_evidence_bundle(
        snapshot,
        export_root=tmp_path,
        exported_at=EXPORTED_AT,
    )
    assert isinstance(result, EvidenceBundleWriteResult)
    assert result.bundle_path == tmp_path / result.bundle_id
    assert result.bundle_path.is_dir()

    expected_files = (
        "metadata.json",
        f"incidents/{INCIDENT_ID}/incident.json",
        f"incidents/{INCIDENT_ID}/events.json",
        f"incidents/{INCIDENT_ID}/recommendations.json",
        f"incidents/{INCIDENT_ID}/policy_decisions.json",
        f"incidents/{INCIDENT_ID}/human_decisions.json",
        f"incidents/{INCIDENT_ID}/action_attempts.json",
        f"incidents/{INCIDENT_ID}/observed_outcomes.json",
        f"incidents/{INCIDENT_ID}/audit_log.json",
    )
    assert result.files_written == expected_files
    for rel in expected_files:
        assert (result.bundle_path / rel).is_file(), rel


def test_review_and_audit_reports_are_not_written(tmp_path: Path) -> None:
    snapshot = _build_full_snapshot()
    result = write_single_incident_evidence_bundle(
        snapshot, tmp_path, exported_at=EXPORTED_AT
    )
    assert not (result.bundle_path / "review_report.md").exists()
    assert not (result.bundle_path / "audit_report.md").exists()
    assert not (result.bundle_path / "compare_report.json").exists()
    assert not (result.bundle_path / "thesis_report.md").exists()
    assert not (result.bundle_path / "sessions").exists()


# --- 2. Metadata ---------------------------------------------------------


def test_metadata_carries_b5_compatibility_pending_shape(
    tmp_path: Path,
) -> None:
    snapshot = _build_full_snapshot()
    result = write_single_incident_evidence_bundle(
        snapshot, tmp_path, exported_at=EXPORTED_AT
    )
    metadata = json.loads(
        (result.bundle_path / "metadata.json").read_text(encoding="utf-8")
    )

    # B5 1.0 inherited fields.
    assert metadata["bundle_schema_version"] == "1.0"
    assert metadata["bundle_id"] == result.bundle_id
    assert metadata["variant_set"] == "custom"
    assert metadata["variant_tags"] == ["operations_export"]
    assert metadata["variant_tags"], "variant_tags must be non-empty"
    assert metadata["session_ids"] == {}
    assert metadata["has_compare_report"] is False
    assert metadata["has_thesis_report"] is False
    assert metadata["source"]["kind"] == "unknown"
    assert metadata["source"]["origin"] == f"operations_export:{INCIDENT_ID}"
    assert "M7 product evidence export" in metadata["source"]["notes"]
    assert metadata["produced_by"] == EXPORTER_VERSION
    assert metadata["warnings"] == []

    # M7.1 product-export additive fields.
    assert metadata["bundle_kind"] == "single_incident"
    assert metadata["operation_export_version"] == EXPORTER_VERSION
    assert metadata["incident_ids"] == [INCIDENT_ID]
    assert metadata["organization_id"] == ORG_ID
    assert metadata["network_id"] == NETWORK_ID
    assert metadata["created_from"] == {
        "incident_status": "RESOLVED",
        "exported_via_route": False,
    }
    assert metadata["created_at"] == EXPORTED_AT.isoformat()
    b5 = metadata["b5_compatibility"]
    assert b5["target_schema_version"] == "1.0"
    assert b5["pure_superset_intent"] is True
    assert b5["decision_gate"] == "M7.5_pending"
    assert b5["source_kind_emitted"] == "unknown"
    assert b5["variant_tags_emitted"] == ["operations_export"]


def test_metadata_carries_closed_incident_status(tmp_path: Path) -> None:
    session = FakeSession()
    session.seed(_make_incident(status="CLOSED"))
    snapshot = collect_single_incident_evidence_snapshot(
        session, INCIDENT_ID
    )
    result = write_single_incident_evidence_bundle(
        snapshot, tmp_path, exported_at=EXPORTED_AT
    )
    metadata = json.loads(
        (result.bundle_path / "metadata.json").read_text(encoding="utf-8")
    )
    assert metadata["created_from"]["incident_status"] == "CLOSED"
    assert metadata["created_from"]["exported_via_route"] is False


# --- 3. Per-incident files -----------------------------------------------


def test_per_incident_arrays_match_snapshot(tmp_path: Path) -> None:
    snapshot = _build_full_snapshot()
    result = write_single_incident_evidence_bundle(
        snapshot, tmp_path, exported_at=EXPORTED_AT
    )
    base = result.bundle_path / "incidents" / INCIDENT_ID

    incident_payload = json.loads(
        (base / "incident.json").read_text(encoding="utf-8")
    )
    assert incident_payload["id"] == INCIDENT_ID
    assert incident_payload["status"] == "RESOLVED"

    events = json.loads((base / "events.json").read_text(encoding="utf-8"))
    assert isinstance(events, list)
    assert [e["id"] for e in events] == [e.id for e in snapshot.events]

    for filename, attr in (
        ("recommendations.json", "recommendations"),
        ("policy_decisions.json", "policy_decisions"),
        ("human_decisions.json", "human_decisions"),
        ("action_attempts.json", "action_attempts"),
        ("observed_outcomes.json", "observed_outcomes"),
        ("audit_log.json", "audit_logs"),
    ):
        body = json.loads((base / filename).read_text(encoding="utf-8"))
        assert isinstance(body, list)
        assert [r["id"] for r in body] == [
            r.id for r in getattr(snapshot, attr)
        ]


def test_empty_collections_serialize_as_arrays(tmp_path: Path) -> None:
    snapshot = _build_minimal_snapshot()
    result = write_single_incident_evidence_bundle(
        snapshot, tmp_path, exported_at=EXPORTED_AT
    )
    base = result.bundle_path / "incidents" / INCIDENT_ID
    for filename in (
        "events.json",
        "recommendations.json",
        "policy_decisions.json",
        "human_decisions.json",
        "action_attempts.json",
        "observed_outcomes.json",
        "audit_log.json",
    ):
        body = json.loads((base / filename).read_text(encoding="utf-8"))
        assert body == [], filename


# --- 4. Determinism ------------------------------------------------------


def test_same_snapshot_writes_byte_identical_bundles(
    tmp_path: Path,
) -> None:
    snapshot_a = _build_full_snapshot()
    snapshot_b = _build_full_snapshot()
    root_a = tmp_path / "a"
    root_b = tmp_path / "b"
    res_a = write_single_incident_evidence_bundle(
        snapshot_a, root_a, exported_at=EXPORTED_AT
    )
    res_b = write_single_incident_evidence_bundle(
        snapshot_b, root_b, exported_at=EXPORTED_AT
    )
    assert res_a.bundle_id == res_b.bundle_id
    assert res_a.files_written == res_b.files_written
    for rel in res_a.files_written:
        a_bytes = (res_a.bundle_path / rel).read_bytes()
        b_bytes = (res_b.bundle_path / rel).read_bytes()
        assert a_bytes == b_bytes, rel


def test_generated_bundle_id_has_expected_shape(tmp_path: Path) -> None:
    snapshot = _build_full_snapshot()
    result = write_single_incident_evidence_bundle(
        snapshot, tmp_path, exported_at=EXPORTED_AT
    )
    assert result.bundle_id.startswith(f"ops_export_{INCIDENT_ID}_")
    suffix = result.bundle_id.removeprefix(f"ops_export_{INCIDENT_ID}_")
    assert len(suffix) == 12
    assert all(c in "0123456789abcdef" for c in suffix)


def test_canonical_writer_writes_sorted_compact_utf8_with_trailing_newline(
    tmp_path: Path,
) -> None:
    target = tmp_path / "x.json"
    write_canonical_json(target, {"b": 1, "a": [1, 2]})
    text = target.read_text(encoding="utf-8")
    assert text == '{"a":[1,2],"b":1}\n'


# --- 5. No overwrite -----------------------------------------------------


def test_existing_bundle_directory_blocks_write(tmp_path: Path) -> None:
    snapshot = _build_full_snapshot()
    res = write_single_incident_evidence_bundle(
        snapshot, tmp_path, exported_at=EXPORTED_AT
    )
    sentinel = res.bundle_path / "metadata.json"
    original_bytes = sentinel.read_bytes()
    with pytest.raises(EvidenceBundleAlreadyExistsError):
        write_single_incident_evidence_bundle(
            snapshot, tmp_path, exported_at=EXPORTED_AT
        )
    # Existing files untouched.
    assert sentinel.read_bytes() == original_bytes


def test_existing_target_blocks_even_if_supplied_id(
    tmp_path: Path,
) -> None:
    snapshot = _build_full_snapshot()
    bid = "ops_export_pre_existing"
    (tmp_path / bid).mkdir()
    with pytest.raises(EvidenceBundleAlreadyExistsError):
        write_single_incident_evidence_bundle(
            snapshot,
            tmp_path,
            exported_at=EXPORTED_AT,
            bundle_id=bid,
        )


# --- 6. Bundle id validation ---------------------------------------------


@pytest.mark.parametrize(
    "bad_id",
    [
        "",
        "not_prefixed",
        "ops_export_",  # empty after prefix
        "ops_export_../escape",
        "ops_export_a/b",
        "ops_export_a\\b",
        "ops_export_a..b",
        "ops_export_with space",
        "ops_export_with$dollar",
    ],
)
def test_invalid_bundle_id_rejected(
    bad_id: str, tmp_path: Path
) -> None:
    snapshot = _build_minimal_snapshot()
    with pytest.raises(EvidenceBundleInvalidIdError):
        write_single_incident_evidence_bundle(
            snapshot,
            tmp_path,
            exported_at=EXPORTED_AT,
            bundle_id=bad_id,
        )
    # No directories created on validation failure.
    assert list(tmp_path.iterdir()) == []


def test_safe_supplied_bundle_id_is_accepted(tmp_path: Path) -> None:
    snapshot = _build_minimal_snapshot()
    bid = "ops_export_demo_2026-05-05"
    result = write_single_incident_evidence_bundle(
        snapshot,
        tmp_path,
        exported_at=EXPORTED_AT,
        bundle_id=bid,
    )
    assert result.bundle_id == bid
    assert (tmp_path / bid / "metadata.json").is_file()


# --- 7. Forbidden content ------------------------------------------------


def test_forbidden_content_rejects_before_creating_directory(
    tmp_path: Path,
) -> None:
    session = FakeSession()
    session.seed(_make_incident(status="RESOLVED"))
    bad_event = _make_event(event_id="evt_bad", received_at=_ts(1))
    bad_event.payload_json = {"chain_of_thought": "leak"}
    session.seed(bad_event)
    # The collector itself rejects, but verify the writer's
    # defensive scan also rejects when called with an
    # already-built (artificially constructed) snapshot.
    with pytest.raises(EvidenceSnapshotForbiddenContentError):
        collect_single_incident_evidence_snapshot(session, INCIDENT_ID)
    # Nothing should have been written to tmp_path either.
    assert list(tmp_path.iterdir()) == []


def test_writer_runs_defensive_scan_on_arbitrary_snapshot(
    tmp_path: Path,
) -> None:
    """Build a snapshot directly (bypassing the collector's
    pre-scan) and confirm the writer still rejects forbidden
    content before creating the bundle directory."""
    from backend_ops.app.schemas.evidence_export import (
        ExportedEventRecord,
        ExportedIncidentRecord,
    )

    session = FakeSession()
    session.seed(_make_incident(status="RESOLVED"))
    clean = collect_single_incident_evidence_snapshot(
        session, INCIDENT_ID
    )

    # Manually replace events with one carrying a forbidden key.
    poisoned_event = ExportedEventRecord(
        id="evt_bad",
        incident_id=INCIDENT_ID,
        event_type="stockout.observed",
        source_type="MOCK_CONNECTOR",
        payload_json={"prompt": "do bad things"},
        received_at=_ts(1),
    )
    poisoned = clean.model_copy(update={"events": (poisoned_event,)})

    with pytest.raises(EvidenceSnapshotForbiddenContentError):
        write_single_incident_evidence_bundle(
            poisoned, tmp_path, exported_at=EXPORTED_AT
        )
    # No directory created.
    assert list(tmp_path.iterdir()) == []


# --- 8. No future surface introduced -------------------------------------


def test_writer_module_does_not_register_export_route() -> None:
    """M7.3b registered `POST /ops/incidents/{incident_id}/export-bundle`
    in the incidents API router. The M7.2b writer module must
    remain a route-free filesystem seam — it must not itself
    register a FastAPI route."""
    writer_path = (
        Path(__file__).resolve().parent.parent
        / "app"
        / "exporters"
        / "evidence_bundle"
        / "writer.py"
    )
    src = writer_path.read_text(encoding="utf-8")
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
            f"M7.2b writer must not register a FastAPI route; saw "
            f"{fragment!r}"
        )
    # The aggregate `/ops/evidence-exports` collection route is
    # still out of scope.
    observed_paths = {
        route.path for route in app.routes if isinstance(route, Route)
    }
    assert "/ops/evidence-exports" not in observed_paths


def test_writer_module_does_not_import_evidence_exports_model() -> None:
    """M7.3a legitimately introduces the `evidence_exports` model
    + migration. The M7.2b route-free writer must remain
    persistence-free — it must not import the new model or
    its read schema, since persistence composition is M7.3b's
    responsibility."""
    writer_path = (
        Path(__file__).resolve().parent.parent
        / "app"
        / "exporters"
        / "evidence_bundle"
        / "writer.py"
    )
    tree = ast.parse(writer_path.read_text(encoding="utf-8"))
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
        f"M7.2b writer must not import the M7.3a evidence_exports "
        f"persistence layer: {bad}"
    )


def test_writer_does_not_import_audit_or_db_session_modules() -> None:
    """The writer must be route-free and DB-free. Static check
    confirms no `services.audit`, no `db.session`, no
    SQLAlchemy session import sneaks into the writer module."""
    writer_mod = importlib.import_module(
        "backend_ops.app.exporters.evidence_bundle.writer"
    )
    src = Path(writer_mod.__file__).read_text(encoding="utf-8")
    tree = ast.parse(src)
    bad_imports: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module:
            if node.module.startswith("backend_ops.app.services.audit"):
                bad_imports.append(node.module)
            if node.module.startswith("backend_ops.app.db"):
                bad_imports.append(node.module)
            if node.module == "sqlalchemy.orm" or node.module.startswith(
                "sqlalchemy"
            ):
                bad_imports.append(node.module)
        elif isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name.startswith("sqlalchemy"):
                    bad_imports.append(alias.name)
    assert not bad_imports, (
        f"writer must not import audit/db/sqlalchemy modules; saw "
        f"{bad_imports}"
    )


# --- 9. Boundary ---------------------------------------------------------


_FORBIDDEN_TOP_LEVELS = {
    "backend",
    "src",
    "scripts",
    "data",
    "evaluation",
    "action_code_mapper",
}


@pytest.mark.parametrize(
    "module_path",
    [
        Path("backend_ops") / "app" / "exporters" / "__init__.py",
        Path("backend_ops")
        / "app"
        / "exporters"
        / "evidence_bundle"
        / "__init__.py",
        Path("backend_ops")
        / "app"
        / "exporters"
        / "evidence_bundle"
        / "writer.py",
    ],
    ids=lambda p: str(p),
)
def test_module_imports_no_forbidden_top_levels(
    module_path: Path,
) -> None:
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
        f"{module_path} imports forbidden top-levels: {offenders}"
    )


def test_writer_does_not_import_tools_bundler() -> None:
    writer_path = (
        Path(__file__).resolve().parent.parent
        / "app"
        / "exporters"
        / "evidence_bundle"
        / "writer.py"
    )
    tree = ast.parse(writer_path.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module:
            assert not node.module.startswith("tools"), (
                f"writer must not import {node.module}"
            )
        elif isinstance(node, ast.Import):
            for alias in node.names:
                assert not alias.name.startswith("tools"), (
                    f"writer must not import {alias.name}"
                )


# --- 10. Repository bundles/ untouched -----------------------------------


def test_writer_module_does_not_target_repo_bundles_directory() -> None:
    """Static check: the writer source must not embed the literal
    repo-relative path `bundles/` anywhere outside the module
    docstring. Tests use `tmp_path`; the writer takes
    `export_root` from the caller."""
    writer_mod = importlib.import_module(
        "backend_ops.app.exporters.evidence_bundle.writer"
    )
    src = Path(writer_mod.__file__).read_text(encoding="utf-8")
    tree = ast.parse(src)
    docstring_ids: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(
            node,
            (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef),
        ):
            body = getattr(node, "body", None) or []
            if (
                body
                and isinstance(body[0], ast.Expr)
                and isinstance(body[0].value, ast.Constant)
                and isinstance(body[0].value.value, str)
            ):
                docstring_ids.add(id(body[0].value))
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.Constant)
            and isinstance(node.value, str)
            and id(node) not in docstring_ids
        ):
            assert "bundles/" not in node.value, (
                f"writer must not reference the repo `bundles/` path; "
                f"saw {node.value!r} on line {node.lineno}"
            )


def test_repo_bundles_directory_is_unchanged_by_tests() -> None:
    """The repo bundles directory should never be touched by the
    M7.2b test suite. We verify the writer module's signature by
    confirming `export_root` is a positional/keyword Path
    parameter — i.e. the caller (test) supplies the destination,
    not the writer."""
    import inspect

    sig = inspect.signature(write_single_incident_evidence_bundle)
    assert "export_root" in sig.parameters
    # `from __future__ import annotations` keeps the annotation
    # as a string; compare textual form so the test does not
    # depend on PEP 563 evaluation.
    assert sig.parameters["export_root"].annotation in (Path, "Path")


# --- 11. exported_at timestamp guard -------------------------------------


def test_validate_exported_at_is_utc_accepts_utc() -> None:
    validate_exported_at_is_utc(
        datetime(2026, 5, 5, 12, 0, 0, tzinfo=timezone.utc)
    )


def test_validate_exported_at_is_utc_rejects_naive() -> None:
    with pytest.raises(EvidenceBundleInvalidTimestampError):
        validate_exported_at_is_utc(datetime(2026, 5, 5, 12, 0, 0))


def test_validate_exported_at_is_utc_rejects_non_utc_offset() -> None:
    plus_eight = timezone(timedelta(hours=8))
    with pytest.raises(EvidenceBundleInvalidTimestampError):
        validate_exported_at_is_utc(
            datetime(2026, 5, 5, 12, 0, 0, tzinfo=plus_eight)
        )


def test_writer_rejects_naive_exported_at(tmp_path: Path) -> None:
    snapshot = _build_minimal_snapshot()
    naive = datetime(2026, 5, 5, 12, 0, 0)
    with pytest.raises(EvidenceBundleInvalidTimestampError):
        write_single_incident_evidence_bundle(
            snapshot, tmp_path, exported_at=naive
        )
    # No bundle directory was created.
    assert list(tmp_path.iterdir()) == []


def test_writer_rejects_non_utc_exported_at(tmp_path: Path) -> None:
    snapshot = _build_minimal_snapshot()
    plus_eight = timezone(timedelta(hours=8))
    aware_non_utc = datetime(2026, 5, 5, 20, 0, 0, tzinfo=plus_eight)
    with pytest.raises(EvidenceBundleInvalidTimestampError):
        write_single_incident_evidence_bundle(
            snapshot, tmp_path, exported_at=aware_non_utc
        )
    assert list(tmp_path.iterdir()) == []


def test_writer_accepts_utc_exported_at(tmp_path: Path) -> None:
    snapshot = _build_minimal_snapshot()
    aware_utc = datetime(2026, 5, 5, 12, 0, 0, tzinfo=timezone.utc)
    result = write_single_incident_evidence_bundle(
        snapshot, tmp_path, exported_at=aware_utc
    )
    assert (result.bundle_path / "metadata.json").is_file()
