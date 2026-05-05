# M6.1 Demo Readiness Runbook

> This runbook belongs to the **M6.0 Demo Readiness Gate** and was
> created before original M6.1 Network Tables. See
> [M6_0_DEMO_READINESS_CLOSEOUT.md](M6_0_DEMO_READINESS_CLOSEOUT.md)
> and
> [PRODUCTIZATION_ROADMAP_ADDENDUM_M6_0.md](PRODUCTIZATION_ROADMAP_ADDENDUM_M6_0.md)
> for the naming reconciliation.

**Slice:** M6.1 — Compose / Live DB / Seeded Demo Readiness Hardening.
**Status:** Local demo readiness only. **This is not a production
deployment guide.**
**Date:** 2026-05-04.
**Companion documents:**
[PRODUCTIZATION_BOUNDARY.md](PRODUCTIZATION_BOUNDARY.md),
[PRODUCT_ACCEPTANCE_MATRIX.md](PRODUCT_ACCEPTANCE_MATRIX.md),
[M5_CLOSEOUT_AUDIT.md](M5_CLOSEOUT_AUDIT.md),
[M5_BACKEND_CLOSEOUT_AUDIT.md](M5_BACKEND_CLOSEOUT_AUDIT.md),
[ADR/ADR-003-database-layer-strategy.md](ADR/ADR-003-database-layer-strategy.md),
[ADR/ADR-005-demo-identity-strategy.md](ADR/ADR-005-demo-identity-strategy.md),
[ADR/ADR-007-demo-incident-strategy.md](ADR/ADR-007-demo-incident-strategy.md).

> This runbook tells a developer with a fresh checkout how to bring
> up the supervised stockout loop end-to-end against real Postgres.
> It does not introduce new product surface; the M5 11-route `/ops`
> surface is unchanged.

---

## 1. Scope and non-scope

What this runbook covers:

- A reproducible local demo path from a fresh checkout to a green
  M5 supervised stockout loop in the Operator Console.
- Explicit migration and seed steps. **Migrations and seed are not
  auto-run by FastAPI** — they remain operator-driven CLI commands.
- The gated live-Postgres test gate
  (`OPS_RUN_LIVE_DB_TESTS=1` + `OPS_DATABASE_URL`) for both the
  pre-existing `test_live_db_infra.py` infrastructure suite and the
  new M6.1 live route smoke test.
- The expected URLs and demo identity headers an operator uses.
- Common failure modes and how to deliberately reset state.

Explicit non-scope (not changed by M6.1, do not attempt here):

- **No production auth.** v0.1 has no OAuth / SSO / passwords / sessions.
  Demo identity rides on the seeded `X-Demo-User-Email` header
  (ADR-005).
- **No real LLM provider.** No API key, no SDK import, no live model
  call. The M3.10a `llm_call_logs` table remains a placeholder.
- **No real ERP / WMS / TMS integration.** The M5.3 stockout
  simulator is the only "execution" that runs.
- **No carrier-delay support.** Carrier delay is deferred per
  ADR-007; M6.1 does not add it.
- **No new product routes.** The Operations API surface stays at the
  M5 11-route shape (see §3 below).
- **No bundle write, no evidence-export route.** That is M7
  territory.
- **No production deployment guidance.** This document is local-demo
  readiness only.

---

## 2. Truth-type and storage reminders (read before running)

These hold across every step in this runbook.

- **Postgres is the operations store.** The `backend_ops` Operations
  API persists incidents, events, recommendations, policy decisions,
  human decisions, action attempts, observed outcomes, and audit
  rows in Postgres. Resetting Postgres deliberately wipes operations
  state (see §10).
- **Bundles are evidence packages.** The `bundles/` directory and
  the read-only B5 BFF (`backend/`) surface those packages over GET
  routes only. Operations writes never touch `bundles/`.
- **`ObservedOutcome` is operational evidence and is not
  `OracleTruth`.** The M5.5 record-outcome route writes to
  `observed_outcomes` and `audit_logs` only; nothing in the
  Operations API runtime reads or writes `data/cases/`,
  `evaluation.py`, `src/evaluation.py`, `action_code_mapper.py`, or
  `src/action_code_mapper.py` (RFC §15.3 #3,
  [PRODUCTIZATION_BOUNDARY.md](PRODUCTIZATION_BOUNDARY.md) §2.4 /
  §2.7).
