# Product Acceptance Matrix

**Slice:** M0.4 — Product Acceptance Matrix
**Status:** Active acceptance reference. Every milestone slice closes against
the row(s) here that name it.
**Companions:** `PRODUCTIZATION_BOUNDARY.md` (rules), `FILE_OWNERSHIP_MAP.md`
(per-path classification), `CLAUDE_CODE_PROMPT_TEMPLATE.md` (prompt format),
`CODE_RECON_REPORT.md` (M0 facts), `ADR/ADR-001…ADR-007*.md` (locked
decisions for RFC §25 open questions).

This file defines, per milestone, what "done" means. It is intentionally
falsifiable: every exit criterion can be checked by reading the diff, running
a test, or pointing at a committed file.

---

## 1. Document hierarchy

| Document | Owns | Wins when |
|---|---|---|
| **RFC** — `docs/Supply_Chain_AI_Control_Tower_Productization_RFC_v0_1.md` (canonical; the byte-identical root copy is a known duplicate flagged in the recon report) | Product spec / source of truth: product meaning, field names, API boundaries, truth semantics, product invariants, B5 read-only rule, L1 isolation, Postgres-vs-bundle separation. | The disagreement is about **what** to build. |
| **Roadmap** — `docs/PRODUCTIZATION_ROADMAP_v1_1.md` | Execution plan: milestone order, slice size, prompt structure, when tests are introduced, engineering sequencing. | The disagreement is about **how** and **when** to build. |
| **Boundary docs** — `PRODUCTIZATION_BOUNDARY.md`, `FILE_OWNERSHIP_MAP.md`, `PATH_C_BOUNDARY.md`, `PATH_C_SCHEMA_REGISTRY.md` | Day-to-day enforcement of the rules above. | Cited and obeyed by every coding slice. |
| **ADRs** — `docs/product/ADR/ADR-00X-*.md` | Locked answers to RFC §25 open questions. | Override prior verbal discussion; may not contradict RFC locked decisions. |

**Conflict rule:** RFC wins for spec, Roadmap wins for execution sequencing.
If a Roadmap slice would force an RFC violation, the slice stops and the
human owner is asked. If an ADR would have to contradict an RFC locked
decision, the same PR must explicitly amend the RFC.

---

## 2. Milestone acceptance table

Format for each row:

- **Goal** — one-line milestone purpose.
- **Required deliverables** — concrete artifacts.
- **Required tests / checks** — automated suites and structural checks.
- **Forbidden changes** — paths and behaviors that would invalidate the
  milestone even if everything else passed.
- **Exit criteria** — falsifiable conditions; all must hold to proceed.

### M0 — Architecture freeze + recon

- **Goal:** Establish the productization guardrails before any product code
  is written. Inspect the real repo, lock RFC > Roadmap precedence, classify
  files, fix ADRs for the seven RFC open questions, and freeze the B5
  baseline tag.
- **Required deliverables:**
  - `docs/product/CODE_RECON_REPORT.md`
  - `docs/product/PRODUCTIZATION_BOUNDARY.md`
  - `docs/product/FILE_OWNERSHIP_MAP.md`
  - `docs/product/PRODUCT_ACCEPTANCE_MATRIX.md` (this file)
  - `docs/product/ADR/ADR-001-workspace-strategy.md`
  - `docs/product/ADR/ADR-002-operator-console-app-strategy.md`
  - `docs/product/ADR/ADR-003-database-layer-strategy.md`
  - `docs/product/ADR/ADR-004-event-append-strategy.md`
  - `docs/product/ADR/ADR-005-demo-identity-strategy.md`
  - `docs/product/ADR/ADR-006-recommendation-strategy.md`
  - `docs/product/ADR/ADR-007-demo-incident-strategy.md`
  - `docs/product/CLAUDE_CODE_PROMPT_TEMPLATE.md`
- **Required tests / checks:** Existing `backend/tests/test_route_scan_get_only.py`
  must still pass (it predates M0 and must remain green). No new tests are
  introduced in M0.
