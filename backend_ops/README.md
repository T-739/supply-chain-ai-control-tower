# backend_ops/ — Operations API (Path P)

The write-enabled Operations API for the Supply Chain AI Control Tower
productization. This is **not** the B5 Evidence BFF; that lives in
`backend/` and remains GET-only. See
`docs/product/PRODUCTIZATION_BOUNDARY.md` for the full rule sheet.

## Current scope (M1.1 / M1.2)

This slice ships only the service skeleton:

- A `FastAPI` app at `backend_ops.app.main:app`.
- A single GET endpoint: `GET /ops/health`.
- A per-service `requirements.txt` (ADR-003).
- A pytest suite under `backend_ops/tests/`.

No database session, no Alembic tree, no incident / event / audit /
human-decision routes, no Compose changes. Those land in M1.3 onward.

## Layout

```text
backend_ops/
  README.md
  requirements.txt
  __init__.py
  app/
    __init__.py
    main.py                # FastAPI app factory + module-level `app`
    api/
      __init__.py
      health.py            # GET /ops/health
    core/
      __init__.py
      config.py            # service constants + HealthInfo schema
  tests/
    __init__.py
    test_health.py
```

## Local run

```bash
pip install -r backend_ops/requirements.txt
uvicorn backend_ops.app.main:app --port 8002
curl http://localhost:8002/ops/health
```

Expected response:

```json
{
  "service": "operations_api",
  "status": "ok",
  "database": "not_configured",
  "version": "0.1.0"
}
```

The B5 stack continues to run on ports 3000 (frontend) and 8001 (BFF).
`backend_ops/` deliberately uses a different port to avoid any collision
and to make the two stacks visibly separate in a local demo.

## Tests

```bash
python -m pytest backend_ops/tests/test_health.py
python -m pytest backend/tests/test_route_scan_get_only.py
```

The B5 GET-only guard MUST stay green at every milestone.

## Boundaries this package obeys

- Does not import from `backend/`, `src/`, `scripts/`, `tools/bundler/`,
  or `data/`.
- Does not read or import L1 research core (`data/cases/`,
  `evaluation.py`, `src/evaluation.py`, `action_code_mapper.py`,
  `src/action_code_mapper.py`).
- Does not open a database session in this slice.
- Does not register POST / PUT / PATCH / DELETE routes in this slice.
