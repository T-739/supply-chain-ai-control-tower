# Supply Chain AI Control Tower Productization RFC v0.1

**Status:** Draft for productization planning  
**Primary goal:** Industrial product prototype  
**Primary user:** Enterprise operations manager in logistics / e-commerce fulfillment  
**Current base:** Supply Chain Twin / D3 Path C / B1-B5  
**Target form:** Local runnable portfolio-grade product demo first, not public deployment yet  
**Strategic positioning:** Governed AI Control Tower for Supply-Chain Exception Handling

---

## 0. Executive Summary

The current system is no longer only a course demo. It is a research-grade, supervised AI decision system with a strong architecture: truth boundary, dual-track truth, additive extensions, deterministic replay, bundle-based evidence, and a read-only B5 evidence surface.

The productization goal is not to turn the existing B5 surface into a live operations platform. B5 should remain a read-only Evidence Console. The product path should add a separate production-oriented path, called **Path P / Production Event Path**, plus a new write-enabled **Operations API** and a new **Operator Console** for enterprise operations managers.

The target product story is:

> Event comes in -> system produces governed recommendation -> policy gate decides auto-execute or human-required -> human approves / rejects / overrides -> action is executed or simulated -> observed outcome is recorded -> audit trail is complete -> evidence bundle can be exported and reviewed in B5.

The industrial product should be positioned as:

> **A governed AI control layer for supply-chain exception handling.**  
> It helps operations teams detect, review, approve, execute, and audit exception decisions, while structurally preventing LLM reasoning from overwriting governance, policy, or evaluation truth.

---

## 1. Background: Current Assets

The existing system already contains several valuable assets that should not be thrown away conceptually, even if some code is later reorganized or rewritten.

### 1.1 Frozen Research Core / L1

The research core includes `data/cases/*.json`, `evaluation.py`, and `action_code_mapper.py`. It acts as an oracle-backed benchmark and fixed evaluation ruler. In the productized system, this layer should become a regression sidecar and model QA benchmark, not production truth.

### 1.2 Path B Runtime

Path B provides the event-driven semi-autonomous loop: an event patches the supply-chain twin state, passes through operations / cost / governance / policy gate, and then either auto-executes or requires human approval.

### 1.3 Path C Overlay

Path C wraps Path B raw output instead of mutating it. The core principle is:

- Path B raw event result remains preserved.
- Path C adds session-level overlay records.
- `GovernanceTruthRef` and `EffectiveDecisionRef` are stored side by side.
- Adaptive policy can affect effective decision, but cannot rewrite governance truth.

### 1.4 B1-B4 Extensions

B1-B4 provide optional branch capabilities: replan, event correlation, cumulative memory, and agent-visible memory experiment. For productization, these should not be expanded first. They should be preserved as reference assets and selectively integrated only after the product backbone exists.

### 1.5 B5 Evidence Surface

B5 is the current read-only fullstack surface. It consumes bundle artifacts and renders Overview, Session Runtime, Compare Lab, Advanced Lenses, and Legacy V2. Its value is that it is GET-only, artifact-driven, and does not recompute or mutate underlying evidence.

This boundary must be preserved.

---

## 2. Product Goal

### 2.1 Primary Goal

Build a local runnable industrial product prototype for logistics / e-commerce supply-chain exception handling.

The prototype should serve enterprise operations managers first, not researchers first. Research logic remains valuable, but it moves into the background as audit, evaluation, governance, and regression infrastructure.

### 2.2 What the Product Should Demonstrate

The product demo should demonstrate:

1. Ops manager can see a live exception / incident queue.
2. Each incident has governed AI recommendation and evidence.
3. Policy gate routes cases into auto-execute or human-required.
4. Human approval / rejection / override is signed and stored.
5. Simulated action execution and observed outcome are recorded.
6. Every write creates an audit log.
7. Completed incidents can be exported into evidence bundles.
8. Existing B5 can review exported evidence without becoming a write surface.

---

## 3. Product Positioning

### 3.1 Product Name

Working name:

**Supply Chain AI Control Tower**

### 3.2 Tagline

**Governed AI for supply-chain exception handling**

### 3.3 One-liner

A supervised AI decision layer that helps logistics and e-commerce operations teams handle fulfillment exceptions with auditable recommendations, human approval, and replayable evidence.

