"""M7.6 — B5 read coverage for the M7 product evidence bundle.

These tests build a real M7 ``single_incident`` product
evidence bundle in ``tmp_path`` using the real M7.2b writer
and the real M7.4a renderer, then point the existing B5
``BundleRepository`` at the temp root to assert end-to-end
read compatibility:

- B5 ``build_index()`` surfaces the product bundle (no silent
  skip).
- B5 ``load_detail()`` returns a valid ``BundleDetailResponse``
  carrying both the B5-1.0 inherited fields and the M7
  product-additive fields, with the per-tag session summary
  null-safely reporting the absent ``sessions/`` subtree.
- The product sibling files (``incidents/``,
  ``review_report.md``, ``audit_report.md``) do not perturb
  the read path.
- B5 still rejects genuinely unknown extra metadata keys —
  the M7.5b Option-B posture remains strict for non-M7
  additives.
- The bundle on disk does not synthesise a fake ``sessions/``
  subtree, ``compare_report.json``, or ``thesis_report.md``.

The slice deliberately does not commit a fixture bundle
under repo ``bundles/``. All filesystem work happens under
``tmp_path``. B5 stays GET-only — these tests change a
Pydantic model only, not any route.
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from backend.models.bundle_models import BundleMetadata
from backend.repository.bundle_repository import (
    BundleRepository,
    MalformedBundleError,
)

from backend_ops.app.exporters.evidence_bundle import (
    render_single_incident_evidence_reports,
    write_single_incident_evidence_bundle,
)
from backend_ops.app.schemas.evidence_export import (
    ExportedIncidentRecord,
    SingleIncidentEvidenceSnapshot,
)


# --- M7 snapshot builder -------------------------------------------------


_INCIDENT_ID = "inc_m7_6_b5_read"
_ORG_ID = "org_demo"
_NETWORK_ID = "net_m7_6"
_T0 = datetime(2026, 5, 5, 9, 0, 0, tzinfo=timezone.utc)
_EXPORTED_AT = datetime(2026, 5, 5, 12, 0, 0, tzinfo=timezone.utc)


def _build_minimal_snapshot() -> SingleIncidentEvidenceSnapshot:
    """A valid resolved-incident snapshot with no related rows.

    Each collection serialises as ``[]`` on disk; the M7 writer
    accepts the shape and the M7 renderer renders compact
    "None recorded." sections. This keeps the fixture
    deterministic and byte-stable without depending on the
    M7.2a collector or the FakeSession plumbing.
    """
    incident = ExportedIncidentRecord(
        id=_INCIDENT_ID,
        organization_id=_ORG_ID,
        network_id=_NETWORK_ID,
        title="m7.6 b5 read coverage",
        incident_type="stockout",
        severity="MEDIUM",
        status="RESOLVED",
        created_at=_T0,
        updated_at=_T0,
        sla_deadline_at=None,
    )
    return SingleIncidentEvidenceSnapshot(incident=incident)


def _write_real_m7_bundle(tmp_path: Path) -> Path:
    """Produce a real M7 product bundle under ``tmp_path`` using
    the M7.2b writer and the M7.4a renderer."""
    snapshot = _build_minimal_snapshot()
    write_res = write_single_incident_evidence_bundle(
        snapshot, tmp_path, exported_at=_EXPORTED_AT
    )
    render_single_incident_evidence_reports(write_res.bundle_path)
    return write_res.bundle_path


# --- 1. B5 indexes the M7 product bundle ---------------------------------


def test_b5_build_index_includes_m7_product_bundle(tmp_path: Path) -> None:
    bundle_dir = _write_real_m7_bundle(tmp_path)
    repo = BundleRepository(tmp_path)

    idx = repo.build_index()
    bundle_ids = [entry.bundle_id for entry in idx.bundles]
    assert bundle_dir.name in bundle_ids, (
        "M7 product bundle was silently skipped from build_index() — "
        "the M7.5b additive-field patch may have regressed; "
        f"observed ids: {bundle_ids}"
    )

    entry = next(
        e for e in idx.bundles if e.bundle_id == bundle_dir.name
    )
    assert entry.variant_set == "custom"
    assert entry.variant_tags == ["operations_export"]
    assert entry.has_compare_report is False
    assert entry.has_thesis_report is False
    assert entry.bundle_schema_version == "1.0"
    assert idx.bundle_schema_version == "1.0"


# --- 2. B5 loads M7 product bundle detail --------------------------------


def test_b5_load_detail_succeeds_for_m7_product_bundle(
    tmp_path: Path,
) -> None:
    bundle_dir = _write_real_m7_bundle(tmp_path)
    repo = BundleRepository(tmp_path)

    detail = repo.load_detail(bundle_dir.name)

    meta = detail.metadata
    # B5-1.0 inherited fields.
    assert meta.bundle_schema_version == "1.0"
    assert meta.bundle_id == bundle_dir.name
    assert meta.variant_set == "custom"
    assert meta.variant_tags == ["operations_export"]
    assert meta.session_ids == {}
    assert meta.has_compare_report is False
    assert meta.has_thesis_report is False
    assert meta.source.kind == "unknown"
    assert meta.source.origin == f"operations_export:{_INCIDENT_ID}"
    assert meta.warnings == []

    # M7 additive fields (read-through after the M7.5b Option-B
    # patch).
    assert meta.bundle_kind == "single_incident"
    assert meta.incident_ids is not None
    assert len(meta.incident_ids) == 1
    assert meta.incident_ids[0] == _INCIDENT_ID
    assert isinstance(meta.operation_export_version, str)
    assert meta.operation_export_version
    assert isinstance(meta.b5_compatibility, dict)
    assert meta.organization_id == _ORG_ID
    assert meta.network_id == _NETWORK_ID
    assert isinstance(meta.created_from, dict)
    assert isinstance(meta.created_at, str) and meta.created_at

    # Optional B5 artifacts must remain absent / null.
    assert detail.compare_report_raw is None
    assert detail.thesis_report_raw_markdown is None
    # Repository did not surface a load_warnings about
    # has_compare_report / has_thesis_report mismatch — both
    # flags are False, so the repository should not attempt to
    # read either file at all.
    for w in detail.load_warnings:
        assert "compare_report" not in w, w
        assert "thesis_report" not in w, w


def test_b5_load_detail_handles_missing_sessions_directory(
    tmp_path: Path,
) -> None:
    """The product writer never creates ``sessions/``. The B5
    repository must surface this as a null-safe per-tag session
    summary, not as an exception."""
    bundle_dir = _write_real_m7_bundle(tmp_path)
    assert not (bundle_dir / "sessions").exists()

    repo = BundleRepository(tmp_path)
    detail = repo.load_detail(bundle_dir.name)

    assert len(detail.sessions) == 1
    only = detail.sessions[0]
    assert only.variant_tag == "operations_export"
    assert only.session_artifact_loadable is False
    assert only.memory_jsonl_present is False
    # Numeric KPI fields stay None when the artifact is absent.
    assert only.session_id is None
    assert only.mode is None
    assert only.events_observed is None
    assert only.events_with_outcome is None
    assert only.total_cost is None
    assert only.avg_cost is None
    assert only.sla_preservation_rate is None
    assert only.auto_execute_success_rate is None
    # The summary's local warnings list should record the
    # missing artifact rather than throw.
    assert any(
        "session_artifact" in w for w in only.warnings
    ), only.warnings


def test_b5_load_session_artifact_is_null_safe_for_m7_bundle(
    tmp_path: Path,
) -> None:
    bundle_dir = _write_real_m7_bundle(tmp_path)
    repo = BundleRepository(tmp_path)

    sa = repo.load_session_artifact(bundle_dir.name, "operations_export")
    assert sa.bundle_id == bundle_dir.name
    assert sa.variant_tag == "operations_export"
    assert sa.session_artifact_loadable is False
    assert sa.session_artifact_raw is None
    assert sa.memory_jsonl_present is False
    assert any("session_artifact" in w for w in sa.load_warnings)


# --- 3. Product sibling files don't break the read path -----------------


def test_product_sibling_files_present_and_do_not_break_read(
    tmp_path: Path,
) -> None:
    bundle_dir = _write_real_m7_bundle(tmp_path)

    # Sanity: the real M7 writer + renderer produced the expected
    # product siblings next to metadata.json.
    assert (bundle_dir / "metadata.json").is_file()
    assert (bundle_dir / "review_report.md").is_file()
    assert (bundle_dir / "audit_report.md").is_file()
    incidents_dir = bundle_dir / "incidents" / _INCIDENT_ID
    assert incidents_dir.is_dir()
    for sidecar in (
        "incident.json",
        "events.json",
        "recommendations.json",
        "policy_decisions.json",
        "human_decisions.json",
        "action_attempts.json",
        "observed_outcomes.json",
        "audit_log.json",
    ):
        assert (incidents_dir / sidecar).is_file(), sidecar

    # Repository read path is unaffected by these siblings.
    repo = BundleRepository(tmp_path)
    idx = repo.build_index()
    assert any(e.bundle_id == bundle_dir.name for e in idx.bundles)
    detail = repo.load_detail(bundle_dir.name)
    assert detail.metadata.bundle_id == bundle_dir.name


def test_b5_does_not_open_per_incident_json_or_markdown(
    tmp_path: Path,
) -> None:
    """Defensive contract test: B5 must not read or interpret
    ``incidents/{id}/*.json`` or the derived Markdown views.

    We simulate that by corrupting every product-only sibling
    after the real writer has produced a clean bundle. B5 must
    still load the bundle without exception, because it never
    opens these files in the first place. The metadata stays
    pristine — we only break files that B5 promises not to
    touch.
    """
    bundle_dir = _write_real_m7_bundle(tmp_path)

    # Replace each product-only sibling with bytes that would
    # raise if B5 tried to JSON-decode or render them.
    corrupt = b"\x00\x01\x02\xff\xfe not-json not-markdown \x00"
    for victim in (
        bundle_dir / "review_report.md",
        bundle_dir / "audit_report.md",
        bundle_dir / "incidents" / _INCIDENT_ID / "incident.json",
        bundle_dir / "incidents" / _INCIDENT_ID / "events.json",
        bundle_dir / "incidents" / _INCIDENT_ID / "recommendations.json",
        bundle_dir / "incidents" / _INCIDENT_ID / "policy_decisions.json",
        bundle_dir / "incidents" / _INCIDENT_ID / "human_decisions.json",
        bundle_dir / "incidents" / _INCIDENT_ID / "action_attempts.json",
        bundle_dir / "incidents" / _INCIDENT_ID / "observed_outcomes.json",
        bundle_dir / "incidents" / _INCIDENT_ID / "audit_log.json",
    ):
        assert victim.exists(), victim
        victim.write_bytes(corrupt)

    repo = BundleRepository(tmp_path)
    # Both calls must succeed — B5 never opens these files.
    repo.build_index()
    detail = repo.load_detail(bundle_dir.name)
    assert detail.metadata.bundle_id == bundle_dir.name


# --- 4. B5 still rejects unknown metadata extras -------------------------


def test_b5_load_detail_rejects_unknown_metadata_key_after_m7_5b(
    tmp_path: Path,
) -> None:
    bundle_dir = _write_real_m7_bundle(tmp_path)
    metadata_path = bundle_dir / "metadata.json"
    metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
    metadata["unexpected_future_key"] = "surprise"
    metadata_path.write_text(
        json.dumps(metadata, sort_keys=True), encoding="utf-8"
    )

    repo = BundleRepository(tmp_path)
    with pytest.raises(MalformedBundleError) as excinfo:
        repo.load_detail(bundle_dir.name)
    assert "unexpected_future_key" in str(excinfo.value)


def test_b5_metadata_model_validation_pins_extra_forbid(
    tmp_path: Path,
) -> None:
    """Validate the same shape directly through the Pydantic
    model so the strict-extra posture is pinned without going
    through the repository helpers."""
    bundle_dir = _write_real_m7_bundle(tmp_path)
    metadata = json.loads(
        (bundle_dir / "metadata.json").read_text(encoding="utf-8")
    )

    # Round-trip cleanly first.
    BundleMetadata.model_validate(metadata)

    metadata["unexpected_future_key"] = "surprise"
    with pytest.raises(ValidationError):
        BundleMetadata.model_validate(metadata)


# --- 5. No fake B5 session synthesis on disk -----------------------------


def test_writer_did_not_synthesize_fake_b5_subtrees(
    tmp_path: Path,
) -> None:
    bundle_dir = _write_real_m7_bundle(tmp_path)
    assert not (bundle_dir / "sessions").exists(), (
        "M7 writer must not create sessions/ — that would violate "
        "PRODUCT_EVIDENCE_EXPORT_CONTRACT.md §6"
    )
    assert not (bundle_dir / "compare_report.json").exists()
    assert not (bundle_dir / "thesis_report.md").exists()


def test_repo_bundles_directory_is_not_written_to(
    tmp_path: Path,
) -> None:
    """All M7.6 filesystem work must stay under ``tmp_path``.

    Confirms the test routes through the writer's
    caller-supplied ``export_root`` parameter (so the repo
    ``bundles/`` directory is never touched). This pins the
    spec rule "Do not write persistent generated bundles under
    repo bundles/".
    """
    bundle_dir = _write_real_m7_bundle(tmp_path)
    assert tmp_path in bundle_dir.parents or bundle_dir.parent == tmp_path
    repo_bundles = (
        Path(__file__).resolve().parents[2] / "bundles"
    )
    # If the repo has a `bundles/` directory at all, the M7 bundle
    # we just wrote must not be inside it.
    if repo_bundles.exists():
        assert bundle_dir.name not in {
            p.name for p in repo_bundles.iterdir() if p.is_dir()
        }


# --- 6. Determinism cross-check ------------------------------------------


def test_two_independent_temp_bundles_share_bundle_id(
    tmp_path: Path,
) -> None:
    """The M7 writer's bundle id is deterministic for byte-
    identical snapshot input. Two temp roots must produce the
    same bundle id and the same metadata.json bytes — this
    pins the determinism the M7.5 decision relies on for
    repeatable B5 read tests."""
    root_a = tmp_path / "a"
    root_b = tmp_path / "b"
    root_a.mkdir()
    root_b.mkdir()
    bundle_a = _write_real_m7_bundle(root_a)
    bundle_b = _write_real_m7_bundle(root_b)
    assert bundle_a.name == bundle_b.name
    assert (bundle_a / "metadata.json").read_bytes() == (
        bundle_b / "metadata.json"
    ).read_bytes()
