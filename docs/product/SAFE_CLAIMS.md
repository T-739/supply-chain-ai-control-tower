# Supply Chain AI Control Tower — Safe Claims

## 1. Purpose

This is the **M8.7 canonical safe-claims sheet** for the
Supply Chain AI Control Tower v0.1 local demo. It
governs how the project may be described in any
outward-facing surface — README, demo narration,
screenshots and captions, portfolio summaries,
interviews, and the final M8 closeout — so the
language stays inside the same boundary the engineering
work has stayed inside since M0.

It unifies the do / don't language already used across
[`README_PRODUCT.md`](README_PRODUCT.md),
[`PRODUCT_EXPLAINER.md`](PRODUCT_EXPLAINER.md),
[`SYSTEM_DESIGN.md`](SYSTEM_DESIGN.md),
[`ARCHITECTURE_DIAGRAMS.md`](ARCHITECTURE_DIAGRAMS.md),
[`DEMO_SCRIPT.md`](DEMO_SCRIPT.md),
[`LOCAL_RUNBOOK.md`](LOCAL_RUNBOOK.md), and
[`SCREENSHOT_CHECKLIST.md`](SCREENSHOT_CHECKLIST.md)
into one canonical reference.

It is **not** a production certification, **not** a legal
compliance document, and **not** a security assessment.
It is the project's own statement of what it claims and,
just as importantly, what it deliberately does not.

---

## 2. One-sentence safe product claim

> *Supply Chain AI Control Tower is a **local v0.1
> portfolio demo** of a supervised supply-chain
> exception-handling system that walks an operator-driven
> stockout lifecycle through a **rules-first**
> recommendation kernel, an explicit **human decision
> boundary**, a **simulated** action and outcome path,
> an **append-only audit trail**, a **deterministic**
> evidence export, and a **read-only B5** Evidence
> Console review.*

Use this sentence verbatim in tight contexts (resume
bullets, course submissions, LinkedIn). When it gets
reworded, every adjective in **bold** must survive the
rewrite, and no word from §4 may appear except as a
"not / no / don't / never" framing.

---

## 3. What we can safely claim

