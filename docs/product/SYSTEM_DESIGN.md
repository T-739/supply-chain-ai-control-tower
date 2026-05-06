# Supply Chain AI Control Tower — System Design

## 1. Purpose and scope

This document is the **engineering system design** for the v0.1
local Supply Chain AI Control Tower demo as implemented through
M8.1. It explains the architecture, component boundaries, write
and read paths, data lifecycle, truth and evidence semantics,
persistence model, evidence export bridge, and local deployment
shape.

It is intentionally **not**:

- a production deployment architecture;
- the demo script ([`DEMO_SCRIPT.md`](DEMO_SCRIPT.md), planned
  M8.4);
- the end-user local runbook ([`LOCAL_RUNBOOK.md`](LOCAL_RUNBOOK.md),
  planned M8.5);
- a screenshot or portfolio-evidence checklist (M8.6);
- the canonical safe-claims sheet ([`SAFE_CLAIMS.md`](SAFE_CLAIMS.md),
  planned M8.7).

Reader audience: software engineers, technical reviewers, and
product owners who already understand the product story from
[`README_PRODUCT.md`](README_PRODUCT.md) and
[`PRODUCT_EXPLAINER.md`](PRODUCT_EXPLAINER.md) and want the
deeper "how" view without re-reading the milestone closeouts.

---

## 2. Design goals

The system is designed around a small, sharp set of goals:

- **Supervised supply-chain exception handling.** The product
  is a closed lifecycle around an incident, not an open
  conversational surface.
- **Incident queue and decision workspace, not chatbot-first.**
  The operator's entry point is a typed queue of incidents; no
  free-form prompt is the entry point.
- **Single write path.** Every business write goes through one
  service, the Operations API in `backend_ops/`.
- **Read-only evidence review.** The B5 Evidence Console
  (`backend/` + `frontend/`) reads exported evidence bundles
  and never writes.
- **Deterministic, rules-first recommendation kernel.** Same
  inputs produce the same recommendation; auditable and
  explainable without a model call.
- **Human decision boundary.** The policy gate routes some
  decisions to a human approver; those routes cannot be
  bypassed.
- **Append-only audit.** Every governed transition appends an
  audit row; the database itself rejects `UPDATE` and `DELETE`
  on `audit_logs`.
- **Deterministic evidence export.** Bundles are reproducible
  from Postgres via the M7 exporter.
- **Preservation of the L1 research boundary.** The product
  runtime never reads, imports, or writes the L1 research
  benchmark assets.

---

## 3. Non-goals

The following are explicitly **out of scope** for v0.1 and
**must not** be claimed by this document or any artifact in
`docs/product/`:

- No production deployment.
- No cloud deployment.
- No real ERP / WMS / TMS integration; the demo supply network
  is seeded into Postgres.
- No OAuth / SSO; demo identity is a single
  `X-Demo-User-Email` header against a closed three-row user
  table.
- No real LLM provider, API key, or vendor SDK runtime
  requirement; the recommendation kernel is rules-first.
- No autonomous agent execution; every action is
  operator-driven through the policy gate.
- No write surface on B5 `backend/` or `frontend/`.
- No production-grade compliance, security, observability, or
  SLA claim.
- No automatic promotion of `ObservedOutcome` into
  `OracleTruth`. Promotion to a benchmark case is an explicit
  manual curation step against the research baseline and is
  out of scope here.

---

## 4. High-level architecture

The system is composed of three logical surfaces and one
sidecar:

- **Operations surface (write-enabled, Path P):**
  - [`frontend_ops/`](../../frontend_ops/) Operator Console;
  - [`backend_ops/`](../../backend_ops/) Operations API;
  - PostgreSQL operations store;
  - product evidence bundles under host `./bundles/`, written
    by the M7 exporter.
- **Evidence surface (read-only, B5):**
  - [`backend/`](../../backend/) BFF;
  - [`frontend/`](../../frontend/) Evidence Console.
- **Research sidecar (frozen reference, not runtime):**
  - L1 research core under `data/cases/`, `evaluation.py`,
    `src/evaluation.py`, `action_code_mapper.py`,
    `src/action_code_mapper.py`;
  - Path B / Path C research runtime under `src/`.

