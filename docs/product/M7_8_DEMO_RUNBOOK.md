# M7.8 — End-to-End Demo Runbook

Slice ID: **M7.8** (documentation-only). This runbook walks
the complete supervised stockout product path on a developer
laptop:

> Operator Console → generate stockout incident → run
> recommendation → sign human decision when required →
> execute action → record observed outcome → resolve / close
> incident → export evidence bundle → open B5 Evidence
> Console → review exported evidence.

The runbook is technical and local. M8 still owns portfolio
packaging (product README, demo script, architecture
diagrams, screenshots, and the consumer-facing safe-claims
narrative).

---

## 1. Executive summary

This runbook demonstrates a **local** end-to-end product
slice of the Supply Chain AI Control Tower:

- A supervised, deterministic stockout decision lifecycle
  driven from the Operator Console
  ([frontend_ops](../../frontend_ops/)).
- The Operations API ([backend_ops](../../backend_ops/)) as
  the single write path; Postgres is the operations system
  of record.
- A product evidence bundle produced by the M7 exporter
  (M7.2b writer + M7.4a renderer) and persisted to the
  `evidence_exports` table (M7.3a) plus an
  `evidence.exported` audit row (M7.3b).
- A read-only review of that bundle from the existing B5
  Evidence Console ([backend](../../backend/) +
  [frontend](../../frontend/)) — confirmed compatible by the
  M7.5 decision gate and the M7.5b additive-field patch.

**What this is not.** It is not a production deployment, has
no real ERP / WMS / TMS integration, no real LLM provider,
no OAuth / SSO, no autonomous execution, and never treats
`ObservedOutcome` as `OracleTruth`.

---

## 2. Architecture path

```
┌───────────────────────────────────────────────────────────────────┐
│  Operator Console (frontend_ops, Next.js, :3100)                  │
│    write-enabled UI; talks only to /ops/* on the Operations API   │
└────────────────────┬──────────────────────────────────────────────┘
                     │  X-Demo-User-Email
                     ▼
┌───────────────────────────────────────────────────────────────────┐
│  Operations API (backend_ops, FastAPI, :8002, /ops/* GET+POST)    │
│    only write path; enforces lifecycle, policy, audit, export     │
└────────────────────┬──────────────────────────────────────────────┘
                     │  SQLAlchemy
                     ▼
┌───────────────────────────────────────────────────────────────────┐
│  Postgres (operations store; service `postgres`, :5432)           │
│    incidents, events, recommendations, policy_decisions,          │
│    human_decisions, action_attempts, observed_outcomes,           │
│    audit_logs, evidence_exports                                   │
└────────────────────┬──────────────────────────────────────────────┘
                     │  M7 exporter (route-free)
                     ▼
┌───────────────────────────────────────────────────────────────────┐
│  Product evidence bundle on disk                                  │
│    <export_root>/<bundle_id>/                                     │
│      metadata.json + incidents/<id>/*.json                        │
│      review_report.md + audit_report.md                           │
│    EVIDENCE PACKAGE — not the operations store                    │
└────────────────────┬──────────────────────────────────────────────┘
                     │  read-only mount
                     ▼
┌───────────────────────────────────────────────────────────────────┐
│  B5 Evidence Console (backend :8001, frontend :3000) — GET only   │
│    indexes, loads, and surfaces the product bundle                │
└───────────────────────────────────────────────────────────────────┘
```

Key invariants this runbook respects:

- **Operations API is the only write path.** B5 stays
  GET-only; pinned by `backend/tests/test_route_scan_get_only.py`.
- **Bundle is the evidence package.** Postgres remains the
  operations store; the bundle is regeneratable from
  Postgres + the deterministic exporter.
- **No L1 research-core read or write.** No code path opens
  `data/cases/`, `evaluation.py`, `src/evaluation.py`,
  `action_code_mapper.py`, or `src/action_code_mapper.py`.
- **`ObservedOutcome` is operational evidence — not
  `OracleTruth`.**