| Claim area                                    | Safe claim                                                                                                                      | Why it is safe / evidence source                                                                                                                          |
|------------------------------------------------|---------------------------------------------------------------------------------------------------------------------------------|----------------------------------------------------------------------------------------------------------------------------------------------------------|
| Scope                                          | Local v0.1 portfolio demo, not a production deployment.                                                                          | Pinned across every M8 doc; [`PRODUCTIZATION_BOUNDARY.md`](PRODUCTIZATION_BOUNDARY.md), [`PRODUCT_ACCEPTANCE_MATRIX.md`](PRODUCT_ACCEPTANCE_MATRIX.md).    |
| Domain framing                                 | Supervised supply-chain exception handling.                                                                                      | [`README_PRODUCT.md`](README_PRODUCT.md) §1; [`PRODUCT_EXPLAINER.md`](PRODUCT_EXPLAINER.md) audience sections.                                              |
| Operator UI shape                              | Incident queue + decision workspace; incident-driven, not chat-driven.                                                          | [`SYSTEM_DESIGN.md`](SYSTEM_DESIGN.md) §14; [`DEMO_SCRIPT.md`](DEMO_SCRIPT.md) §6.                                                                          |
| Demo path                                      | Stockout-first; carrier-delay is the documented next scenario.                                                                  | [`PRODUCT_EXPLAINER.md`](PRODUCT_EXPLAINER.md), [`SYSTEM_DESIGN.md`](SYSTEM_DESIGN.md) §1.                                                                  |
| Recommendation kernel                          | Rules-first, deterministic; **no live LLM call** at runtime.                                                                    | [`SYSTEM_DESIGN.md`](SYSTEM_DESIGN.md) §12; [`DEMO_SCRIPT.md`](DEMO_SCRIPT.md) §9; M3 closeout.                                                              |
| Decision boundary                              | Policy gate routes; human signs when required; override does not rewrite `GovernanceTruth`.                                     | [`SYSTEM_DESIGN.md`](SYSTEM_DESIGN.md) §10; [`ARCHITECTURE_DIAGRAMS.md`](ARCHITECTURE_DIAGRAMS.md) Diagram 5.                                              |
| Action execution                               | **Simulated** action; deterministic simulator records `EXECUTED` / `FAILED` rows.                                                | M5 closeout; [`DEMO_SCRIPT.md`](DEMO_SCRIPT.md) §11.                                                                                                        |
| Outcome recording                              | `ObservedOutcome` is **operational evidence** captured by the operator.                                                          | [`SYSTEM_DESIGN.md`](SYSTEM_DESIGN.md) §10.                                                                                                                  |
| Audit trail                                    | Append-only `audit_logs` rows; pointer-style timeline, payload pointers retained on disk.                                       | [`SYSTEM_DESIGN.md`](SYSTEM_DESIGN.md) §10; M2.10 trigger.                                                                                                   |
| Evidence export                                | One `evidence_exports` pointer row + one `evidence.exported` audit row + one **deterministic** bundle directory per export.      | M7.3a / M7.3b / M7.4a; [`LOCAL_RUNBOOK.md`](LOCAL_RUNBOOK.md) §13.                                                                                          |
| B5 review                                      | Read-only Evidence Console; same host `./bundles/` directory the exporter writes to.                                            | [`SYSTEM_DESIGN.md`](SYSTEM_DESIGN.md) §6; M7.5b additive patch.                                                                                            |
| Pure-Compose path                              | Pure Compose mode supports the end-to-end export → B5 review flow without any copy-out step (M8.0 mount alignment, commit `98150e4`). | [`docker-compose.yml`](../../docker-compose.yml); [`LOCAL_RUNBOOK.md`](LOCAL_RUNBOOK.md) §13.                                                              |
| Persistence model                              | **Postgres is the operations store**. **The bundle is the evidence package.** Each is regeneratable from the other under the deterministic exporter — neither replaces the other. | [`SYSTEM_DESIGN.md`](SYSTEM_DESIGN.md) §11; [`ARCHITECTURE_DIAGRAMS.md`](ARCHITECTURE_DIAGRAMS.md) Diagram 5.                                              |
| Route surface                                  | `/ops` has **22 entries — GET 12, POST 10, no PUT / PATCH / DELETE**.                                                            | Live route enumeration; [`LOCAL_RUNBOOK.md`](LOCAL_RUNBOOK.md) §14.                                                                                          |
| B5 surface                                     | B5 `backend/` is GET-only; pinned by `backend/tests/test_route_scan_get_only.py`.                                                | [`SYSTEM_DESIGN.md`](SYSTEM_DESIGN.md) §15.                                                                                                                  |
| Schema state                                   | Alembic head = `0013_evidence_exports`.                                                                                          | Live alembic check; M7.3a migration.                                                                                                                          |
| Screenshot package                             | M8.6 manifest exists in `CHECKLIST_ONLY_PENDING_CAPTURE` mode; no image files captured yet.                                       | [`SCREENSHOT_CHECKLIST.md`](SCREENSHOT_CHECKLIST.md) §2.                                                                                                    |

---

## 4. What we must not claim

