# Supply Chain AI Control Tower — Product Explainer

## 1. Why this explainer exists

[`README_PRODUCT.md`](README_PRODUCT.md) is the short product
entry point: what the system is, what it is not, and how to run
it locally. This file is its companion. It explains the product
at multiple depths so different readers — an enterprise manager,
a supply-chain operator, a product manager, an engineer, a
researcher, a professor, or a classmate — can each find a useful
entry point without having to read every milestone document.

Read this file when you want a narrative explanation. Use the
README when you want a one-page reference.

---

## 2. One-minute explanation

- A stockout risk appears for a SKU at a warehouse.
- The system creates an **incident**.
- A deterministic, rules-first kernel produces a
  **recommendation** for what to do.
- A **policy gate** decides whether the recommendation can run
  on its own or needs a human to sign off.
- A human can **approve, override, reject, or request more
  info**. An override never silently rewrites the recommendation.
- The system **simulates** the action (transfer, expedite,
  compensate, or no action) and records the attempt.
- The operator **records the observed outcome** of that action.
- Every step lands in an **append-only audit trail** and can be
  exported as a deterministic **evidence bundle** that a
  read-only Evidence Console can review.

That is the whole supervised loop. There is no chat box and no
autonomous agent.

---

## 3. Reader guide: choose your entry point

| Reader | What they probably care about | Read first in this file | Then read |
|---|---|---|---|
| Enterprise manager / business stakeholder | Whether this is a real, governed product story or a chatbot demo | §2, §4, §5, §10, §11 (business checklist) | [README_PRODUCT.md](README_PRODUCT.md), [PRODUCTIZATION_BOUNDARY.md](PRODUCTIZATION_BOUNDARY.md) |
| Supply-chain operator | What the operator actually does in the demo, and what the policy gate means | §2, §5, §7, §13 | [M7_8_DEMO_RUNBOOK.md](M7_8_DEMO_RUNBOOK.md) |
| Product manager | Scope, what's in / out of v0.1, and how the package is organized | §3, §4, §9, §10, §12 | [README_PRODUCT.md](README_PRODUCT.md), [PRODUCT_ACCEPTANCE_MATRIX.md](PRODUCT_ACCEPTANCE_MATRIX.md) |
| Software engineer | Architecture, write-path discipline, schema / audit invariants | §6, §7, §11 (engineering checklist) | [M0_M7_PRODUCTIZATION_CLOSEOUT_AUDIT.md](M0_M7_PRODUCTIZATION_CLOSEOUT_AUDIT.md), [backend_ops/README.md](../../backend_ops/README.md), [frontend_ops/README.md](../../frontend_ops/README.md) |
| AI / research reviewer | Truth-type separation, governance posture, where the LLM seam is | §7, §8, §9, §10 | [Productization RFC v0.1](../Supply_Chain_AI_Control_Tower_Productization_RFC_v0_1.md) §6, §15 |
| Professor / evaluator | What is verifiable, what the boundaries are, what the demo proves vs does not | §8, §9, §10, §11 (research checklist) | [M0_M7_PRODUCTIZATION_CLOSEOUT_AUDIT.md](M0_M7_PRODUCTIZATION_CLOSEOUT_AUDIT.md), [PRODUCTIZATION_BOUNDARY.md](PRODUCTIZATION_BOUNDARY.md) |
| Student / classmate | A friendly, non-marketing explanation | §2, §4, §5, §13 | [README_PRODUCT.md](README_PRODUCT.md) |

---

## 4. Product mental model

It is easier to say what this product is **not**, then say what
it is.

It is **not**:

- a chatbot — there is no free-form prompt entry surface;
- a dashboard-only visibility tool — it does not just show
  KPIs, it actually drives a closed decision lifecycle;
- an autonomous agent — every action is operator-driven,
  routed through a policy gate, and human-signed when required.

It **is** a **supervised exception-handling decision system** —
a thin control layer between (a) operational events flowing in
from a supply network, (b) human decisions made by an operator,
and (c) the audit and evidence trail that lets someone else
review what happened and why.

A short analogy:

> **B5** is the **evidence room**.
> **`frontend_ops/`** is the **operations desk**.
> **`backend_ops/`** is the **controlled write path**.
> **PostgreSQL** is the **operations ledger**.
> **Bundles** are the **review package** handed from the desk to
> the evidence room.

These four roles are deliberately separate and never collapse
into each other.

---

## 5. The stockout demo in business language