### 3.4 What It Is

- A governed AI operations console
- A decision workspace for supply-chain exceptions
- A human-supervised automation layer
- A configurable supply-chain twin sandbox
- An audit and evidence system

### 3.5 What It Is Not

- Not a chatbot
- Not a generic dashboard
- Not an autonomous AI agent
- Not an ERP replacement
- Not a full WMS / TMS / OMS
- Not a system where LLMs directly execute business actions
- Not a system that automatically turns production outcomes into benchmark oracle truth

### 3.6 Core Differentiation

Most AI supply-chain products focus on visibility dashboards, chatbot assistants, or autonomous-agent claims. This product differentiates itself by separating:

- model recommendation
- governance truth
- policy routing
- human signed decision
- execution attempt
- observed outcome
- audit evidence

This separation is the product moat.

---

## 4. Strategic Decisions

### D1. B5 remains GET-only

B5 must remain an Evidence Console. It must not receive POST / PUT / PATCH / DELETE routes. It must not execute runtime, mutate artifacts, recompute compare math, or write human decisions.

### D2. Add a separate Operations API

A new write-enabled backend should be created beside B5, not inside B5.

Recommended conceptual layout:

```text
apps/
  evidence_bff/          # existing B5 FastAPI BFF, GET-only
  evidence_console/      # existing B5 frontend
  operations_api/        # new write-enabled FastAPI service
  operator_console/      # new operations-facing frontend
packages/
  decision_kernel/       # shared reasoning/runtime/domain logic
  schemas/               # shared contracts
  connectors/            # CSV / webhook / mock adapters
  evidence_exporter/     # production-to-bundle exporter
```

If keeping the current repo structure initially, use a lighter version:

```text
backend/                 # existing B5 evidence BFF, remains GET-only
frontend/                # existing B5 evidence console
backend_ops/             # new operations API
frontend_ops/            # new operator console
shared/                  # shared schema / kernel helpers
```

### D3. Add Path P / Production Event Path

Path P is the product path. It receives real or semi-real operational events, records decisions and outcomes in a database, and exports evidence bundles for B5 review.

Path P must not write into L1 oracle truth.

### D4. PostgreSQL complements bundle artifacts

Postgres should become the operational source of record. Bundles should remain evidence packages.

- **Postgres** = live operational data, incidents, decisions, actions, outcomes, audit logs.
- **Bundle** = reviewable evidence package for B5, audit, demo, and model governance.

Do not replace bundles with the database.

### D5. Configurable twin before real ERP integration

Real ERP / WMS / TMS integrations are too expensive and too early. The next practical step is a configurable demo twin with manual forms, CSV upload, JSON import, and mock webhooks.

---

## 5. Three System Paths

### 5.1 Path A: Benchmark / Research Path

**Purpose:** fixed benchmark and regression testing  
**Input:** hand-labeled case JSON  
**Output:** regret, override metrics, calibration metrics  
**Truth source:** oracle labels in L1  
**Product role:** model QA / prompt regression / provider comparison

Rules:

- Path A cannot read production DB.
- Path A cannot be mutated by Path P.
- New production cases can only become benchmark cases through explicit human curation.

### 5.2 Path B/C: Controlled Runtime / Evidence Path

**Purpose:** deterministic simulation, compare, demo, evidence generation  
**Input:** synthetic event streams, harness configs  
**Output:** `SessionArtifact`, `compare_report`, `thesis_report`, bundle  
**Truth source:** Path B raw + Path C overlay  
**Product role:** staging lab / simulation lab / model governance lab

Rules:

- Path B raw event result remains preserved.
- Path C overlay remains additive.
- B1-B4 remain opt-in extensions.

### 5.3 Path P: Production Event Path

**Purpose:** real or configurable business operations  
**Input:** CSV upload, webhook, mock ERP/WMS/TMS, manual incident creation  
**Output:** `Incident`, `Recommendation`, `HumanSignedDecision`, `ActionAttempt`, `ObservedOutcome`, `AuditLog`  
**Truth source:** signed human decision + observed execution outcome  
**Product role:** main product runtime

Rules:

