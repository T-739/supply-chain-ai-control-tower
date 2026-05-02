# File Ownership Map

**Slice:** M0.3 — File Ownership Map
**Status:** Active guardrail. Companion to `PRODUCTIZATION_BOUNDARY.md`.
**Read order:** This file resolves "may I edit X?" for any path in the repo.
For "why?", see `PRODUCTIZATION_BOUNDARY.md`. For repo facts, see
`CODE_RECON_REPORT.md`.

This map classifies every relevant path into one of five categories.
Categories are resolved **most-restrictive-wins** — if a path matches both an
"allowed" and a "forbidden" rule, treat it as forbidden and stop.

| Category | Short label | Editable in current milestone? |
|---|---|---|
| **A** | Allowed for M0 documentation work | Yes — only `docs/product/`. |
| **B** | Future product write areas | No in M0. Yes from the milestone that creates them (M1+ for `backend_ops/`, M4 for `frontend_ops/`, etc.). |
| **C** | Existing B5 read-only areas | No, except documented bug fixes that keep `backend/tests/test_route_scan_get_only.py` green and are explicitly authorized in the slice prompt. |
| **D** | Research / runtime read-only reference | No during M1–M7 product backbone work. Read freely. |
| **E** | Forbidden production-write areas (L1 oracle / benchmark) | Never write from product slices. Read-only forever for the product path. |

---

## A. Allowed for M0 documentation work

| Path | Notes |
|---|---|
| `docs/product/` | Created by this milestone if absent. M0 writes the recon report, boundary doc, ownership map (this file), and prompt template here. M0.4 / M0.5 will add the acceptance matrix and ADRs. M1+ slices may add further product docs (e.g. `PRODUCT_EVIDENCE_EXPORT_CONTRACT.md` in M7). |

**Why:** M0 is documentation-only. The only directory that should change in
this milestone is `docs/product/`.

**Condition for editing:** The slice prompt's "Allowed files" list explicitly
names a path under `docs/product/`. Do not edit anything outside `docs/product/`
during M0.

---

## B. Future product-write areas

These directories do not exist yet in the workspace. When their owning
milestone arrives, they become writable for that milestone's slices and
remain owned by the product workstream from then on.

| Path | Created by | Owner | Notes |
|---|---|---|---|
| `backend_ops/` | M1.1 | Operations API workstream | New write-enabled FastAPI service. Must not import `backend/`. Hosts all `POST` / `PUT` / `PATCH` / `DELETE` routes. Has its own `requirements.txt` (or contributes to a top-level project file once ADR-003 lands) and its own `tests/`. |
| `frontend_ops/` | M4.1 | Operator Console workstream | New Next.js / TS / Tailwind app. Talks only to `backend_ops/`. Must not be merged into `frontend/`. |
| `shared/` | First slice that genuinely needs it (M3 at the earliest) | Cross-cutting | Minimal shared constants and schema literals only. Not a place to dump utilities. Must not pull in research-runtime modules. |
| `demo_data/` | M1.7 (seed) and M6.9 (twin demo dataset) | Operations workstream | Product demo seed data — incidents, networks, sample stockout scenarios. Distinct from `data/cases/` (research oracle). Must not contain or reference `data/cases/` content. |
| `docs/product/ADR/` | M0.5 | Documentation | ADR-001 through ADR-007 per Roadmap §3. |
| Future product docs under `docs/product/` | Their owning milestone | Documentation | Examples: `PRODUCT_EVIDENCE_EXPORT_CONTRACT.md` (M7.1), `LOCAL_RUNBOOK.md` (M8.5), `SAFE_CLAIMS.md` (M8.7). |

**Why:** Productization needs to add a parallel write-enabled stack without
mutating the read-only B5 stack. The separation must be physical (separate
directories, separate processes, separate dependency surfaces), not just
conventional.

**Condition for editing:** The path's owning milestone is in scope for the
current slice; the slice prompt explicitly lists the path under "Allowed
files"; and the slice does not also touch a category C / D / E path in a way
that would violate that area's rules.