The product runtime never reads the research sidecar. The B5
evidence surface never writes.

```mermaid
flowchart LR
  OP[Operator] --> OC[Operator Console<br/>frontend_ops :3100]
  OC -->|POST /ops/*| OPS[Operations API<br/>backend_ops :8002]
  OPS -->|SQLAlchemy| PG[(Postgres :5432)]
  OPS -->|deterministic exporter| B[(host ./bundles/)]
  B -->|read-only mount| BFF[B5 BFF<br/>backend :8001]
  BFF -->|GET| EC[B5 Evidence Console<br/>frontend :3000]
  REV[Reviewer] --> EC
  L1[(L1 research core<br/>data/cases, evaluation.py)]:::frozen
  classDef frozen fill:#eee,stroke:#999,stroke-dasharray: 4 2;
```

The dashed L1 box is intentionally disconnected from the live
runtime: nothing on the operations surface imports or reads it.

---

## 5. Component responsibilities

| Component | Path | Responsibility | Read / write posture | Must not |
|---|---|---|---|---|
| Operator Console | [`frontend_ops/`](../../frontend_ops/) | Incident queue, candidate panel, decision workspace, audit timeline, evidence-export trigger. | Reads `GET /ops/*`; issues all business writes via `POST /ops/*` with `X-Demo-User-Email`. | Talk to B5 BFF; talk to Postgres directly; bypass the demo-user header. |
| Operations API | [`backend_ops/`](../../backend_ops/) | Single write path; lifecycle enforcement; policy gate; rules-first recommendation kernel; audit append; evidence export; read endpoints for the operator. | Reads + writes Postgres; writes evidence bundle directories; never reads the bundle catalog back through B5. | Read or import L1 research core; expose `PUT` / `PATCH` / `DELETE`; mutate existing showcase bundles; auto-promote outcomes into oracle data. |
| Postgres | service `postgres` | Operations system of record (incidents, events, recommendations, policy decisions, human decisions, action attempts, observed outcomes, audit logs, evidence exports, supply network rows, prompt versions, LLM call logs). | Read + write by `backend_ops/` only. | Be treated as the evidence package; be written by B5 or the operator console. |
| Evidence exporter | [`backend_ops/app/exporters/evidence_bundle/`](../../backend_ops/app/exporters/evidence_bundle/) | Deterministic single-incident bundle writer + Markdown review/audit renderer; produces a directory with metadata, per-incident JSON, and rendered reports. | Reads Postgres snapshots; writes new bundle directories under the configured export root. | Overwrite an existing bundle directory; mutate showcase bundles under `bundles/`. |
| Bundle directory | host `./bundles/<bundle_id>/` | Deterministic on-disk evidence package consumed by B5. | Written by `operations_api`; read read-only by `backend` (B5 BFF). | Be edited by hand; be treated as the operations store. |
| B5 BFF | [`backend/`](../../backend/) | Read-only catalog and detail endpoints over the bundle directory. | `GET` only. | Add any `POST` / `PUT` / `PATCH` / `DELETE` route; talk to `backend_ops/`; write to bundles. |
| B5 frontend | [`frontend/`](../../frontend/) | Read-only Evidence Console UI for catalog and bundle review. | `GET` only via the BFF. | Be repurposed as a write surface; talk to `backend_ops/`. |
| L1 research core | `data/cases/`, `evaluation.py`, `src/evaluation.py`, `action_code_mapper.py`, `src/action_code_mapper.py` | Frozen oracle/benchmark assets for offline regression. | Read only by explicitly scoped offline scripts; never by the live Operations API. | Be imported by any `backend_ops/` request handler; be written by any product slice; be auto-populated from `ObservedOutcome`. |
| Path B / C research runtime | `src/` (event loop, session, agent memory, replan, correlator) | Research extensions preserved as reference assets. | Reference only in v0.1. | Be wired into `backend_ops/` request handling. |

The hard rules below are non-negotiable and re-stated wherever
they apply in this document:

- `backend_ops/` is the **only** write path.
- `backend/` (B5 BFF) is **GET-only**.
- `frontend/` (B5 Evidence Console) is **read-only**.
- `frontend_ops/` is the operator write-enabled UI.
- Bundle is an **evidence package**, not the operations store.

---

## 6. Local deployment topology

The local stack is five services on a single Docker Compose
network defined in [`docker-compose.yml`](../../docker-compose.yml):

| Service             | Port | Image / build                              | Role                                     |
|---------------------|-----:|--------------------------------------------|------------------------------------------|
| `postgres`          | 5432 | `postgres:16-alpine`                       | Operations system of record              |
| `operations_api`    | 8002 | `backend_ops/Dockerfile`                   | Operations API (`/ops/*`)                |
| `operator_console`  | 3100 | `frontend_ops/Dockerfile`                  | Operator Console UI                      |
| `backend`           | 8001 | `backend/Dockerfile`                       | B5 BFF (`/healthz`, `/bundles*`)         |
| `frontend`          | 3000 | `frontend/Dockerfile`                      | B5 Evidence Console UI                   |

Migrations are not auto-run inside containers; the operator
applies them from the host
(`alembic -c backend_ops/alembic.ini upgrade head`) and the
seed CLI (`python3 -m backend_ops.scripts.seed_demo`) is also
host-driven. The full operator runbook lives in
[`M7_8_DEMO_RUNBOOK.md`](M7_8_DEMO_RUNBOOK.md).

**M8.0 demo packaging gate.** As of commit `98150e4`,
`operations_api` carries a writable bind mount
`./bundles:/app/bundles`. The container WORKDIR is `/app` and
the default `OPERATIONS_EVIDENCE_EXPORT_ROOT=bundles` resolves
to `/app/bundles`, so the exporter writes new bundle
directories directly to the same host path that `backend`
mounts read-only at `/app/bundles`. Consequences:

- Pure Compose now supports the end-to-end export → B5 review
  flow without copy-out steps.
- B5's mount remains **read-only**; the writable mount lives
  only on `operations_api`.
- The M7 writer refuses to overwrite existing directories, so
  pre-existing showcase bundles under `./bundles/` cannot be
  mutated by this mount.
- This is a packaging change. It does **not** change business
  logic, schema, or contracts, and it does **not** mean
  production deployment.

---

## 7. Write path design

Every business write flows through `backend_ops/` over `/ops/*`
and is recorded in the operations store and the audit log.

Allowed write categories in v0.1:

- **incidents** — operator-generated, including
  network-generated stockout incidents from a candidate;
- **events** — append-only history attached to an incident;
- **recommendations** — rules-first kernel output;
- **policy decisions** — gate routing to `AUTO_EXECUTE`,
  `HUMAN_REQUIRED`, or `BLOCKED`;
- **human decisions** — signed approve / override / reject /
  request-more-info;
- **action attempts** — simulator-recorded `EXECUTED` /
  `FAILED`;
- **observed outcomes** — operator-recorded operational
  evidence;
- **status transitions** — closed lifecycle moves
  (`RESOLVED` / `CLOSED`);
- **audit logs** — append-only event row written by the
  service layer for every governed transition;
- **evidence exports** — pointer rows written when a bundle is
  exported.

Verb posture:

- `/ops` exposes only **`GET`** and **`POST`** in v0.1.
- There are **no `PUT`, `PATCH`, or `DELETE` routes**.
- Verified inventory at the M8.1 baseline:
  **22 entries, GET 12 / POST 10**, no `PUT` / `PATCH` /
  `DELETE`.
- B5 (`backend/`) never writes; the GET-only invariant is
  pinned by [`backend/tests/test_route_scan_get_only.py`](../../backend/tests/test_route_scan_get_only.py).

The full route listing is reproduced in
[`M0_M7_PRODUCTIZATION_CLOSEOUT_AUDIT.md`](M0_M7_PRODUCTIZATION_CLOSEOUT_AUDIT.md)
§5; the verified inventory (GET 12 / POST 10) is used
consistently here and in that document. (An earlier typo
in the closeout audit's summary line was corrected by
the M8.8a doc-drift correction patch.)

