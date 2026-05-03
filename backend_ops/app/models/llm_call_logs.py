"""M3.10a LLM call log table.

Persistence-only. M3.10a deliberately does NOT add:

- a recommendation service binding to LLM call logs (M3.10b at the
  earliest, only on explicit request);
- a repository, service, or HTTP route;
- any LLM provider SDK call (`openai`, `anthropic`, etc.);
- prompt text, rendered prompts, system prompts, user prompts,
  LLM responses, raw request/response JSON, token-by-token traces,
  chain-of-thought, API keys, or any other secret-bearing field.

Per RFC §13.2 ("LLM Call Logging") + the M3.1a contract §3 / §10
each LLM call records `model`, `prompt_version`, `token_estimate`,
and `latency_ms`. M3.10a stores the *metadata* only; the rules-first
runtime (ADR-006) does not invoke an LLM, so this table stays empty
in v0.1 demo flows. The nullable `recommendations.llm_call_log_id`
FK (added in the same migration) is the binding slot a future
optional LLM seam will populate.
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from backend_ops.app.db.base import Base

CALL_STATUSES = ("RECORDED", "FAILED", "SKIPPED")


def _in_clause(column: str, values: tuple[str, ...]) -> str:
    quoted = ", ".join(f"'{v}'" for v in values)
    return f"{column} IN ({quoted})"


class LLMCallLog(Base):
    __tablename__ = "llm_call_logs"
    __table_args__ = (
        CheckConstraint(
            _in_clause("call_status", CALL_STATUSES),
            name="ck_llm_call_logs_call_status",
        ),
        Index(
            "ix_llm_call_logs_prompt_version_id", "prompt_version_id"
        ),
        Index("ix_llm_call_logs_model", "model"),
        Index("ix_llm_call_logs_call_status", "call_status"),
        Index("ix_llm_call_logs_created_at", "created_at"),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    prompt_version_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("prompt_versions.id", ondelete="RESTRICT"),
        nullable=False,
    )
    model: Mapped[str] = mapped_column(String(128), nullable=False)
    token_estimate: Mapped[int | None] = mapped_column(
        Integer, nullable=True
    )
    latency_ms: Mapped[int | None] = mapped_column(
        Integer, nullable=True
    )
    call_status: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        server_default="RECORDED",
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.current_timestamp(),
    )
