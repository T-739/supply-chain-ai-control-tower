# M0 + M1 Engineering Summary

**Workspace:** `supply-chain-ai-control-tower` (productization workspace
copied from the final course baseline `supply-chain-twin-D3_pathc`).
**Status:** M0 and M1 complete. **M2 has not been started.** This is a
documentation-only summary; no code, B5, research, or data files were
modified to produce it.

For binding rules see `PRODUCTIZATION_BOUNDARY.md`. For per-path
ownership see `FILE_OWNERSHIP_MAP.md`. For the milestone-by-milestone
acceptance contract see `PRODUCT_ACCEPTANCE_MATRIX.md`. The seven
ADR-001 … ADR-007 in `ADR/` lock the answers to the RFC §25 open
questions.

---

## 1. Current Git state

| Item | Value |
|---|---|
| Branch | `main` |
| Productization baseline tag | **`productization-baseline-from-b5`** at `fc06d95 Add README for course submission` (the clean B5 closeout HEAD; M0 docs were committed on top of it) |
| Earlier course tag (untouched) | `b5-closeout-baseline` at `a0c2492 B5 closeout baseline` |
| M0 commit | `19ef159 docs: add productization M0 guardrails` (recon report, boundary, ownership map, acceptance matrix, prompt template, ADR-001 … ADR-007, plus the canonical `docs/` copy of the RFC + Roadmap) |
| M1 commits (in order) | `134c5dd feat: add operations API skeleton` (M1.1 / M1.2) → `2fa12cd feat: add operations DB settings and Alembic scaffold` (M1.3 / M1.4) → `601e93c feat: add operations identity and initial ops tables` (M1.5 / M1.6, including the field-mapping doc) → `084ee86 feat: add deterministic operations demo seed` (M1.7) → `52a4b6b feat: add operations API compose services` (M1.8) → `c5c708d test: add live operations infra validation` (M1.9; HEAD) |
| Working tree | Clean against HEAD (`git status --short` empty before this doc was written). |
| **Alembic head** | **`0003_initial_ops_tables`** (chain `<base> → 0001_baseline → 0002_identity_tables → 0003_initial_ops_tables`). |

---

## 2. What M0 delivered

M0 was documentation-only and produced the productization guardrails
that every later coding slice cites.

| Artifact | Path | Role |
|---|---|---|
| Code reconnaissance | [docs/product/CODE_RECON_REPORT.md](CODE_RECON_REPORT.md) | Frozen factual snapshot of the repo at M0 (B5 layout, research core layout, dependency files, Docker compose, RFC + Roadmap presence) plus the ordered M0.1 baseline-tag procedure. |
| Boundary doc | [docs/product/PRODUCTIZATION_BOUNDARY.md](PRODUCTIZATION_BOUNDARY.md) | Hard rules: B5 stays GET-only, write path lives in `backend_ops/`, Operator UI lives in `frontend_ops/`, L1 research core (`data/cases/`, `evaluation.py`, `action_code_mapper.py`, the `src/` mirrors) is isolated from Path P runtime, Postgres is operations store, bundle is evidence package, ObservedOutcome is not OracleTruth, audit is append-only. |
| File ownership map | [docs/product/FILE_OWNERSHIP_MAP.md](FILE_OWNERSHIP_MAP.md) | Five-category classification (A allowed-for-M0 docs, B future product-write, C existing B5 read-only, D research/runtime read-only, E forbidden / L1) with a per-path lookup table and a "most-restrictive-wins" rule. |
| Acceptance matrix | [docs/product/PRODUCT_ACCEPTANCE_MATRIX.md](PRODUCT_ACCEPTANCE_MATRIX.md) | Per-milestone goal / deliverables / required tests / forbidden changes / exit criteria for M0 → M8; five-truth-types acceptance table; RFC §10.4 field-mapping requirement; cross-cutting invariant test list; M1 entry gate. |
| Claude prompt template | [docs/product/CLAUDE_CODE_PROMPT_TEMPLATE.md](CLAUDE_CODE_PROMPT_TEMPLATE.md) | Required prompt format for every coding slice (Context, Source of truth, Slice ID, Task, Files to read first, Allowed / Forbidden files, Required implementation details, Tests to run, Acceptance criteria, Stop conditions, Final response format) plus 12 standing rules. |
| ADRs | [docs/product/ADR/](ADR/) | **ADR-001** Workspace strategy (work in the copied workspace; baseline tag on the clean B5 HEAD before any M0 commit). **ADR-002** Operator Console app strategy (separate `frontend_ops/`, never modify `frontend/`). **ADR-003** DB layer (SQLAlchemy 2.0 + Alembic + separate Pydantic schemas; no SQLModel). **ADR-004** Event append strategy (append-only events; `POST /ops/incidents` may create an initial event; `POST /ops/incidents/{id}/events` appends). **ADR-005** Demo identity (seeded users + `X-Demo-User-Email` header; no OAuth/sessions in v0.1). **ADR-006** Recommendation strategy (rules-first kernel under `backend_ops/`, no Path B/C runtime in Path P during M1–M3). **ADR-007** Demo incident strategy (stockout-first; carrier delay deferred; revises RFC §16.3 demo emphasis). |

