"""Operations API entry point (Path P / write-enabled).

Independent of the read-only B5 BFF (`backend/`). Per
`docs/product/PRODUCTIZATION_BOUNDARY.md`, this service must not import
from `backend/`, `src/`, `scripts/`, `tools/bundler/`, or `data/` and
must not read or import L1 research core
(`data/cases/`, `evaluation.py`, `src/evaluation.py`,
`action_code_mapper.py`, `src/action_code_mapper.py`).

Local run (after `pip install -r backend_ops/requirements.txt`):

    uvicorn backend_ops.app.main:app --port 8002

Surface as of M2.8:
- `GET  /ops/health`                                          (M1)
- `POST /ops/incidents`                                       (M2.2 — create + optional initial event)
- `GET  /ops/incidents`                                       (M2.3 — queue list with filters)
- `GET  /ops/incidents/{incident_id}`                         (M2.4 — incident detail + events)
- `POST /ops/incidents/{incident_id}/events`                  (M2.5 — append one event + audit row)
- `POST /ops/incidents/{incident_id}/status-transition`       (M2.6 — status transition + audit row)
- `POST /ops/incidents/{incident_id}/human-decision`          (M2.7 — sign decision + audit row;
                                                                requires X-Demo-User-Email)
- `GET  /ops/incidents/{incident_id}/audit`                   (M2.8 — append-only audit timeline)

Recommendation, action, and outcome routes are deferred to M3+
slices.
"""

from __future__ import annotations

from fastapi import FastAPI

from backend_ops.app.api.health import router as health_router
from backend_ops.app.api.incidents import router as incidents_router
from backend_ops.app.api.networks import router as networks_router
from backend_ops.app.core.config import SERVICE_VERSION
from backend_ops.app.core.error_handlers import install_error_handlers


def create_app() -> FastAPI:
    fastapi_app = FastAPI(
        title="Supply Chain AI Control Tower — Operations API",
        version=SERVICE_VERSION,
        description=(
            "Path P / write-enabled Operations API. M6.2 surface: "
            "M5 supervised stockout loop (11 routes) plus the "
            "top-level supply-network foundation (POST /ops/networks, "
            "GET /ops/networks, GET /ops/networks/{network_id})."
        ),
    )
    fastapi_app.include_router(health_router)
    fastapi_app.include_router(incidents_router)
    fastapi_app.include_router(networks_router)
    install_error_handlers(fastapi_app)
    return fastapi_app


app = create_app()
