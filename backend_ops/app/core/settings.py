"""Operations API runtime settings.

M1.3 scope: read the future Postgres URL from `OPS_DATABASE_URL` and an
optional environment label from `OPS_API_ENV`. No DB engine is created
here; no DB IO is performed at import time or by `get_settings()`. The
M1.4 Alembic env reads `OPS_DATABASE_URL` independently.

Per ADR-003: explicit, separate settings layer; no hidden globals; no
pydantic-settings dependency for v0.1 — `os.getenv` plus a small
Pydantic v2 `BaseModel` is enough.
"""

from __future__ import annotations

import os

from pydantic import BaseModel

OPS_DATABASE_URL_ENV = "OPS_DATABASE_URL"
OPS_API_ENV_ENV = "OPS_API_ENV"

DATABASE_STATUS_CONFIGURED = "configured"
DATABASE_STATUS_NOT_CONFIGURED = "not_configured"


class Settings(BaseModel):
    """Operations API runtime settings.

    `database_url` is `None` when `OPS_DATABASE_URL` is unset or empty.
    Application code MUST treat `None` as "no DB configured" rather than
    silently falling back to a default URL.
    """

    database_url: str | None = None
    api_env: str = "local"

    @property
    def database_status(self) -> str:
        return (
            DATABASE_STATUS_CONFIGURED
            if self.database_url
            else DATABASE_STATUS_NOT_CONFIGURED
        )


def get_settings() -> Settings:
    """Build a fresh Settings from the current environment.

    Intentionally not cached so tests can set/unset `OPS_DATABASE_URL`
    via `monkeypatch` without managing a cache. The cost of building
    this object per request is negligible for the demo.
    """
    raw_url = os.getenv(OPS_DATABASE_URL_ENV)
    return Settings(
        database_url=raw_url or None,
        api_env=os.getenv(OPS_API_ENV_ENV, "local"),
    )