- **`audit_logs` is append-only at the DB layer.** The M2.10 / M3.8 /
  pre-M4 hardening triggers reject UPDATE and DELETE on `audit_logs`,
  `recommendations`, `policy_decisions`, `human_decisions`,
  `prompt_versions`, and `llm_call_logs`. Tooling that tries to
  rewrite history will fail loudly.

---

## 3. The 11 `/ops` routes the demo exercises

The Operations API surface is exactly:

| # | Method | Path |
|---|---|---|
| 1 | GET | `/ops/health` |
| 2 | POST | `/ops/incidents` |
| 3 | GET | `/ops/incidents` |
| 4 | GET | `/ops/incidents/{incident_id}` |
| 5 | POST | `/ops/incidents/{incident_id}/events` |
| 6 | POST | `/ops/incidents/{incident_id}/status-transition` |
| 7 | POST | `/ops/incidents/{incident_id}/human-decision` |
| 8 | GET | `/ops/incidents/{incident_id}/audit` |
| 9 | POST | `/ops/incidents/{incident_id}/run-recommendation` |
| 10 | POST | `/ops/incidents/{incident_id}/execute-action` |
| 11 | POST | `/ops/incidents/{incident_id}/record-outcome` |

No PUT, no PATCH, no DELETE. The B5 BFF (`backend/`) stays GET-only.

---

## 4. Prerequisites

- Python 3.12 with `pip install -r backend_ops/requirements.txt`
  (host-side, for running `alembic`, `seed_demo`, and pytest).
- Node 18+ with `npm install` inside `frontend_ops/` (only required
  if running the Operator Console outside Compose).
- Docker + Docker Compose v2 (only required if running the full
  stack via Compose).

This runbook assumes the working directory is the repository root.

---

## 5. Bring up Postgres

The simplest path is the named service in `docker-compose.yml`:

```bash
docker compose up -d postgres
```

This boots a `postgres:16-alpine` container with the
`control_tower / control_tower / control_tower` DB / user / password,
publishes `5432:5432` on the host, and mounts the named volume
`control_tower_pgdata` for persistence. The compose healthcheck
(`pg_isready`) is what the `operations_api` and live tests wait on.

If you prefer a host-side Postgres, point `OPS_DATABASE_URL` at it.
See §6 for the URL shape.

---

## 6. Set `OPS_DATABASE_URL`

The Operations API, the seed CLI, and the live tests all read the
same env var. From the host:

```bash
export OPS_DATABASE_URL='postgresql+psycopg://control_tower:control_tower@localhost:5432/control_tower'
```

Inside the compose network (only relevant when running the API as a
container) the URL points at the service hostname:
`postgresql+psycopg://control_tower:control_tower@postgres:5432/control_tower`.
The `operations_api` service in `docker-compose.yml` already sets
this correctly; you do not need to override it.

---

## 7. Run migrations explicitly

Migrations are **not** auto-run by FastAPI startup. Apply them
explicitly from the host:

```bash
alembic -c backend_ops/alembic.ini upgrade head
```

The pinned head as of M5 is `0010_action_outcomes`. The live-DB
infrastructure test (§9) re-asserts this head.

---

## 8. Seed deterministic demo data

Seeding is also operator-driven, never auto-run by FastAPI startup:

```bash
python3 -m backend_ops.scripts.seed_demo
```

The seed is idempotent (uses `session.merge`), so re-running it is
safe and produces no duplicate rows. Expected counts after a fresh
run:

| Table | Count |
|---|---|
| organizations | 1 |
| roles | 3 |
| users | 3 |
| incidents | 6 (stockout-only, ADR-007) |
| events | 6 |
| audit_logs | 6 |
| human_decisions | 0 |
| prompt_versions | 1 (M3.9b stockout-recommender prompt) |

The seed includes one full-walkthrough incident,
`inc_stockout_walkthrough_001`, parked in `WAITING_HUMAN` so the
demo can drive run-recommendation → human-decision → execute-action
→ record-outcome → resolve in order. The other five seeded
incidents are stockout-shaped variants used for queue-display and
filter tests.

---

## 9. Run the gated live-DB infrastructure test

This is the existing `test_live_db_infra.py` suite. It pins the
Alembic head, validates seed counts, validates ADR-005 seeded
users, validates that the seed is stockout-only, and validates the
DB-level append-only triggers on the audit / governance tables.

```bash
export OPS_RUN_LIVE_DB_TESTS=1
python3 -m pytest backend_ops/tests/test_live_db_infra.py -v
```

