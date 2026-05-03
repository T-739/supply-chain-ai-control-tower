# M2 Closeout Audit

**Workspace:** `supply-chain-ai-control-tower` (productization workspace
copied from the final course baseline `supply-chain-twin-D3_pathc`).
**Audit date:** 2026-05-03.
**HEAD at audit time:** `e01d55a feat: harden audit logs append-only at DB level`.
**Status of working tree:** clean apart from the prior-task doc
`docs/product/M2_ENGINEERING_SUMMARY.md` (untracked) and this file
being written.
**Companion documents:**
[M2_ENGINEERING_SUMMARY.md](M2_ENGINEERING_SUMMARY.md) (engineering memo),
[PRODUCTIZATION_BOUNDARY.md](PRODUCTIZATION_BOUNDARY.md),
[PRODUCT_ACCEPTANCE_MATRIX.md](PRODUCT_ACCEPTANCE_MATRIX.md),
[M0_M1_ENGINEERING_SUMMARY.md](M0_M1_ENGINEERING_SUMMARY.md).

This document is the read-only evidence record for the M2 closeout. It
is intended as a future handoff artifact: every claim below cites a
command output collected during the audit, and the document does not
modify any application or test code.

---

## 1. Executive verdict

- **M2 is complete.** All slices M2.1a → M2.10 are landed and reflected
  in the route surface, alembic chain, and test suites.
- **M2 is ready for M3.**
- **No blockers remain.** The two **medium-severity** items in §11
  (demo identity not yet on M2.5/M2.6/M2.2 routes; `human_decisions`
  has no DB-level append-only trigger) are explicitly non-blocking
  for M3 and should be addressed before M4 / M5 respectively.
- All boundary rules from `PRODUCTIZATION_BOUNDARY.md` §2 / §4 are
  intact: no B5 modification, no L1 imports, no bundles-as-DB
  confusion, no PUT/PATCH/DELETE under `/ops`, transaction ownership
  centralized in `db/dependencies.get_db_session`.
- 548 normal `backend_ops` tests pass (1 skipped — the env-var-gated
  live module). 8 gated live-DB tests pass against a real Postgres
  on `localhost:5432`. B5 GET-only route scan (2 tests) passes.

---

## 2. Audit scope

This audit covers, with command-level evidence:

- **M2 route surface** — exact `/ops` endpoint set; HTTP method
  inventory.
- **B5 / L1 boundary** — read-only B5 BFF unchanged; runtime imports
  do not touch the L1 research core.
- **Transaction boundary** — `commit` / `rollback` ownership.
- **Audit append-only enforcement** at the service, repository, and
  database-trigger layers.
- **Human decision governance** — demo identity dependency, role
  snapshot, REJECT/OVERRIDE rationale rule, no action execution.
- **Alembic and live DB** — revision chain, current head, M2.10
  trigger behavior, the 32-char `version_num` issue and its fix.
- **Future-milestone leakage** — confirmation that M3 / M5 / M7
  concerns have not been implemented prematurely.
- **M3 readiness** — what M3 should start with and what to keep
  forbidden.

---

## 3. Command evidence

Each subsection below includes the command and the relevant excerpt
of its output. All commands were re-run against the current tree on
the audit date.

### 3.1 Git state

```
$ git status --short
?? docs/product/M2_ENGINEERING_SUMMARY.md
```

```
$ git log --oneline -15
e01d55a feat: harden audit logs append-only at DB level
c535a20 test: add M2 product invariant suite
ee4919f feat: add incident audit timeline endpoint
ea11500 feat: add human decision signing endpoint
ae4adaf feat: add incident status transition
0d7109e feat: add incident event append endpoint
5336738 feat: add incident detail endpoint
52f15f5 docs: add M0 M1 engineering summary
4055171 feat: add incident list endpoint
c6cddaf feat: add incident create endpoint
c89439b feat: add operations repository service foundation
c5c708d test: add live operations infra validation
52a4b6b feat: add operations API compose services
084ee86 feat: add deterministic operations demo seed
601e93c feat: add operations identity and initial ops tables
```

```
$ git diff --stat
(empty)

$ git diff --name-only
(empty)
```

