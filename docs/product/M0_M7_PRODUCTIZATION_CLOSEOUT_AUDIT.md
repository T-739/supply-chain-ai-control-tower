# M0 – M7 Productization Closeout Audit

Slice ID: **M0–M7 Productization Closeout Audit**
(documentation-only). This audit verifies the full
productization backbone from M0 through M7 against the
committed source tree and tests, records the exact test
evidence supporting the "complete for v0.1 demo" verdict,
and hands off explicit carry-over items to M8 packaging.

It does **not** add features, change code, change tests,
change the database schema, change Alembic, change the
route surface, mutate any bundle, or modify any milestone
deliverable. Its only output is this single doc.

---

## 1. Executive verdict

- **M0 – M7 productization backbone is complete for the
  v0.1 local demo.** The eight milestones (M0 architecture
  freeze, M1 local infrastructure, M2 incident store +
  audit, M3 truth / recommendation / policy gate, M4
  Operator Console MVP, M5 action / outcome lifecycle, M6
  configurable twin / stockout generation backbone, M7
  evidence export bridge) have all landed against the
  hard boundaries pinned in
  [PRODUCTIZATION_BOUNDARY.md](PRODUCTIZATION_BOUNDARY.md)
  and the contract in
  [PRODUCT_EVIDENCE_EXPORT_CONTRACT.md](PRODUCT_EVIDENCE_EXPORT_CONTRACT.md).
- **The M7 evidence bridge is complete.** Operations DB →
  evidence snapshot → deterministic bundle directory →
  `evidence_exports` row + `evidence.exported` audit row →
  derived Markdown views → B5 catalog read all work end to
  end on the local stack, with the M7.5 compatibility
  decision and the M7.5b additive-field patch landed.
- **M7.9 optional DB role / grant hardening is deferred /
  closed** per
  [M7_9_DB_ROLE_GRANT_HARDENING_DECISION.md](M7_9_DB_ROLE_GRANT_HARDENING_DECISION.md).
  It is not blocking the v0.1 demo and is reserved for a
  future production-deployment hardening slice with
  explicit role split + live-DB validation.
- **The project is ready to enter M8 portfolio / demo
  packaging.** No production-engineering follow-up blocks
  M8.
- **The project is not a production deployment.** No
  OAuth / SSO, no real ERP / WMS / TMS, no real LLM
  provider, no autonomous execution, no production-grade
  observability or compliance — all called out explicitly
  in the M7.8 runbook (§10) and reaffirmed here.

---

## 2. Scope of the audit

- **Documentation-only.** Adds exactly one new file:
  `docs/product/M0_M7_PRODUCTIZATION_CLOSEOUT_AUDIT.md`.
- **Verifies M0 – M7 state** against the committed source
  tree, the committed tests, and the committed milestone
  closeout docs.
- **Does not change** code, tests, Alembic, DB schema,
  routes, B5, frontend, frontend_ops, backend_ops, or
  bundles. The grant / revoke posture of `audit_logs` and
  `evidence_exports` is unchanged from M7.9.
- **Does not introduce** any new contract, any new RFC
  amendment, or any new boundary rule. It records the
  state observed at the close of M7.9 and pins it for the
  M8 hand-off.

---

## 3. Milestone outcome table (M0 – M7)

