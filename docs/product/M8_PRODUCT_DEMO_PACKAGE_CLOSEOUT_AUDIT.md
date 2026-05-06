# M8 Product Demo Package Closeout Audit

## 1. Executive verdict

**`PASS / ACCEPTED — M8 local product demo package
complete`.**

- M8.0 – M8.7 collectively package the Supply Chain AI
  Control Tower as a **portfolio-grade local product
  demo**. Every required deliverable is present in
  `docs/product/`; every boundary the v0.1 contract
  protects is intact.
- The M0 – M7 engineering backbone (operations write
  path, evidence bridge, B5 read compatibility) is
  unchanged from
  [`M0_M7_PRODUCTIZATION_CLOSEOUT_AUDIT.md`](M0_M7_PRODUCTIZATION_CLOSEOUT_AUDIT.md);
  M8 added no new product functionality.
- This is **not** a production deployment. It does
  **not** claim cloud deployment, real ERP / WMS / TMS
  integration, OAuth / SSO, real LLM provider
  integration, autonomous execution, production-grade
  observability, or production-grade compliance /
  security.
- M8.6 screenshot capture is honestly recorded as
  `CHECKLIST_ONLY_PENDING_CAPTURE`; **no fake
  screenshots exist**, and `docs/product/screenshots/`
  has not been created.

---

## 2. Scope of this audit

- This audit covers **M8.0 – M8.7**, the portfolio /
  demo packaging slices.
- It does **not** re-audit the M0 – M7 engineering
  backbone in full — that was previously accepted by
  [`M0_M7_PRODUCTIZATION_CLOSEOUT_AUDIT.md`](M0_M7_PRODUCTIZATION_CLOSEOUT_AUDIT.md).
- M8 is **packaging / documentation / local demo
  readiness**. The only product-side change in M8 was
  M8.0's narrow Compose mount alignment (commit
  `98150e4`), which preserved business logic, schema,
  and contracts.
- The audit is documentation-only: no code, test,
  Compose, schema, or migration is touched.

---

## 3. Source-of-truth hierarchy

The same hierarchy used at every prior closeout still
applies:

1. **What the system is.** RFC v0.1, the productization
   boundary, and the product acceptance matrix:
   - [`Supply_Chain_AI_Control_Tower_Productization_RFC_v0_1.md`](../Supply_Chain_AI_Control_Tower_Productization_RFC_v0_1.md)
   - [`PRODUCTIZATION_BOUNDARY.md`](PRODUCTIZATION_BOUNDARY.md)
   - [`PRODUCT_ACCEPTANCE_MATRIX.md`](PRODUCT_ACCEPTANCE_MATRIX.md)
2. **In what order.**
   [`PRODUCTIZATION_ROADMAP_v1_1.md`](../PRODUCTIZATION_ROADMAP_v1_1.md)
   plus the per-milestone closeouts (M2, M3, M4, M5,
   M6, M7, M0–M7).
3. **How M8 explains, demonstrates, and packages it.**
   The M8 docs package below.
4. **What outward-facing language is allowed.**
   [`SAFE_CLAIMS.md`](SAFE_CLAIMS.md) governs README,
   demo narration, screenshots / captions, portfolio
   summaries, interviews, and final-closeout text.

---

## 4. M8 deliverable inventory

