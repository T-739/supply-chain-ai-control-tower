# Code Reconnaissance Report (M0.0)

**Slice:** M0.0 — Code Reconnaissance
**Date:** 2026-05-01
**Workspace:** `supply-chain-ai-control-tower` (productization workspace copied from
the final course baseline `supply-chain-twin-D3_pathc`)
**Author tooling:** Claude Code recon pass, read-only.

This report records the **actual** repository state observed at the start of the
productization effort. It is the factual ground truth that all later M0 / M1 docs
(boundary, ownership map, prompt template) must agree with. It does not propose
any code changes.

---

## 1. Repo identity

| Item | Value |
|---|---|
| Detected repo root | `/Users/tianshi/Desktop/Generative Model Final Project/supply-chain-ai-control-tower` |
| Is a git repository | Yes (`.git/` present) |
| Current branch | `main` |
| Most recent commits | `fc06d95 Add README for course submission` → `93d08d3 Add ignore rules for local build artifacts` → `065982e Add B5 local deployment compose setup` → `9595fb1 Add B5 showcase bundles and hydration fix` → `a0c2492 B5 closeout baseline` |
| Looks like a copy of the B5 / Path C baseline | Yes — top-level layout (`backend/`, `frontend/`, `bundles/`, `tools/bundler/`, `src/`, `tests/`, `data/cases/`, `PATH_C_BOUNDARY.md`, `PATH_C_SCHEMA_REGISTRY.md`, `B1_…` / `B2_…` / `B3_…` / `B4_…` boundary docs, `D3_…` proposal docs, `app.py`) matches the documented `supply-chain-twin-D3_pathc` baseline described in the RFC. |

### 1.1 `git status --short`

```text
 M frontend/next-env.d.ts
?? Supply_Chain_AI_Control_Tower_Productization_RFC_v0_1.md
?? docs/PRODUCTIZATION_ROADMAP_v1_1.md
?? docs/Supply_Chain_AI_Control_Tower_Productization_RFC_v0_1.md
```

Working tree is **not clean**. One tracked file is modified
(`frontend/next-env.d.ts`, a Next.js auto-generated declaration file) and three
untracked productization documents are present (the RFC at the repo root, plus
the RFC and Roadmap inside `docs/`). The modified `next-env.d.ts` predates this
recon pass and is not produced by M0 work.

---

## 2. Productization spec documents

| Document | Expected location | Found? | Notes |
|---|---|---|---|
| **RFC v0.1** (`Supply_Chain_AI_Control_Tower_Productization_RFC_v0_1.md`) | `docs/` and/or repo root | Yes — present in **both** `./` and `docs/`. Files are byte-for-byte identical (1296 lines each). | Two copies on disk is a minor risk: future edits could diverge silently. Recommend canonicalizing on `docs/Supply_Chain_AI_Control_Tower_Productization_RFC_v0_1.md` and removing or symlinking the root copy in a later cleanup slice. |
| **Roadmap v1.1** (`PRODUCTIZATION_ROADMAP_v1_1.md`) | `docs/` | Yes — `docs/PRODUCTIZATION_ROADMAP_v1_1.md` (428 lines). Single copy. | Treat this as the authoritative roadmap. |

Both required source-of-truth documents are present, so M0 is **not** blocked
on missing spec input.

---

## 3. Where the existing B5 surface lives

| Asset | Path | Observed contents |
|---|---|---|
| B5 BFF (read-only FastAPI) | `backend/` | `app.py`, `Dockerfile`, `requirements.txt`, `models/`, `repository/`, `tests/`, `__init__.py` |
| B5 GET-only enforcement test | `backend/tests/test_route_scan_get_only.py` | **Exists.** Asserts no POST/PUT/PATCH/DELETE route is registered on the B5 backend. This is the structural guard that productization work must keep green. |
| B5 backend tests overall | `backend/tests/` | `conftest.py`, `test_app_integration.py`, `test_bundle_repository_contract.py`, `test_bundler_tool.py`, `test_route_scan_get_only.py`, `test_session_artifact_route.py` |
| B5 frontend (Next.js) | `frontend/` | `package.json` (`name: "b5-frontend", version: "0.2.0"`, Next.js 14 + React 18 + Vitest), `Dockerfile`, `next.config.js`, `src/{app,components,lib,__tests__,test-setup.ts}`, `tsconfig.json`, `vitest.config.ts` |
| B5 bundle artifacts | `bundles/` | Showcase / demo bundles consumed by the BFF |
| B5 bundler tooling | `tools/bundler/` | `bundle_schema.py`, `bundler.py`, `fixture_builder.py`, `showcase_builder.py`, `__main__.py` |
| B5 docker-compose | `docker-compose.yml` | Two services (`backend`, `frontend`); `bundles/` mounted **read-only** into the BFF container; ports 3000 (frontend) and 8001 (BFF). Confirms B5 is the GET-only evidence stack. |