| #  | Milestone                                                    | Goal                                                                           | Status     | Key committed artifacts                                                                                                                                       | Key boundary preserved                                                                                                          |
|----|--------------------------------------------------------------|--------------------------------------------------------------------------------|------------|----------------------------------------------------------------------------------------------------------------------------------------------------------------|---------------------------------------------------------------------------------------------------------------------------------|
| M0 | Architecture freeze / guardrails                             | Pin RFC, boundary, roadmap; B5 GET-only; L1 isolation                          | complete   | [Productization RFC v0.1](../Supply_Chain_AI_Control_Tower_Productization_RFC_v0_1.md), [PRODUCTIZATION_BOUNDARY.md](PRODUCTIZATION_BOUNDARY.md), [Roadmap v1.1](../PRODUCTIZATION_ROADMAP_v1_1.md), [B5 Bundle Contract](../B5_BUNDLE_CONTRACT.md) | B5 read-only, L1 isolation, single write path                                                                                   |
| M1 | Local infrastructure                                         | Operations API skeleton, Postgres, Alembic baseline, Compose, seed CLI         | complete   | [docker-compose.yml](../../docker-compose.yml), `backend_ops/alembic/`, `backend_ops/scripts/seed_demo.py`, [M0_M1_ENGINEERING_SUMMARY.md](M0_M1_ENGINEERING_SUMMARY.md) | No write routes on B5; no L1 import in `backend_ops/`; migrations + seed are operator-driven                                    |
| M2 | Incident store + audit backbone                              | `incidents`, `events`, `audit_logs`, status-transition route + lifecycle guard | complete   | `backend_ops/app/models/operations.py`, `backend_ops/app/api/incidents.py`, [M2_CLOSEOUT_AUDIT.md](M2_CLOSEOUT_AUDIT.md)                                       | append-only `audit_logs`; closed status graph; B5 untouched                                                                     |
| M3 | Truth / recommendation / policy gate                         | `recommendations`, `policy_decisions`, `human_decisions`, run-recommendation + human-decision routes | complete   | `backend_ops/app/models/recommendations.py`, `backend_ops/app/services/recommendations/`, [M3_CLOSEOUT_AUDIT.md](M3_CLOSEOUT_AUDIT.md), [M3_CLOSEOUT_ADDENDUM_M3_10B.md](M3_CLOSEOUT_ADDENDUM_M3_10B.md) | `GovernanceTruth` ≠ `OracleTruth`; rules-first, no live LLM; closed `extra="forbid"` schemas                                    |
| M4 | Operator Console MVP                                         | `frontend_ops` Next.js app, demo-user header, queue + detail + recommendation panels | complete   | `frontend_ops/`, [M4_CLOSEOUT_AUDIT.md](M4_CLOSEOUT_AUDIT.md)                                                                                                  | write surface lives only in `frontend_ops/`; B5 `frontend/` unchanged; Next rewrite to `/ops/*`                                  |
| M5 | Action / outcome lifecycle                                   | `action_attempts`, `observed_outcomes`, execute-action / record-outcome / close-incident routes + panels | complete   | `backend_ops/app/models/action_outcomes.py`, `backend_ops/app/services/actions/`, [M5_CLOSEOUT_AUDIT.md](M5_CLOSEOUT_AUDIT.md)                                  | M5.6 lifecycle guard; `ObservedOutcome` is operational evidence — never `OracleTruth`                                            |
| M6 | Configurable twin + stockout generation backbone             | `supply_networks`, `suppliers`, `warehouses`, `carriers`, `customer_zones`, `inventory`, candidate detector, generation route + panel | complete   | `backend_ops/app/models/supply_networks.py`, `backend_ops/app/api/networks.py`, [M6_PRODUCT_BACKBONE_INTEGRATION_AUDIT.md](M6_PRODUCT_BACKBONE_INTEGRATION_AUDIT.md) | seed-driven, not real ERP/WMS/TMS; no L1 read; demo network `net_demo_stockout`                                                  |
| M7 | Evidence export / bundle bridge                              | Snapshot collector → writer → persistence + endpoint → renderer → B5 read compat → operator trigger → runbook → grant decision | complete   | `backend_ops/app/exporters/evidence_bundle/`, `backend_ops/app/services/evidence_export_service.py`, `frontend_ops/src/components/ExportBundlePanel.tsx`, [M7_8_DEMO_RUNBOOK.md](M7_8_DEMO_RUNBOOK.md) | bundle = evidence package, Postgres = operations store; B5 GET-only; `extra="forbid"` on every M7 schema                          |

---

## 4. M7 detailed outcome table

