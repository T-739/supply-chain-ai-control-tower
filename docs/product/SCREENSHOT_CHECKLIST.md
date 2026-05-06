# Supply Chain AI Control Tower — Screenshot Checklist

## 1. Purpose

This is the **M8.6 screenshot checklist / manifest** for
the Supply Chain AI Control Tower v0.1 local demo. It
exists so a future operator with the running local stack
can capture a real, complete, portfolio-grade screenshot
set in one pass and link it back into
[`DEMO_SCRIPT.md`](DEMO_SCRIPT.md) and
[`LOCAL_RUNBOOK.md`](LOCAL_RUNBOOK.md) without having to
invent a capture plan.

Two firm rules govern every screenshot in this package:

- **Real captures only.** Every image must come from a
  real, freshly-driven local demo run. No synthesised
  state, no edited UI text, no composites, no
  screenshots from any prior or unrelated run.
- **Boundary-safe captions.** Captions must respect the
  M8 boundary (no production claims, no cloud / OAuth /
  SSO / real ERP-WMS-TMS / real LLM / autonomous-agent
  language; `ObservedOutcome` is operational evidence,
  not `OracleTruth`).

This file is **not** a production deployment claim and
**not** a screenshot of a hosted system. The whole
artifact stays local v0.1.

---

## 2. Capture mode

**Capture mode for this slice:**
**`CHECKLIST_ONLY_PENDING_CAPTURE`**.

- **Capture date (real):** *not applicable — no captures
  taken in this slice.*
- **Local URLs used (real):** *not applicable.*
- **Browser / tool used (real):** *not applicable.*
- **Reason screenshots are pending:** the slice was
  authored in an environment without a browser-control
  surface for `http://localhost:3100` or
  `http://localhost:3000`. The local Compose stack can
  be started and the Operations API can be hit through
  the network (`curl http://localhost:8002/ops/health`
  returns the expected JSON), but driving the
  multi-step Operator Console workflow (pick candidate →
  generate incident → run recommendation → sign human
  decision → execute action → record outcome →
  resolve → export → review in B5) requires a
  full browser interaction the slice author cannot
  perform here. The slice deliberately does **not**
  fabricate, mock, or composite screenshots; per the
  M8.6 rules, no image files are created in this slice
  and the `docs/product/screenshots/` directory is
  intentionally not added.

When a future operator captures the real set, this
file's §4 table is the single source of truth for which
images to capture, in what order, with what filenames,
and with what captions. The operator should follow
[`LOCAL_RUNBOOK.md`](LOCAL_RUNBOOK.md) end-to-end and
flip every row's `Status` from `Pending real capture`
to `Captured` as files land.

---

## 3. Screenshot naming convention

All filenames live under `docs/product/screenshots/`
once the directory is created during a real capture run.
Use exactly these names:

- `m8_6_01_operator_console_queue.png`
- `m8_6_02_stockout_candidate_panel.png`
- `m8_6_03_generated_incident_detail.png`
- `m8_6_04_recommendation_policy_gate.png`
- `m8_6_05_human_decision_panel.png`
- `m8_6_06_action_execution_panel.png`
- `m8_6_07_record_outcome_panel.png`
- `m8_6_08_resolve_incident_panel.png`
- `m8_6_09_audit_timeline.png`
- `m8_6_10_export_bundle_panel.png`
- `m8_6_11_b5_bundle_catalog.png`
- `m8_6_12_b5_bundle_detail.png`
- *(optional)*
  `m8_6_13_architecture_diagram.png` — only if exported
  from the Mermaid source in
  [`ARCHITECTURE_DIAGRAMS.md`](ARCHITECTURE_DIAGRAMS.md),
  not redrawn by hand.

The numbering is stable; do not renumber to make a
partial run "look complete". Pending rows stay pending.

---

## 4. Canonical screenshot list

Every row's `Status` is currently
`Pending real capture`. After a real run, change each
status to `Captured` and link the actual file path.