| Unsafe claim                                            | Safe replacement                                                                                                            | Reason                                                                                                |
|---------------------------------------------------------|-----------------------------------------------------------------------------------------------------------------------------|------------------------------------------------------------------------------------------------------|
| "production-ready"                                       | "local v0.1 portfolio demo"                                                                                                 | No production deployment; no production observability, security, or compliance posture.              |
| "production deployment"                                  | "local Compose stack on a developer laptop"                                                                                 | Same reason; the stack is explicitly local-only.                                                      |
| "cloud deployment"                                       | "local Compose stack"                                                                                                       | No cloud host, no managed Postgres, no managed runtime.                                               |
| "real ERP integration"                                   | "seeded supply network in Postgres"                                                                                         | The seed script is the only data source; no SAP / Oracle / NetSuite connector.                        |
| "real WMS integration"                                   | "seeded warehouses and inventory rows"                                                                                      | No Manhattan / Blue Yonder / Körber / etc. connector.                                                  |
| "real TMS integration"                                   | "seeded carriers; simulated action"                                                                                         | No carrier / TMS connector.                                                                            |
| "OAuth / SSO"                                             | "demo identity via `X-Demo-User-Email` header"                                                                              | No identity provider, no token flow, no session management.                                            |
| "real LLM provider"                                       | "rules-first recommendation kernel"                                                                                          | No live model call; no API key requirement at runtime.                                                 |
| "OpenAI / Anthropic / vendor SDK runtime"                 | "rules-first kernel; LLM provider names not used at runtime"                                                                 | The code does not import any LLM SDK at runtime.                                                       |
| "API key required"                                        | "no API key required for the local demo"                                                                                     | No runtime path requires a vendor API key.                                                             |
| "autonomous agent"                                        | "supervised exception-handling system"                                                                                       | Every action is either auto-executed under an explicit `AUTO_EXECUTE` policy decision or gated behind a signed human decision. |
| "chatbot-first product"                                   | "incident-driven Operator Console"                                                                                           | The UI exposes incident workspace panels, not free-form chat.                                          |
| "AI decides"                                              | "the system recommends; the policy gate routes; the human signs"                                                            | Authority lives at the policy gate plus the human signature, not in the kernel.                        |
| "ObservedOutcome becomes OracleTruth"                     | "ObservedOutcome is operational evidence; OracleTruth lives only in the L1 research core"                                    | RFC §15.3 #3 forbids the conflation; the production runtime never writes to `data/cases/`.            |
| "bundle replaces Postgres"                                | "Postgres is the operations store; the bundle is the evidence package"                                                       | Each is regeneratable from the other; neither is the source of truth for the other.                    |
| "Postgres replaces bundle"                                | Same as above — they have distinct roles.                                                                                    | The bundle is the **derived** review package; Postgres is the **operational** store.                   |
| "B5 is the operations workflow"                           | "B5 is the read-only Evidence Console"                                                                                       | B5 has no write routes and no operations UI surface.                                                   |
| "B5 writes operations state"                              | "B5 reads bundle artifacts; it does not call backend_ops or query Postgres"                                                  | Pinned by the GET-only route-scan test.                                                                 |
| "screenshots prove production"                            | "screenshots are local demo evidence"                                                                                        | They are local-state captures only.                                                                     |
| "real screenshots already captured" (when M8.6 still says `CHECKLIST_ONLY_PENDING_CAPTURE`) | "screenshot manifest is checklist-only pending real capture"                                                | Don't assert capture state ahead of capture.                                                            |

---

## 5. Preferred vocabulary

Use the language on the left. Avoid the language on the
right.

| Use this (safe)                                    | Avoid this (unsafe)                                |
|----------------------------------------------------|----------------------------------------------------|
| "the system **recommends**"                        | "the **AI decides**"                               |
| "the **policy gate** routes"                       | "the model auto-approves"                          |
| "the **human signs**"                              | "the agent approves"                               |
| "**simulated** action"                             | "**real** warehouse execution"                     |
| "**seeded** supply network"                        | "ERP / WMS / TMS integration"                      |
| "**B5 read-only review**"                          | "B5 workflow"                                      |
| "`ObservedOutcome` is **operational evidence**"    | "`ObservedOutcome` is `OracleTruth`"               |
| "**local v0.1 demo**"                              | "production deployment"                            |
| "the **bundle** is the evidence package"           | "the bundle is the database"                       |
| "**Postgres** is the operations store"             | "Postgres is the evidence bundle"                  |

If a sentence cannot keep the left-hand vocabulary
without bending the meaning, drop the sentence rather
than soften it.

---

## 6. Audience-specific safe language