The fixture `live_clean_db` runs `alembic downgrade base` followed
by `alembic upgrade head` once per session, so the DB is rebuilt
from scratch. M6.1 does **not** weaken any of these invariants —
the suite is left exactly as it was at the M5 closeout.

---

## 10. Run the M6.1 live-route smoke test

This is the new `test_live_demo_flow_m6.py` suite. It is gated the
same way as the infrastructure suite (skips unless
`OPS_RUN_LIVE_DB_TESTS=1` and `OPS_DATABASE_URL` is set), rebuilds
the DB from scratch, runs the seed, then drives one seeded stockout
incident through the full M5 supervised loop via FastAPI's
`TestClient` (no external uvicorn required):

```bash
export OPS_RUN_LIVE_DB_TESTS=1
python3 -m pytest backend_ops/tests/test_live_demo_flow_m6.py -v
```

The test asserts:

- the seeded walkthrough incident is selected first; otherwise the
  first stockout incident by id is used;
- `POST /ops/incidents/{id}/run-recommendation` returns 201 with a
  `recommendation` and `policy_decision`, and the audit timeline
  records `recommendation.run`;
- if the policy route is `HUMAN_REQUIRED`, signing an APPROVE
  decision via `POST /ops/incidents/{id}/human-decision` returns
  201 and adds `incident.human_decision.signed` to the audit
  timeline; if the route is `AUTO_EXECUTE`, this step is skipped;
- `POST /ops/incidents/{id}/execute-action` returns 201 with an
  `action_attempt`, the audit event name
  `action.execution.attempted`, and a present `action_attempt.id`.
  A simulator-side `FAILED` is operational evidence (status
  `FAILED`), not an HTTP error;
- `POST /ops/incidents/{id}/record-outcome` returns 201 with an
  `observed_outcome` and the audit event name
  `outcome.observed.recorded`;
- `POST /ops/incidents/{id}/status-transition` to `RESOLVED`
  succeeds (the M5.6 lifecycle guard passes because the action and
  outcome rows exist) and adds `incident.status.transitioned` to
  the audit timeline;
- `GET /ops/incidents/{id}/audit` contains, in ascending order,
  the closed-vocabulary subsequence `recommendation.run` →
  `incident.human_decision.signed` (only if HUMAN_REQUIRED) →
  `action.execution.attempted` → `outcome.observed.recorded` →
  `incident.status.transitioned`;
- no response body in this flow contains `oracle_truth_id`,
  `case_id`, `evaluation_id`, `llm_response`, or
  `chain_of_thought`.

---

## 11. Start the Operations API

```bash
uvicorn backend_ops.app.main:app --host 0.0.0.0 --port 8002
```

Or via Compose (which uses the Dockerfile and the M6.1
healthcheck):

```bash
docker compose up -d operations_api
```

The new compose healthcheck calls `GET /ops/health` from inside the
container (Python `urllib.request`, stdlib only). The
`operator_console` service waits for this healthcheck to pass —
not just for the API container to start — so the UI never boots
against a half-up backend.

Sanity-check from the host:

```bash
curl -s http://localhost:8002/ops/health
```

Expected: `200 OK` with a small JSON body.

---

## 12. Start the Operator Console

Either run it on the host:

```bash
cd frontend_ops
npm install   # first time only
npm run dev   # serves on http://localhost:3100
```

Or via Compose:

```bash
docker compose up -d operator_console
```

The Compose path automatically waits for `operations_api` to be
healthy (M6.1 wiring) before starting the Next.js server.

---

## 13. Expected URLs

| URL | Service |
|---|---|
| `http://localhost:3000` | B5 Evidence Console (`frontend/`, GET-only) |
| `http://localhost:3100` | Operator Console (`frontend_ops/`, write-enabled) |
| `http://localhost:8001` | B5 BFF (`backend/`, GET-only) |
| `http://localhost:8002` | Operations API (`backend_ops/`, supervised writes) |

`docker compose up --build` brings up all four at once with the
right startup ordering.

---

## 14. Demo identity headers (ADR-005)

The Operator Console attaches `X-Demo-User-Email` to every write
call. The seeded users are:

| Email | Role |
|---|---|
| `ops_manager@example.com` | `OPS_MANAGER` |
| `approver@example.com` | `APPROVER` |
| `admin@example.com` | `ADMIN` |