---

## 8. Read path design

Reads are deliberately split across two surfaces:

- **Operator Console** reads operational state from
  `backend_ops/` over `GET /ops/*` (incident queue, incident
  detail, audit timeline, stockout candidates, network
  resources, health).
- **B5 Evidence Console** reads bundle artifacts from
  `backend/` over `GET /healthz` and `GET /bundles*`. It does
  not query Postgres, does not call `backend_ops/`, and does
  not see live operations state — it sees the exported
  evidence package.

Two consequences hold by construction:

- A reviewer using only the B5 Evidence Console can never
  modify operational state.
- The Operator Console is independent of B5: it can run
  without B5 being up.

---

## 9. Data lifecycle

The lifecycle below is the on-the-wire and in-DB sequence for a
single supervised stockout. Every step writes a typed,
non-overwriting row.

| # | Step | Source component | Write / read store | Audit implication | Must not overwrite |
|---|---|---|---|---|---|
| 1 | **Stockout candidate** | M6 candidate detector inside `backend_ops/` (read endpoint). | Read from `inventory` + supply network rows in Postgres. | None — candidate is a read-side signal. | Anything; candidates are derived. |
| 2 | **Incident generation** | Operator clicks **Generate incident** in the Operator Console. | Write `incidents` + a `events` row in Postgres; append `audit_logs` (`incident.generated_from_stockout_candidate`). | First audit row for the incident. | An existing incident — generation is per-candidate. |
| 3 | **Incident event** | Operator-driven or service-driven during the lifecycle. | Append `events` for the incident. | Append-only. | Past events; the history is immutable. |
| 4 | **Recommendation** | M3 rules-first kernel inside `backend_ops/`. | Write `recommendations` row (the GovernanceTruth anchor) + `audit_logs` (`recommendation.run`). | Captures GovernanceTruth at decision time. | A prior recommendation; re-runs are new rows. |
| 5 | **Policy decision** | M3 policy gate inside `backend_ops/`, in the same request as step 4. | Write `policy_decisions` row carrying the route. | Audit covered by `recommendation.run`. | The recommendation it refers to. |
| 6 | **Human decision (when required)** | Approver in the Operator Console. | Write `human_decisions` row + `audit_logs` (`incident.human_decision.signed`). | Identity + rationale on the lifecycle. | The recommendation; an override never rewrites GovernanceTruth. |
| 7 | **Action attempt** | M5 deterministic simulator inside `backend_ops/`. | Write `action_attempts` row + `audit_logs` (`action.execution.attempted`). | Records the operational fact that an action ran. | The recommendation (intent) or the outcome (result). |
| 8 | **Observed outcome** | Operator records in the Operator Console. | Write `observed_outcomes` row + `audit_logs` (`outcome.observed.recorded`). | Operational evidence. | Anything in `data/cases/` — outcomes do not become OracleTruth. |
| 9 | **Incident resolve / close** | Operator triggers the M5.6 lifecycle guard via the Operator Console. | Write status transition on `incidents` + `audit_logs` (`incident.status.transitioned`). | Closes the lifecycle. | Earlier rows; the transition is forward-only. |
| 10 | **Evidence export row** | M7.3 endpoint inside `backend_ops/`. | Write `evidence_exports` pointer row + `audit_logs` (`evidence.exported`). | Makes the bundle discoverable from the DB side. | The bundle directory; the row is a pointer. |
| 11 | **Bundle directory** | M7.2 deterministic writer inside `backend_ops/`. | Write a new directory under host `./bundles/<bundle_id>/`. | None — the audit row is on the export, not on the disk. | An existing bundle directory; the writer refuses overwrites. |
| 12 | **B5 read-only review** | B5 BFF (`backend/`) + B5 frontend (`frontend/`). | Read host `./bundles/` via the read-only mount. | None — review is read-only. | Postgres; B5 never sees the operations store. |

The lifecycle is forward-only and append-only at every step
that lands a row. The only "edit" in the system is a
status transition, which itself appends an audit row.

---

## 10. Truth, decision, and evidence model

