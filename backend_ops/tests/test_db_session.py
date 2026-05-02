"""M1.7 DB session helper tests.

Verifies that:

- Importing `backend_ops.app.db.session` does NOT call `create_engine`
  (no engine at module import time).
- `create_engine_from_url("")` raises rather than silently defaulting.
- The seed CLI (`backend_ops.scripts.seed_demo`) exits non-zero with a
  helpful message when `OPS_DATABASE_URL` is unset.

No live Postgres is required.
"""

from __future__ import annotations

import importlib
import sys

import pytest
import sqlalchemy

from backend_ops.app.core.settings import OPS_DATABASE_URL_ENV


def test_session_module_does_not_call_create_engine_on_import(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[tuple[tuple, dict]] = []

    def _spy(*args, **kwargs):  # type: ignore[no-untyped-def]
        calls.append((args, kwargs))
        # Return something that quacks like an Engine in case anything
        # tries to use it; in practice this should never run.
        raise AssertionError(
            "create_engine was called at import time; "
            "session.py must build the engine only inside a function."
        )

    monkeypatch.setattr(sqlalchemy, "create_engine", _spy)

    # Force a fresh import so the patch takes effect on first
    # `from sqlalchemy import create_engine` resolution. CPython binds
    # the name at the import statement, so we must reload.
    sys.modules.pop("backend_ops.app.db.session", None)
    importlib.import_module("backend_ops.app.db.session")

    assert calls == [], (
        f"create_engine called {len(calls)} times during import: {calls}"
    )


def test_create_engine_from_url_rejects_empty_string() -> None:
    # Re-import in a clean state since the previous test poked sys.modules.
    sys.modules.pop("backend_ops.app.db.session", None)
    session_mod = importlib.import_module("backend_ops.app.db.session")

    with pytest.raises(ValueError, match="non-empty database_url"):
        session_mod.create_engine_from_url("")


def test_create_engine_from_url_rejects_none_like() -> None:
    sys.modules.pop("backend_ops.app.db.session", None)
    session_mod = importlib.import_module("backend_ops.app.db.session")

    with pytest.raises(ValueError):
        session_mod.create_engine_from_url(None)  # type: ignore[arg-type]


def test_session_module_has_no_hardcoded_database_url() -> None:
    sys.modules.pop("backend_ops.app.db.session", None)
    session_mod = importlib.import_module("backend_ops.app.db.session")
    source = open(session_mod.__file__, encoding="utf-8").read()
    # No driver:// URL must appear anywhere in the source. This catches
    # both bare URLs and string-format templates.
    for forbidden in (
        "postgresql://",
        "postgresql+psycopg://",
        "sqlite://",
        "sqlite:///",
    ):
        assert forbidden not in source, (
            f"session.py must not embed any default DB URL; found "
            f"{forbidden!r}."
        )


def test_seed_cli_exits_2_when_database_url_missing(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.delenv(OPS_DATABASE_URL_ENV, raising=False)
    sys.modules.pop("backend_ops.scripts.seed_demo", None)
    seed_cli = importlib.import_module("backend_ops.scripts.seed_demo")

    rc = seed_cli.main()
    err = capsys.readouterr().err

    assert rc == 2
    assert OPS_DATABASE_URL_ENV in err
    assert "not set" in err.lower()
