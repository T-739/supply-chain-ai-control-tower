# Supply Chain AI Control Tower — Local Runbook

## 1. Purpose

This is the **M8.5 local runbook** for the Supply Chain AI
Control Tower v0.1. It walks a reviewer, professor,
evaluator, technical interviewer, or teammate through a
local end-to-end stockout demo: start the stack, apply
migrations, seed demo data, drive the supervised
lifecycle from the Operator Console, export an evidence
bundle, and review it on the read-only B5 Evidence
Console.

It complements the rest of the M8 documentation set:

- [`README_PRODUCT.md`](README_PRODUCT.md) — product entry
  point.
- [`PRODUCT_EXPLAINER.md`](PRODUCT_EXPLAINER.md) —
  multi-audience explanation.
- [`SYSTEM_DESIGN.md`](SYSTEM_DESIGN.md) — engineering
  design of record.
- [`ARCHITECTURE_DIAGRAMS.md`](ARCHITECTURE_DIAGRAMS.md)
  — visual architecture companion.
- [`DEMO_SCRIPT.md`](DEMO_SCRIPT.md) — presenter narration
  for the same flow.

This runbook is **not** a production deployment guide and
**not** a cloud deployment guide. The deeper, technical
fallback (with the full curl appendix) is
[`M7_8_DEMO_RUNBOOK.md`](M7_8_DEMO_RUNBOOK.md); for the
M8 demo, **this file is the primary path**.

---

## 2. What this runbook will prove

After following this runbook end-to-end you should be
able to confirm that:

- the local Compose stack starts;
- the **Operations API** answers `GET /ops/health`;
- the **B5 BFF** answers `GET /healthz`;
- the seeded demo users and the seeded stockout demo
  network exist;
- the **Operator Console** can drive the supervised
  stockout lifecycle (candidate → incident →
  recommendation → human decision → action → outcome →
  resolve);
- a `RESOLVED` / `CLOSED` incident can **export an
  evidence bundle**;
- the **B5 Evidence Console** can review the same
  bundle the exporter wrote, **read-only**;
- B5 stays GET-only end-to-end;
- the `/ops` surface remains exactly **22 entries —
  GET 12 / POST 10**, with no `PUT` / `PATCH` / `DELETE`.

---

## 3. What this runbook will not prove

This is a **local v0.1 demo**. It deliberately does
**not** prove any of the following:

- **not** a production deployment;
- **no** cloud deployment;
- **no** real ERP / WMS / TMS integration (warehouses,
  carriers, suppliers, customer zones, and inventory
  are all seeded);
- **no** OAuth / SSO (demo identity is the
  `X-Demo-User-Email` header);
- **no** real LLM provider, vendor SDK, or API key is
  required at runtime;
- **no** autonomous agent behaviour — every action is
  either auto-executed under an explicit
  `AUTO_EXECUTE` policy decision or gated by a signed
  human decision;
- **no** production-grade observability, security, or
  compliance posture;
- **no** auto-promotion of `ObservedOutcome` into
  `OracleTruth` — the L1 benchmark dataset is a
  separate, frozen reference.

---

## 4. Prerequisites

Practical prerequisites for the local demo. None of
these are runtime dependencies of the product itself —
they are just what the host machine needs to run the
stack:

- **Docker** + **Docker Compose v2**
  (`docker compose version` must work).
- **Python 3.12** (or compatible) on the host —
  `backend_ops`'s base image is `python:3.12-slim`;
  the host Python is only used for `alembic` and the
  seed CLI.
- **Node 20+** — only if you intend to run the
  frontends outside Compose. The default flow keeps
  them inside Compose.
- **Git** for cloning the repository.
- **`psql`** is optional, used only for the verification
  steps in §10 / §14.
- **Free local ports**:
  - `5432` — Postgres
  - `8001` — B5 BFF
  - `8002` — Operations API
  - `3000` — B5 Evidence Console
  - `3100` — Operator Console