- Path P may use the shared reasoning kernel.
- Path P must not write into L1.
- Path P may export review bundles for B5.
- Path P records production evidence, not oracle truth.

---

## 6. Five Truth / Record Types

The product must avoid collapsing different meanings of truth.

### 6.1 OracleTruth

Comes from L1 benchmark cases. Used only for benchmark evaluation and regression testing.

```text
OracleTruth = hand-labeled benchmark answer
```

It should never be generated automatically by production runtime.

### 6.2 GovernanceTruth

What the governance layer recommended at the time.

```text
GovernanceTruthRef:
  risk_level
  recommended_candidate_type
  recommended_action
  governance_version
  evidence_refs
```

Adaptive policy, human decisions, and UI must not rewrite this.

### 6.3 EffectiveDecision

What the system actually routed or executed.

```text
EffectiveDecisionRef:
  effective_risk
  final_route
  action_taken
  execution_status
  policy_source
```

This may differ from GovernanceTruth. The divergence is an auditable footprint.

### 6.4 HumanSignedDecision

What the human operator approved, rejected, or overrode.

```text
HumanSignedDecision:
  decision_id
  incident_id
  user_id
  role
  decision_type: APPROVE | REJECT | OVERRIDE | REQUEST_MORE_INFO
  selected_action
  rationale
  signed_at
```

This is the core of the Decision Workspace.

### 6.5 ObservedOutcome

What happened after execution.

```text
ObservedOutcome:
  outcome_id
  incident_id
  action_attempt_id
  cost_actual
  sla_preserved
  delay_hours
  customer_impact
  status
  recorded_at
```

ObservedOutcome can inform memory and future learning, but it is not automatically OracleTruth.

---

## 7. User Personas

### 7.1 Primary Persona: Ops Manager

Works in logistics or e-commerce fulfillment.

Needs:

- know which exceptions matter now
- understand cost / SLA / customer risk
- approve or override recommendations quickly
- justify decisions later
- see whether actions worked

### 7.2 Secondary Persona: Operations Analyst

Needs:

- inspect repeated patterns
- compare policy performance
- review exception types
- export evidence for post-mortem

### 7.3 Secondary Persona: AI / Governance Admin

Needs:

- inspect model behavior
- compare prompt / policy versions
- review audit trail
- check whether automation is calibrated

### 7.4 Non-primary Persona: Researcher / PhD Reviewer

Important later, but not the primary product user for this RFC.

---

## 8. Product Surfaces

### 8.1 Operator Console

This is the new main product UI.

Pages:

1. **Live Incident Queue**
   - open incidents
   - severity
   - SLA countdown
   - recommended route
   - human-required flag

2. **Incident Detail**
   - event context
   - affected warehouse / carrier / customer zone
   - current TwinState snapshot
   - AI recommendation
   - governance risk
   - policy route
   - evidence panel

3. **Decision Workspace**
   - approve
   - reject
   - override
   - request more information
   - add rationale
   - sign decision

4. **Action Monitor**
   - action submitted
   - action attempted
   - execution status
   - observed outcome
   - SLA result

5. **Audit Timeline**
   - event received
   - recommendation generated
   - policy gate result
   - human decision
   - action attempt
   - outcome recorded
   - bundle exported

### 8.2 Governance Console

Can be limited in v0.1, but should be planned.

Pages:

1. Policy settings
2. Model / retrieval configuration
3. Prompt version registry
4. Autonomy calibration dashboard
5. Experiment results
6. Bundle export index

### 8.3 Evidence Console

This is current B5.

Keep:

- Overview
- Session Runtime
- Compare Lab
- Advanced Lenses
- Legacy V2

Do not turn Evidence Console into a runtime app.

---

## 9. Target Architecture

### 9.1 Local Architecture