**RFC vs Roadmap hierarchy** (locked by M0.2):

- **RFC** owns *what* to build — field semantics, API boundaries,
  truth semantics, invariants, B5 read-only rule, L1 isolation,
  Postgres-vs-bundle separation.
- **Roadmap v1.1** owns *how / when* to build — milestone order, slice
  size, prompt format, test rollout cadence.
- If the two conflict, RFC governs spec, Roadmap governs sequencing;
  if they cannot be reconciled, the slice stops and the human is
  asked. ADRs may resolve RFC §25 open questions but may not
  contradict locked RFC decisions.

---

## 3. What M1 delivered, by slice

### M1.1 / M1.2 — Operations API skeleton + dependency surface (`134c5dd`)

- New `backend_ops/` package: `__init__.py`, `app/main.py` exposing a
  FastAPI app at `backend_ops.app.main:app` via a `create_app()`
  factory, `app/api/health.py` (the only route), `app/core/config.py`
  with the `HealthInfo` Pydantic model, `tests/test_health.py`.
- `backend_ops/requirements.txt` pinning `fastapi`, `uvicorn`,
  `pydantic`, `sqlalchemy`, `alembic`, `psycopg[binary]`, `pytest`,
  `httpx`. SQLAlchemy / Alembic / psycopg are pinned now even though
  M1.1 only ships `GET /ops/health`, so M1.4 / M1.6 do not need a
  follow-up dep PR (per ADR-003 consequences).
- `GET /ops/health` returns the deterministic payload
  `{"service":"operations_api","status":"ok","database":"not_configured","version":"0.1.0"}`.
  No clock, UUID, or IO in the route.
- Per-service requirements file (no top-level `pyproject.toml` —
  decision deferred per ADR-003).

### M1.3 / M1.4 — DB settings + Alembic scaffold (`2fa12cd`)

- New `backend_ops/app/core/settings.py`: `Settings` Pydantic v2 model
  with `database_url: str | None`, `api_env: str`, derived
  `database_status` ∈ {`"configured"`, `"not_configured"`}.
  `get_settings()` reads `OPS_DATABASE_URL` and `OPS_API_ENV` from the
  environment, no caching, no implicit defaults, no DB IO.
- Health route now reads `Settings.database_status` so the response's
  `database` field reflects whether the env var is set.
- `backend_ops/alembic.ini` (`script_location = %(here)s/alembic`,
  `prepend_sys_path = %(here)s/..` — the `%(here)s/..` form was
  finalized in M1.9 after the M1.4 `..` literal proved CWD-dependent),
  blank `sqlalchemy.url`.