The first end-to-end demo is **stockout**: a SKU at a warehouse
falls below its reorder point and an SLA is at risk.

In business terms, the operator's loop is:

1. The system surfaces a **stockout candidate**: an inventory
   row that is below its reorder point in the seeded supply
   network. (No real ERP, WMS, or TMS is integrated; the network
   is seeded into Postgres for the demo.)
2. The operator turns the candidate into a tracked **incident**.
3. The system recommends one of a small, bounded set of
   **actions**:
   - **transfer** stock from another warehouse,
   - **expedite** the inbound replenishment,
   - **compensate** the affected customer,
   - or **no action** if the risk is low enough.
4. A **policy gate** decides whether the recommendation can run
   straight away (`AUTO_EXECUTE`) or requires a **human
   approver** (`HUMAN_REQUIRED`). When execution is not
   reachable for a structural reason the route is `BLOCKED`; the
   demo focuses on the supervised paths.
5. If approval is needed, an approver signs an explicit
   decision: approve, override (with rationale), reject, or
   request more info.
6. The action is **simulated** and the simulator records whether
   it succeeded or failed.
7. The operator **records the observed outcome** (cost, delay,
   SLA preserved, status). This is operational evidence — not a
   benchmark answer.
8. The incident is resolved or closed, and the operator
   **exports an evidence bundle** for review.

Nothing in this loop is autonomous and no part of it talks to a
real ERP, WMS, or TMS.

---

## 6. The engineering architecture in plain language

The local stack is five services on a single Docker Compose
network. Each one has a single role and a sharp boundary:

- **`backend_ops/` Operations API (port 8002)** — the **only**
  write path. Every business write (incident, event,
  recommendation, policy decision, human decision, action
  attempt, observed outcome, audit log, evidence export) goes
  through `/ops/...` here.
- **`frontend_ops/` Operator Console (port 3100)** — the
  **write-enabled** UI. It is the surface a human operator
  actually uses.
- **`backend/` B5 BFF (port 8001)** — the **read-only** Evidence
  BFF. Exposes `GET` only. Structurally pinned by a route-scan
  test.
- **`frontend/` B5 Evidence Console (port 3000)** — the
  **read-only** review UI for evidence bundles.
- **PostgreSQL (port 5432)** — the **operations system of
  record**.

Two facts hold across the whole stack:

- **Postgres is the operations store; the bundle is the
  evidence package.** Postgres does not replace the bundle and
  the bundle does not replace Postgres. Bundles are derived
  from Postgres by the deterministic exporter.
- **The B5 Evidence Console never writes.** The B5 frontend does
  not talk to the Operations API. The B5 BFF has no write
  routes.

The M8.0 demo packaging gate added a writable
`./bundles:/app/bundles` mount on the `operations_api`
container so a pure Compose run produces bundles directly on
the host directory the B5 BFF mounts read-only.

```mermaid
flowchart LR
  OP[Operator] --uses--> OC[Operator Console<br/>frontend_ops :3100]
  OC --POST /ops/*--> OPS[Operations API<br/>backend_ops :8002]
  OPS --SQLAlchemy--> PG[(Postgres :5432)]
  OPS --writes bundle dir--> B[(host ./bundles/)]
  B --read-only mount--> BFF[B5 BFF<br/>backend :8001]
  BFF --GET--> EC[B5 Evidence Console<br/>frontend :3000]
  REV[Reviewer] --reads--> EC
```

---

## 7. Decision lifecycle: what gets written when

The lifecycle is intentionally explicit. Every step writes a
typed row, and the rows are not collapsed into each other.

