"""evidence_exports table (M7.3a).

Revision ID: 0013_evidence_exports
Revises: 0012_audit_log_scope_gen
Create Date: 2026-05-05 00:00:00

Per RFC §10.4 minimal field draft. See
`docs/product/M7_3A_EVIDENCE_EXPORTS_FIELD_MAPPING.md` for the
per-column mapping and the rationale for the closed
`export_status` vocabulary and the `bundle_id` UNIQUE.

Scope of this revision:
- Create `evidence_exports`.
- FK uses `ON DELETE RESTRICT` so an export pointer cannot be
  silently invalidated by an upstream incident delete.
- CHECK closes the `export_status` vocabulary at the DB layer
  in parallel with the SQLAlchemy `Literal` enforcement at the
  schema layer.
- UNIQUE on `bundle_id` so a product evidence bundle id is
  exported at most once (the M7.1 contract §11.3 no-overwrite
  invariant has a matching guard at the writer; this is the
  DB-level fence).
- Index on `incident_id` plus a composite
  `(incident_id, created_at)` index so future per-incident
  history reads do not need an extra sort.

Out of scope (deferred):
- `POST /ops/incidents/{id}/export-bundle` (M7.3b).
- Any service composition with the M7.2a snapshot collector or
  the M7.2b bundle writer.
- Any audit-log row append.
- DB-level append-only / immutability trigger on
  `evidence_exports` — that hardening belongs to a later M7.9
  hardening slice if and when it is required.
- Repositories, services, HTTP routes, frontend wiring,
  B5 model change.

The revision id is 21 chars, well under the Postgres
`alembic_version.version_num` VARCHAR(32) limit enforced by
`backend_ops/tests/test_alembic_revisions.py::test_every_revision_id_fits_alembic_version_num`.

Postgres-specific. The Operations API ships against PostgreSQL
only (see ADR-003).
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0013_evidence_exports"
down_revision: Union[str, None] = "0012_audit_log_scope_gen"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


_EVIDENCE_EXPORT_STATUSES = ("SUCCEEDED", "FAILED")


def _in_clause(column: str, values: tuple[str, ...]) -> str:
    quoted = ", ".join(f"'{v}'" for v in values)
    return f"{column} IN ({quoted})"


def upgrade() -> None:
    op.create_table(
        "evidence_exports",
        sa.Column("id", sa.String(length=64), primary_key=True),
        sa.Column(
            "incident_id", sa.String(length=64), nullable=False
        ),
        sa.Column(
            "bundle_id", sa.String(length=255), nullable=False
        ),
        sa.Column(
            "export_status", sa.String(length=32), nullable=False
        ),
        sa.Column(
            "bundle_path", sa.String(length=1024), nullable=False
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("CURRENT_TIMESTAMP"),
        ),
        sa.ForeignKeyConstraint(
            ["incident_id"],
            ["incidents.id"],
            name="fk_evidence_exports_incident_id",
            ondelete="RESTRICT",
        ),
        sa.UniqueConstraint(
            "bundle_id", name="uq_evidence_exports_bundle_id"
        ),
        sa.CheckConstraint(
            _in_clause("export_status", _EVIDENCE_EXPORT_STATUSES),
            name="ck_evidence_exports_export_status",
        ),
    )
    op.create_index(
        "ix_evidence_exports_incident_id",
        "evidence_exports",
        ["incident_id"],
    )
    op.create_index(
        "ix_evidence_exports_incident_created_at",
        "evidence_exports",
        ["incident_id", "created_at"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_evidence_exports_incident_created_at",
        table_name="evidence_exports",
    )
    op.drop_index(
        "ix_evidence_exports_incident_id",
        table_name="evidence_exports",
    )
    op.drop_table("evidence_exports")