- `backend_ops/alembic/env.py` reads `OPS_DATABASE_URL` at run time and
  raises a helpful `RuntimeError` if missing; M1.4 shipped with
  `target_metadata = None` (replaced by `Base.metadata` in M1.5).
- `backend_ops/alembic/versions/0001_baseline.py` — no-op baseline.
- `backend_ops/.env.example` with placeholder `OPS_DATABASE_URL` and
  `OPS_API_ENV`.

### M1.5 / M1.6 — Identity + initial operations tables (`601e93c`)

- `backend_ops/app/db/base.py` — SQLAlchemy 2.0 typed `DeclarativeBase`.
- `backend_ops/app/models/identity.py` — `Organization`, `Role`,
  `User`. `users.email` unique, `users.is_active` carries both Python
  `default=True` and `server_default=text("true")`.
- `backend_ops/app/models/operations.py` — `Incident`, `Event`,
  `AuditLog`, `HumanDecision`. Status / source / actor / decision /
  selected-action enums enforced by named CHECK constraints. Indexes
  on common query columns. JSON payloads stored as PostgreSQL `JSONB`.
- `backend_ops/app/models/__init__.py` re-exports every model so
  importing the package populates `Base.metadata`.
- **All four FKs from operations children to `incidents.id` use
  `ON DELETE RESTRICT`** (review fix), and the
  `Incident.events / .audit_logs / .human_decisions` ORM relationships
  do **not** include `delete` / `delete-orphan` cascade. Operational
  evidence is append-only and may not be silently dropped by either DB
  cascade or ORM relationship manipulation.
- Pydantic v2 read schemas under `backend_ops/app/schemas/`
  (`OrganizationRead`, `RoleRead`, `UserRead`, `IncidentRead`,
  `EventRead`, `AuditLogRead`, `HumanDecisionRead`) kept independent
  of SQLAlchemy models per ADR-003. `Literal[…]` enums mirror the DB
  CHECK constraints. `email` is plain `str` to avoid pulling in
  `email-validator` for v0.1.
- `backend_ops/alembic/env.py` updated: `target_metadata = Base.metadata`.
- `backend_ops/alembic/versions/0002_identity_tables.py` (`down_revision = 0001_baseline`)
  creates `organizations`, `roles`, `users` (with `is_active`
  `server_default=true`).
- `backend_ops/alembic/versions/0003_initial_ops_tables.py`
  (`down_revision = 0002_identity_tables`) creates `incidents`,
  `events`, `audit_logs`, `human_decisions` with `RESTRICT` FKs.
- [docs/product/M1_5_M1_6_FIELD_MAPPING.md](M1_5_M1_6_FIELD_MAPPING.md)
  delivers the RFC §10.4 mapping for every column added; only one
  field beyond §10.4 (`human_decisions.role` snapshot from RFC §6.4
  `HumanSignedDecision`) is documented with rationale.

### M1.7 — Deterministic stockout demo seed (`084ee86`)

- `backend_ops/app/db/session.py` — `create_engine_from_url`,
  `create_session_factory`, `session_scope` context manager. **No
  engine at module import time**; non-empty URL required.
- `backend_ops/app/seed/demo_seed.py` — pure data + thin
  `seed_database(session)` wrapper. Module-level constants
  `DEMO_ORGANIZATION`, `DEMO_ROLES`, `DEMO_USERS`,
  `DEMO_STOCKOUT_INCIDENTS`. `build_seed_objects()` returns a
  `SeedObjects` dataclass holding fresh SQLAlchemy instances.
  `seed_database(session)` writes via `session.merge()` so re-runs
  upsert without duplicating; returns a count summary keyed by table
  name. Fixed seed timestamps make `created_at` / `updated_at`
  deterministic across re-runs.
- `backend_ops/scripts/seed_demo.py` — CLI:
  `python3 -m backend_ops.scripts.seed_demo`. Exits 2 with a helpful
  stderr if `OPS_DATABASE_URL` is missing; otherwise opens
  `session_scope`, calls `seed_database`, prints upsert counts.

