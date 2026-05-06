# Supply Chain AI Control Tower — Demo Script

## 1. Purpose

This is the **M8.4 narrated demo script** for the Supply
Chain AI Control Tower v0.1. It is designed for a 5–10
minute walkthrough that a presenter can read more or
less verbatim while clicking through the running stack.

It assumes the local stack is already running. The exact
setup commands (Compose, migrations, seed) are **not**
in this file — they belong in
[`LOCAL_RUNBOOK.md`](LOCAL_RUNBOOK.md), planned for M8.5.
The current technical fallback for setup remains
[`M7_8_DEMO_RUNBOOK.md`](M7_8_DEMO_RUNBOOK.md).

The demo path is **stockout-first**: a single resolved
stockout incident from candidate detection through
evidence review.

---

## 2. Audience and demo promise

This script is written so it works for any of:

- **professor / evaluator** — wants to see the supervised
  governance boundary clearly,
- **product reviewer** — wants the operator workflow,
- **engineering reviewer** — wants the write-path /
  read-path split and the evidence model,
- **business stakeholder** — wants to understand what
  problem the system is for,
- **classmate / non-specialist** — wants a clear story.

**Demo promise (read this aloud at the start):**

> *"In this demo, I will show a supervised supply-chain
> exception handling system where an operator handles a
> stockout incident from detection to recommendation,
> human decision, simulated action, observed outcome,
> audit trail, evidence export, and B5 read-only review."*

---

## 3. Pre-demo setup assumptions

The presenter assumes the following are already true
before clicking anything:

- The local Compose stack is running.
- Alembic migrations have been applied
  (head = `0013_evidence_exports`).
- Seed data has been loaded.
- **Operator Console** at `http://localhost:3100`.
- **B5 Evidence Console** at `http://localhost:3000`.
- **Operations API** at `http://localhost:8002`.
- **B5 BFF** at `http://localhost:8001`.
- The three seeded demo users exist:
  `ops_manager@example.com`, `approver@example.com`,
  `admin@example.com`.

Setup details belong in M8.5
[`LOCAL_RUNBOOK.md`](LOCAL_RUNBOOK.md). The current
authoritative technical fallback is
[`M7_8_DEMO_RUNBOOK.md`](M7_8_DEMO_RUNBOOK.md).

---

## 4. Demo timing plan

Total budget ≈ **7 – 10 minutes**, with optional
condensed versions in §18 / §19.

| #  | Segment                                     | Screen / URL                                     | Time    | Key message                                                                  |
|---:|---------------------------------------------|--------------------------------------------------|---------|------------------------------------------------------------------------------|
| 1  | Opening framing                             | architecture diagram or Operator Console landing | 45 sec  | Supervised, not autonomous; stockout-first.                                  |
| 2  | Operator Console / incident queue           | `http://localhost:3100`                          | 60 sec  | Write-enabled UI lives in `frontend_ops/`, not B5.                            |
| 3  | Stockout candidate → generated incident     | Stockout candidate panel                         | 60 sec  | Configurable twin produces operator-reviewable incidents from seeded data.    |
| 4  | Recommendation + policy gate                | Incident detail → run recommendation             | 90 sec  | Rules-first kernel; recommendation does not get direct authority.             |
| 5  | Human decision (when required)              | Human decision panel                             | 90 sec  | Override is a separate signed record; it does not rewrite GovernanceTruth.    |
| 6  | Action execution + observed outcome         | Execute action → record outcome                  | 90 sec  | Simulated action; ObservedOutcome is operational evidence, not OracleTruth.   |
| 7  | Audit timeline                              | bottom of incident detail                        | 60 sec  | Append-only timeline of pointer-style audit events.                          |
| 8  | Evidence export                             | Evidence export panel                            | 60 sec  | One pointer row + one audit row + one deterministic bundle directory.        |
| 9  | B5 Evidence Console review                  | `http://localhost:3000`                          | 90 sec  | B5 is GET-only; reads the same bundle the exporter wrote.                    |
| 10 | Closing claims / non-claims                 | architecture diagram                             | 60 sec  | What the demo is and is not — no production claims.                           |