The 10 visible M2 commits land in the expected M2.1a → M2.10 order,
plus the M0/M1 doc that was retroactively added.

### 3.2 Alembic

```
$ alembic -c backend_ops/alembic.ini heads
0004_audit_logs_append_only (head)

$ ls -1 backend_ops/alembic/versions
0001_baseline.py
0002_identity_tables.py
0003_initial_ops_tables.py
0004_audit_logs_append_only.py
```

Linear chain, head `0004_audit_logs_append_only`. The migration file
name uses the shortened slug (see §9 for the rename history).

### 3.3 Route surface

```
$ python3 - <<'PY'
from backend_ops.app.main import app
for route in app.routes:
    path = getattr(route, "path", "")
    methods = getattr(route, "methods", set())
    if path.startswith("/ops"):
        print(path, sorted(m for m in methods if m in {"GET","POST","PUT","PATCH","DELETE"}))
PY
/ops/health ['GET']
/ops/incidents ['POST']
/ops/incidents ['GET']
/ops/incidents/{incident_id}/events ['POST']
/ops/incidents/{incident_id}/human-decision ['POST']
/ops/incidents/{incident_id}/status-transition ['POST']
/ops/incidents/{incident_id}/audit ['GET']
/ops/incidents/{incident_id} ['GET']
```

8 routes total: 3 `GET`, 4 `POST`, 0 PUT/PATCH/DELETE. Matches §4.

### 3.4 Normal tests

Live-DB env vars explicitly unset before the run.

```
$ unset OPS_RUN_LIVE_DB_TESTS
$ unset OPS_DATABASE_URL
$ python3 -m pytest backend_ops/tests -q
... [100%]
548 passed, 1 skipped in 1.00s

$ python3 -m pytest backend/tests/test_route_scan_get_only.py -q
.. [100%]
2 passed in 0.15s
```

The single skip is the env-var-gated module
`backend_ops/tests/test_live_db_infra.py`; this is by design.

### 3.5 Boundary grep (forbidden imports + paths)

Naive grep returns matches that are entirely either (a) the project's
own `from backend_ops.app...` self-imports, or (b) protective
docstrings that reference forbidden paths to enforce the rule. A
tightened grep that excludes legitimate self-imports and only catches
real top-level forbidden imports returns nothing:

```
$ grep -RInE "^[[:space:]]*(from|import)[[:space:]]+(backend|src|scripts|tools|data|evaluation|action_code_mapper)([[:space:]]|\.)" backend_ops/app \
   | grep -vE "from backend_ops|import backend_ops"
(no real forbidden imports)
```

