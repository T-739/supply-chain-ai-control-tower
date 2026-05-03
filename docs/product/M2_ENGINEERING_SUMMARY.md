# M2 Engineering Summary

**Workspace:** `supply-chain-ai-control-tower` (productization workspace
copied from the final course baseline `supply-chain-twin-D3_pathc`).
**Status:** M2 complete and closeout-audited. **M3 has not been started.**
This is a documentation-only summary; no code, B5, research, or data
files were modified to produce it.

For binding rules see [PRODUCTIZATION_BOUNDARY.md](PRODUCTIZATION_BOUNDARY.md).
For per-path ownership see [FILE_OWNERSHIP_MAP.md](FILE_OWNERSHIP_MAP.md).
For milestone acceptance see [PRODUCT_ACCEPTANCE_MATRIX.md](PRODUCT_ACCEPTANCE_MATRIX.md).
For the M0/M1 baseline this slice extends, see
[M0_M1_ENGINEERING_SUMMARY.md](M0_M1_ENGINEERING_SUMMARY.md).

---

## 1. Executive summary

M2 stands up the **Incident Store + Audit Backbone** — the
write-enabled middle layer of the productization story. After M1
provided a working FastAPI service skeleton + identity + four
empty operational tables, M2 puts business behavior on top of those
tables: operators can create incidents, append events, transition
status, sign decisions, read detail/queue/audit timelines, and the
DB itself rejects any attempt to rewrite the audit log.

What M2 changes versus M1:

| Aspect | M1 end state | M2 end state |
|---|---|---|
| `/ops` route count | 1 (`GET /ops/health`) | **8** |
| Write surface | none | 4 POST endpoints (no PUT/PATCH/DELETE) |
| Repository layer | absent | 5 repos (`incidents`, `events`, `audit_logs`, `human_decisions`, `users`); only `incidents.set_status` mutates |
| Service layer | absent | 4 services (`audit`, `events`, `incidents`, `human_decisions`) owning all business rules |
| Demo identity | seeded users only | `X-Demo-User-Email` header → seeded user; 401 on missing/unknown/inactive |
| Audit append-only | service-discipline only | enforced at **service**, **repo**, and **DB-trigger** layers |
| Alembic head | `0003_initial_ops_tables` | `0004_audit_logs_append_only` |
| Test count | 230 (1 skipped) | **548 (1 skipped)** + 8 live tests when `OPS_RUN_LIVE_DB_TESTS=1` |

Why this matters for productization: the audit-backbone is the
non-negotiable evidence layer that every M3+ feature plugs into.
A recommendation engine without an immutable record of its inputs,
its operator approval, its policy decision, and its eventual
outcome is just a chatbot. M2 makes that record real.

---

## 2. Scope and non-scope

### In scope

- Repository / service foundation under `backend_ops/app/`
  (`repositories/`, `services/`, `api/`, `core/`).
- Lazy DB session FastAPI dependency
  ([backend_ops/app/db/dependencies.py](../../backend_ops/app/db/dependencies.py)).
- Eight `/ops` routes for incident lifecycle (see §3).
- Demo identity dependency (`X-Demo-User-Email`).
- Alembic revision `0004_audit_logs_append_only` adding a
  PostgreSQL trigger that rejects UPDATE/DELETE on `audit_logs`.
- Domain exceptions + a tiny FastAPI exception handler
  ([backend_ops/app/core/error_handlers.py](../../backend_ops/app/core/error_handlers.py)).
- Product invariant test module
  ([backend_ops/tests/test_product_invariants_m2.py](../../backend_ops/tests/test_product_invariants_m2.py)).

### Out of scope (deferred to later milestones)

- **Recommendations / governance truth / policy gate** — M3.
- **Action execution** (action attempts, simulated execution) — M5.
- **Observed outcomes** + observed-vs-effective truth split — M5.
- **Evidence exporter** writing new bundles from Postgres — M7.
- **Operator Console (`frontend_ops/`)** — M4 (a fresh Next.js app,
  not an edit to the existing B5 `frontend/`).
- **DB-level append-only trigger for `human_decisions`** — service
  layer enforces it today; the DB-side trigger is a recommended
  follow-up before M5 (see §12).
- **DB role / grant hardening** — later milestone.
- **Pagination / cursors** for list and audit-timeline endpoints.
- **B5 read-only stack changes** — strictly forbidden; B5 GET-only
  scan must remain green.
- **L1 research core writes** — strictly forbidden; runtime never
  imports from `data/cases/`, `evaluation.py`, or
  `action_code_mapper.py`.

---

## 3. Final route surface

Eight routes under `/ops`, three of them GETs, four POSTs, no
PUT/PATCH/DELETE anywhere:

