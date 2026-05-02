# backend_ops/ — Operations API (Path P)

The write-enabled Operations API for the Supply Chain AI Control Tower
productization. This is **not** the B5 Evidence BFF; that lives in
`backend/` and remains GET-only. See
`docs/product/PRODUCTIZATION_BOUNDARY.md` for the full rule sheet.

## Current status through M1.9

The package is the local infrastructure foundation for the Operations
API. As of M1.9 it ships:

- **FastAPI app** at `backend_ops.app.main:app` with the M1 surface:
  **`GET /ops/health` only**. No write routes, no business endpoints
  yet — those arrive in M2.
- **Settings** under `backend_ops/app/core/` reading `OPS_DATABASE_URL`
  and `OPS_API_ENV` from the environment with no implicit defaults.
- **SQLAlchemy 2.0 typed declarative models** (`backend_ops/app/db/`,
  `backend_ops/app/models/`) for the M1.5 identity tables
  (`organizations`, `roles`, `users`) and the M1.6 initial operations
  tables (`incidents`, `events`, `audit_logs`, `human_decisions`).
- **Alembic migrations** through head **`0003_initial_ops_tables`**
  (`backend_ops/alembic/`). The `0001_baseline` revision stays a
  no-op; `0002` and `0003` create the M1.5 / M1.6 schema. Migrations
  are operator-driven — never auto-run by the app or container.
- **Pydantic v2 read schemas** under `backend_ops/app/schemas/` kept
  independent of SQLAlchemy models per ADR-003.
- **Deterministic stockout seed** (`backend_ops/app/seed/demo_seed.py`)
  with a CLI at `backend_ops/scripts/seed_demo.py` — six stockout
  incidents (one walkthrough, ADR-007) plus the three ADR-005 seeded
  users. Idempotent via `session.merge()` on stable PKs.
- **DB session helper** at `backend_ops/app/db/session.py` — no engine
  at import time, no implicit URL default.
- **Docker Compose** support via `backend_ops/Dockerfile` plus the
  additive `postgres` and `operations_api` services in
  `docker-compose.yml`. The B5 stack is unchanged.
- **Gated live-DB infrastructure tests**
  (`backend_ops/tests/test_live_db_infra.py`) covering live alembic
  rebuild, seed-twice idempotency, ADR-005 / ADR-007 contracts, and
  every-incident-has-event-and-audit. Skipped unless
  `OPS_RUN_LIVE_DB_TESTS=1` is set.

What is **not** here yet (intentional, scoped to later milestones):
business write routes (M2), repositories / services (M2), audit
append-only DB trigger (M2.10), recommendation kernel (M3), Operator
Console (M4), action / outcome (M5), configurable twin (M6), evidence
exporter (M7).

## Layout

```text
backend_ops/
  README.md
  requirements.txt
  Dockerfile
  .env.example
  __init__.py
  alembic.ini
  alembic/
    env.py
    script.py.mako
    versions/
      0001_baseline.py
      0002_identity_tables.py
      0003_initial_ops_tables.py
  app/
    __init__.py
    main.py                # FastAPI app factory + module-level `app`
    api/
      __init__.py
      health.py            # GET /ops/health
    core/
      __init__.py
      config.py            # service constants + HealthInfo schema
      settings.py          # OPS_DATABASE_URL / OPS_API_ENV settings
    db/
      __init__.py
      base.py              # SQLAlchemy 2.0 DeclarativeBase
      session.py           # engine + session_scope helpers
    models/
      __init__.py          # registers identity + operations on Base.metadata
      identity.py          # organizations, roles, users
      operations.py        # incidents, events, audit_logs, human_decisions
    schemas/
      __init__.py
      identity.py          # OrganizationRead / RoleRead / UserRead
      operations.py        # IncidentRead / EventRead / AuditLogRead / HumanDecisionRead
    seed/
      __init__.py
      demo_seed.py         # deterministic stockout seed (ADR-005 + ADR-007)
  scripts/
    __init__.py
    seed_demo.py           # CLI: python3 -m backend_ops.scripts.seed_demo
  tests/
    __init__.py
    test_alembic_revisions.py
    test_alembic_scaffold.py
    test_compose_config.py
    test_db_session.py
    test_health.py
    test_live_db_infra.py  # gated behind OPS_RUN_LIVE_DB_TESTS=1
    test_models.py
    test_runtime_boundary.py
    test_schemas.py
    test_seed_data.py
    test_seed_script_boundary.py
    test_settings.py
```

## Local run

### Option A — bare uvicorn (no Postgres)

This is the lightest way to confirm the FastAPI app works. With
`OPS_DATABASE_URL` **unset**, the health route reports
`"database": "not_configured"` — it does not try to open a connection.

```bash
pip install -r backend_ops/requirements.txt
uvicorn backend_ops.app.main:app --port 8002
curl http://localhost:8002/ops/health
# => {"service":"operations_api","status":"ok","database":"not_configured","version":"0.1.0"}
```

If you want this bare-uvicorn run to report `"database": "configured"`,
export `OPS_DATABASE_URL` before launching. The endpoint reflects only
whether the env var is set — it never opens a real DB connection in
M1.

### Option B — Docker Compose (M1.8)

The repo's `docker-compose.yml` adds two **additive** services next to
the existing B5 stack: `postgres` (PostgreSQL 16-alpine, port 5432) and
`operations_api` (this FastAPI app, port 8002). The B5 services
(`backend` on 8001, `frontend` on 3000, `bundles/` mounted read-only)
are unchanged.