### M1.8 — Docker Compose: Postgres + operations_api (`52a4b6b`)

- `backend_ops/Dockerfile` — `python:3.12-slim`, COPY whitelist
  bundles only `backend_ops/`, `EXPOSE 8002`, runs as non-root uid
  10002, `CMD ["uvicorn","backend_ops.app.main:app","--host","0.0.0.0","--port","8002"]`.
  No alembic auto-run, no seed auto-run, no B5 / `src` / `data` /
  `bundles` / `frontend` content.
- `docker-compose.yml` modified **additively**: adds `postgres`
  (`postgres:16-alpine`, port 5432, `pg_isready` healthcheck, named
  volume `control_tower_pgdata`) and `operations_api` (port 8002,
  env `OPS_API_ENV=local` + `OPS_DATABASE_URL=postgresql+psycopg://control_tower:control_tower@postgres:5432/control_tower`,
  `depends_on: postgres condition: service_healthy`). Existing
  `backend` (B5 BFF on 8001 with read-only bundles mount) and
  `frontend` (B5 on 3000) blocks unchanged. New top-level `volumes:
  control_tower_pgdata:` declaration.
- `backend_ops/README.md` Compose section + caveat block (migrations
  not auto-run, seed not auto-run, `down -v` wipes the volume).

### M1.9 — Live infrastructure validation (`c5c708d`)

- `backend_ops/tests/test_live_db_infra.py` — five gated live-DB
  tests opting in via `OPS_RUN_LIVE_DB_TESTS=1` and
  `OPS_DATABASE_URL`; module-level `pytest.skip(allow_module_level=True)`
  when either is unset. Tests cover live alembic
  `downgrade base` + `upgrade head`, seed-twice idempotency with the
  expected per-table counts, ADR-005 email set, ADR-007 stockout-only
  + walkthrough id, and every-incident-has-event-and-audit.
- `backend_ops/alembic.ini` `prepend_sys_path` fix: switched from `..`
  (verbatim, CWD-relative; only worked from inside `backend_ops/`) to
  `%(here)s/..` (anchored to the `.ini` location, works from any
  CWD).
- `backend_ops/README.md` updated with the M1.9 resume sequence and
  the health-response contract table.
- Live commands actually executed: `docker compose up -d postgres` →
  postgres healthy on `localhost:5432` → `alembic upgrade head` →
  `pytest backend_ops/tests/test_live_db_infra.py -v` (5 passed in
  ~8.5 s) → `docker compose up --build -d operations_api` → `curl
  http://localhost:8002/ops/health` returned the expected
  `database:"configured"` payload → `docker compose down` (named
  volume preserved).

---

## 4. Current `backend_ops/` architecture