| Method | Path | Slice | Purpose |
|---|---|---|---|
| `GET`  | `/ops/health` | M1 | health + DB-config status |
| `POST` | `/ops/incidents` | **M2.2** | create incident (+ optional initial event), append audit row(s) |
| `GET`  | `/ops/incidents` | **M2.3** | queue list with `organization_id` / `status` / `severity` / `incident_type` filters |
| `GET`  | `/ops/incidents/{incident_id}` | **M2.4** | incident detail + event history |
| `POST` | `/ops/incidents/{incident_id}/events` | **M2.5** | append one event + one audit row |
| `POST` | `/ops/incidents/{incident_id}/status-transition` | **M2.6** | transition status; bumps `updated_at`; appends one audit row |
| `POST` | `/ops/incidents/{incident_id}/human-decision` | **M2.7** | append one signed decision + one audit row; requires `X-Demo-User-Email` |
| `GET`  | `/ops/incidents/{incident_id}/audit` | **M2.8** | append-only audit timeline ordered chronologically |

Confirmed live (`backend_ops.app.main:app` route iteration) and
locked by the M2 invariant suite
(`test_invariant_1_route_surface_matches_m2_contract` and
`test_invariant_1_no_put_patch_delete_under_ops`).

---

## 4. M2 slice-by-slice summary

### M2.1a — Operations repository / service foundation (`c89439b`)

- **Goal:** Lay the seam M2.2+ plug HTTP routes into; no business
  endpoints yet.
- **Files introduced:**
  [backend_ops/app/db/dependencies.py](../../backend_ops/app/db/dependencies.py)
  (`get_db_session` lazy dep — engine built on first request, cached;
  commit on success, rollback on exception, close in all cases),
  [backend_ops/app/core/exceptions.py](../../backend_ops/app/core/exceptions.py)
  (`OperationsError`, `NotFoundError`, `ConflictError`),
  [backend_ops/app/repositories/](../../backend_ops/app/repositories/)
  (`incidents.py`, `events.py`, `audit_logs.py`, `human_decisions.py`,
  `users.py`),
  [backend_ops/app/services/](../../backend_ops/app/services/)
  (`audit.py`, `incidents.py`).
- **Behavior:** Repos expose insert/read helpers only for the
  append-only tables; `incidents` has `add` / `get_by_id` / `list_all`.
  Services do not call `commit` / `rollback`. Only `audit_service.append_audit_log`
  writes to `audit_logs`.
- **Tests:**
  [test_db_dependency.py](../../backend_ops/tests/test_db_dependency.py),
  [test_repositories.py](../../backend_ops/tests/test_repositories.py),
  [test_services.py](../../backend_ops/tests/test_services.py).
- **Deferred:** every business endpoint.

### M2.2 — `POST /ops/incidents` (`c6cddaf`)

- **Goal:** Minimal incident-creation endpoint with optional initial
  event, all writes transactional.
- **Files introduced/modified:**
  [backend_ops/app/api/incidents.py](../../backend_ops/app/api/incidents.py),
  [backend_ops/app/core/ids.py](../../backend_ops/app/core/ids.py)
  (`generate_id(prefix)`, `generate_incident_id`, `generate_event_id`,
  `generate_audit_log_id`),
  [backend_ops/app/services/incidents.py](../../backend_ops/app/services/incidents.py)
  (`create_incident`, `CreatedIncident` dataclass), schema additions
  (`IncidentCreateRequest` with `extra="forbid"`,
  `InitialEventCreateRequest`, `IncidentCreateResponse`),
  router wired into [main.py](../../backend_ops/app/main.py).
- **Behavior:** When `initial_event` is supplied, writes 1 incident +
  1 event + **2** audit rows (`incident.created` + `incident.event.appended`)
  per ADR-004. Otherwise 1 audit row. ID generation isolated in
  `core/ids.py`; service accepts explicit IDs for deterministic
  unit-tests.
- **Tests:**
  [test_incidents_api.py](../../backend_ops/tests/test_incidents_api.py),
  [test_ids.py](../../backend_ops/tests/test_ids.py).
- **Deferred:** list / detail / append-event / status / human-decision
  routes; demo identity for the create flow (still SYSTEM actor —
  see §12).

### M2.3 — `GET /ops/incidents` (`4055171`)

- **Goal:** Operator Console queue read with simple equality filters.
- **Files modified:**
  [backend_ops/app/repositories/incidents.py](../../backend_ops/app/repositories/incidents.py)
  (`list_all` extended with `severity` / `incident_type` filters and
  flipped to `created_at DESC, id ASC`),
  [services/incidents.py](../../backend_ops/app/services/incidents.py)
  (`list_incidents` thin pass-through), `IncidentListResponse{items, count}`,
  route handler + invalid-status-as-422 via existing `IncidentStatus`
  literal.
- **Behavior:** Filters are AND-combined; missing filters ignored.
  No pagination (single-page response is fine for v0.1; M4 may revisit).
- **Tests:** extended `test_incidents_api.py`.
- **Deferred:** pagination, text search, joins.

### M2.4 — `GET /ops/incidents/{incident_id}` (`5336738`)

- **Goal:** Operator Console detail page (incident + event history).
- **Files introduced/modified:**
  [backend_ops/app/core/error_handlers.py](../../backend_ops/app/core/error_handlers.py)
  (`install_error_handlers(app)` mapping `NotFoundError` → 404 and
  `ConflictError` → 409), `IncidentDetailResponse{incident, events}`,
  `incidents_service.get_incident_detail` + `IncidentDetail` dataclass,
  GET route raising `NotFoundError` on missing id.