- **Forbidden changes:** Any file outside `docs/product/`. No code changes.
  No new top-level directories. No `git push --force`. No edits to
  `data/cases/`, `evaluation.py`, `action_code_mapper.py`.
- **Exit criteria:**
  1. All deliverables above exist on `main`.
  2. Tracked working tree is clean before the baseline tag is created.
  3. Root duplicate of the RFC is resolved (delete or explicitly accept).
  4. `git tag productization-baseline-from-b5` is created on the clean B5
     baseline HEAD **before** any M0 productization doc is committed.
  5. M0 productization docs are committed on top of that tag.
  6. Human owner has accepted the boundary doc and the file ownership map.

### M1 — Local infrastructure

- **Goal:** Stand up the independent Operations API skeleton with Postgres,
  Alembic, identity tables, initial ops tables, seed data, and Compose
  integration. Do not touch B5.
- **Required deliverables:** New `backend_ops/` FastAPI app with `GET /ops/health`;
  dependency manifest for `backend_ops/`; `.env.example`; settings module;
  initialized Alembic tree with baseline migration; identity tables
  (`organizations`, `users`, `roles`); initial ops tables (`incidents`,
  `events`, `audit_logs`, `human_decisions`); seed script with seeded users
  and 5–10 sample stockout incidents (one full walkthrough seed); additive
  Compose entries for `postgres` and `operations_api`.
- **Required tests / checks:**
  - B5 GET-only route scan still passes.
  - `alembic upgrade head` succeeds against a clean DB.
  - `alembic downgrade base` then `alembic upgrade head` rebuild test passes.
  - Seed script test passes (seeded users + sample incidents present).
  - "No forbidden file mutation" / "no L1 write" test introduced and passing.
  - `backend_ops/` health endpoint returns 200 in Compose.
- **Forbidden changes:** Any write route on `backend/`. Any edit to
  `frontend/`, `bundles/`, `tools/bundler/`, `src/**`, `scripts/**`,
  `tests/**`, `app.py`, `data/cases/**`, `evaluation.py`,
  `action_code_mapper.py`. Use of `create_all` in lieu of Alembic. Reading
  `data/cases/` from any `backend_ops/` request handler.
- **Exit criteria:**
  1. `backend_ops/` runs standalone and via Compose; B5 stack is unaffected.
  2. Migrations are reproducible from scratch.
  3. Seeded users and sample stockout incidents are visible in the DB.
  4. ADR-003 (DB layer) and ADR-005 (demo identity) are reflected in the
     code structure.

### M2 — Incident store + audit backbone

- **Goal:** Wire incident / event / human-decision / audit endpoints with
  service + repository layers, append-only event history, status-transition
  service, and DB-level audit append-only hardening (M2.10).
- **Required deliverables:** Repositories + services; `POST /ops/incidents`,
  `GET /ops/incidents`, `GET /ops/incidents/{id}`,
  `POST /ops/incidents/{id}/events`, status transition service,
  `POST /ops/incidents/{id}/human-decision`, `GET /ops/incidents/{id}/audit`,
  product invariant test suite, DB trigger preventing UPDATE/DELETE on
  `audit_logs`.
- **Required tests / checks:**
  - Incident create writes one audit row.
  - Append event writes one audit row; event history is append-only.
  - Human decision writes signed decision + one audit row; REJECT and
    OVERRIDE require a non-empty rationale.
  - Audit timeline ordered ascending by time, append-only.
  - Audit DB trigger test: `UPDATE audit_logs` and `DELETE audit_logs` raise.
  - B5 GET-only route scan still passes.
  - "No L1 write" test passes.
- **Forbidden changes:** Any update or delete path against `audit_logs`,
  including raw SQL. Any UI / API that lets a `HUMAN_REQUIRED` route be
  bypassed. Any rewrite of prior `human_decisions` rows. Edits to
  forbidden paths from M1.
- **Exit criteria:**
  1. End-to-end create → append events → human decide → read audit works
     against Postgres.
  2. Audit append-only is enforced both at the service layer and at the DB.
  3. ADR-004 (event append-only) is honored.