```text
backend_ops/
  README.md
  requirements.txt              # pinned fastapi, uvicorn, pydantic, sqlalchemy,
                                #   alembic, psycopg[binary], pytest, httpx
  Dockerfile                    # python:3.12-slim, copies only backend_ops/
  .env.example                  # placeholder OPS_DATABASE_URL + OPS_API_ENV
  __init__.py
  alembic.ini                   # script_location = %(here)s/alembic
                                # prepend_sys_path = %(here)s/..  (M1.9 fix)
                                # blank sqlalchemy.url (env-driven)
  alembic/
    env.py                      # imports models for Base.metadata; reads OPS_DATABASE_URL
    script.py.mako              # standard alembic template
    versions/
      0001_baseline.py          # no-op
      0002_identity_tables.py   # organizations, roles, users
      0003_initial_ops_tables.py# incidents, events, audit_logs, human_decisions
  app/
    main.py                     # create_app() + module-level `app`
    api/
      health.py                 # APIRouter exposing GET /ops/health
    core/
      config.py                 # SERVICE_NAME, SERVICE_VERSION, HealthInfo
      settings.py               # Settings + get_settings(); reads OPS_DATABASE_URL
    db/
      base.py                   # DeclarativeBase
      session.py                # create_engine_from_url, session_scope (no import-time engine)
    models/
      __init__.py               # re-exports + populates Base.metadata
      identity.py               # Organization, Role, User
      operations.py             # Incident, Event, AuditLog, HumanDecision (+CHECKs, indexes)
    schemas/
      identity.py               # OrganizationRead, RoleRead, UserRead
      operations.py             # IncidentRead, EventRead, AuditLogRead, HumanDecisionRead
    seed/
      demo_seed.py              # DEMO_* constants + build_seed_objects + seed_database
  scripts/
    seed_demo.py                # CLI: python3 -m backend_ops.scripts.seed_demo
  tests/
    test_alembic_revisions.py   # chain + content + RESTRICT FK + is_active server_default
    test_alembic_scaffold.py    # ini config, env.py shape, baseline emptiness
    test_compose_config.py      # docker-compose.yml + Dockerfile static checks
    test_db_session.py          # no-engine-at-import, missing URL raises, CLI exit 2
    test_health.py              # payload shape, no write routes, route registered
    test_live_db_infra.py       # gated by OPS_RUN_LIVE_DB_TESTS=1
    test_models.py              # registry shape, columns, CHECKs, indexes,
                                # incident-child RESTRICT, no-cascade-delete
    test_runtime_boundary.py    # AST scan: no forbidden imports, no data/cases path
    test_schemas.py             # field shape, schemas don't import models or sqlalchemy
    test_seed_data.py           # ADR-005 / ADR-007 shape, deterministic IDs, merge contract
    test_seed_script_boundary.py# AST scan over seed module + CLI; no extra routes
    test_settings.py            # env-driven, no DB IO, no hardcoded URL
```

The FastAPI app exposes exactly one route: `GET /ops/health`. The DB
session helper is offline tooling (used by the seed CLI and the live
tests); the M1 request path does not open a session.

---

## 5. Current database schema

Created by `0002_identity_tables.py` and `0003_initial_ops_tables.py`.
String(64) primary keys (application-generated IDs), `DateTime(timezone=True)`
timestamps with `server_default=CURRENT_TIMESTAMP`. JSON columns use
PostgreSQL `JSONB`. All FKs that target an incident use **`ON DELETE
RESTRICT`** because the children are operational evidence.

| Table | Key columns (NOT NULL unless stated) | Constraints |
|---|---|---|
| **organizations** | `id` PK, `name` UNIQUE, `created_at` | unique name |
| **roles** | `id` PK, `name` UNIQUE, `description` (NULL), `created_at` | unique name |
| **users** | `id` PK, `organization_id` FK→`organizations.id` (RESTRICT), `role_id` FK→`roles.id` (RESTRICT), `email` UNIQUE, `display_name`, `is_active` (default `TRUE`, server_default `true`), `created_at` | unique email; org and role indexed |
| **incidents** | `id` PK, `organization_id` FK→`organizations.id` (RESTRICT), `network_id` (NULL — forward ref to M6 `supply_networks`, no FK in M1), `title`, `incident_type`, `severity`, `status`, `created_at`, `updated_at`, `sla_deadline_at` (NULL) | `CHECK status IN (OPEN, WAITING_HUMAN, ACTION_SUBMITTED, RESOLVED, CLOSED)`; indexes on status, organization_id, incident_type |
| **events** | `id` PK, `incident_id` FK→`incidents.id` (RESTRICT), `event_type`, `source_type`, `payload_json` JSONB (NULL), `received_at` | `CHECK source_type IN (CSV, WEBHOOK, MANUAL, MOCK_CONNECTOR)`; indexes on incident_id, event_type |
| **audit_logs** | `id` PK, `incident_id` FK→`incidents.id` (RESTRICT), `actor_type`, `actor_id` (NULL), `event_name`, `before_json` JSONB (NULL), `after_json` JSONB (NULL), `created_at` | `CHECK actor_type IN (SYSTEM, USER, CONNECTOR)`; indexes on incident_id, created_at. **DB-level append-only trigger is M2.10**, not yet present. |
| **human_decisions** | `id` PK, `incident_id` FK→`incidents.id` (RESTRICT), `user_id` FK→`users.id` (RESTRICT), `role` (snapshot from RFC §6.4), `decision_type`, `selected_action_type` (NULL), `rationale` TEXT (NULL — service layer enforces non-empty for REJECT/OVERRIDE in M2.7), `signed_at` | `CHECK decision_type IN (APPROVE, REJECT, OVERRIDE, REQUEST_MORE_INFO)`; `CHECK selected_action_type IS NULL OR IN (EXPEDITE, TRANSFER, COMPENSATE, NO_ACTION)`; indexes on incident_id, user_id |