---

## 3. Prerequisites

### 3.1 Tooling

- **Docker + Docker Compose v2.** The local stack ships in
  [`docker-compose.yml`](../../docker-compose.yml) and is
  the lowest-friction path. Verify with
  `docker compose version`.
- **Python 3.12** (matches `backend_ops/Dockerfile` base
  image). Used for host-run migrations and the seed CLI.
- **Node 20+** (Next.js 14 baseline). Only required if you
  run `frontend_ops` or `frontend` outside Compose.
- **psql** (optional) for the host-side DB-verification
  steps in §7.

### 3.2 Demo identity

The Operations API rejects unknown / inactive demo users
with HTTP 401 (per ADR-005). The seed inserts exactly three
demo users, all of whom are valid for the demo:

| Email                      | Role         | Notes                            |
|----------------------------|--------------|----------------------------------|
| `ops_manager@example.com`  | Ops Manager  | Default operator identity.       |
| `approver@example.com`     | Approver     | Use to sign approve / override.  |
| `admin@example.com`        | Admin        | Used for non-decision actions.   |

The demo identity travels on every `/ops/*` write request as
the **`X-Demo-User-Email`** header. The Operator Console
attaches it automatically from the in-page user switcher; the
curl examples in §6 attach it explicitly.

### 3.3 Environment variables

| Variable                              | Default                                                                 | Used by                                                                                       |
|---------------------------------------|-------------------------------------------------------------------------|-----------------------------------------------------------------------------------------------|
| `OPS_DATABASE_URL`                    | (unset; seed CLI requires it)                                           | `backend_ops` settings, alembic, seed CLI ([backend_ops/.env.example](../../backend_ops/.env.example)). |
| `OPS_API_ENV`                         | `local`                                                                 | `backend_ops` settings.                                                                       |
| `OPERATIONS_EVIDENCE_EXPORT_ROOT`     | `bundles` (relative, see §4.4)                                          | `backend_ops/app/core/settings.py` → `Settings.evidence_export_root`. M7.2b writer uses this. |
| `OPERATIONS_API_BASE_URL`             | `http://localhost:8002`                                                 | `frontend_ops/next.config.js` (`/ops/*` rewrite source).                                      |
| `B5_BUNDLES_ROOT`                     | `/app/bundles` (Compose-set on the `backend` container)                 | B5 backend (`backend/`) — bundle catalog root.                                                |
| `B5_BFF_BASE_URL`                     | `http://backend:8001` (Compose-set on the `frontend` container)         | B5 frontend (`frontend/`) — `/api/bff/*` rewrite target.                                      |
| `NEXT_PUBLIC_B5_BASE_URL`             | falls back to `http://localhost:3000`                                   | `frontend_ops/src/lib/exportBundle.ts:getB5ConsoleBaseUrl()` — link in the export panel.      |

The Compose file pre-sets the variables marked
"Compose-set" on the relevant containers; you only need to
export `OPS_DATABASE_URL` and (optionally)
`OPERATIONS_EVIDENCE_EXPORT_ROOT` on the host shell where
you run alembic / the seed / a host-mode Operations API.

---

## 4. Startup path

### 4.1 Bring up the stack

From the repo root:

```bash
docker compose up --build
```

This starts five services from
[`docker-compose.yml`](../../docker-compose.yml):

| Service             | Port  | Role                                 |
|---------------------|------:|--------------------------------------|
| `postgres`          | 5432  | Operations store                     |
| `operations_api`    | 8002  | Operations API (`/ops/*`)            |
| `operator_console`  | 3100  | Operator Console (`frontend_ops`)    |
| `backend`           | 8001  | B5 BFF (`/healthz`, `/bundles*`)     |
| `frontend`          | 3000  | B5 Evidence Console UI               |

If only the product side is needed and the B5 console is
not yet wanted:

```bash
docker compose up --build postgres operations_api operator_console
```

Smoke-test once Compose reports healthy:

```bash
curl http://localhost:8002/ops/health
# => {"service":"operations_api","status":"ok","database":"configured","version":"0.1.0"}

curl http://localhost:8001/healthz
# => 200 OK from the B5 BFF

# In a browser:
#   Operator Console:        http://localhost:3100
#   B5 Evidence Console UI:  http://localhost:3000
```

### 4.2 Apply Alembic migrations (host-driven)

Migrations are **not** auto-run at container startup
([backend_ops/Dockerfile](../../backend_ops/Dockerfile)).
Apply them once after Postgres is healthy:

```bash
export OPS_DATABASE_URL='postgresql+psycopg://control_tower:control_tower@localhost:5432/control_tower'
alembic -c backend_ops/alembic.ini upgrade head
alembic -c backend_ops/alembic.ini heads
# => 0013_evidence_exports (head)
```

### 4.3 Seed the demo data (host-driven)

The seed is also explicit:

```bash
export OPS_DATABASE_URL='postgresql+psycopg://control_tower:control_tower@localhost:5432/control_tower'
python3 -m backend_ops.scripts.seed_demo
# Seeded demo data:
#   organizations upserted: ...
#   users upserted: 3
#   ...
#   supply_networks upserted: 1
#   inventory upserted: ...
```

The seed inserts the three demo users from §3.2 plus a
single seeded supply network with id **`net_demo_stockout`**
and the inventory rows that drive the M6 stockout-candidate
detector.

### 4.4 Make exported bundles visible to B5 (one-time decision)