### 6.1 Professor / evaluator
- **Safe framing.** "A supervised exception-handling
  system whose decision, audit, and evidence layers are
  deliberately separated and individually verifiable
  end-to-end."
- **Avoid.** "An AI agent that decides what to do."
- **What does this prove?** "It proves an exception-
  handling system can be governed, audited, and reviewed
  end-to-end without giving any model direct authority
  and without collapsing the truth, decision, evidence,
  and audit records into each other."

### 6.2 Product reviewer
- **Safe framing.** "An operator-driven incident queue
  and decision workspace covering the full stockout
  lifecycle from candidate to evidence review."
- **Avoid.** "A chatbot-first product that automates
  the warehouse."
- **What does this prove?** "It proves the v0.1 product
  can drive a complete supervised lifecycle locally and
  hand off a deterministic evidence bundle to a separate
  read-only reviewer surface."

### 6.3 Engineering reviewer
- **Safe framing.** "Single write path through
  `backend_ops/` over `/ops/*` (22 routes, GET 12 / POST
  10, no PUT/PATCH/DELETE), append-only `audit_logs`,
  deterministic exporter, B5 GET-only, no L1 import in
  the production runtime."
- **Avoid.** "Production-grade microservice deployment
  with autoscaling and SSO."
- **What does this prove?** "It proves the contract /
  boundary tests are enforceable in CI today (B5
  GET-only scan, runtime boundary scan, lifecycle guard
  tests, route-surface tests) and that the evidence
  export is regeneratable from Postgres."

### 6.4 Business stakeholder
- **Safe framing.** "A supervised control surface for
  an operator handling exceptions like stockouts, with
  every recommendation, decision, action, outcome, and
  evidence step recorded as a separate auditable
  record."
- **Avoid.** "Real-time integration with our existing
  ERP, WMS, and TMS."
- **What does this prove?** "It proves the workflow
  shape is feasible against a deterministic seeded
  twin; it does not prove any specific carrier or
  warehouse vendor integration."

### 6.5 Classmate / non-specialist
- **Safe framing.** "An app that helps a supply-chain
  operator handle a stockout step by step — the system
  suggests an action, a person signs off when the rules
  say a person has to, the action is simulated, the
  result is recorded, and a separate viewer can review
  the whole story afterwards."
- **Avoid.** "An AI that runs the warehouse."
- **What does this prove?** "It proves the whole story
  fits together as one demo, end-to-end, on a laptop."

### 6.6 Technical interviewer
- **Safe framing.** "Local, supervised exception-
  handling system with explicit boundaries between
  recommendation, policy decision, human signature,
  simulated action, observed outcome, append-only
  audit, and deterministic evidence export. B5 is a
  separate GET-only review surface."
- **Avoid.** "Production-ready autonomous agent."
- **What does this prove?** "It proves I can structure
  governed AI-adjacent workflows with verifiable
  contracts, deterministic exports, a clear write/read
  surface split, and CI-enforceable boundary tests."

---

## 7. Demo narration guardrails

These are the canonical safe lines extracted from
[`DEMO_SCRIPT.md`](DEMO_SCRIPT.md). When the script
gets reworded for a slide deck, an interview, or a
LinkedIn post, the wording must preserve their intent.

### 7.1 Opening framing
> *"What you are about to see is **not** a chatbot. It
> is **not** a generic dashboard. It is **not** an
> autonomous agent. It is a **supervised AI control
> tower** for supply-chain exception handling."*

### 7.2 Closing framing
> *"The value isn't 'AI acted autonomously'. The value
> is **controlled recommendation, human decision,
> simulated action, recorded outcome, append-only audit
> trail, and independent evidence review** — all
> running locally, with no production deployment, no
> real ERP / WMS / TMS, no real LLM provider, and no
> autonomous execution."*

### 7.3 Q&A safe answers (concise)

- **Is this a chatbot?**
  No. The UI is incident-driven; there is no free-form
  chat box anywhere in the export or decision flow.