---

## 5. Opening narration

Read aloud while showing either the Operator Console
landing page or the deployment-topology diagram from
[`ARCHITECTURE_DIAGRAMS.md`](ARCHITECTURE_DIAGRAMS.md):

> *"What you are about to see is **not** a chatbot. It
> is **not** a generic dashboard. It is **not** an
> autonomous agent. It is a **supervised AI control
> tower** for supply-chain exception handling. Today's
> walkthrough starts from a stockout because the
> business intuition is the easiest to follow: an
> inventory level falls below a reorder point, an
> SLA is at risk, and a human-in-the-loop has to decide
> what to do. The system gives the operator a governed
> recommendation, captures the human decision as a
> separate signed record, simulates the action,
> records what actually happened, audits everything,
> exports the evidence as a portable bundle, and lets
> a reviewer read that bundle on a separate read-only
> console. None of those steps require a production
> deployment, a real ERP, or a real LLM provider — and
> none of them are claimed."*

**What to show:** Operator Console at
`http://localhost:3100`, or Diagram 1 from
[`ARCHITECTURE_DIAGRAMS.md`](ARCHITECTURE_DIAGRAMS.md).

---

## 6. Screen 1 — Operator Console and incident queue

| Field            | Value                                                                 |
|------------------|-----------------------------------------------------------------------|
| Screen / URL     | `http://localhost:3100`                                               |
| Presenter action | Open the Operator Console; point at the demo-user switcher and the queue. |
| Time budget      | ~ 60 sec                                                              |

**What to say.**
> *"This is the Operator Console — the write-enabled
> operator UI. The user switcher at the top lets me act
> as one of three seeded demo users. The queue is the
> entry point for an operator's day: open and waiting
> incidents on the left, decision workspace on the
> right."*

**What this proves.** The operator surface is a
dedicated UI built for incident-driven work, not a
chat interface or a generic table.

**Boundary reminder.** This is `frontend_ops/`. It is
**not** B5. Every `/ops/*` request from this UI carries
the demo identity in the `X-Demo-User-Email` header;
B5 has no equivalent write surface and is reached
through a different URL on a different port.

---

## 7. Screen 2 — Stockout candidate panel

| Field            | Value                                                                 |
|------------------|-----------------------------------------------------------------------|
| Screen / URL     | Operator Console → Stockout candidates                                |
| Presenter action | Pick the seeded network and one below-reorder-point candidate; click "Generate". |
| Time budget      | ~ 60 sec                                                              |

**What to say.**
> *"The system listens for low-inventory situations
> against a seeded supply network. I'll select a
> low-inventory SKU at one of the seeded warehouses,
> click 'Generate incident', and the Operations API
> writes a new incident plus its first event plus the
> matching audit row in a single transaction. No real
> ERP, WMS, or TMS is connected — this is the seeded
> configurable twin from the M6 backbone work."*

**What this proves.** The configurable-twin stockout
backbone produces operator-reviewable incidents from
seeded inventory in a deterministic way.

**Boundary reminder.** Network id and inventory rows
come from `python3 -m backend_ops.scripts.seed_demo` —
they do **not** come from a real warehouse system.

