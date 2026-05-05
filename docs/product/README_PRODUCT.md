# Supply Chain AI Control Tower

*Governed AI for supply-chain exception handling.*

---

## 1. Executive summary

The Supply Chain AI Control Tower is a supervised decision system
for supply-chain exception handling: a human operator works an
incident queue, reviews a deterministic, rules-first
recommendation, signs a decision when the policy gate requires
one, executes a simulated remediation action, records the
observed outcome, and exports an evidence bundle that a
read-only Evidence Console can review. The first end-to-end
demo path is **stockout**.

This repository ships a **portfolio-grade, locally runnable
product demo**, not a production deployment. Every business
write goes through a single, audited Operations API; every
operator-visible step lands in an append-only audit trail and
can be re-derived from Postgres into a deterministic evidence
bundle.

---

## 2. What this system is

- An **incident queue and operator decision workspace** for
  supervised exception handling, not a free-form chat surface.
- A **rules-first, governed recommendation path**. The
  recommendation kernel is deterministic; an LLM provider is an
  optional, currently unused seam.
- A **policy gate with human approval / override**. Decisions
  routed to `HUMAN_REQUIRED` cannot be auto-executed.
- A **simulated action executor and observed-outcome recorder**.
  Actions and outcomes are recorded as separate, typed rows.
- An **append-only audit trail**. The database itself rejects
  `UPDATE` and `DELETE` on `audit_logs`.
- An **evidence exporter** that produces deterministic on-disk
  bundles consumable by the existing B5 read-only Evidence
  Console.
- A **configurable-twin stockout demo network** (suppliers,
  warehouses, carriers, customer zones, inventory) seeded into
  Postgres for the demo walkthrough.

---

## 3. What this system is not

- **Not a chatbot-first product.** The entry point is the
  incident queue; there is no free-form prompt UI.
- **Not a generic BI dashboard.** It is a supervised decision
  system around a closed lifecycle.
- **Not an autonomous agent.** Every action is operator-driven
  through a policy gate.
- **Not a production deployment.** No load balancer, no TLS
  termination, no multi-tenant isolation, no horizontal
  scaling, no production-grade observability.
- **No real ERP / WMS / TMS integration.** Inventory, suppliers,
  carriers, warehouses, and the candidate detector all run off
  a seeded `net_demo_stockout` network in Postgres.
- **No OAuth / SSO.** Demo identity is a single
  `X-Demo-User-Email` header against a closed three-row user
  table.
- **No real LLM provider, API key, or vendor SDK runtime
  requirement.** The recommendation kernel is rules-first; no
  live model call is made by the local demo stack.
- **No cloud deployment claim.** Everything in this repo is a
  local Compose stack on a developer laptop.
- **`ObservedOutcome` is operational evidence — never
  `OracleTruth`.** Recorded outcomes do not auto-promote into
  the research benchmark.

---

## 4. Demo story (stockout walkthrough)

1. Open the **Operator Console** and pick a demo user.
2. Open the **Stockout candidates** panel for the seeded
   `net_demo_stockout` network and pick a below-reorder-point
   row.
3. **Generate a stockout incident** from that candidate.
4. **Run the recommendation.** The policy gate routes it to
   `AUTO_EXECUTE`, `HUMAN_REQUIRED`, or `BLOCKED`. The supervised
   product story runs through `AUTO_EXECUTE` or `HUMAN_REQUIRED`;
   `BLOCKED` is an implementation-level route/state for cases
   where execution is not reachable and is not exercised by the
   main demo.
5. If routing is `HUMAN_REQUIRED`, switch to the approver
   identity and **sign a human decision** (approve / override /
   reject / request more info).
6. **Execute the action.** A deterministic simulator records
   `EXECUTED` or `FAILED` on the action attempt.
7. **Record the observed outcome** (cost, delay, SLA, status).
8. **Resolve / close** the incident.
9. **Export the evidence bundle.** The exporter writes a
   deterministic directory under the host's `./bundles/` path.
10. Open the **B5 Evidence Console** and review the exported
    bundle (metadata, per-incident JSON, rendered review and
    audit reports).

The full operator-facing walkthrough is in
[M7_8_DEMO_RUNBOOK.md](M7_8_DEMO_RUNBOOK.md).

---

## 5. Local architecture snapshot

The local stack is five services on a single Docker Compose
network:

| Service             | Port | App / role                               | Verbs |
|---------------------|-----:|------------------------------------------|-------|
| `postgres`          | 5432 | Operations system of record              | —     |
| `operations_api`    | 8002 | `backend_ops/` — Operations API (`/ops`) | GET + POST |
| `operator_console`  | 3100 | `frontend_ops/` — Operator Console       | UI    |
| `backend`           | 8001 | `backend/` — B5 BFF (`/healthz`, `/bundles*`) | GET only |
| `frontend`          | 3000 | `frontend/` — B5 Evidence Console UI     | UI    |

Two non-negotiable splits hold across the stack:

- **`backend_ops/` is the only write path.** Every business
  write flows through `/ops/...` on port 8002.
- **`backend/` + `frontend/` stay read-only.** The B5 BFF
  exposes only `GET` routes and is structurally pinned by
  [`backend/tests/test_route_scan_get_only.py`](../../backend/tests/test_route_scan_get_only.py).
  The B5 frontend never talks to the Operations API.
- **Postgres is the operations store; the bundle is the
  evidence package.** Postgres does not replace the bundle and
  the bundle does not replace Postgres. Bundles are
  regeneratable from Postgres via the deterministic exporter.

The M8.0 packaging readiness gate added a writable
`./bundles:/app/bundles` mount on the `operations_api` service
so a pure Compose run produces bundles directly on the host
path the B5 BFF mounts read-only — the Evidence Console sees
exported product bundles without any copy-out step.

```mermaid
flowchart LR
  OC[Operator Console<br/>frontend_ops :3100] --POST /ops/*--> OPS[Operations API<br/>backend_ops :8002]
  OPS --SQLAlchemy--> PG[(Postgres :5432)]
  OPS --writes bundle dir--> B[(host ./bundles/)]
  B --read-only mount--> BFF[B5 BFF<br/>backend :8001]
  BFF --GET--> EC[B5 Evidence Console<br/>frontend :3000]
```

---

## 6. Quick local run

```bash
# 1. Bring up the stack.
docker compose up --build

# 2. Apply migrations from the host.
export OPS_DATABASE_URL='postgresql+psycopg://control_tower:control_tower@localhost:5432/control_tower'
alembic -c backend_ops/alembic.ini upgrade head

# 3. Seed the demo data.
python3 -m backend_ops.scripts.seed_demo
```

URLs once the stack reports healthy:

| Surface                        | URL                                  |
|--------------------------------|--------------------------------------|
| Operator Console               | http://localhost:3100                |
| B5 Evidence Console            | http://localhost:3000                |
| Operations API health          | http://localhost:8002/ops/health     |
| B5 BFF health                  | http://localhost:8001/healthz        |

This is the short path. The full operator runbook today lives
in [M7_8_DEMO_RUNBOOK.md](M7_8_DEMO_RUNBOOK.md); the
consolidated end-user `LOCAL_RUNBOOK.md` will land in M8.5.

---

## 7. Evidence and audit model

The system carries distinct truth, decision, audit, and
evidence records that are deliberately not collapsed into each
other (see RFC §6 and
[PRODUCTIZATION_BOUNDARY.md](PRODUCTIZATION_BOUNDARY.md) §2.5,
§2.7):

| Concept                | What it records                                                                 |
|------------------------|---------------------------------------------------------------------------------|
| **GovernanceTruth**    | The deterministic, rules-first decision the system *would* make.                |
| **HumanSignedDecision**| The operator's signed approval, override, rejection, or request for more info.  |
| **EffectiveDecision**  | The decision actually used when execution proceeds. May differ from GovernanceTruth; the divergence is itself auditable. |
| **ObservedOutcome**    | The recorded operational result of executing the action. Not `OracleTruth`.     |
| **AuditLog**           | The append-only event log capturing every governed transition.                  |
| **EvidenceExport**     | The deterministic on-disk bundle derived from Postgres for read-only review.    |

Two invariants follow directly:

- An override **never rewrites** `GovernanceTruth`.
- `ObservedOutcome` **never becomes** `OracleTruth` automatically.

---

## 8. Engineering posture

- **Backend:** FastAPI (Operations API in `backend_ops/`),
  Pydantic v2 schemas with `extra="forbid"`, SQLAlchemy 2.0
  typed declarative models, Alembic migrations.
- **Operator UI:** Next.js (`frontend_ops/`), typed API client
  mirroring closed Pydantic shapes, demo-user switcher driving
  the `X-Demo-User-Email` header.
- **B5 Evidence Console:** Next.js (`frontend/`) + FastAPI BFF
  (`backend/`), strictly GET-only.