Missing / unknown / inactive headers get `401 Unauthorized` from
`api/dependencies.resolve_demo_user`. There is no password, no
OAuth, no session — adding production auth is **not** part of M6.

---

## 15. Reset local Postgres deliberately

If the named volume drifts (a partial migration, a botched seed, a
stale schema from an older head), the cleanest reset is:

```bash
docker compose down -v
docker compose up -d postgres
alembic -c backend_ops/alembic.ini upgrade head
python3 -m backend_ops.scripts.seed_demo
```

`docker compose down -v` drops the `control_tower_pgdata` named
volume, so the next `up` creates an empty DB. Then re-run §7 and
§8.

You can also reset just the schema without dropping the volume:

```bash
alembic -c backend_ops/alembic.ini downgrade base
alembic -c backend_ops/alembic.ini upgrade head
python3 -m backend_ops.scripts.seed_demo
```

This is what `freshly_seeded_db` in the gated tests does.

---

## 16. Common failure modes

These are the failures most likely to bite a fresh checkout. Each
one has the same shape: something that the infra tests already
cover, but that a demo run can hit if a step in §5–§12 is skipped.

### 16.1 Live tests are silently skipped

**Symptom:** `pytest backend_ops/tests/test_live_db_infra.py` prints
`SKIPPED` and exits 0; nothing actually ran against Postgres.

**Cause:** `OPS_RUN_LIVE_DB_TESTS` is not exported as `1`. The test
file checks both `OPS_RUN_LIVE_DB_TESTS=1` and `OPS_DATABASE_URL`
at module load time.

**Fix:** `export OPS_RUN_LIVE_DB_TESTS=1` and re-run.

### 16.2 `OPS_DATABASE_URL` is not set

**Symptom:** The seed CLI exits with `2` and prints
`OPS_DATABASE_URL is not set`; live tests skip with a different
"DB URL missing" message.

**Cause:** The shell that runs the command does not have the env
var exported.

**Fix:** Export it (§6). If you started a new terminal, re-export.

### 16.3 Migrations were not run

**Symptom:** The seed CLI fails with `relation "users" does not
exist` (or similar). The live tests fail at the
`alembic upgrade head` step or at `_table_count(...)`.

**Cause:** §7 was skipped, or `alembic upgrade head` was run against
a different DB URL.

**Fix:** Re-run `alembic -c backend_ops/alembic.ini upgrade head`
with the correct `OPS_DATABASE_URL`.

### 16.4 Seed was not run

**Symptom:** The Operator Console queue at
`http://localhost:3100` is empty; the live route smoke test fails
because there is no seeded stockout incident.

**Cause:** §8 was skipped after a `down -v` reset, or the seed CLI
was pointed at a different DB.

**Fix:** Re-run `python3 -m backend_ops.scripts.seed_demo`. The
seed is idempotent.

### 16.5 Stale named volume

**Symptom:** `alembic upgrade head` reports a head mismatch,
`SELECT version_num FROM alembic_version` returns an old revision,
or the seed errors with FK conflicts that don't match the current
schema.

**Cause:** The `control_tower_pgdata` named volume contains a DB
created by an older Alembic head and was reused by `docker compose
up` instead of being dropped.

**Fix:** §15 — `docker compose down -v`, bring postgres back up,
then re-run §7 and §8.

### 16.6 Operator Console up but queue empty

**Symptom:** `http://localhost:3100` loads, the demo user switcher
works, but the incident list is empty.

**Cause:** The DB is up and migrated but never seeded. The
Operations API will return an empty `GET /ops/incidents` list,
which the UI renders as an empty queue.

**Fix:** Re-run `python3 -m backend_ops.scripts.seed_demo`. The
queue should populate on the next page load.

---

## 17. What this runbook does not change

- The 11-route `/ops` surface is unchanged.
- No new write route was added in `backend/`.
- No new write UI was added in `frontend/`.
- No bundles are written by the demo path.
- No L1 research-core file (`evaluation.py`,
  `action_code_mapper.py`, `data/cases/`) is read or modified by
  the Operations API runtime.
- No real LLM SDK (`openai`, `anthropic`, `google.genai`,
  `cohere`, `mistralai`) is imported.
- No carrier-delay support is introduced.
- FastAPI startup does not auto-run Alembic or the seed CLI.

---

*End of M6.1 Demo Readiness Runbook. Use this document the first
time a fresh checkout needs to drive the supervised stockout loop;
keep it short and focused on the local demo path.*
