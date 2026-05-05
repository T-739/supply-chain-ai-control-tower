"""M7.2b route-free product evidence bundle writer.

Takes the typed `SingleIncidentEvidenceSnapshot` produced by the
M7.2a collector and writes a deterministic product evidence
bundle directory at `<export_root>/<bundle_id>/`.

This module is the M7.2b slice. Per the M7.1 contract §13 the
M7 sequence is:

- M7.1: contract (documentation only).
- M7.2a: read-only Evidence Snapshot Collector
  (DB → in-memory snapshot).
- M7.2b: this writer (snapshot → on-disk bundle directory).
- M7.3a: `evidence_exports` SQLAlchemy model + Alembic migration.
- M7.3b: `POST /ops/incidents/{incident_id}/export-bundle`
  endpoint that orchestrates collector → writer →
  `evidence_exports` row + audit row.
- M7.4: `review_report.md` / `audit_report.md` renderer.
- M7.5: B5 compatibility decision gate.

This module deliberately does NOT:

- register an HTTP route;
- create / read / write the `evidence_exports` table;
- append an `audit_logs` row;
- mutate any pre-existing bundle directory under the caller's
  `export_root`;
- write `review_report.md`, `audit_report.md`,
  `compare_report.json`, or `thesis_report.md`
  (M7.4 / B5-research-side concerns);
- synthesize a fake `sessions/{tag}/session_artifact.json`;
- read or import `backend.*`, `frontend.*`, `src.*`,
  `scripts.*`, `tools.bundler.*`, the L1 research core
  (`evaluation`, `action_code_mapper`, the L1 oracle case
  directory), or any wall-clock helper.

Per `PRODUCTIZATION_BOUNDARY.md` §2.1 / §2.5 the bundle is the
read-only evidence package consumed by B5. The exporter creates
**new** bundle directories only; it never overwrites or merges
into an existing directory. The B5 GET-only invariant is
unaffected — this module never touches `backend/`.

Determinism
-----------

Same snapshot + same `bundle_id` + same `exported_at` → byte-
identical bytes on disk. The serializer uses
`json.dumps(..., sort_keys=True, ensure_ascii=False,
separators=(",", ":")) + "\\n"` for every JSON file, with
datetimes pre-converted to ISO-8601 strings via Pydantic
`model_dump(mode="json")`. No `datetime.now()`, `time.time()`,
`uuid.uuid4()`, randomness, or system-hostname call appears
in this module.

B5 1.0 compatibility posture
----------------------------

Per the M7.1 contract §6 / §12, M7.5 is the gate that decides
whether the emitted bundle is B5 1.0-compatible without code
changes. M7.2b emits the **conservative pending** shape:

- `bundle_schema_version = "1.0"` — pure-superset target.
- `variant_set = "custom"` — product export has no research
  session variants.
- `variant_tags = ["operations_export"]` — non-empty
  placeholder per the contract, since B5 1.0 metadata pins
  `variant_tags` as ordered and non-empty.
- `session_ids = {}` — product export has no session
  subtree.
- `source.kind = "unknown"` — keeps the emitted value inside
  the closed B5 1.0 literal set
  (`"harness_repackage" | "fixture_builder" | "unknown"`).
  Product semantics are carried separately on the new
  `bundle_kind`, `operation_export_version`, `source.origin`,
  and `source.notes` fields.
- `b5_compatibility.decision_gate = "M7.5_pending"`.

This module does **not** assert that B5 has read the bundle
successfully. M7.5 owns that gate.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from backend_ops.app.schemas.evidence_export import (
    SingleIncidentEvidenceSnapshot,
)
from backend_ops.app.services.evidence_snapshot import (
    validate_snapshot_has_no_forbidden_export_content,
)


# Public exporter version. Pinned in source (no clock, no env
# read) so the same checkout writes byte-identical bundles.
EXPORTER_VERSION = "0.1.0"

_BUNDLE_ID_PREFIX = "ops_export_"
_BUNDLE_ID_PATTERN = re.compile(r"\A[A-Za-z0-9._\-]+\Z")
_INCIDENT_ID_SAFE_PATTERN = re.compile(r"\A[A-Za-z0-9._\-]+\Z")
_VARIANT_TAGS_EMITTED: tuple[str, ...] = ("operations_export",)
_SOURCE_KIND_EMITTED = "unknown"


# --- Public exception types ----------------------------------------------


class EvidenceBundleWriterError(Exception):
    """Base class for M7.2b writer errors."""


class EvidenceBundleAlreadyExistsError(EvidenceBundleWriterError):
    """Raised when the target bundle directory already exists.

    The M7.1 contract §11.3 forbids overwrite, merge, or in-place
    update — the writer's only response to a pre-existing target
    is to refuse and surface this error to the caller.
    """


class EvidenceBundleInvalidIdError(EvidenceBundleWriterError):
    """Raised when a caller-supplied or generated `bundle_id` is
    not a safe single path segment under the M7.1 namespace."""


class EvidenceBundleInvalidTimestampError(EvidenceBundleWriterError):
    """Raised when `exported_at` is not a timezone-aware UTC
    datetime.

    The bundle's `metadata.created_at` is the exporter's only
    wall-clock signal. Naive datetimes have ambiguous wall-clock
    meaning, and a non-UTC offset would cause two bundles
    written from different operator workstations to disagree on
    the same moment in `created_at`. The writer therefore
    rejects both shapes; callers must convert to UTC before
    calling.
    """


# --- Public result type --------------------------------------------------


@dataclass(frozen=True)
class EvidenceBundleWriteResult:
    """Outcome of a successful bundle write.

    `files_written` lists every file written to disk by this call,
    relative to `bundle_path`, in deterministic insertion order.
    Callers can persist or audit the list without re-walking the
    directory.
    """

    bundle_id: str
    bundle_path: Path
    files_written: tuple[str, ...]


# --- Canonical JSON serializer ------------------------------------------


def _canonical_text(payload: Any) -> str:
    """Render `payload` as canonical JSON text.

    Sorted keys, no ASCII escaping, compact separators, trailing
    newline. The output is byte-identical for byte-identical
    input. Datetimes / UUIDs / Decimals are not handled here —
    callers must pre-convert via `model_dump(mode="json")` (the
    snapshot records are Pydantic v2 models, so this is a one-
    line conversion).
    """
    return (
        json.dumps(
            payload,
            sort_keys=True,
            ensure_ascii=False,
            separators=(",", ":"),
        )
        + "\n"
    )


def write_canonical_json(path: Path, payload: Any) -> None:
    """Write `payload` to `path` in canonical JSON form.

    UTF-8, sorted keys, compact separators, trailing newline.
    The parent directory must already exist; this helper does
    not create intermediate directories so the caller controls
    the directory layout (and so we never accidentally create
    a directory outside the export root).
    """
    path.write_text(_canonical_text(payload), encoding="utf-8")


# --- Timestamp validation -----------------------------------------------


def validate_exported_at_is_utc(exported_at: datetime) -> None:
    """Reject non-UTC or naive `exported_at` values.

    Accepts: timezone-aware datetimes whose `utcoffset()` is
    exactly `timedelta(0)` (i.e. UTC, including any
    `timezone(timedelta(0))` alias).

    Rejects:

    - naive datetimes (`tzinfo is None`);
    - datetimes whose `utcoffset()` is `None`;
    - timezone-aware datetimes with a non-zero offset.

    Raises `EvidenceBundleInvalidTimestampError` on rejection.
    """
    if exported_at.tzinfo is None:
        raise EvidenceBundleInvalidTimestampError(
            "exported_at must be timezone-aware UTC; got a naive "
            f"datetime: {exported_at!r}"
        )
    offset = exported_at.utcoffset()
    if offset is None:
        raise EvidenceBundleInvalidTimestampError(
            "exported_at.utcoffset() returned None; the tzinfo "
            f"object {exported_at.tzinfo!r} does not declare an offset"
        )
    if offset != timedelta(0):
        raise EvidenceBundleInvalidTimestampError(
            "exported_at must be UTC (offset 0); got offset "
            f"{offset!r} on {exported_at!r}"
        )


# --- Bundle id helpers --------------------------------------------------


def _validate_bundle_id(bundle_id: str) -> None:
    """Reject any `bundle_id` that is not a safe single path segment
    under the M7.1 namespace (`ops_export_...`).

    Specifically rejects empty strings, missing prefix, any path
    separator (`/`, `\\`), parent-traversal segments (`..`), and
    any character outside the `[A-Za-z0-9._-]` set. The
    `_BUNDLE_ID_PATTERN` allows dots so SemVer-shaped suffixes
    are usable, but `..` is checked separately because the
    regex would otherwise admit it.
    """
    if not bundle_id:
        raise EvidenceBundleInvalidIdError("bundle_id must be non-empty")
    if not bundle_id.startswith(_BUNDLE_ID_PREFIX):
        raise EvidenceBundleInvalidIdError(
            f"bundle_id must start with {_BUNDLE_ID_PREFIX!r}; "
            f"got {bundle_id!r}"
        )
    if bundle_id == _BUNDLE_ID_PREFIX:
        raise EvidenceBundleInvalidIdError(
            "bundle_id must include a non-empty suffix after "
            f"{_BUNDLE_ID_PREFIX!r}"
        )
    if "/" in bundle_id or "\\" in bundle_id:
        raise EvidenceBundleInvalidIdError(
            f"bundle_id must not contain path separators; got "
            f"{bundle_id!r}"
        )
    if ".." in bundle_id:
        raise EvidenceBundleInvalidIdError(
            f"bundle_id must not contain '..'; got {bundle_id!r}"
        )
    if not _BUNDLE_ID_PATTERN.match(bundle_id):
        raise EvidenceBundleInvalidIdError(
            f"bundle_id must match {_BUNDLE_ID_PATTERN.pattern!r}; "
            f"got {bundle_id!r}"
        )


def _stable_suffix(snapshot: SingleIncidentEvidenceSnapshot) -> str:
    """Compute a deterministic short hash suffix for `bundle_id`.

    The suffix is the first 12 hex chars of the SHA-256 of:

      EXPORTER_VERSION + '\\n' + canonical_snapshot_json

    where `canonical_snapshot_json` is the snapshot's
    `model_dump(mode="json")` rendered through
    `_canonical_text(...)`. Same snapshot + same exporter
    version → same suffix; no clock, no randomness, no UUID,
    no hostname.
    """
    snapshot_dict = snapshot.model_dump(mode="json")
    canonical = _canonical_text(snapshot_dict)
    digest_input = (EXPORTER_VERSION + "\n" + canonical).encode("utf-8")
    return hashlib.sha256(digest_input).hexdigest()[:12]


def _generate_bundle_id(
    snapshot: SingleIncidentEvidenceSnapshot,
) -> str:
    """Build the deterministic default bundle id.

    Form: `ops_export_<incident_id>_<12-hex-suffix>`. The
    incident id has already been validated by the M2 model
    constraints (`String(64)` PK with the operations id
    convention) and is asserted here to be a safe segment so a
    rogue id cannot inject path traversal via the bundle id.
    """
    incident_id = snapshot.incident.id
    if not _INCIDENT_ID_SAFE_PATTERN.match(incident_id):
        raise EvidenceBundleInvalidIdError(
            f"incident_id {incident_id!r} is not a safe path segment"
        )
    return f"{_BUNDLE_ID_PREFIX}{incident_id}_{_stable_suffix(snapshot)}"


def generate_single_incident_evidence_bundle_id(
    snapshot: SingleIncidentEvidenceSnapshot,
) -> str:
    """Public helper — same deterministic bundle id the writer
    would generate, computed without any filesystem write.

    The future M7.3b route uses this to determine a safe
    bundle id and intended bundle path *before* it appends the
    `evidence.exported` audit row, so the audit row's
    `after_json` carries the same `bundle_id` that ends up on
    disk and on the persisted `evidence_exports` row.

    Wraps the existing private `_generate_bundle_id` plus the
    private `_validate_bundle_id` check so callers see the
    same `EvidenceBundleInvalidIdError` shape as the writer's
    no-overwrite path.
    """
    bundle_id = _generate_bundle_id(snapshot)
    _validate_bundle_id(bundle_id)
    return bundle_id


# --- Per-record serialization helpers -----------------------------------


def _records_payload(
    records: Iterable[Any],
) -> list[dict[str, Any]]:
    """Render a sequence of frozen snapshot records as a list of
    JSON-safe dicts, preserving M7.2a ordering."""
    return [r.model_dump(mode="json") for r in records]


def _build_metadata(
    *,
    snapshot: SingleIncidentEvidenceSnapshot,
    bundle_id: str,
    exported_at: datetime,
) -> dict[str, Any]:
    """Assemble the M7.1 contract `metadata.json` body.

    See the module docstring for the B5-compatibility-pending
    posture this slice emits.
    """
    incident = snapshot.incident
    warnings = [w.message for w in snapshot.warnings]
    metadata: dict[str, Any] = {
        # B5 1.0 inherited fields.
        "bundle_schema_version": "1.0",
        "bundle_id": bundle_id,
        "variant_set": "custom",
        "variant_tags": list(_VARIANT_TAGS_EMITTED),
        "session_ids": {},
        "has_compare_report": False,
        "has_thesis_report": False,
        "source": {
            "kind": _SOURCE_KIND_EMITTED,
            "origin": f"operations_export:{incident.id}",
            "notes": (
                "M7 product evidence export from the Operations DB; "
                "this bundle is not a research harness bundle."
            ),
        },
        "produced_by": EXPORTER_VERSION,
        "warnings": warnings,
        # M7.1 product-export additive fields.
        "bundle_kind": "single_incident",
        "operation_export_version": EXPORTER_VERSION,
        "incident_ids": [incident.id],
        "organization_id": incident.organization_id,
        "network_id": incident.network_id,
        "created_from": {
            "incident_status": incident.status,
            "exported_via_route": False,
        },
        "created_at": exported_at.isoformat(),
        "b5_compatibility": {
            "target_schema_version": "1.0",
            "pure_superset_intent": True,
            "decision_gate": "M7.5_pending",
            "source_kind_emitted": _SOURCE_KIND_EMITTED,
            "variant_tags_emitted": list(_VARIANT_TAGS_EMITTED),
        },
    }
    return metadata


# --- Public entry point --------------------------------------------------


def write_single_incident_evidence_bundle(
    snapshot: SingleIncidentEvidenceSnapshot,
    export_root: Path,
    *,
    exported_at: datetime,
    bundle_id: str | None = None,
) -> EvidenceBundleWriteResult:
    """Write a `single_incident` product evidence bundle to disk.

    Steps:

    1. Defensive forbidden-content scan against the snapshot.
    2. Validate `exported_at` is timezone-aware UTC.
    3. Resolve / validate `bundle_id` (deterministic default if
       omitted).
    4. Refuse to overwrite an existing
       `<export_root>/<bundle_id>/`.
    5. Create the bundle root + the per-incident subdirectory.
    6. Write `metadata.json` and the eight per-incident JSON
       files in canonical, deterministic form.
    7. Return the manifest.

    The caller owns the `export_root`; the writer never touches
    paths outside `<export_root>/<bundle_id>/`. The function is
    pure on the database side — no SQLAlchemy session, no
    `audit_logs` row, no `evidence_exports` row.

    Raises:

    - `EvidenceSnapshotForbiddenContentError` from the
      defensive scan if the snapshot carries forbidden content.
    - `EvidenceBundleInvalidTimestampError` if `exported_at`
      is naive or not UTC.
    - `EvidenceBundleInvalidIdError` if `bundle_id` is not a
      safe single path segment under `ops_export_`.
    - `EvidenceBundleAlreadyExistsError` if the target bundle
      directory already exists.
    """
    # 1. Defensive scan. The M7.2a collector already runs the
    # same check before returning, but a future caller may
    # build a snapshot via another path (test helper, M7.3b
    # service composition); the M7.1 contract requires
    # reject-on-detection here too.
    validate_snapshot_has_no_forbidden_export_content(snapshot)

    # 2. Timestamp validation. Done before any directory
    # creation so a bad `exported_at` cannot leave behind a
    # half-written bundle.
    validate_exported_at_is_utc(exported_at)

    # 3. Bundle id.
    if bundle_id is None:
        bundle_id = _generate_bundle_id(snapshot)
    _validate_bundle_id(bundle_id)

    bundle_path = export_root / bundle_id

    # 4. No-overwrite invariant. Use `exists()` so that a
    # symlink at the target path also blocks (the writer must
    # not silently follow a symlink into someone else's
    # directory).
    if bundle_path.exists():
        raise EvidenceBundleAlreadyExistsError(
            f"bundle directory already exists: {bundle_path}"
        )

    # 5. Create directories. `parents=True` lets the caller
    # supply a not-yet-existing `export_root` (e.g. a
    # `tmp_path` subdir); the writer never escapes
    # `export_root`.
    incident = snapshot.incident
    if not _INCIDENT_ID_SAFE_PATTERN.match(incident.id):
        # Defense in depth: the M2 PK constraint already pins
        # the format, but a rogue incident id must not cause a
        # path traversal here.
        raise EvidenceBundleInvalidIdError(
            f"incident_id {incident.id!r} is not a safe path segment"
        )
    bundle_path.mkdir(parents=True, exist_ok=False)
    incidents_dir = bundle_path / "incidents" / incident.id
    incidents_dir.mkdir(parents=True, exist_ok=False)

    # 6. Write metadata + per-incident JSON files in a fixed
    # order. The order is the writer's contract; the
    # `files_written` tuple in the result mirrors it exactly.
    metadata = _build_metadata(
        snapshot=snapshot,
        bundle_id=bundle_id,
        exported_at=exported_at,
    )
    files_written: list[str] = []

    write_canonical_json(bundle_path / "metadata.json", metadata)
    files_written.append("metadata.json")

    incident_payload = incident.model_dump(mode="json")
    incident_rel = f"incidents/{incident.id}"

    write_canonical_json(
        incidents_dir / "incident.json", incident_payload
    )
    files_written.append(f"{incident_rel}/incident.json")

    per_incident_arrays: tuple[tuple[str, Iterable[Any]], ...] = (
        ("events.json", snapshot.events),
        ("recommendations.json", snapshot.recommendations),
        ("policy_decisions.json", snapshot.policy_decisions),
        ("human_decisions.json", snapshot.human_decisions),
        ("action_attempts.json", snapshot.action_attempts),
        ("observed_outcomes.json", snapshot.observed_outcomes),
        ("audit_log.json", snapshot.audit_logs),
    )
    for filename, records in per_incident_arrays:
        write_canonical_json(
            incidents_dir / filename, _records_payload(records)
        )
        files_written.append(f"{incident_rel}/{filename}")

    return EvidenceBundleWriteResult(
        bundle_id=bundle_id,
        bundle_path=bundle_path,
        files_written=tuple(files_written),
    )


__all__ = (
    "EXPORTER_VERSION",
    "EvidenceBundleAlreadyExistsError",
    "EvidenceBundleInvalidIdError",
    "EvidenceBundleInvalidTimestampError",
    "EvidenceBundleWriteResult",
    "EvidenceBundleWriterError",
    "generate_single_incident_evidence_bundle_id",
    "validate_exported_at_is_utc",
    "write_canonical_json",
    "write_single_incident_evidence_bundle",
)
