"""M5.1a action / outcome tables: action_attempts, observed_outcomes.

Field set follows RFC §10.4 minimal drafts. See
`docs/product/M5_1_ACTION_OUTCOME_FIELD_MAPPING.md` for the per-column
mapping.

Persistence-only. M5.1a deliberately does not add:

- repositories, services, or HTTP routes
  (M5.3 / M5.5 own those, when those slices land);
- the `POST /ops/incidents/{id}/execute-action` route (M5.3);
- the `POST /ops/incidents/{id}/record-outcome` route (M5.5);
- any execution simulator, evidence export, or Action Monitor UI;
- any DB-level append-only / immutability trigger — that hardening
  belongs to a later M5 invariant slice if and when it is required.

Per `PRODUCTIZATION_BOUNDARY.md` §2.7 and the M3.1a truth-types
contract, an `ObservedOutcome` is an *operational* record. It must
never automatically become an `OracleTruth`, and it does not write
to `data/cases/`, `evaluation.py`, or `action_code_mapper.py`.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Index,
    String,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend_ops.app.db.base import Base

ACTION_ATTEMPT_TYPES = ("EXPEDITE", "TRANSFER", "COMPENSATE", "NO_ACTION")
ACTION_ATTEMPT_STATUSES = ("PENDING", "EXECUTED", "FAILED", "CANCELLED")


def _in_clause(column: str, values: tuple[str, ...]) -> str:
    quoted = ", ".join(f"'{v}'" for v in values)
    return f"{column} IN ({quoted})"


class ActionAttempt(Base):
    __tablename__ = "action_attempts"
    __table_args__ = (
        CheckConstraint(
            _in_clause("action_type", ACTION_ATTEMPT_TYPES),
            name="ck_action_attempts_action_type",
        ),
        CheckConstraint(
            _in_clause("status", ACTION_ATTEMPT_STATUSES),
            name="ck_action_attempts_status",
        ),
        Index("ix_action_attempts_incident_id", "incident_id"),
        Index("ix_action_attempts_status", "status"),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    incident_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("incidents.id", ondelete="RESTRICT"),
        nullable=False,
    )
    action_type: Mapped[str] = mapped_column(String(32), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    request_payload_json: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False
    )
    # Nullable: a PENDING attempt may not have a response yet. M5.3
    # service-layer rules (when that slice lands) will require this
    # field to be populated when status transitions to EXECUTED /
    # FAILED.
    response_payload_json: Mapped[dict[str, Any] | None] = mapped_column(
        JSONB, nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.current_timestamp(),
    )
    # Nullable: PENDING attempts have no completion timestamp. M5.3
    # service-layer rules will require this when status leaves PENDING.
    completed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    incident: Mapped["Incident"] = relationship(  # noqa: F821 (string-typed)
        "Incident",
    )


class ObservedOutcome(Base):
    __tablename__ = "observed_outcomes"
    __table_args__ = (
        # Numeric non-negativity is locked at the DB layer here so a
        # rogue caller cannot persist a negative cost or negative
        # delay even if the M5.5 schema validation is bypassed.
        CheckConstraint(
            "cost_actual >= 0",
            name="ck_observed_outcomes_cost_actual_non_negative",
        ),
        CheckConstraint(
            "delay_hours >= 0",
            name="ck_observed_outcomes_delay_hours_non_negative",
        ),
        Index("ix_observed_outcomes_incident_id", "incident_id"),
        Index(
            "ix_observed_outcomes_action_attempt_id", "action_attempt_id"
        ),
        Index("ix_observed_outcomes_recorded_at", "recorded_at"),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    incident_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("incidents.id", ondelete="RESTRICT"),
        nullable=False,
    )
    action_attempt_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("action_attempts.id", ondelete="RESTRICT"),
        nullable=False,
    )
    cost_actual: Mapped[float] = mapped_column(Float, nullable=False)
    sla_preserved: Mapped[bool] = mapped_column(Boolean, nullable=False)
    delay_hours: Mapped[float] = mapped_column(Float, nullable=False)
    # Free-form short string; the closed customer-impact vocabulary
    # (if any) is owned by the M5.5 record-outcome endpoint. No DB
    # CHECK in M5.1a.
    customer_impact: Mapped[str | None] = mapped_column(
        String(255), nullable=True
    )
    # Plain string field. The closed `outcome_status` vocabulary is
    # deferred to M5.5 endpoint validation; no enum, Literal, or
    # CHECK constraint is introduced in M5.1a (the project does not
    # already carry a product-wide outcome-status enum).
    outcome_status: Mapped[str] = mapped_column(String(64), nullable=False)
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.current_timestamp(),
    )

    incident: Mapped["Incident"] = relationship(  # noqa: F821
        "Incident",
    )
    action_attempt: Mapped[ActionAttempt] = relationship(ActionAttempt)
