"""Operations API runtime settings.

M1.3 scope: read the future Postgres URL from `OPS_DATABASE_URL` and an
optional environment label from `OPS_API_ENV`. No DB engine is created
here; no DB IO is performed at import time or by `get_settings()`. The
M1.4 Alembic env reads `OPS_DATABASE_URL` independently.

M7.3b extension: read the product evidence bundle export root from
`OPERATIONS_EVIDENCE_EXPORT_ROOT` (default `"bundles"`). The route
hands this path to the M7.2b writer; it is never used by the read-
only B5 BFF and never written to outside the M7.3b request transaction.

Per ADR-003: explicit, separate settings layer; no hidden globals; no
pydantic-settings dependency for v0.1 — `os.getenv` plus a small
Pydantic v2 `BaseModel` is enough.
"""

from __future__ import annotations

import os
from pathlib import Path

from pydantic import BaseModel

OPS_DATABASE_URL_ENV = "OPS_DATABASE_URL"
OPS_API_ENV_ENV = "OPS_API_ENV"
OPERATIONS_EVIDENCE_EXPORT_ROOT_ENV = "OPERATIONS_EVIDENCE_EXPORT_ROOT"

DATABASE_STATUS_CONFIGURED = "configured"
DATABASE_STATUS_NOT_CONFIGURED = "not_configured"

# Default export root, used when the env var is unset. Resolves
# relative to the current working directory; tests override this via
# the dedicated FastAPI dependency `get_evidence_export_root` so no
# test ever writes under the repository `bundles/` path.
DEFAULT_EVIDENCE_EXPORT_ROOT = "bundles"


class Settings(BaseModel):
    """Operations API runtime settings.

    `database_url` is `None` when `OPS_DATABASE_URL` is unset or empty.
    Application code MUST treat `None` as "no DB configured" rather than
    silently falling back to a default URL.

    `evidence_export_root` is the on-disk root the M7.3b
    export-bundle route hands to the M7.2b writer. The model stores
    a `Path` so callers cannot accidentally pass a relative-vs-
    absolute string mismatch into the writer.
    """

    database_url: str | None = None
    api_env: str = "local"
    evidence_export_root: Path = Path(DEFAULT_EVIDENCE_EXPORT_ROOT)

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
    raw_export_root = os.getenv(OPERATIONS_EVIDENCE_EXPORT_ROOT_ENV)
    export_root = Path(
        raw_export_root or DEFAULT_EVIDENCE_EXPORT_ROOT
    )
    return Settings(
        database_url=raw_url or None,
        api_env=os.getenv(OPS_API_ENV_ENV, "local"),
        evidence_export_root=export_root,
    )
