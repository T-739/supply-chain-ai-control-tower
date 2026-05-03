"""M3.2 recommendation / policy decision tables.

Two tables: `recommendations` (RFC §10.4) and `policy_decisions`
(RFC §10.4 + one explicit beyond-RFC field, `recommendation_id`).
See `docs/product/M3_2_FIELD_MAPPING.md` for the per-column mapping
and the justification for the beyond-RFC FK.

Persistence-only. M3.2 deliberately does not add:

- repositories, services, or HTTP routes
  (M3.3 / M3.5 / M3.6 own those);
- the recommendation rules kernel (M3.4);
- the policy gate runtime (M3.5);
- a `prompt_versions` or `llm_call_logs` table
  (M3.9 / M3.10);
- an `action_attempts` or `observed_outcomes` table (M5);
- a DB trigger to harden `recommendations.governance_truth_json`
  immutability — that is a later M3 invariant / hardening slice.

Append-only / immutability for `recommendations` is enforced today
only at the (forthcoming) service layer, mirroring the M1.6 /
M2.0–M2.9 posture for `audit_logs` before M2.10 added the trigger.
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
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend_ops.app.core.recommendation_constants import (
    POLICY_REASON_CODES,
    POLICY_ROUTES,
    RISK_LEVELS,
)
from backend_ops.app.db.base import Base


def _in_clause(column: str, values: tuple[str, ...]) -> str:
    quoted = ", ".join(f"'{v}'" for v in values)
    return f"{column} IN ({quoted})"


class Recommendation(Base):
    __tablename__ = "recommendations"
    __table_args__ = (
        Index("ix_recommendations_incident_id", "incident_id"),
        Index("ix_recommendations_created_at", "created_at"),
        Index(
            "ix_recommendations_prompt_version_id", "prompt_version_id"
        ),
        Index(
            "ix_recommendations_llm_call_log_id", "llm_call_log_id"
        ),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    incident_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("incidents.id", ondelete="RESTRICT"),
        nullable=False,
    )
    # Beyond RFC §10.4 — nullable FK introduced in M3.9a so M3.9b
    # can later bind each new recommendation to a `prompt_versions`
    # row. NULL is allowed for backwards compatibility with existing
    # M3.6 recommendation rows that pre-date the registry; the M3.6
    # service is intentionally NOT changed in M3.9a, so every M3.9a
    # insert continues to leave this column NULL until M3.9b lands.
    prompt_version_id: Mapped[str | None] = mapped_column(
        String(64),
        ForeignKey("prompt_versions.id", ondelete="RESTRICT"),
        nullable=True,
    )
    # Beyond RFC §10.4 — nullable FK introduced in M3.10a as a
    # placeholder for a future optional LLM seam binding. M3.6/M3.9b
    # service is intentionally NOT changed in M3.10a, so every fresh
    # recommendation continues to insert this column as NULL until
    # an explicit M3.10b (or later) slice wires the LLM seam.
    llm_call_log_id: Mapped[str | None] = mapped_column(
        String(64),
        ForeignKey("llm_call_logs.id", ondelete="RESTRICT"),
        nullable=True,
    )
    # Immutable JSONB snapshot of the GovernanceTruth shape pinned by
    # `backend_ops.app.schemas.recommendations.GovernanceTruth`. DB-level
    # immutability hardening (a trigger on UPDATE/DELETE for
    # `governance_truth_json`) is intentionally deferred — see the
    # module docstring.
    governance_truth_json: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False
    )
    operations_output_json: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False
    )
    cost_output_json: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False
    )
    retrieval_evidence_json: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False
    )
    model_version: Mapped[str] = mapped_column(String(128), nullable=False)
    policy_version: Mapped[str] = mapped_column(String(128), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.current_timestamp(),
    )

    # Minimal child→parent relationship so service code (M3.3) can
    # navigate from a recommendation back to its incident without an
    # extra query. The reverse (`Incident.recommendations`) is
    # intentionally omitted in this slice; M3.3 / M3.6 may add it if
    # needed. Default cascade keeps this safe — operational evidence
    # cannot be deleted by the ORM.
    incident: Mapped["Incident"] = relationship(  # noqa: F821 (string-typed)
        "Incident",
    )


class PolicyDecision(Base):
    __tablename__ = "policy_decisions"
    __table_args__ = (
        # `recommendation_id` is unique: one policy decision per
        # recommendation row (the run endpoint emits the
        # recommendation/policy pair atomically — see
        # `docs/product/M3_TRUTH_RECOMMENDATION_CONTRACT.md` §6).
        # Postgres backs this with a unique B-tree index, so we do
        # NOT add a separate Index() entry on `recommendation_id`.
        UniqueConstraint(
            "recommendation_id", name="uq_policy_decisions_recommendation_id"
        ),
        CheckConstraint(
            _in_clause("route", POLICY_ROUTES),
            name="ck_policy_decisions_route",
        ),
        CheckConstraint(
            _in_clause("risk_level", RISK_LEVELS),
            name="ck_policy_decisions_risk_level",
        ),
        # Pre-M4 hardening (migration 0009_pre_m4_guards) — locks
        # the M3.5 closed reason-code vocabulary at the DB layer in
        # parallel with the SQLAlchemy `Literal` enforcement at the
        # schema layer.
        CheckConstraint(
            _in_clause("reason_code", POLICY_REASON_CODES),
            name="ck_policy_decisions_reason_code",
        ),
        Index("ix_policy_decisions_incident_id", "incident_id"),
        Index("ix_policy_decisions_route", "route"),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    incident_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("incidents.id", ondelete="RESTRICT"),
        nullable=False,
    )
    # Beyond RFC §10.4 — see docs/product/M3_2_FIELD_MAPPING.md.
    # Required NOT NULL: every policy decision is part of an atomic
    # run-pair with exactly one recommendation.
    recommendation_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("recommendations.id", ondelete="RESTRICT"),
        nullable=False,
    )
    route: Mapped[str] = mapped_column(String(32), nullable=False)
    risk_level: Mapped[str] = mapped_column(String(32), nullable=False)
    # Closed reason-code vocabulary is owned by M3.5 (policy gate);
    # a CHECK constraint is intentionally NOT added in M3.2.
    reason_code: Mapped[str] = mapped_column(String(64), nullable=False)
    policy_version: Mapped[str] = mapped_column(String(128), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.current_timestamp(),
    )

    incident: Mapped["Incident"] = relationship(  # noqa: F821
        "Incident",
    )
    recommendation: Mapped[Recommendation] = relationship(Recommendation)