| Slice  | Title                                                              | Status                              | Commit hash                                                                                              |
|-------:|--------------------------------------------------------------------|-------------------------------------|----------------------------------------------------------------------------------------------------------|
| M7.1   | Product Evidence Export Contract                                   | **complete**                        | (see [PRODUCT_EVIDENCE_EXPORT_CONTRACT.md](PRODUCT_EVIDENCE_EXPORT_CONTRACT.md), commit `afe27cc`)        |
| M7.2a  | Read-only Evidence Snapshot Collector                              | **complete**                        | `3467c8a`                                                                                                |
| M7.2b  | Route-free Evidence Bundle Writer                                  | **complete**                        | `e242d1e`                                                                                                |
| M7.3a  | `evidence_exports` Persistence (model + migration `0013_evidence_exports`) | **complete**                | `8ace7f1`                                                                                                |
| M7.3b  | Single-Incident Export Endpoint                                    | **complete**                        | `7643284`                                                                                                |
| M7.4a  | Route-free Review / Audit Report Renderer                          | **complete**                        | `38d479c6` (`38d479c`)                                                                                   |
| M7.4b  | Evidence Report Renderer Closeout Audit                            | **complete**                        | `b3336850` (`b333685`)                                                                                   |
| M7.5a  | B5 Compatibility Decision Gate                                     | **complete** (decision: `MINOR_ADDITIVE_REQUIRED`) | `cc3a087c` (`cc3a087`)                                                                            |
| M7.5b  | B5 Metadata Additive-Field Patch                                   | **complete**                        | `85f9dc8`                                                                                                |
| M7.6   | Export Fixture + B5 Read Tests                                     | **complete**                        | `a2a98c6`                                                                                                |
| M7.7a  | Operator Console Export Bundle Panel                               | **complete**                        | `7599271`                                                                                                |
| M7.8   | End-to-End Demo Runbook                                            | **complete**                        | `64fccbb`                                                                                                |
| M7.9   | Optional DB Role / Grant Hardening                                 | **deferred / closed**               | `6a692ac`                                                                                                |

The full M7 sequence is consistent with
[Roadmap v1.1 §10](../PRODUCTIZATION_ROADMAP_v1_1.md) and
the contract in
[PRODUCT_EVIDENCE_EXPORT_CONTRACT.md](PRODUCT_EVIDENCE_EXPORT_CONTRACT.md).

---

## 5. Current route surface

The `/ops` surface was enumerated by importing the
FastAPI app and walking `app.routes`. **22 path-method
entries**, **no `PUT` / `PATCH` / `DELETE`**.

```
GET    /ops/health
GET    /ops/incidents
POST   /ops/incidents
GET    /ops/incidents/{incident_id}
GET    /ops/incidents/{incident_id}/audit
POST   /ops/incidents/{incident_id}/events
POST   /ops/incidents/{incident_id}/execute-action
POST   /ops/incidents/{incident_id}/export-bundle
POST   /ops/incidents/{incident_id}/human-decision
POST   /ops/incidents/{incident_id}/record-outcome
POST   /ops/incidents/{incident_id}/run-recommendation
POST   /ops/incidents/{incident_id}/status-transition
GET    /ops/networks
POST   /ops/networks
GET    /ops/networks/{network_id}
GET    /ops/networks/{network_id}/carriers
GET    /ops/networks/{network_id}/customer-zones
GET    /ops/networks/{network_id}/inventory
GET    /ops/networks/{network_id}/stockout-candidates
POST   /ops/networks/{network_id}/stockout-incidents
GET    /ops/networks/{network_id}/suppliers
GET    /ops/networks/{network_id}/warehouses
```

Method inventory under `/ops`: **GET 12, POST 10**. No
`PUT`, `PATCH`, or `DELETE` is present (asserted at
enumeration time).

The B5 `backend/` surface remains **GET-only**, pinned
by `backend/tests/test_route_scan_get_only.py` (see §10).

---

## 6. Alembic / DB state

- `alembic -c backend_ops/alembic.ini heads` →
  **`0013_evidence_exports (head)`**.
- M7.3a's migration `0013_evidence_exports` added the
  `evidence_exports` table with the field-for-field shape
  described in
  [M7_3A_EVIDENCE_EXPORTS_FIELD_MAPPING.md](M7_3A_EVIDENCE_EXPORTS_FIELD_MAPPING.md)
  (`id`, `incident_id`, `bundle_id`, `export_status`,
  `bundle_path`, `created_at`).