The naive raw output (unpacked here for traceability) shows the only
`data/cases` / `evaluation.py` / `action_code_mapper` mentions live
in module docstrings (`backend_ops/app/main.py:7-8`, `seed/demo_seed.py:6-7`),
and every `from backend...` line continues with `_ops.app.…` (i.e.
the project's own package).

### 3.6 Transaction / mutation grep

```
$ grep -RInE "commit\(|rollback\(|delete\(|\.delete|def delete|def remove|def drop|def patch" \
    backend_ops/app/repositories backend_ops/app/services backend_ops/app/api
(no matches)

$ grep -RInE "def .*update|def .*set|\.update\(|update\(" \
    backend_ops/app/repositories backend_ops/app/services
backend_ops/app/repositories/incidents.py:67:def set_status(
```

Zero `commit()` / `rollback()` / `delete*` / `remove*` / `drop*` /
`patch*` references in the api / services / repositories layers. The
single `set_status` hit is the M2.6 lifecycle mutator — the only
allowed repository write surface beyond `add` / `get_by_id` /
`list_*`.

### 3.7 Future-milestone leak grep

```
$ grep -RInE "run-recommendation|recommendation|policy_decision|action_attempt|observed_outcome|execute-action|record-outcome|export-bundle|networks|inventory|AUTO_EXECUTE|HUMAN_REQUIRED" \
    backend_ops/app backend_ops/alembic/versions
backend_ops/app/seed/demo_seed.py:96:# recommendation kernel.
backend_ops/app/models/operations.py:68:    # in this slice because supply_networks does not exist yet.
backend_ops/app/schemas/operations.py:176:    (M2.8), human decisions (M2.7), recommendations / policy
backend_ops/app/api/incidents.py:293:    timeline. Audit logs / human decisions / recommendations are
backend_ops/alembic/versions/0004_audit_logs_append_only.py:33:- Triggers for `recommendations` / `policy_decisions` /
backend_ops/alembic/versions/0004_audit_logs_append_only.py:34:  `action_attempts` / `observed_outcomes` — those tables do not
```

Six matches, all inside docstrings or comments framing future work
as out-of-scope. **No live route, schema, model, or service
implementation references future-milestone concepts.** Confirmed by
M2 invariant 12 in `test_product_invariants_m2.py`.

### 3.8 Audit trigger static check

The full body of [backend_ops/alembic/versions/0004_audit_logs_append_only.py](../../backend_ops/alembic/versions/0004_audit_logs_append_only.py)
was inspected. Key markers:

- `revision: str = "0004_audit_logs_append_only"` (27 chars)
- `down_revision: Union[str, None] = "0003_initial_ops_tables"`
- `_TRIGGER_FUNCTION_NAME = "prevent_audit_logs_update_delete"`
- `_TRIGGER_NAME = "audit_logs_append_only_trigger"`
- Function body: `RAISE EXCEPTION 'audit_logs is append-only; UPDATE is not allowed' USING ERRCODE = 'P0001'` (and matching DELETE branch).
- Trigger DDL: `CREATE TRIGGER {name} BEFORE UPDATE OR DELETE ON audit_logs FOR EACH ROW EXECUTE FUNCTION {function}();`.
- `downgrade()`: `DROP TRIGGER IF EXISTS ... ON audit_logs;` then `DROP FUNCTION IF EXISTS prevent_audit_logs_update_delete();`.

Forbidden-token grep against just the migration body:

```
$ grep -RInE "human_decisions|recommendations|policy_decisions|action_attempts|observed_outcomes|CREATE TABLE|ALTER TABLE|ADD COLUMN|DROP COLUMN" \
    backend_ops/alembic/versions/0004_audit_logs_append_only.py
backend_ops/alembic/versions/0004_audit_logs_append_only.py:29:- Append-only trigger for `human_decisions` (RFC §6.4 immutability).
backend_ops/alembic/versions/0004_audit_logs_append_only.py:33:- Triggers for `recommendations` / `policy_decisions` /
backend_ops/alembic/versions/0004_audit_logs_append_only.py:34:  `action_attempts` / `observed_outcomes` — those tables do not
```

All three matches live inside the module docstring's "Out of scope
(deferred)" section. No `CREATE TABLE`, `ALTER TABLE`, `ADD COLUMN`,
or `DROP COLUMN` anywhere in the migration.

### 3.9 Live DB result

Local Postgres was reachable on the audit host
(`nc -z localhost 5432` succeeded; container left over from earlier
manual M2.10 verification). The gated suite was executed:

```
$ OPS_RUN_LIVE_DB_TESTS=1 \
  OPS_DATABASE_URL=postgresql+psycopg://control_tower:control_tower@localhost:5432/control_tower \
  python3 -m pytest backend_ops/tests/test_live_db_infra.py -q
........ [100%]
8 passed in 8.73s
```

The eight tests cover (per the file body):

- M1.9 baseline (5): `alembic downgrade base` + `alembic upgrade head`
  reaches `0004_audit_logs_append_only`; seed runs idempotently;
  ADR-005 emails present; ADR-007 stockout-only invariant;
  every-incident-has-event-and-audit.
- M2.10 trigger (3): `test_live_audit_logs_update_is_rejected_by_trigger`,
  `test_live_audit_logs_delete_is_rejected_by_trigger`, and
  `test_live_audit_logs_insert_still_works_with_trigger`. All three
  assert against a real Postgres trigger raising the expected
  `audit_logs is append-only; UPDATE/DELETE is not allowed` message.

---

## 4. M2 route surface verification

The eight `/ops` routes registered on the live FastAPI app:

| # | Method | Path | Slice |
|---|---|---|---|
| 1 | `GET`  | `/ops/health` | M1 |
| 2 | `POST` | `/ops/incidents` | M2.2 |
| 3 | `GET`  | `/ops/incidents` | M2.3 |
| 4 | `GET`  | `/ops/incidents/{incident_id}` | M2.4 |
| 5 | `POST` | `/ops/incidents/{incident_id}/events` | M2.5 |
| 6 | `POST` | `/ops/incidents/{incident_id}/status-transition` | M2.6 |
| 7 | `POST` | `/ops/incidents/{incident_id}/human-decision` | M2.7 |
| 8 | `GET`  | `/ops/incidents/{incident_id}/audit` | M2.8 |

**Confirmed: no PUT, no PATCH, no DELETE on any `/ops` path.** This
is locked structurally by:

- `backend_ops/tests/test_health.py::test_only_expected_write_routes_registered`
- `backend_ops/tests/test_seed_script_boundary.py::test_only_expected_write_methods_on_app`
- `backend_ops/tests/test_services.py::test_route_surface_matches_m2_8_expectation`
- `backend_ops/tests/test_product_invariants_m2.py::test_invariant_1_route_surface_matches_m2_contract`
- `backend_ops/tests/test_product_invariants_m2.py::test_invariant_1_no_put_patch_delete_under_ops`

---

## 5. Boundary compliance

| Concern | Status | Evidence |
|---|---|---|
| B5 BFF (`backend/`) remains GET-only | **PASS** | `backend/tests/test_route_scan_get_only.py` → 2 passed (§3.4). |
| No writes added to `backend/` | **PASS** | `git log` shows no `backend/` mutations across M2 commits; `git status --short` clean apart from the doc files. |
| B5 frontend (`frontend/`) untouched | **PASS** | No `frontend/` change in any M2 commit. |
| `frontend_ops/` not prematurely implemented | **PASS** | Directory does not exist; M4 owns its creation. |
| L1 research core isolation | **PASS** | Tightened import grep returned no real forbidden imports (§3.5); `data/cases` / `evaluation.py` / `action_code_mapper.py` runtime mentions are in protective docstrings only. Locked by `tests/test_runtime_boundary.py` (per-file AST scan) + M2 invariants 3 and 12. |
| No `data/cases/` runtime read or write | **PASS** | Same. |
| No `evaluation.py` import (root or `src/`) | **PASS** | Same. |
| No `action_code_mapper` import (root or `src/`) | **PASS** | Same. |
| Bundles not used as DB | **PASS** | `bundles/` untouched in M2; Postgres remains the operations system of record per ADR-003 / boundary §2.5. |

---

## 6. Transaction and repository discipline

Verified by §3.6:

- **Zero `commit()` / `rollback()` calls** in any file under
  `backend_ops/app/api/`, `backend_ops/app/services/`,
  `backend_ops/app/repositories/`. The transaction owner is
  `backend_ops.app.db.dependencies.get_db_session` exclusively
  (which still calls them — sanity-checked by
  `test_invariant_6_dependencies_module_does_own_transaction`).
- **Single repository mutator anywhere:**
  `backend_ops.app.repositories.incidents.set_status`. Every other
  public function across the five repository modules
  (`incidents.add` / `get_by_id` / `list_all`; `events.add` /
  `get_by_id` / `list_for_incident`; same shape for `audit_logs`,
  `human_decisions`; plus `users.get_by_id` / `get_by_email`) is an
  insert or read.
- **`set_status` mutates only `incident.status` and
  `incident.updated_at`.** AST inspection in
  `test_invariant_5_set_status_only_assigns_status_and_updated_at`
  walks the function body, collects every `Assign` /
  `AugAssign` target, and asserts the exact set
  `{("incident", "status"), ("incident", "updated_at")}`.
- **`events`, `audit_logs`, `human_decisions` repos remain
  insert/read only.** Locked by
  `test_invariant_4_repository_public_surface` (parametrized over
  the four repos × exact public-name set) and
  `test_invariant_4_append_only_repos_have_no_mutators`.

---

## 7. Audit append-only verification

### 7.1 Three-layer enforcement

| Layer | Mechanism | Locked by |
|---|---|---|
| **Service** | `audit_service.append_audit_log` is the single write seam; no module exposes `update_audit_log` / `delete_audit_log`. | M2 invariants 4, 6, 8; per-endpoint AST scans in `test_incidents_api.py` and `test_human_decisions_api.py`. |
| **Repository** | `audit_logs_repo` exposes exactly `{add, get_by_id, list_for_incident}`. | M2 invariants 4 and 5; `test_audit_logs_repo_remains_append_only_after_m2_8` in `test_incidents_api.py`. |
| **Database** | PL/pgSQL trigger `audit_logs_append_only_trigger` BEFORE UPDATE OR DELETE on `audit_logs` raises with SQLSTATE `P0001` and message `audit_logs is append-only; UPDATE/DELETE is not allowed`. INSERT is untouched. | Static: `test_alembic_revisions.py::test_0004_*`; M2 invariant 13 (`test_invariant_13_m2_10_migration_exists_and_protects_audit_logs`). Live (this audit run, §3.9): `test_live_audit_logs_update_is_rejected_by_trigger`, `test_live_audit_logs_delete_is_rejected_by_trigger`, `test_live_audit_logs_insert_still_works_with_trigger`. |

### 7.2 Audit event vocabulary

The closed M2 vocabulary, locked by
`test_invariant_7_audit_event_vocabulary_is_closed` (regex scan of
string constants in `services/` outside docstrings; the test asserts
both "no extras" and "no missing"):

| Event name | Written by |
|---|---|
| `incident.created` | `services/incidents.create_incident` |
| `incident.event.appended` | `services/incidents.create_incident` (for the optional initial event) and `services/events.append_event` |
| `incident.status.transitioned` | `services/incidents.transition_incident_status` |
| `incident.human_decision.signed` | `services/human_decisions.sign_decision` |

Per-write-path audit-row counts are AST-locked by
`test_invariant_8_each_write_path_appends_audit`:

| Path | `append_audit_log` calls |
|---|---|
| `create_incident` | exactly 2 (one always + one inside the `if initial_event` branch) |
| `append_event` | 1 |
| `transition_incident_status` | 1 |
| `sign_decision` | 1 |
| `get_audit_timeline` (read path) | 0 (locked separately by invariant 11) |

### 7.3 M2.10 trigger and live DB

The M2.10 trigger was live-verified during this audit (§3.9). The
three live tests insert a minimal `(organization, incident, audit_log)`
trio, then attempt `UPDATE` and `DELETE` against the audit row in
their own transactions, capture the resulting `DBAPIError`, assert
the message, and confirm the row remains intact after rollback. A
plain `INSERT` continues to succeed.

---

## 8. Human decision governance verification

Implemented by
[backend_ops/app/api/dependencies.py](../../backend_ops/app/api/dependencies.py)
(`resolve_demo_user`) and
[backend_ops/app/services/human_decisions.py](../../backend_ops/app/services/human_decisions.py)
(`sign_decision`). All claims below are locked by the M2.7 endpoint
tests in
[test_human_decisions_api.py](../../backend_ops/tests/test_human_decisions_api.py)
and the demo-identity invariant in
[test_product_invariants_m2.py](../../backend_ops/tests/test_product_invariants_m2.py).

| Claim | Verified by |
|---|---|
| Header name is exactly `X-Demo-User-Email`. | `DEMO_USER_HEADER_NAME` constant + `test_invariant_10_demo_user_header_name_is_canonical`. |
| Resolution depends on `Depends(get_db_session)` and calls `users_repo.get_by_email`. | AST inspection in `test_invariant_10_resolve_demo_user_uses_get_db_session_and_users_repo`. |
| **Missing** header → 401. | `test_missing_demo_user_header_returns_401`; replicated in `test_invariant_10_resolve_demo_user_handles_three_unauthorized_cases`. |
| **Unknown** email → 401. | `test_unknown_demo_user_returns_401`; same. |
| **Inactive** seeded user → 401. | `test_inactive_demo_user_returns_401`; same. |
| Role snapshot copied into `human_decisions.role` at sign time. | `test_active_user_can_sign_approve` checks `body["human_decision"]["role"] == "OPS_MANAGER"`. |
| **REJECT** requires non-empty rationale; whitespace-only rejected. | `test_reject_or_override_without_rationale_returns_409` (parametrized over REJECT, OVERRIDE), `test_whitespace_only_rationale_is_treated_as_missing` (parametrized). |
| **OVERRIDE** requires non-empty rationale; whitespace-only rejected. | Same. |
| **APPROVE** / **REQUEST_MORE_INFO** may omit rationale. | `test_active_user_can_sign_approve`, `test_active_user_can_sign_request_more_info_without_rationale`. |
| `DECISION_TYPES_REQUIRING_RATIONALE == {"REJECT", "OVERRIDE"}`. | `test_invariant_9_decision_types_requiring_rationale_are_reject_and_override`. |
| Service does **not** mutate incident status. | AST scan in `test_invariant_9_human_decision_service_does_not_mutate_incident` — no `incident.<attr>` assignment in `sign_decision`. |
| Service does **not** execute any action. | AST scan in `test_invariant_9_human_decision_service_does_not_execute_actions` — no `execute_action` import or call site. |
| Audit row uses `actor_type="USER"`, `actor_id=user.id`, `event_name="incident.human_decision.signed"`. | `test_active_user_can_sign_approve` asserts the full `after_json` shape. |
| Prior decisions are append-only at service/repo layer (a new sign appends a new row). | Repo surface invariant 4; no `update`/`delete` helper exists; service `sign_decision` only calls `human_decisions_repo.add`. |

DB-level append-only enforcement for `human_decisions` is **not yet
in place** — only the service rule. See §11 medium risks.

---

## 9. Alembic and live DB verification

### 9.1 Revision chain

```
base
  └─ 0001_baseline                     (M1.4 — empty)
       └─ 0002_identity_tables          (M1.5 — organizations, roles, users)
            └─ 0003_initial_ops_tables  (M1.6 — incidents, events, audit_logs, human_decisions)
                 └─ 0004_audit_logs_append_only  ← head (M2.10)
```

Verified live during this audit:

```
$ alembic -c backend_ops/alembic.ini heads
0004_audit_logs_append_only (head)
```

Locked by `test_alembic_heads_reports_audit_trigger_as_head` and
`test_revision_chain_is_baseline_to_identity_to_ops_to_audit_trigger`
in `test_alembic_revisions.py`.

### 9.2 What 0004 does

- **upgrade()** — creates PL/pgSQL function
  `prevent_audit_logs_update_delete()` (raises with `ERRCODE = 'P0001'`
  for both `TG_OP = 'UPDATE'` and `TG_OP = 'DELETE'`); installs a
  `BEFORE UPDATE OR DELETE` row-level trigger
  `audit_logs_append_only_trigger` on `audit_logs`.
- **downgrade()** — drops trigger then function (`IF EXISTS`).
- **Does not** create / alter tables, add / drop columns, or touch
  any table beyond `audit_logs`. Locked by
  `test_0004_creates_no_tables_and_no_columns` and
  `test_0004_does_not_touch_human_decisions_or_future_tables`.

### 9.3 The 32-character revision-id incident

Originally introduced as `0004_audit_logs_append_only_trigger` (35
characters). Alembic stores revision identifiers in
`alembic_version.version_num` which is `VARCHAR(32)` on PostgreSQL,
so the first live `alembic upgrade head` against real Postgres
failed with:

```
StringDataRightTruncation
value too long for type character varying(32)
[SQL: UPDATE alembic_version SET version_num='0004_audit_logs_append_only_trigger' ...]
```

**Fix:** the migration file was renamed to
`0004_audit_logs_append_only.py` and the in-file `revision`
constant was shortened to `"0004_audit_logs_append_only"` (27
characters). Trigger function name
(`prevent_audit_logs_update_delete`) and trigger name
(`audit_logs_append_only_trigger`) were untouched — those live in
`pg_proc` / `pg_trigger` and have no 32-char limit. SQL behavior
is identical.

**Permanent guard against recurrence:**
`test_every_revision_id_fits_alembic_version_num` in
`backend_ops/tests/test_alembic_revisions.py` walks every revision
via `ScriptDirectory.walk_revisions()` and asserts each id ≤ 32
characters, so any future revision that overflows is caught at
test time before any live `alembic upgrade head` is attempted.

### 9.4 Live DB result (this audit)

Postgres was reachable on `localhost:5432`; the gated suite
(§3.9) ran:

```
8 passed in 8.73s
```

Tests that ran live:

- `test_live_alembic_downgrade_upgrade_rebuild` — `alembic downgrade
  base` then `alembic upgrade head` succeeds; `alembic_version.version_num`
  reads back as `"0004_audit_logs_append_only"`.
- `test_live_seed_runs_and_is_idempotent`,
  `test_live_seeded_users_match_adr_005`,
  `test_live_stockout_incidents_only`,
  `test_live_every_incident_has_event_and_audit` — pre-existing
  M1.9 baseline, still green.
- `test_live_audit_logs_update_is_rejected_by_trigger`,
  `test_live_audit_logs_delete_is_rejected_by_trigger`,
  `test_live_audit_logs_insert_still_works_with_trigger` — M2.10
  end-to-end verification.

Live DB **was run** in this audit. The trigger behavior is
DB-verified, not just statically asserted.

---

## 10. Future milestone leak check

§3.7 grep returned 6 matches; every one is in a comment or
docstring describing future work as out-of-scope. Specifically:

- `seed/demo_seed.py:96` — comment mentioning the future
  recommendation kernel.
- `models/operations.py:68` — comment explaining why
  `incidents.network_id` has no FK yet (M6 owns `supply_networks`).
- `schemas/operations.py:176` — `IncidentDetailResponse` docstring
  enumerating which collections are deliberately excluded.
- `api/incidents.py:293` — `get_incident` route docstring.
- `alembic/versions/0004_audit_logs_append_only.py:33-34` —
  migration docstring's "Out of scope (deferred)" section.

Confirmed by **M2 invariant 12** (three sub-tests):

- `test_invariant_12_no_future_milestone_files_in_app` — no file
  under `backend_ops/app/` named after a future-milestone concept.
- `test_invariant_12_no_future_milestone_class_or_function_definitions`
  — no class / function in
  `services/` / `api/` / `repositories/` / `schemas/` / `models/`
  matches the forbidden token set.
- `test_invariant_12_no_future_milestone_routes_registered` — no
  live route path includes `/recommendations`, `/policy-decisions`,
  `/actions`, `/action-attempts`, `/outcomes`, `/observed-outcomes`,
  `/execute-action`, `/record-outcome`, etc.

**Confirmed: M2 did not implement** recommendations, policy
decisions, action attempts, observed outcomes, execute-action,
record-outcome, evidence-export, `frontend_ops/`, or any other M3 /
M5 / M7 surface. Docstring TODO mentions are explicitly
non-runtime and do not count as implementation.

---

## 11. Risk register

### Blockers

**None.**

### Medium

| # | Risk | Why non-blocking for M3 | Recommended landing window |
|---|---|---|---|
| M-1 | M2.5 (`append_event`), M2.6 (`status-transition`), and the M2.2 `create_incident` route still record `actor_type="SYSTEM"` / `actor_id=None`. Only M2.7 uses the demo-identity dep. | M3 (recommendation engine) does not write to `audit_logs.actor_id`; the M2.7 row is the one that matters for governance. | Before **M4** — operator console makes actor identity user-visible, so mixed SYSTEM/USER actors on the same incident's timeline would read awkwardly. |
| M-2 | `human_decisions` lacks the parallel DB-level append-only trigger. Today only the M2.7 service rule + repo surface enforce RFC §6.4 immutability. | M3 does not write to `human_decisions`. | Before **M5** — action execution makes decision tampering more consequential; the M2.10 trigger pattern is reusable. |

### Low

| # | Risk | Notes |
|---|---|---|
| L-1 | `actor_type="USER"` rows could in principle have `NULL actor_id` — there is no DB CHECK enforcing the cross-column rule. | The Python service always sets `actor_id=user.id`, so today this is theoretical. Pair with M-2 (the next migration to touch the audit story). |
| L-2 | `audit_logs.actor_id` is `String(128)` while `users.id` is `String(64)`. | Cosmetic; harmonize next time the schema is touched. No correctness impact today. |
| L-3 | No pagination on `GET /ops/incidents` or `GET /ops/incidents/{incident_id}/audit`. | Demo is small (≤ 6 seeded incidents). Both response shapes (`{items, count}`) leave room for cursor extensions later. M4 may revisit. |
| L-4 | `IncidentCreateRequest.id` allows callers to choose IDs. A duplicate ID surfaces as a `DBAPIError` rather than a `ConflictError` → 409. | Currently fine because the route generates the ID when the field is omitted. Pre-M4 if the operator console ever sends client-side IDs, wrap the insert in a uniqueness pre-check. |
| L-5 | M3 must decide whether the recommendation is included in `IncidentDetailResponse` (forward-compatibly grow the frozen schema with an optional `recommendation: RecommendationRead | None = None`) or live behind a separate `GET /ops/incidents/{id}/recommendation` route. | Decide in **M3.1**; lock with an addition to the M2 invariant suite (or a new M3 invariant module). |
| L-6 | `_utc_now()` test seam currently lives only in `services/incidents.py`. M3 / M5 will likely add more wall-clock readers. | Promote to a shared `core/clock.py` when the second user appears. |

---

## 12. M3 readiness recommendation

**Ready to start M3.**

### Recommended first M3 step (small)

Per `PRODUCT_ACCEPTANCE_MATRIX.md` §M3 and the deferred items in
§11, M3 should open with **schema + roadmap review**, not a feature
endpoint:

1. **Re-read** `PRODUCT_ACCEPTANCE_MATRIX.md` §M3,
   `PRODUCTIZATION_BOUNDARY.md` §2 / §4, the relevant ADRs (the
   recommendation-strategy ADR + the truth-types pieces of §10.4).
2. **Define the schema plan** for the M3 truth types
   (`OracleTruth` / `GovernanceTruth` / `EffectiveDecision` /
   `HumanSignedDecision` / `ObservedOutcome`) and the new tables
   (`recommendations`, `policy_decisions`). The
   `HumanSignedDecision` schema should match the M2.7 row shape
   already in production. RFC §10.4 field-mapping required per ADR.
3. **Decide** the L-5 question (recommendation inline in detail vs.
   dedicated route).
4. **Pick a short slug** for the next Alembic revision so the ≤ 32
   char rule (§9.3) is honored from the start. Suggested form:
   `0005_recommendations` or `0005_truth_schemas` — both fit.
5. **Do not** open a `POST /ops/incidents/{id}/run-recommendation`
   endpoint until the schemas, policy gate, and prompt-versioning
   plumbing are designed.

### Hard guardrails M3 must continue to obey

- **No Path B / Path C runtime in the live request path.** Per
  ADR-006, the recommendation kernel is rules-first; the LLM seam
  is optional and logged. M3 must not import
  `src/event_loop_c.py`, `src/session/`, `src/agent_memory/`,
  `src/adaptive/`, `src/correlator/`, `src/replan/` from any
  `backend_ops/app/` runtime module.
- **No L1 research core read or import.** `data/cases/`,
  `evaluation.py` (root or `src/`), `action_code_mapper.py` (root
  or `src/`) remain read-only forever for the productization
  workspace.
- **Audit append-only stays sacrosanct.** M3 will introduce its
  own audit event names (e.g. `recommendation.run`,
  `policy.decided`); they must extend the closed vocabulary in
  `services/` constants and update M2 invariant 7 in the same PR.
- **HUMAN_REQUIRED cannot be bypassed.** The policy gate decision
  is enforced by code; an `AUTO_EXECUTE` branch must never run a
  recommendation that was routed to `HUMAN_REQUIRED`.
- **Audit append-only DB hardening must remain green.** Any new
  M3 migration must keep `0004_audit_logs_append_only` in the
  chain (`down_revision` ↑ to it, never around it).
- **B5 GET-only contract stays green.** Every M3 PR runs
  `python3 -m pytest backend/tests/test_route_scan_get_only.py -q`
  alongside `python3 -m pytest backend_ops/tests -q`.

---

*Audit document generated 2026-05-03. All cited command outputs were
captured live during this audit; the live DB section reflects an
actual `OPS_RUN_LIVE_DB_TESTS=1` run against a local Postgres
container reachable on `localhost:5432`.*
