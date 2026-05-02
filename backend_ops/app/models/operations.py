"""Initial operations tables: incidents, events, audit_logs, human_decisions.

Field set follows RFC §10.4 minimal drafts. See
`docs/product/M1_5_M1_6_FIELD_MAPPING.md` for the per-column mapping
and rationale for any fields not listed in §10.4.

Service-layer rules (immutability, append-only enforcement, rationale
required for REJECT / OVERRIDE) are NOT enforced at the DB level in
this slice. M2.10 introduces the audit-log append-only trigger.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    String,
    Text,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend_ops.app.db.base import Base

INCIDENT_STATUSES = (
    "OPEN",
    "WAITING_HUMAN",
    "ACTION_SUBMITTED",
    "RESOLVED",
    "CLOSED",
)
EVENT_SOURCE_TYPES = ("CSV", "WEBHOOK", "MANUAL", "MOCK_CONNECTOR")
AUDIT_ACTOR_TYPES = ("SYSTEM", "USER", "CONNECTOR")
HUMAN_DECISION_TYPES = ("APPROVE", "REJECT", "OVERRIDE", "REQUEST_MORE_INFO")
SELECTED_ACTION_TYPES = ("EXPEDITE", "TRANSFER", "COMPENSATE", "NO_ACTION")


def _in_clause(column: str, values: tuple[str, ...]) -> str:
    quoted = ", ".join(f"'{v}'" for v in values)
    return f"{column} IN ({quoted})"


class Incident(Base):
    __tablename__ = "incidents"
    __table_args__ = (
        CheckConstraint(
            _in_clause("status", INCIDENT_STATUSES),
            name="ck_incidents_status",
        ),
        Index("ix_incidents_status", "status"),
        Index("ix_incidents_organization_id", "organization_id"),
        Index("ix_incidents_incident_type", "incident_type"),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    organization_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("organizations.id", ondelete="RESTRICT"),
        nullable=False,
    )
    # network_id is a forward reference for M6 supply-network tables; no FK
    # in this slice because supply_networks does not exist yet.
    network_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    incident_type: Mapped[str] = mapped_column(String(64), nullable=False)
    severity: Mapped[str] = mapped_column(String(32), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.current_timestamp(),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.current_timestamp(),
    )
    sla_deadline_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    # No `cascade="all, delete-orphan"` on these collections: events,
    # audit_logs, and human_decisions are append-only operational
    # evidence. ORM-level removal must not implicitly delete them, and
    # the matching DB-level FKs use ON DELETE RESTRICT (see below) so
    # an incident cannot be deleted while evidence is attached. Default
    # cascade ("save-update, merge") is retained.
    events: Mapped[list[Event]] = relationship(back_populates="incident")
    audit_logs: Mapped[list[AuditLog]] = relationship(back_populates="incident")
    human_decisions: Mapped[list[HumanDecision]] = relationship(
        back_populates="incident",
    )


class Event(Base):
    __tablename__ = "events"
    __table_args__ = (
        CheckConstraint(
            _in_clause("source_type", EVENT_SOURCE_TYPES),
            name="ck_events_source_type",
        ),
        Index("ix_events_incident_id", "incident_id"),
        Index("ix_events_event_type", "event_type"),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    incident_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("incidents.id", ondelete="RESTRICT"),
        nullable=False,
    )
    event_type: Mapped[str] = mapped_column(String(64), nullable=False)
    source_type: Mapped[str] = mapped_column(String(32), nullable=False)
    payload_json: Mapped[dict[str, Any] | None] = mapped_column(
        JSONB, nullable=True
    )
    received_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.current_timestamp(),
    )

    incident: Mapped[Incident] = relationship(back_populates="events")


class AuditLog(Base):
    __tablename__ = "audit_logs"
    __table_args__ = (
        CheckConstraint(
            _in_clause("actor_type", AUDIT_ACTOR_TYPES),
            name="ck_audit_logs_actor_type",
        ),
        Index("ix_audit_logs_incident_id", "incident_id"),
        Index("ix_audit_logs_created_at", "created_at"),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    incident_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("incidents.id", ondelete="RESTRICT"),
        nullable=False,
    )
    actor_type: Mapped[str] = mapped_column(String(32), nullable=False)
    actor_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    event_name: Mapped[str] = mapped_column(String(128), nullable=False)
    before_json: Mapped[dict[str, Any] | None] = mapped_column(
        JSONB, nullable=True
    )
    after_json: Mapped[dict[str, Any] | None] = mapped_column(
        JSONB, nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.current_timestamp(),
    )

    incident: Mapped[Incident] = relationship(back_populates="audit_logs")


class HumanDecision(Base):
    __tablename__ = "human_decisions"
    __table_args__ = (
        CheckConstraint(
            _in_clause("decision_type", HUMAN_DECISION_TYPES),
            name="ck_human_decisions_decision_type",
        ),
        CheckConstraint(
            "selected_action_type IS NULL OR "
            + _in_clause("selected_action_type", SELECTED_ACTION_TYPES),
            name="ck_human_decisions_selected_action_type",
        ),
        Index("ix_human_decisions_incident_id", "incident_id"),
        Index("ix_human_decisions_user_id", "user_id"),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    incident_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("incidents.id", ondelete="RESTRICT"),
        nullable=False,
    )
    user_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    # Snapshot of the user's role at signing time; preserved even if the
    # user's role changes later. Sourced from RFC §6.4 HumanSignedDecision.
    role: Mapped[str] = mapped_column(String(64), nullable=False)
    decision_type: Mapped[str] = mapped_column(String(32), nullable=False)
    selected_action_type: Mapped[str | None] = mapped_column(
        String(32), nullable=True
    )
    rationale: Mapped[str | None] = mapped_column(Text, nullable=True)
    signed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.current_timestamp(),
    )

    incident: Mapped[Incident] = relationship(back_populates="human_decisions")