The system carries **distinct** truth, decision, audit, and
evidence records that are deliberately not collapsed into each
other. The records and their constraints:

- **`OracleTruth`** — hand-curated benchmark answers under
  `data/cases/`. **Lives only in the L1 research core.**
  Not produced, written, or read by the product runtime.
- **`GovernanceTruth`** — the recommendation-time governed
  output produced by the rules-first kernel. **Not rewritten**
  by human overrides; an override leaves GovernanceTruth
  intact and adds a separate signed decision.
- **`HumanSignedDecision`** — the approver's signed approve /
  override / reject / request-more-info. **Signed operational
  decision evidence**, with identity and rationale.
- **`EffectiveDecision`** — the decision actually used when
  execution proceeds. May differ from `GovernanceTruth`; the
  divergence is itself an auditable footprint.
- **`ObservedOutcome`** — what the operator recorded actually
  happened. **Operational evidence, not benchmark truth.**
  Never auto-promoted into `OracleTruth`.
- **`AuditLog`** — append-only transition evidence. The
  database itself rejects `UPDATE` and `DELETE` on this table
  (M2.10 trigger).
- **`EvidenceExport`** — a pointer row referencing a
  deterministic bundle directory. **Not a replacement** for
  the audit log or for Postgres; it points at a derived
  package.

These distinctions are the difference between a governed
control system and an opaque automation layer. They are
re-stated in [`PRODUCTIZATION_BOUNDARY.md`](PRODUCTIZATION_BOUNDARY.md)
§2.5 / §2.7 and the
[Productization RFC v0.1](../Supply_Chain_AI_Control_Tower_Productization_RFC_v0_1.md)
§6.

---

## 11. Persistence model

Operations system of record:

- **PostgreSQL 16** is the operations store. It carries every
  business row produced by the lifecycle in §9.
- **SQLAlchemy 2.0** typed declarative models live under
  [`backend_ops/app/models/`](../../backend_ops/app/models/) and
  are kept independent from API schemas per ADR-003.
- **Pydantic v2** API schemas live under
  [`backend_ops/app/schemas/`](../../backend_ops/app/schemas/)
  with `extra="forbid"` everywhere on the M7 export shape.
- **Alembic** owns the migration history under
  [`backend_ops/alembic/`](../../backend_ops/alembic/).
- **Audit append-only** is enforced at the database layer by an
  M2.10 trigger that rejects `UPDATE` and `DELETE` on
  `audit_logs`.
- **Current Alembic head:** `0013_evidence_exports`.

Evidence package on disk:

- The M7 exporter writes a deterministic directory under the
  configured export root. Each bundle is
  `<bundle_id>/metadata.json + review_report.md +
  audit_report.md + incidents/<incident_id>/*.json` (see
  [`PRODUCT_EVIDENCE_EXPORT_CONTRACT.md`](PRODUCT_EVIDENCE_EXPORT_CONTRACT.md)
  for the full layout).
- The writer refuses to overwrite an existing directory; new
  exports always go to a new namespaced directory.

Postgres and the bundle are **complementary**, not substitutes.
Postgres remains authoritative for live operations; the bundle
is a regeneratable evidence package suitable for read-only
review.

---

## 12. Recommendation and policy design

Recommendation kernel:

- **Rules-first stockout kernel** under
  [`backend_ops/app/services/recommendations.py`](../../backend_ops/app/services/recommendations.py)
  and adjacent service modules. Deterministic; same input
  produces the same recommendation.
- **No Path B / Path C research runtime is wired into Path P.**
  The research runtime under `src/` is reference only; nothing
  on the request path imports it.
- **No real LLM provider runtime requirement.** The repo
  contains an optional metadata seam (`prompt_versions`,
  `llm_call_logs` tables) so a future LLM-backed kernel can
  log calls without changing the request shape, but the v0.1
  kernel does not make a model call. No API key is required to
  run the demo; no vendor SDK is invoked at request time.

Policy gate:

- The gate routes recommendations to one of three states:
  - **`AUTO_EXECUTE`** — execution proceeds without an
    approver;
  - **`HUMAN_REQUIRED`** — execution requires a signed human
    decision before it can proceed;
  - **`BLOCKED`** — implementation-level state used when
    execution is not reachable for a structural reason; not
    exercised by the main supervised demo.
- The human approval boundary for `HUMAN_REQUIRED` is
  enforced by the M5.2 execution precondition contract;
  bypassing it is a boundary violation.

Out of scope claims this section deliberately does not make:

- **No RAG.** The kernel does not retrieve from a corpus.
- **No live LLM.** No model call is made by the request path
  in v0.1.

---

## 13. Evidence export and B5 compatibility

The M7 evidence bridge is the most boundary-sensitive part of
the system. Its design pieces:

- **M7.1 contract** — the product evidence export contract is
  authored as
  [`PRODUCT_EVIDENCE_EXPORT_CONTRACT.md`](PRODUCT_EVIDENCE_EXPORT_CONTRACT.md);
  every M7 schema is closed (`extra="forbid"`).
- **M7.2 deterministic writer** under
  [`backend_ops/app/exporters/evidence_bundle/writer.py`](../../backend_ops/app/exporters/evidence_bundle/writer.py)
  produces single-incident bundles with the
  `ops_export_<incident_id>_<12hex>` namespace and refuses to
  overwrite existing directories.
- **M7.3a `evidence_exports` table** is a **pointer record
  only**: `id`, `incident_id`, `bundle_id`, `export_status`,
  `bundle_path`, `created_at`. It is not a copy of the bundle.
- **M7.3b export endpoint** (`POST /ops/incidents/{id}/export-bundle`)
  performs the snapshot, the deterministic write, the pointer
  insert, and an `audit_logs` row with
  `event_name = "evidence.exported"` inside one transaction.
- **M7.4 renderer** produces `review_report.md` and
  `audit_report.md` as **derived views** alongside the bundle's
  per-incident JSON; the JSON remains canonical.
- **M7.5 / M7.5b B5 compatibility.** The M7.5 decision gate
  classified the gap as `MINOR_ADDITIVE_REQUIRED`; the M7.5b
  patch added the missing fields on the B5 read side without
  widening any closed literal. The exporter still emits a
  `metadata.b5_compatibility.decision_gate = "M7.5_pending"`
  sentinel string as a known deferred metadata polish item;
  rotating that sentinel is intentionally not in scope here.
- **B5 remains GET-only.** No `POST` / `PUT` / `PATCH` /
  `DELETE` was added to `backend/` to support the M7 bridge.
- **M8.0 mount alignment.** As described in §6, pure Compose
  now produces bundles directly on the host path the B5 BFF
  mounts read-only.

---

## 14. Frontend design

The repository ships **two** Next.js apps, on purpose. They
remain separate so the GET-only invariant on B5 cannot leak.

**Operator Console (`frontend_ops/`, port 3100).** The
write-enabled surface used by the operator. Components under
[`frontend_ops/src/components/`](../../frontend_ops/src/components/):

- `IncidentQueue.tsx` — list of incidents.
- `StockoutCandidatePanel.tsx` — below-reorder-point candidates
  for the seeded supply network.
- `IncidentDetail.tsx` — incident header + child panels.
- `RunRecommendationPanel.tsx` — triggers the rules-first
  kernel.
- `HumanDecisionPanel.tsx` — approve / override / reject /
  request more info, with rationale.
- `ActionExecutionPanel.tsx` — submits the action to the
  simulator.
- `RecordOutcomePanel.tsx` — records the operator-observed
  outcome.
- `CloseIncidentPanel.tsx` — drives the M5.6 status
  transition.
- `ExportBundlePanel.tsx` — triggers the M7 export and surfaces
  the resulting `bundle_id` and a callout link to B5.
- `AuditTimeline.tsx` — read-only timeline that refreshes on
  every successful write.
- `DemoUserSwitcher.tsx` — picks one of three seeded demo
  users; identity travels as `X-Demo-User-Email`.

The typed API client and closed schemas live under
[`frontend_ops/src/lib/`](../../frontend_ops/src/lib/) and
mirror the closed Pydantic shapes on the backend.