### M3 — Recommendation run

- **Goal:** Generate a rules-first governed recommendation per incident with
  GovernanceTruth / EffectiveDecision separation, policy gate, prompt
  registry, and an optional LLM seam. Stockout-first.
- **Required deliverables:** Truth schemas (`OracleTruth`, `GovernanceTruth`,
  `EffectiveDecision`, `HumanSignedDecision`, `ObservedOutcome`) plus an
  RFC §10.4 field mapping table per schema PR;
  `recommendations` and `policy_decisions` tables; stockout rules kernel;
  policy gate (`AUTO_EXECUTE | HUMAN_REQUIRED`);
  `POST /ops/incidents/{id}/run-recommendation`; evidence refs in the
  recommendation payload; LLM provider seam (interface only, no key
  required); recommendation immutability tests; `prompt_versions` table and
  `llm_call_logs` placeholder.
- **Required tests / checks:**
  - Run-recommendation creates exactly one `recommendation` and one
    `policy_decision`, plus an audit row.
  - Subsequent override / rerun does not mutate prior `GovernanceTruth`.
  - Policy gate test: high-severity / SLA-risk / cost-risk stockout routes
    to `HUMAN_REQUIRED`.
  - Prompt registry test: a recommendation references a `prompt_versions`
    row with `prompt_id`, `prompt_version`, `target_agent`, `created_at`,
    `change_note`, `regression_status`.
  - RFC field mapping for each new schema is committed alongside the schema.
- **Forbidden changes:** Reading or importing `data/cases/`, `evaluation.py`,
  `src/evaluation.py`, `action_code_mapper.py`, or `src/action_code_mapper.py`
  from any `backend_ops/` runtime path. Wiring Path B/C runtime into the
  request path. Mutating prior `GovernanceTruth`.
- **Exit criteria:**
  1. Stockout incidents produce a deterministic, evidence-backed
     recommendation with an immutable `GovernanceTruth`.
  2. Policy routing is deterministic and testable.
  3. Prompt versioning metadata exists for every recommendation that uses a
     prompt.

### M4 — Operator Console MVP

- **Goal:** Stand up `frontend_ops/` as the Operator-facing UI: incident
  queue, incident detail, decision workspace, audit timeline, recommendation
  trigger, demo user switcher.
- **Required deliverables:** `frontend_ops/` Next.js / TS / Tailwind app; API
  client + Zod schemas mirroring `backend_ops/` responses; demo user switcher
  writing the `X-Demo-User-Email` header; Incident Queue, Incident Detail,
  Decision Workspace (rationale required for REJECT/OVERRIDE), Audit
  Timeline, recommendation trigger button; smoke tests; additive Compose
  entry for `operator_console`.
- **Required tests / checks:**
  - Frontend smoke tests pass (queue, detail, decision render).
  - Demo user header test: backend resolves `X-Demo-User-Email` to a seeded
    user; missing or unknown header is rejected.
  - B5 GET-only route scan still passes.
  - Existing B5 `frontend/` is not modified.
- **Forbidden changes:** Any modification to `frontend/`. Direct DB
  connections from `frontend_ops/`. Any chat-first or chatbot-first surface
  as the primary entry point.
- **Exit criteria:**
  1. Operator demo loop works locally: open queue → open detail → run
     recommendation → approve / reject / override → see audit update.

### M5 — Action + outcome

- **Goal:** Close the loop: simulated action execution and observed outcome
  recording, with policy preconditions enforced.
- **Required deliverables:** `action_attempts` and `observed_outcomes`
  tables; execution-precondition service (`HUMAN_REQUIRED` requires APPROVE
  or OVERRIDE before execution); deterministic stockout execution simulator;
  `POST /ops/incidents/{id}/execute-action`,
  `POST /ops/incidents/{id}/record-outcome`, close-incident transitions;
  Action Monitor UI in `frontend_ops/`; full-loop integration test.
