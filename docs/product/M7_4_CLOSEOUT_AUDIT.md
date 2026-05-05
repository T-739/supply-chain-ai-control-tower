# M7.4 — Evidence Report Renderer Closeout Audit

Slice ID: **M7.4b** (documentation-only closeout for the M7.4
route-free Markdown renderer landed in M7.4a).

This document is the closeout audit for the M7.4 work. It
records the verdict, the public surface added, the report
semantics, the boundary checks, the test evidence, and the
recommended next milestone. It does not introduce any new
production behavior — every claim in this audit corresponds
to code that has already landed and tests that have already
been recorded green.

---

## 1. Executive verdict

- **M7.4 route-free renderer is complete.** The
  `render_single_incident_evidence_reports(...)` entry point
  reads an already-written single-incident product evidence
  bundle and writes the two derived Markdown views
  (`review_report.md`, `audit_report.md`) on disk.
- **Ready for M7.5 — B5 Compatibility Decision Gate.** No
  M7.4-side blockers. The renderer is the last write-side
  M7 seam needed before the B5 read-side decision.
- **No blockers.** All M7.4 tests pass; the M7.2b writer and
  M7.3b endpoint regressions stay green; the `/ops` route
  surface remains pinned at exactly 22 entries; the Alembic
  head remains `0013_evidence_exports`.
- **Renderer remains deliberately uncomposed from the export
  endpoint.** `POST /ops/incidents/{incident_id}/export-bundle`
  continues to behave exactly as it did at the end of M7.3b —
  it does not call `render_single_incident_evidence_reports`.
  Wiring the renderer into the request path is out of scope
  for M7.4 and is intentionally deferred so the M7.5 gate can
  decide the wiring shape.
- **Reports are derived views, not durable evidence.** The
  bundle's `metadata.json` plus the eight per-incident JSON
  files remain the durable evidence package. `review_report.md`
  and `audit_report.md` are byte-for-byte regeneratable from
  that JSON; deleting them and re-running the renderer
  produces identical bytes.

---

## 2. Git state

- Current branch: `main`
- Current `HEAD` commit: `38d479c6b300b774f88b45b672a674a030cd162c`
- M7.4a commit hash: `38d479c6b300b774f88b45b672a674a030cd162c`
  (commit message: `feat: add M7 route-free evidence report
  renderer`)
- `git status --short` at the start of this audit: clean (no
  output)

Recent log (`git log --oneline -5`):

```
38d479c feat: add M7 route-free evidence report renderer
7643284 feat: add M7 single incident evidence export endpoint
8ace7f1 feat: add M7 evidence exports persistence
e242d1e feat: add M7 route-free evidence bundle writer
3467c8a feat: add M7 read-only evidence snapshot collector
```

The M7.4a commit is the only commit attributable to M7.4 in
this audit window.

---

## 3. Files changed by M7.4a

The M7.4a commit touches exactly three files:

- `backend_ops/app/exporters/evidence_bundle/reports.py`
  — the new route-free, DB-free, LLM-free renderer module.
- `backend_ops/app/exporters/evidence_bundle/__init__.py`
  — re-exports the new public surface from
  `reports.py` next to the existing M7.2b writer surface.
- `backend_ops/tests/test_evidence_bundle_reports_m7.py`
  — focused pytest coverage for the renderer (29 tests).

No other files were touched by M7.4a. In particular: no
files under `backend/`, `frontend/`, `frontend_ops/`,
`src/`, `scripts/`, `tools/bundler/`, `data/cases/`,
`backend_ops/alembic/`, `backend_ops/app/api/`,
`backend_ops/app/models/`, or `backend_ops/app/db/`.

---

## 4. Public API

The renderer's public surface lives under
`backend_ops.app.exporters.evidence_bundle` and is
re-exported alongside the M7.2b writer surface.

### Entry point

```python
def render_single_incident_evidence_reports(
    bundle_dir: Path,
) -> EvidenceReportRenderResult
```

Reads an already-written single-incident product evidence
bundle directory and writes the two derived Markdown views.
Caller controls `bundle_dir`; the renderer never embeds the
repo `bundles/` path or defaults the destination.

### Result type

`EvidenceReportRenderResult` is a frozen dataclass exposing:

- `bundle_dir: Path` — the input bundle directory.
- `review_report_path: Path` — `bundle_dir / "review_report.md"`.
- `audit_report_path: Path` — `bundle_dir / "audit_report.md"`.
- `bundle_id: str` — the bundle's `metadata.bundle_id`.
- `incident_id: str` — the bundle's single
  `metadata.incident_ids[0]`.
- `audit_log_count: int` — the number of audit rows reflected
  into `audit_report.md` (deterministic summary count).

