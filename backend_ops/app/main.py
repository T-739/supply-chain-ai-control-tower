"""Operations API entry point (Path P / write-enabled).

Independent of the read-only B5 BFF (`backend/`). Per
`docs/product/PRODUCTIZATION_BOUNDARY.md`, this service must not import
from `backend/`, `src/`, `scripts/`, `tools/bundler/`, or `data/` and
must not read or import L1 research core
(`data/cases/`, `evaluation.py`, `src/evaluation.py`,
`action_code_mapper.py`, `src/action_code_mapper.py`).

Local run (after `pip install -r backend_ops/requirements.txt`):

    uvicorn backend_ops.app.main:app --port 8002

The M1.1/M1.2 surface is intentionally tiny: a single GET /ops/health.
Write routes (POST / PUT / PATCH / DELETE) arrive in M2.
"""

from __future__ import annotations

from fastapi import FastAPI

from backend_ops.app.api.health import router as health_router
from backend_ops.app.core.config import SERVICE_VERSION


def create_app() -> FastAPI:
    fastapi_app = FastAPI(
        title="Supply Chain AI Control Tower — Operations API",
        version=SERVICE_VERSION,
        description=(
            "Path P / write-enabled Operations API skeleton. "
            "M1.1/M1.2 surface: GET /ops/health only."
        ),
    )
    fastapi_app.include_router(health_router)
    return fastapi_app


app = create_app()
