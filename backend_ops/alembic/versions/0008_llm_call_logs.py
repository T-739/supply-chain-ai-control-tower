"""llm_call_logs table + nullable recommendations.llm_call_log_id (M3.10a).

Revision ID: 0008_llm_call_logs
Revises: 0007_prompt_versions
Create Date: 2026-05-03 00:00:00

Per RFC §13.2 ("LLM Call Logging") + the M3.1a contract §3 / §10
each LLM call records `model`, `prompt_version`, `token_estimate`,
`latency_ms`. M3.10a adds the persistence layer only — no LLM
provider call, no service binding, no recommendation runtime
behavior change. The rules-first runtime (ADR-006) does not invoke
an LLM, so this table stays empty in v0.1 demo flows. See
`docs/product/M3_10_LLM_CALL_LOG_FIELD_MAPPING.md` for the per-column
mapping and the deferral rationale for prompt text / provider
secrets.

Scope of this revision:
- Create `llm_call_logs` with FK → `prompt_versions.id` (RESTRICT),
  closed `call_status` CHECK (`RECORDED`/`FAILED`/`SKIPPED`), and
  the documented indexes.
- Add nullable `recommendations.llm_call_log_id` column with FK →
  `llm_call_logs.id` (RESTRICT).

Out of scope (deferred):
- Any LLM provider SDK import or call.
- Recommendation service / endpoint changes (M3.10b+, only on
  explicit request).
- Prompt text / rendered prompt / LLM response storage.
- API keys / credentials / provider config tables.
- `action_attempts` / `observed_outcomes` (M5).

The revision id is intentionally short (17 chars). Alembic stores
it in `alembic_version.version_num` which is `VARCHAR(32)` on
PostgreSQL; locked by
`backend_ops/tests/test_alembic_revisions.py::test_every_revision_id_fits_alembic_version_num`.

The M2.10 / M3.8 append-only triggers (`audit_logs`,
`recommendations`, `policy_decisions`) are unaffected. Adding a
nullable column is schema DDL (`ALTER TABLE ... ADD COLUMN`), not a
row-level UPDATE, so the `BEFORE UPDATE OR DELETE` row triggers do
not fire on this migration.
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0008_llm_call_logs"
down_revision: Union[str, None] = "0007_prompt_versions"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


_CALL_STATUSES = ("RECORDED", "FAILED", "SKIPPED")


def _in_clause(column: str, values: tuple[str, ...]) -> str:
    quoted = ", ".join(f"'{v}'" for v in values)
    return f"{column} IN ({quoted})"


def upgrade() -> None:
    op.create_table(
        "llm_call_logs",
        sa.Column("id", sa.String(length=64), primary_key=True),
        sa.Column(
            "prompt_version_id",
            sa.String(length=64),
            nullable=False,
        ),
        sa.Column("model", sa.String(length=128), nullable=False),
        sa.Column("token_estimate", sa.Integer(), nullable=True),
        sa.Column("latency_ms", sa.Integer(), nullable=True),
        sa.Column(
            "call_status",
            sa.String(length=32),
            nullable=False,
            server_default=sa.text("'RECORDED'"),
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("CURRENT_TIMESTAMP"),
        ),
        sa.ForeignKeyConstraint(
            ["prompt_version_id"],
            ["prompt_versions.id"],
            name="fk_llm_call_logs_prompt_version_id",
            ondelete="RESTRICT",
        ),
        sa.CheckConstraint(
            _in_clause("call_status", _CALL_STATUSES),
            name="ck_llm_call_logs_call_status",
        ),
    )
    op.create_index(
        "ix_llm_call_logs_prompt_version_id",
        "llm_call_logs",
        ["prompt_version_id"],
    )
    op.create_index(
        "ix_llm_call_logs_model",
        "llm_call_logs",
        ["model"],
    )
    op.create_index(
        "ix_llm_call_logs_call_status",
        "llm_call_logs",
        ["call_status"],
    )
    op.create_index(
        "ix_llm_call_logs_created_at",
        "llm_call_logs",
        ["created_at"],
    )

    # Nullable FK from recommendations to llm_call_logs. Existing
    # recommendation rows remain valid (column defaults to NULL); the
    # M3.6/M3.9b service is unchanged so every fresh recommendation
    # continues to insert this column as NULL.
    op.add_column(
        "recommendations",
        sa.Column(
            "llm_call_log_id",
            sa.String(length=64),
            nullable=True,
        ),
    )
    op.create_foreign_key(
        "fk_recommendations_llm_call_log_id",
        "recommendations",
        "llm_call_logs",
        ["llm_call_log_id"],
        ["id"],
        ondelete="RESTRICT",
    )
    op.create_index(
        "ix_recommendations_llm_call_log_id",
        "recommendations",
        ["llm_call_log_id"],
    )


def downgrade() -> None:
    # Drop the recommendations side first so the FK does not block
    # dropping the llm_call_logs table.
    op.drop_index(
        "ix_recommendations_llm_call_log_id",
        table_name="recommendations",
    )
    op.drop_constraint(
        "fk_recommendations_llm_call_log_id",
        "recommendations",
        type_="foreignkey",
    )
    op.drop_column("recommendations", "llm_call_log_id")

    op.drop_index(
        "ix_llm_call_logs_created_at", table_name="llm_call_logs"
    )
    op.drop_index(
        "ix_llm_call_logs_call_status", table_name="llm_call_logs"
    )
    op.drop_index(
        "ix_llm_call_logs_model", table_name="llm_call_logs"
    )
    op.drop_index(
        "ix_llm_call_logs_prompt_version_id",
        table_name="llm_call_logs",
    )
    op.drop_table("llm_call_logs")