| Slice    | Commit                                                       | Deliverable                                                                                | Status                              | Notes                                                                                                       |
|----------|--------------------------------------------------------------|--------------------------------------------------------------------------------------------|-------------------------------------|-------------------------------------------------------------------------------------------------------------|
| M8.0     | `98150e4 chore: align compose bundle mount for M8 demo`      | [`docker-compose.yml`](../../docker-compose.yml) — writable `./bundles:/app/bundles` on `operations_api` | Landed                              | Pure-Compose export → B5 review now works without a copy-out workaround. B5 mount stays read-only.         |
| M8.1     | `e1759f8 docs: add M8 product README`                        | [`README_PRODUCT.md`](README_PRODUCT.md)                                                   | Landed                              | Single product entry point.                                                                                  |
| M8.1a/b  | `24131fe docs: add M8 product explainer`                     | [`PRODUCT_EXPLAINER.md`](PRODUCT_EXPLAINER.md)                                             | Landed                              | Multi-audience explanation.                                                                                  |
| M8.1c    | `14638e1 docs: polish M8 product explainer`                  | [`PRODUCT_EXPLAINER.md`](PRODUCT_EXPLAINER.md) (polish)                                    | Landed                              | Polishing pass; same file.                                                                                   |
| M8.2     | `b9c0e55 docs: add M8 system design`                         | [`SYSTEM_DESIGN.md`](SYSTEM_DESIGN.md)                                                     | Landed                              | Engineering design of record, 19 sections.                                                                   |
| M8.3     | `3efde92 docs: add M8 architecture diagrams`                 | [`ARCHITECTURE_DIAGRAMS.md`](ARCHITECTURE_DIAGRAMS.md)                                     | Landed                              | 7 Mermaid diagrams (canonical source).                                                                       |
| M8.3a    | `d607c55 docs: fix M8 diagram doc map numbering`             | [`ARCHITECTURE_DIAGRAMS.md`](ARCHITECTURE_DIAGRAMS.md) (numbering fix)                     | Landed                              | M8.4 / M8.5 numbering corrected in Diagram 7.                                                                |
| M8.4     | `8e8968a docs: add M8 demo script`                           | [`DEMO_SCRIPT.md`](DEMO_SCRIPT.md)                                                         | Landed                              | 5–10 minute presenter narration.                                                                             |
| M8.5     | `c621c5b docs: add M8 local runbook`                         | [`LOCAL_RUNBOOK.md`](LOCAL_RUNBOOK.md)                                                     | Landed                              | Primary local-demo runbook (supersedes M7.8 as the primary path; M7.8 remains a deeper technical fallback). |
| M8.6     | `ac5597a docs: add M8 screenshot checklist`                  | [`SCREENSHOT_CHECKLIST.md`](SCREENSHOT_CHECKLIST.md)                                       | Landed (`CHECKLIST_ONLY_PENDING_CAPTURE`) | 13 canonical filenames + capture rows; **no image files claimed as captured**; no `screenshots/` directory.    |
| M8.7     | `aafdb8c docs: add M8 safe claims`                           | [`SAFE_CLAIMS.md`](SAFE_CLAIMS.md)                                                         | Landed                              | Canonical allowed / disallowed claims; safe vocabulary; red-flag review checklist.                           |

All eight required documentation files are present
under `docs/product/` (verified by per-file
`test -f`).

---

## 5. M8.0 readiness gate audit

- M8.0 fixed the export-root vs B5 read-mount
  mismatch identified in
  [`M7_8_DEMO_RUNBOOK.md`](M7_8_DEMO_RUNBOOK.md) §4.4
  by adding a writable bind mount
  `./bundles:/app/bundles` to the
  `operations_api` Compose service.
- The B5 `backend` service continues to mount
  `./bundles:/app/bundles:ro` (read-only).
- This makes the **pure Compose** export → B5 review
  flow possible without any copy-out step
  (documented as the primary path in
  [`LOCAL_RUNBOOK.md`](LOCAL_RUNBOOK.md) §13).
- **No business logic changed.** No model, no schema,
  no migration, no route, no service, no test was
  touched.
- The M7.2b writer's no-overwrite invariant
  (`EvidenceBundleAlreadyExistsError`) plus the
  deterministic `ops_export_<incident_id>_<12-hex>`
  namespace continue to protect existing showcase
  bundles under `./bundles/`. The new writable mount
  cannot mutate them; it can only create new
  product-export directories.
- The cosmetic `metadata.b5_compatibility.decision_gate
  = "M7.5_pending"` sentinel is still emitted in every
  bundle's metadata. M8.0 deliberately did not retire
  the label; the decision was carried into M8.7's
  carry-over list.

---

## 6. M8.1 product entry audit

- [`README_PRODUCT.md`](README_PRODUCT.md) is concise,
  acts as the single product entry point, and frames
  the system as a **supervised supply-chain
  exception-handling local demo**.
- [`PRODUCT_EXPLAINER.md`](PRODUCT_EXPLAINER.md)
  carries the multi-audience explanation (operator,
  reviewer, engineer, business stakeholder, classmate,
  technical interviewer).