```text
                ┌──────────────────────────────┐
                │        Operator Console       │
                │ incident queue / approval UI  │
                └──────────────┬───────────────┘
                               │
                               ▼
┌────────────────────────────────────────────────────────┐
│                  Operations API                         │
│ POST events · POST decisions · POST actions · GET audit  │
└──────────────┬───────────────────────┬─────────────────┘
               │                       │
               ▼                       ▼
      ┌────────────────┐       ┌──────────────────┐
      │  Postgres DB   │       │ Decision Kernel   │
      │ incidents etc. │       │ agents/policy/RAG │
      └───────┬────────┘       └──────────────────┘
              │
              ▼
      ┌────────────────┐
      │ Evidence Export │
      │ DB -> bundle    │
      └───────┬────────┘
              │
              ▼
┌────────────────────────────────────────────────────────┐
│               bundles/{bundle_id}/                      │
│ metadata · sessions · compare · review/audit reports     │
└──────────────┬─────────────────────────────────────────┘
               │
               ▼
┌────────────────────────────────────────────────────────┐
│          Evidence BFF / B5 GET-only                     │
│          read bundle only                               │
└──────────────┬─────────────────────────────────────────┘
               │
               ▼
┌────────────────────────────────────────────────────────┐
│          Evidence Console / B5 frontend                 │
│          read-only review / audit / compare             │
└────────────────────────────────────────────────────────┘
```

### 9.2 Shared Kernel Principle

Share domain logic, not API responsibilities.

The product can share:

- action types
- event schemas where appropriate
- TwinState concepts
- operations / cost / governance reasoning logic
- policy gate logic
- RAG retrieval utilities

The product must not share:

- B5 write routes, because B5 has none
- L1 oracle evaluation as production truth
- thesis wording as product UX
- showcase bundles as production data

---

## 10. Data Model Draft

### 10.1 Core Identity Tables

```text
organizations
users
roles
```

For local demo, auth can start with seeded users and role labels. Full OAuth / SSO is not required for v0.1.

### 10.2 Configurable Twin Tables

```text
supply_networks
suppliers
warehouses
carriers
customer_zones
cost_policies
sla_policies
```

### 10.3 Operations Tables

```text
incidents
events
recommendations
policy_decisions
human_decisions
action_attempts
observed_outcomes
audit_logs
evidence_exports
```

### 10.4 Minimal Field Drafts

#### incidents

```text
id
organization_id
network_id
title
incident_type
severity
status: OPEN | WAITING_HUMAN | ACTION_SUBMITTED | RESOLVED | CLOSED
created_at
updated_at
sla_deadline_at
```

#### events

```text
id
incident_id
event_type
source_type: CSV | WEBHOOK | MANUAL | MOCK_CONNECTOR
payload_json
received_at
```

#### recommendations

```text
id
incident_id
governance_truth_json
operations_output_json
cost_output_json
retrieval_evidence_json
model_version
policy_version
created_at
```

#### policy_decisions

```text
id
incident_id
route: AUTO_EXECUTE | HUMAN_REQUIRED
risk_level
reason_code
policy_version
created_at
```

#### human_decisions

```text
id
incident_id
user_id
decision_type: APPROVE | REJECT | OVERRIDE | REQUEST_MORE_INFO
selected_action_type
rationale
signed_at
```

#### action_attempts

```text
id
incident_id
action_type: EXPEDITE | TRANSFER | COMPENSATE | NO_ACTION
status: PENDING | EXECUTED | FAILED | CANCELLED
request_payload_json
response_payload_json
created_at
completed_at
```

#### observed_outcomes

```text
id
incident_id
action_attempt_id
cost_actual
sla_preserved
delay_hours
customer_impact
outcome_status
recorded_at
```

#### audit_logs

```text
id
incident_id
actor_type: SYSTEM | USER | CONNECTOR
actor_id
event_name
before_json
after_json
created_at
```

#### evidence_exports

```text
id
incident_id
bundle_id
export_status
bundle_path
created_at
```

---

## 11. API Boundary

### 11.1 Evidence BFF: Current B5, GET-only

Allowed examples:

```http
GET /api/health
GET /api/bundles
GET /api/bundles/{bundle_id}
GET /api/bundles/{bundle_id}/sessions/{tag}
```

Forbidden:

```http
POST /api/*
PUT /api/*
PATCH /api/*
DELETE /api/*
```

### 11.2 Operations API: New Write-enabled Service

Allowed examples:

```http
GET  /ops/health

POST /ops/networks
GET  /ops/networks
GET  /ops/networks/{network_id}

POST /ops/incidents
GET  /ops/incidents
GET  /ops/incidents/{incident_id}

POST /ops/incidents/{incident_id}/run-recommendation
POST /ops/incidents/{incident_id}/human-decision
POST /ops/incidents/{incident_id}/execute-action
POST /ops/incidents/{incident_id}/record-outcome

GET  /ops/incidents/{incident_id}/audit
POST /ops/incidents/{incident_id}/export-bundle
```