- **Required tests / checks:**
  - Execution-precondition test: `HUMAN_REQUIRED` cannot be executed without
    an APPROVE / OVERRIDE human decision.
  - Outcome-not-OracleTruth test: recording an outcome does **not** write
    anything under `data/cases/` and does not modify `evaluation.py` /
    `action_code_mapper.py`.
  - Full audit chain integration test: create → recommend → decide →
    execute → outcome — all events appear in audit in order.
- **Forbidden changes:** LLM-direct execution of business actions. Any
  promotion of `ObservedOutcome` into `OracleTruth`. Any modification of
  prior `human_decisions` or `recommendations`.
- **Exit criteria:**
  1. A stockout incident can be carried end-to-end from creation to close
     with full audit.
  2. Outcomes are stored as operational records, not benchmark truth.

### M6 — Configurable twin

- **Goal:** Replace seed-only data with a configurable supply-chain
  sandbox. Stockout-first; carrier delay added as a second incident type
  once the stockout path is stable.
- **Required deliverables:** Network tables (`networks`, `suppliers`,
  `warehouses`, `carriers`, `customer_zones`, `inventory`, SLA, cost
  policies); `/ops/networks` CRUD; CSV import; JSON import; mock webhook;
  stockout incident generation from inventory + orders; recommendation uses
  twin context (inventory gap, candidate warehouses, SLA policy); config UI
  in `frontend_ops/`; reproducible stockout-first demo dataset.
- **Required tests / checks:**
  - CSV / JSON validation tests with diagnostic error reports.
  - "No L1 write" test still passes.
  - Stockout incident generation test from a sample network.
  - Migration rebuild test still passes.
- **Forbidden changes:** Any real ERP / WMS / TMS integration. Any reuse of
  `data/cases/` content as demo data. Public-network webhook exposure.
- **Exit criteria:**
  1. A user can create or import a network and generate stockout incidents.
  2. Recommendations consume network context.
  3. Demo dataset is reproducible from version control.

### M7 — Evidence export to B5

- **Goal:** Export completed incidents from the operations DB into B5-readable
  evidence bundles. B5 stays GET-only.
- **Required deliverables:** `docs/product/PRODUCT_EVIDENCE_EXPORT_CONTRACT.md`
  defining DB → bundle as a **pure superset** of the B5 1.0 contract;
  exporter package in `backend_ops/`; `POST /ops/incidents/{id}/export-bundle`;
  `evidence_exports` table; auto-generated `review_report.md` and
  `audit_report.md`; B5 compatibility note (no MAJOR bump; MINOR only if
  optional fields are added); export fixture tests; Operator export UI;
  end-to-end demo runbook.
- **Required tests / checks:**
  - Export bundle test: bundle facts match DB facts byte-for-byte where
    deterministic.
  - B5 reads exported bundle test: the existing B5 BFF can read the new
    bundle without code changes.
  - B5 GET-only route scan still passes.
  - Showcase bundles in `bundles/` are unmodified.
- **Forbidden changes:** Any `POST` / `PUT` / `PATCH` / `DELETE` route on
  `backend/`. Any modification of existing showcase bundles. Any narrative
  ("thesis-style") claim in the auto-generated reports beyond DB facts.
- **Exit criteria:**
  1. A completed incident can be exported as a bundle from the Operator
     Console.
  2. The exported bundle is readable by B5 with no B5 changes.
  3. `evidence_exports` row + audit row exist for every export.

### M8 — Portfolio packaging

- **Goal:** Package the system as a portfolio-grade local product demo with
  honest claims.
- **Required deliverables:** `docs/product/README_PRODUCT.md`,
  `SYSTEM_DESIGN.md`, architecture diagrams, `DEMO_SCRIPT.md` (stockout
  walkthrough), `LOCAL_RUNBOOK.md`, screenshots, `SAFE_CLAIMS.md`.
- **Required tests / checks:** All earlier suites still pass. Demo script
  step-list executable end-to-end on a fresh clone with the local runbook.
- **Forbidden changes:** Production-ready or cloud-deployment claims;
  references to API keys or external SaaS as a runtime requirement; any
  edits to source code that alter previously-accepted milestones.