**Not yet created (forbidden in M1; arrive in later milestones):**
`recommendations`, `policy_decisions` (M3); `action_attempts`,
`observed_outcomes` (M5); `evidence_exports` (M7); `prompt_versions`,
`llm_call_logs` (M3.9 / M3.10); `supply_networks`, `suppliers`,
`warehouses`, `carriers`, `customer_zones`, `inventory`, `cost_policies`,
`sla_policies` (M6.1). Both `test_models.py` and
`test_alembic_revisions.py` carry parametrized "no future tables"
checks over all 15 names.

---

## 6. Current seed dataset

Defined in `backend_ops/app/seed/demo_seed.py`; loaded by
`python3 -m backend_ops.scripts.seed_demo` against a live Postgres.

| Group | Count | IDs / values |
|---|---|---|
| Organization | 1 | `org_demo_control_tower` ("Demo Control Tower Org") |
| Roles | 3 | `role_ops_manager` (`OPS_MANAGER`), `role_approver` (`APPROVER`), `role_admin` (`ADMIN`) |
| Users (ADR-005) | 3 | `user_ops_manager` (`ops_manager@example.com`), `user_approver` (`approver@example.com`), `user_admin` (`admin@example.com`) — all assigned to the demo org |
| Stockout incidents (ADR-007) | 6 | `inc_stockout_001` LOW/OPEN, `inc_stockout_002` MEDIUM/OPEN, `inc_stockout_003` HIGH/OPEN+SLA, `inc_stockout_004` MEDIUM/OPEN, `inc_stockout_005` HIGH/OPEN+SLA, `inc_stockout_walkthrough_001` HIGH/WAITING_HUMAN+SLA |
| Initial events | 6 | One `evt_<incident>_initial` per incident, `event_type="stockout.detected"`, `source_type` ∈ {`MANUAL`, `MOCK_CONNECTOR`}, synthetic stockout payload (sku, requested / available qty, warehouse_id, customer_zone, order_id, sla_hours_remaining) |
| Audit logs | 6 | One `aud_<incident>_seeded` per incident, `actor_type="SYSTEM"`, `actor_id="seed_demo"`, `event_name="incident.seeded"`, `before_json=NULL`, minimal `after_json` snapshot |
| Human decisions | **0** | Intentionally empty in M1 — left for the M2.7 service slice |

**Idempotency.** `seed_database()` writes every row via
`session.merge()` against deterministic primary keys. Re-running the
CLI does not insert duplicates and does not delete or truncate any
table; it simply re-applies the canonical seed values to the same
rows. Fixed seed timestamps mean `created_at` / `updated_at` /
`received_at` / `signed_at` stay stable across re-runs.
`test_live_seed_runs_and_is_idempotent` ran the CLI twice against
live Postgres in M1.9 and verified the row counts are identical after
each pass.

---

## 7. Current tests and validation