### 11.3 Important Rule

Operations API can create bundles, but it must not become B5. It writes operational records and exports evidence. B5 reads exported evidence.

---

## 12. Configurable Twin

### 12.1 Why Configurable Twin Comes Before ERP

Real ERP / WMS / TMS integrations are expensive and not necessary for the first local product demo. A configurable twin gives a realistic enterprise sandbox without connector complexity.

### 12.2 User-configurable Objects

- suppliers
- warehouses
- carriers
- customer zones
- inventory
- carrier capacity
- SLA policy
- cost policy
- action policy

### 12.3 Input Methods for v0.1

1. Manual form creation
2. CSV upload
3. JSON import
4. Mock webhook

### 12.4 Example CSV Inputs

```text
suppliers.csv
warehouses.csv
carriers.csv
customer_zones.csv
inventory.csv
orders.csv
events.csv
```

---

## 13. LLM and RAG Policy

### 13.1 Allowed Model Responsibilities

Generative AI is allowed in:

- operations recommendation
- governance explanation
- human review assistant later
- explainability narrator later

Generative AI is not allowed to:

- define oracle truth
- directly change execution state
- bypass policy gate
- rewrite bundle facts
- recompute compare math
- silently modify audit log

### 13.2 v0.1 Runtime Mode

For local portfolio demo:

- default mode: deterministic rules
- optional mode: LLM provider if API key exists
- fallback: rules mode
- every LLM call should record model, prompt version, token estimate, and latency if available

### 13.3 Prompt Versioning

Prompt should be treated like product code.

Minimum fields:

```text
prompt_id
prompt_version
target_agent
created_at
change_note
regression_status
```

Path A benchmark can later be used as prompt regression test.

---

## 14. Evidence Export

### 14.1 Why Export Exists

Operations DB is the live system of record. Bundle is the review package.

### 14.2 Export Types

v0.1 should support at least:

1. single incident bundle
2. demo session bundle
3. policy experiment bundle later
4. showcase bundle later

### 14.3 Export Contents

A production evidence bundle may contain:

```text
metadata.json
incidents/{incident_id}/incident.json
incidents/{incident_id}/audit_log.json
incidents/{incident_id}/recommendation.json
incidents/{incident_id}/human_decision.json
incidents/{incident_id}/observed_outcome.json
sessions/{tag}/session_artifact.json
compare_report.json
review_report.md
```

In product mode, `thesis_report.md` may eventually be supplemented with:

```text
review_report.md
audit_report.md
decision_quality_report.md
```

---

## 15. Testing Strategy

### 15.1 Preserve Existing Tests

Do not weaken:

- GET-only B5 route scan
- schema registry tests
- Path C import topology tests
- replay byte-identical tests
- B4 isolation tests
- frontend hydration tests

### 15.2 New Operations API Tests

Add:

```text
test_ops_api_incident_creation.py
test_ops_api_human_decision_write.py
test_ops_api_audit_log_append_only.py
test_ops_api_no_l1_write.py
test_ops_api_export_bundle.py
test_ops_api_policy_gate_required.py
```

### 15.3 Product Invariant Tests

Must test:

1. A human decision always writes an audit log.
2. An override never rewrites GovernanceTruth.
3. ObservedOutcome never becomes OracleTruth automatically.
4. Operations API cannot write into `data/cases`.
5. Evidence BFF remains GET-only.
6. Exported bundle is readable by B5.

---

## 16. Local Demo Requirements

### 16.1 Local Command

Ideal final local command:

```bash
docker compose up --build
```

Services:

```text
postgres
operations_api
operator_console
evidence_bff
evidence_console
```

Optional later:

```text
redis
worker
otel_collector
```

Do not add Redis / worker / OpenTelemetry until needed.

### 16.2 Seed Demo

The local demo should include:

- seeded organization
- seeded users:
  - ops_manager@example.com
  - approver@example.com
  - admin@example.com
- seeded configurable network
- 5-10 sample incidents
- 1 full incident walkthrough
- 1 exported bundle viewable in B5

