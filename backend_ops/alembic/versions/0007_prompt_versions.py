"""prompt_versions table + nullable recommendations.prompt_version_id (M3.9a).

Revision ID: 0007_prompt_versions
Revises: 0006_recommendation_guards
Create Date: 2026-05-03 00:00:00

Per RFC §13.3 ("Prompt Versioning") and the M3.1a contract §3 / §10
prompt-version metadata is registered as product code: each prompt
gets `prompt_id`, `prompt_version`, `target_agent`, `change_note`,
`regression_status`, and `created_at`. M3.9a adds the persistence
layer only — no LLM provider call, no prompt execution, no
recommendation-service binding (M3.9b owns binding;
M3.10 owns the LLM call log table). See
`docs/product/M3_9_PROMPT_VERSION_FIELD_MAPPING.md` for the
per-column mapping and beyond-§10.4 justification.

Scope of this revision:
- Create `prompt_versions` with the unique
  `(prompt_id, prompt_version, target_agent)` constraint and the
  closed `regression_status` CHECK.
- Add nullable `recommendations.prompt_version_id` column with FK
  → `prompt_versions.id` `ON DELETE RESTRICT`.

Out of scope (deferred):
- `llm_call_logs` (M3.10).
- Service / API binding to prompt versions (M3.9b).
- Prompt text / template / API key storage (M3.9a deliberately
  stores metadata only; provider secrets are a deployment concern).
- `action_attempts` / `observed_outcomes` (M5).

The revision id is intentionally short (20 chars). Alembic stores
it in `alembic_version.version_num` which is `VARCHAR(32)` on
PostgreSQL; locked by
`backend_ops/tests/test_alembic_revisions.py::test_every_revision_id_fits_alembic_version_num`.

The M3.8 append-only triggers on `recommendations` and
`policy_decisions` are unaffected. Adding a nullable column is
schema DDL (`ALTER TABLE ... ADD COLUMN`), not a row-level UPDATE,
so the `BEFORE UPDATE OR DELETE` row triggers do not fire. The
M2.10 `audit_logs` trigger is also untouched.
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0007_prompt_versions"
down_revision: Union[str, None] = "0006_recommendation_guards"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


_REGRESSION_STATUSES = ("PASSING", "FAILING", "UNKNOWN")


def _in_clause(column: str, values: tuple[str, ...]) -> str:
    quoted = ", ".join(f"'{v}'" for v in values)
    return f"{column} IN ({quoted})"


def upgrade() -> None:
    op.create_table(
        "prompt_versions",
        sa.Column("id", sa.String(length=64), primary_key=True),
        sa.Column("prompt_id", sa.String(length=128), nullable=False),
        sa.Column(
            "prompt_version", sa.String(length=64), nullable=False
        ),
        sa.Column(
            "target_agent", sa.String(length=128), nullable=False
        ),
        sa.Column("change_note", sa.String(length=512), nullable=False),
        sa.Column(
            "regression_status", sa.String(length=32), nullable=False
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("CURRENT_TIMESTAMP"),
        ),
        sa.UniqueConstraint(
            "prompt_id",
            "prompt_version",
            "target_agent",
            name="uq_prompt_versions_prompt_version_target",
        ),
        sa.CheckConstraint(
            _in_clause("regression_status", _REGRESSION_STATUSES),
            name="ck_prompt_versions_regression_status",
        ),
    )
    op.create_index(
        "ix_prompt_versions_prompt_id",
        "prompt_versions",
        ["prompt_id"],
    )
    op.create_index(
        "ix_prompt_versions_target_agent",
        "prompt_versions",
        ["target_agent"],
    )
    op.create_index(
        "ix_prompt_versions_regression_status",
        "prompt_versions",
        ["regression_status"],
    )
    op.create_index(
        "ix_prompt_versions_created_at",
        "prompt_versions",
        ["created_at"],
    )

    # Nullable FK from recommendations to prompt_versions. Existing
    # M3.6 recommendation rows remain valid (column defaults to NULL).
    op.add_column(
        "recommendations",
        sa.Column(
            "prompt_version_id",
            sa.String(length=64),
            nullable=True,
        ),
    )
    op.create_foreign_key(
        "fk_recommendations_prompt_version_id",
        "recommendations",
        "prompt_versions",
        ["prompt_version_id"],
        ["id"],
        ondelete="RESTRICT",
    )
    op.create_index(
        "ix_recommendations_prompt_version_id",
        "recommendations",
        ["prompt_version_id"],
    )


def downgrade() -> None:
    # Drop the recommendations side first so the FK does not block
    # dropping the prompt_versions table.
    op.drop_index(
        "ix_recommendations_prompt_version_id",
        table_name="recommendations",
    )
    op.drop_constraint(
        "fk_recommendations_prompt_version_id",
        "recommendations",
        type_="foreignkey",
    )
    op.drop_column("recommendations", "prompt_version_id")

    op.drop_index(
        "ix_prompt_versions_created_at", table_name="prompt_versions"
    )
    op.drop_index(
        "ix_prompt_versions_regression_status",
        table_name="prompt_versions",
    )
    op.drop_index(
        "ix_prompt_versions_target_agent",
        table_name="prompt_versions",
    )
    op.drop_index(
        "ix_prompt_versions_prompt_id", table_name="prompt_versions"
    )
    op.drop_table("prompt_versions")
