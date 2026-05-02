"""Operations API health route.

Deterministic, dependency-free. No clock, UUID, randomness, or external
IO. Reports whether `OPS_DATABASE_URL` is configured but does not open
a DB connection — the M1.4 Alembic env handles real DB access.
"""

from __future__ import annotations

from fastapi import APIRouter

from backend_ops.app.core.config import HealthInfo
from backend_ops.app.core.settings import get_settings

router = APIRouter()


@router.get("/ops/health", response_model=HealthInfo)
def get_health() -> HealthInfo:
    settings = get_settings()
    return HealthInfo(database=settings.database_status)
