"""recommendations + policy_decisions tables (M3.2).

Revision ID: 0005_recommendations
Revises: 0004_audit_logs_append_only
Create Date: 2026-05-03 00:00:00

Per RFC §10.4 minimal field drafts and the M3.1a / M3.1b contracts
(`docs/product/M3_TRUTH_RECOMMENDATION_CONTRACT.md`,
`docs/product/M3_1B_SCHEMA_MAPPING.md`,
`docs/product/M3_2_FIELD_MAPPING.md`).

Scope of this revision:
- Create `recommendations`.
- Create `policy_decisions` with one beyond-RFC column
  (`recommendation_id`) carrying a UNIQUE constraint that enforces
  one policy decision per recommendation row.
- All FKs use ON DELETE RESTRICT so operational evidence cannot be
  silently deleted.
- CHECK constraints close the `route` and `risk_level` vocabularies;
  the `reason_code` vocabulary is owned by M3.5 and is intentionally
  not constrained here.

Out of scope (deferred):
- `prompt_versions` (M3.9) and `llm_call_logs` (M3.10).
- `action_attempts` and `observed_outcomes` (M5).
- DB-level immutability trigger for `recommendations` /
  `policy_decisions` (later M3 invariant / hardening slice).
- Repositories, services, HTTP routes (M3.3 / M3.5 / M3.6).

The revision id is intentionally short (20 chars) so it fits in
Postgres' default `alembic_version.version_num` VARCHAR(32) column,
per `backend_ops/tests/test_alembic_revisions.py::test_every_revision_id_fits_alembic_version_num`.

Postgres-specific. The Operations API ships against PostgreSQL only
(see ADR-003); JSONB is used for the four JSON payload columns.
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

# revision identifiers, used by Alembic.
revision: str = "0005_recommendations"
down_revision: Union[str, None] = "0004_audit_logs_append_only"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


_POLICY_ROUTES = ("AUTO_EXECUTE", "HUMAN_REQUIRED")
_RISK_LEVELS = ("LOW", "MEDIUM", "HIGH")


def _in_clause(column: str, values: tuple[str, ...]) -> str:
    quoted = ", ".join(f"'{v}'" for v in values)
    return f"{column} IN ({quoted})"


def upgrade() -> None:
    op.create_table(
        "recommendations",
        sa.Column("id", sa.String(length=64), primary_key=True),
        sa.Column("incident_id", sa.String(length=64), nullable=False),
        sa.Column("governance_truth_json", JSONB(), nullable=False),
        sa.Column("operations_output_json", JSONB(), nullable=False),
        sa.Column("cost_output_json", JSONB(), nullable=False),
        sa.Column("retrieval_evidence_json", JSONB(), nullable=False),
        sa.Column("model_version", sa.String(length=128), nullable=False),
        sa.Column("policy_version", sa.String(length=128), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("CURRENT_TIMESTAMP"),
        ),
        sa.ForeignKeyConstraint(
            ["incident_id"],
            ["incidents.id"],
            name="fk_recommendations_incident_id",
            ondelete="RESTRICT",
        ),
    )
    op.create_index(
        "ix_recommendations_incident_id",
        "recommendations",
        ["incident_id"],
    )
    op.create_index(
        "ix_recommendations_created_at",
        "recommendations",
        ["created_at"],
    )

    op.create_table(
        "policy_decisions",
        sa.Column("id", sa.String(length=64), primary_key=True),
        sa.Column("incident_id", sa.String(length=64), nullable=False),
        sa.Column("recommendation_id", sa.String(length=64), nullable=False),
        sa.Column("route", sa.String(length=32), nullable=False),
        sa.Column("risk_level", sa.String(length=32), nullable=False),
        sa.Column("reason_code", sa.String(length=64), nullable=False),
        sa.Column("policy_version", sa.String(length=128), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("CURRENT_TIMESTAMP"),
        ),
        sa.ForeignKeyConstraint(
            ["incident_id"],
            ["incidents.id"],
            name="fk_policy_decisions_incident_id",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["recommendation_id"],
            ["recommendations.id"],
            name="fk_policy_decisions_recommendation_id",
            ondelete="RESTRICT",
        ),
        sa.UniqueConstraint(
            "recommendation_id",
            name="uq_policy_decisions_recommendation_id",
        ),
        sa.CheckConstraint(
            _in_clause("route", _POLICY_ROUTES),
            name="ck_policy_decisions_route",
        ),
        sa.CheckConstraint(
            _in_clause("risk_level", _RISK_LEVELS),
            name="ck_policy_decisions_risk_level",
        ),
    )
    op.create_index(
        "ix_policy_decisions_incident_id",
        "policy_decisions",
        ["incident_id"],
    )
    op.create_index(
        "ix_policy_decisions_route",
        "policy_decisions",
        ["route"],
    )


def downgrade() -> None:
    # `policy_decisions` references `recommendations` via FK — drop it
    # first so the recommendations table can be dropped without a
    # cross-table dependency error.
    op.drop_index(
        "ix_policy_decisions_route", table_name="policy_decisions"
    )
    op.drop_index(
        "ix_policy_decisions_incident_id", table_name="policy_decisions"
    )
    op.drop_table("policy_decisions")

    op.drop_index(
        "ix_recommendations_created_at", table_name="recommendations"
    )
    op.drop_index(
        "ix_recommendations_incident_id", table_name="recommendations"
    )
    op.drop_table("recommendations")
