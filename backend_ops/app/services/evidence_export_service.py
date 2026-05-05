"""M7.3b single-incident evidence export service.

Composes:

- M7.2a `collect_single_incident_evidence_snapshot` (read).
- M7.2b `generate_single_incident_evidence_bundle_id` (pure helper)
  + `write_single_incident_evidence_bundle` (filesystem write).
- M7.3a `EvidenceExport` model (persistence).
- the existing `services.audit.append_audit_log` helper
  (incident-scoped audit row).

Sequencing (per the M7.1 contract §13 and §8 truth-separation
rules):

1. Initial snapshot — exercises the M7.2a status guard
   (RESOLVED / CLOSED only) and the forbidden-content scan.
2. Pre-determine the bundle id deterministically from that
   snapshot (no clock, no UUID, no randomness — pure hash of
   the snapshot + exporter version).
3. **DB pre-check**: refuse a `bundle_id` that is already
   recorded on `evidence_exports`. This precedes the
   filesystem `bundle_path.exists()` check so a stale-row +
   missing-dir combination cannot let the writer create an
   orphan directory before the DB UNIQUE constraint trips at
   flush time.
4. Pre-determine the intended bundle path
   `<export_root>/<bundle_id>/`. Refuse to overwrite an
   existing target *before* writing the audit row, so a
   collision raises 409 with no audit / persistence side-effect.
5. Append one incident-scoped `audit_logs` row with
   `event_name="evidence.exported"`. The row's `after_json`
   carries pointer fields only — no payload duplication, no
   chain-of-thought, no L1 reference.
6. Flush so the new audit row is query-visible inside the same
   session.
7. Re-collect the snapshot — the second snapshot includes the
   `evidence.exported` audit row, so the bundle's
   `audit_log.json` reflects the export event.
8. Write the bundle directory using the pre-determined
   `bundle_id`.
9. Insert one `EvidenceExport` row with
   `export_status="SUCCEEDED"`.
10. Flush; the surrounding FastAPI dependency
    (`backend_ops.app.db.dependencies.get_db_session`) owns
    commit / rollback. The defensive `IntegrityError` catch
    around this flush stays in place so a true race between
    the step-3 pre-check and this insert is still caught at
    the DB layer and translated to 409 by the route.

Failure-row policy (per the M7.3a field-mapping contract):

- The collector's `EvidenceSnapshotNotExportableError` (status
  guard), `EvidenceSnapshotForbiddenContentError`
  (forbidden-content reject), and the writer's
  `EvidenceBundleAlreadyExistsError` /
  `EvidenceBundleInvalidIdError` /
  `EvidenceBundleInvalidTimestampError` propagate to the route.
- This first endpoint slice does **not** write `FAILED`
  rows. The exact failure-row policy is owned by a future
  M7-window slice; M7.3b only writes `SUCCEEDED` rows.

Per `PRODUCTIZATION_BOUNDARY.md` §2.5 / §2.7 / §2.8 the export
keeps Postgres ≠ bundle, ObservedOutcome ≠ OracleTruth, and
audit append-only invariants intact. No B5 write, no L1
research-core read, no `tools/bundler` import.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend_ops.app.core.exceptions import ConflictError
from backend_ops.app.exporters.evidence_bundle import (
    EvidenceBundleAlreadyExistsError,
    EvidenceBundleInvalidIdError,
    EvidenceBundleInvalidTimestampError,
    EvidenceBundleWriteResult,
    generate_single_incident_evidence_bundle_id,
    write_single_incident_evidence_bundle,
)
from backend_ops.app.models.evidence_exports import (
    EXPORT_STATUS_SUCCEEDED,
    EvidenceExport,
)
from backend_ops.app.services import audit as audit_service
from backend_ops.app.services.evidence_snapshot import (
    EvidenceSnapshotForbiddenContentError,
    EvidenceSnapshotNotExportableError,
    collect_single_incident_evidence_snapshot,
)

EVIDENCE_EXPORTED_AUDIT_NAME = "evidence.exported"
EVIDENCE_EXPORT_OPERATION = "single_incident_export"


def ensure_bundle_id_not_already_exported(
    session: Session, bundle_id: str
) -> None:
    """Pre-write DB guard against `evidence_exports.bundle_id`
    collisions.

    Queries `evidence_exports` for an existing row with the same
    `bundle_id` and raises `ConflictError` if one is found. Run
    this **before** any side-effect (filesystem write, audit
    append, evidence_exports insert) so a recorded-but-unwritten
    or recorded-then-deleted-on-disk bundle id cannot let the
    writer create an orphan directory before the DB UNIQUE
    constraint trips at flush time.

    The defensive `IntegrityError` catch in the orchestration
    sequence remains in place — a true race between the pre-check
    and the final flush would still be caught at the DB layer
    and translated to 409 by the route. The pre-check is the
    common-case fence; the post-flush catch is the race-case
    fence.
    """
    stmt = select(EvidenceExport.id).where(
        EvidenceExport.bundle_id == bundle_id
    )
    existing = session.execute(stmt).scalars().first()
    if existing is not None:
        raise ConflictError(
            "evidence export bundle_id already recorded; refusing to "
            "write a new bundle with a duplicate id"
        )


@dataclass(frozen=True)
class EvidenceExportRouteResult:
    """Bundle returned by `export_single_incident_bundle`.

    Carries the persisted `evidence_exports` row, the matching
    audit row, and the writer's manifest. The route translates
    this into `EvidenceExportRead`.
    """

    evidence_export: EvidenceExport
    audit_log_id: str
    write_result: EvidenceBundleWriteResult


def export_single_incident_bundle(
    session: Session,
    *,
    incident_id: str,
    actor_user_id: str,
    export_root: Path,
    exported_at: datetime,
    evidence_export_id: str,
    audit_log_id: str,
) -> EvidenceExportRouteResult:
    """Run the full collect → audit → write → persist sequence.

    Raises (translated to HTTP by the M7.3b route):

    - `NotFoundError` — unknown incident.
    - `ConflictError` (or one of the typed snapshot/writer
      errors that translate cleanly to 409) — non-exportable
      status, forbidden content, bundle id collision, invalid
      bundle id, invalid `exported_at`, or DB-level UNIQUE
      collision on `evidence_exports.bundle_id`.
    """
    # 1. Initial snapshot — runs the status guard and the
    # forbidden-content scan before any side-effect.
    snapshot = collect_single_incident_evidence_snapshot(
        session, incident_id
    )

    # 2. Pre-determine the bundle id and intended path.
    bundle_id = generate_single_incident_evidence_bundle_id(snapshot)
    bundle_path = export_root / bundle_id

    # 3. DB pre-check: refuse a `bundle_id` already recorded on
    # `evidence_exports`. This must precede the filesystem
    # `bundle_path.exists()` check so a stale-row + missing-dir
    # combination cannot let the writer create an orphan
    # directory before the DB UNIQUE constraint trips at flush
    # time. The defensive post-flush `IntegrityError` catch
    # below stays in place to cover the race window.
    ensure_bundle_id_not_already_exported(session, bundle_id)

    # 4. Refuse to overwrite an existing target before any
    # audit / DB side-effect.
    if bundle_path.exists():
        raise EvidenceBundleAlreadyExistsError(
            f"bundle directory already exists: {bundle_path}"
        )

    # 5. Append the `evidence.exported` audit row. `after_json`
    # carries pointer fields only — no payload duplicate, no
    # chain-of-thought, no L1 reference.
    audit_after = {
        "incident_id": incident_id,
        "bundle_id": bundle_id,
        "export_status": EXPORT_STATUS_SUCCEEDED,
        "bundle_path": str(bundle_path),
        "operation": EVIDENCE_EXPORT_OPERATION,
    }
    audit_row = audit_service.append_audit_log(
        session,
        audit_log_id=audit_log_id,
        actor_type="USER",
        actor_id=actor_user_id,
        event_name=EVIDENCE_EXPORTED_AUDIT_NAME,
        incident_id=incident_id,
        before_json=None,
        after_json=audit_after,
    )

    # 6. Flush so the new audit row is query-visible to the
    # second snapshot. The surrounding dependency owns
    # commit / rollback.
    session.flush()

    # 7. Re-collect the snapshot. The new audit row appears in
    # `audit_logs` ordered by `created_at ASC, id ASC`, so the
    # bundle's `audit_log.json` reflects the export event.
    final_snapshot = collect_single_incident_evidence_snapshot(
        session, incident_id
    )

    # 8. Write the bundle. Pass the pre-determined `bundle_id`
    # so any deterministic-id drift between the two snapshots
    # is caught here rather than producing a different on-disk
    # bundle than the one the audit row pointed at.
    write_result = write_single_incident_evidence_bundle(
        final_snapshot,
        export_root=export_root,
        exported_at=exported_at,
        bundle_id=bundle_id,
    )

    # 9. Persist the success row.
    evidence_export = EvidenceExport(
        id=evidence_export_id,
        incident_id=incident_id,
        bundle_id=write_result.bundle_id,
        export_status=EXPORT_STATUS_SUCCEEDED,
        bundle_path=str(write_result.bundle_path),
        created_at=exported_at,
    )
    session.add(evidence_export)

    # 10. Flush so server defaults populate and the unique
    # constraint on `bundle_id` fires inside this transaction
    # rather than at commit time. Catches the race window
    # between the step-3 pre-check and this insert.
    try:
        session.flush()
    except IntegrityError as exc:  # pragma: no cover - defensive
        raise ConflictError(
            "evidence_exports row could not be persisted because a "
            "uniqueness constraint was violated"
        ) from exc

    return EvidenceExportRouteResult(
        evidence_export=evidence_export,
        audit_log_id=audit_row.id,
        write_result=write_result,
    )


__all__ = (
    "EVIDENCE_EXPORTED_AUDIT_NAME",
    "EVIDENCE_EXPORT_OPERATION",
    "EvidenceExportRouteResult",
    "EvidenceSnapshotForbiddenContentError",
    "EvidenceSnapshotNotExportableError",
    "EvidenceBundleAlreadyExistsError",
    "EvidenceBundleInvalidIdError",
    "EvidenceBundleInvalidTimestampError",
    "ensure_bundle_id_not_already_exported",
    "export_single_incident_bundle",
)