If a port is occupied, stop the conflicting process
before starting the stack.

---

## 5. Repository layout used by this runbook

| Path                          | Role                                           |
|-------------------------------|------------------------------------------------|
| [`backend_ops/`](../../backend_ops/)         | Operations API (write-enabled, port 8002)      |
| [`frontend_ops/`](../../frontend_ops/)       | Operator Console (write-enabled UI, port 3100) |
| [`backend/`](../../backend/)                 | B5 BFF (read-only, port 8001)                  |
| [`frontend/`](../../frontend/)               | B5 Evidence Console (read-only UI, port 3000)  |
| [`docs/product/`](.)                         | All product-side documentation (M7 + M8).      |
| [`bundles/`](../../bundles/)                 | Host evidence bundle directory (read-only mount on B5; writable mount on `operations_api` since M8.0). |
| [`backend_ops/alembic/`](../../backend_ops/alembic/) | Migrations.                                  |
| [`backend_ops/scripts/seed_demo.py`](../../backend_ops/scripts/seed_demo.py) | Seed CLI entry point (`backend_ops.scripts.seed_demo`). |

---

## 6. Environment variables

Variables you may need to know about. Only
`OPS_DATABASE_URL` typically needs to be exported on the
host shell that runs Alembic and the seed; the rest are
either Compose-set or have safe defaults.

| Variable                             | Default / value                                                                                                                         | Used by                                                                                          | Notes                                                                                          |
|--------------------------------------|-----------------------------------------------------------------------------------------------------------------------------------------|--------------------------------------------------------------------------------------------------|------------------------------------------------------------------------------------------------|
| `OPS_DATABASE_URL`                   | `postgresql+psycopg://control_tower:control_tower@localhost:5432/control_tower` (host) / `…@postgres:5432/…` (Compose-set on container) | Operations API runtime, Alembic, seed CLI ([`backend_ops/.env.example`](../../backend_ops/.env.example)). | Export on the host shell before running `alembic upgrade` or the seed CLI.                     |
| `OPS_API_ENV`                        | `local`                                                                                                                                  | Operations API settings.                                                                          | Compose-set on `operations_api`.                                                                |
| `OPERATIONS_EVIDENCE_EXPORT_ROOT`    | `bundles` (relative; defaults inside the container to `/app/bundles`)                                                                    | Operations API exporter (`backend_ops.app.core.settings`).                                        | Resolves to host `./bundles/` thanks to the M8.0 writable bind mount on `operations_api`.       |
| `OPERATIONS_API_BASE_URL`            | `http://localhost:8002` (host) / `http://operations_api:8002` (Compose-set on `operator_console`)                                       | `frontend_ops/next.config.js` (`/ops/*` rewrite source).                                          | Override only if Operator Console runs outside Compose.                                         |
| `B5_BUNDLES_ROOT`                    | `/app/bundles` (Compose-set on `backend`)                                                                                                | B5 BFF (`backend/`) — read-only catalog root.                                                     | Read-only mount in `docker-compose.yml`.                                                         |
| `B5_BFF_BASE_URL`                    | `http://backend:8001` (Compose-set on `frontend`)                                                                                        | B5 frontend (`frontend/`) — `/api/bff/*` rewrite target.                                          | Compose-set; nothing to do.                                                                      |
| `NEXT_PUBLIC_B5_BASE_URL`            | falls back to `http://localhost:3000`                                                                                                    | `frontend_ops/src/lib/exportBundle.ts` — link to B5 from the export panel.                       | Override only if you publish B5 on a different host / port.                                      |

---

## 7. Start the local stack

From the repo root:

```bash
docker compose up --build
```

Keep this terminal running. The first build can take a
few minutes because Compose builds the four service
images (`backend`, `frontend`, `operations_api`,
`operator_console`) plus pulls Postgres. No production
TLS, no load balancer, no cloud component is involved.

Compose starts five services:

| Service             | Port | Role                                  |
|---------------------|-----:|---------------------------------------|
| `postgres`          | 5432 | Operations system of record           |
| `operations_api`    | 8002 | Operations API (`/ops/*`)             |
| `operator_console`  | 3100 | Operator Console UI                   |
| `backend`           | 8001 | B5 BFF (`/healthz`, `/bundles*`)      |
| `frontend`          | 3000 | B5 Evidence Console UI                |

Migrations are **not** auto-run by the containers and the
seed is **not** auto-run either — both are operator-driven
(see §8 / §9). This is by design, pinned in
[`backend_ops/Dockerfile`](../../backend_ops/Dockerfile)
and the M1.8 / M1.9 contract.

---

## 8. Apply database migrations (host-driven)

In a second terminal, once Postgres is healthy:

```bash
export OPS_DATABASE_URL='postgresql+psycopg://control_tower:control_tower@localhost:5432/control_tower'
alembic -c backend_ops/alembic.ini upgrade head
alembic -c backend_ops/alembic.ini heads
```

Expected:

```
0013_evidence_exports (head)
```

The credentials match the `postgres` service in
[`docker-compose.yml`](../../docker-compose.yml). On the
host shell the `localhost:5432` form is correct because
the Postgres container publishes that port.

If `alembic upgrade head` fails, check:

- Postgres is reachable: `docker compose ps` should show
  `postgres` as `healthy`;
- the env var is exported in the *current* shell
  (not just declared in a sibling shell).

---

## 9. Seed demo data

In the same host shell:

```bash
python3 -m backend_ops.scripts.seed_demo
```

This runs the verified seed entry point at
[`backend_ops/scripts/seed_demo.py`](../../backend_ops/scripts/seed_demo.py).
It is idempotent (`session.merge`-based) — re-running it
upserts; it does not duplicate rows.

What the seed creates (roughly):

- Three demo users
  (`ops_manager@example.com`, `approver@example.com`,
  `admin@example.com`) and matching roles + organization;
- a single seeded **supply network** with id
  `net_demo_stockout` plus its suppliers, warehouses,
  carriers, customer zones, and inventory rows;
- the cost / SLA policies the recommendation kernel
  consults;
- starter incidents / events used by some boundary
  tests.

No real ERP / WMS / TMS is connected. The seed is the
only source of demo network data.

---

## 10. Health checks

Quick verification that every surface is up:

| Surface                | URL / endpoint                       | Note                                                                                            |
|------------------------|--------------------------------------|-------------------------------------------------------------------------------------------------|
| Operations API health  | `http://localhost:8002/ops/health`   | Verified shape: `{"service":"operations_api","status":"ok","database":"configured","version":"0.1.0"}`. |
| B5 BFF health          | `http://localhost:8001/healthz`      | Returns 200 OK from the B5 BFF.                                                                  |
| Operator Console UI    | `http://localhost:3100`              | The Next.js page should render the incident queue.                                               |
| B5 Evidence Console    | `http://localhost:3000`              | The Next.js page should render the bundle catalog.                                               |

Curl quick-checks:

```bash
curl -s http://localhost:8002/ops/health
# {"service":"operations_api","status":"ok","database":"configured","version":"0.1.0"}

curl -s http://localhost:8001/healthz
# 200 OK from the B5 BFF (body shape may evolve; the route is GET-only).
```

The `database` field reports `"configured"` whenever
`OPS_DATABASE_URL` is set on the container; the health
route does not open a real DB connection (M1.8 contract).

---

## 11. Demo users

Three identities are seeded:

| Email                       | Role        | Use during the demo                                       |
|-----------------------------|-------------|-----------------------------------------------------------|
| `ops_manager@example.com`   | Ops Manager | Default operator; runs candidate → recommendation → action → outcome → resolve → export. |
| `approver@example.com`      | Approver    | Switch to this user for the human-decision step when policy routes to `HUMAN_REQUIRED`. |
| `admin@example.com`         | Admin       | Available; not strictly required for the supervised stockout flow. |