- **No M7.9 grant / revoke migration was added.** DB role
  / grant hardening on `audit_logs` and
  `evidence_exports` is deferred to a future
  production-deployment / security-hardening slice per
  [M7_9_DB_ROLE_GRANT_HARDENING_DECISION.md](M7_9_DB_ROLE_GRANT_HARDENING_DECISION.md).
- **Postgres remains the operations store** (incidents,
  events, recommendations, policy decisions, human
  decisions, action attempts, observed outcomes, audit
  logs, evidence exports). The bundle is the **evidence
  package**, not a replacement for Postgres. Postgres
  remains regeneratable by replaying the seed +
  Operations API actions; the bundle is regeneratable
  from Postgres + the deterministic exporter. Neither
  side is the source of truth for the other.

---

## 7. Boundary verification

M0 – M7 preserved every hard boundary required by
[PRODUCTIZATION_BOUNDARY.md](PRODUCTIZATION_BOUNDARY.md):

- **B5 `backend/` is GET-only.** Pinned by
  `backend/tests/test_route_scan_get_only.py` (2 passed
  at the close of M7.9). No `POST` / `PUT` / `PATCH` /
  `DELETE` exists under `backend/`. The M7.5b additive
  patch only relaxed `extra="forbid"` field acceptance on
  the `BundleMetadata` Pydantic model — it did not add a
  route.
- **B5 `frontend/` remains the read-only Evidence
  Console.** No file under `frontend/` was modified in
  any M7 slice.
- **`frontend_ops/` is the only write-enabled UI.** It
  ships the Operator Console (queue, detail, recommendation
  / human decision / execute / record outcome / close
  incident / export bundle panels). Every write call
  attaches the `X-Demo-User-Email` header.
- **`backend_ops/` is the only operations write path.**
  The 22-route `/ops` surface is the single path for any
  state mutation; the export endpoint
  (`POST /ops/incidents/{id}/export-bundle`) is the only
  write-side trigger of the M7 exporter.
- **No write routes were added to `backend/`.**
- **No `PUT` / `PATCH` / `DELETE` exists under `/ops`.**
- **L1 research core is protected.** No M0 – M7 code path
  reads or writes:
  - `data/cases/`
  - `evaluation.py` / `src/evaluation.py`
  - `action_code_mapper.py` / `src/action_code_mapper.py`
  AST-checked by `backend_ops/tests/test_runtime_boundary.py`
  and `backend_ops/tests/test_seed_script_boundary.py`;
  the M7.2a forbidden-content scan
  (`FORBIDDEN_PAYLOAD_KEYS` + `FORBIDDEN_L1_PATH_FRAGMENTS`)
  rejects any L1 leakage at the bundle layer too.
- **Path P runtime does not import Path B / Path C
  runtime as a production path.** `backend_ops/` does not
  import `src/` (verified by the runtime-boundary test).
- **No real LLM provider, SDK, API key, prompt body,
  generated narrative, or raw response was introduced.**
  The M7 export contract §10 forbidden-vocabulary list is
  enforced both at the snapshot-collector layer
  (`validate_snapshot_has_no_forbidden_export_content`)
  and at the renderer layer
  (`_scan_json_for_forbidden` + `_scan_markdown_for_forbidden`),
  and the closed `Literal["evidence.exported"]` audit-event
  name plus the `extra="forbid"` posture on every M7 read
  schema reject any drift at the API boundary.
- **`ObservedOutcome` is operational evidence, not
  `OracleTruth`.** RFC §15.3 #3 +
  [PRODUCTIZATION_BOUNDARY.md](PRODUCTIZATION_BOUNDARY.md)
  §2.4 forbid the conflation; the Operator Console UI
  surfaces the recorded outcome as such, the bundle's
  review report does not call any field "OracleTruth",
  and the renderer's docstring spells the rule out.
- **Existing showcase bundles are not mutated.** The M7
  writer creates new directories under the configured
  export root and never overwrites
  (`EvidenceBundleAlreadyExistsError`); the
  `ops_export_<incident_id>_<12-hex>` namespace
  collision-protects against existing showcase bundle ids.
  No M7 test commits a generated bundle into repo
  `bundles/` — every test routes through `tmp_path`.