| # | Step | What it means | Why it matters | Don't confuse with |
|---|---|---|---|---|
| 1 | **Incident** | A tracked exception, e.g. a stockout risk for a SKU at a warehouse. | The unit of operator work; everything else hangs off it. | A raw stockout candidate (a detector signal that becomes an incident only after the operator generates it). |
| 2 | **Event** | An append-only entry on the incident's history. | Lets the timeline reconstruct what happened on the incident. | The operator-visible audit log, which spans systems. |
| 3 | **Recommendation / GovernanceTruth** | The deterministic, rules-first decision the system *would* make. | Anchors the governed answer before any human or policy override. | What the human signed, or what actually executed. |
| 4 | **PolicyDecision (route) / EffectiveDecision** | The route the policy gate chose (`AUTO_EXECUTE`, `HUMAN_REQUIRED`, `BLOCKED`) and, when execution proceeds, the decision actually used. | Captures the governance choice and any divergence from `GovernanceTruth`. | The recommendation itself. |
| 5 | **HumanSignedDecision** (when required) | A signed approve / override / reject / request-more-info from a named demo user. | Carries identity and rationale onto the lifecycle. | The recommendation; an override does not rewrite `GovernanceTruth`. |
| 6 | **ActionAttempt** | One simulator-generated row marking `EXECUTED` or `FAILED`. | Records the operational fact that an action ran. | The recommendation (intent) or the outcome (result). |
| 7 | **ObservedOutcome** | What the operator recorded as the actual result (cost, delay, SLA, status). | Operational evidence the demo retains. | `OracleTruth` — it is **not** a benchmark answer. |
| 8 | **AuditLog** | Append-only, DB-trigger-protected event row for every governed transition. | The tamper-resistant timeline. | The per-incident `events` history. |
| 9 | **EvidenceExport** | A row pointing at the deterministic bundle directory written for an incident. | Makes the bundle discoverable and auditable from the DB side. | The bundle itself, which lives on disk. |
| 10 | **B5 read-only review** | The Evidence Console indexes and renders the bundle. | Reviewer can see the evidence without touching the operations store. | A second source of truth — B5 only reads, it does not write. |

---

## 8. Truth and evidence separation

The product carries several distinct ideas that are sometimes
collapsed by other systems. Here, they are not. In accessible
terms:

- **`OracleTruth`** lives **only** in the L1 research benchmark
  under `data/cases/` and is never written by the product
  runtime. It is the hand-curated reference answer for offline
  evaluation.
- **`GovernanceTruth`** is the recommendation-time governed
  output: what the deterministic kernel says the system should
  do.
- **`HumanSignedDecision`** is what an identified human actually
  signed at decision time, with rationale when applicable.
- **`EffectiveDecision`** is what actually proceeded to
  execution. It can differ from `GovernanceTruth`; the
  divergence is itself an auditable footprint.
- **`ObservedOutcome`** is what the operator recorded happened
  after execution. It is operational evidence, not a benchmark
  answer; it never auto-promotes into `OracleTruth`.
- **`AuditLog`** is the append-only timeline of governed
  transitions across the lifecycle.
- **`EvidenceExport`** is the DB pointer to the deterministic
  on-disk bundle that the B5 Evidence Console can review.

A worked illustration without invented numbers: imagine the
recommendation is "transfer from warehouse B." The approver
signs an **override** to "expedite from supplier instead." The
audit row records both: `GovernanceTruth` is still "transfer,"
`HumanSignedDecision` carries the approver's rationale,
`EffectiveDecision` is "expedite," the simulator records an
`ActionAttempt`, and the operator later records the
`ObservedOutcome`. None of those rows overwrite each other.

---

## 9. What the demo proves

The local Compose demo, end-to-end, proves the following:

- A complete **supervised stockout decision lifecycle** runs
  end-to-end on a developer laptop.
- The recommendation kernel is **deterministic and rules-first**;
  the same input produces the same recommendation.
- The **human approval boundary** is real: a `HUMAN_REQUIRED`
  policy decision cannot be auto-executed.
- The **audit trail is append-only**, enforced at the database
  layer.
- The **evidence export** produces a deterministic bundle that
  the B5 read-only Evidence Console actually loads and renders.
- The **product / research boundary holds**: the product runtime
  never reads `data/cases/`, never imports the research
  evaluator, never auto-promotes outcomes into the benchmark.

---

## 10. What the demo does not prove

- **Not a production deployment.** No load balancing, TLS,
  multi-tenant isolation, horizontal scaling, or production
  observability.
- **No real ERP / WMS / TMS integration.** The supply network
  is seeded into Postgres for the demo.
- **No OAuth / SSO.** Identity is a single `X-Demo-User-Email`
  header against a closed three-row user table.
- **No real LLM provider integration.** The recommendation
  kernel is rules-first; no live model call, no API key, no
  vendor SDK runtime requirement.
- **No autonomous agent behavior.** Every action is
  operator-driven through the policy gate.
- **No cloud deployment.** Everything is local Compose.
- **No production-grade compliance or security claim.** Audit
  append-only is enforced at the DB layer; broader compliance
  posture is not in v0.1 scope.

---

## 11. How different reviewers can evaluate it

Short, honest checklists. None of these are exhaustive.

**Product reviewer**

