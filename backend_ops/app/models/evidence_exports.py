"""M7.3a `evidence_exports` table — persistence-only.

Field set follows RFC §10.4 minimal drafts. See
`docs/product/M7_3A_EVIDENCE_EXPORTS_FIELD_MAPPING.md` for the
per-column mapping and the rationale for any nullability /
vocabulary choices.

Persistence-only. M7.3a deliberately does NOT add:

- repositories, services, or HTTP routes
  (M7.3b owns the export endpoint, when that slice lands);
- any composition with the M7.2a snapshot collector or the M7.2b
  bundle writer;
- any audit-log append (the M7.3b route writes the audit row);
- any DB-level append-only / immutability trigger — that
  hardening belongs to a later M7.9 hardening slice if and when
  it is required;
- any frontend wiring or B5 model change.

Per `PRODUCTIZATION_BOUNDARY.md` §2.1 / §2.5 / §2.7 and the
M7.1 contract:

- This table records *that* an export happened. It is **not**
  an audit log; the audit row is written separately by the
  future M7.3b route on top of the existing append-only
  `audit_logs` table.
- This table does **not** make `ObservedOutcome` into an
  `OracleTruth`. Production outcomes never auto-become oracle
  truth.
- This table does **not** replace the bundle. The bundle stays
  the read-only evidence package for B5; this row is the
  Operations DB pointer at it.
- This table does **not** replace Postgres. Postgres remains
  the live operations system of record; the bundle is a
  derived, immutable evidence package.
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend_ops.app.db.base import Base

# Closed `export_status` vocabulary for M7.3a.
#
# - `SUCCEEDED` is used after the M7.2b writer returns an
#   `EvidenceBundleWriteResult`. The row's `bundle_id` and
#   `bundle_path` come straight from the writer's result.
# - `FAILED` is available only for handled failures where the
#   future M7.3b route has already determined a safe
#   `bundle_id` and an intended `bundle_path` to record. The
#   row is the durable evidence that *this* incident's export
#   attempt against *that* target ended in a recorded failure.
# - Failures that occur before a safe target bundle path
#   exists (e.g. forbidden-content rejection, invalid
#   timestamp, invalid caller-supplied bundle id, or any other
#   pre-target failure) may propagate to the caller without
#   inserting an `evidence_exports` row. The
#   `bundle_path` column is NOT NULL by design — M7.3a
#   refuses to admit empty / fake paths into the persistence
#   layer.
# - `PENDING` is intentionally absent — the M7.3b route is
#   synchronous and writes the row only after the writer
#   returns, so there is no in-flight state to record.
#
# M7.3a defines the persistence vocabulary only. The exact
# failure-row policy — which handled failure paths produce a
# `FAILED` row vs. propagate without a row — is owned by the
# M7.3b slice and must be locked in that slice's contract /
# tests.
EXPORT_STATUS_SUCCEEDED = "SUCCEEDED"
EXPORT_STATUS_FAILED = "FAILED"
EVIDENCE_EXPORT_STATUSES = (
    EXPORT_STATUS_SUCCEEDED,
    EXPORT_STATUS_FAILED,
)


def _in_clause(column: str, values: tuple[str, ...]) -> str:
    quoted = ", ".join(f"'{v}'" for v in values)
    return f"{column} IN ({quoted})"


class EvidenceExport(Base):
    """One row per attempted product evidence export.

    Field set is RFC §10.4 minimal: id, incident_id, bundle_id,
    export_status, bundle_path, created_at. The `bundle_id`
    UNIQUE constraint enforces the M7.1 contract §11.2 rule that
    an `ops_export_*` bundle id is exported once.
    """

    __tablename__ = "evidence_exports"
    __table_args__ = (
        # `bundle_id` is unique: a product evidence bundle id is
        # written once per the M7.1 contract §11.3 no-overwrite
        # invariant. Postgres backs the unique constraint with a
        # B-tree index, so a separate Index() on `bundle_id` is
        # not added (matches the M3.2 `policy_decisions`
        # convention for `recommendation_id`).
        UniqueConstraint(
            "bundle_id", name="uq_evidence_exports_bundle_id"
        ),
        CheckConstraint(
            _in_clause("export_status", EVIDENCE_EXPORT_STATUSES),
            name="ck_evidence_exports_export_status",
        ),
        Index("ix_evidence_exports_incident_id", "incident_id"),
        Index(
            "ix_evidence_exports_incident_created_at",
            "incident_id",
            "created_at",
        ),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    incident_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey(
            "incidents.id",
            ondelete="RESTRICT",
            name="fk_evidence_exports_incident_id",
        ),
        nullable=False,
    )
    bundle_id: Mapped[str] = mapped_column(String(255), nullable=False)
    export_status: Mapped[str] = mapped_column(String(32), nullable=False)
    bundle_path: Mapped[str] = mapped_column(String(1024), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.current_timestamp(),
    )

    # Minimal child→parent relationship so future M7.3b service
    # code can navigate from an export row back to its incident
    # without an extra query. The reverse
    # (`Incident.evidence_exports`) is intentionally omitted in
    # this slice; the M7.3b service can add it if needed.
    incident: Mapped["Incident"] = relationship(  # noqa: F821
        "Incident",
    )
