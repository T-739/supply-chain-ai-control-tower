"""Operations API configuration.

M1.1/M1.2 scope: only the values needed to identify the service in the
health response. No environment variables, no database URL, no secrets.
M1.3 introduces real settings (Postgres URL, env loading) per ADR-003.
"""

from __future__ import annotations

from pydantic import BaseModel

SERVICE_NAME = "operations_api"
SERVICE_VERSION = "0.1.0"
DATABASE_STATUS_NOT_CONFIGURED = "not_configured"


class HealthInfo(BaseModel):
    service: str = SERVICE_NAME
    status: str = "ok"
    database: str = DATABASE_STATUS_NOT_CONFIGURED
    version: str = SERVICE_VERSION
