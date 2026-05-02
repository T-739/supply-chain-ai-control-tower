"""initial operations tables: incidents, events, audit_logs, human_decisions.

Revision ID: 0003_initial_ops_tables
Revises: 0002_identity_tables
Create Date: 2026-05-01 00:00:00

Field set follows RFC §10.4 minimal drafts. See
`docs/product/M1_5_M1_6_FIELD_MAPPING.md` for the per-column mapping
and rationale for any fields beyond §10.4.

DB-level append-only enforcement on `audit_logs` is intentionally NOT
in this revision. M2.10 introduces the trigger.
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

# revision identifiers, used by Alembic.
revision: str = "0003_initial_ops_tables"
down_revision: Union[str, None] = "0002_identity_tables"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


_INCIDENT_STATUSES = (
    "OPEN",
    "WAITING_HUMAN",
    "ACTION_SUBMITTED",
    "RESOLVED",
    "CLOSED",
)
_EVENT_SOURCE_TYPES = ("CSV", "WEBHOOK", "MANUAL", "MOCK_CONNECTOR")
_AUDIT_ACTOR_TYPES = ("SYSTEM", "USER", "CONNECTOR")
_HUMAN_DECISION_TYPES = ("APPROVE", "REJECT", "OVERRIDE", "REQUEST_MORE_INFO")
_SELECTED_ACTION_TYPES = ("EXPEDITE", "TRANSFER", "COMPENSATE", "NO_ACTION")


def _in_clause(column: str, values: tuple[str, ...]) -> str:
    quoted = ", ".join(f"'{v}'" for v in values)
    return f"{column} IN ({quoted})"


def upgrade() -> None:
    op.create_table(
        "incidents",
        sa.Column("id", sa.String(length=64), primary_key=True),
        sa.Column("organization_id", sa.String(length=64), nullable=False),
        sa.Column("network_id", sa.String(length=64), nullable=True),
        sa.Column("title", sa.String(length=255), nullable=False),
        sa.Column("incident_type", sa.String(length=64), nullable=False),
        sa.Column("severity", sa.String(length=32), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("CURRENT_TIMESTAMP"),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("CURRENT_TIMESTAMP"),
        ),
        sa.Column("sla_deadline_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name="fk_incidents_organization_id",
            ondelete="RESTRICT",
        ),
        sa.CheckConstraint(
            _in_clause("status", _INCIDENT_STATUSES),
            name="ck_incidents_status",
        ),
    )
    op.create_index("ix_incidents_status", "incidents", ["status"])
    op.create_index(
        "ix_incidents_organization_id", "incidents", ["organization_id"]
    )
    op.create_index(
        "ix_incidents_incident_type", "incidents", ["incident_type"]
    )

    op.create_table(
        "events",
        sa.Column("id", sa.String(length=64), primary_key=True),
        sa.Column("incident_id", sa.String(length=64), nullable=False),
        sa.Column("event_type", sa.String(length=64), nullable=False),
        sa.Column("source_type", sa.String(length=32), nullable=False),
        sa.Column("payload_json", JSONB(), nullable=True),
        sa.Column(
            "received_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("CURRENT_TIMESTAMP"),
        ),
        sa.ForeignKeyConstraint(
            ["incident_id"],
            ["incidents.id"],
            name="fk_events_incident_id",
            ondelete="RESTRICT",
        ),
        sa.CheckConstraint(
            _in_clause("source_type", _EVENT_SOURCE_TYPES),
            name="ck_events_source_type",
        ),
    )
    op.create_index("ix_events_incident_id", "events", ["incident_id"])
    op.create_index("ix_events_event_type", "events", ["event_type"])

    op.create_table(
        "audit_logs",
        sa.Column("id", sa.String(length=64), primary_key=True),
        sa.Column("incident_id", sa.String(length=64), nullable=False),
        sa.Column("actor_type", sa.String(length=32), nullable=False),
        sa.Column("actor_id", sa.String(length=128), nullable=True),
        sa.Column("event_name", sa.String(length=128), nullable=False),
        sa.Column("before_json", JSONB(), nullable=True),
        sa.Column("after_json", JSONB(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("CURRENT_TIMESTAMP"),
        ),
        sa.ForeignKeyConstraint(
            ["incident_id"],
            ["incidents.id"],
            name="fk_audit_logs_incident_id",
            ondelete="RESTRICT",
        ),
        sa.CheckConstraint(
            _in_clause("actor_type", _AUDIT_ACTOR_TYPES),
            name="ck_audit_logs_actor_type",
        ),
    )
    op.create_index(
        "ix_audit_logs_incident_id", "audit_logs", ["incident_id"]
    )
    op.create_index("ix_audit_logs_created_at", "audit_logs", ["created_at"])

    op.create_table(
        "human_decisions",
        sa.Column("id", sa.String(length=64), primary_key=True),
        sa.Column("incident_id", sa.String(length=64), nullable=False),
        sa.Column("user_id", sa.String(length=64), nullable=False),
        sa.Column("role", sa.String(length=64), nullable=False),
        sa.Column("decision_type", sa.String(length=32), nullable=False),
        sa.Column("selected_action_type", sa.String(length=32), nullable=True),
        sa.Column("rationale", sa.Text(), nullable=True),
        sa.Column(
            "signed_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("CURRENT_TIMESTAMP"),
        ),
        sa.ForeignKeyConstraint(
            ["incident_id"],
            ["incidents.id"],
            name="fk_human_decisions_incident_id",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name="fk_human_decisions_user_id",
            ondelete="RESTRICT",
        ),
        sa.CheckConstraint(
            _in_clause("decision_type", _HUMAN_DECISION_TYPES),
            name="ck_human_decisions_decision_type",
        ),
        sa.CheckConstraint(
            "selected_action_type IS NULL OR "
            + _in_clause("selected_action_type", _SELECTED_ACTION_TYPES),
            name="ck_human_decisions_selected_action_type",
        ),
    )
    op.create_index(
        "ix_human_decisions_incident_id", "human_decisions", ["incident_id"]
    )
    op.create_index(
        "ix_human_decisions_user_id", "human_decisions", ["user_id"]
    )


def downgrade() -> None:
    op.drop_index("ix_human_decisions_user_id", table_name="human_decisions")
    op.drop_index(
        "ix_human_decisions_incident_id", table_name="human_decisions"
    )
    op.drop_table("human_decisions")

    op.drop_index("ix_audit_logs_created_at", table_name="audit_logs")
    op.drop_index("ix_audit_logs_incident_id", table_name="audit_logs")
    op.drop_table("audit_logs")

    op.drop_index("ix_events_event_type", table_name="events")
    op.drop_index("ix_events_incident_id", table_name="events")
    op.drop_table("events")

    op.drop_index("ix_incidents_incident_type", table_name="incidents")
    op.drop_index("ix_incidents_organization_id", table_name="incidents")
    op.drop_index("ix_incidents_status", table_name="incidents")
    op.drop_table("incidents")