---

## 8. Truth semantics verification

The truth-type separation pinned by RFC §15.3 stayed
intact through M7. Every type below is its own
SQLAlchemy table or its own Pydantic schema; none
silently aliases to another.

- **`GovernanceTruth`** — recommendation-time governance
  output. Lives on `recommendations.governance_truth_json`.
  Distinct from `OracleTruth`. Bundle metadata records
  per-recommendation `governance_version` for traceability.
- **`HumanSignedDecision`** — appears as
  `human_decisions` rows. Records APPROVE / OVERRIDE /
  REJECT / REQUEST_MORE_INFO with rationale where
  required. Distinct from `GovernanceTruth` and from
  `EffectiveDecision`.
- **`EffectiveDecision` / policy route** — the
  `policy_decisions.route` on the same incident
  (`AUTO_EXECUTE` / `HUMAN_REQUIRED` / `BLOCKED`).
  Determines whether `execute-action` is reachable.
- **`ActionAttempt`** — `action_attempts` row written by
  the M5.4 simulator-backed execute-action route. Carries
  `EXECUTED` / `FAILED` status; a simulator-side `FAILED`
  is recorded as evidence, not as an HTTP error.
- **`ObservedOutcome`** — `observed_outcomes` row written
  by the M5.5 record-outcome route. Operator-recorded
  cost / SLA / delay / customer impact.
- **`AuditLog`** — `audit_logs` rows. Append-only timeline
  of pointer-style events. The M7 audit report renders
  pointer-only fields and explicitly does not duplicate
  large `before_json` / `after_json` payloads.
- **`EvidenceExport`** — `evidence_exports` row written by
  the M7.3b export endpoint. Pointer-only:
  `id`, `incident_id`, `bundle_id`, `export_status`,
  `bundle_path`, `created_at`.
- **`OracleTruth`** — remains an L1-only construct
  (`data/cases/`, the L1 research core). Not loaded into
  Postgres, not emitted into any bundle, never aliased
  to `ObservedOutcome`.

Explicit invariants reaffirmed by this audit:

- **`ObservedOutcome` does not become `OracleTruth`** —
  the recorded outcome is operational evidence, not
  benchmark truth, and no bundle field claims otherwise.
- **`EvidenceExport` is a pointer record, not an audit
  log and not a bundle replacement.** The bundle on disk
  is the evidence package; the row is a pointer; the
  audit row is the timeline entry. Three distinct types,
  three distinct tables / files.
- **`AuditLog` is pointer / timeline evidence, not
  payload duplication.** The audit report Markdown
  intentionally renders only pointer-style fields and
  notes that full `before_json` / `after_json` payloads
  remain in `audit_log.json`.

---

## 9. Evidence bridge verification

The end-to-end evidence bridge claimed by M7.1 –
M7.7a – M7.8 is reproducible against the committed code
and tests:

- **Operations DB → snapshot.** The M7.2a collector
  (`collect_single_incident_evidence_snapshot`) accepts
  only exportable statuses (`RESOLVED` / `CLOSED`);
  others are rejected with the closed reason code
  `INCIDENT_STATUS_NOT_EXPORTABLE`.
- **Endpoint contract.** `POST /ops/incidents/{id}/export-bundle`
  atomically writes one `evidence_exports` row plus one
  `audit_logs` row with
  `event_name = "evidence.exported"`, and materialises
  the bundle directory under
  `<OPERATIONS_EVIDENCE_EXPORT_ROOT>/<bundle_id>/`. The
  response is `ExportBundleResponse` (`extra="forbid"`,
  carries `evidence_export`, `audit_event_name`,
  `audit_log_id`).
- **Deterministic bundle.** The M7.2b writer's
  `ops_export_<incident_id>_<12-hex>` namespace plus the
  canonical-JSON serializer
  (`sort_keys=True, ensure_ascii=False, separators=(",", ":") + "\n"`)
  guarantees byte-identical bundles for byte-identical
  snapshots. Pinned across two temp roots in
  `backend/tests/test_m7_export_bundle_b5_read.py::test_two_independent_temp_bundles_share_bundle_id`.
