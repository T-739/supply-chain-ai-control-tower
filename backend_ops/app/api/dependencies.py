"""FastAPI dependencies shared by the M2.x write routes.

`resolve_demo_user` implements ADR-005's demo identity: read the
`X-Demo-User-Email` HTTP header, look up the matching seeded user
through `users_repo.get_by_email`, and reject missing / unknown /
inactive users with 401.

v0.1 deliberately has no password, session, OAuth, MFA, or any other
production identity machinery. The seeded users live in the demo
seed (`backend_ops/app/seed/demo_seed.py`); rotating them is a
seed-script change, not a runtime concern.
"""

from __future__ import annotations

from fastapi import Depends, Header, HTTPException, status
from sqlalchemy.orm import Session

from backend_ops.app.db.dependencies import get_db_session
from backend_ops.app.models.identity import User
from backend_ops.app.repositories import users as users_repo

DEMO_USER_HEADER_NAME = "X-Demo-User-Email"


def resolve_demo_user(
    x_demo_user_email: str | None = Header(
        default=None, alias=DEMO_USER_HEADER_NAME
    ),
    session: Session = Depends(get_db_session),
) -> User:
    """Return the seeded `User` matching `X-Demo-User-Email`.

    Raises `HTTPException(401)` for missing, unknown, or inactive
    users. Does not commit / rollback; the surrounding
    `get_db_session` dependency owns transaction boundaries.
    """
    if not x_demo_user_email:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=f"{DEMO_USER_HEADER_NAME} header is required",
        )
    user = users_repo.get_by_email(session, x_demo_user_email)
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=f"unknown demo user {x_demo_user_email!r}",
        )
    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=f"demo user {x_demo_user_email!r} is not active",
        )
    return user