- **Is this autonomous?**
  No. Every action either auto-executes through a
  deterministic simulator under an explicit
  `AUTO_EXECUTE` policy decision, or is gated behind a
  signed human decision.
- **Does it use a real LLM?**
  No. v0.1 is rules-first. There is no API key, no
  vendor SDK, no prompt body, and no raw LLM response
  stored anywhere.
- **Is it connected to real ERP / WMS / TMS?**
  No. Inventory, warehouses, carriers, and customer
  zones are seeded by the demo seed CLI against a
  single seeded supply network. Action execution is
  simulated.
- **What is Postgres for?**
  Postgres is the **operations system of record** —
  incidents, events, recommendations, policy decisions,
  human decisions, action attempts, observed outcomes,
  append-only audit logs, and evidence-export pointer
  rows.
- **What is the bundle for?**
  The bundle is the **evidence package** — a
  derived, deterministic artifact that points at a
  resolved incident's evidence. It is **not** a
  replacement for Postgres.
- **Why keep B5 read-only?**
  The review surface must not be able to mutate the
  operations store. Keeping B5 GET-only means the same
  evidence package can be reviewed by any reader
  without giving them an implicit write-back path.
- **What happens to ObservedOutcome?**
  It is recorded as operational evidence on the
  incident. It is **never auto-promoted into
  OracleTruth** — the L1 benchmark dataset is a
  separate, frozen reference and the production
  runtime does not write to it.
- **Can this become production later?**
  Production would require real OAuth / SSO, real
  ERP / WMS / TMS integrations, production-grade
  observability and compliance, and explicit DB role /
  grant hardening. Those are explicit non-goals for
  v0.1.
- **What does the demo prove?**
  That an exception-handling system can be governed,
  audited, and reviewed end-to-end without giving any
  model direct authority and without collapsing the
  truth, decision, evidence, and audit records into
  each other.

---

## 8. Screenshot caption guardrails

Canonical caption rules extracted from
[`SCREENSHOT_CHECKLIST.md`](SCREENSHOT_CHECKLIST.md).
M8.6's capture mode at the time of writing remains
**`CHECKLIST_ONLY_PENDING_CAPTURE`**.

- **Real captures only.** Every image must come from a
  real, freshly-driven local demo run. No synthesised
  state.
- **No fake screenshots.** No placeholder image files,
  no edited UI text.
- **No screenshots from unrelated runs.** Don't reuse
  images from other projects or prior unrelated runs.
- **Captions must respect the safe vocabulary in §5
  and §7.** A caption that would otherwise cross the
  boundary should cause the screenshot to be dropped,
  not the language softened.
- **Screenshots are local demo evidence — not
  production proof.** Captioning that implies otherwise
  is forbidden.

Caption do / don't:

| Caption — use this (safe)                                       | Caption — avoid this (unsafe)                       |
|-----------------------------------------------------------------|-----------------------------------------------------|
| "Operator Console — incident queue (local v0.1 demo)"            | "Production operations console"                     |
| "Recommendation card with policy decision — rules-first kernel"  | "AI decision dashboard"                              |
| "Human decision panel — signed override (does not rewrite GovernanceTruth)" | "AI override approved"                       |
| "Simulated action attempt — `EXECUTED` recorded"                 | "Warehouse executed shipment"                        |
| "Observed outcome recorded — operational evidence"               | "OracleTruth captured"                               |
| "Evidence export — bundle id displayed; bundle is the evidence package, not the operations store" | "Database backup exported"      |
| "B5 Evidence Console — read-only review"                         | "B5 operations workflow"                             |

---

## 9. Technical boundary claims

Each of the following is safe to claim and is enforced
either by code or by an automated test today.

- **`backend_ops/` is the only business write path.**
  Every state mutation goes through `/ops/*`.
- **`frontend_ops/` is the write-enabled Operator
  Console.** It attaches `X-Demo-User-Email` on every
  write call; no other UI writes.
- **B5 `backend/` is GET-only.** Pinned by
  `backend/tests/test_route_scan_get_only.py`.