| #  | Planned filename                          | Status                  | Source screen / URL                                    | User role                                | What to capture                                                              | What this proves                                              | Boundary reminder                                                 | Linked DEMO_SCRIPT § | Linked LOCAL_RUNBOOK §12 step |
|---:|-------------------------------------------|-------------------------|--------------------------------------------------------|------------------------------------------|------------------------------------------------------------------------------|---------------------------------------------------------------|-------------------------------------------------------------------|----------------------|--------------------------------|
| 1  | `m8_6_01_operator_console_queue.png`      | Pending real capture    | Operator Console — `http://localhost:3100`             | `ops_manager@example.com`                | Demo-user switcher in the header + the incident queue.                       | Incident-driven Operator Console, not a chatbot.              | This is `frontend_ops/`, not B5; writes go through `/ops/*`.       | §6                   | step 1 – 2                     |
| 2  | `m8_6_02_stockout_candidate_panel.png`    | Pending real capture    | Operator Console — Stockout candidates view            | `ops_manager@example.com`                | The seeded candidate list with at least one below-reorder-point row visible. | Configurable-twin stockout backbone produces operator input.  | Seeded data, **not** real ERP / WMS / TMS.                         | §7                   | step 3 – 4                     |
| 3  | `m8_6_03_generated_incident_detail.png`   | Pending real capture    | Operator Console — incident detail (just-generated)    | `ops_manager@example.com`                | Incident header (status, severity, type, network) + event history.           | Incident is the unit of operator work.                        | The incident row is operational evidence, **not** `OracleTruth`.   | §8                   | step 5                         |
| 4  | `m8_6_04_recommendation_policy_gate.png`  | Pending real capture    | Operator Console — incident detail after run-recommendation | `ops_manager@example.com`             | The recommendation card (`GovernanceTruth`) + the policy decision route.     | Rules-first governed recommendation.                          | **No** live LLM provider, API key, or vendor SDK at runtime.        | §9                   | step 6                         |
| 5  | `m8_6_05_human_decision_panel.png`        | Pending real capture (or `Pending branch capture` if route was `AUTO_EXECUTE`) | Operator Console — Human decision panel | `approver@example.com`                  | Approve / override / reject / request-more-info form, or a signed decision.  | Human decision is a separate signed record.                   | An override **does not rewrite** `GovernanceTruth`.                | §10                  | step 7                         |
| 6  | `m8_6_06_action_execution_panel.png`      | Pending real capture    | Operator Console — Action execution panel              | `ops_manager@example.com`                | The action attempt result (status `EXECUTED` or `FAILED`).                   | Simulated action attempt is a durable operational record.     | **Simulated** action — not real ERP / WMS / TMS execution.         | §11                  | step 8                         |
| 7  | `m8_6_07_record_outcome_panel.png`        | Pending real capture    | Operator Console — Record outcome panel                | `ops_manager@example.com`                | Outcome form (cost / SLA / delay / status) or success card.                  | Operational outcome recording closes the loop.                | `ObservedOutcome` is operational evidence, **not** `OracleTruth`.  | §12                  | step 9                         |
| 8  | `m8_6_08_resolve_incident_panel.png`      | Pending real capture    | Operator Console — Resolve incident panel              | `ops_manager@example.com`                | Resolved / closed status indicator or resolve panel success card.            | Lifecycle guard completes; export becomes meaningful.         | Status transitions are audited (M5.6 lifecycle guard).             | §13                  | step 10                        |
| 9  | `m8_6_09_audit_timeline.png`              | Pending real capture    | Operator Console — incident detail audit timeline      | `ops_manager@example.com`                | The append-only timeline showing the full sequence post-export.              | End-to-end traceability.                                     | The audit log is **not** the bundle and **not** `OracleTruth`.     | §14                  | step 11                        |
| 10 | `m8_6_10_export_bundle_panel.png`         | Pending real capture    | Operator Console — Evidence export panel               | `ops_manager@example.com`                | Export success card with `evidence_export.id`, `bundle_id`, audit row id.    | Evidence export writes pointer row + audit row + bundle.      | The bundle is the evidence package; Postgres remains the operations store. | §15                  | step 12                        |
| 11 | `m8_6_11_b5_bundle_catalog.png`           | Pending real capture (or `Pending real capture — bundle missing` if catalog does not show it) | B5 Evidence Console — `http://localhost:3000` | (no demo identity)                  | Catalog row for the new `ops_export_<incident_id>_<12-hex>` bundle.          | B5 sees the exported bundle via the M8.0 read-only mount.     | B5 is **read-only**.                                               | §16                  | step 13                        |
| 12 | `m8_6_12_b5_bundle_detail.png`            | Pending real capture    | B5 Evidence Console — bundle detail                    | (no demo identity)                       | Bundle metadata (incl. `bundle_kind = single_incident`) + rendered reports if visible. | Read-only evidence review without touching `backend_ops`. | B5 does **not** call `backend_ops` and does **not** query Postgres. | §16                  | step 14                        |
| 13 | `m8_6_13_architecture_diagram.png`        | Pending real capture (optional) | [`ARCHITECTURE_DIAGRAMS.md`](ARCHITECTURE_DIAGRAMS.md) — Diagram 1 or 6 | (n/a — exported from Mermaid)       | A Mermaid render of Diagram 1 (deployment topology) or Diagram 6 (boundary). | Visual architecture context for the portfolio.                | **Not** a runtime screenshot; must be exported from Mermaid source. | n/a                  | n/a                            |