- **Behavior:** Events ordered ascending by `received_at`, then `id`.
  Audit logs / human decisions / recommendations / actions / outcomes
  deliberately excluded — each future read endpoint owns its own
  schema.
- **Tests:** detail tests in `test_incidents_api.py` (response shape,
  ordering, 404, no future-collection leakage, transactional 404
  path).
- **Deferred:** audit-timeline (M2.8), recommendation field (M3+).

### M2.5 — `POST /ops/incidents/{incident_id}/events` (`0d7109e`)

- **Goal:** Dedicated long-term ingestion path per ADR-004.
- **Files introduced:**
  [backend_ops/app/services/events.py](../../backend_ops/app/services/events.py)
  (shared `build_event` constructor + `append_event` workflow +
  `EVENT_APPENDED_AUDIT_NAME = "incident.event.appended"` constant +
  `AppendedEvent` dataclass), `EventAppendRequest` /
  `EventAppendResponse{event, audit_log_id}` schemas, route handler.
- **Behavior:** Verifies incident exists (`NotFoundError` → 404),
  appends one event + one audit row in the same transaction. Refactors
  M2.2 to call `events_service.build_event` and reuse the shared
  audit-name constant; M2.2 tests remain green.
- **Tests:** append-event tests in `test_incidents_api.py` (happy
  path, 404, 422 for invalid `source_type` / extras / missing
  `event_type`, fake-session detail-after-append integration).
- **Deferred:** demo identity (still SYSTEM actor — see §12); bulk
  importers (M6.3 / M6.4).

### M2.6 — `POST /ops/incidents/{incident_id}/status-transition` (`ae4adaf`)

- **Goal:** First (and only) lifecycle mutation surface.
- **Files modified:**
  [repositories/incidents.py](../../backend_ops/app/repositories/incidents.py)
  (`set_status` mutates only `incident.status` + `incident.updated_at`),
  [services/incidents.py](../../backend_ops/app/services/incidents.py)
  (`ALLOWED_INCIDENT_TRANSITIONS` graph, `_utc_now()` test seam,
  `_validate_transition`, `transition_incident_status`,
  `STATUS_TRANSITIONED_AUDIT_NAME`, `TransitionedIncident` dataclass),
  `IncidentStatusTransitionRequest` / `IncidentStatusTransitionResponse`
  schemas, route handler.
- **Strict v0.1 graph** (CLOSED is terminal):
  - `OPEN → WAITING_HUMAN | RESOLVED`
  - `WAITING_HUMAN → ACTION_SUBMITTED | RESOLVED`
  - `ACTION_SUBMITTED → RESOLVED`
  - `RESOLVED → CLOSED`
- **Behavior:** Same-status or otherwise illegal transitions raise
  `ConflictError` → 409. Each transition appends one
  `incident.status.transitioned` audit row. Bumps `updated_at` to
  the supplied or current UTC timestamp. Does not run actions.
- **Tests:** `test_incidents_api.py` (parametrized over the six
  legal edges + 8 illegal jumps; service-level direct-call;
  graph-lock test).
- **Deferred:** demo identity for transitions (still SYSTEM actor).

### M2.7 — `POST /ops/incidents/{incident_id}/human-decision` + demo identity (`ea11500`)

- **Goal:** First operator-identity-aware write path; ADR-005 demo
  identity wired end-to-end for human signing.
- **Files introduced/modified:**
  [backend_ops/app/api/dependencies.py](../../backend_ops/app/api/dependencies.py)
  (`DEMO_USER_HEADER_NAME = "X-Demo-User-Email"`, `resolve_demo_user`
  with 401 on missing / unknown / inactive),
  [services/human_decisions.py](../../backend_ops/app/services/human_decisions.py)
  (`sign_decision`, `SignedDecision`, `DECISION_TYPES_REQUIRING_RATIONALE = {REJECT, OVERRIDE}`,
  `HUMAN_DECISION_SIGNED_AUDIT_NAME`),
  `HumanDecisionCreateRequest` / `HumanDecisionCreateResponse` schemas,
  `core/ids.generate_human_decision_id` (`hdec_<32hex>`).
- **Behavior:** Snapshots `user.role.name` into `human_decisions.role`
  so role rotations after the decision do not rewrite history.
  REJECT / OVERRIDE require non-empty rationale (whitespace stripped);
  APPROVE / REQUEST_MORE_INFO may omit. Audit row uses
  `actor_type="USER"`, `actor_id=user.id`. Does NOT mutate incident
  status (M2.6 owns that). Does NOT execute any action (M5 owns that).
- **Tests:**
  [test_human_decisions_api.py](../../backend_ops/tests/test_human_decisions_api.py)
  (31 tests covering identity 401s, all decision_type happy paths,
  rationale rule, 404, 422, service-level direct calls, AST scans).
- **Deferred:** action execution (M5); DB-level append-only trigger
  for `human_decisions` (recommended pre-M5 follow-up — see §12).

### M2.8 — `GET /ops/incidents/{incident_id}/audit` (`ee4919f`)

- **Goal:** Read-only audit timeline so the operator console can
  render a forward-chronological evidence trail.