- **B5 `frontend/` is read-only.** It surfaces the
  same evidence packages B5 catalogs.
- **`/ops` has GET + POST only.** **22 entries — GET
  12, POST 10**, **no `PUT` / `PATCH` / `DELETE`**.
- **Postgres stores operations records.** Incidents,
  events, recommendations, policy decisions, human
  decisions, action attempts, observed outcomes,
  audit logs, evidence-export pointer rows.
- **The bundle stores derived evidence artifacts.**
  Metadata + per-incident JSON + rendered review /
  audit reports + (optionally) the M8.0-aligned mount
  view in B5.
- **`evidence_exports` is a pointer row, not the bundle
  itself.** It carries `id`, `incident_id`, `bundle_id`,
  `export_status`, `bundle_path`, `created_at`.
- **B5 reads bundle artifacts**, not Postgres and not
  `backend_ops/`.
- **Path P runtime does not read or import the L1
  research core.** AST-checked by
  `backend_ops/tests/test_runtime_boundary.py`.
- **Path B / Path C runtime is reference-only in v0.1.**
  `backend_ops/` does not import `src/`.

---

## 10. Truth and evidence claims

The system carries seven distinct record types plus
two evidence-package artifacts. They are deliberately
not collapsed into each other.

- **`OracleTruth`** lives **only** in the L1 research
  core (`data/cases/`). The production runtime never
  reads or writes it.
- **`GovernanceTruth`** is the recommendation-time
  governed output produced by the rules-first kernel.
- **`HumanSignedDecision`** is the approver's signed
  approve / override / reject / request-more-info
  record.
- **`EffectiveDecision`** is the decision actually used
  when execution proceeds.
- **`ObservedOutcome`** is operational evidence
  recorded by the operator.
- **`AuditLog`** is append-only transition evidence.
- **`EvidenceExport`** is a pointer row referencing a
  deterministic bundle directory.

Explicitly:

- **`ObservedOutcome` never auto-promotes to
  `OracleTruth`.** The L1 dataset is frozen.
- **A human override never rewrites `GovernanceTruth`.**
  The override is recorded as a separate signed
  decision row.
- **`EvidenceExport` does not replace `AuditLog`.** It
  references a bundle; the audit log records the
  export as one of its rows.
- **The bundle does not replace Postgres.** The bundle
  is regeneratable from Postgres + the deterministic
  exporter at any time.

---

## 11. Known limitations and deferred items

Recorded here so reviewers know what is **not** in
scope for v0.1 and where to look next. None of these
are product blockers; they are honest scope boundaries.

- **Local demo only.** No public hosting, no managed
  Postgres, no production runtime.
- **Seeded demo users.** Three rows
  (`ops_manager@example.com`, `approver@example.com`,
  `admin@example.com`); demo identity rides on the
  `X-Demo-User-Email` header.
- **Seeded stockout network.** A single supply network
  (id `net_demo_stockout`) plus its suppliers,
  warehouses, carriers, customer zones, and inventory
  rows.
- **Stockout is the first demo scenario.** Carrier
  delay is the documented next priority.
- **No real integrations.** No real ERP, WMS, TMS, or
  carrier API.
- **No OAuth / SSO.** Demo identity only.
- **No real LLM provider.** Rules-first kernel; no
  vendor SDK or API key at runtime.
- **No production deployment.** No TLS termination, no
  multi-tenant isolation, no rate limiting beyond what
  uvicorn ships, no production observability or
  compliance posture.
- **Screenshots not yet captured.**
  [`SCREENSHOT_CHECKLIST.md`](SCREENSHOT_CHECKLIST.md)
  is `CHECKLIST_ONLY_PENDING_CAPTURE` as of M8.6;
  filenames and per-row captions are pinned, but no
  image files are committed.
- **DB role / grant hardening deferred.** See
  [`M7_9_DB_ROLE_GRANT_HARDENING_DECISION.md`](M7_9_DB_ROLE_GRANT_HARDENING_DECISION.md).
  Not blocking the demo.