If a row cannot be captured during the real run (e.g.
the policy route was `AUTO_EXECUTE` so the human-decision
panel never appeared, or B5 did not show the bundle),
keep the row as `Pending real capture` (or
`Pending branch capture`) and report it honestly in the
final §9 list — do **not** fabricate a substitute image.

---

## 5. Capture procedure for real screenshots

Since this slice is `CHECKLIST_ONLY_PENDING_CAPTURE`,
the procedure here is the **future-operator** procedure
for the real capture run.

Steps:

1. **Start the stack** by following
   [`LOCAL_RUNBOOK.md`](LOCAL_RUNBOOK.md) §7. Keep that
   terminal running.
2. **Apply migrations** from §8 of the local runbook
   (`alembic upgrade head`; verify head =
   `0013_evidence_exports`).
3. **Run the seed CLI** from §9
   (`python3 -m backend_ops.scripts.seed_demo`).
4. **Drive the supervised stockout walkthrough** from
   §12 of the local runbook (steps 1–14 there). Use
   [`DEMO_SCRIPT.md`](DEMO_SCRIPT.md) screen sections
   §6 – §16 as the narration anchor for each
   screenshot — one screen, one image, one §.
5. **Capture screens in the canonical order from §4**
   above using the host's screen-capture tool of choice
   (e.g. `screencapture` on macOS, the OS snipping tool
   on Windows / Linux). Save each file straight into
   `docs/product/screenshots/` with the planned filename.
6. **Update §4** of this file: change every captured
   row's `Status` from `Pending real capture` to
   `Captured`, and (optionally) add the relative file
   path next to the filename.
7. **Update §9** with the captured list and any rows
   that remained pending — and the reason.

If `docs/product/screenshots/` does not exist when the
real run starts, create it as part of the run and
include only real captures in the same commit.

---

## 6. Quality rules for screenshots

Apply these to every captured image:

- **Use real local demo state only.** The screenshot
  must come from a freshly-driven local Compose run
  against the seeded supply network — not a saved
  state, a mocked panel, or another project.
- **Do not crop out boundary context if it is
  visible** (e.g. the Operator Console header chip with
  the demo-user email, the panel's title, the incident
  id). Boundary text matters.
- **No secrets.** Do not capture API keys, tokens,
  cloud credentials, ssh hosts, or anything that does
  not belong to the local demo. (The demo itself does
  not need any real secrets.)
- **No unrelated browser tabs.** Close them before
  capturing, or crop the browser chrome out cleanly.
- **No post-capture text edits.** UI text must be
  exactly what the running app rendered.
- **No terminal-substitute screenshots.** Terminal
  output is fine to capture as setup evidence in §5,
  but it does not count as a UI screenshot for the
  rows in §4.
- **Keep B5 screenshots separate from Operator Console
  screenshots.** Do not splice them into a composite
  image. The boundary between the two surfaces is the
  point of the demo.
- **Prefer 1440 px or wider** for legibility in a
  portfolio context.
- **Use PNG.** Do not commit JPEGs, animated GIFs, or
  proprietary formats.
- **Stable dpi.** Do not mix high-DPI and low-DPI
  captures across rows; pick one and keep it.

---

## 7. Safe-claims rules for captions

When the screenshots land and get embedded in a README
or portfolio narrative, every caption must respect the
M8 boundary. Use the language on the left, **not** the
language on the right:

| Use this (safe)                                                           | Avoid this (unsafe)                                |
|---------------------------------------------------------------------------|----------------------------------------------------|
| "the system **recommends**"                                               | "the AI **decides**"                               |
| "**simulated** action"                                                    | "**real** execution"                               |
| "**seeded** supply network"                                               | "ERP / WMS / TMS integration"                      |
| "**B5 read-only review**"                                                 | "B5 workflow"                                      |
| "`ObservedOutcome` is **operational evidence**"                           | "`ObservedOutcome` is **OracleTruth**"             |
| "**local v0.1 demo**"                                                     | "production deployment"                            |
| "**human signs**"                                                         | "the agent approves"                               |
| "the **policy gate** routes"                                              | "the model auto-approves"                          |
| "the **simulator** records"                                               | "the warehouse executes"                           |

If a caption would otherwise cross the boundary, drop
the screenshot rather than soften the language.

---

## 8. Screenshots and M8 docs map

Where the screenshots will be referenced once captured:

- [`DEMO_SCRIPT.md`](DEMO_SCRIPT.md) — each Screen
  section in §6 – §16 will embed exactly one screenshot
  next to the existing prose.
- [`LOCAL_RUNBOOK.md`](LOCAL_RUNBOOK.md) — each
  numbered step in §12 will optionally embed a
  screenshot inline so the reviewer sees what success
  looks like at every step.
- A future portfolio README / final closeout note may
  pick a small subset (likely #1, #4, #10, #12) for the
  hero shots.
- [`SAFE_CLAIMS.md`](SAFE_CLAIMS.md) (planned, M8.7)
  may reference any of these screenshots as **visual
  evidence of what the local demo shows**, but never as
  "production proof", "real ERP / WMS / TMS", "real
  LLM", or any other crossed-boundary claim.

---

## 9. Pending capture checklist

Because this slice is `CHECKLIST_ONLY_PENDING_CAPTURE`,
this section is currently the **operator preparation
checklist** for the real run. Tick each item as the
operator goes:

- [ ] Local Compose stack running (`docker compose up
      --build`).
- [ ] Migrations applied; `alembic heads` reports
      `0013_evidence_exports`.
- [ ] Seed complete; the three demo users + the seeded
      supply network are visible.
- [ ] Stockout candidate visible in the Operator
      Console.
- [ ] Stockout incident generated; status = `OPEN`.
- [ ] Recommendation run; recommendation card +
      policy route visible.
- [ ] Human-decision branch captured **if** the run's
      policy route was `HUMAN_REQUIRED`. Otherwise mark
      row 5 `Pending branch capture`.
- [ ] Action executed; `action_attempts` row visible.
- [ ] Outcome recorded; `observed_outcomes` row
      visible.
- [ ] Incident resolved (`RESOLVED`).
- [ ] Evidence bundle exported; `bundle_id` visible.
- [ ] B5 catalog at `http://localhost:3000` shows the
      new `ops_export_…` bundle.
- [ ] B5 bundle detail loads cleanly without
      `MalformedBundleError`.

When the slice flips to `REAL_CAPTURED`, replace this
preparation checklist with two sub-sections:

- **Captured file list** — relative paths under
  `docs/product/screenshots/` plus a one-line caption
  each.
- **Intentionally omitted screenshots** — every row
  that stayed `Pending real capture` (or
  `Pending branch capture`) and the reason it was
  omitted.

---

## 10. Relationship to other M8 docs

- [`README_PRODUCT.md`](README_PRODUCT.md) — product
  entry point.
- [`PRODUCT_EXPLAINER.md`](PRODUCT_EXPLAINER.md) —
  multi-audience explanation.
- [`SYSTEM_DESIGN.md`](SYSTEM_DESIGN.md) — engineering
  design of record.
- [`ARCHITECTURE_DIAGRAMS.md`](ARCHITECTURE_DIAGRAMS.md)
  — visual architecture companion (canonical Mermaid
  source for the optional row 13 diagram export).
- [`DEMO_SCRIPT.md`](DEMO_SCRIPT.md) — presenter
  narration; §6 – §16 are the canonical caption
  anchors.
- [`LOCAL_RUNBOOK.md`](LOCAL_RUNBOOK.md) — exact local
  run instructions; §12 steps 1 – 14 are the canonical
  capture anchors.
- **`SCREENSHOT_CHECKLIST.md` (this file)** — the
  capture manifest for M8.6.
- `SAFE_CLAIMS.md` — planned for M8.7; the canonical
  claims-boundary doc that future caption rules cross-
  reference.
