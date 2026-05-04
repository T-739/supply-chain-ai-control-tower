"""action_attempts + observed_outcomes tables (M5.1a).

Revision ID: 0010_action_outcomes
Revises: 0009_pre_m4_guards
Create Date: 2026-05-04 00:00:00

Per RFC §10.4 minimal field drafts. See
`docs/product/M5_1_ACTION_OUTCOME_FIELD_MAPPING.md` for the
per-column mapping and the rationale for any nullability /
non-negativity choices.

Scope of this revision:
- Create `action_attempts`.
- Create `observed_outcomes`.
- All FKs use `ON DELETE RESTRICT` so operational evidence cannot be
  silently deleted.
- CHECK constraints close the `action_type` and `status` vocabularies
  on `action_attempts`, and lock numeric non-negativity on
  `observed_outcomes.cost_actual` and `observed_outcomes.delay_hours`.
- The `outcome_status` field has no DB CHECK in this slice. The
  closed vocabulary is deferred to M5.5 endpoint validation per the
  M5.1a slice scope.

Out of scope (deferred):
- `POST /ops/incidents/{id}/execute-action` (M5.3).
- `POST /ops/incidents/{id}/record-outcome` (M5.5).
- Any execution simulator, evidence export, or Action Monitor UI.
- DB-level append-only / immutability triggers on action_attempts /
  observed_outcomes — this slice is schema foundation only and no
  existing M5 contract requires those triggers yet.
- Repositories, services, HTTP routes.

The revision id is intentionally short (20 chars) so it fits in
Postgres' default `alembic_version.version_num` VARCHAR(32) column,
per `backend_ops/tests/test_alembic_revisions.py::test_every_revision_id_fits_alembic_version_num`.

Postgres-specific. The Operations API ships against PostgreSQL only
(see ADR-003); JSONB is used for the two payload columns.
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

# revision identifiers, used by Alembic.
revision: str = "0010_action_outcomes"
down_revision: Union[str, None] = "0009_pre_m4_guards"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


_ACTION_ATTEMPT_TYPES = ("EXPEDITE", "TRANSFER", "COMPENSATE", "NO_ACTION")
_ACTION_ATTEMPT_STATUSES = ("PENDING", "EXECUTED", "FAILED", "CANCELLED")


def _in_clause(column: str, values: tuple[str, ...]) -> str:
    quoted = ", ".join(f"'{v}'" for v in values)
    return f"{column} IN ({quoted})"


def upgrade() -> None:
    op.create_table(
        "action_attempts",
        sa.Column("id", sa.String(length=64), primary_key=True),
        sa.Column("incident_id", sa.String(length=64), nullable=False),
        sa.Column("action_type", sa.String(length=32), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("request_payload_json", JSONB(), nullable=False),
        sa.Column("response_payload_json", JSONB(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("CURRENT_TIMESTAMP"),
        ),
        sa.Column(
            "completed_at",
            sa.DateTime(timezone=True),
            nullable=True,
        ),
        sa.ForeignKeyConstraint(
            ["incident_id"],
            ["incidents.id"],
            name="fk_action_attempts_incident_id",
            ondelete="RESTRICT",
        ),
        sa.CheckConstraint(
            _in_clause("action_type", _ACTION_ATTEMPT_TYPES),
            name="ck_action_attempts_action_type",
        ),
        sa.CheckConstraint(
            _in_clause("status", _ACTION_ATTEMPT_STATUSES),
            name="ck_action_attempts_status",
        ),
    )
    op.create_index(
        "ix_action_attempts_incident_id",
        "action_attempts",
        ["incident_id"],
    )
    op.create_index(
        "ix_action_attempts_status",
        "action_attempts",
        ["status"],
    )

    op.create_table(
        "observed_outcomes",
        sa.Column("id", sa.String(length=64), primary_key=True),
        sa.Column("incident_id", sa.String(length=64), nullable=False),
        sa.Column(
            "action_attempt_id", sa.String(length=64), nullable=False
        ),
        sa.Column("cost_actual", sa.Float(), nullable=False),
        sa.Column("sla_preserved", sa.Boolean(), nullable=False),
        sa.Column("delay_hours", sa.Float(), nullable=False),
        sa.Column("customer_impact", sa.String(length=255), nullable=True),
        sa.Column("outcome_status", sa.String(length=64), nullable=False),
        sa.Column(
            "recorded_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("CURRENT_TIMESTAMP"),
        ),
        sa.ForeignKeyConstraint(
            ["incident_id"],
            ["incidents.id"],
            name="fk_observed_outcomes_incident_id",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["action_attempt_id"],
            ["action_attempts.id"],
            name="fk_observed_outcomes_action_attempt_id",
            ondelete="RESTRICT",
        ),
        sa.CheckConstraint(
            "cost_actual >= 0",
            name="ck_observed_outcomes_cost_actual_non_negative",
        ),
        sa.CheckConstraint(
            "delay_hours >= 0",
            name="ck_observed_outcomes_delay_hours_non_negative",
        ),
    )
    op.create_index(
        "ix_observed_outcomes_incident_id",
        "observed_outcomes",
        ["incident_id"],
    )
    op.create_index(
        "ix_observed_outcomes_action_attempt_id",
        "observed_outcomes",
        ["action_attempt_id"],
    )
    op.create_index(
        "ix_observed_outcomes_recorded_at",
        "observed_outcomes",
        ["recorded_at"],
    )


def downgrade() -> None:
    # `observed_outcomes` references `action_attempts` via FK — drop
    # the dependent table first so the parent can be dropped without
    # a cross-table dependency error.
    op.drop_index(
        "ix_observed_outcomes_recorded_at",
        table_name="observed_outcomes",
    )
    op.drop_index(
        "ix_observed_outcomes_action_attempt_id",
        table_name="observed_outcomes",
    )
    op.drop_index(
        "ix_observed_outcomes_incident_id",
        table_name="observed_outcomes",
    )
    op.drop_table("observed_outcomes")

    op.drop_index(
        "ix_action_attempts_status", table_name="action_attempts"
    )
    op.drop_index(
        "ix_action_attempts_incident_id", table_name="action_attempts"
    )
    op.drop_table("action_attempts")