- **Derived Markdown views.** The M7.4a renderer writes
  `review_report.md` and `audit_report.md` deterministically
  (UTF-8, LF, trailing newline, no clock, no UUID, no
  randomness). It refuses to overwrite differing bytes,
  rejects forbidden content in either input JSON or
  output Markdown, and does not modify the JSON files.
- **B5 read compatibility.** After the M7.5b
  Option-B additive-field patch on
  `backend/models/bundle_models.py`, the existing B5
  `BundleRepository` indexes and loads M7 product
  bundles cleanly:
  - `build_index()` includes the bundle (no silent skip);
  - `load_detail()` returns the bundle's metadata + a
    null-safe `SessionSummary(variant_tag="operations_export",
    session_artifact_loadable=False, …)`;
  - `load_session_artifact()` is null-safe for the absent
    `sessions/operations_export/session_artifact.json`;
  - the unknown-extras posture is preserved
    (`extra="forbid"` still rejects genuinely unknown
    keys).
- **Operator Console trigger.** The M7.7a
  `ExportBundlePanel` enables the submit button only for
  `RESOLVED` / `CLOSED` incidents, attaches the
  `X-Demo-User-Email` header, prevents double submit,
  surfaces success (status / `evidence_export.id` /
  `bundle_id` / audit ids / `created_at`) and the
  closed-error vocabulary (401 / 404 / 409
  `INCIDENT_STATUS_NOT_EXPORTABLE` / 409 duplicate / 422
  / parse / network), and renders a labelled link to the
  B5 Evidence Console with the `bundle_id` shown for
  catalog matching.
- **Local runbook.**
  [M7_8_DEMO_RUNBOOK.md](M7_8_DEMO_RUNBOOK.md) ships a
  technical 14-step UI-first walkthrough plus a curl
  fallback, prerequisites, troubleshooting, and explicit
  safety-boundary callouts. Ports / env vars / seed users
  / network id / audit-event names are all sourced from
  the repo (not invented).

---

## 10. Test evidence

All commands executed at the close of M7.9
(`HEAD = 6a692ac` on `main`, working tree clean).
Outputs are recorded verbatim, not estimated.

### 10.1 B5 GET-only route scan

```
$ python3 -m pytest backend/tests/test_route_scan_get_only.py -q
..                                                                       [100%]
2 passed in 0.16s
```

### 10.2 `/ops` route enumeration

The `/ops` surface was enumerated by importing
`backend_ops.app.main:app` and walking `app.routes`.
Result: **22 path-method entries**, **no
`PUT` / `PATCH` / `DELETE`** (full inventory in §5
above).

### 10.3 Alembic head

```
$ alembic -c backend_ops/alembic.ini heads
0013_evidence_exports (head)
```

### 10.4 Full backend test suite

```
$ python3 -m pytest backend/tests -q
.............................................................            [100%]
61 passed in 0.55s
```

### 10.5 M7 export trio (writer + renderer + endpoint)

```
$ python3 -m pytest \
    backend_ops/tests/test_evidence_bundle_writer_m7.py \
    backend_ops/tests/test_evidence_bundle_reports_m7.py \
    backend_ops/tests/test_evidence_export_endpoint_m7.py \
    -q
........................................................................ [ 77%]
.....................                                                    [100%]
93 passed in 0.86s
```

### 10.6 M7 B5 read coverage

```
$ python3 -m pytest backend/tests/test_m7_export_bundle_b5_read.py -q
...........                                                              [100%]
11 passed in 0.20s
```

### 10.7 Full `backend_ops/tests`

```
$ python3 -m pytest backend_ops/tests -q
........................................................................ [ 93%]
........................................................................ [ 96%]
........................................................................ [ 99%]
...............                                                          [100%]
2319 passed, 2 skipped in 3.78s
```

