"""audit_logs scope generalization (M6.2.0).

Revision ID: 0012_audit_log_scope_generalization
Revises: 0011_network_tables
Create Date: 2026-05-04 00:00:00

Per `docs/product/M6_2_0_AUDIT_LOG_SCOPE_GENERALIZATION_CONTRACT.md`,
this revision relaxes the historical "audit is incident-scoped"
assumption so future non-incident product writes — starting with
`SUPPLY_NETWORK` (M6.2 Network CRUD API Foundation) — can be
audited in the same `audit_logs` table without breaking the
existing incident audit timeline or the M2.10 / M3.8 / pre-M4
append-only triggers.

Scope of this revision:
- `audit_logs.incident_id` becomes nullable; the FK to
  `incidents.id` ON DELETE RESTRICT remains.
- New `audit_logs.entity_type VARCHAR(64) NOT NULL DEFAULT 'INCIDENT'`.
  The server default makes the ADD COLUMN a metadata-only operation
  on Postgres 11+, so no per-row UPDATE fires and the M2.10
  append-only trigger is not triggered.
- New `audit_logs.entity_id VARCHAR(64) NULL`.
- Two new named CHECK constraints:
  - `ck_audit_logs_entity_type` — closed vocabulary
    `('INCIDENT', 'SUPPLY_NETWORK')`.
  - `ck_audit_logs_scope_consistency` —
    `(entity_type='INCIDENT' AND incident_id IS NOT NULL)` OR
    `(entity_type<>'INCIDENT' AND incident_id IS NULL AND
    entity_id IS NOT NULL)`. Legacy incident rows pass via the
    first branch; new incident rows pass too; future
    `SUPPLY_NETWORK` rows pass via the second branch.
- New composite index `ix_audit_logs_entity` on
  `(entity_type, entity_id)` to support future entity-scoped reads
  without changing existing incident-scoped queries.

Out of scope (deferred):
- No new audit row is written by this revision. The actual
  `network.created` write lands in M6.2.
- No data backfill on existing incident audit rows. They keep
  `entity_id IS NULL`; the new CHECK accepts that.
- No append-only trigger drop or recreate. The M2.10 trigger
  fires only on row UPDATE / DELETE; ALTER TABLE / ADD COLUMN /
  ADD CONSTRAINT statements do not trigger it.
- No new entity-type beyond `INCIDENT` and `SUPPLY_NETWORK`.

The revision id is intentionally short — Alembic stores it in
`alembic_version.version_num` (`VARCHAR(32)` on Postgres) and
`backend_ops/tests/test_alembic_revisions.py::test_every_revision_id_fits_alembic_version_num`
enforces that limit. The descriptive intent of this slice is
"audit_log_scope_generalization" but that string is 35 chars,
so the on-disk file keeps the descriptive name while the
revision id used inside the file is the shortened
`0012_audit_log_scope_gen` (25 chars).

Postgres-specific. The Operations API ships against PostgreSQL
only (see ADR-003).
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
# 32-char limit on Postgres `alembic_version.version_num`; this id is
# 25 chars and fits comfortably.
revision: str = "0012_audit_log_scope_gen"
down_revision: Union[str, None] = "0011_network_tables"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


_AUDIT_ENTITY_TYPES = ("INCIDENT", "SUPPLY_NETWORK")


def _in_clause(column: str, values: tuple[str, ...]) -> str:
    quoted = ", ".join(f"'{v}'" for v in values)
    return f"{column} IN ({quoted})"


def upgrade() -> None:
    # Relax the legacy NOT NULL on incident_id. Pure metadata change;
    # no row UPDATE fires, so the M2.10 append-only trigger does not
    # see this statement.
    op.alter_column(
        "audit_logs",
        "incident_id",
        existing_type=sa.String(length=64),
        nullable=True,
    )

    # ADD COLUMN with a server default in Postgres 11+ stores the
    # default in pg_catalog without rewriting existing rows; the
    # append-only trigger does not fire.
    op.add_column(
        "audit_logs",
        sa.Column(
            "entity_type",
            sa.String(length=64),
            nullable=False,
            server_default=sa.text("'INCIDENT'"),
        ),
    )
    op.add_column(
        "audit_logs",
        sa.Column("entity_id", sa.String(length=64), nullable=True),
    )

    # Closed entity-type vocabulary.
    op.create_check_constraint(
        "ck_audit_logs_entity_type",
        "audit_logs",
        _in_clause("entity_type", _AUDIT_ENTITY_TYPES),
    )

    # Scope-consistency CHECK. Existing incident rows automatically
    # satisfy the first OR-branch (entity_type defaults to
    # 'INCIDENT' and incident_id is the legacy non-null value).
    op.create_check_constraint(
        "ck_audit_logs_scope_consistency",
        "audit_logs",
        "(entity_type = 'INCIDENT' AND incident_id IS NOT NULL) "
        "OR (entity_type <> 'INCIDENT' "
        "AND incident_id IS NULL AND entity_id IS NOT NULL)",
    )

    op.create_index(
        "ix_audit_logs_entity",
        "audit_logs",
        ["entity_type", "entity_id"],
    )


def downgrade() -> None:
    # Reverse order: drop the new index, drop the new CHECKs, drop
    # the new columns, then attempt to restore NOT NULL on
    # incident_id.
    op.drop_index("ix_audit_logs_entity", table_name="audit_logs")
    op.drop_constraint(
        "ck_audit_logs_scope_consistency",
        "audit_logs",
        type_="check",
    )
    op.drop_constraint(
        "ck_audit_logs_entity_type",
        "audit_logs",
        type_="check",
    )
    op.drop_column("audit_logs", "entity_id")
    op.drop_column("audit_logs", "entity_type")

    # Restoring NOT NULL on incident_id only succeeds when no
    # non-incident audit rows remain (i.e. no row has
    # `incident_id IS NULL`). If a downstream slice has written
    # SUPPLY_NETWORK rows, the operator must remove or remap those
    # rows before downgrading. The migration does not silently
    # delete rows.
    op.alter_column(
        "audit_logs",
        "incident_id",
        existing_type=sa.String(length=64),
        nullable=False,
    )