- Both files explicitly state:
  - **No** cloud deployment claim.
  - **No** real ERP / WMS / TMS integration claim.
  - **No** real LLM provider claim.
  - **No** OAuth / SSO claim.
  - **No** autonomous-execution claim.
  - **Postgres** is the operations store; the **bundle**
    is the evidence package (truth/evidence separation
    intact).
- Risky-claim grep on these files returned only safe
  negations and boundary labels (see §14.4 below).

---

## 7. M8.2 system design audit

- [`SYSTEM_DESIGN.md`](SYSTEM_DESIGN.md) is the
  engineering design of record. It carries 19
  sections (purpose / non-goals / high-level
  architecture / component responsibilities /
  topology / write path / read path / data lifecycle /
  truth-and-evidence model / persistence /
  recommendation and policy / evidence export and B5
  compatibility / frontend design / boundary tests /
  failure modes / limitations / relationship to M8 /
  appendix).
- The verified `/ops` route inventory **22 entries —
  GET 12, POST 10, no PUT / PATCH / DELETE** is used
  consistently. (§5 of `SYSTEM_DESIGN.md` already
  notes inline that the older
  [`M0_M7_PRODUCTIZATION_CLOSEOUT_AUDIT.md`](M0_M7_PRODUCTIZATION_CLOSEOUT_AUDIT.md)
  summary line says `GET 13, POST 9` — recorded as
  doc drift, not a route regression.)
- It preserves: B5 read-only, `backend_ops/` only
  write path, append-only `audit_logs`, deterministic
  exporter, no L1 import in the Path P runtime.
- The doc is long; the length is acceptable because
  it carries boundary-critical tables (truth/evidence
  separation, persistence model, response-shape map)
  that other M8 docs reference rather than
  duplicating.

---

## 8. M8.3 architecture diagrams audit

- [`ARCHITECTURE_DIAGRAMS.md`](ARCHITECTURE_DIAGRAMS.md)
  contains **7 Mermaid diagrams**:
  1. Local deployment topology.
  2. Write-path topology.
  3. Read-path topology.
  4. Stockout lifecycle sequence.
  5. Truth / decision / evidence record map.
  6. Boundary map: Path P, B5, L1, Path B/C.
  7. M8 documentation map.
- M8.3a (commit `d607c55`) corrected the M8.4 / M8.5
  numbering inside Diagram 7 and the explanation
  beneath it (`DEMO_SCRIPT.md` is M8.4;
  `LOCAL_RUNBOOK.md` is M8.5).
- **No PNG / SVG / image files** were created in
  M8.3. Mermaid sources are canonical and stay
  editable in plain Markdown; image export is
  deferred to a future capture slice.
- Forbidden / non-promotion relationships are drawn
  with dashed arrows and explicit labels
  (`does not rewrite`, `does not promote`, `is not a
  replacement for`, `forbidden:`) so the boundary is
  visually unambiguous.

---

## 9. M8.4 demo script audit

- [`DEMO_SCRIPT.md`](DEMO_SCRIPT.md) is **presenter
  narration**, not a runbook.
- It covers an opening framing, a 10-segment timing
  plan (≈ 7–10 minutes), 11 "Screen N" sections (each
  with `What to say` / `What this proves` / `Boundary
  reminder`), a closing framing, an optional
  30-second version, an optional 2-minute version, a
  10-question Q&A, demo risk notes, and the M8 docs
  cross-reference.
- The audit-event names referenced in §14 are the
  **code-verified literals**
  (`incident.created`,
  `incident.generated_from_stockout_candidate`,
  `recommendation.run`,
  `incident.human_decision.signed`,
  `action.execution.attempted`,
  `outcome.observed.recorded`,
  `incident.status.transitioned`,
  `evidence.exported`).
- The script preserves the safe vocabulary: "the
  system **recommends**", "the **policy gate**
  routes", "the **human signs**", "the **simulator**
  records", "**B5 reviews** read-only".

---

## 10. M8.5 local runbook audit

- [`LOCAL_RUNBOOK.md`](LOCAL_RUNBOOK.md) is the
  **primary** local-demo runbook for M8.
- It supersedes the M7.8 §4.4 copy-out workaround as
  the M8 path. The M7.8 runbook remains as a deeper
  technical fallback for debugging (with the full
  curl appendix), and §13 of the M8 runbook calls
  this out explicitly.