---

## C. Existing B5 read-only areas

| Path | Notes |
|---|---|
| `backend/` | B5 BFF (FastAPI). GET-only. Includes `app.py`, `models/`, `repository/`, `tests/`, `Dockerfile`, `requirements.txt`. |
| `backend/tests/test_route_scan_get_only.py` | Structural enforcement of GET-only. Must remain green at every milestone. Do not weaken or skip. |
| `frontend/` | B5 Evidence Console. Next.js 14 app. Read-only toward the BFF. |
| `bundles/` | B5 evidence bundles. Mounted read-only into the BFF container by `docker-compose.yml`. |
| `tools/bundler/` | Bundle-building tooling. Used by research / B5; not part of the product write path. The future product evidence exporter (M7) is a separate `backend_ops/` package, not a modification of `tools/bundler/`. |
| `docker-compose.yml` | Currently a B5-only two-service compose. M1.8 / M4.10 will add `postgres`, `operations_api`, and `operator_console` services in additive edits. Existing `backend` and `frontend` services must keep working unchanged. |
| `docs/B5_HANDOFF_NOTE.md`, `docs/B5_BUNDLE_CONTRACT.md`, `docs/B5_ACCEPTANCE_CHECKLIST.md`, `docs/B5_DEMO_RUNBOOK.md`, `docs/B5_TROUBLESHOOTING.md` | B5 reference documentation. Read freely. Do not rewrite to claim new product behavior. |

**Why:** The B5 surface is the demonstrably-correct read-only evidence layer
the project will export bundles **into**. Mutating it from the product path
breaks the audit story that justifies the whole productization effort.

**Condition for editing:** A documented bug fix that (a) is explicitly
authorized in the slice prompt, (b) does not add any forbidden HTTP method,
and (c) keeps `backend/tests/test_route_scan_get_only.py` green. Additive
compose edits in M1.8 / M4.10 do not modify the existing B5 service blocks
beyond what is strictly required to coexist on the same network.

---

## D. Research / runtime read-only reference areas

| Path | Notes |
|---|---|
| `src/` | Research + Path B + Path C + B1–B4 runtime. Includes `event_loop.py`, `event_loop_c.py`, `session/`, `agents/`, `adaptive/`, `agent_memory/`, `correlator/`, `replan/`, `outcome_persistence/`, `outcome_store.py`, `policy_gate.py`, `evaluation.py`, `action_code_mapper.py`, `case_translation.py`, `event_state_mapper.py`, `event_schema.py`, `event_engine.py`, `event_sequence.py`, `execution_adapters.py`, `graph.py`, `llm_backend.py`, `llm_providers/`, `rag_setup.py`, `retrieval.py`, `supervisor.py`, `twin_state.py`, `learning/`, `api/`. **Note:** `src/evaluation.py` and `src/action_code_mapper.py` are also category E (no-write, ever). |
| `scripts/` | `batch_eval_runner.py`, `build_cases_from_bank.py`, `generate_thesis_report.py`, `phase6_batch_eval.py`, `retrieval_benchmark.py`, `run_session.py`, `session_eval_harness.py`. |
| `tests/` | 105 top-level pytest files covering research + cross-cutting invariants. The product workstream adds tests under `backend_ops/tests/` (or a new `tests/product/` subtree if M1.9 chooses that layout); it does not edit the existing `tests/` files. |
| `app.py` (repo root) | Pre-existing course demo entry point. |
| `PATH_C_BOUNDARY.md`, `PATH_C_SCHEMA_REGISTRY.md` (repo root) | Existing engineering boundaries for the research path. Authoritative for research-core protection. Cite, do not rewrite. |
| `legacy_v2/` | Legacy reference assets. Read-only. |

**Why:** This is the research and evidence runtime that produces the data B5
consumes. The product backbone does not own it and cannot change its
behavior. Touching it would invalidate the existing tests (105 files), the
course-baseline reproducibility, and the dual-track truth model the RFC is
built on.