### 16.3 Demo Script

1. Open Operator Console.
2. See live exception queue.
3. Open one high-risk carrier delay incident.
4. View recommendation and evidence.
5. Policy route says HUMAN_REQUIRED.
6. Approve or override with rationale.
7. Execute action.
8. Record outcome.
9. See audit timeline.
10. Export evidence bundle.
11. Open B5 Evidence Console.
12. Review event evidence / compare / audit report.

---

## 17. Technology Choices

### 17.1 Backend

Recommended:

```text
FastAPI
Pydantic v2
SQLAlchemy 2.0 or SQLModel
Alembic
PostgreSQL
pytest
```

Reason:

- aligns with existing Python/FastAPI system
- Pydantic supports schema discipline
- PostgreSQL looks credible for enterprise productization
- Alembic is standard migration tooling

### 17.2 Frontend

Recommended:

```text
Next.js
TypeScript
Tailwind
TanStack Query / React Query
Zod
```

Reason:

- current B5 already uses Next.js
- TypeScript is portfolio-friendly
- query library fits incident queue and API state
- Zod can mirror backend schema expectations

### 17.3 Local Infra

```text
Docker Compose
PostgreSQL
optional Redis later
optional OpenTelemetry later
```

---

## 18. Migration Strategy

### 18.1 Do Not Big-Bang Rewrite Everything

Even if code can be thrown away, the conceptual assets should be preserved.

| Layer | Strategy |
|---|---|
| L1 research core | Preserve |
| Path B/C runtime logic | Extract useful kernel or copy selectively |
| B1-B4 branches | Preserve as reference; do not expand now |
| B5 Evidence Console | Preserve |
| New Operations API | Build fresh |
| New Operator Console | Build fresh |
| Configurable Twin | Build fresh but reuse TwinState concepts |
| Bundle export | Extend from existing bundler idea |

### 18.2 Shared Kernel Extraction

Create a shared package:

```text
packages/decision_kernel/
```

It should expose:

```text
run_recommendation(input_context) -> RecommendationResult
run_policy_gate(governance_truth) -> PolicyDecision
build_governance_truth(...)
build_effective_decision(...)
```

It should not expose:

```text
write_oracle_truth()
mutate_b5_bundle()
bypass_policy_gate()
```

---

## 19. Productization Milestones

No calendar estimates are attached in this RFC. Milestones are ordered by dependency.

### Milestone 0: Architecture Freeze

Deliverables:

- RFC accepted
- target architecture diagram
- data model draft accepted
- B5 preservation rule accepted
- Operations API boundary accepted

### Milestone 1: Local Infrastructure

Deliverables:

- docker compose local bring-up
- Postgres running
- Operations API health route
- migrations working
- seeded demo data

### Milestone 2: Incident Store

Deliverables:

- create incident
- list incidents
- incident detail
- append audit log
- status transition

### Milestone 3: Recommendation Run

Deliverables:

- incident -> recommendation
- GovernanceTruth saved
- PolicyDecision saved
- retrieval evidence saved
- no human decision yet

### Milestone 4: Human Decision Workspace

Deliverables:

- operator can approve / reject / override
- human decision signed and stored
- audit log updated
- GovernanceTruth remains immutable

### Milestone 5: Action + Outcome

Deliverables:

- execute simulated action
- record ActionAttempt
- record ObservedOutcome
- close incident
- audit timeline complete

### Milestone 6: Configurable Twin

Deliverables:

- create network
- upload CSV
- generate incidents from network
- run recommendation using configured suppliers / warehouses / carriers / zones

### Milestone 7: Evidence Export to B5

Deliverables:

- export incident/session evidence to bundle
- B5 can read exported bundle
- existing B5 remains GET-only
- bundle contract extended additively if necessary

### Milestone 8: Portfolio Packaging

Deliverables:

- portfolio README
- system design doc
- demo video script
- screenshots
- architecture diagram
- local runbook

---

## 20. Non-goals for v0.1

Do not do these yet:

1. Public cloud deployment
2. Multi-tenant enterprise isolation
3. Full OAuth / SSO
4. Real SAP / Oracle / NetSuite connector
5. Kubernetes
6. Full OpenTelemetry stack
7. Production-grade LLM cost dashboard
8. B4 live LLM graduation into product mainline
9. Complex agent swarm
10. Chatbot-first UI
11. Automatic benchmark expansion from production data