---

## 4. Where the research / runtime core lives

| Asset | Path | Notes |
|---|---|---|
| Research core / runtime | `src/` | Path B + Path C + B1-B4 modules. Includes `event_loop.py`, `event_loop_c.py`, `session/`, `agents/`, `adaptive/`, `agent_memory/`, `correlator/`, `replan/`, `outcome_persistence/`, `outcome_store.py`, `policy_gate.py`, `evaluation.py`, `action_code_mapper.py`, `case_translation.py`, `event_state_mapper.py`, `event_schema.py`, `event_engine.py`, `event_sequence.py`, `execution_adapters.py`, `graph.py`, `llm_backend.py`, `llm_providers/`, `rag_setup.py`, `retrieval.py`, `supervisor.py`, `twin_state.py`, `learning/`, `api/`. |
| Frozen L1 oracle data | `data/cases/` | Hand-labeled JSON cases (`M01.json`, `M02.json`, …). Per RFC §1.1 these are oracle truth and must not be written from the product path. |
| Other research data | `data/` | `baseline_twin_state.json`, `case_summary.csv`, `eval_*.csv`, `configs/`, `knowledge/`, `mappings/`, `phase6_eval/`, `scenarios/`. |
| Research scripts | `scripts/` | `batch_eval_runner.py`, `build_cases_from_bank.py`, `generate_thesis_report.py`, `phase6_batch_eval.py`, `retrieval_benchmark.py`, `run_session.py`, `session_eval_harness.py`. |
| Top-level demo runner | `app.py` | Pre-existing course demo entry point. |
| Path C boundary docs | `PATH_C_BOUNDARY.md`, `PATH_C_SCHEMA_REGISTRY.md` (repo root) | Existing engineering boundary docs — keep as authoritative reference for research-core protection. |

---

## 5. Tests

| Item | Path | Observed |
|---|---|---|
| Top-level test suite | `tests/` | 105 `test_*.py` files plus `conftest.py`, `fixtures/`, `scripts_shim.py`. Covers Path B/C runtime, agent memory, adaptive policy, correlators, replan, evaluation, etc. |
| B5 backend tests | `backend/tests/` | 5 test files (see §3). |
| Frontend tests | `frontend/src/__tests__/` + `vitest.config.ts` | Vitest. |

---

## 6. Dependency / build configuration

| File | Present? | Notes |
|---|---|---|
| `pyproject.toml` (repo root) | **Not present** |
| `requirements.txt` (repo root) | **Not present** |
| `requirements-dev.txt` (repo root) | **Not present** |
| `backend/requirements.txt` | Yes | Pins only the B5 BFF runtime: `fastapi>=0.115,<1`, `uvicorn[standard]>=0.30,<1`, `pydantic>=2.10,<3`. |
| `frontend/package.json` | Yes | Next.js 14, React 18, Vitest 2 + Testing Library. |
| `docker-compose.yml` | Yes | B5-only, two services, bundles mount read-only. |
| `.dockerignore`, `.gitignore` | Yes | Present. |

**Implication for M1:** there is currently no top-level Python project file. The
research-core dependencies are managed elsewhere (per-script imports against the
existing dev environment). The future `backend_ops/` will need its own dependency
manifest (per Roadmap M1.2), and the M1 author should decide whether to introduce
a top-level `pyproject.toml` or keep dependencies scoped per service. This is a
question for ADR-003 and M1.2; it is **not** to be answered in M0.

---

