"""Recommendations repository — append-only.

Per the M3.1a contract (`docs/product/M3_TRUTH_RECOMMENDATION_CONTRACT.md`
§4 row "GovernanceTruth"), `recommendations.governance_truth_json` is
immutable per row: rerun creates a **new** row; the prior row's
JSONB snapshot is never edited. This module therefore exposes
insert and read methods only — no `update` / `delete` /
`set_*` / `patch_*` helpers exist or may be added.

DB-level immutability hardening (a `BEFORE UPDATE OR DELETE` trigger
on `recommendations`) is deferred to a later M3 hardening slice
(see `docs/product/M3_2_FIELD_MAPPING.md` §6); today the contract is
enforced at the service layer (M3.6+) and at this repository's
public surface.

Repositories never commit or roll back; the request-time DB
dependency owns transaction boundaries.
"""

from __future__ import annotations

from collections.abc import Sequence

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend_ops.app.models.recommendations import Recommendation


def add(session: Session, recommendation: Recommendation) -> Recommendation:
    session.add(recommendation)
    return recommendation


def get_by_id(
    session: Session, recommendation_id: str
) -> Recommendation | None:
    return session.get(Recommendation, recommendation_id)


def list_for_incident(
    session: Session, incident_id: str
) -> Sequence[Recommendation]:
    """Return recommendations for one incident, newest first.

    Ordering is deterministic: `created_at DESC` (so the most
    recently-run recommendation is first), with `id ASC` as a
    tiebreaker for two recommendations created in the same wall-clock
    millisecond. Same shape as `incidents.list_all` (M2.3).
    """
    stmt = (
        select(Recommendation)
        .where(Recommendation.incident_id == incident_id)
        .order_by(Recommendation.created_at.desc(), Recommendation.id.asc())
    )
    return session.execute(stmt).scalars().all()


def get_latest_for_incident(
    session: Session, incident_id: str
) -> Recommendation | None:
    """Return the most recent recommendation for one incident, or
    `None` if the incident has no recommendation yet.

    Uses the same `created_at DESC, id ASC` ordering as
    `list_for_incident` so the "latest" returned here is the row
    that would appear first in `list_for_incident(...)`.
    """
    stmt = (
        select(Recommendation)
        .where(Recommendation.incident_id == incident_id)
        .order_by(Recommendation.created_at.desc(), Recommendation.id.asc())
        .limit(1)
    )
    return session.execute(stmt).scalars().first()
