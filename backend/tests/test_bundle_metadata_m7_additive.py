"""M7.5b — B5 metadata additive-field patch tests.

Pins the read-side compatibility decision recorded in
``docs/product/M7_5_B5_COMPATIBILITY_DECISION.md``:

- B5 ``BundleMetadata`` accepts the eight M7 product-export
  additive metadata keys (Option B: declared as ``Optional``,
  ``extra="forbid"`` preserved).
- B5 still rejects genuinely unknown future keys.
- B5 ``BundleRepository`` can read an on-disk M7 product
  bundle end-to-end (``build_index`` returns the bundle and
  ``load_detail`` surfaces it without exception, despite the
  bundle's missing ``sessions/`` subtree).
- Existing showcase-style metadata without the additive keys
  still validates unchanged.

All filesystem work happens under ``tmp_path``. No persistent
fixture is added under repo ``bundles/``. B5 stays GET-only —
this slice changes a Pydantic model only, not any route.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from backend.models.bundle_models import BundleMetadata
from backend.repository.bundle_repository import (
    BundleRepository,
    MalformedBundleError,
)


# --- Representative metadata builders -----------------------------------


_M7_ADDITIVE_KEYS: tuple[str, ...] = (
    "bundle_kind",
    "incident_ids",
    "operation_export_version",
    "created_at",
    "created_from",
    "organization_id",
    "network_id",
    "b5_compatibility",
)


def _b5_inherited_metadata(
    *, bundle_id: str = "fixture_b5_inherited_v1"
) -> dict[str, Any]:
    """A minimal pre-M7 / showcase-style B5 1.0 metadata shape.

    Carries exactly the fields a B5 1.0 showcase bundle has
    historically emitted; no M7 additive keys.
    """
    return {
        "bundle_schema_version": "1.0",
        "bundle_id": bundle_id,
        "variant_set": "default_3_mode",
        "variant_tags": [
            "baseline_static",
            "path_c_cold",
            "path_c_warm",
        ],
        "session_ids": {
            "baseline_static": "sess_baseline",
            "path_c_cold": "sess_cold",
            "path_c_warm": "sess_warm",
        },
        "has_compare_report": False,
        "has_thesis_report": False,
        "source": {
            "kind": "fixture_builder",
            "origin": "fixture://b5_inherited",
            "notes": "",
        },
        "produced_by": "fixture_builder/0",
        "warnings": [],
    }


def _m7_product_metadata(
    *,
    bundle_id: str = "ops_export_inc_m7_5b_probe_aaaaaaaaaaaa",
    incident_id: str = "inc_m7_5b_probe",
) -> dict[str, Any]:
    """An M7 single-incident product evidence ``metadata.json``.

    Mirrors the shape the M7.2b writer emits today, including
    the eight product-export additive top-level keys.
    """
    return {
        # B5 1.0 inherited fields.
        "bundle_schema_version": "1.0",
        "bundle_id": bundle_id,
        "variant_set": "custom",
        "variant_tags": ["operations_export"],
        "session_ids": {},
        "has_compare_report": False,
        "has_thesis_report": False,
        "source": {
            "kind": "unknown",
            "origin": f"operations_export:{incident_id}",
            "notes": (
                "M7 product evidence export from the Operations DB; "
                "this bundle is not a research harness bundle."
            ),
        },
        "produced_by": "0.1.0",
        "warnings": [],
        # M7 product-export additive fields.
        "bundle_kind": "single_incident",
        "operation_export_version": "0.1.0",
        "incident_ids": [incident_id],
        "organization_id": "org_demo",
        "network_id": "net_m7_5b",
        "created_from": {
            "incident_status": "RESOLVED",
            "exported_via_route": False,
        },
        "created_at": "2026-05-05T12:00:00+00:00",
        "b5_compatibility": {
            "target_schema_version": "1.0",
            "pure_superset_intent": True,
            "decision_gate": "M7.5_pending",
            "source_kind_emitted": "unknown",
            "variant_tags_emitted": ["operations_export"],
        },
    }


def _write_m7_bundle(root: Path) -> str:
    """Materialise a minimal-but-real M7 bundle layout under ``root``.

    Writes ``metadata.json`` plus the per-incident JSON sidecars
    and the two derived Markdown views. Sidecars are stub-shaped
    arrays / objects — B5 does not open them, so the contents
    are intentionally minimal. No ``sessions/``, no
    ``compare_report.json``, no ``thesis_report.md`` is written
    (the M7 contract forbids fabricating them).
    """
    metadata = _m7_product_metadata()
    bundle_id = metadata["bundle_id"]
    incident_id = metadata["incident_ids"][0]

    bundle_dir = root / bundle_id
    incidents_dir = bundle_dir / "incidents" / incident_id
    incidents_dir.mkdir(parents=True)

    (bundle_dir / "metadata.json").write_text(
        json.dumps(metadata, sort_keys=True), encoding="utf-8"
    )
    (bundle_dir / "review_report.md").write_text(
        "# Evidence Review Report\n", encoding="utf-8"
    )
    (bundle_dir / "audit_report.md").write_text(
        "# Evidence Audit Report\n", encoding="utf-8"
    )
    (incidents_dir / "incident.json").write_text(
        json.dumps({"id": incident_id}), encoding="utf-8"
    )
    for sidecar in (
        "events.json",
        "recommendations.json",
        "policy_decisions.json",
        "human_decisions.json",
        "action_attempts.json",
        "observed_outcomes.json",
        "audit_log.json",
    ):
        (incidents_dir / sidecar).write_text("[]", encoding="utf-8")
    return bundle_id


# --- 1. M7 product metadata is accepted ---------------------------------


def test_bundle_metadata_accepts_m7_product_payload() -> None:
    metadata = _m7_product_metadata()
    parsed = BundleMetadata.model_validate(metadata)

    # B5 1.0 inherited fields survived unchanged.
    assert parsed.bundle_schema_version == "1.0"
    assert parsed.bundle_id == metadata["bundle_id"]
    assert parsed.variant_set == "custom"
    assert parsed.variant_tags == ["operations_export"]
    assert parsed.session_ids == {}
    assert parsed.has_compare_report is False
    assert parsed.has_thesis_report is False
    assert parsed.source.kind == "unknown"
    assert parsed.source.origin == metadata["source"]["origin"]
    assert parsed.produced_by == "0.1.0"
    assert parsed.warnings == []

    # All 8 M7 additive fields are surfaced verbatim on the model.
    assert parsed.bundle_kind == "single_incident"
    assert parsed.incident_ids == [metadata["incident_ids"][0]]
    assert parsed.operation_export_version == "0.1.0"
    assert parsed.created_at == "2026-05-05T12:00:00+00:00"
    assert parsed.created_from == {
        "incident_status": "RESOLVED",
        "exported_via_route": False,
    }
    assert parsed.organization_id == "org_demo"
    assert parsed.network_id == "net_m7_5b"
    assert isinstance(parsed.b5_compatibility, dict)
    assert parsed.b5_compatibility["decision_gate"] == "M7.5_pending"


def test_every_m7_additive_field_is_declared_on_the_model() -> None:
    """Pin the additive-field set against the contract list.

    If the M7 writer ever introduces a ninth additive top-level
    key, this test fails until the model is updated — preventing
    a silent regression to the M7.5a "MalformedBundleError"
    state.
    """
    declared = set(BundleMetadata.model_fields.keys())
    for key in _M7_ADDITIVE_KEYS:
        assert key in declared, (
            f"BundleMetadata is missing M7 additive field {key!r}; "
            "the M7.5b patch is incomplete or has regressed"
        )


# --- 2. Unknown extras still rejected -----------------------------------


def test_bundle_metadata_still_rejects_unknown_extra_keys() -> None:
    metadata = _m7_product_metadata()
    metadata["unexpected_future_key"] = "surprise"
    with pytest.raises(ValidationError) as excinfo:
        BundleMetadata.model_validate(metadata)
    # Confirms we did NOT switch the whole model to extra="allow".
    msg = str(excinfo.value)
    assert "unexpected_future_key" in msg
    assert "extra_forbidden" in msg or "Extra inputs are not permitted" in msg


def test_bundle_metadata_model_config_is_still_extra_forbid() -> None:
    """Static pin: M7.5b chose Option B (explicit Optional fields)
    over Option A (extra="allow"). Future refactors must not
    silently flip this back to "allow", which would weaken the
    B5 1.0 contract guarantee."""
    assert BundleMetadata.model_config.get("extra") == "forbid"


# --- 3. Repository can load_detail an on-disk M7 bundle -----------------


def test_repository_load_detail_succeeds_on_m7_bundle(
    tmp_path: Path,
) -> None:
    bundle_id = _write_m7_bundle(tmp_path)
    repo = BundleRepository(tmp_path)

    detail = repo.load_detail(bundle_id)

    assert detail.metadata.bundle_id == bundle_id
    assert detail.metadata.variant_set == "custom"
    assert detail.metadata.variant_tags == ["operations_export"]
    # `sessions/` is intentionally absent for M7 product bundles;
    # the repository surfaces this as a null-safe per-tag summary.
    assert len(detail.sessions) == 1
    only = detail.sessions[0]
    assert only.variant_tag == "operations_export"
    assert only.session_artifact_loadable is False
    assert only.memory_jsonl_present is False
    # Optional B5 artifacts are absent and that's expected.
    assert detail.compare_report_raw is None
    assert detail.thesis_report_raw_markdown is None


def test_repository_load_detail_does_not_raise_on_missing_sessions_dir(
    tmp_path: Path,
) -> None:
    """Defensive duplicate of the §5.3 finding from the M7.5a
    decision doc: no `sessions/` subtree must not raise."""
    bundle_id = _write_m7_bundle(tmp_path)
    repo = BundleRepository(tmp_path)
    bundle_dir = tmp_path / bundle_id
    assert not (bundle_dir / "sessions").exists()
    # No exception must be raised.
    repo.load_detail(bundle_id)


# --- 4. build_index includes the M7 bundle (no silent skip) -------------


def test_repository_build_index_includes_m7_bundle(tmp_path: Path) -> None:
    bundle_id = _write_m7_bundle(tmp_path)
    repo = BundleRepository(tmp_path)

    idx = repo.build_index()

    bundle_ids = [entry.bundle_id for entry in idx.bundles]
    assert bundle_id in bundle_ids, (
        f"M7 product bundle {bundle_id!r} is missing from "
        f"build_index() results: {bundle_ids}"
    )
    entry = next(e for e in idx.bundles if e.bundle_id == bundle_id)
    assert entry.variant_set == "custom"
    assert entry.variant_tags == ["operations_export"]
    assert entry.has_compare_report is False
    assert entry.has_thesis_report is False
    assert entry.bundle_schema_version == "1.0"


# --- 5. Pre-M7 showcase metadata still validates ------------------------


def test_pre_m7_showcase_metadata_still_validates() -> None:
    metadata = _b5_inherited_metadata()
    parsed = BundleMetadata.model_validate(metadata)
    assert parsed.variant_set == "default_3_mode"
    # Every M7 additive field is unset on a pre-M7 bundle — this
    # is the half of "pure superset" that protects existing
    # showcase bundles from regression.
    for key in _M7_ADDITIVE_KEYS:
        assert getattr(parsed, key) is None, key


def test_pre_m7_showcase_metadata_rejects_unknown_extra_key() -> None:
    """Sanity: the strict-extra posture is also live for pre-M7
    metadata, not only for M7-shaped payloads."""
    metadata = _b5_inherited_metadata()
    metadata["unexpected_legacy_key"] = "boom"
    with pytest.raises(ValidationError):
        BundleMetadata.model_validate(metadata)


# --- 6. Sanity guard: malformed metadata still raises -------------------


def test_repository_still_raises_on_malformed_metadata(
    tmp_path: Path,
) -> None:
    """The Option B patch must not weaken the existing
    MalformedBundleError signal — only the *additive* keys are
    relaxed; structural / required-field breakage still surfaces.
    """
    bundle_id = _write_m7_bundle(tmp_path)
    bundle_dir = tmp_path / bundle_id
    bad_metadata = _m7_product_metadata()
    # Break a required B5 field.
    bad_metadata.pop("bundle_schema_version")
    (bundle_dir / "metadata.json").write_text(
        json.dumps(bad_metadata), encoding="utf-8"
    )
    repo = BundleRepository(tmp_path)
    with pytest.raises(MalformedBundleError):
        repo.load_detail(bundle_id)