The Operator Console user switcher writes the chosen
email into `localStorage` and the `frontend_ops` API
client reads it at request time, attaching it as
`X-Demo-User-Email` on every `/ops/*` write call. This
is **demo identity only** — there is no OAuth, no SSO,
and no password handling in v0.1.

---

## 12. End-to-end stockout walkthrough

Aligned step-for-step with [`DEMO_SCRIPT.md`](DEMO_SCRIPT.md)
§6 – §16. For each step: what to do, what success looks
like, and what boundary it demonstrates.

1. **Open the Operator Console.**
   - Do: visit `http://localhost:3100`.
   - Success: the incident queue loads; the user
     switcher is visible in the header.
   - Boundary: this UI is `frontend_ops/`, not B5. Every
     write goes through `/ops/*`.

2. **Select `ops_manager@example.com`.**
   - Do: pick the demo user from the switcher.
   - Success: the chip in the header reflects the
     chosen email.
   - Boundary: `X-Demo-User-Email` is read at request
     time from `localStorage`.

3. **Open the stockout candidate panel.**
   - Do: navigate to the stockout candidates view for
     the seeded supply network.
   - Success: at least one below-reorder-point candidate
     row appears.
   - Boundary: candidates are derived from seeded
     inventory, not real ERP / WMS / TMS data. Use a
     placeholder description ("a low-inventory SKU at a
     seeded warehouse") if you do not want to read
     specific rows aloud.

4. **Generate a stockout incident from a candidate.**
   - Do: click "Generate" on a candidate row.
   - Success: a new incident appears with status `OPEN`
     and a generated event in the timeline.
   - Boundary: the configurable-twin backbone produced
     an operator-reviewable incident in a single
     transaction (incident + event + audit row).

5. **Open the incident detail.**
   - Do: navigate to the new incident.
   - Success: the header shows status / severity / type
     / network; the event history is visible; the
     decision workspace panels are below.
   - Boundary: the incident row is operational evidence,
     not `OracleTruth`.

6. **Run the recommendation.**
   - Do: click "Run recommendation".
   - Success: a recommendation card appears with a
     `GovernanceTruth` payload, plus a
     `PolicyDecision` route (`AUTO_EXECUTE`,
     `HUMAN_REQUIRED`, or `BLOCKED`).
   - Boundary: rules-first kernel; **no** live LLM call,
     no API key, no vendor SDK, no prompt body stored.

7. **Sign a human decision when required.**
   - Do: if the route is `HUMAN_REQUIRED`, switch to
     `approver@example.com` and submit approve, override,
     reject, or request-more-info (with a non-empty
     rationale where required).
   - Success: a `human_decisions` row is recorded; the
     audit timeline shows
     `incident.human_decision.signed`.
   - Boundary: an override **does not rewrite**
     `GovernanceTruth`; it adds a separate signed
     decision record.

8. **Execute the action.**
   - Do: click "Execute action". (Switch back to
     `ops_manager@example.com` first if you signed as
     the approver.)
   - Success: an `action_attempts` row appears with
     status `EXECUTED` or `FAILED`. The action
     vocabulary in v0.1 is `TRANSFER`, `EXPEDITE`,
     `COMPENSATE`, `NO_ACTION`.
   - Boundary: this is **simulated** action execution.
     A simulator-side `FAILED` is recorded as evidence,
     not as an HTTP error.

9. **Record the observed outcome.**
   - Do: fill the record-outcome form (`cost_actual`,
     `delay_hours`, `sla_preserved`, `outcome_status`,
     optional `customer_impact`) and submit.
   - Success: an `observed_outcomes` row appears; the
     audit event is `outcome.observed.recorded`.
   - Boundary: `ObservedOutcome` is operational
     evidence — never auto-promoted to `OracleTruth`.

10. **Resolve the incident.**
    - Do: in the resolve panel, click "Resolve incident"
      (with an optional reason).
    - Success: the incident reaches status `RESOLVED`;
      the audit event is
      `incident.status.transitioned`.
    - Boundary: the M5.6 lifecycle guard requires an
      action attempt and an observed outcome before
      this transition is allowed.

11. **Review the audit timeline.**
    - Do: scroll to the timeline at the bottom of the
      incident detail page.
    - Success: the events are append-only and
      pointer-style, in this order:
      `incident.generated_from_stockout_candidate`
      → `recommendation.run`
      → (optional `incident.human_decision.signed`)
      → `action.execution.attempted`
      → `outcome.observed.recorded`
      → `incident.status.transitioned`.
    - Boundary: the timeline references row ids; it
      does not duplicate full payloads.

12. **Export the evidence bundle.**
    - Do: in the evidence-export panel, click "Export
      evidence bundle".
    - Success: the success card displays an
      `evidence_export.id`, a `bundle_id` of the form
      `ops_export_<incident_id>_<12-hex>`,
      `audit_event_name = "evidence.exported"`, and the
      audit row id. The audit timeline now shows the
      `evidence.exported` row.
    - Boundary: the bundle is the **evidence package**;
      Postgres remains the operations store. The two
      are not replacements for each other.

13. **Open the B5 Evidence Console.**
    - Do: visit `http://localhost:3000` (or click the
      "Open B5 Evidence Console" link in the export
      success card).
    - Success: the catalog page renders the bundle
      list.
    - Boundary: B5 is GET-only; it cannot mutate the
      operations store or the bundle directory.

14. **Find and open the exported bundle.**
    - Do: locate the catalog row whose `bundle_id`
      matches the value from step 12 (product bundles
      use the `ops_export_…` namespace and report
      `variant_set = "custom"`,
      `variant_tags = ["operations_export"]`).
    - Success: B5 surfaces the inherited B5-1.0
      metadata plus the M7 product-additive metadata
      (`bundle_kind = "single_incident"`,
      `incident_ids`, `b5_compatibility`, etc.). The
      operations-export "session" appears as
      non-loadable (no fake `sessions/` was written —
      this is contract-correct null-safe behaviour).
    - Boundary: B5 reads the same host `./bundles/`
      directory the exporter wrote — the M8.0 mount
      alignment makes pure-Compose mode complete this
      step without copy-out.

---

## 13. Evidence export and B5 review

Key facts to keep in mind:

- The export panel is **enabled only for `RESOLVED` /
  `CLOSED` incidents**. The backend remains
  authoritative — calling the export route on an
  ineligible status returns `409` with the closed
  reason `INCIDENT_STATUS_NOT_EXPORTABLE`.
- A successful export writes three things atomically:
  one `evidence_exports` pointer row, one
  `audit_logs` row with
  `event_name = "evidence.exported"`, and one
  deterministic bundle directory under the configured
  export root.
- **M8.0 mount alignment.** Since commit `98150e4`
  the `operations_api` service carries a writable
  `./bundles:/app/bundles` bind mount, and the
  default `OPERATIONS_EVIDENCE_EXPORT_ROOT=bundles`
  resolves to `/app/bundles` inside the container.
  The B5 `backend` service mounts the same host
  `./bundles/` directory **read-only**. As a result,
  pure-Compose mode supports the end-to-end export →
  B5 review flow without any copy-out step.
- The deterministic bundle id (`ops_export_<incident_id>_<12-hex>`)
  plus the writer's no-overwrite rule mean a re-run on
  the same incident either returns the existing bundle
  or surfaces a clear conflict — it never silently
  rewrites earlier evidence.
- The historical workaround in
  [`M7_8_DEMO_RUNBOOK.md`](M7_8_DEMO_RUNBOOK.md) §4.4
  (running the Operations API on the host, or copying
  the bundle out of the container) is **fallback
  only**. It is no longer required for the M8 path
  and is not the primary procedure here.

---

## 14. Route and boundary verification (optional)

Quick checks a reviewer can run to confirm the
boundaries are intact.

**B5 GET-only invariant.** Pinned by an automated
test:

```bash
python3 -m pytest backend/tests/test_route_scan_get_only.py -q
# 2 passed
```

**`/ops` route inventory.** Enumerate routes from the
FastAPI app:

```bash
python3 - <<'PY'
from backend_ops.app.main import app
from starlette.routing import Route
ops = sorted(
    {(r.path, m) for r in app.routes
     if isinstance(r, Route)
     for m in r.methods
     if m != "HEAD" and r.path.startswith("/ops")}
)
total = len(ops)
gets = sum(1 for _, m in ops if m == "GET")
posts = sum(1 for _, m in ops if m == "POST")
print(f"OPS_TOTAL={total} GET={gets} POST={posts}")
for path, method in ops:
    assert method not in ("PUT", "PATCH", "DELETE"), (method, path)
print("NO_PUT_PATCH_DELETE_OK")
PY
```

Expected output:

```
OPS_TOTAL=22 GET=12 POST=10
NO_PUT_PATCH_DELETE_OK
```

**Alembic head.**

```bash
alembic -c backend_ops/alembic.ini heads
# 0013_evidence_exports (head)
```

---

## 15. Troubleshooting

| Symptom                                                     | Likely cause                                                                                  | What to check                                                                                                                | What not to claim                                  |
|-------------------------------------------------------------|-----------------------------------------------------------------------------------------------|------------------------------------------------------------------------------------------------------------------------------|----------------------------------------------------|
| Docker error `bind: address already in use`                 | Another process is on `5432` / `8001` / `8002` / `3000` / `3100`.                              | `lsof -i :5432` (or the affected port). Stop the conflicting process, then retry `docker compose up --build`.                | Don't claim the stack is broken.                   |
| `alembic upgrade head` errors with `connection refused`     | Postgres is not yet healthy.                                                                  | `docker compose ps` should show `postgres` as `healthy` before retrying.                                                     | Don't bypass migrations.                           |
| `alembic` cannot connect (auth / DB name mismatch)           | `OPS_DATABASE_URL` is unset or wrong.                                                          | Re-export the host-side URL from §8 in the *current* shell.                                                                  | Don't edit Compose secrets.                        |
| Seed CLI prints `OPS_DATABASE_URL is not set`                | Same root cause as above.                                                                     | Export the URL, then re-run `python3 -m backend_ops.scripts.seed_demo`. The seed is idempotent (`session.merge`).            | Don't claim the seed is broken.                    |
| No stockout candidates appear in the Operator Console        | Seed not run, or seed ran against a different DB.                                              | Re-run §9. Confirm `psql ... -c "SELECT id FROM supply_networks;"` returns `net_demo_stockout`.                              | Don't invent SKUs / warehouses.                    |
| Recommendation route returns `401 Unauthorized`             | Demo identity missing / unknown / inactive.                                                    | Check the Operator Console user switcher; confirm the chosen email is one of the three seeded users.                         | Don't disable the demo header in production-style. |
| Human decision cannot be submitted                           | Rationale is missing for `OVERRIDE` / `REJECT`, or you signed as the wrong demo user.          | Switch to `approver@example.com`; supply a non-empty rationale where the form requires it.                                   | Don't claim the human gate is broken.              |
| Execute action button is disabled                            | Policy decision is `BLOCKED`, or the M5.2 precondition contract is not satisfied.              | Inspect the recommendation card; confirm the policy route. Re-read the recommendation if uncertain.                          | Don't say the AI refused.                          |
| Outcome cannot be recorded                                   | `cost_actual` or `delay_hours` is negative, or the action attempt is not yet terminal.        | Inspect the form values; only positive numbers are accepted.                                                                 | Don't blame Postgres.                              |
| Export button is disabled                                    | Incident is not `RESOLVED` / `CLOSED`.                                                         | Walk steps 8 – 10 first. The button enables only after the lifecycle reaches a terminal status.                              | Don't claim the export is broken.                  |
| B5 does not show the freshly exported bundle                 | The host `./bundles/` mount is mismatched, or the bundle was written outside it.               | Confirm the M8.0 mount on `operations_api`. `ls bundles/` on the host should show the new `ops_export_…` directory.          | Don't disable B5's read-only mount.                |
| You see old `M7.8` copy-out instructions                      | That workaround pre-dates the M8.0 alignment.                                                  | Treat the M7.8 §4.4 workaround as historical / fallback only. The M8.5 path here does **not** require copy-out.              | Don't say the demo requires manual copy.            |
| Bundle path mismatch (export succeeds but B5 cannot find it) | `OPERATIONS_EVIDENCE_EXPORT_ROOT` was overridden to a path B5 does not mount.                 | Unset the override or align it back to `bundles`. The B5 backend's mount is fixed by Compose.                                | Don't expand B5's mount.                           |

---

## 16. Cleanup / reset

Stop the stack without destroying data:

```bash
docker compose down
```

This stops the containers but keeps the **named
Postgres volume** (`control_tower_pgdata`) and the
host `./bundles/` directory intact.

⚠️ **Warning — destructive options.**

- `docker compose down -v` **also removes the named
  Postgres volume**. You will need to re-apply
  migrations and re-run the seed afterwards (see §8 –
  §9). Use this only when you intentionally want a
  clean DB.
- **Do not casually `rm -rf bundles/`.** That
  directory holds the showcase fixtures from earlier
  milestones in addition to any new product exports
  you generated. If you want to remove only your own
  exports, delete the specific `ops_export_<incident_id>_<12-hex>/`
  subdirectory you created and leave the existing
  showcase bundles in place.

---

## 17. Safe demo language

Use:

- **say**: "the system **recommends**"
- **say**: "the **policy gate routes**"
- **say**: "the **human signs**"
- **say**: "the **simulator records**"
- **say**: "**B5 reviews**" (read-only)

Avoid:

- **don't say**: "the AI decides" — the kernel
  recommends; the policy route plus the human
  signature governs execution.
- **don't say**: "production deployment" — this is a
  local v0.1 demo.
- **don't say**: "real ERP / WMS / TMS integration" —
  the demo runs against seeded inventory.
- **don't say**: "real LLM provider" — there is no API
  key and no vendor SDK at runtime.
- **don't say**: "ObservedOutcome becomes OracleTruth"
   — the recorded outcome is operational evidence and
   is never auto-promoted to benchmark truth.
- **don't say**: "autonomous agent" or "chatbot" —
  the UI is incident-driven and every action is
  governed.

---

## 18. Relationship to other M8 docs

- [`README_PRODUCT.md`](README_PRODUCT.md) — product
  entry point.
- [`PRODUCT_EXPLAINER.md`](PRODUCT_EXPLAINER.md) —
  multi-audience explanation.
- [`SYSTEM_DESIGN.md`](SYSTEM_DESIGN.md) — engineering
  design of record.
- [`ARCHITECTURE_DIAGRAMS.md`](ARCHITECTURE_DIAGRAMS.md)
  — visual architecture companion.
- [`DEMO_SCRIPT.md`](DEMO_SCRIPT.md) — presenter
  narration for the same flow.
- **`LOCAL_RUNBOOK.md` (this file)** — primary local
  runbook for M8.
- `screenshots/` — planned in **M8.6**.
- `SAFE_CLAIMS.md` — planned in **M8.7**.
- [`M7_8_DEMO_RUNBOOK.md`](M7_8_DEMO_RUNBOOK.md) —
  deeper technical fallback with the full curl
  appendix; useful for debugging, not required for the
  M8 demo.