- **Files modified:**
  `AuditTimelineResponse{items, count}` schema, `incidents_service.get_audit_timeline`
  (calls `get_incident_or_raise` first, then `audit_logs_repo.list_for_incident`),
  GET route handler.
- **Behavior:** Rows ordered `created_at ASC, id ASC`. Excludes
  events / human decisions / recommendations / actions / outcomes —
  only audit. 404 when incident missing. Reading the timeline does
  NOT append audit (locked by invariant 11).
- **Tests:** audit-timeline tests in `test_incidents_api.py`
  (4-shape ordering check that includes all four M2 audit
  event_names; service-level direct call; transactional 404).
- **Deferred:** pagination; cross-incident timelines.

### M2.9 — Product invariant suite (`c535a20`)

- **Goal:** Single readable home for the cross-cutting M2 invariants
  so future drift fails one diagnostic, not twelve.
- **Files introduced:**
  [backend_ops/tests/test_product_invariants_m2.py](../../backend_ops/tests/test_product_invariants_m2.py)
  (12 invariant categories — see §11).
- **Behavior:** Pure AST / `app.routes` inspection; no live DB. No
  application code changed.
- **Tests:** itself — adds **117** parametrized tests on top of
  the per-endpoint suites.
- **Deferred:** invariant 13 (M2.10 migration presence) was added
  in M2.10 below.

### M2.10 — `audit_logs` append-only DB hardening v1 (`e01d55a`)

- **Goal:** Third leg of the audit append-only contract — DB-side
  rejection of UPDATE/DELETE on `audit_logs`.
- **Files introduced:**
  [backend_ops/alembic/versions/0004_audit_logs_append_only.py](../../backend_ops/alembic/versions/0004_audit_logs_append_only.py)
  (`prevent_audit_logs_update_delete()` PL/pgSQL function +
  `audit_logs_append_only_trigger` BEFORE UPDATE OR DELETE trigger).
  Static assertions in
  [test_alembic_revisions.py](../../backend_ops/tests/test_alembic_revisions.py),
  [test_alembic_scaffold.py](../../backend_ops/tests/test_alembic_scaffold.py),
  [test_product_invariants_m2.py](../../backend_ops/tests/test_product_invariants_m2.py)
  (invariant 13). Three new gated live tests in
  [test_live_db_infra.py](../../backend_ops/tests/test_live_db_infra.py)
  (UPDATE rejected, DELETE rejected, INSERT still works).
- **Behavior:** `RAISE EXCEPTION 'audit_logs is append-only; UPDATE is not allowed'`
  with SQLSTATE `P0001`; mirrors the message for DELETE. Downgrade
  drops the trigger then the function (`IF EXISTS`).
- **Discovered + fixed issue:** the original revision id
  `0004_audit_logs_append_only_trigger` was 35 chars and overflowed
  Postgres' default `alembic_version.version_num VARCHAR(32)`,
  failing live `alembic upgrade head` with `value too long for type
  character varying(32)`. Renamed to `0004_audit_logs_append_only`
  (27 chars). Added a permanent regression guard
  (`test_every_revision_id_fits_alembic_version_num`) that walks
  every revision via `ScriptDirectory.walk_revisions()` and rejects
  any id > 32 chars.
- **Tests:** static — new revision file content checks; live —
  3 new tests under env-var gate (run when `OPS_RUN_LIVE_DB_TESTS=1`
  + `OPS_DATABASE_URL`).
- **Deferred:** identical trigger pattern for `human_decisions`;
  DB-level `actor_type='USER' → actor_id IS NOT NULL` cross-column
  check; DB role/grant hardening.

---

## 5. Data and truth semantics

M2 keeps the truth-types from the RFC cleanly separated:

| Concept | Where it lives in M2 | Notes |
|---|---|---|
| **Incident** | `incidents` table; mutated only by `incidents_repo.set_status` (status + updated_at) | Lifecycle owned by M2.6; everything else read-only at the repo level. |
| **Event** | `events` table; insert + read only | Append-only per ADR-004. Initial events flow in via `POST /ops/incidents`; later events via `POST /ops/incidents/{id}/events`. |
| **AuditLog** | `audit_logs` table; insert + read only | Append-only at three layers (service / repo / DB trigger). The single source of truth for the audit timeline endpoint. |
| **HumanDecision** | `human_decisions` table; insert + read only | Service rule enforces RFC §6.4 immutability; new decisions append a new row. DB-level trigger is a deferred follow-up. |
| **Status transition** | A mutation to `incidents.status` + `updated_at` plus an `incident.status.transitioned` audit row. | The only mutation path on incidents. The audit row is the canonical record of the transition. |
| **Audit timeline** | A read-only chronological projection over `audit_logs` for one incident. | `GET /ops/incidents/{incident_id}/audit`. |

What is **still not part of M2**:

- **Recommendation** / **GovernanceTruth** / **EffectiveDecision** —
  M3. No `recommendations` table, no `policy_decisions` table, no
  `run-recommendation` endpoint exists.
- **Policy gate** (`AUTO_EXECUTE | HUMAN_REQUIRED`) — M3. No code
  references either token in the runtime.
- **Action attempt** + simulated execution — M5. No
  `action_attempts` table, no `execute-action` route.