The B5 backend container bind-mounts the host's
`./bundles/` directory **read-only** at `/app/bundles`
(`docker-compose.yml`'s `backend.volumes`). The Operations
API container, by contrast, does **not** bind-mount a host
path for `bundles/` — its writable export root is
container-internal at `/app/bundles` by default
(`OPERATIONS_EVIDENCE_EXPORT_ROOT` defaults to `bundles`).

For the runbook's "open the bundle in B5" step to work
end-to-end on a single host, choose one of the two options
below. Both are local-only; this slice does **not** modify
`docker-compose.yml`.

**Option A — run the Operations API on the host (recommended
for this demo).** The Operator Console in Compose is already
configured to talk to `http://operations_api:8002`, but you
can run a host-mode Operations API instead and point the
Operator Console at it:

```bash
# 1. Stop just the in-Compose Operations API.
docker compose stop operations_api

# 2. Run it on the host with the export root pinned to the
#    same `./bundles/` path that B5 reads.
export OPS_DATABASE_URL='postgresql+psycopg://control_tower:control_tower@localhost:5432/control_tower'
export OPERATIONS_EVIDENCE_EXPORT_ROOT="$PWD/bundles"
uvicorn backend_ops.app.main:app --host 0.0.0.0 --port 8002

# 3. (If you also moved the Operator Console out of Compose,
#    set OPERATIONS_API_BASE_URL=http://localhost:8002 before
#    `npm run dev` in frontend_ops/.)
```

**Option B — accept that B5 will not see the bundle in
Compose-only mode.** You can still complete the Operator
Console flow and verify the bundle in the Operations API
container (`docker compose exec operations_api ls -la /app/bundles/`)
and via the API responses; the B5 catalog step in §5 will
not show the new bundle until the bundle directory is on
the host filesystem under `./bundles/`.

The default `bundles/` location is also B5's read-mount, so
do **not** name the export root anything else if you want
the catalog step to work.

---

## 5. Demo walkthrough (UI-first)

The walkthrough uses the Operator Console at
**`http://localhost:3100`** and the B5 Evidence Console at
**`http://localhost:3000`**. Every Operator Console action
is a `POST /ops/...` call; the audit timeline at the bottom
of the incident detail page refreshes after every successful
write.

> If you observe a label that differs slightly from this
> document, follow the on-screen wording — the underlying
> backend route and audit-event names are what matter, and
> those are pinned by tests.

### Step 1 — Open the Operator Console
1. In a browser, open `http://localhost:3100`.
2. Confirm the page loads the **Operator Console** with the
   incident queue.

### Step 2 — Pick a demo user
1. Use the in-page user switcher in the Operator Console
   header.
2. Select **`ops_manager@example.com`** for the candidate /
   recommendation / action / outcome / resolve / export
   steps.
3. You will switch to **`approver@example.com`** for the
   human-decision step in step 5.
4. The selected email is stored in `localStorage` and is
   read at request time (not from React state) before each
   POST attaches the `X-Demo-User-Email` header.

### Step 3 — Generate a stockout incident
1. Open the **Stockout candidates** panel. It lists
   below-reorder-point inventory for the seeded supply
   network `net_demo_stockout`.
2. Pick one candidate row.
3. Click **Generate incident**. The Operator Console calls
   `POST /ops/networks/net_demo_stockout/stockout-incidents`
   with the chosen `candidate_id`. On success the response
   carries `audit_event_name =
   "incident.generated_from_stockout_candidate"` and an
   `incident.id` of the form `inc_…`.

### Step 4 — Open the generated incident
1. Navigate to the queue and open the new incident, or use
   the in-page link from the success card.
2. Verify the incident header shows status **`OPEN`** and
   the seeded `network_id = net_demo_stockout`.

### Step 5 — Run the recommendation
1. Click **Run recommendation**. The Operator Console calls
   `POST /ops/incidents/{id}/run-recommendation` with no
   body.
2. The response shows the recommendation, its policy
   decision, and the audit event
   `recommendation.run`. Note the `policy_decision.route`:
   - `AUTO_EXECUTE` — proceed straight to step 7.
   - `HUMAN_REQUIRED` — sign a human decision in step 6
     first.
   - `BLOCKED` — investigate; the runbook does not exercise
     the blocked path.

### Step 6 — Sign a human decision (when required)
1. Switch the demo identity to **`approver@example.com`**.
2. In the Human decision panel, select **APPROVE** (or
   **OVERRIDE** — both unblock execution; **REJECT** /
   **REQUEST_MORE_INFO** would block it). For OVERRIDE /
   REJECT, supply a non-empty rationale (the backend rejects
   blank rationales with 409).
3. Click **Sign decision**. The Operator Console calls
   `POST /ops/incidents/{id}/human-decision`. On success
   the audit event is `incident.human_decision.signed`.
4. Switch back to **`ops_manager@example.com`** for the
   subsequent steps.

### Step 7 — Execute the action
1. Click **Execute action**. The Operator Console calls
   `POST /ops/incidents/{id}/execute-action` with no body.
2. The simulator decides `EXECUTED` or `FAILED`; both are
   recorded as one `action_attempts` row and one
   `audit_logs` row (`action.execution.attempted`). A
   simulator-side `FAILED` is **not** an HTTP error.

### Step 8 — Record the observed outcome
1. Fill the Record outcome form with the (hypothetical)
   observed `cost_actual`, `delay_hours`,
   `sla_preserved`, `outcome_status`, and (optional)
   `customer_impact`.
2. Click **Record outcome**. The Operator Console calls
   `POST /ops/incidents/{id}/record-outcome`. On success the
   audit event is `outcome.observed.recorded`.

### Step 9 — Resolve the incident
1. In the Resolve incident panel, optionally enter a
   reason, and click **Resolve incident**.
2. The Operator Console calls
   `POST /ops/incidents/{id}/status-transition` with
   `target_status = "RESOLVED"`.
3. The M5.6 lifecycle guard requires that step 7 and step 8
   already produced an `action_attempts` row and an
   `observed_outcomes` row; the audit event is
   `incident.status.transitioned`.
4. Reload the page if you want the incident header to
   reflect the new `RESOLVED` status (the panel intentionally
   does not optimistically mutate the parent).

### Step 10 — Export the evidence bundle
1. Scroll to the **Evidence export** panel. The submit
   button is enabled because the incident is now
   `RESOLVED`.
2. Click **Export evidence bundle**. The Operator Console
   calls `POST /ops/incidents/{id}/export-bundle` with no
   body.
3. The Operations API atomically:
   - takes a read-only snapshot of the incident,
   - writes a deterministic bundle directory under
     `<OPERATIONS_EVIDENCE_EXPORT_ROOT>/<bundle_id>/`,
   - inserts one `evidence_exports` row,
   - inserts one `audit_logs` row with
     `event_name = "evidence.exported"`.
4. The success card displays:
   - `export_status` (closed `SUCCEEDED` / `FAILED` literal),
   - `evidence_export.id`,
   - `bundle_id` (the deterministic
     `ops_export_<incident_id>_<12-hex>` namespace),
   - `audit_log_id` and `audit_event_name = evidence.exported`,
   - `created_at`,
   - a callout link to the **B5 Evidence Console** with the
     `bundle_id` shown next to it for catalog matching.

### Step 11 — Note the `bundle_id`
1. Copy or note the `bundle_id` from the Evidence export
   success card.
2. The audit timeline at the bottom of the page now contains
   the `evidence.exported` row (the panel triggers an audit
   refresh on success).

### Step 12 — Open the B5 Evidence Console
1. Click the **Open B5 Evidence Console** link in the
   success card (or open `http://localhost:3000` directly).
2. The B5 catalog page lists every bundle visible under the
   B5 read-mount (`/app/bundles` ←→ host `./bundles/`).

### Step 13 — Find the product bundle in the catalog
1. Locate the entry whose `bundle_id` matches the value
   from step 11. Product bundles share the deterministic
   `ops_export_…` namespace.
2. The catalog row reports `variant_set = custom` and
   `variant_tags = ["operations_export"]` for product
   bundles.

### Step 14 — Open the bundle and verify it loads
1. Open the bundle's detail view in B5.
2. Verify B5 surfaces the inherited B5-1.0 metadata
   (`bundle_schema_version = "1.0"`,
   `source.kind = "unknown"`, `has_compare_report = false`,
   `has_thesis_report = false`).
3. Verify the operations-export "session" appears as
   non-loadable (no `sessions/operations_export/session_artifact.json`
   exists; B5 surfaces a `session_artifact_loadable = false`
   summary rather than raising — this is the M7.5 / M7.6
   contracted null-safe behavior).
4. Verify the M7 product-additive metadata fields
   (`bundle_kind = "single_incident"`, `incident_ids`,
   `operation_export_version`, `b5_compatibility`,
   `organization_id`, `network_id`, `created_from`,
   `created_at`) are accepted without a `MalformedBundleError`
   — this is the M7.5b additive-field patch in action.
5. Optionally inspect the `metadata.json` and the per-
   incident JSON files plus the rendered `review_report.md`
   and `audit_report.md` directly on disk under
   `./bundles/<bundle_id>/`.

---

## 6. API fallback (for debugging only)

The UI-first walkthrough is the supported path. The
following curl examples are useful for verification or when
the Operator Console is unavailable. **They are not a
replacement for the UI** — exact request / response shapes
live in [backend_ops/app/api/](../../backend_ops/app/api/)
and the matching tests in
[backend_ops/tests/](../../backend_ops/tests/).

All write examples assume:

```bash
export OPS=http://localhost:8002/ops
export DEMO_USER='ops_manager@example.com'
```

### 6.1 Health
```bash
curl -sS "$OPS/health" | jq .
```

### 6.2 List incidents
```bash
curl -sS "$OPS/incidents?status=OPEN" | jq .
```

### 6.3 Inspect audit timeline
```bash
curl -sS "$OPS/incidents/<incident_id>/audit" | jq .
```

### 6.4 Generate stockout incident
```bash
curl -sS -X POST \
  -H "X-Demo-User-Email: $DEMO_USER" \
  -H "Content-Type: application/json" \
  -d '{"candidate_id": "<candidate_id_from_GET_/networks/.../stockout-candidates>"}' \
  "$OPS/networks/net_demo_stockout/stockout-incidents" | jq .
```

### 6.5 Run recommendation
```bash
curl -sS -X POST \
  -H "X-Demo-User-Email: $DEMO_USER" \
  "$OPS/incidents/<incident_id>/run-recommendation" | jq .
```

### 6.6 Sign human decision (use approver@example.com)
The exact field set lives in `HumanDecisionCreateRequest`
([backend_ops/app/schemas/operations.py](../../backend_ops/app/schemas/operations.py));
the UI is the preferred path because it disables conflicting
combinations.

```bash
curl -sS -X POST \
  -H "X-Demo-User-Email: approver@example.com" \
  -H "Content-Type: application/json" \
  -d '{"decision_type": "APPROVE", "selected_action_type": "TRANSFER"}' \
  "$OPS/incidents/<incident_id>/human-decision" | jq .
```

### 6.7 Execute action
```bash
curl -sS -X POST \
  -H "X-Demo-User-Email: $DEMO_USER" \
  "$OPS/incidents/<incident_id>/execute-action" | jq .
```

### 6.8 Record observed outcome
```bash
curl -sS -X POST \
  -H "X-Demo-User-Email: $DEMO_USER" \
  -H "Content-Type: application/json" \
  -d '{
        "action_attempt_id": "<aa_id>",
        "cost_actual": 100.0,
        "sla_preserved": true,
        "delay_hours": 2.0,
        "outcome_status": "RESOLVED"
      }' \
  "$OPS/incidents/<incident_id>/record-outcome" | jq .
```

### 6.9 Resolve incident
```bash
curl -sS -X POST \
  -H "X-Demo-User-Email: $DEMO_USER" \
  -H "Content-Type: application/json" \
  -d '{"target_status": "RESOLVED"}' \
  "$OPS/incidents/<incident_id>/status-transition" | jq .
```

### 6.10 Export evidence bundle
```bash
curl -sS -X POST \
  -H "X-Demo-User-Email: $DEMO_USER" \
  "$OPS/incidents/<incident_id>/export-bundle" | jq .
```

The response body matches `ExportBundleResponse`
([backend_ops/app/schemas/evidence_exports.py](../../backend_ops/app/schemas/evidence_exports.py))
and carries `evidence_export.{id, incident_id, bundle_id,
export_status, bundle_path, created_at}`,
`audit_event_name = "evidence.exported"`, and
`audit_log_id`.

### 6.11 B5 catalog (read-only, no demo header)
```bash
curl -sS http://localhost:8001/bundles | jq .
curl -sS http://localhost:8001/bundles/<bundle_id> | jq .
```

B5 has no write routes; no `X-Demo-User-Email` is sent or
required.

---

## 7. Evidence verification

After step 10 in §5, verify each of the following.

### 7.1 `evidence_exports` row exists

Either of:

```bash
# (a) From the export response: evidence_export.id is the row PK.
#     Inspect it via the Operations API audit timeline.
curl -sS "$OPS/incidents/<incident_id>/audit" | \
  jq '.items[] | select(.event_name == "evidence.exported")'

# (b) From psql against the local Compose DB.
PGPASSWORD=control_tower psql -h localhost -U control_tower -d control_tower \
  -c "SELECT id, incident_id, bundle_id, export_status, created_at \
      FROM evidence_exports WHERE incident_id = '<incident_id>';"
```

### 7.2 `evidence.exported` audit row in the timeline

The Operator Console's audit timeline (bottom of the
incident detail page) refreshes on every successful write
including export. The new row's `event_name` is
`evidence.exported` and its id matches the response's
`audit_log_id`.