| Suite | How to run | Result |
|---|---|---|
| Default `backend_ops` (no Docker, no Postgres) | `python3 -m pytest backend_ops/tests` | **230 passed, 1 skipped** in ~0.7 s. The skipped test is `test_live_db_infra.py` correctly opting out via the env-var gate. |
| With live tests opted in | `OPS_RUN_LIVE_DB_TESTS=1 OPS_DATABASE_URL=postgresql+psycopg://control_tower:control_tower@localhost:5432/control_tower python3 -m pytest backend_ops/tests` | **235 passed** in ~8.5 s (the extra 5 are the live-DB tests). Requires Docker Compose `postgres` running. |
| B5 GET-only route scan | `python3 -m pytest backend/tests/test_route_scan_get_only.py` | **2 passed**. Structural enforcement that no `POST` / `PUT` / `PATCH` / `DELETE` exists on the B5 BFF. Must remain green at every milestone. |
| Alembic head | `alembic -c backend_ops/alembic.ini heads` | `0003_initial_ops_tables (head)` |
| Live alembic rebuild | `alembic -c backend_ops/alembic.ini downgrade base && alembic -c backend_ops/alembic.ini upgrade head` (with `OPS_DATABASE_URL` set) | Succeeds; alembic_version row reports `0003_initial_ops_tables`. |
| Docker Compose smoke | `docker compose up --build -d postgres operations_api` then `curl http://localhost:8002/ops/health` | Container starts; health endpoint returns `{"service":"operations_api","status":"ok","database":"configured","version":"0.1.0"}` |

---

## 8. Protected boundaries still in force

These are restated and continuously enforced by the test suites; no
M1 slice softened any of them.

- **B5 backend (`backend/`) remains GET-only.** No write methods
  registered; structural guard `backend/tests/test_route_scan_get_only.py`
  green throughout M0 → M1.9.
- **B5 frontend (`frontend/`) remains the read-only Evidence
  Console.** Not modified in any product slice; consumes only the B5
  BFF.
- **`backend_ops/` is the only write-enabled future path.** All future
  product writes (M2 incidents / events / human decisions onward) live
  here.
- **Path P runtime is decoupled from the L1 research core.**
  `backend_ops/app/**/*.py` and the seed code do not import or open
  any path under `data/cases/`, `evaluation.py`, `src/evaluation.py`,
  `action_code_mapper.py`, or `src/action_code_mapper.py`.
  AST-checked by `tests/test_runtime_boundary.py` and
  `tests/test_seed_script_boundary.py`. The Dockerfile COPY whitelist
  also physically prevents these paths from entering the
  `operations_api` image.
- **`data/cases/`, `evaluation.py`, `action_code_mapper.py` are
  protected.** Read-only for the productization workspace forever.
- **Postgres is the operations store; bundles are the evidence
  package.** Postgres holds incidents / events / audit / human
  decisions; the existing `bundles/` is unchanged and remains
  read-only mounted into the B5 BFF. The M7 evidence exporter (not
  yet present) will produce **new** bundle directories from the
  operations DB without touching showcase bundles.
- **`ObservedOutcome` must not become `OracleTruth` automatically.**
  No code path promotes production outcomes into `data/cases/`. The
  `observed_outcomes` table itself does not exist yet (M5).
- **Audit is append-only.** Service-layer rule today; the M2.10 DB
  trigger arrives in the M2 work and is not in the current schema.
  The current model relationships and FK ondeletes already block
  cascade-delete of audit rows when an incident is deleted (`RESTRICT`).
- **B1–B4 research extensions are reference assets**, not expanded as
  part of the product backbone work.
- **Migrations and seed are operator-driven.** Neither the FastAPI
  app nor the `operations_api` container auto-runs `alembic` or the
  seed CLI; `tests/test_compose_config.py` and the Dockerfile body
  enforce this structurally.

---

## 9. M2 readiness

- **M1 is complete.** All M1 slices (M1.1 → M1.9) have landed on
  `main`; the working tree is clean; the live infrastructure has
  been validated end-to-end on this machine.