```bash
# Bring up just the Operations API + its Postgres (leaves B5 alone):
docker compose up --build postgres operations_api

# Or bring up everything together:
docker compose up --build

# Smoke-test:
curl http://localhost:8002/ops/health
# => {"service":"operations_api","status":"ok","database":"configured","version":"0.1.0"}
```

**Important caveats for M1.8:**

- **Migrations are NOT auto-run** at container startup. Apply them
  explicitly when needed:

  ```bash
  OPS_DATABASE_URL='postgresql+psycopg://control_tower:control_tower@localhost:5432/control_tower' \
    alembic -c backend_ops/alembic.ini upgrade head
  ```
- **The seed is NOT auto-run** at container startup. Run it explicitly:

  ```bash
  OPS_DATABASE_URL='postgresql+psycopg://control_tower:control_tower@localhost:5432/control_tower' \
    python3 -m backend_ops.scripts.seed_demo
  ```
- The `health` endpoint reports `"database": "configured"` whenever the
  env var is set; it does not actually open a DB connection. The first
  real DB-touching test arrives in **M1.9** (live migration rebuild +
  seed-runs-clean check).
- The Postgres data lives in the named volume `control_tower_pgdata`.
  `docker compose down` keeps the data; `docker compose down -v` wipes
  it.

**Health-response contract:**

| Run mode | `OPS_DATABASE_URL` | `database` field |
|---|---|---|
| Option A (bare uvicorn, no env var) | unset | `"not_configured"` |
| Option A (bare uvicorn, env var exported) | set | `"configured"` |
| Option B (`docker compose up operations_api`) | set by Compose | `"configured"` |

The `health` route does not open a real DB connection in M1; it only
reads the settings module to report whether the env var is present.
The first DB-touching code path is the gated live-DB suite below.

The B5 stack continues to run on ports 3000 (frontend) and 8001 (BFF).
`backend_ops/` deliberately uses a different port (8002) to avoid any
collision and to keep the two stacks visibly separate in a local demo.

## Tests

### Default (no Docker, no Postgres required)

```bash
python3 -m pytest backend_ops/tests
python3 -m pytest backend/tests/test_route_scan_get_only.py
```

The default suite is in-process: it covers the FastAPI app, settings,
the SQLAlchemy model registry, the Pydantic schemas, the Alembic
revision tree (without a DB), the seed shape, the boundary checks, and
the static compose / Dockerfile config. The B5 GET-only guard MUST
stay green at every milestone.

### M1.9 — Live DB infrastructure tests (requires Docker)

`backend_ops/tests/test_live_db_infra.py` exercises the full Postgres
+ Alembic + seed pipeline. It is **gated behind two env vars** so the
default suite stays portable:

- `OPS_RUN_LIVE_DB_TESTS=1` — explicit opt-in
- `OPS_DATABASE_URL=postgresql+psycopg://control_tower:control_tower@localhost:5432/control_tower`

If either is unset, every test in that file is **skipped** with a
clear message. Resume sequence:

```bash
# 1. Start Postgres only (leaves B5 alone)
docker compose up -d postgres
docker compose ps          # wait until postgres is "healthy"

# 2. Point the host-side test runner at it
export OPS_DATABASE_URL='postgresql+psycopg://control_tower:control_tower@localhost:5432/control_tower'
export OPS_RUN_LIVE_DB_TESTS=1

# 3. Apply migrations against the live DB
alembic -c backend_ops/alembic.ini upgrade head

# 4. Seed the deterministic demo dataset
python3 -m backend_ops.scripts.seed_demo

# 5. Run the gated live-DB tests
python3 -m pytest backend_ops/tests/test_live_db_infra.py -v

# 6. Optional: build & run the operations_api container and smoke-test
docker compose up --build -d operations_api
curl http://localhost:8002/ops/health
# => {"service":"operations_api","status":"ok","database":"configured","version":"0.1.0"}

# 7. Cleanup (KEEPS Postgres data — the named volume `control_tower_pgdata`)
docker compose down
# Use `docker compose down -v` ONLY if you want to wipe the DB volume.
```

The live tests do their own `alembic downgrade base` + `upgrade head`
between cases, so they never assume the developer's DB starts empty.
Migrations and seed are still NOT auto-run from the FastAPI app or
from the `operations_api` container's startup — that boundary is
preserved by `backend_ops/tests/test_compose_config.py`.

## Boundaries this package obeys

- Does not import from `backend/` (the B5 BFF), `src/`, repo-root
  `scripts/`, `tools/bundler/`, or `data/`. AST-checked by
  `tests/test_runtime_boundary.py` and `tests/test_seed_script_boundary.py`.
- Does not read or import the L1 research core (`data/cases/`,
  `evaluation.py`, `src/evaluation.py`, `action_code_mapper.py`,
  `src/action_code_mapper.py`).
- Database sessions are created **only** through
  `backend_ops/app/db/session.py` and only by offline tooling (the
  M1.7 seed CLI, the M1.9 live-DB tests, and future M2+ services).
  No engine is created at module import time and the FastAPI request
  path does not open a session in M1.
- Does not register `POST` / `PUT` / `PATCH` / `DELETE` routes —
  enforced by `tests/test_health.py::test_no_write_routes_registered_yet`.
  Write routes belong to a later milestone (M2+).
- Migrations and the seed CLI are operator-driven; the Dockerfile and
  the `operations_api` Compose service do **not** auto-run them —
  enforced by `tests/test_compose_config.py`.
