"""Policy-decisions repository — append-only.

Per the M3.1a contract `policy_decisions` rows are written exactly
once per recommendation run, paired 1:1 with a `recommendations` row
(`uq_policy_decisions_recommendation_id` enforces this at the DB
layer; see `docs/product/M3_2_FIELD_MAPPING.md` §3, §5). Route /
risk / reason / policy_version are not mutated after insert; this
module therefore exposes insert and read methods only — no
`update` / `delete` / `set_*` / `patch_*` helpers.

Repositories never commit or roll back; the request-time DB
dependency owns transaction boundaries.
"""

from __future__ import annotations

from collections.abc import Sequence

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend_ops.app.models.recommendations import PolicyDecision


def add(
    session: Session, policy_decision: PolicyDecision
) -> PolicyDecision:
    session.add(policy_decision)
    return policy_decision


def get_by_id(
    session: Session, policy_decision_id: str
) -> PolicyDecision | None:
    return session.get(PolicyDecision, policy_decision_id)


def get_by_recommendation_id(
    session: Session, recommendation_id: str
) -> PolicyDecision | None:
    """Return the single policy decision paired with this
    recommendation, or `None` if none exists.

    Backed by the unique index on `policy_decisions.recommendation_id`
    (`uq_policy_decisions_recommendation_id`), so this is a point
    lookup that returns at most one row.
    """
    stmt = select(PolicyDecision).where(
        PolicyDecision.recommendation_id == recommendation_id
    )
    return session.execute(stmt).scalars().first()


def list_for_incident(
    session: Session, incident_id: str
) -> Sequence[PolicyDecision]:
    """Return policy decisions for one incident, newest first.

    Same `created_at DESC, id ASC` ordering as the recommendation
    repository's `list_for_incident`, so paired rows from the same
    run line up across the two listings.
    """
    stmt = (
        select(PolicyDecision)
        .where(PolicyDecision.incident_id == incident_id)
        .order_by(PolicyDecision.created_at.desc(), PolicyDecision.id.asc())
    )
    return session.execute(stmt).scalars().all()
