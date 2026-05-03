"""M2.1 DB request dependency tests.

Verifies that:

- Importing `backend_ops.app.db.dependencies` does NOT call
  `create_engine` (no engine at module import time).
- `get_db_session()` raises a clear error when `OPS_DATABASE_URL`
  is unset (it MUST NOT silently fall back to a default URL).
- `get_db_session()` is a generator: it yields a session, commits on
  success, rolls back on exception, closes the session in all cases.
- The health route still does not require `OPS_DATABASE_URL` and
  does not depend on the new module.

Live Postgres is NOT required: the session-lifecycle test stubs out
`_get_session_factory` with an in-memory factory so the contract is
exercised without psycopg.
"""

from __future__ import annotations

import importlib
import sys

import pytest
import sqlalchemy
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from backend_ops.app.core.settings import OPS_DATABASE_URL_ENV


def test_dependencies_module_does_not_call_create_engine_on_import(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[tuple[tuple, dict]] = []

    def _spy(*args, **kwargs):  # type: ignore[no-untyped-def]
        calls.append((args, kwargs))
        raise AssertionError(
            "create_engine called at import time; dependencies.py must "
            "build the engine lazily inside _get_session_factory."
        )

    monkeypatch.setattr(sqlalchemy, "create_engine", _spy)

    # Force a fresh import so the patched create_engine binding is
    # visible if any code path tried to call it during module load.
    sys.modules.pop("backend_ops.app.db.dependencies", None)
    importlib.import_module("backend_ops.app.db.dependencies")

    assert calls == [], (
        f"create_engine called {len(calls)} times during import: {calls}"
    )


def test_dependency_raises_when_database_url_missing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv(OPS_DATABASE_URL_ENV, raising=False)
    sys.modules.pop("backend_ops.app.db.dependencies", None)
    deps = importlib.import_module("backend_ops.app.db.dependencies")
    deps.reset_engine()

    gen = deps.get_db_session()
    with pytest.raises(RuntimeError, match=OPS_DATABASE_URL_ENV):
        next(gen)


def test_dependency_module_has_no_hardcoded_database_url() -> None:
    sys.modules.pop("backend_ops.app.db.dependencies", None)
    deps = importlib.import_module("backend_ops.app.db.dependencies")
    source = open(deps.__file__, encoding="utf-8").read()
    for forbidden in (
        "postgresql://",
        "postgresql+psycopg://",
        "sqlite://",
        "sqlite:///",
    ):
        assert forbidden not in source, (
            f"dependencies.py must not embed any default DB URL; "
            f"found {forbidden!r}."
        )


def test_dependency_yields_commits_and_closes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Run get_db_session against an in-memory SQLite factory and
    confirm commit + close ordering."""
    sys.modules.pop("backend_ops.app.db.dependencies", None)
    deps = importlib.import_module("backend_ops.app.db.dependencies")

    engine = sqlalchemy.create_engine("sqlite://", future=True)

    events: list[str] = []

    class _SpySession(Session):
        def commit(self) -> None:  # type: ignore[override]
            events.append("commit")
            super().commit()

        def rollback(self) -> None:  # type: ignore[override]
            events.append("rollback")
            super().rollback()

        def close(self) -> None:  # type: ignore[override]
            events.append("close")
            super().close()

    spy_factory = sqlalchemy.orm.sessionmaker(
        bind=engine,
        autoflush=False,
        autocommit=False,
        future=True,
        expire_on_commit=False,
        class_=_SpySession,
    )
    monkeypatch.setattr(deps, "_get_session_factory", lambda: spy_factory)

    try:
        # Happy path: the generator commits and closes.
        gen = deps.get_db_session()
        session = next(gen)
        assert isinstance(session, Session)
        with pytest.raises(StopIteration):
            next(gen)
        assert events == ["commit", "close"]

        # Failure path: the generator rolls back and closes.
        events.clear()
        gen = deps.get_db_session()
        next(gen)
        with pytest.raises(RuntimeError, match="boom"):
            gen.throw(RuntimeError("boom"))
        assert events == ["rollback", "close"]
    finally:
        engine.dispose()


def test_health_route_still_does_not_require_database_url(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """M1 health route must remain DB-free.

    Even with `OPS_DATABASE_URL` unset, GET /ops/health returns 200
    and reports `database: not_configured`.
    """
    monkeypatch.delenv(OPS_DATABASE_URL_ENV, raising=False)

    # Re-import to make sure no import-time work touched the env.
    sys.modules.pop("backend_ops.app.main", None)
    main_mod = importlib.import_module("backend_ops.app.main")

    client = TestClient(main_mod.app)
    response = client.get("/ops/health")
    assert response.status_code == 200
    assert response.json()["database"] == "not_configured"


def test_health_route_does_not_import_dependencies_module() -> None:
    """The health route must not pull in the request-time DB seam.

    Inspecting the health module's source rather than `sys.modules`
    avoids false negatives caused by other tests importing the
    dependencies module first.
    """
    import backend_ops.app.api.health as health_mod

    source = open(health_mod.__file__, encoding="utf-8").read()
    assert "db.dependencies" not in source, (
        "health route must remain DB-free; it must not import "
        "backend_ops.app.db.dependencies."
    )
    assert "get_db_session" not in source, (
        "health route must not depend on get_db_session."
    )