## 7. Major top-level directories

```text
.claude/                # Claude Code workspace settings (existing)
backend/                # B5 BFF (GET-only)
bundles/                # B5 evidence bundles
data/                   # research data, includes frozen data/cases/
docs/                   # boundary / contract / handoff / roadmap / RFC docs
frontend/               # B5 evidence console (Next.js)
legacy_v2/              # legacy reference assets
scripts/                # research / harness scripts
src/                    # research + Path B + Path C + B1-B4 runtime
tests/                  # top-level pytest suite (research + cross-cutting)
tools/                  # tools/bundler/ (bundle building)
```

Plus the various `B*_*.md`, `D3_*.docx`, `Path_C_*.docx`/`.csv`,
`PATH_C_*.md`, `SPEC*.md`, and `Supply_Chain_*.docx`/`.md` documentation files
at the repo root.

---

## 8. Files specifically inspected during recon

### 8.1 Found

- `README.md` (root) — short course-submission README; no productization claims yet.
- `docker-compose.yml` (root) — B5 two-service compose, bundles read-only mount.
- `backend/` — entire layout listed in §3.
- `backend/requirements.txt` — listed in §6.
- `backend/tests/test_route_scan_get_only.py` — exists; enforces GET-only.
- `frontend/` and `frontend/package.json` — listed in §3.
- `tests/` — 105 test files; `tests/conftest.py` present.
- `Supply_Chain_AI_Control_Tower_Productization_RFC_v0_1.md` (root **and** `docs/`)
- `docs/PRODUCTIZATION_ROADMAP_v1_1.md`
- `PATH_C_BOUNDARY.md` (root)
- `PATH_C_SCHEMA_REGISTRY.md` (root)
- `docs/B5_HANDOFF_NOTE.md`
- `docs/B5_BUNDLE_CONTRACT.md`
- `tools/bundler/` and `data/cases/` (sample listing only)

### 8.2 Inspected but not found

- `pyproject.toml` (repo root) — absent.
- `requirements.txt` (repo root) — absent.
- `requirements-dev.txt` (repo root) — absent.
- `frontend/README.md` — not present in the frontend directory tree observed.
- `B5_HANDOFF_NOTE.md` and `B5_BUNDLE_CONTRACT.md` at the **repo root** —
  absent at root, but present under `docs/` (`docs/B5_HANDOFF_NOTE.md`,
  `docs/B5_BUNDLE_CONTRACT.md`). Not a blocker — they exist, just under a
  different path than the task brief enumerated.

---

## 9. M0.1 Workspace Baseline check

Per task instructions, no `git tag` was created automatically because the
working tree is not clean (see §1.1).

**Recommended human action**, in this exact order. The baseline tag must be
placed on the **copied B5 baseline HEAD** (the clean tree as it was when the
workspace was forked from `supply-chain-twin-D3_pathc`), **before** any M0
productization documents are committed. Otherwise the tag would no longer mean
"the B5 starting point" — it would silently include productization docs.

1. **Restore or resolve any tracked dirty file first.** In particular,
   `frontend/next-env.d.ts` must be reverted (`git checkout -- frontend/next-env.d.ts`)
   if the change is just a local Next.js regeneration, or committed against
   the appropriate B5 closeout history if it is a real change. The tracked
   working tree must read clean against `HEAD`.
2. **Remove or explicitly resolve the root duplicate RFC**
   (`Supply_Chain_AI_Control_Tower_Productization_RFC_v0_1.md` at the repo
   root, byte-identical to `docs/Supply_Chain_AI_Control_Tower_Productization_RFC_v0_1.md`).
   Recommended: delete the root copy and keep the `docs/` copy as canonical.
   Whichever is chosen, do it deliberately — do not let the duplicate persist
   silently, and do not let it be carried into the baseline tag.
3. **Create the baseline tag on the current copied B5 baseline HEAD**, before
   committing any M0 productization document:

   ```bash
   git tag productization-baseline-from-b5
   ```

   This freezes the B5 starting point of the productization workstream. The
   tag must point at the clean B5 baseline commit, not at a commit that
   already contains productization docs. Do not force-update or delete this
   tag once created.