- **ObservedOutcome** / `OracleTruth` separation — M5 + research-side.
  No `observed_outcomes` table; `data/cases/` remains untouched.
- **Evidence bundle export** — M7. Bundles still ship from B5 only.

---

## 6. Repository / service / route architecture

The shape M1 set up and M2 filled in:

```
HTTP request
    │
    ▼
 FastAPI route (api/incidents.py, api/health.py)
    ├── reads request body (Pydantic write schema, extra="forbid")
    ├── generates IDs via core/ids.py
    └── calls service
          │
          ▼
       Service (services/{incidents,events,human_decisions,audit}.py)
          ├── enforces business rules (transitions, rationale, append-only ordering)
          ├── flushes once for server defaults
          └── calls repository
                │
                ▼
             Repository (repositories/*.py)
                └── thin SQLAlchemy `add` / `select` / `get`; never commits
                      │
                      ▼
                   Session yielded by Depends(get_db_session)
                      └── commits on success, rolls back on exception, always closes
```

### Discipline locked by tests

| Layer | Rule | Where it's verified |
|---|---|---|
| Routes | Thin: generate IDs, validate via schema, delegate to service, translate ORM → response. | `test_incidents_api.py`, `test_human_decisions_api.py`, M2 invariant suite. |
| Services | Own business rules; never call `commit` / `rollback`; flush once where server defaults are needed. | M2 invariant 6 (`test_invariant_6_no_commit_or_rollback_in_api_services_repos`). |
| Repos (append-only) | `events`, `audit_logs`, `human_decisions` expose exactly `{add, get_by_id, list_for_incident}` — no update / delete / remove. | M2 invariant 4. |
| Repos (incidents) | `add`, `get_by_id`, `list_all`, **`set_status`** only. | M2 invariants 4, 5. |
| Mutation surface | Only `incidents_repo.set_status`; AST inspection proves it assigns only `incident.status` and `incident.updated_at`. | M2 invariant 5. |
| Transaction | Owned exclusively by `db/dependencies.get_db_session`. | M2 invariant 6. |

### Error handling

[backend_ops/app/core/error_handlers.py](../../backend_ops/app/core/error_handlers.py)
maps domain exceptions to HTTP responses:

- `NotFoundError` → 404
- `ConflictError` → 409

Routes raise the typed exception; the handler returns
`{"detail": "<message>"}` matching FastAPI's default validation /
HTTPException shape so clients can use one parser.

---

## 7. Audit backbone

Every product write appends exactly one audit row (with the
intentional exception of `POST /ops/incidents` carrying an initial
event, which writes two — one for the incident, one for the event,
per ADR-004 so the timeline renders them as distinct entries).

### Closed audit event vocabulary

Locked by M2 invariant 7 — any other `incident.*` constant in
`services/` is a regression:

| Event name | Slice | Audit actor |
|---|---|---|
| `incident.created` | M2.2 | `SYSTEM` (no demo-user yet on this path) |
| `incident.event.appended` | M2.2 (initial event) + M2.5 | `SYSTEM` |
| `incident.status.transitioned` | M2.6 | `SYSTEM` |
| `incident.human_decision.signed` | M2.7 | **`USER`** with `actor_id = user.id` |

### Write-path → audit-row mapping

| Write path | Rows written |
|---|---|
| `POST /ops/incidents` (no initial event) | 1 incident + 1 audit (`incident.created`) |
| `POST /ops/incidents` (with initial event) | 1 incident + 1 event + 2 audits (`incident.created`, `incident.event.appended`) |
| `POST /ops/incidents/{id}/events` | 1 event + 1 audit (`incident.event.appended`) |
| `POST /ops/incidents/{id}/status-transition` | mutation of 1 incident (`status` + `updated_at`) + 1 audit (`incident.status.transitioned`) |
| `POST /ops/incidents/{id}/human-decision` | 1 human decision + 1 audit (`incident.human_decision.signed`) |
| `GET /ops/incidents/{id}/audit` | (read-only — appends nothing; locked by invariant 11) |

Locked by M2 invariant 8 (parametrized AST count of
`append_audit_log` calls in each write service function).

### Append-only enforcement at three layers

1. **Service layer** — the only write seam is
   `audit_service.append_audit_log`; no service exposes
   `update_audit_log` / `delete_audit_log`. M2 invariants 4, 6, 8.
2. **Repository layer** — `audit_logs_repo` exposes only
   `{add, get_by_id, list_for_incident}`. M2 invariants 4, 5.
3. **Database layer** — `audit_logs_append_only_trigger` (BEFORE
   UPDATE OR DELETE) raises with SQLSTATE `P0001` and message
   `audit_logs is append-only; UPDATE/DELETE is not allowed`. M2
   invariant 13 + live tests
   `test_live_audit_logs_update_is_rejected_by_trigger` /
   `test_live_audit_logs_delete_is_rejected_by_trigger` /
   `test_live_audit_logs_insert_still_works_with_trigger`.

---

## 8. Human decision governance

Per ADR-005 + RFC §6.4. Implemented by
[services/human_decisions.py](../../backend_ops/app/services/human_decisions.py)
and [api/dependencies.py](../../backend_ops/app/api/dependencies.py).