**B5 Evidence Console (`frontend/`, port 3000).** The
**read-only** review UI:

- bundle catalog and bundle detail views;
- read-only evidence viewing (metadata, per-incident JSON,
  rendered review and audit reports);
- **no writes;** **no operations workflow;** never talks to
  `backend_ops/`.

---

## 15. Boundary enforcement and tests

The product boundary is not just documentation; it is pinned by
tests. The kinds of tests in play (counts only when verified
from the M8.1 baseline):

- **B5 GET-only route scan** —
  [`backend/tests/test_route_scan_get_only.py`](../../backend/tests/test_route_scan_get_only.py).
  Verified at the M8.1 baseline as passing (`2 passed`).
  Structurally pins the GET-only invariant on `backend/`.
- **`/ops` route inventory** — verified at the M8.1 baseline
  as **22 entries, GET 12 / POST 10**, no `PUT` / `PATCH` /
  `DELETE` (live `app.routes` enumeration on
  `backend_ops.app.main:app`).
- **Alembic head** — verified at the M8.1 baseline as
  `0013_evidence_exports (head)` via
  `alembic -c backend_ops/alembic.ini heads`.
- **M7 evidence writer / endpoint / B5 read compatibility** —
  the targeted suites
  [`backend/tests/test_m7_export_bundle_b5_read.py`](../../backend/tests/test_m7_export_bundle_b5_read.py),
  [`backend_ops/tests/test_evidence_bundle_writer_m7.py`](../../backend_ops/tests/test_evidence_bundle_writer_m7.py),
  [`backend_ops/tests/test_evidence_export_endpoint_m7.py`](../../backend_ops/tests/test_evidence_export_endpoint_m7.py)
  pin the exporter shape and the B5 read posture; verified
  passing at the M8.0 gate (75 passed).
- **`frontend_ops/` typecheck and component tests** — present
  in `frontend_ops/`; not exercised by this docs slice.
- **L1 isolation / no-forbidden-import posture** — described
  in [`PRODUCTIZATION_BOUNDARY.md`](PRODUCTIZATION_BOUNDARY.md)
  §2.4 and §4. Per the boundary doc, the Path P runtime must
  not import `data/cases/`, `evaluation.py`, `src/evaluation.py`,
  `action_code_mapper.py`, or `src/action_code_mapper.py`.

This design doc deliberately does not invent new test counts.
Only counts traceable to the M8.0 / M8.1 acceptance evidence
are quoted here.

---

## 16. Failure modes and guardrails

Foreseeable misuse / failure scenarios and the guardrail that
prevents each one:

- **Trying to add a write through B5.** Blocked by the
  GET-only route scan; any new non-`GET` route on `backend/`
  fails the test.
- **Trying to use the bundle as the database.** The bundle
  writer produces deterministic, immutable directories and
  refuses overwrites; the contract is "evidence package," not
  "operations store." Postgres remains authoritative.
- **Trying to use Postgres as the evidence package.** The B5
  Evidence Console only reads bundles; there is no path from
  B5 to Postgres. The evidence the reviewer sees is the
  exporter's deterministic output, not a live DB query.
- **Treating `ObservedOutcome` as `OracleTruth`.** The
  boundary doc forbids auto-promotion; the M7 export contract
  rejects oracle / L1-case fields at the bundle layer; the
  product runtime never writes to `data/cases/`.
- **Claiming production deployment.** The README, explainer,
  M7.8 runbook, and this design doc all explicitly disclaim
  production posture. The future canonical sheet is
  [`SAFE_CLAIMS.md`](SAFE_CLAIMS.md) (M8.7).
- **Wiring a real LLM provider without a new boundary
  decision.** The kernel is rules-first by design; turning on
  a live model call would require a new ADR and updates to
  the boundary doc and the safe-claims sheet — not a quiet
  swap.
- **Importing the L1 research core into Path P runtime.**
  Forbidden by the boundary doc §2.4. The Path P runtime is
  any module reachable from a `backend_ops/` HTTP handler at
  runtime; an import there is a boundary violation.

---

## 17. Current limitations

Honest limits of the v0.1 demo as of M8.1:

- **Local demo only.** Single Compose stack on a developer
  laptop; not deployed anywhere.
- **Seeded demo users.** Three rows: Ops Manager, Approver,
  Admin. No real identity provider.
- **Seeded stockout network.** A single supply network
  `net_demo_stockout` is seeded into Postgres; no real ERP /
  WMS / TMS integration.
- **No OAuth / SSO.** Identity travels in the
  `X-Demo-User-Email` header.
- **No production deployment.** No load balancing, TLS
  termination, multi-tenant isolation, horizontal scaling, or
  production-grade observability.
- **Stockout is the only primary demo scenario.**
  Carrier-delay is reserved as the second demo type but is not
  the primary v0.1 path.
- **No real LLM provider.** The kernel is rules-first; the
  optional metadata seam exists but no live model is called.
- **No screenshots in this design doc.** Portfolio evidence
  captures are M8.6.
- **`metadata.b5_compatibility.decision_gate = "M7.5_pending"`
  sentinel polish is deferred** to a focused later slice
  (asserted by current writer / B5-read tests; rotating it
  requires coordinated test updates).
- **DB role / grant hardening is deferred** per
  [`M7_9_DB_ROLE_GRANT_HARDENING_DECISION.md`](M7_9_DB_ROLE_GRANT_HARDENING_DECISION.md).

---

## 18. Relationship to the M8 package

This document is one node in a small docs package. Each file
has a sharp role:

| File | Status | Role |
|---|---|---|
| [`README_PRODUCT.md`](README_PRODUCT.md) | M8.1 — present | Concise product entry point |
| [`PRODUCT_EXPLAINER.md`](PRODUCT_EXPLAINER.md) | M8.1b — present | Multi-audience product explainer |
| `SYSTEM_DESIGN.md` (this file) | M8.2 — present | Engineering system design |
| Architecture diagrams | M8.3 — planned | Visual map of the local stack |
| `DEMO_SCRIPT.md` | M8.4 — planned | Narrated walkthrough for a reviewer |
| `LOCAL_RUNBOOK.md` | M8.5 — planned | Exact end-user run instructions |
| Screenshots | M8.6 — planned | Portfolio evidence captures |
| `SAFE_CLAIMS.md` | M8.7 — planned | Canonical allowed / disallowed claims |

Until those land, the authoritative engineering narrative is
[`M0_M7_PRODUCTIZATION_CLOSEOUT_AUDIT.md`](M0_M7_PRODUCTIZATION_CLOSEOUT_AUDIT.md)
and the operator-facing walkthrough is
[`M7_8_DEMO_RUNBOOK.md`](M7_8_DEMO_RUNBOOK.md). This design
doc reuses both as primary sources of fact.

---

## 19. Appendix — terminology pointers

This section deliberately does **not** duplicate the 17-term
glossary in
[`PRODUCT_EXPLAINER.md`](PRODUCT_EXPLAINER.md) §13. Use that
glossary for definitions of:

- domain terms (Incident, Stockout candidate, Recommendation,
  Bundle);
- truth / decision / audit / evidence terms
  (`GovernanceTruth`, `HumanSignedDecision`,
  `EffectiveDecision`, `ObservedOutcome`, `AuditLog`,
  `EvidenceExport`, `OracleTruth`);
- component terms (B5 Evidence Console, Operations API,
  Operator Console, L1 research core).

This system design doc only adds three engineering-side
pointers worth highlighting:

- **Path P** — the live product runtime, i.e. every module
  reachable from a `backend_ops/` HTTP handler at request time.
  Anything outside Path P (offline scripts, research code under
  `src/`) cannot influence operations at runtime.
- **Configurable twin** — the seeded supply network
  (`net_demo_stockout`) that drives the M6 candidate detector
  and the rest of the lifecycle. It is a fixture, not a real
  ERP / WMS / TMS connection.
- **`ops_export_<incident_id>_<12hex>` namespace** — the
  deterministic bundle id pattern used by the M7 writer. It
  uniquely identifies a bundle directory under the configured
  export root and lets the B5 catalog match the operator's
  export.