- **`metadata.b5_compatibility.decision_gate =
  "M7.5_pending"`** sentinel is still emitted in every
  exported bundle's metadata even though the M7.5 gate
  has decided. Cosmetic / metadata polish item, not a
  contract correctness issue.

### 11.1 Known doc drift (carry-over, not patched here)

Recorded for cleanup in a separate doc-only correction
slice; deliberately **not** edited by M8.7 per the
slice rules.

- **Stale `/ops` split in the closeout audit —
  corrected by M8.8a.** The summary line in
  [`M0_M7_PRODUCTIZATION_CLOSEOUT_AUDIT.md`](M0_M7_PRODUCTIZATION_CLOSEOUT_AUDIT.md)
  §10.10 previously read `GET 13 / POST 9`; M8.8a
  updated it to the verified
  **`GET 12 / POST 10`**, matching the inventory used
  across M8.1 – M8.7 and verified by live route
  enumeration.
- **Stale human-decision audit literal in older
  docs — corrected by M8.8a.** The code emits the
  literal **`incident.human_decision.signed`**. Older
  docs previously used the short form
  `human_decision.signed` in:
  - [`M7_8_DEMO_RUNBOOK.md`](M7_8_DEMO_RUNBOOK.md)
    line 348 (§5 step 6) and line 683 (§8 expected-
    result list);
  - [`M1_5_M1_6_FIELD_MAPPING.md`](M1_5_M1_6_FIELD_MAPPING.md)
    line 132 (audit-verb example);
  - [`SYSTEM_DESIGN.md`](SYSTEM_DESIGN.md) line 278
    (data-lifecycle table, found during M8.8a's
    verification grep).
  M8.8a replaced each occurrence with the code-
  verified literal `incident.human_decision.signed`.
  M8.4 / M8.5 / M8.6 / M8.7 already used the long
  form; the documentation set is now consistent.

---

## 12. Red-flag review checklist

Run this checklist before publishing or presenting any
text, slide, or caption that describes the project.
**Every item's expected answer is "No".**

- [ ] Does this text say "production-ready"?
- [ ] Does it imply cloud deployment?
- [ ] Does it imply real ERP / WMS / TMS integration?
- [ ] Does it imply OAuth / SSO?
- [ ] Does it imply a real LLM provider, vendor SDK, or
      API key requirement at runtime?
- [ ] Does it imply an autonomous agent?
- [ ] Does it say "AI decided" / "the model decided"?
- [ ] Does it say `ObservedOutcome` becomes
      `OracleTruth`?
- [ ] Does it collapse Postgres and the bundle (claim
      either replaces the other)?
- [ ] Does it imply B5 writes / B5 calls
      `backend_ops/` / B5 queries Postgres?
- [ ] Does it imply screenshots were captured when
      [`SCREENSHOT_CHECKLIST.md`](SCREENSHOT_CHECKLIST.md)
      still says `CHECKLIST_ONLY_PENDING_CAPTURE`?
- [ ] Does it use the stale `GET 13 / POST 9`
      inventory split?
- [ ] Does it use the stale `human_decision.signed`
      audit literal instead of
      `incident.human_decision.signed`?

If any answer flips to "Yes", rewrite the text using
§3 / §4 / §5 / §7 / §8 before publishing.

---

## 13. Safe short descriptions

Ready-to-copy snippets. All boundary-safe.

### 13.1 1-line version
> *Local v0.1 portfolio demo of a supervised supply-
> chain exception-handling system: rules-first
> recommendation, human decision boundary, simulated
> action, append-only audit, deterministic evidence
> export, and B5 read-only review.*

### 13.2 3-line version
> *Supply Chain AI Control Tower is a local v0.1
> portfolio demo of a supervised supply-chain
> exception-handling system. An operator drives a
> stockout incident from candidate detection through
> a rules-first recommendation, a human-signed
> decision when policy requires it, a simulated
> action, a recorded outcome, and a deterministic
> evidence export. A separate read-only B5 console
> reviews the exported bundle without touching the
> operations store.*

