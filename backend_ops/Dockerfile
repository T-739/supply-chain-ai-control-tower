# Operations API (Path P / write-enabled) — local-demo image.
#
# Not hardened for production. Goal: `docker compose up postgres
# operations_api` brings the Operations API up locally on port 8002,
# next to (not inside) the B5 read-only stack.
#
# This image is independent of the B5 BFF image (`backend/Dockerfile`)
# and intentionally does not bundle B5, the research runtime, the
# bundles directory, the L1 oracle data, or the frontend. Per
# `docs/product/PRODUCTIZATION_BOUNDARY.md` §2.4 the Operations API
# runtime must not read or import L1 research core; this image's COPY
# whitelist makes that physically true.
#
# This Dockerfile MUST NOT:
#   - run `alembic upgrade` at build or startup time (M1.4/M1.5/M1.6
#     migrations are operator-driven; M1.9 will add the live-DB rebuild
#     test);
#   - run the seed CLI at startup (operator-driven via
#     `python3 -m backend_ops.scripts.seed_demo`);
#   - register a write route (M1 surface is GET /ops/health only).

FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

# Install dependencies first so subsequent code edits do not invalidate
# the pip cache layer.
COPY backend_ops/requirements.txt /app/backend_ops/requirements.txt
RUN pip install -r /app/backend_ops/requirements.txt

# Whitelist exactly what the Operations API runtime needs. No COPY of
# `backend/`, `frontend/`, `src/`, `scripts/`, `tools/`, `data/`,
# `bundles/`, `evaluation.py`, or `action_code_mapper.py`.
COPY backend_ops /app/backend_ops

EXPOSE 8002

# Run as a non-root user — cheap extra safety, no functional change.
RUN useradd --create-home --uid 10002 ops && chown -R ops:ops /app
USER ops

CMD ["uvicorn", "backend_ops.app.main:app", "--host", "0.0.0.0", "--port", "8002"]
