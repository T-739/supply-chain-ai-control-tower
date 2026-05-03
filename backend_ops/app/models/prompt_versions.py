"""M3.9a prompt version registry table.

Persistence-only. M3.9a deliberately does NOT add:

- a prompt-execution / LLM call log table (`llm_call_logs` is M3.10);
- a recommendation service binding to prompt versions (M3.9b);
- a repository, service, or HTTP route;
- prompt text, prompt template, API keys, or any other secret-bearing
  field — M3.9a stores prompt-version *metadata* only, per RFC §13.3
  ("Prompt Versioning") + the M3.1a contract §3 / §10.

Per the M3.7 evidence-ref contract `recommendations` is the
evidence-bearing record; the M3.9a `prompt_version_id` FK on
`recommendations` (added in the same migration) is nullable so
existing rows stay valid and so M3.9b can land the default-binding
service change in a separate slice without a backfill.
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    Index,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from backend_ops.app.db.base import Base

REGRESSION_STATUSES = ("PASSING", "FAILING", "UNKNOWN")


def _in_clause(column: str, values: tuple[str, ...]) -> str:
    quoted = ", ".join(f"'{v}'" for v in values)
    return f"{column} IN ({quoted})"


class PromptVersion(Base):
    __tablename__ = "prompt_versions"
    __table_args__ = (
        UniqueConstraint(
            "prompt_id",
            "prompt_version",
            "target_agent",
            name="uq_prompt_versions_prompt_version_target",
        ),
        CheckConstraint(
            _in_clause("regression_status", REGRESSION_STATUSES),
            name="ck_prompt_versions_regression_status",
        ),
        Index("ix_prompt_versions_prompt_id", "prompt_id"),
        Index("ix_prompt_versions_target_agent", "target_agent"),
        Index(
            "ix_prompt_versions_regression_status", "regression_status"
        ),
        Index("ix_prompt_versions_created_at", "created_at"),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    prompt_id: Mapped[str] = mapped_column(String(128), nullable=False)
    prompt_version: Mapped[str] = mapped_column(String(64), nullable=False)
    target_agent: Mapped[str] = mapped_column(String(128), nullable=False)
    change_note: Mapped[str] = mapped_column(String(512), nullable=False)
    regression_status: Mapped[str] = mapped_column(
        String(32), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.current_timestamp(),
    )