### Error classes

All renderer errors derive from `EvidenceReportRenderError`:

- `EvidenceReportInvalidBundleError` — the bundle directory,
  `metadata.json`, or required per-incident JSON files are
  missing, malformed, or do not describe a `single_incident`
  product bundle (e.g. wrong `bundle_kind`, zero or multiple
  `incident_ids`, missing `incidents/{id}/` subtree, missing
  required JSON file).
- `EvidenceReportConflictError` — a `review_report.md` or
  `audit_report.md` already exists at the target path with
  bytes that differ from the renderer's output. The renderer
  refuses to overwrite and the existing file is left
  untouched.
- `EvidenceReportForbiddenContentError` — either the loaded
  bundle JSON or the rendered Markdown contains content
  forbidden by `PRODUCT_EVIDENCE_EXPORT_CONTRACT.md` §10
  (LLM / chain-of-thought leakage, L1 / OracleTruth fields,
  L1 path fragments, secrets). The renderer fails closed
  rather than silently redacting and writes neither report.

---

## 5. Renderer behavior

The renderer's contract behavior, as implemented in
`backend_ops/app/exporters/evidence_bundle/reports.py`:

- **Validates `metadata.json`.** The file must exist under
  `bundle_dir`, parse as JSON, be a JSON object, carry a
  non-empty string `bundle_id`, and pass the per-bundle
  product checks below.
- **Requires `bundle_kind == "single_incident"`.** Any other
  `bundle_kind` (including showcase / research bundle kinds)
  is rejected. The renderer must not guess on ambiguous or
  non-product bundles.
- **Requires exactly one `incident_ids` entry.** Zero or
  multiple incident ids both raise
  `EvidenceReportInvalidBundleError`. The single id must be
  a non-empty string.
- **Validates required incident JSON files.** Every one of
  the eight files specified by the M7.1 contract must exist
  under `incidents/{incident_id}/` and parse as JSON of the
  expected top-level shape:
  - `incident.json` (object)
  - `events.json`, `recommendations.json`,
    `policy_decisions.json`, `human_decisions.json`,
    `action_attempts.json`, `observed_outcomes.json`,
    `audit_log.json` (each an array)
- **Writes `review_report.md` and `audit_report.md`** at the
  top level of `bundle_dir`. No other files are written.
  Sibling JSON files are never modified.
- **Deterministic UTF-8 Markdown with trailing newline.**
  The output uses LF line endings, ends with a single
  trailing newline, and is byte-identical for byte-identical
  input bundles. No wall-clock time, no UUIDs, no random
  values, no filesystem-dependent ordering: the audit
  timeline is sorted by `(created_at ASC, id ASC)` and
  every other section is built from the JSON in fixed
  insertion order.
- **Idempotent same-content writes.** If a target report
  already exists with byte-identical bytes, the renderer
  treats it as success and leaves the file untouched (the
  on-disk mtime does not change). A second call against an
  unchanged bundle is therefore a no-op.
- **Conflict-on-different-existing-report behavior.** If a
  target report already exists with different bytes, the
  renderer raises `EvidenceReportConflictError` and does
  not overwrite it. If the conflicting file is
  `review_report.md`, the renderer raises before writing
  `audit_report.md`, so neither file's prior state is
  disturbed.
- **Reject-on-forbidden-content behavior.** Loaded JSON is
  recursively scanned against the contract §10 vocabulary
  (forbidden payload keys, L1 path fragments). The rendered
  Markdown is then scanned for the same tokens as a
  defence-in-depth pass — a value carried into the report
  text (e.g. an incident title containing the literal token
  `prompt`) still trips the scan. On any hit the renderer
  raises `EvidenceReportForbiddenContentError` and writes
  neither report.
- **Does not modify JSON evidence.** The renderer never
  opens any `*.json` file under `bundle_dir` for writing.
  The dedicated regression test
  `test_renderer_does_not_modify_bundle_json` confirms that
  every JSON file's bytes are unchanged across a render.
- **Does not write DB or audit rows.** No SQLAlchemy
  session, no `audit_logs` row, no `evidence_exports` row.
  The renderer takes no DB handle as input and never
  imports `backend_ops.app.db.*`,
  `backend_ops.app.services.audit`, or any SQLAlchemy
  package.

---

## 6. Report semantics

### `review_report.md`

A factual summary built only from facts that are already
present in the bundle JSON. Sections (in fixed order):

- `# Evidence Review Report` title.
- `## Bundle` — bundle id, bundle kind.
- `## Incident` — incident id, title, type, severity,
  status, optional network id (only when present).
- `## Counts` — events, recommendations, policy decisions,
  human decisions, action attempts, observed outcomes,
  audit log entries.