### Demo identity flow

- Header name: **`X-Demo-User-Email`** (constant
  `DEMO_USER_HEADER_NAME` in `api/dependencies.py`; locked by
  invariant 10).
- Resolution: `users_repo.get_by_email(session, email)`; locked by
  invariant 10's AST inspection.
- 401 on missing header, unknown email, or `is_active=False` user;
  locked by both `test_human_decisions_api.py` and a duplicated
  short check inside the M2 invariant suite.
- No password / session / OAuth / refresh tokens.

### Service rules

| Decision type | Rationale required? | Audit row |
|---|---|---|
| `APPROVE` | no | `incident.human_decision.signed` |
| `REJECT` | **yes** (raises `ConflictError` → 409 if missing or whitespace-only) | same |
| `OVERRIDE` | **yes** (same rule) | same |
| `REQUEST_MORE_INFO` | no | same |

`DECISION_TYPES_REQUIRING_RATIONALE = {"REJECT", "OVERRIDE"}` is
locked by invariant 9.

### Role snapshot

The user's role name (e.g. `"OPS_MANAGER"`) is copied into
`human_decisions.role` at sign time. Future role rotations on the
`users` table do not rewrite the historical decision — RFC §6.4's
audit-grade record requires this.

### What signing does NOT do

- Does NOT mutate incident status (lifecycle is M2.6's territory).
  Locked by invariant 9
  (`test_invariant_9_human_decision_service_does_not_mutate_incident`).
- Does NOT execute any action. The service module imports nothing
  named `execute_action` or `action_executor`. Locked by invariant 9.
- Does NOT modify or delete prior decisions. New signings always
  append a new `human_decisions` row.

---

## 9. Alembic / database state

### Revision chain

```
base
  └─ 0001_baseline                     (M1.4 — empty)
       └─ 0002_identity_tables          (M1.5 — organizations, roles, users)
            └─ 0003_initial_ops_tables  (M1.6 — incidents, events, audit_logs, human_decisions)
                 └─ 0004_audit_logs_append_only  ← head (M2.10)
```

Verified via `alembic -c backend_ops/alembic.ini heads` →
`0004_audit_logs_append_only (head)`.

### What 0004 does

- **upgrade()** — creates PL/pgSQL function
  `prevent_audit_logs_update_delete()` (`RAISE EXCEPTION ... USING
  ERRCODE = 'P0001'` for both `TG_OP = 'UPDATE'` and `TG_OP = 'DELETE'`)
  and a `BEFORE UPDATE OR DELETE` row-level trigger
  `audit_logs_append_only_trigger` on `audit_logs`.
- **downgrade()** — `DROP TRIGGER IF EXISTS ... ON audit_logs;` then
  `DROP FUNCTION IF EXISTS prevent_audit_logs_update_delete();`.
- **Does not** create/alter tables, add/drop columns, or touch any
  table other than `audit_logs`. Locked by
  `test_0004_creates_no_tables_and_no_columns` and
  `test_0004_does_not_touch_human_decisions_or_future_tables`.
- **Postgres-specific.** Operations API ships against PostgreSQL
  only per ADR-003.

### The 32-char revision id incident

The original M2.10 revision id was
`0004_audit_logs_append_only_trigger` (35 chars). Alembic stores
revision ids in `alembic_version.version_num` which is `VARCHAR(32)`
on PostgreSQL. The first live `alembic upgrade head` against real
Postgres failed with:

```
value too long for type character varying(32)
[SQL: UPDATE alembic_version SET version_num='0004_audit_logs_append_only_trigger' ...]
```

**Fix:** the migration file was renamed to
`0004_audit_logs_append_only.py` and the in-file `revision` constant
was shortened to `"0004_audit_logs_append_only"` (27 chars). Trigger
function (`prevent_audit_logs_update_delete`) and trigger name
(`audit_logs_append_only_trigger`) were untouched — those live in
`pg_proc` / `pg_trigger` and have no 32-char limit. SQL behavior is
identical.

**Permanent guard:**
`test_every_revision_id_fits_alembic_version_num` in
`test_alembic_revisions.py` walks every revision via
`ScriptDirectory.walk_revisions()` and asserts each id ≤ 32 chars,
so this regression cannot recur silently.

### Live DB result

`docker compose up -d postgres` was already running locally
(`localhost:5432` reachable), so the gated suite was executed:

```
$ OPS_RUN_LIVE_DB_TESTS=1 \
  OPS_DATABASE_URL=postgresql+psycopg://control_tower:control_tower@localhost:5432/control_tower \
  python3 -m pytest backend_ops/tests/test_live_db_infra.py -q
8 passed in 8.01s
```

The 8 live tests cover M1.9 baseline (5 tests:
downgrade-base + upgrade-head reaches `0004_audit_logs_append_only`,
seed idempotency, ADR-005 emails, ADR-007 stockout-only, every
incident has event + audit) plus M2.10 (3 tests: UPDATE rejected,
DELETE rejected, INSERT still works after both fail and roll back).

---

## 10. Boundary compliance

Verified by re-running the full audit against the current tree.

### B5 read-only

- `backend/tests/test_route_scan_get_only.py` — **2 passed** (no
  POST/PUT/PATCH/DELETE on the B5 BFF).
- No file under `backend/` modified at any point during M2.
- B5 frontend (`frontend/`) untouched.
- Bundles (`bundles/`) untouched; no new bundle directories
  produced (M7's exporter not yet present).

### L1 isolation (enforced in `backend_ops/app/`)

Tightened import grep over runtime:

```
^(from|import)\s+(backend|src|scripts|tools|data|evaluation|action_code_mapper)(\s|\.)
   excluding `backend_ops`
   → (no real forbidden imports)
```

Plus M2 invariants 3 (per-file AST scan) and 12 (no
future-milestone files / classes / functions / live routes). All
`data/cases` / `evaluation.py` / `action_code_mapper.py` mentions
in source live in protective module docstrings only.

### No bundles-as-DB confusion

Postgres remains the operations system of record (incidents, events,
audit logs, human decisions, identity). Bundles remain the read-only
evidence package format consumed by B5. The two stores are not
conflated; the M7 exporter that bridges them does not exist yet.

---

## 11. Test and invariant coverage

### Normal `backend_ops/tests` suite

```
$ python3 -m pytest backend_ops/tests -q
548 passed, 1 skipped in 1.09s
```

The skip is the env-var-gated module
[test_live_db_infra.py](../../backend_ops/tests/test_live_db_infra.py).
Test files relevant to M2:

| File | Concern |
|---|---|
| `test_db_dependency.py` | M2.1a lazy DB session dep, no engine at import. |
| `test_repositories.py` | M2.1a repo surface + append-only contracts. |
| `test_services.py` | M2.x route surface + service invariants. |
| `test_health.py` | Health route + M2.7 write-surface lock. |
| `test_seed_script_boundary.py` | Business-paths set + write-method set. |
| `test_ids.py` | M2.2 / M2.7 ID generator helpers. |
| `test_incidents_api.py` | M2.2 / M2.3 / M2.4 / M2.5 / M2.6 / M2.8 endpoints. |
| `test_human_decisions_api.py` | M2.7 endpoint + demo identity 401s + rationale rule. |
| `test_alembic_scaffold.py` | Versions directory contents. |
| `test_alembic_revisions.py` | Chain (0001→0002→0003→0004), 0004 structural assertions, ≤32-char revision-id guard. |
| `test_runtime_boundary.py` | Per-file AST scan over `backend_ops/app/`. |
| `test_product_invariants_m2.py` | The 13 cross-cutting M2 invariants (see below). |

### B5 GET-only

```
$ python3 -m pytest backend/tests/test_route_scan_get_only.py -q
2 passed in 0.15s
```

### M2 product invariant suite

[test_product_invariants_m2.py](../../backend_ops/tests/test_product_invariants_m2.py)
locks 13 invariants:

1. Route surface = exactly the eight M2 routes; no PUT/PATCH/DELETE.
2. B5 read-only (defensive: no `backend.` imports in
   `backend_ops/tests/`).
3. L1 isolation (no forbidden imports + no `data/cases` /
   `src/evaluation` / `src/action_code_mapper` strings outside
   docstrings).
4. Repository surface (4 repos × exact public-name set).
5. Mutation invariant — only `incidents.set_status`; AST-proven to
   touch only `incident.status` + `incident.updated_at`.
6. Transaction boundary — no `commit` / `rollback` in `api/`,
   `services/`, `repositories/`; sanity check that
   `db/dependencies.py` still calls them.
7. Audit event vocabulary closed at exactly 4 names.
8. Write-path audit invariant — exact `append_audit_log` call counts
   per write service function.
9. Human decision rules (`DECISION_TYPES_REQUIRING_RATIONALE` set;
   no incident mutation; no action execution; route returns 201).
10. Demo identity (`DEMO_USER_HEADER_NAME == "X-Demo-User-Email"`;
    `Depends(get_db_session)`; calls `users_repo.get_by_email`;
    three 401 cases).
11. Audit timeline read invariant — GET-only;
    `get_incident_or_raise` precedes `audit_logs_repo.list_for_incident`;
    no `append_audit_log` call.
12. No future-milestone leak (no files / classes / functions / live
    routes referencing recommendations / policy_decisions /
    action_attempts / observed_outcomes / etc.).
13. M2.10 migration present at canonical path with the trigger DDL
    markers.

### Live DB tests (gated)

```
$ OPS_RUN_LIVE_DB_TESTS=1 OPS_DATABASE_URL=... \
  python3 -m pytest backend_ops/tests/test_live_db_infra.py -q
8 passed in 8.01s
```

5 M1.9 tests + 3 M2.10 tests. Stays skipped without env vars.

---

## 12. Known risks / follow-ups

None of the items below block M3. They are tracked here so the next
slice does not lose visibility.

| Severity | Item | Notes / pre-conditions |
|---|---|---|
| **Medium** | M2.5 (append-event) and M2.6 (status-transition) — and the M2.2 create path — still record `actor_type="SYSTEM"` / `actor_id=None`. Only M2.7 uses the demo-identity dep. | Audit timeline mixes SYSTEM and USER actors for the same incident. **Should land before M4** (operator console makes actor identity user-visible). Mechanically simple: add `Depends(resolve_demo_user)` to those routes and pass `user.id` into the service. |
| **Medium** | `human_decisions` lacks a DB-level append-only trigger; only the M2.7 service rule enforces RFC §6.4 immutability. | M2.10 deliberately scoped to `audit_logs` only. Same trigger pattern is reusable. **Should land before M5** (action execution makes decision-tampering more consequential). |
| Low | `audit_logs.actor_id` is nullable for `actor_type="USER"` rows; no DB CHECK enforces the cross-column rule. The Python service always sets `actor_id=user.id`, so today this is theoretical. | Easy follow-up alongside the `human_decisions` trigger: a CHECK like `actor_type <> 'USER' OR actor_id IS NOT NULL`. |
| Low | `audit_logs.actor_id` is `String(128)` while `users.id` is `String(64)`. Widths are compatible but inconsistent. | Cosmetic; harmonize next time the schema is touched. |
| Low | No pagination on `GET /ops/incidents` or `GET /ops/incidents/{id}/audit`. v0.1 demo is small (≤ 6 seeded incidents). | `IncidentListResponse{items, count}` and `AuditTimelineResponse{items, count}` already leave shape room for cursors. M4 may revisit. |
| Low | M3 needs careful schema design. The detail response is currently flat `{incident, events}`; M3's recommendation could either grow `IncidentDetailResponse.recommendation: RecommendationRead | None = None` (forward-compatible since the model is `frozen` not `closed`) or live behind a separate `GET /ops/incidents/{id}/recommendation`. | Decide in M3.1 and lock with an invariant addition. |
| Low | The `_utc_now()` test seam currently lives only in `services/incidents.py`. M3 / M5 will likely add more wall-clock readers. | Promote to a shared `core/clock.py` when the second user appears, not before. |
| Low | `IncidentCreateRequest.id` allows callers to choose IDs. A duplicate ID surfaces as a `DBAPIError`, not a `ConflictError` → 409. | Currently fine because the route generates the ID when omitted. If M4 ever sends client-side IDs, wrap the insert in a uniqueness pre-check. |

---

## 13. M2 closeout verdict

**Ready for M3.**

### Conditions met

- All M2 deliverables in `PRODUCT_ACCEPTANCE_MATRIX.md` §M2 are
  present: 8-route surface; service + repository layers in place;
  `POST /ops/incidents`, `GET /ops/incidents`,
  `GET /ops/incidents/{id}`, `POST /ops/incidents/{id}/events`,
  status transition service, `POST /ops/incidents/{id}/human-decision`,
  `GET /ops/incidents/{id}/audit`, product invariant test suite, and
  the `audit_logs` UPDATE/DELETE-rejecting trigger.
- 548 backend_ops tests pass + 8 live DB tests pass + B5 GET-only
  scan passes.
- Boundary rules intact: no B5 modification, no L1 imports, no
  bundles mutation, no DB roles/grants, no migration head drift
  outside the locked chain.
- Audit append-only enforced at all three layers (service / repo /
  DB trigger) and verified live.
- ADR-003 (DB layer), ADR-004 (event append strategy), ADR-005
  (demo identity) are reflected in code and locked by invariants.

### What M3 should start with

Per `PRODUCT_ACCEPTANCE_MATRIX.md` §M3 and the deferred items in
§12 above:

1. **M3.1 — Truth schemas** (`OracleTruth`, `GovernanceTruth`,
   `EffectiveDecision`, `HumanSignedDecision`, `ObservedOutcome`)
   plus the RFC §10.4 field mapping per schema. The
   `HumanSignedDecision` schema should match the M2.7 row shape
   already in production.
2. **M3.2 — `recommendations` and `policy_decisions` tables**
   (Alembic revision `0005_*`). Use the now-locked ≤ 32-char
   revision-id rule; pick a short slug.
3. **M3.3 — Stockout rules kernel** (deterministic, evidence-backed,
   no LLM dependency yet).
4. **M3.4 — Policy gate** (`AUTO_EXECUTE | HUMAN_REQUIRED`); the
   `HUMAN_REQUIRED` route plugs naturally into the existing M2.7
   human-decision endpoint.
5. **M3.5 — `POST /ops/incidents/{id}/run-recommendation`**.

### Recommended (not blocking) sequencing tweak

Before M5 (action execution) lands, schedule two small follow-up
slices from §12:

- **M2.x-followup-A** — wire `Depends(resolve_demo_user)` onto the
  M2.2 / M2.5 / M2.6 write paths so the audit timeline reads
  consistently for operators.
- **M2.x-followup-B** — `human_decisions` append-only DB trigger
  using the M2.10 pattern.

These don't gate M3 but should be done before M5 changes the cost
of a missed boundary.

---

*Document generated 2026-05-03 against HEAD `e01d55a` (`feat:
harden audit logs append-only at DB level`). All commands cited
were re-run live for this summary; the live DB section reflects an
actual `OPS_RUN_LIVE_DB_TESTS=1` run against a local Postgres on
`localhost:5432`.*