### 13.3 1-paragraph version
> *Supply Chain AI Control Tower is a local
> portfolio-grade demo of a supervised supply-chain
> exception-handling system. The Operator Console
> walks an operator through a stockout incident from
> candidate detection to evidence review: a
> rules-first kernel produces a governed
> recommendation, a policy gate decides whether the
> recommendation can auto-execute or requires a human
> signature, the operator records the resulting
> simulated action and observed outcome, and the
> system writes one append-only audit row per step.
> When the incident is resolved, a deterministic
> evidence exporter writes a portable bundle that a
> separate read-only B5 Evidence Console can review.
> v0.1 is local-only — no cloud deployment, no real
> ERP / WMS / TMS integration, no real LLM provider,
> and no autonomous execution.*

### 13.4 LinkedIn / portfolio version
> *Built a local v0.1 portfolio demo of a supervised
> AI-adjacent supply-chain exception-handling system —
> operator-driven stockout lifecycle with rules-first
> recommendation, explicit human-decision boundary,
> simulated action / outcome path, append-only audit
> trail, deterministic evidence export, and read-only
> B5 review console. Single write path through a
> 22-route GET+POST-only `/ops/*` API; B5 stays
> GET-only; bundle is the evidence package, Postgres
> is the operations store. Local Compose only — no
> cloud, no real ERP / WMS / TMS, no real LLM
> provider, no autonomous execution.*

### 13.5 Technical resume bullet
> *Designed and built a supervised supply-chain
> exception-handling demo with explicit boundaries
> between recommendation, policy decision, human
> signature, simulated action, observed outcome,
> append-only audit, and deterministic evidence
> export; pinned a 22-route GET+POST-only `/ops/*`
> surface, a GET-only B5 read surface, and a
> regeneratable evidence bundle separate from the
> operations store; covered with CI-enforceable
> boundary tests (route scan, runtime-boundary AST
> scan, lifecycle guard, B5 read tests).*

### 13.6 Professor / course submission version
> *This project is a local portfolio-grade
> productization of a supervised supply-chain
> exception-handling system. It is not a production
> deployment, has no cloud component, and uses no
> real ERP / WMS / TMS integration or real LLM
> provider. The supervised lifecycle is implemented
> end-to-end on a developer laptop via Docker
> Compose: an Operator Console drives the stockout
> path through a rules-first recommendation kernel, a
> policy gate, an explicit human decision boundary, a
> simulated action and outcome, an append-only audit
> trail, a deterministic evidence exporter, and a
> separate read-only review console. The submission
> includes the engineering design of record, an
> architecture diagrams companion, a presenter demo
> script, a local runbook, a screenshot manifest, and
> this safe-claims document.*

---

## 14. Relationship to other M8 docs

- [`README_PRODUCT.md`](README_PRODUCT.md) — product
  entry point.
- [`PRODUCT_EXPLAINER.md`](PRODUCT_EXPLAINER.md) —
  multi-audience explanation.
- [`SYSTEM_DESIGN.md`](SYSTEM_DESIGN.md) — engineering
  design of record.
- [`ARCHITECTURE_DIAGRAMS.md`](ARCHITECTURE_DIAGRAMS.md)
  — visual architecture companion.
- [`DEMO_SCRIPT.md`](DEMO_SCRIPT.md) — presenter
  narration.
- [`LOCAL_RUNBOOK.md`](LOCAL_RUNBOOK.md) — exact
  local run instructions.
- [`SCREENSHOT_CHECKLIST.md`](SCREENSHOT_CHECKLIST.md)
  — screenshot manifest, currently checklist-only
  pending real capture.
- **`SAFE_CLAIMS.md` (this file)** — canonical claim
  boundary.
- **Final M8 closeout audit — planned next / final
  step.** It will pin the M8 package as a whole and
  recommend the small doc-cleanup follow-up captured
  in §11.1.