- It contains 18 sections covering: purpose / what
  this proves / what this does **not** prove /
  prerequisites / repo layout / env vars / Compose
  start / migrations / seed / health checks / demo
  users / 14-step end-to-end walkthrough / evidence
  export and B5 review / verification commands /
  12-row troubleshooting table / cleanup / safe
  demo language / docs cross-reference.
- It uses the verified `/ops` inventory (22 / GET 12
  / POST 10) and the live-verified Operations API
  health response shape.
- It uses M8.0 pure-Compose mount alignment as the
  primary path; copy-out is only mentioned as
  historical / fallback in §13.

---

## 11. M8.6 screenshot checklist audit

- [`SCREENSHOT_CHECKLIST.md`](SCREENSHOT_CHECKLIST.md)
  exists.
- **Capture mode: `CHECKLIST_ONLY_PENDING_CAPTURE`.**
  This is honestly stated in §2 of the file and is
  reaffirmed by this audit in §14.5 below.
- **No fake screenshots were created.** No image
  files exist anywhere under `docs/product/` (verified
  by the absence of `docs/product/screenshots/`).
- The file pins **13 canonical planned filenames**
  (`m8_6_01_…` through `m8_6_12_…`, plus optional
  `m8_6_13_architecture_diagram.png`) and a per-row
  table linking each to the corresponding section in
  [`DEMO_SCRIPT.md`](DEMO_SCRIPT.md) §6 – §16 and
  step in [`LOCAL_RUNBOOK.md`](LOCAL_RUNBOOK.md)
  §12.