The two skipped tests are the gated M1.9 live-DB
infrastructure tests (`OPS_RUN_LIVE_DB_TESTS=1` +
`OPS_DATABASE_URL` opt-in); they are intentionally
inactive in the default in-process suite.

### 10.8 frontend_ops full Vitest suite

```
$ cd frontend_ops && npm test
...
 Test Files  22 passed (22)
      Tests  237 passed (237)
   Start at  15:58:59
   Duration  5.43s ...
```

### 10.9 frontend_ops typecheck

```
$ cd frontend_ops && npm run typecheck
> frontend-ops@0.1.0 typecheck
> tsc --noEmit
```

(no output = clean).

### 10.10 Aggregate

| Suite                                                         | Result                                          |
|---------------------------------------------------------------|-------------------------------------------------|
| B5 GET-only route scan                                        | **2 passed**                                    |
| `/ops` route count                                            | **22**, no PUT/PATCH/DELETE                     |
| Alembic head                                                  | **`0013_evidence_exports`**                     |
| Full `backend/tests`                                          | **61 passed**                                   |
| M7 export trio                                                | **93 passed**                                   |
| M7 B5 read coverage                                           | **11 passed**                                   |
| Full `backend_ops/tests`                                      | **2319 passed, 2 skipped** (live-DB tests gated) |
| `frontend_ops` full Vitest suite                              | **237 passed (22 files)**                       |
| `frontend_ops` typecheck                                      | clean                                           |

---

## 11. Known carry-over items to M8

These items are **not** M7 blockers and are **not**
needed for the v0.1 demo runbook to succeed in either of
its two documented startup modes (M7.8 §4.4). They are
recorded here so M8 owners do not re-discover them
cold.

- **Compose export-root vs B5 read-mount mismatch
  (M7.8 §4.4).** `docker-compose.yml` bind-mounts the
  host's `./bundles/` read-only into the B5 `backend`
  container at `/app/bundles`, but the
  `operations_api` container has no bind mount and
  defaults to the container-internal
  `OPERATIONS_EVIDENCE_EXPORT_ROOT="bundles"`. In pure
  Compose mode B5 therefore does not see new exports
  until the operator copies the bundle out. The M7.8
  runbook documents two host-only workarounds (Option
  A: run Operations API on the host; Option B: accept
  the Compose-only mismatch and verify via
  `docker compose exec`). **M8 demo packaging readiness**
  should pick one official demo mode, e.g. by adding a
  small writable `./bundles:/app/bundles` mount on
  `operations_api` (out of scope for any M7 slice).
- **`metadata.b5_compatibility.decision_gate =
  "M7.5_pending"` sentinel still emitted** by the M7.2b
  writer. The M7.5 gate has decided
  (`MINOR_ADDITIVE_REQUIRED` → patched in M7.5b), so
  the `_pending` label is a small documentation-mode
  carry-over rather than a contract correctness issue.
  Retiring it is a doc/code polish item suitable for
  M8.
- **M8 portfolio package itself.** Consumer-facing
  product README, demo script, architecture diagrams,
  screenshots, safe-claims narrative, and any
  small-scale local-demo packaging readiness items
  remain to be produced. M8 is the right home.
- **Optional production DB role / grant hardening** is
  deferred to a future production-deployment hardening
  slice per
  [M7_9_DB_ROLE_GRANT_HARDENING_DECISION.md](M7_9_DB_ROLE_GRANT_HARDENING_DECISION.md).
  It is **not** an M8 demo blocker unless the M8 owner
  explicitly chooses to bring it in early.

---

## 12. What is done vs not done

### Done

- **v0.1 local product backbone.** Operations API on
  port 8002 with a 22-route `/ops` surface, Postgres
  operations store, Alembic head
  `0013_evidence_exports`, Compose stack covering
  Postgres / Operations API / Operator Console / B5 BFF /
  B5 frontend.
- **Supervised stockout lifecycle.** Generate from
  candidate → run recommendation → optional human
  decision → execute action → record outcome →
  resolve / close, with the M5.6 lifecycle guard
  enforced at the API boundary.
- **Configurable-twin stockout candidate generation.**
  M6 detector produces candidates from seeded supply
  network `net_demo_stockout`; M6.7 generation route +
  M6.10 panel turn one candidate into one supervised
  incident.