**Condition for editing:** None during M0–M7 product backbone work. After the
product backbone exists, selective integration of B1–B4 capabilities (RFC
§1.4) may justify scoped changes — those would require a new ADR and an
explicit human-approved slice.

---

## E. Forbidden production-write areas (L1 oracle / benchmark)

| Path | Notes |
|---|---|
| `data/cases/` | Hand-labeled benchmark cases (`M01.json`, …). OracleTruth source. |
| `evaluation.py` (repo root) — and the canonical `src/evaluation.py` | Research evaluator. The benchmark ruler. |
| `action_code_mapper.py` (repo root) — and the canonical `src/action_code_mapper.py` | Action-code mapping for benchmark scoring. |

**Why:** These three artifacts are the L1 frozen research core. Their
stability is what gives the project a credible, reproducible benchmark and a
defensible "we did not change the ruler to fit the result" claim. Production
runtime must never write into them. `ObservedOutcome` from production
simulation may inform memory and future learning, but it must not be promoted
into `data/cases/` automatically — promotion is an explicit human curation
step that is out of scope for v0.1.

**Condition for editing:** None. Read-only forever for the productization
workstream. Any genuine update would be a separate human-led research-side
change committed against the original course baseline, not against this
productization workspace.

---

## Quick lookup

If a slice prompt asks you to touch a path, find the path in the table below.
If the path is not listed, fall back to the longest matching prefix; if still
unsure, treat the path as forbidden and ask the human.

| Path or prefix | Category | M0 editable? |
|---|---|---|
| `docs/product/**` | A | **Yes** |
| `docs/product/ADR/**` | A / B (M0.5) | Yes from M0.5 |
| `backend_ops/**` | B | No (created in M1.1) |
| `frontend_ops/**` | B | No (created in M4.1) |
| `shared/**` | B | No (introduced when first needed, not in M0) |
| `demo_data/**` | B | No (introduced in M1.7 / M6.9) |
| `backend/**` | C | No |
| `backend/tests/test_route_scan_get_only.py` | C (must stay green) | No |
| `frontend/**` | C | No |
| `bundles/**` | C (existing) — new bundles produced by M7 exporter live alongside but do not overwrite | No |
| `tools/bundler/**` | C | No |
| `docker-compose.yml` | C; additive product services may be appended in M1.8 / M4.10 | No |
| `src/**` | D | No |
| `src/evaluation.py`, `src/action_code_mapper.py` | D **and** E | No |
| `scripts/**` | D | No |
| `tests/**` | D | No |
| `app.py` (repo root) | D | No |
| `PATH_C_BOUNDARY.md`, `PATH_C_SCHEMA_REGISTRY.md` | D | No |
| `legacy_v2/**` | D | No |
| `data/cases/**` | E | **Never** |
| `evaluation.py` (repo root) | E | **Never** |
| `action_code_mapper.py` (repo root) | E | **Never** |
| `Supply_Chain_AI_Control_Tower_Productization_RFC_v0_1.md` (root and `docs/`) | A (the `docs/` copy is the canonical product spec; the root copy is an unintended duplicate flagged in the recon report) | Read freely. RFC edits require an explicit RFC-amendment slice. |
| `docs/PRODUCTIZATION_ROADMAP_v1_1.md` | A (execution plan) | Read freely. Roadmap edits require an explicit roadmap-amendment slice. |

---

## Operating rules

1. The current slice may modify only paths listed under "Allowed files" in
   its own prompt. Mere category-A membership is not a license to touch
   anything in `docs/product/` opportunistically.
2. If a slice discovers it needs to modify a category C / D / E path, **stop
   and surface the conflict to the human**. Do not work around it by
   restructuring code into a different directory.
3. Adding a new top-level directory (e.g. `backend_ops/`, `frontend_ops/`,
   `shared/`, `demo_data/`) is itself a milestone event — it must happen in
   the slice the Roadmap assigns to it, not as a side effect of other work.
4. When in doubt, the most restrictive applicable category wins. Forbidden
   beats read-only beats writable.