- It includes caption-level safe-claims rules
  (do / don't table) and a future-operator capture
  procedure for converting the slice to
  `REAL_CAPTURED`.

---

## 12. M8.7 safe claims audit

- [`SAFE_CLAIMS.md`](SAFE_CLAIMS.md) is the
  **canonical claim boundary** for all outward-facing
  text about the project.
- It carries: a single safe product claim, an "what
  we can safely claim" table, an "what we must not
  claim" table, a preferred-vocabulary do / don't
  table, audience-specific safe language for six
  audiences, demo Q&A and narration guardrails,
  screenshot caption guardrails, technical boundary
  claims, the truth-and-evidence non-collapse rules,
  known limitations and known doc drift carry-over,
  a 13-question red-flag review checklist (every
  expected answer "No"), and ready-to-copy short
  descriptions (1-line / 3-line / 1-paragraph /
  LinkedIn / resume / professor).
- Risky-claim grep produces many hits inside
  `SAFE_CLAIMS.md` by design — the file enumerates
  the unsafe vocabulary in order to pin it as
  forbidden. M8.7's audit recorded that all hits sit
  inside "do not claim", "not", "no", "avoid", "must
  not", "Avoid.", or boundary-definition framings;
  this audit confirms.

---

## 13. Boundary invariant audit

| #  | Invariant                                                                 | Status        | Evidence                                                                                                                                |
|---:|---------------------------------------------------------------------------|---------------|-----------------------------------------------------------------------------------------------------------------------------------------|
| 1  | B5 backend remains GET-only                                               | **PASS**      | `python3 -m pytest backend/tests/test_route_scan_get_only.py -q` → **2 passed** (run in this slice).                                    |
| 2  | `backend/` not modified to add writes                                     | **PASS**      | `git log --oneline` since M0–M7 closeout shows no `backend/` change in M8; only `docker-compose.yml` and docs.                          |
| 3  | `frontend/` remains B5 read-only Evidence Console                         | **PASS**      | No M8 commit touches `frontend/`.                                                                                                        |
| 4  | `backend_ops/` remains the only business write path                       | **PASS**      | No M8 commit touches `backend_ops/`. `/ops` enumeration (§14.2) shows 22 entries / GET 12 / POST 10 / no PUT/PATCH/DELETE.              |
| 5  | `frontend_ops/` remains the Operator Console                              | **PASS**      | No M8 commit touches `frontend_ops/`.                                                                                                    |
| 6  | `/ops` has GET + POST only — no `PUT` / `PATCH` / `DELETE`                | **PASS**      | Live route enumeration in §14.2.                                                                                                         |
| 7  | Path P runtime does not read or import the L1 research core               | **PASS**      | No source-code change in M8; the `backend_ops/tests/test_runtime_boundary.py` AST-scan invariant from M0–M7 is unchanged.               |
| 8  | Path B / Path C research runtime under `src/` remains reference-only      | **PASS**      | Same as #7; `backend_ops/` does not import `src/`.                                                                                       |
| 9  | No real LLM provider, vendor SDK, or API key required at runtime          | **PASS**      | M8 changed no code; the M0–M7 rules-first kernel posture is unchanged.                                                                  |
| 10 | No real ERP / WMS / TMS integration                                       | **PASS**      | Seeded supply network is the only data source; no connector code added in M8.                                                            |
| 11 | No OAuth / SSO                                                            | **PASS**      | `X-Demo-User-Email` demo identity model is unchanged.                                                                                    |
| 12 | No production / cloud-deployment claim in any M8 doc                      | **PASS**      | Risky-claim grep across `docs/product/*.md` (§14.4) returned only safe negations / boundary labels.                                     |
| 13 | Postgres and bundle remain distinct (neither replaces the other)          | **PASS**      | Pinned across [`SYSTEM_DESIGN.md`](SYSTEM_DESIGN.md) §10–§11, [`ARCHITECTURE_DIAGRAMS.md`](ARCHITECTURE_DIAGRAMS.md) Diagram 5, and [`SAFE_CLAIMS.md`](SAFE_CLAIMS.md) §3 / §10. |
| 14 | `ObservedOutcome` and `OracleTruth` remain distinct (no auto-promotion)   | **PASS**      | Pinned across [`SYSTEM_DESIGN.md`](SYSTEM_DESIGN.md) §10, [`ARCHITECTURE_DIAGRAMS.md`](ARCHITECTURE_DIAGRAMS.md) Diagram 5, and [`SAFE_CLAIMS.md`](SAFE_CLAIMS.md) §10. |
| 15 | DB role / grant hardening                                                 | **DEFERRED**  | Per [`M7_9_DB_ROLE_GRANT_HARDENING_DECISION.md`](M7_9_DB_ROLE_GRANT_HARDENING_DECISION.md). Not blocking the demo.                       |
| 16 | Production observability / security / compliance posture                  | **NOT APPLICABLE** | v0.1 is a local portfolio demo; not in scope for M8.                                                                                |

All in-scope invariants are **PASS**. Two rows (#15 /
#16) are explicitly deferred / not-applicable per the
v0.1 contract.

---

## 14. Verification commands and results

All commands were run in this slice. Outputs are
recorded verbatim, not estimated.

### 14.1 B5 GET-only route scan

```
$ python3 -m pytest backend/tests/test_route_scan_get_only.py -q
..                                                                       [100%]
2 passed in 0.15s
```

### 14.2 `/ops` route enumeration

`/ops` route surface enumerated by importing
`backend_ops.app.main:app` and walking `app.routes`:

```
OPS_TOTAL=22 GET=12 POST=10
```

No `PUT` / `PATCH` / `DELETE` is present (asserted at
enumeration time). The full route list is unchanged
from §5 of [`ARCHITECTURE_DIAGRAMS.md`](ARCHITECTURE_DIAGRAMS.md)
and §5 of [`SYSTEM_DESIGN.md`](SYSTEM_DESIGN.md).

### 14.3 Alembic head

```
$ alembic -c backend_ops/alembic.ini heads
0013_evidence_exports (head)
```

### 14.4 Risky-claim grep on `docs/product/*.md`

`grep -RInE "production-ready|cloud deployment|OAuth|SSO|ERP|WMS|TMS|OpenAI|Anthropic|API key|autonomous agent|chatbot-first|OracleTruth" docs/product/*.md`
→ many hits (expected). Manual review:

- **`SAFE_CLAIMS.md`** — hits are inside the `What we
  must not claim` table (left column = unsafe label),
  preferred-vocabulary do / don't table (right column
  = unsafe term), audience-specific "Avoid." lines,
  screenshot caption do / don't table, red-flag
  review checklist, and the explicit "no real ERP /
  WMS / TMS, no real LLM, no cloud deployment"
  framings in the safe short descriptions. **All safe
  by design.**
- **`SCREENSHOT_CHECKLIST.md`** — hits are inside §1
  boundary statement, §4 row-level boundary
  reminders, §6 "no secrets", §7 caption do / don't
  table, and §8 "never as production proof". **All
  safe.**
- **`LOCAL_RUNBOOK.md`** — hits are inside §1 / §3
  explicit non-claims, §11 demo-identity disclaimer,
  §12 step-level boundary reminders, and §17 do /
  don't language. **All safe.**
- **`DEMO_SCRIPT.md`** — hits are inside §5 / §17 /
  §19 / §20 / §21 negations, §11 boundary reminder,
  and the optional 2-minute version. **All safe.**
- **`ARCHITECTURE_DIAGRAMS.md`** — hits are inside §1
  boundary statement, the `OracleTruth` L1 box label
  (Diagram 5), the `forbidden: ObservedOutcome →
  OracleTruth` arrow label (Diagram 6), and §9
  label-discipline notes. **All safe.**
- **`SYSTEM_DESIGN.md`**, **`PRODUCT_EXPLAINER.md`**,
  **`README_PRODUCT.md`** — hits are exclusively
  "no cloud deployment" / "not production
  deployment" / "not OracleTruth" boundary
  statements.
- **Older M0 – M7 docs** — hits also fall within
  documented non-claims, boundary tables, and code
  references (e.g.
  [`M2_CLOSEOUT_AUDIT.md`](M2_CLOSEOUT_AUDIT.md) /
  [`M5_CLOSEOUT_AUDIT.md`](M5_CLOSEOUT_AUDIT.md) /
  [`M6_PRODUCT_BACKBONE_INTEGRATION_AUDIT.md`](M6_PRODUCT_BACKBONE_INTEGRATION_AUDIT.md)
  list `incident.human_decision.signed` and similar
  audit literals in tables).

**No unsafe positive claim** (`production-ready`,
`real LLM provider`, `cloud deployment`,
`autonomous agent`, `chatbot-first`, real-API-key
positive, or `ObservedOutcome becomes OracleTruth`)
appears anywhere in `docs/product/*.md`.

### 14.5 Per-deliverable presence check

```
$ for f in README_PRODUCT.md PRODUCT_EXPLAINER.md \
           SYSTEM_DESIGN.md ARCHITECTURE_DIAGRAMS.md \
           DEMO_SCRIPT.md LOCAL_RUNBOOK.md \
           SCREENSHOT_CHECKLIST.md SAFE_CLAIMS.md; do
    test -f "docs/product/$f" && echo "OK: $f" || echo "MISSING: $f"
  done
OK: README_PRODUCT.md
OK: PRODUCT_EXPLAINER.md
OK: SYSTEM_DESIGN.md
OK: ARCHITECTURE_DIAGRAMS.md
OK: DEMO_SCRIPT.md
OK: LOCAL_RUNBOOK.md
OK: SCREENSHOT_CHECKLIST.md
OK: SAFE_CLAIMS.md
```

```
$ test -d docs/product/screenshots && \
    echo "SCREENSHOTS_DIR_EXISTS_UNEXPECTED" || \
    echo "NO_SCREENSHOTS_DIR_OK"
NO_SCREENSHOTS_DIR_OK
```

### 14.6 Consistency grep for known doc drift

`grep -RInE "GET 13|POST 9|human_decision\.signed"
docs/product/*.md` produced these notable findings —
**recorded as carry-over in §16, not patched in this
slice**:

- `GET 13, POST 9` — only one occurrence:
  [`M0_M7_PRODUCTIZATION_CLOSEOUT_AUDIT.md`](M0_M7_PRODUCTIZATION_CLOSEOUT_AUDIT.md)
  line 142.
  ([`SYSTEM_DESIGN.md`](SYSTEM_DESIGN.md) §5 already
  notes this drift inline.)
- Short-form `human_decision.signed` (without the
  `incident.` prefix) — appears only in:
  [`M7_8_DEMO_RUNBOOK.md`](M7_8_DEMO_RUNBOOK.md)
  lines 348 / 683 and
  [`M1_5_M1_6_FIELD_MAPPING.md`](M1_5_M1_6_FIELD_MAPPING.md)
  line 132.
- The **code-verified literal**
  `incident.human_decision.signed` is what the M2
  service actually emits; M8.4 / M8.5 / M8.7 / this
  audit and most older M2 / M3 / M5 / M6 docs use
  the long form.

---

## 15. Route surface note

The verified `/ops` route inventory is **22 entries —
GET 12, POST 10, no `PUT` / `PATCH` / `DELETE`**.

The summary line `GET 13, POST 9` in §10.10 of the
older
[`M0_M7_PRODUCTIZATION_CLOSEOUT_AUDIT.md`](M0_M7_PRODUCTIZATION_CLOSEOUT_AUDIT.md)
is a known **doc typo**, not a route regression. The
underlying route surface has not changed since M0–M7
closeout. Every M8 doc uses the verified value, and
[`SYSTEM_DESIGN.md`](SYSTEM_DESIGN.md) §5 already
records the discrepancy inline. This audit uses the
verified value throughout.

---

## 16. Known carry-over and deferred items

None of these block the M8 acceptance verdict in §1.

| #  | Item                                                                                                                                | Status                              | Impact                                       | Recommended follow-up                                                                                  | Blocker? |
|---:|--------------------------------------------------------------------------------------------------------------------------------------|--------------------------------------|----------------------------------------------|-------------------------------------------------------------------------------------------------------|---------:|
| 1  | M8.6 screenshot capture pending real local UI capture                                                                                | `CHECKLIST_ONLY_PENDING_CAPTURE`     | No image files yet                           | A future operator with browser access flips the slice to `REAL_CAPTURED` per [`SCREENSHOT_CHECKLIST.md`](SCREENSHOT_CHECKLIST.md) §5. | No       |
| 2  | `GET 13, POST 9` typo in [`M0_M7_PRODUCTIZATION_CLOSEOUT_AUDIT.md`](M0_M7_PRODUCTIZATION_CLOSEOUT_AUDIT.md) §10.10                    | **Corrected by M8.8a**               | Cosmetic                                     | Closed — M8.8a updated the closeout audit's summary line to `GET 12, POST 10`.                          | No       |
| 3  | Older docs use short-form `human_decision.signed` instead of code-verified `incident.human_decision.signed`                          | **Corrected by M8.8a** (in [`M7_8_DEMO_RUNBOOK.md`](M7_8_DEMO_RUNBOOK.md):348 / 683, [`M1_5_M1_6_FIELD_MAPPING.md`](M1_5_M1_6_FIELD_MAPPING.md):132, and [`SYSTEM_DESIGN.md`](SYSTEM_DESIGN.md):278) | Cosmetic                                     | Closed — M8.8a replaced each standalone literal with the code-verified `incident.human_decision.signed`. | No       |
| 4  | `metadata.b5_compatibility.decision_gate = "M7.5_pending"` sentinel still emitted in every bundle                                    | Open (cosmetic / metadata polish)    | Cosmetic; the M7.5 gate has decided          | Optional: retire the `_pending` label in a small bundle-metadata polish slice.                          | No       |
| 5  | DB role / grant hardening on `audit_logs` / `evidence_exports`                                                                       | Deferred (per [`M7_9_DB_ROLE_GRANT_HARDENING_DECISION.md`](M7_9_DB_ROLE_GRANT_HARDENING_DECISION.md)) | None for v0.1 demo                | Future production-deployment hardening slice with explicit role split and live-DB tests.                | No       |
| 6  | Carrier-delay scenario second-priority; not the v0.1 primary demo path                                                              | Documented future work               | None for v0.1 demo                           | Future M9 / scenario-extension slice.                                                                   | No       |
| 7  | Real production hardening (TLS / multi-tenant / OAuth-SSO / observability / compliance)                                              | Out of scope for v0.1                | Out of scope                                 | Future production deployment track, not part of M8.                                                     | No       |

---

## 17. Final M8 package map

| Document                                                                                                  | Role                                                                          | Audience                               | Status                                      |
|-----------------------------------------------------------------------------------------------------------|-------------------------------------------------------------------------------|----------------------------------------|---------------------------------------------|
| [`README_PRODUCT.md`](README_PRODUCT.md)                                                                  | Single product entry point.                                                   | All readers.                            | Landed (M8.1).                              |
| [`PRODUCT_EXPLAINER.md`](PRODUCT_EXPLAINER.md)                                                            | Multi-audience explanation.                                                   | Operator / reviewer / engineer / business / classmate / interviewer. | Landed (M8.1).                |
| [`SYSTEM_DESIGN.md`](SYSTEM_DESIGN.md)                                                                    | Engineering design of record.                                                 | Engineering reviewer.                   | Landed (M8.2).                              |
| [`ARCHITECTURE_DIAGRAMS.md`](ARCHITECTURE_DIAGRAMS.md)                                                    | Visual architecture companion (7 Mermaid diagrams).                            | Anyone who prefers a picture first.     | Landed (M8.3 / M8.3a).                      |
| [`DEMO_SCRIPT.md`](DEMO_SCRIPT.md)                                                                        | Presenter narration for the 5–10 minute walkthrough.                           | Presenter; demo audience.                | Landed (M8.4).                              |
| [`LOCAL_RUNBOOK.md`](LOCAL_RUNBOOK.md)                                                                    | Primary local-demo runbook.                                                    | Reviewer / evaluator running the stack. | Landed (M8.5).                              |
| [`SCREENSHOT_CHECKLIST.md`](SCREENSHOT_CHECKLIST.md)                                                      | Screenshot manifest + capture plan.                                            | Future capture operator.                | Landed (M8.6, `CHECKLIST_ONLY_PENDING_CAPTURE`). |
| [`SAFE_CLAIMS.md`](SAFE_CLAIMS.md)                                                                        | Canonical allowed / disallowed claims.                                         | Anyone writing outward-facing text.     | Landed (M8.7).                              |
| [`M8_PRODUCT_DEMO_PACKAGE_CLOSEOUT_AUDIT.md`](M8_PRODUCT_DEMO_PACKAGE_CLOSEOUT_AUDIT.md) (this file)        | Final M8 closeout audit.                                                       | Acceptance reviewer.                    | Landed (this slice).                         |

---

## 18. Final acceptance statement

The M8 product demo package is **accepted for local
portfolio / demo use**.

A reviewer with the M8 docs in hand can:

- understand what the system is and is not, in
  multiple registers (README, explainer, system
  design);
- visualise the architecture and the boundary
  (architecture diagrams);
- run the local stack end-to-end and reproduce the
  supervised stockout lifecycle (local runbook +
  M7.8 fallback);
- narrate the demo to a 5–10 minute audience without
  overstating (demo script);
- capture a complete real-screenshot package later
  using a fixed manifest (screenshot checklist);
- describe the project safely on a portfolio,
  resume, or in an interview without crossing the
  v0.1 boundary (safe claims);
- read this audit and verify all of the above
  against pinned commit hashes and live invariants.

The package does **not** constitute a production
deployment, **not** a cloud deployment, **not** a
real ERP / WMS / TMS integration, **not** a real LLM
provider integration, **not** an OAuth / SSO
deployment, **not** an autonomous agent, **not** a
production-grade observability or compliance posture.
None of those are claimed by the package, and the
boundary tests pinned by `backend/tests/test_route_scan_get_only.py`
plus the project's runtime-boundary AST scans
continue to enforce the same invariants the M0 – M7
audit accepted.

The known carry-over items in §16 are non-blocking
and documented. The two cosmetic doc-drift items
(closeout-audit `/ops` split typo, short-form
`human_decision.signed`) are recorded and would fit a
small standalone correction patch
(`M8.8a — doc-drift correction`) at any time without
touching code. M8.6 real screenshot capture, when
browser access is available to a future operator, is
a self-contained run that flips the existing manifest
from `CHECKLIST_ONLY_PENDING_CAPTURE` to
`REAL_CAPTURED`.

The recommended next step is therefore at the
operator's discretion:

- **`M8.8a — doc-drift correction patch`** — tiny
  doc-only fix for the two cosmetic drifts in §16.
- **`M8.6 real-screenshot run`** — convert the
  manifest to `REAL_CAPTURED` against a real local
  stack.
- **No further M8 work** — accept the package as-is
  and proceed to whatever future track the project
  takes (M9 scenario extension, future production
  hardening, etc.).

Either way, **M8 is closed.**