These are valuable later, but they distract from the first product demo.

---

## 21. Key Risks and Mitigations

### Risk 1: Destroying B5 boundary

Mitigation: Evidence BFF remains GET-only. Add a test that fails if any non-GET route appears.

### Risk 2: Confusing production outcome with oracle truth

Mitigation: ObservedOutcome can become benchmark candidate only through manual curation.

### Risk 3: Rebuilding too much before preserving narrative

Mitigation: Start portfolio track immediately with current B5 and this RFC.

### Risk 4: Overbuilding multi-tenancy too early

Mitigation: Use a single seeded organization in v0.1. Add `organization_id` fields now, but do not implement full tenant isolation yet.

### Risk 5: Turning product into chatbot

Mitigation: UX starts from incident queue, not chat input. Any assistant role appears inside decision workflow, not as the main product surface.

### Risk 6: LLM nondeterminism undermines demo

Mitigation: Rules mode default; LLM optional; fallback always available.

---

## 22. Recommended First Engineering Slice

The first coding slice should be:

> Create a new Operations API skeleton with Postgres-backed Incident, Event, AuditLog, and HumanDecision tables, without touching B5.

Acceptance criteria:

1. Existing B5 tests still pass.
2. New Operations API runs separately.
3. `POST /ops/incidents` creates an incident.
4. `GET /ops/incidents` lists incidents.
5. `POST /ops/incidents/{id}/human-decision` writes a signed decision.
6. Every write appends an audit log.
7. No code path writes into `data/cases`.
8. Docker compose starts Postgres + Operations API.

This is the right first coding slice because it creates the missing product backbone without touching the fragile research/evidence contracts.

---

## 23. Parallel Portfolio Track

Because the primary goal is industrial productization but the project also matters for internship / work / future PhD applications, portfolio packaging should begin immediately, not after all engineering is done.

### 23.1 Immediate Portfolio Artifacts

- portfolio-facing README
- architecture diagram
- 8-10 minute demo script
- screenshots of B5
- productization roadmap summary
- system design doc

### 23.2 Three Narratives from One Codebase

#### Industrial product narrative

Focus:

- live incident queue
- human approval
- audit trail
- configurable twin
- local product demo

#### Engineering job narrative

Focus:

- FastAPI
- Next.js
- PostgreSQL
- schema contracts
- tests
- Docker Compose
- boundary enforcement

#### Future research narrative

Focus later:

- governed generative decision systems
- dual-track truth
- calibrated autonomy
- deterministic replay
- human-AI collaboration

---

## 24. Final Product Story

The final story should be:

> We started with a governed research-grade supply-chain twin.  
> We preserved its truth boundary and evidence discipline.  
> Then we added a production event path for real operational incidents.  
> Operators now get a live queue and decision workspace.  
> AI can recommend, but policy and humans govern execution.  
> Every action leaves an audit trail.  
> Every incident can be exported into a reviewable evidence bundle.  
> The product is not autonomous AI. It is governed AI for operational decision-making.

---

## 25. Open Questions for Next Planning Conversation

These should be resolved before detailed coding prompts begin:

1. Should `backend_ops/` live inside the current repo or a new repo copy?
2. Should `frontend_ops/` be a new app or integrated into the current Next.js app shell?
3. Should the first DB layer use SQLAlchemy or SQLModel?
4. Should migrations be mandatory from the first slice, or added in the second slice?
5. Should demo auth be simple seeded users, or should it start with a lightweight session mechanism?
6. Should the first recommendation run call existing Path B/C logic or use a simplified product recommendation kernel first?
7. What is the first demo incident type: carrier delay, stockout, warehouse capacity, or SLA breach?

---

## 26. Recommended Immediate Next Step

Create a new working branch or copied workspace for productization. Preserve the existing `supply-chain-twin-D3_pathc` as the final course / B5 evidence baseline.

Recommended local workspace naming:

```text
supply-chain-ai-control-tower
```

or:

```text
supply-chain-twin-productized
```

Do not productize directly in the final course baseline folder unless it is under a new git branch and the baseline is safely tagged.