- **Exit criteria:**
  1. A reviewer can clone, follow `LOCAL_RUNBOOK.md`, run the stockout demo,
     and reach the audit timeline within the runbook's stated time budget.
  2. The three narratives (industrial product, engineering, research) are
     all explicitly written and not contradictory.

---

## 3. Truth / record type acceptance

The product MUST NOT collapse the five truth types into each other. The table
below pins the rules; later schema PRs must agree with it.

| Truth type | Source | May be stored in | Who may write it | Who MUST NOT write it | Must-not-collapse rule |
|---|---|---|---|---|---|
| **OracleTruth** | Hand-labeled L1 benchmark cases (`data/cases/*.json`). | L1 only (`data/cases/`). | Only an explicit human curation step against the research baseline (outside this productization workspace). | Path P / `backend_ops/` runtime; any LLM call; any production write path; any automated promotion from `ObservedOutcome` or `HumanSignedDecision`. | Never derived from production data. Live Operations API code must not read or import `data/cases/`. |
| **GovernanceTruth** | Output of the governance/recommendation kernel at the moment of recommendation. | `recommendations.governance_truth_json` (per RFC §10.4). | The recommendation service, once per recommendation. | Adaptive policy code, human decision code, UI code, any later override path, any LLM post-hoc rewrite. | Immutable per recommendation. A subsequent rerun creates a new `recommendations` row; it does not edit the prior one. |
| **EffectiveDecision** | What the system actually routed / executed after policy gate, override, or human action. | `policy_decisions` + (when an action runs) `action_attempts`. | Policy gate service; execution service. | The recommendation service (it owns `GovernanceTruth`, not the effective path). | EffectiveDecision may differ from GovernanceTruth, and the divergence MUST be auditable; `audit_logs` MUST record the divergence. |
| **HumanSignedDecision** | Signed action of a seeded operator user. | `human_decisions` (per RFC §10.4) + `audit_logs`. | The human-decision service, on `POST /ops/incidents/{id}/human-decision`, after demo user resolution from `X-Demo-User-Email`. | Any background job; any LLM agent; the recommendation service. | A signed decision MUST NOT rewrite `GovernanceTruth`. REJECT and OVERRIDE require a non-empty rationale. Prior signed decisions are immutable; appending a new decision creates a new row. |
| **ObservedOutcome** | Result of executing (or simulating) an action. | `observed_outcomes` (per RFC §10.4) + `audit_logs`. | The outcome-recording service, on `POST /ops/incidents/{id}/record-outcome`. | The benchmark layer; `data/cases/`; any path that would auto-promote outcomes into oracle truth. | ObservedOutcome MUST NEVER automatically become OracleTruth. Promotion is an explicit human curation step done against the research baseline. |
| **AuditLog** | Append-only record of every product write event. | `audit_logs`. | Every product write service, exactly once per business write, transactionally with the write. | Anyone updating or deleting a row. From M2.10 onward the database itself rejects UPDATE/DELETE. | Append-only at both the service layer and the DB layer. UI/API must not expose update or delete operations. |

---

## 4. RFC §10.4 field mapping requirement

RFC §10.4 ("Minimal Field Drafts") fixes the minimal field set for `incidents`,
`events`, `recommendations`, `policy_decisions`, `human_decisions`,
`action_attempts`, and `observed_outcomes`.

**Rule:** Every future schema or model PR (SQLAlchemy model, Alembic
migration, Pydantic schema, exporter schema) MUST include an RFC §10.4 field
mapping. The mapping is a small table in the PR body that, for every column
or field defined in the PR, lists:

- Field name in the PR
- The matching RFC §10.4 field (or `N/A — added beyond §10.4`)
- Type / nullability
- A one-line note explaining any divergence from §10.4

If a PR consciously deviates from §10.4 (renaming a field, splitting a JSON
blob, or deferring a field to a later milestone), the PR MUST state that
explicitly in the mapping table and link the ADR or future slice that owns
the deferral. A schema PR with no §10.4 field mapping is rejected at review.

This rule applies from M1.6 onward. M0 has no schema PRs and is therefore
exempt.