- `## Latest recommendation` — id, governance truth risk
  level, recommended action, recommended candidate type,
  model version, policy version. Renders `None recorded.`
  when the array is empty.
- `## Latest policy decision` — id, route, risk level,
  reason code, policy version. `None recorded.` when empty.
- `## Latest human decision` — id, decision type, selected
  action type, signed_at, user id. `None recorded.` when
  empty (the renderer does **not** fabricate a human
  decision).
- `## Latest action attempt` — id, action type, status,
  created_at, completed_at. `None recorded.` when empty.
- `## Latest observed outcome` — id, outcome status,
  cost actual, SLA preserved, delay hours, recorded_at.
  `None recorded.` when empty.

The review report is intentionally compact and factual. It
is not a thesis narrative, it never includes hidden
reasoning, and it never claims an `ObservedOutcome` is
benchmark truth.

### `audit_report.md`

A pointer-style audit timeline built from
`audit_log.json`:

- `# Evidence Audit Report` title.
- `## Bundle` — bundle id, incident id.
- `## Audit log` — `Total entries: N` plus an explicit note
  that the full `before_json` / `after_json` payloads stay
  in `audit_log.json` (and are intentionally not duplicated
  in the Markdown). One bullet per audit row, sorted by
  `(created_at ASC, id ASC)`. Each bullet carries only
  pointer-style fields: `created_at`, `id`, `event_name`,
  `actor_type`/`actor_id`, `entity_type`/`entity_id`,
  `incident_id`. `evidence.exported` rows are surfaced
  in the timeline alongside other audit events.

### Forbidden-content posture

By construction and by test, neither Markdown report
contains:

- `chain_of_thought`, `reasoning`, `thought_process`,
  `thoughts`, `prompt`, `prompt_body`, `prompt_text`,
  `system_prompt`, `llm_response`, `llm_raw_response`,
  `llm_completion`, or any other LLM raw response;
- `oracle_truth`, `oracle_truth_id`, `case_id`,
  `evaluation_id`, or any L1 OracleTruth-style field;
- string paths under `data/cases/`, references to
  `evaluation.py` / `src/evaluation.py`,
  `action_code_mapper.py` / `src/action_code_mapper.py`,
  or any other L1 research core path fragment;
- `api_key`, `apiKey`, `API_KEY`, `secret`, `secret_key`,
  `client_secret`, `provider_credentials`, `bearer_token`,
  `password`, or any other secret-shaped field.

`ObservedOutcome` remains operational evidence only. The
review report renders it as `Latest observed outcome` and
never labels it `OracleTruth` or asserts that a production
outcome equals or replaces benchmark truth.

---

## 7. Test evidence

All commands were executed from the repo root against the
M7.4a `HEAD` (`38d479c`).

### Renderer tests

```
$ python3 -m pytest backend_ops/tests/test_evidence_bundle_reports_m7.py -q
.............................                                            [100%]
29 passed in 0.37s
```

### M7.2b writer + M7.3b endpoint regressions

```
$ python3 -m pytest backend_ops/tests/test_evidence_bundle_writer_m7.py \
                    backend_ops/tests/test_evidence_export_endpoint_m7.py -q
................................................................         [100%]
64 passed in 0.73s
```

### B5 GET-only route scan

```
$ python3 -m pytest backend/tests/test_route_scan_get_only.py -q
..                                                                       [100%]
2 passed in 0.16s
```

### Pinned 22-route `/ops` surface

The 22-route invariant is pinned across several test
modules (M5 record-outcome API, M6 stockout candidate
route, M6 stockout generation route, M6 generated
stockout lifecycle):

```
$ python3 -m pytest \
    backend_ops/tests/test_record_outcome_api_m5.py \
    backend_ops/tests/test_stockout_candidate_route_m6.py \
    backend_ops/tests/test_stockout_generation_route_m6.py \
    backend_ops/tests/test_generated_stockout_lifecycle_m6.py \
    -q -k "route_surface or 22 or surface"
............................                                             [100%]
28 passed, 64 deselected in 0.51s
```

### Static surface checks

- `/ops` route count: **22**.
- No `PUT`, `PATCH`, or `DELETE` route under `/ops`
  (verified by enumerating `app.routes` and asserting the
  method set).
- Alembic head: `0013_evidence_exports`.

The full enumerated `/ops` surface (path + method) is:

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

---

## 8. Boundary verification

M7.4 did **not**:

- add any HTTP route. The `/ops` surface is unchanged at
  exactly 22 path-method entries; M7.3b's
  `POST /ops/incidents/{incident_id}/export-bundle` remains
  the only export-side route.