### 7.3 Bundle directory on disk

If you used Option A from §4.4 (`OPERATIONS_EVIDENCE_EXPORT_ROOT=$PWD/bundles`):

```bash
ls -la "$OPERATIONS_EVIDENCE_EXPORT_ROOT/<bundle_id>/"
```

If you used Option B (Operations API in Compose, default
container path):

```bash
docker compose exec operations_api ls -la /app/bundles/<bundle_id>/
```

### 7.4 Bundle layout

Each `single_incident` product bundle directory contains:

```
<bundle_id>/
├── metadata.json
├── review_report.md
├── audit_report.md
└── incidents/
    └── <incident_id>/
        ├── incident.json
        ├── events.json
        ├── recommendations.json
        ├── policy_decisions.json
        ├── human_decisions.json
        ├── action_attempts.json
        ├── observed_outcomes.json
        └── audit_log.json
```

`metadata.json` carries the B5-inherited fields plus the
M7-additive `bundle_kind = "single_incident"`,
`incident_ids = [<incident_id>]`,
`operation_export_version`, `organization_id`,
`network_id`, `created_from`, `created_at`, and
`b5_compatibility` keys. Verify (e.g.)
`jq '.bundle_kind, .incident_ids, .variant_tags' metadata.json`.

### 7.5 B5 catalog indexes / loads the bundle

