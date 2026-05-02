"""Operations API health route.

Deterministic, dependency-free. No clock, UUID, randomness, or external IO.
"""

from __future__ import annotations

from fastapi import APIRouter

from backend_ops.app.core.config import HealthInfo

router = APIRouter()


@router.get("/ops/health", response_model=HealthInfo)
def get_health() -> HealthInfo:
    return HealthInfo()