- **Evidence export bridge.** M7.2a snapshot + M7.2b
  writer + M7.3a persistence + M7.3b endpoint + M7.4a
  renderer, all enforcing the M7.1 §10 forbidden-content
  rules.
- **B5 read-only review compatibility.** After M7.5b's
  Option-B additive-field patch, B5 indexes and loads
  product bundles cleanly while still rejecting
  genuinely unknown extras.
- **Operator export trigger.** M7.7a panel mounted on
  the incident detail page, gated on exportable
  statuses, with the audit-refresh callback and the B5
  link / `bundle_id` callout.
- **End-to-end technical runbook.** M7.8 documents the
  full path with concrete commands, ports, demo users,
  audit event names, and troubleshooting.
- **M7.9 deferral note.** Optional DB role / grant
  hardening is closed with explicit reasons and a
  future-slice recommendation.

### Not done / not claimed

- **No public production deployment.** No load
  balancer / TLS / multi-tenant isolation / rate
  limiting / horizontal scaling beyond what
  uvicorn ships.
- **No OAuth / SSO.** Demo identity is the
  `X-Demo-User-Email` header against three seeded users.
- **No real ERP / WMS / TMS integration.** Inventory,
  carriers, suppliers, warehouses, customer zones, and
  the candidate detector are all driven from the seeded
  demo network. The action executor is a deterministic
  simulator, not a real outbound call.
- **No real LLM provider integration.** v0.1 is
  rules-first. No model call, no API key, no prompt
  body, no raw response, no chain-of-thought stored.
- **Not an autonomous agent.** Every `execute-action`
  passes through the M5.2 precondition contract;
  `HUMAN_REQUIRED` policy decisions cannot be bypassed.
- **Not a chatbot-first UI.** The Operator Console is
  incident-driven; no free-form chat or prompt input
  exists in the export flow (asserted explicitly by
  the panel tests).
- **No production DB role / grant hardening.** Deferred
  per M7.9; the local-demo grant layer is out of scope.
- **No production observability / security /
  compliance package.** No SIEM forwarder, no audit
  retention SLA, no key-management policy.
- **No M8 portfolio package yet.** README, diagrams,
  screenshots, safe-claims narrative, demo script all
  belong to M8.

---

## 13. M8 entry recommendation

**Recommended next milestone: M8.0 — Demo Packaging
Readiness Gate.** A short gate slice that pins the
official demo startup mode and clears the Compose
export-root issue, before the heavier portfolio-doc
work begins.

Suggested first M8 item:

- **Pick the official demo mode and align it with B5's
  read mount.** Either:
  - Option A — add a writable host-side bind mount
    `./bundles:/app/bundles` on the
    `operations_api` Compose service (smallest possible
    change, makes pure-Compose mode complete the B5
    step end to end), **or**
  - Option B — declare host-mode Operations API
    (M7.8 §4.4 Option A) the official demo mode and
    annotate the runbook accordingly.
  This decision unblocks a single, honest "one command
  to demo" flow for M8 readers.

Following M8.0, the natural M8 sequence is:

- **M8.1** consumer-facing **product README** at
  repo root (audience: instructor / reviewer / future
  product owner).
- **M8.2** **system design / architecture diagrams**
  (one block diagram of Path P + B5; one sequence
  diagram of the supervised stockout lifecycle from
  candidate to evidence export).
- **M8.3** **screenshots** of the M7.8 walkthrough
  from a real local run (still under §M8 boundary —
  no production claims).
- **M8.4** **safe-claims narrative** — what the demo
  is, what it is not, what it would take to harden it.
- **M8.5** **demo script** — a 5-to-10-minute
  presenter-friendly distillation of the M7.8 runbook.
- **Out of scope for M8:** real LLM provider
  integration, production deployment, production DB
  role / grant hardening, autonomous-agent claims,
  chatbot-first UI, or any feature work that would
  require modifying `backend/`, `frontend/`,
  `backend_ops/`, `frontend_ops/`, or the bundle
  exporter.
