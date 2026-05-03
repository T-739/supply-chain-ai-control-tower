"""Prompt-versions repository — append-only.

Per RFC §13.3 prompt versions are immutable records ("this is the
prompt as it was at registration time"). Per the M3.9a field-mapping
contract a referenced prompt version must be retained for audit
replay (`recommendations.prompt_version_id` FK uses
`ON DELETE RESTRICT`). This module therefore exposes insert and read
methods only — no `update` / `delete` / `set_*` / `patch_*` helpers
exist or may be added.

DB-level append-only hardening for `prompt_versions` is a documented
M3.9b follow-up (mirroring the M3.8 trigger pattern). Today the
contract is enforced at the service / repository layer and at the
M3.9b seed (insert-if-missing only).

Repositories never commit or roll back; the request-time DB
dependency owns transaction boundaries.
"""

from __future__ import annotations

from collections.abc import Sequence

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend_ops.app.core.prompt_version_constants import (
    PROMPT_REGRESSION_PASSING,
)
from backend_ops.app.models.prompt_versions import PromptVersion


def add(
    session: Session, prompt_version: PromptVersion
) -> PromptVersion:
    session.add(prompt_version)
    return prompt_version


def get_by_id(
    session: Session, prompt_version_id: str
) -> PromptVersion | None:
    return session.get(PromptVersion, prompt_version_id)


def get_latest_passing_for_target_agent(
    session: Session, target_agent: str
) -> PromptVersion | None:
    """Return the newest `PASSING` prompt version for one target
    agent, or `None` if none exists.

    Ordering matches `list_for_target_agent`: `created_at DESC`,
    with `id ASC` as a tiebreaker for two rows registered in the
    same wall-clock millisecond. M3.9b binds every new recommendation
    to the first row this returns; if there is no PASSING row the
    M3.6a service raises `ConflictError` rather than silently
    inserting `prompt_version_id = NULL`.
    """
    stmt = (
        select(PromptVersion)
        .where(
            PromptVersion.target_agent == target_agent,
            PromptVersion.regression_status == PROMPT_REGRESSION_PASSING,
        )
        .order_by(
            PromptVersion.created_at.desc(),
            PromptVersion.id.asc(),
        )
        .limit(1)
    )
    return session.execute(stmt).scalars().first()


def list_for_target_agent(
    session: Session, target_agent: str
) -> Sequence[PromptVersion]:
    """Return every prompt version row for one target agent, newest
    first.

    Same ordering as `get_latest_passing_for_target_agent`, so the
    "latest" returned by that helper is the row that would appear
    first in this list (filtered by PASSING).
    """
    stmt = (
        select(PromptVersion)
        .where(PromptVersion.target_agent == target_agent)
        .order_by(
            PromptVersion.created_at.desc(),
            PromptVersion.id.asc(),
        )
    )
    return session.execute(stmt).scalars().all()