- change Alembic. The head remains
  `0013_evidence_exports`; no migration was added or
  edited.
- change DB schema. No model under
  `backend_ops/app/models/` was touched. The renderer
  takes no SQLAlchemy session and never imports any DB
  module.
- change B5 backend. No file under `backend/` was modified.
  The B5 `backend/` GET-only invariant stays intact.
- change B5 frontend. No file under `frontend/` was
  modified.
- change Operator Console. No file under `frontend_ops/`
  was modified.
- touch L1 research core. No edit, read, or import of
  `data/cases/`, `evaluation.py`, `src/evaluation.py`,
  `action_code_mapper.py`, or `src/action_code_mapper.py`.
- import Path B / Path C runtime into `backend_ops`. The
  renderer module's only first-party import is from
  `backend_ops.app.services.evidence_snapshot` (to reuse
  the contract §10 forbidden-vocabulary constants).
- introduce LLM provider, SDK, API key, prompt body,
  generated narrative, or raw response. The renderer is
  templated Markdown only; it does no model call and
  stores nothing prompt-shaped.
- mutate any existing showcase bundle. All renderer tests
  use `tmp_path`; the renderer takes its `bundle_dir` from
  the caller and has no default destination, so the repo
  `bundles/` directory is never touched.

---

## 9. Known deliberate non-goals

The following items are explicitly **not** part of M7.4 and
are deferred to later M7 slices:

- **The renderer is not yet called by
  `POST /ops/incidents/{incident_id}/export-bundle`.** The
  M7.3b endpoint behavior is unchanged: it still returns the
  bundle id and writes the JSON evidence + the
  `evidence_exports` row + the `evidence.exported` audit row,
  but it does not call
  `render_single_incident_evidence_reports`. Composing the
  renderer into the request path (or into a separate route)
  is intentionally deferred so the M7.5 compatibility gate
  can decide the wiring shape.
- **B5 compatibility is not decided in M7.4.** The renderer
  satisfies the contract's "derived views are regeneratable
  from the JSON" rule, but whether B5 1.0 can read the
  product bundle as a pure superset (and whether the new
  `review_report.md` / `audit_report.md` files require any
  B5 additive reader changes) is an M7.5 question.
- **B5 code changes, if any, belong only to M7.5 after the
  compatibility gate.** No B5-side code was touched in
  M7.4, and no B5-side code should be touched until M7.5
  produces a written compatibility verdict.
- **Operator Console export trigger belongs to M7.7.** The
  Operator Console UI does not yet surface an export action
  for the new bundle; that work is M7.7 and will not happen
  before M7.5 / M7.6 set the read-side contract.
- **E2E runbook belongs to M7.8.** A documented end-to-end
  walk-through (operator triggers export → bundle on disk →
  reports rendered → B5 displays) is an M7.8 deliverable
  once the upstream slices have stabilised.

---

## 10. Recommended next step

**M7.5 — B5 Compatibility Decision Gate.**

M7.5 should:

- Inspect whether the existing B5 reader code under
  `backend/` can read the M7-emitted product evidence
  bundle shape as a B5 1.0 pure superset, given the
  pending posture M7.2b emits today
  (`bundle_schema_version = "1.0"`, `variant_set = "custom"`,
  `variant_tags = ["operations_export"]`,
  `source.kind = "unknown"`, plus the M7.1 additive
  `bundle_kind` / `incident_ids` / `b5_compatibility`
  fields). The M7.2b writer module docstring spells out
  this posture explicitly and labels the decision gate as
  `M7.5_pending`.
- Inspect whether the M7.4 product-generated
  `review_report.md` / `audit_report.md` require any B5
  additive reader changes (e.g. file enumeration, MIME
  guessing, render-as-Markdown surfaces) or whether the
  current B5 reader can already surface them without code
  changes.
- Produce a written compatibility verdict
  (`docs/product/M7_5_B5_COMPATIBILITY_DECISION.md` or
  similar) that either:
  1. confirms B5 1.0 reads the product bundle as a pure
     superset with no code changes (preferred), and
     unblocks M7.6 / M7.7 / M7.8; or
  2. lists the specific additive B5 reader changes
     required, scoped to a separate slice that respects
     the B5 GET-only rule and does not introduce a B5
     `MAJOR` bump.
- Decide whether to compose
  `render_single_incident_evidence_reports(...)` into the
  M7.3b export endpoint (or a separate route / job). The
  decision should be made jointly with the B5
  compatibility verdict so the wiring choice does not
  require rework once B5 is reading bundles.

Until M7.5 produces that verdict, the renderer remains a
route-free seam that callers (tests, future M7.5 / M7.6
glue, CLI tools, fixture builders) can invoke directly.
