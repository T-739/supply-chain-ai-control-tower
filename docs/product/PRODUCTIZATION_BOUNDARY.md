# Productization Boundary

**Slice:** M0.2 — Productization Boundary
**Status:** Active guardrail. Every future Claude Code coding slice in this
workspace MUST cite this file in its prompt and obey it.
**Companions:** `CODE_RECON_REPORT.md` (M0.0 facts about the repo),
`FILE_OWNERSHIP_MAP.md` (M0.3 per-file allow / read-only / forbidden table),
`CLAUDE_CODE_PROMPT_TEMPLATE.md` (M0.6 prompt format).

This is **not** a restatement of the RFC. It is the short, non-negotiable rule
sheet that protects the existing system from being broken by productization
work.

---

## 1. Document hierarchy and conflict rule

| Document | Role | Authority |
|---|---|---|
| **RFC** — `Supply_Chain_AI_Control_Tower_Productization_RFC_v0_1.md` | Product specification / source of truth | Owns: product meaning, field semantics, API boundaries, truth semantics, product invariants, B5 read-only rule, L1 protection, Postgres-vs-bundle separation. |
| **Roadmap** — `docs/PRODUCTIZATION_ROADMAP_v1_1.md` (v1.1) | Engineering execution plan | Owns: milestone order, slice size, prompt format, when to add tests, engineering sequence. |
| **Boundary docs** (this file + `FILE_OWNERSHIP_MAP.md` + `PATH_C_BOUNDARY.md` + `PATH_C_SCHEMA_REGISTRY.md`) | Claude Code execution guardrails | Cited by every coding prompt. |
| **ADRs** (`docs/product/ADR/`, future M0.5) | Architecture decision records | Resolve RFC §25 open questions. May not contradict RFC locked decisions; if a contradiction is unavoidable, the same PR must explicitly amend the RFC. |

**Conflict resolution rule (memorize this):**

- For **WHAT to build** — field names, API shape, truth semantics, invariants,
  domain rules: **RFC wins**.
- For **HOW and WHEN** — milestone order, PR / slice size, prompt template,
  test rollout cadence: **Roadmap wins**.
- If a roadmap slice would force you to violate an RFC rule, **stop and ask
  the human**. Do not "interpret" the RFC away.

If either the RFC or the Roadmap is missing from the workspace, the recon
report (`CODE_RECON_REPORT.md`) calls it out as a blocker; do not invent a
substitute.

---

## 2. The hard product boundaries

These are the rules that make this project a **governed** AI control tower
rather than an unsupervised chatbot. They are not negotiable.

### 2.1 B5 stays read-only

- The existing `backend/` (the B5 BFF) is a GET-only Evidence Console
  backend. It must **not** receive any `POST`, `PUT`, `PATCH`, or `DELETE`
  route in any productization slice.
- The structural enforcement is `backend/tests/test_route_scan_get_only.py`.
  This test must remain green at every milestone. A failing GET-only test
  blocks the slice — fix the slice, do not weaken the test.
- The existing `frontend/` is the B5 Evidence Console UI. It is read-only
  toward the BFF and must not be repurposed as the operator write surface.
- Bundles in `bundles/` are evidence packages. The B5 BFF mounts them
  read-only (see `docker-compose.yml`). Do not write to `bundles/` from any
  product slice; do not repurpose existing showcase bundles for product
  output. The product evidence exporter (M7) writes **new** bundle directories
  generated from the operations DB — it does not mutate showcase bundles.

### 2.2 Operations write path lives in `backend_ops/` (not yet created)

- All write-enabled endpoints (incidents, events, recommendations, policy
  decisions, human decisions, action attempts, observed outcomes, audit logs,
  evidence exports) belong in a **new** `backend_ops/` FastAPI service.
- `backend_ops/` does not exist yet. Creating it is M1.1, not an M0 task.
- `backend_ops/` must not import from `backend/` and must not share its
  process or routing surface.

### 2.3 Operator UI lives in `frontend_ops/` (not yet created)

- The Operator Console (incident queue, decision workspace, action monitor,
  audit timeline, export trigger) belongs in a **new** `frontend_ops/` Next.js
  app.
- The existing B5 frontend is not a write surface and must not be modified to
  pretend to be one.

### 2.4 L1 research core is frozen and isolated from Path P

These artifacts are oracle / benchmark assets and must not be written by any
productization slice:

- `data/cases/` (hand-labeled benchmark cases, OracleTruth source)
- `evaluation.py` (root-level course demo entry referencing the research
  evaluator) and the canonical `src/evaluation.py`
- `action_code_mapper.py` (root-level reference) and the canonical
  `src/action_code_mapper.py`

The rule is stronger than "do not write". The Path P / product runtime
(everything that will live in `backend_ops/`, plus any module the live
Operations API imports at request time) MUST NOT read or import any of these
files either. The L1 research core is decoupled from Path P, in both
directions:

- **Live Operations API code (Path P) must not read or import**
  `data/cases/`, `evaluation.py`, `src/evaluation.py`,
  `action_code_mapper.py`, or `src/action_code_mapper.py`. No `import`, no
  file open, no JSON load, no path constant pointing into them. This applies
  to every module that is reachable from a `backend_ops/` HTTP handler at
  runtime.
- **L1 research core may only be read by explicitly scoped offline regression
  / QA scripts.** Acceptable readers are the existing research scripts under
  `scripts/` and `tests/`, and any future product-side regression / QA harness
  that runs as a separate offline process (not as part of the live Operations
  API request path). Such a harness, if added later, must be a separate
  module clearly marked as offline-only and must not be importable by
  request-handling code.