4. **Then** stage and commit the M0 productization documents (the four files
   under `docs/product/` from this slice, plus the RFC and Roadmap copies
   placed under `docs/`). These commits land on top of the tagged baseline,
   so the tag continues to mean "B5 baseline before productization began".

If the dirty tracked file cannot be cleanly resolved immediately, do **not**
work around it by `git stash` + tag + `git stash pop`. Resolve the file
properly first; the baseline tag must reflect a real, intentional B5 baseline
state.

**Do not** recommend committing the M0 productization docs before the baseline
tag is created.

---

## 10. Risks and uncertainties before M1 starts

| # | Risk | Why it matters | Mitigation |
|---|---|---|---|
| R1 | Two copies of the RFC exist (`./` and `docs/`) and are currently identical. | Future edits could diverge silently and produce two competing "sources of truth". | Canonicalize on the `docs/` copy in a small cleanup commit before M0.5 ADRs land. |
| R2 | No top-level Python project file (`pyproject.toml` / root `requirements.txt`). | The future `backend_ops/` needs an explicit dependency surface, and we have not yet decided whether to introduce a monorepo `pyproject.toml` or keep per-service requirements. | Defer the decision to ADR-003 / M1.2. Do not improvise in M0. |
| R3 | Working tree is not clean at M0 start. | Cannot create the baseline tag safely; risks losing the unrelated `frontend/next-env.d.ts` change. | Resolve per §9 before tagging. |
| R4 | The B5 GET-only guard (`backend/tests/test_route_scan_get_only.py`) is currently the **only** structural enforcement of the read-only boundary. | If a later slice accidentally adds a write route to `backend/`, only this single test will catch it. | M1 cross-cutting tests must explicitly keep this test green; add a "no forbidden file mutation" test as Roadmap §12 requires, no later than M1. |
| R5 | The frontend's `next-env.d.ts` is already showing up as modified — this file is auto-regenerated by `next build` / `next dev`. | Easy to re-dirty the working tree just by running the frontend locally. | Document in the local runbook (M8.5) that `next-env.d.ts` regeneration is expected; do not commit transient changes. |
| R6 | `frontend/README.md` not present. | Minor: the task brief listed it as something to inspect. | Not a blocker. The `frontend/package.json` `description` field already states the surface is read-only. A future M8 doc slice can add a `frontend/README.md` if needed. |
| R7 | Top-level tests (`tests/`, 105 files) and `backend/tests/` use **separate** pytest roots / conftests. | Adding `backend_ops/tests/` later must not collide with these or accidentally pull in research-core fixtures. | M1.9 must explicitly choose a test discovery layout (likely a per-service `tests/` directory under `backend_ops/`) and document it. |

---

## 11. Do not start M1 until these are confirmed

In strict order:

- [ ] **Tracked dirty files resolved** — `frontend/next-env.d.ts` reverted or
      properly committed against B5 history; working tree reads clean against
      `HEAD` (M0.1 prerequisite).
- [ ] **Root duplicate RFC resolved** — root copy deleted (recommended) or the
      duplication explicitly accepted in writing; not silently carried into the
      baseline tag.
- [ ] **`git tag productization-baseline-from-b5` created on the clean B5
      baseline HEAD**, **before** any M0 productization doc is committed.
- [ ] **Then** the M0 productization docs committed on top of the tagged
      baseline:
      `docs/product/CODE_RECON_REPORT.md`,
      `docs/product/PRODUCTIZATION_BOUNDARY.md`,
      `docs/product/FILE_OWNERSHIP_MAP.md`,
      `docs/product/CLAUDE_CODE_PROMPT_TEMPLATE.md`,
      and (from M0.4 / M0.5) `docs/product/PRODUCT_ACCEPTANCE_MATRIX.md` and
      `docs/product/ADR/ADR-001…ADR-007*.md`.
- [ ] **No write route** added to `backend/` (verify
      `backend/tests/test_route_scan_get_only.py` still passes).
- [ ] **No file under `data/cases/`, `evaluation.py`, or `action_code_mapper.py`**
      modified by any M0 slice.

Until every item above is satisfied, M1 (`backend_ops/` skeleton, dependency
setup, Alembic, identity tables, Compose updates) must not begin.