```bash
curl -sS http://localhost:8001/bundles | \
  jq '.bundles[] | select(.bundle_id | startswith("ops_export_"))'
curl -sS http://localhost:8001/bundles/<bundle_id> | jq .metadata.bundle_kind
# => "single_incident"
```

If B5 does not show the bundle, see §9 — almost always the
export root vs. B5 mount mismatch from §4.4.

### 7.6 B5 remains GET-only

```bash
python3 -m pytest backend/tests/test_route_scan_get_only.py -q
# 2 passed
```

This is also part of the project's CI gate; the runbook
calls it out so the demo cannot accidentally normalise a
write route on B5.

---

## 8. Expected demo result

After steps 1–14 you should be able to point at:

- a completed stockout incident in `RESOLVED` status;
- a governed `recommendations` row with its
  `policy_decisions` route (`AUTO_EXECUTE` or
  `HUMAN_REQUIRED`);
- when applicable, a signed `human_decisions` row;
- one `action_attempts` row (the simulator's
  `EXECUTED` / `FAILED` outcome);
- one `observed_outcomes` row (the operator-recorded
  evidence);
- a complete audit timeline in the Operator Console with the
  expected `event_name` literals at every step
  (`incident.generated_from_stockout_candidate`,
  `recommendation.run`, optional `incident.human_decision.signed`,
  `action.execution.attempted`,
  `outcome.observed.recorded`,
  `incident.status.transitioned`,
  `evidence.exported`);