- **Production outcomes must never become OracleTruth automatically.**
  `ObservedOutcome` rows are operational records. Promotion of any production
  artifact into `data/cases/` or any other oracle artifact is an explicit
  human curation step performed against the research baseline, not the
  productization workspace, and is out of scope for v0.1 — see §2.7.

This isolation protects two things at once: it keeps the benchmark a fair,
unchanged ruler, and it keeps the live product path free of any hidden
dependency on hand-labeled research data that would not exist in a real
deployment.

### 2.5 Postgres vs bundle separation

- **PostgreSQL** is the operations system of record: incidents, events,
  recommendations, policy decisions, human decisions, action attempts,
  observed outcomes, audit logs, prompt versions, LLM call logs.
- **Bundles** remain the evidence package format consumed by B5.
- Postgres does **not** replace bundles. Bundles do **not** replace Postgres.
- Bundles are produced **from** Postgres via the future evidence exporter
  (M7). They are not edited by hand and they are not the live data store.

### 2.6 B1–B4 are reference assets

B1 (replan), B2 (correlator), B3 (cumulative memory), B4 (agent-visible
memory) are research extensions. They are preserved as reference assets and
must not be expanded as part of the product backbone work (M1–M7). After the
product backbone exists, individual capabilities may be selectively
integrated; that decision is out of scope until M6+.

### 2.7 ObservedOutcome ≠ OracleTruth

`ObservedOutcome` records what actually happened in production simulation. It
is not the benchmark answer. It must never be auto-promoted into
`data/cases/`. Promotion to a benchmark case is an explicit human curation
step and is out of scope for v0.1.

### 2.8 Audit is append-only

Every product write path eventually appends to `audit_logs`. From M2.10
onward, the database itself enforces append-only on `audit_logs` via a
trigger that rejects `UPDATE` and `DELETE`. No slice may add UI, API, or
tooling that updates or deletes an audit record.

---

## 3. v0.1 strategic decisions baked into the boundary

These decisions follow the Roadmap §1 ADR table and the RFC. They are
recorded here so that Claude Code does not relitigate them in every slice.

| Topic | v0.1 decision | Reason in one line |
|---|---|---|
| First demo incident type | **Stockout first**, carrier delay second. | Stockout is the easiest fulfillment scenario to explain end-to-end with bounded actions (transfer / expedite / compensate / no action). |
| Recommendation engine | **Rules-first** product kernel; LLM provider is an optional seam. | Deterministic, demoable, auditable; LLM call is logged when present. |
| Demo authentication | **Seeded users + frontend user switcher + `X-Demo-User-Email` header.** No password, session, or OAuth in v0.1. | `HumanSignedDecision` needs an identity, but full auth is a v0.1 non-goal. |
| Database / API stack | **SQLAlchemy 2.0 + Alembic + separate Pydantic schemas.** | Explicit separation of DB model, API schema, and audit invariants. Migrations are versioned from M1, not improvised with `create_all`. |
| Operator console app | **New independent `frontend_ops/`**, not added to `frontend/`. | Keeps the B5 evidence surface read-only. |
| Workspace | **`supply-chain-ai-control-tower`** (this workspace, copied from `supply-chain-twin-D3_pathc`). | Avoids polluting the final course baseline; preserves complete history. |

---

## 4. Forbidden without explicit human approval

A coding slice MUST NOT do any of the following without a human owner first
amending this boundary doc and the relevant RFC / ADR:

1. Add a `POST` / `PUT` / `PATCH` / `DELETE` route to `backend/`.
2. Modify any file under `backend/` other than for a documented bug fix that
   keeps the GET-only test green and is explicitly authorized in the prompt.
3. Modify the B5 frontend at `frontend/` to talk to the future `backend_ops/`
   write API.
4. Write to `data/cases/`, `evaluation.py`, `action_code_mapper.py`, or
   `src/action_code_mapper.py`.
5. Modify the research runtime in early product slices: `src/event_loop_c.py`,
   `src/session/`, `src/agent_memory/`, `src/adaptive/`, `src/correlator/`,
   `src/replan/`, `scripts/session_eval_harness.py`, `tools/bundler/*`.
6. Mutate existing files under `bundles/`. (Producing new bundle directories
   from `backend_ops/` exporter is allowed under M7 once that slice arrives.)
7. Replace bundles with Postgres or vice versa.
8. Auto-promote any `ObservedOutcome` into `data/cases/` or any other oracle
   artifact.
9. Add UI, API, or tooling that updates or deletes `audit_logs` rows.
10. Introduce LLM-direct execution of business actions. LLMs may produce
    candidates; only the human or the deterministic policy gate executes.
11. Bypass `HUMAN_REQUIRED` policy routing. Any code that lets an
    `AUTO_EXECUTE` policy decision execute a recommendation routed to
    `HUMAN_REQUIRED` is a boundary violation.
12. Create a top-level `pyproject.toml`, change `backend/requirements.txt`,
    or restructure dependencies in M0. Dependency setup belongs in M1.2 and
    is gated by ADR-003.
13. Force-update or delete the `productization-baseline-from-b5` git tag once
    it is created.
14. Run `git push --force` to `main`, or rewrite published commit history.

If a slice's work appears to require any of the above, the slice's prompt
must say so explicitly and the human owner must approve it before code is
written.

---

## 5. How this doc is used by Claude Code

Every coding slice prompt (see `CLAUDE_CODE_PROMPT_TEMPLATE.md`) must:

1. Cite this file under "Source of truth".
2. Cite `FILE_OWNERSHIP_MAP.md` under "Allowed files / Forbidden files".
3. Re-state the relevant rules from §2 and §4 inline if the slice touches a
   sensitive area.
4. Stop and ask the human if the work would require a §4 forbidden action,
   rather than working around it.
