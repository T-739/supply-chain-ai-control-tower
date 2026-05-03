"""FastAPI request-time DB session dependency.

Design rules (M2.1):

- No engine is created at module import time. The first request that
  depends on `get_db_session` lazily builds the engine and a session
  factory; subsequent requests reuse them.
- The engine is built from `OPS_DATABASE_URL` via the existing
  settings module (`backend_ops.app.core.settings`). If the URL is
  missing at request time, the dependency raises a clear error rather
  than silently falling back to a default.
- The dependency yields a `Session`, commits on a clean exit,
  rolls back on any exception, and always closes the session.
- The M1 health route (`GET /ops/health`) does NOT depend on this
  module and MUST remain DB-free.
- The M2.10 audit append-only DB trigger and any UPDATE/DELETE
  protection on `audit_logs` are owned by later slices; this module
  only provides a session, not write policy.
"""

from __future__ import annotations

from collections.abc import Iterator

from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from backend_ops.app.core.settings import OPS_DATABASE_URL_ENV, get_settings
from backend_ops.app.db.session import (
    create_engine_from_url,
    create_session_factory,
)

_engine: Engine | None = None
_session_factory: sessionmaker[Session] | None = None


def _get_session_factory() -> sessionmaker[Session]:
    """Lazily build (and cache) the engine + session factory.

    The cache lives at module scope so a long-running process reuses a
    single engine. Tests that need a clean state should call
    `reset_engine()`.
    """
    global _engine, _session_factory
    if _session_factory is not None:
        return _session_factory

    settings = get_settings()
    if not settings.database_url:
        raise RuntimeError(
            f"{OPS_DATABASE_URL_ENV} is not set; the Operations API "
            "request path requires a configured database URL."
        )

    engine = create_engine_from_url(settings.database_url)
    factory = create_session_factory(engine)
    _engine = engine
    _session_factory = factory
    return factory


def reset_engine() -> None:
    """Dispose the cached engine and clear the session factory.

    Intended for tests that swap `OPS_DATABASE_URL` between cases.
    Safe to call when no engine has been built yet.
    """
    global _engine, _session_factory
    if _engine is not None:
        _engine.dispose()
    _engine = None
    _session_factory = None


def get_db_session() -> Iterator[Session]:
    """FastAPI dependency that yields a SQLAlchemy `Session`.

    Commits on success, rolls back on exception, and closes the
    session in all cases. Routes must declare `Depends(get_db_session)`
    rather than constructing a session directly.
    """
    factory = _get_session_factory()
    session = factory()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