- Is the demo entry point clear from `README_PRODUCT.md`?
- Does the operator path make sense as a real workflow, not a
  toy demo?
- Are the boundaries between recommendation, human decision,
  and outcome obvious?
- Does the Evidence Console actually surface the exported
  bundle?

**Engineering reviewer**

- Does every business write go through `backend_ops/`?
- Is the B5 GET-only invariant pinned by a test? (Yes:
  `backend/tests/test_route_scan_get_only.py`.)
- Is the audit log append-only at the database layer?
- Is the evidence bundle reproducible from Postgres by the
  deterministic exporter?
- Is the Alembic head present and consistent with the closeout
  audit?

**Research reviewer**

- Is `OracleTruth` confined to L1?
- Does the product runtime import or read `data/cases/` or the
  research evaluator? (No — the boundary forbids it.)
- Does any code path auto-promote `ObservedOutcome` into
  benchmark truth? (No.)
- Is the LLM seam separable, with no hidden runtime dependency?

**Business stakeholder**

- Is human approval ever bypassed?
- Is there a single, unambiguous record of who decided what and
  when?
- If something went wrong, can a reviewer reconstruct the full
  story from the bundle alone?

---

## 12. How to read the rest of the M8 package

| File | Status | Role |
|---|---|---|
| [README_PRODUCT.md](README_PRODUCT.md) | M8.1 — present | Concise product entry point |
| PRODUCT_EXPLAINER.md (this file) | M8.1b — present | Multi-audience product explainer |
| `SYSTEM_DESIGN.md` | M8.2 — planned | Deeper engineering design |
| Architecture diagrams | M8.3 — planned | Visual map of the local stack |
| `DEMO_SCRIPT.md` | M8.4 — planned | Narrated walkthrough for a reviewer |
| `LOCAL_RUNBOOK.md` | M8.5 — planned | Exact end-user run instructions |
| Screenshots | M8.6 — planned | Portfolio evidence captures |
| `SAFE_CLAIMS.md` | M8.7 — planned | Canonical allowed / disallowed claims |

Until those land, the authoritative engineering narrative is
[M0_M7_PRODUCTIZATION_CLOSEOUT_AUDIT.md](M0_M7_PRODUCTIZATION_CLOSEOUT_AUDIT.md)
and the operator-facing walkthrough is
[M7_8_DEMO_RUNBOOK.md](M7_8_DEMO_RUNBOOK.md).

---

## 13. Glossary

- **Incident** — a tracked exception (e.g. a stockout risk) on
  which the operator works the lifecycle.
- **Stockout candidate** — a detector-emitted signal that
  inventory is below reorder point; becomes an incident only
  when the operator generates one.
- **Recommendation** — the deterministic, rules-first proposed
  action the system would take.
- **GovernanceTruth** — the recommendation-time governed output
  the system anchors to; not rewritten by overrides.
- **PolicyDecision** — the route the policy gate chose
  (`AUTO_EXECUTE`, `HUMAN_REQUIRED`, `BLOCKED`).
- **HumanSignedDecision** — the operator's signed approve /
  override / reject / request-more-info, with identity and
  rationale.
- **EffectiveDecision** — the decision actually used when
  execution proceeds; may differ from `GovernanceTruth`, and
  the divergence is auditable.
- **ActionAttempt** — a row recording that the simulator ran an
  action and whether it `EXECUTED` or `FAILED`.
- **ObservedOutcome** — the operator-recorded result of the
  action (cost, delay, SLA, status). Operational evidence; not
  benchmark truth.
- **AuditLog** — append-only event row for every governed
  transition; protected by a DB trigger against `UPDATE` /
  `DELETE`.
- **EvidenceExport** — the database row that points at a
  deterministic on-disk bundle for an incident.
- **Bundle** — the on-disk evidence package (metadata +
  per-incident JSON + rendered review and audit reports).
- **B5 Evidence Console** — the read-only `backend/` +
  `frontend/` surface that indexes and reviews bundles.
- **Operations API** — the `backend_ops/` FastAPI service that
  is the only write path.
- **Operator Console** — the `frontend_ops/` Next.js app the
  operator uses to drive the lifecycle.
- **L1 research core** — the frozen research assets under
  `data/cases/`, `evaluation.py`, and `action_code_mapper.py`.
  The product runtime never reads them.
- **OracleTruth** — the hand-curated benchmark answer that
  lives only in L1. Never produced or written by the product.
