"""Operations API constants + response models for /ops/health.

Runtime settings (DB URL, env label) live in `settings.py`. This module
holds only static service identity used in the health response.
"""

from __future__ import annotations

from pydantic import BaseModel

from backend_ops.app.core.settings import (
    DATABASE_STATUS_CONFIGURED,  # re-exported for convenience
    DATABASE_STATUS_NOT_CONFIGURED,
)

SERVICE_NAME = "operations_api"
SERVICE_VERSION = "0.1.0"

__all__ = [
    "SERVICE_NAME",
    "SERVICE_VERSION",
    "DATABASE_STATUS_CONFIGURED",
    "DATABASE_STATUS_NOT_CONFIGURED",
    "HealthInfo",
]


class HealthInfo(BaseModel):
    service: str = SERVICE_NAME
    status: str = "ok"
    database: str = DATABASE_STATUS_NOT_CONFIGURED
    version: str = SERVICE_VERSION
