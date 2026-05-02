"""SQLAlchemy engine + session helpers for the Operations API.

Design rules (per ADR-003 and the M1.3 settings boundary):

- No engine is created at module import time.
- No implicit default database URL — every helper requires an explicit
  URL, and the CLI fails loudly if `OPS_DATABASE_URL` is missing.
- The FastAPI request path does not import this module in M1; it is
  used only by offline tooling (e.g. the M1.7 seed CLI) and by future
  M2+ services that genuinely need a session.
- This file does not own business repositories or services.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager

from sqlalchemy import create_engine
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker


def create_engine_from_url(database_url: str) -> Engine:
    """Build a SQLAlchemy engine from an explicit URL.

    Raises ValueError on empty / falsy input rather than silently
    falling back to any default — credentials must be explicit.
    """
    if not database_url:
        raise ValueError(
            "create_engine_from_url requires a non-empty database_url; "
            "set OPS_DATABASE_URL or pass an explicit URL."
        )
    return create_engine(database_url, future=True)


def create_session_factory(engine: Engine) -> sessionmaker[Session]:
    return sessionmaker(
        bind=engine,
        autoflush=False,
        autocommit=False,
        future=True,
        expire_on_commit=False,
    )


@contextmanager
def session_scope(database_url: str) -> Iterator[Session]:
    """Yield a Session bound to a fresh engine for the given URL.

    Commits on success, rolls back on exception, always disposes the
    engine. Suitable for short-lived offline tooling such as the seed
    CLI; long-running app code should keep the engine and reuse it.
    """
    engine = create_engine_from_url(database_url)
    factory = create_session_factory(engine)
    session = factory()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
        engine.dispose()