- **Database:** PostgreSQL 16, append-only `audit_logs`
  enforced by a DB trigger.
- **Recommendation kernel:** deterministic, rules-first; no
  live LLM provider integration, no API key, no SDK runtime
  requirement.
- **Tests pin the boundary.** A B5 GET-only route scan, the M7
  evidence-bundle writer / endpoint suites, and B5 read-side
  compatibility tests run from the repo root.

---

## 9. Current verified status

- **M0 – M7 productization backbone is complete for the v0.1
  local demo.** See
  [M0_M7_PRODUCTIZATION_CLOSEOUT_AUDIT.md](M0_M7_PRODUCTIZATION_CLOSEOUT_AUDIT.md).
- **M8.0 demo packaging readiness gate landed.** Pure Compose
  now produces evidence bundles visible to the B5 Evidence
  Console; the B5 backend's bundle mount stays read-only.
- **Alembic head:** `0013_evidence_exports`.
- **`/ops` route surface:** **22 entries**, **GET 12 / POST
  10**, no `PUT` / `PATCH` / `DELETE`.
- **B5 GET-only route scan:** passing.
- **M7.9 optional DB role / grant hardening:** explicitly
  deferred — see
  [M7_9_DB_ROLE_GRANT_HARDENING_DECISION.md](M7_9_DB_ROLE_GRANT_HARDENING_DECISION.md).

---

## 10. Documentation map

Existing docs:

- Productization RFC v0.1 —
  [Supply_Chain_AI_Control_Tower_Productization_RFC_v0_1.md](../Supply_Chain_AI_Control_Tower_Productization_RFC_v0_1.md)
- Roadmap v1.1 —
  [PRODUCTIZATION_ROADMAP_v1_1.md](../PRODUCTIZATION_ROADMAP_v1_1.md)
- Acceptance Matrix —
  [PRODUCT_ACCEPTANCE_MATRIX.md](PRODUCT_ACCEPTANCE_MATRIX.md)
- Productization Boundary —
  [PRODUCTIZATION_BOUNDARY.md](PRODUCTIZATION_BOUNDARY.md)
- M0 – M7 Closeout Audit —
  [M0_M7_PRODUCTIZATION_CLOSEOUT_AUDIT.md](M0_M7_PRODUCTIZATION_CLOSEOUT_AUDIT.md)
- M7.8 End-to-End Demo Runbook —
  [M7_8_DEMO_RUNBOOK.md](M7_8_DEMO_RUNBOOK.md)
- M7.9 DB Role / Grant Hardening Decision —
  [M7_9_DB_ROLE_GRANT_HARDENING_DECISION.md](M7_9_DB_ROLE_GRANT_HARDENING_DECISION.md)
- Component READMEs —
  [backend_ops/README.md](../../backend_ops/README.md),
  [frontend_ops/README.md](../../frontend_ops/README.md),
  [frontend/README.md](../../frontend/README.md)

Planned M8 docs (not yet created):

- `PRODUCT_EXPLAINER.md` (M8.1b) — multi-audience product
  explainer companion to this README.
- `SYSTEM_DESIGN.md` (M8.2) — consolidated engineering system
  design.
- Architecture diagrams (M8.3) — visual map of the local
  stack.
- `DEMO_SCRIPT.md` (M8.4) — narrated demo script for
  reviewers.
- `LOCAL_RUNBOOK.md` (M8.5) — consolidated end-user local
  runbook.
- Screenshots (M8.6) — portfolio evidence captures.
- `SAFE_CLAIMS.md` (M8.7) — the canonical allowed / disallowed
  claims sheet.

---

## 11. Safe claims

**Allowed:**

- Local, supervised, governed exception-handling decision
  system, runnable end-to-end on a developer laptop via
  Compose.
- Append-only audit and deterministic evidence export with
  read-only review through an existing Evidence Console.
- Rules-first, deterministic recommendation kernel; LLM
  provider is an optional seam, currently unused at runtime.
- Closed lifecycle around incidents, recommendations, policy
  decisions, human decisions, action attempts, observed
  outcomes, audit logs, and evidence exports.

**Not claimed (and must not be):**

- Production deployment, cloud deployment, or
  production-grade compliance / security posture.
- Real ERP / WMS / TMS integration; real OAuth / SSO; real
  LLM provider integration; autonomous agent behavior;
  chatbot-first product.
- That `ObservedOutcome` becomes `OracleTruth`.
- That the bundle replaces Postgres or that Postgres replaces
  the bundle.