---

## 5. Cross-cutting invariant tests

The Roadmap §12 cross-cutting test list is the contract. The table below
restates it with the milestone where each test is first introduced. Once
introduced, every later milestone must keep the test green.

| Test | Earliest milestone | What it guards |
|---|---|---|
| B5 GET-only route scan (`backend/tests/test_route_scan_get_only.py`) | Pre-M0 (already exists); kept green at every milestone. | No write methods on the B5 BFF. |
| No forbidden file mutation / no L1 write | M1 | No edit to `data/cases/`, `evaluation.py`, `src/evaluation.py`, `action_code_mapper.py`, `src/action_code_mapper.py`; no import of these from `backend_ops/` runtime modules. |
| Migration rebuild test | M1 | `alembic downgrade base` + `alembic upgrade head` succeeds on a clean DB. |
| Seed test | M1 | Seeded users (`ops_manager@example.com`, `approver@example.com`, `admin@example.com`) and sample stockout incidents present after seed. |
| Incident create + audit test | M2 | Each `POST /ops/incidents` writes exactly one `audit_logs` row. |
| Append event test | M2 | Event history append-only; no UPDATE/DELETE path. |
| Human decision test | M2 | Signed decision + audit; REJECT/OVERRIDE require rationale. |
| Audit DB trigger test | M2.10 | `UPDATE audit_logs` and `DELETE audit_logs` raise at the DB level. |
| RFC field mapping doc check | M3 | Each new schema PR carries an RFC §10.4 mapping table. |
| Recommendation immutability test | M3 | Override / rerun does not mutate prior `GovernanceTruth`. |
| Policy gate test | M3 | High-severity / SLA-risk / cost-risk stockout routes to `HUMAN_REQUIRED`. |
| Prompt registry test | M3.9 | Prompt metadata exists with `prompt_id`, `prompt_version`, `target_agent`, `created_at`, `change_note`, `regression_status`. |
| Demo user header test | M4 | `X-Demo-User-Email` resolves to a seeded user; missing/unknown header is rejected. |
| Execution precondition test | M5 | `HUMAN_REQUIRED` cannot be executed without an APPROVE/OVERRIDE human decision. |
| Outcome not OracleTruth test | M5 | Recording an outcome does not write anything under `data/cases/`, `evaluation.py`, or `action_code_mapper.py`. |
| Export bundle test | M7 | DB facts → bundle facts agree where deterministic. |
| B5 reads exported bundle test | M7 | The existing B5 BFF reads the exported bundle without code changes; GET-only test still green. |

---

## 6. M1 entry gate

M1 (`backend_ops/` skeleton, dependency setup, Alembic, identity tables,
initial ops tables, seed script, Compose updates) MAY start only after **all**
of the following hold. This list is the gate; it is checked before any M1
slice prompt is sent to Claude Code.

- [ ] All M0 deliverables listed in §2 (M0) exist on `main`:
      `CODE_RECON_REPORT.md`, `PRODUCTIZATION_BOUNDARY.md`,
      `FILE_OWNERSHIP_MAP.md`, `PRODUCT_ACCEPTANCE_MATRIX.md`,
      `CLAUDE_CODE_PROMPT_TEMPLATE.md`, and
      `ADR/ADR-001-workspace-strategy.md` through
      `ADR/ADR-007-demo-incident-strategy.md`.
- [ ] Tracked working tree is clean before tagging
      (`frontend/next-env.d.ts` reverted or properly committed).
- [ ] Root duplicate of the RFC is resolved (delete or explicit acceptance).
- [ ] `git tag productization-baseline-from-b5` is created on the clean B5
      baseline HEAD **before** any M0 productization doc is committed; the
      M0 docs sit on commits made on top of the tag.
- [ ] `backend/tests/test_route_scan_get_only.py` passes on `main`.
- [ ] The human owner has read and accepted `PRODUCTIZATION_BOUNDARY.md`,
      `FILE_OWNERSHIP_MAP.md`, and this acceptance matrix.

If any item is unchecked, M1 does not start.
