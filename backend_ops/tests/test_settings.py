"""M1.3 settings tests.

Verifies environment-driven Settings without performing any DB IO.
"""

from __future__ import annotations

import pytest

from backend_ops.app.core.settings import (
    DATABASE_STATUS_CONFIGURED,
    DATABASE_STATUS_NOT_CONFIGURED,
    OPS_API_ENV_ENV,
    OPS_DATABASE_URL_ENV,
    Settings,
    get_settings,
)


def test_settings_default_when_env_unset(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(OPS_DATABASE_URL_ENV, raising=False)
    monkeypatch.delenv(OPS_API_ENV_ENV, raising=False)

    settings = get_settings()

    assert settings.database_url is None
    assert settings.database_status == DATABASE_STATUS_NOT_CONFIGURED
    assert settings.api_env == "local"


def test_settings_picks_up_database_url(monkeypatch: pytest.MonkeyPatch) -> None:
    url = "postgresql+psycopg://u:p@localhost:5432/db"
    monkeypatch.setenv(OPS_DATABASE_URL_ENV, url)

    settings = get_settings()

    assert settings.database_url == url
    assert settings.database_status == DATABASE_STATUS_CONFIGURED


def test_settings_treats_empty_url_as_unset(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(OPS_DATABASE_URL_ENV, "")

    settings = get_settings()

    assert settings.database_url is None
    assert settings.database_status == DATABASE_STATUS_NOT_CONFIGURED


def test_settings_reads_api_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(OPS_API_ENV_ENV, "ci")

    settings = get_settings()

    assert settings.api_env == "ci"


def test_settings_is_a_plain_pydantic_model() -> None:
    # Sanity: Settings is a Pydantic v2 BaseModel and constructible
    # directly (without env), which keeps unit-testing other modules
    # straightforward.
    s = Settings(database_url=None, api_env="local")
    assert s.database_status == DATABASE_STATUS_NOT_CONFIGURED


def test_get_settings_does_not_open_db(monkeypatch: pytest.MonkeyPatch) -> None:
    # If get_settings() ever tried to connect, importing psycopg would
    # have happened by now (it has not, by design). This test is a
    # structural check: building Settings is pure config, no IO.
    monkeypatch.setenv(
        OPS_DATABASE_URL_ENV,
        "postgresql+psycopg://nobody:nobody@127.0.0.1:1/none",
    )

    settings = get_settings()

    # No exception raised, no connection attempted.
    assert settings.database_status == DATABASE_STATUS_CONFIGURED