> *(If specific candidate names are not visible in the
> UI, the presenter says "a low-inventory SKU at a
> seeded warehouse" rather than inventing a value.)*

---

## 8. Screen 3 — Incident detail

| Field            | Value                                                                 |
|------------------|-----------------------------------------------------------------------|
| Screen / URL     | Operator Console → incident detail                                    |
| Presenter action | Open the freshly generated incident. Point at status, severity, type, network, event history. |
| Time budget      | ~ 30 sec                                                              |

**What to say.**
> *"Each incident is the unit of operator work. The
> header shows the status, severity, and the network the
> incident belongs to. The event history is forward
> chronological and append-only. Below the events you'll
> see the decision workspace — recommendation, human
> decision, action, outcome, resolve, export — each as
> its own panel."*

**What this proves.** The incident is the durable
operational record. Recommendations, decisions,
actions, outcomes, and exports are linked to it but
recorded as distinct rows.

**Boundary reminder.** The incident row is operational
evidence. It is **not** OracleTruth.

---

## 9. Screen 4 — Run recommendation

| Field            | Value                                                                 |
|------------------|-----------------------------------------------------------------------|
| Screen / URL     | Incident detail → Run recommendation panel                            |
| Presenter action | Click "Run recommendation". Point at the recommendation card, the policy decision, and the rationale. |
| Time budget      | ~ 90 sec                                                              |

**What to say.**
> *"Clicking 'Run recommendation' invokes the rules-first
> recommendation kernel inside the Operations API. The
> response shows the recommendation itself — a
> `GovernanceTruth` object with the recommended action,
> a risk level, and a short rationale — plus a separate
> `PolicyDecision` row that turns the recommendation
> into a route: `AUTO_EXECUTE`, `HUMAN_REQUIRED`, or
> `BLOCKED`. The kernel is **deterministic** and
> rules-based. There is **no live LLM call** in this
> v0.1 demo: no API key, no vendor SDK, no prompt
> body, no chain-of-thought stored."*

**What this proves.** The product can produce a
governed recommendation **without** giving model output
direct authority. The recommendation is one input to a
gate, not a final answer.

**Boundary reminder.**
- `GovernanceTruth` is recommendation-time governed
  output. It is **not** `OracleTruth`.
- Path B / Path C research runtime under `src/` is
  **not** wired into this kernel; the production
  runtime never imports it.

---

## 10. Screen 5 — Policy gate and human decision

| Field            | Value                                                                 |
|------------------|-----------------------------------------------------------------------|
| Screen / URL     | Incident detail → Human decision panel                                |
| Presenter action | If the policy route is `HUMAN_REQUIRED`, switch the demo user to `approver@example.com` and sign a decision (approve / override / reject / request more info). |
| Time budget      | ~ 90 sec                                                              |

**What to say.**
> *"The policy gate decides whether a recommendation can
> be auto-executed or requires a human signature. If
> the route is `HUMAN_REQUIRED`, I switch to the
> approver demo user and sign a decision. Notice that
> when I override, the override does **not** rewrite
> the original recommendation — it adds a separate,
> signed `HumanSignedDecision` record. The
> `GovernanceTruth` is preserved exactly as the kernel
> produced it; the override is recorded as evidence of
> a divergent decision. If the policy route happens to
> be `AUTO_EXECUTE` for this particular incident, I
> still describe the human-required branch as the
> governed path so you can see how the boundary works."*

**What this proves.** The system has a clean boundary
between recommendation, policy route, and human
authority. A human can override; nothing silently
rewrites the truth record behind their decision.

**Boundary reminder.** Override ≠ rewrite. The
underlying `GovernanceTruth` is immutable from the
operator UI; the audit log records the divergence.

> *(The presenter does not claim every incident always
> routes to `HUMAN_REQUIRED`; they describe whichever
> route appears and explain the alternative branch.)*

---

## 11. Screen 6 — Execute action

| Field            | Value                                                                 |
|------------------|-----------------------------------------------------------------------|
| Screen / URL     | Incident detail → Action execution panel                              |
| Presenter action | Click "Execute action". Point at the action attempt result.           |
| Time budget      | ~ 60 sec                                                              |

**What to say.**
> *"Once the decision is in place, the operator
> executes the action. The seeded action vocabulary in
> v0.1 is `TRANSFER`, `EXPEDITE`, `COMPENSATE`, and
> `NO_ACTION`. Execution is **simulated** — the system
> records an `action_attempts` row with status
> `EXECUTED` or `FAILED` based on a deterministic
> simulator, **not** by calling a real WMS, TMS, or
> ERP. A simulated `FAILED` is recorded as evidence,
> not as an HTTP error."*

**What this proves.** The action attempt is a durable
operational record, decoupled from real outbound
integrations, with a deterministic simulator standing
in for the carrier / warehouse / ERP system.

**Boundary reminder.** This is **simulated** action
execution. There is no real ERP / WMS / TMS in the
loop in v0.1.

---

## 12. Screen 7 — Record observed outcome

| Field            | Value                                                                 |
|------------------|-----------------------------------------------------------------------|
| Screen / URL     | Incident detail → Record outcome panel                                |
| Presenter action | Fill the form with cost / SLA / delay / status fields visible in the UI; submit. |
| Time budget      | ~ 60 sec                                                              |

**What to say.**
> *"Now the operator records what was observed: cost,
> delay, whether SLA was preserved, and an outcome
> status. The system writes one `observed_outcomes`
> row plus one matching audit row. **Crucially, this
> `ObservedOutcome` is operational evidence — it is
> never auto-promoted into `OracleTruth`.** The L1
> research core's benchmark answers live in a
> completely separate dataset that the production
> runtime does not read or write."*

**What this proves.** The system closes the loop
without polluting benchmark truth. Operational
outcomes and benchmark truth are separate datasets,
written by separate processes.

**Boundary reminder.** `ObservedOutcome` ≠
`OracleTruth`. RFC §15.3 #3 and the productization
boundary doc both pin this.

---

## 13. Screen 8 — Resolve / close incident

| Field            | Value                                                                 |
|------------------|-----------------------------------------------------------------------|
| Screen / URL     | Incident detail → Resolve incident panel                              |
| Presenter action | Click "Resolve incident" (with optional reason).                      |
| Time budget      | ~ 30 sec                                                              |

**What to say.**
> *"With an action attempt and an observed outcome on
> file, the lifecycle guard now allows me to resolve
> the incident. The status transition is itself an
> audited event. The lifecycle gate matters because it
> means evidence export only kicks in for completed
> incidents — partial workflows can't be silently
> exported as if they were finished."*

**What this proves.** The lifecycle is enforced at the
API boundary; status transitions are auditable and
required before evidence becomes meaningful.

**Boundary reminder.** Status transitions are
recorded in the append-only audit log; the operator
cannot silently rewrite earlier rows.

---

## 14. Screen 9 — Audit timeline

| Field            | Value                                                                 |
|------------------|-----------------------------------------------------------------------|
| Screen / URL     | Incident detail → Audit timeline (bottom of page)                     |
| Presenter action | Scroll to the audit timeline. Read out the sequence of event names.   |
| Time budget      | ~ 60 sec                                                              |

**What to say.**
> *"Here is the audit timeline. The events are
> append-only and pointer-style — they reference the
> rows they describe rather than duplicating their
> payloads. For this incident you can see the sequence
> in order: incident generation, recommendation run,
> human decision when required, action attempt,
> outcome recorded, status transition, and the
> evidence export we are about to do. This append-only
> timeline is what makes the system reviewable rather
> than merely automated."*

**What this proves.** Traceability. Every step
produced a pointer-style audit row; nothing was
silent.

**Boundary reminder.** The audit log is the operations
timeline. It is **not** the bundle, and it is **not**
OracleTruth. The verified audit-event names emitted
by the v0.1 codebase are: `incident.created`,
`incident.generated_from_stockout_candidate`,
`recommendation.run`, `incident.human_decision.signed`,
`action.execution.attempted`,
`outcome.observed.recorded`,
`incident.status.transitioned`, and
`evidence.exported`.

---

## 15. Screen 10 — Export evidence bundle

| Field            | Value                                                                 |
|------------------|-----------------------------------------------------------------------|
| Screen / URL     | Incident detail → Evidence export panel                               |
| Presenter action | Click "Export evidence bundle". Point at the success card with `bundle_id` and audit row id. |
| Time budget      | ~ 60 sec                                                              |

**What to say.**
> *"The export panel is **only enabled** when the
> incident is `RESOLVED` or `CLOSED` — partial-workflow
> exports are blocked at the API boundary. When I
> click 'Export', the Operations API writes three
> things atomically: one pointer row in
> `evidence_exports`, one append-only `audit_logs`
> row with `event_name = "evidence.exported"`, and one
> deterministic bundle directory under host
> `./bundles/`. The bundle id is deterministic — the
> same incident always produces the same bundle id, so
> two exporters cannot collide. The M8.0 Compose mount
> alignment makes that bundle visible to the B5
> Evidence Console without copy steps."*

**What this proves.** Evidence is exported as a
portable, deterministic, derived artifact —
regeneratable from Postgres + the exporter at any
time.

**Boundary reminder.** The bundle is the **evidence
package**. Postgres remains the **operations store**.
The two are **not** replacements for each other —
each is regeneratable from the other under the
deterministic exporter.

---

## 16. Screen 11 — B5 Evidence Console review

| Field            | Value                                                                 |
|------------------|-----------------------------------------------------------------------|
| Screen / URL     | `http://localhost:3000`                                               |
| Presenter action | Open the B5 Evidence Console; locate the new bundle in the catalog; open the detail view. |
| Time budget      | ~ 90 sec                                                              |

**What to say.**
> *"This is the B5 Evidence Console — a separate UI on
> a different port, backed by a separate read-only BFF.
> It reads the **same `./bundles/` directory** the
> Operations API just wrote to, but its mount is
> read-only. It does not call `backend_ops`. It does
> not query Postgres. The catalog now shows the new
> bundle id we just exported. Opening it surfaces the
> bundle's metadata, the per-incident JSON, and the
> rendered review and audit reports. A reviewer can
> independently confirm what happened without ever
> touching the operational system."*

**What this proves.** Operations evidence can be
**exported and reviewed** without turning the review
surface into a write surface. B5 stays GET-only, and
the operational system stays single-write-path.

**Boundary reminder.** B5 backend is GET-only; this
invariant is pinned by an automated route-scan test.

---

## 17. Closing narration

Read aloud while showing the architecture diagram or
the B5 bundle detail view:

> *"To summarize: this demo showed a supervised,
> governed decision loop. The value isn't 'AI acted
> autonomously'. The value is **controlled
> recommendation, human decision, simulated action,
> recorded outcome, append-only audit trail, and
> independent evidence review**. The product never
> claimed real ERP, WMS, or TMS integration; never
> claimed a real LLM provider; never claimed
> autonomous execution; and never claimed production
> deployment. Those are explicit non-goals for v0.1.
> The next packaging deliverables — the local
> runbook, screenshots, and the safe-claims doc —
> will continue to live inside that same boundary."*

---

## 18. Optional 30-second version

> *"This is a supervised AI control tower for
> supply-chain exception handling. An operator picks a
> stockout candidate, the system gives a governed
> recommendation, a human signs the decision when
> policy requires it, the action is simulated, the
> outcome is recorded, and an audit trail plus a
> deterministic evidence bundle let a separate
> read-only console review what happened — all
> running locally, with no real ERP, no real LLM
> provider, and no autonomous execution."*

---

## 19. Optional 2-minute version

For a tight 2-minute slot, hit these eight beats in
order without lingering on any one screen:

1. **Framing (15s).** "Supervised, not autonomous;
   stockout-first."
2. **Operator Console (10s).** Show the queue and
   demo-user switcher.
3. **Generate incident (15s).** From a seeded
   stockout candidate.
4. **Run recommendation + policy gate (20s).**
   Rules-first, deterministic, no live LLM.
5. **Human decision when required (15s).**
   "Override does not rewrite GovernanceTruth."
6. **Action + outcome (15s).** Simulated, not real
   ERP/WMS/TMS; ObservedOutcome ≠ OracleTruth.
7. **Audit timeline + evidence export (15s).**
   Append-only timeline, deterministic bundle.
8. **B5 review (15s).** GET-only; reads the bundle
   the exporter wrote.

End with a one-line non-claim: "Local v0.1 demo. No
production deployment, no OAuth/SSO, no real ERP,
WMS, TMS, or LLM provider."

---

## 20. Questions and answers

Concise, boundary-safe answers a presenter can use
during Q&A:

- **Is this a chatbot?**
  No. The UI is incident-driven; there is no
  free-form chat box anywhere in the export or
  decision flow.

- **Is this autonomous?**
  No. Every action either auto-executes through a
  deterministic simulator under an explicit
  `AUTO_EXECUTE` policy decision, or is gated behind a
  signed human decision.

- **Does it use a real LLM?**
  No. v0.1 is rules-first. There is no API key, no
  vendor SDK, no prompt body, and no raw LLM
  response stored anywhere.

- **Is this connected to real ERP / WMS / TMS?**
  No. Inventory, warehouses, carriers, and customer
  zones are seeded by
  `python3 -m backend_ops.scripts.seed_demo` against
  a single seeded supply network. Action execution is
  simulated.

- **What is Postgres for?**
  Postgres is the **operations system of record**. It
  carries incidents, events, recommendations, policy
  decisions, human decisions, action attempts,
  observed outcomes, append-only audit logs, and
  evidence-export pointer rows.

- **What is the bundle for?**
  The bundle is the **evidence package**. It is a
  derived, deterministic artifact that points at a
  resolved incident's evidence. It is **not** a
  replacement for Postgres — it is regeneratable from
  Postgres + the exporter at any time.

- **Why keep B5 read-only?**
  The review surface must not be able to mutate the
  operations store. Keeping B5 GET-only means the
  same evidence package can be reviewed by any
  reader, without giving them an implicit
  write-back path.

- **What happens to ObservedOutcome?**
  It is recorded as operational evidence on the
  incident. It is **never auto-promoted into
  OracleTruth** — the L1 benchmark dataset under
  `data/cases/` is a separate, frozen reference and
  the production runtime does not write to it.

- **Can this become production later?**
  Production would require real OAuth / SSO, real
  ERP / WMS / TMS integrations, production-grade
  observability and compliance, and explicit DB role
  / grant hardening. Those are explicit non-goals for
  v0.1 and are deferred to a future hardening slice;
  see [`M7_9_DB_ROLE_GRANT_HARDENING_DECISION.md`](M7_9_DB_ROLE_GRANT_HARDENING_DECISION.md).

- **What does the demo prove?**
  That an exception-handling system can be governed,
  audited, and reviewed end-to-end without giving
  any model direct authority and without collapsing
  the truth, decision, evidence, and audit records
  into each other.

---

## 21. Demo risk notes

Practical cautions a presenter should remember:

- **No stockout candidate appears.** Re-run the seed
  CLI per the M8.5 runbook (or the M7.8 fallback) and
  refresh; the seeded supply network is the only
  source of demo candidates.
- **B5 does not show the freshly exported bundle.**
  Verify the M8.0 Compose mount alignment and that
  the export root resolves to the same host
  `./bundles/` directory the B5 backend reads.
- **Policy route is `AUTO_EXECUTE` instead of
  `HUMAN_REQUIRED`.** Don't pretend it routed to
  human; describe both branches and proceed with the
  branch that actually appeared.
- **Don't say "the AI decided".** The kernel
  *recommended*; the policy route plus the human
  signature *governed* execution. Honour that
  vocabulary.
- **Don't claim real integrations or production
  deployment.** They are explicit non-goals.
- **Don't say `ObservedOutcome` becomes `OracleTruth`.**
  It does not, and the boundary docs make that
  explicit.
- **If a question goes outside the boundary, say so
  honestly.** "That belongs to a future production
  hardening slice; this is a v0.1 local demo" is a
  perfectly acceptable answer.

---

## 22. Relationship to other M8 docs

- [`README_PRODUCT.md`](README_PRODUCT.md) — product
  entry point.
- [`PRODUCT_EXPLAINER.md`](PRODUCT_EXPLAINER.md) —
  multi-audience explanation.
- [`SYSTEM_DESIGN.md`](SYSTEM_DESIGN.md) — engineering
  design of record.
- [`ARCHITECTURE_DIAGRAMS.md`](ARCHITECTURE_DIAGRAMS.md)
  — visual architecture companion.
- **`DEMO_SCRIPT.md` (this file)** — presenter script.
- `LOCAL_RUNBOOK.md` — M8.5 exact run instructions
  (planned, consumer-friendly distillation of
  [`M7_8_DEMO_RUNBOOK.md`](M7_8_DEMO_RUNBOOK.md)).
- `screenshots/` — M8.6 portfolio image evidence
  (planned).
- `SAFE_CLAIMS.md` — M8.7 canonical claims boundary
  (planned).