- **M2 should begin with the Incident Store + Audit Backbone**, per
  Roadmap §5 / `PRODUCT_ACCEPTANCE_MATRIX.md` §2 (M2). The first M2
  slice should be the **repository / service layer** (M2.1), **not**
  any UI or any business endpoint. UI work belongs to M4
  (`frontend_ops/`) and only after M2 / M3 stand up.
- **No M2 code has been started.** No `backend_ops/app/repositories/`,
  no `backend_ops/app/services/`, no `POST /ops/incidents` route, no
  `0004_*.py` Alembic revision, no audit trigger.
- **First M2 constraints (binding):**
  - **No B5 modification.** The B5 GET-only route scan must stay
    green; bundles mount stays read-only.
  - **No `POST` / `PUT` / `PATCH` / `DELETE` on `backend/`.** All
    write paths land in `backend_ops/`.
  - **All writes go through `backend_ops/`** services + repositories,
    never directly via the route handler or via raw SQL.
  - **Every future write must append to `audit_logs`** (one row per
    business write, transactionally with the write). M2.10 will add
    a DB trigger that rejects `UPDATE` / `DELETE` on `audit_logs`.
  - **No L1 read or import** from any new M2 module.
  - **`HUMAN_REQUIRED` cannot be bypassed** by execution code (becomes
    relevant once M5 lands; the rule is set now so M2 routing
    decisions respect it).
  - **Prior `human_decisions` rows are immutable** at the service
    layer; new decisions append a new row.
- **M0 housekeeping is closed.** The baseline tag
  `productization-baseline-from-b5` is in place; the M0 docs are
  committed on top of it; the previous root-duplicate RFC issue does
  not appear in `git status`.

---

## 10. Known notes / caveats

- **Live DB tests require Docker + opt-in env vars.** Set
  `OPS_RUN_LIVE_DB_TESTS=1` *and* `OPS_DATABASE_URL=postgresql+psycopg://control_tower:control_tower@localhost:5432/control_tower`,
  with `docker compose up -d postgres` running. Without both env vars
  the live test file is skipped and the default 230-test suite runs
  in under a second.
- **Local Python must install `backend_ops/requirements.txt`** for
  `psycopg` (and SQLAlchemy / Alembic). A fresh dev environment
  without `psycopg` will see `ModuleNotFoundError: No module named
  'psycopg'` from `alembic/env.py` when running migrations
  host-side. The container path is unaffected — the Dockerfile RUN
  step installs the same `requirements.txt`.
- **Migrations are operator-driven, not app-startup-driven.** Neither
  the FastAPI app nor the `operations_api` Compose service runs
  `alembic upgrade` automatically. Apply migrations explicitly with
  `alembic -c backend_ops/alembic.ini upgrade head`. Same for the
  seed: `python3 -m backend_ops.scripts.seed_demo`.
- **Health route never opens a real DB connection in M1.** It reads
  the settings module to report `database: "configured"` whenever
  `OPS_DATABASE_URL` is set, and `"not_configured"` when it is unset.
  The first DB-touching code path is the gated live-DB suite. The
  health-response contract table in `backend_ops/README.md` summarizes
  the three cases (bare uvicorn no env, bare uvicorn with env,
  Compose).
- **`docker compose down` keeps the named volume `control_tower_pgdata`.**
  Use `docker compose down -v` only when intentionally wiping the
  Postgres data; the seed CLI is idempotent and can rebuild the demo
  dataset, but the volume preservation is the safer default.
- **Alembic config quirk fixed in M1.9.** The original
  `prepend_sys_path = ..` was applied verbatim and was therefore
  CWD-dependent; switching to `prepend_sys_path = %(here)s/..`
  anchors the entry to the `.ini` location and lets `alembic` run
  from any CWD. No migration content changed.
- **Pydantic `EmailStr` deferred.** `users.email` and
  `UserRead.email` are plain `str` so we don't pull `email-validator`
  into the v0.1 dep set. Real email validation belongs in the M2.7
  human-decision service slice if it is needed.