- a deterministic on-disk product bundle whose `bundle_id`
  starts with `ops_export_`;
- a successful B5 catalog read of that bundle, with the M7
  product-additive metadata visible and no
  `MalformedBundleError`.

---

## 9. Troubleshooting

### 9.1 401 Unauthorized on a write
- The `X-Demo-User-Email` header is missing, unknown, or
  inactive. Pick one of the three seeded emails from §3.2
  in the user switcher (or `-H` flag). Re-run the seed if
  the DB volume was wiped (`docker compose down -v`).

### 9.2 409 `INCIDENT_STATUS_NOT_EXPORTABLE`
- The incident is still `OPEN`, `WAITING_HUMAN`, or
  `ACTION_SUBMITTED`. Walk through steps 5–9 in §5 first;
  the Evidence export panel disables its submit until
  `RESOLVED` or `CLOSED`, but the backend remains
  authoritative.

### 9.3 409 "bundle directory already exists" (or similar)
- The deterministic `bundle_id` for this incident already
  exists under the export root. The M7.2b writer never
  overwrites. Either inspect the existing bundle (it is
  identical by construction for the same snapshot) or
  remove the directory if you intentionally want to
  re-export a regenerated snapshot.

### 9.4 B5 cannot see the new bundle
- Almost always the §4.4 mismatch: the Operations API in
  Compose writes inside the container at `/app/bundles`,
  but B5 mounts the host's `./bundles/`. Use Option A from
  §4.4 (run Operations API on the host with
  `OPERATIONS_EVIDENCE_EXPORT_ROOT="$PWD/bundles"`), or
  copy the bundle out:
  `docker compose cp operations_api:/app/bundles/<bundle_id> ./bundles/`.

