"""User repository — read helpers for the demo identity flow.

Per ADR-005, users are seeded by `backend_ops/scripts/seed_demo.py`;
v0.1 has no UI to create or update users. This module therefore
exposes read helpers only — `get_by_id` and `get_by_email` for the
M2.7 `X-Demo-User-Email` resolution path.
"""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend_ops.app.models.identity import User


def get_by_id(session: Session, user_id: str) -> User | None:
    return session.get(User, user_id)


def get_by_email(session: Session, email: str) -> User | None:
    stmt = select(User).where(User.email == email)
    return session.execute(stmt).scalar_one_or_none()