### 9.5 Seed data not present (404 on stockout-candidates / unknown demo user)
- Re-run the seed (§4.3). Check it against the live DB:
  `psql ... -c "SELECT email FROM users;"` should list the
  three seeded emails.

### 9.6 Database not migrated
- `alembic -c backend_ops/alembic.ini heads` must report
  `0013_evidence_exports (head)`. If it reports a different
  head, run `alembic ... upgrade head` (§4.2).

### 9.7 Operator Console hits the wrong API
- The Operator Console reads `OPERATIONS_API_BASE_URL`
  (`frontend_ops/next.config.js`) at build / dev start.
  Inside Compose it is `http://operations_api:8002`; for
  Option A (host-mode API) export
  `OPERATIONS_API_BASE_URL=http://localhost:8002` before
  starting the Operator Console.

### 9.8 B5 link from the export panel points at the wrong host
- Override at build / dev time with
  `NEXT_PUBLIC_B5_BASE_URL`. The default is
  `http://localhost:3000` (the local Compose `frontend`
  port).

### 9.9 Port conflicts
- The stack uses 5432 / 8001 / 8002 / 3000 / 3100. Stop any
  other Postgres or Next.js processes on those ports, or
  remap them in `docker-compose.yml` (out of scope for this
  runbook).

---

## 10. Safety / boundary notes — what this demo does not prove

- **Not a production deployment.** No load balancer, no
  TLS termination, no multi-tenant isolation, no resource
  limits, no horizontal scaling, no rate limiting beyond
  what FastAPI / uvicorn ship.
- **No OAuth / SSO.** Demo identity is a single
  `X-Demo-User-Email` header against a closed three-row
  user table. The header is convenience-only; ADR-005
  states this stack will swap to a real identity provider
  before any non-local deployment.
- **No real ERP / WMS / TMS integration.** Inventory,
  carriers, suppliers, warehouses, customer zones, and the
  candidate detector are all driven from the seeded
  `net_demo_stockout` network in Postgres. The action
  executor is a deterministic simulator, not a real
  outbound call.
- **No real LLM provider.** v0.1 is rules-first. No live
  model call, no API key, no prompt body, no raw response,
  no chain-of-thought is stored. The product evidence
  bundle's `extra="forbid"` posture rejects any drifted key
  at the API boundary.
- **No autonomous execution without governance.** Every
  `execute-action` requires the M5.2 precondition contract
  to pass; `HUMAN_REQUIRED` policy decisions cannot be
  bypassed in the UI or the API.
- **`ObservedOutcome` is operational evidence — never
  `OracleTruth`.** RFC §15.3 #3 and
  [docs/product/PRODUCTIZATION_BOUNDARY.md](PRODUCTIZATION_BOUNDARY.md)
  §2.4 forbid treating recorded outcomes as benchmark
  truth, and the M7 export contract §10 rejects oracle /
  L1-case fields at the bundle layer.
- **B5 is read-only.** The B5 BFF exposes only `GET`
  routes; the route-scan test gates this.
- **Existing showcase bundles are not mutated.** The M7
  writer creates new directories under the configured
  export root and never overwrites; the showcase fixtures
  under `bundles/` from earlier milestones remain
  authoritative for the research-side demo.

---

## 11. Relationship to M8

M7.8 is the **technical local runbook** for the M7
product / evidence bridge. It exists so an engineer with
this repo and a laptop can drive the supervised stockout
lifecycle end-to-end, observe the audit + evidence trail,
and confirm B5 can review the exported bundle.

**M8 still owns** portfolio packaging, the consumer-facing
product README, the demo script, the architecture diagrams,
the screenshots, and the safe-claims narrative. None of
those artifacts are in scope for M7.8 and none are added
here.
