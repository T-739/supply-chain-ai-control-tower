# M5 Closeout Audit

**Scope:** M5 — Supervised stockout action / outcome lifecycle,
backend + `frontend_ops/` operator workspace.
**Status:** complete. Slices M5.1 through M5.8 are landed. Backend
is lifecycle-complete (M5.6 close-incident guard); the Operator
Console exposes the full supervised loop end-to-end.
**Date:** 2026-05-04.
**Workspace:** `supply-chain-ai-control-tower`.
**Companion documents:**
[PRODUCTIZATION_BOUNDARY.md](PRODUCTIZATION_BOUNDARY.md),
[PRODUCT_ACCEPTANCE_MATRIX.md](PRODUCT_ACCEPTANCE_MATRIX.md),
[PRODUCTIZATION_ROADMAP_v1_1.md](PRODUCTIZATION_ROADMAP_v1_1.md),
[M3_TRUTH_RECOMMENDATION_CONTRACT.md](M3_TRUTH_RECOMMENDATION_CONTRACT.md),
[M4_CLOSEOUT_AUDIT.md](M4_CLOSEOUT_AUDIT.md),
[M5_BACKEND_CLOSEOUT_AUDIT.md](M5_BACKEND_CLOSEOUT_AUDIT.md),
[M5_1_ACTION_OUTCOME_FIELD_MAPPING.md](M5_1_ACTION_OUTCOME_FIELD_MAPPING.md),
[M5_2_EXECUTION_PRECONDITION_CONTRACT.md](M5_2_EXECUTION_PRECONDITION_CONTRACT.md),
[M5_3_STOCKOUT_ACTION_SIMULATOR_CONTRACT.md](M5_3_STOCKOUT_ACTION_SIMULATOR_CONTRACT.md),
[M5_4_EXECUTE_ACTION_SERVICE_CONTRACT.md](M5_4_EXECUTE_ACTION_SERVICE_CONTRACT.md),
[M5_4_EXECUTE_ACTION_ROUTE_CONTRACT.md](M5_4_EXECUTE_ACTION_ROUTE_CONTRACT.md),
[M5_5_OUTCOME_RECORDING_SERVICE_CONTRACT.md](M5_5_OUTCOME_RECORDING_SERVICE_CONTRACT.md),
[M5_5_OUTCOME_RECORDING_ROUTE_CONTRACT.md](M5_5_OUTCOME_RECORDING_ROUTE_CONTRACT.md),
[M5_6_CLOSE_INCIDENT_LIFECYCLE_CONTRACT.md](M5_6_CLOSE_INCIDENT_LIFECYCLE_CONTRACT.md).

> **This document does not implement code.** It records the M5
> exit state — backend + frontend_ops aligned — plus the
> truth-type boundary, the test evidence, and the recommended next
> milestone.

---

## 1. Executive verdict

- **M5 is complete.** The supervised stockout action / outcome
  lifecycle is implemented end-to-end. An operator can drive a
  stockout incident from "open" through `recommendation → human
  decision → execute action → record outcome → resolve` entirely
  inside the Operator Console.
- **Backend and `frontend_ops/` are aligned.** Every M5 backend
  route has a typed Zod-validated client and a dedicated UI panel.
  The closed audit-event vocabulary is mirrored on the frontend
  as a literal-pinned schema (`extra="forbid"` / `.strict()`), so
  drift fails the parse layer instead of leaking silent
  `undefined`s into the UI.
- **System remains rules-first and supervised.** The M3.4
  stockout rules kernel is still the only recommendation source,
  the M3.5 policy gate is still the only routing source, and the
  M5.2 precondition contract still requires a `HUMAN_REQUIRED`
  policy to ride on a latest `APPROVE` or `OVERRIDE` human
  decision. Auto-execute remains a *routing decision*, not a free
  pass.
- **No real LLM provider was introduced.** No API key, no SDK
  import, no prompt request, no `chain_of_thought`. The M3.10a
  `llm_call_logs` table remains a placeholder.
- **No bundle write.** `tools/bundler/`, `bundles/`, and any
  evidence-export route remain untouched; M7 still owns that
  surface.
- **No L1 research-core write.** Backend and frontend code do
  not write to `data/cases/`, `evaluation.py`,
  `src/evaluation.py`, `action_code_mapper.py`, or
  `src/action_code_mapper.py`. `ObservedOutcome` is operational
  evidence and **never** becomes `OracleTruth` (RFC §15.3 #3).
- **No chatbot-first UI.** The Operator Console has zero free-form
  prompt inputs, zero "ask the AI" controls, and zero LLM-shaped
  data fields. The supervised loop is incident-driven by design.

---

## 2. Current git state

- **Branch:** `main`.
- **HEAD before this slice's commit:**
  `ea34c8c feat: add frontend ops close incident panel`.
- **Alembic head:** `0010_action_outcomes`.
- **M5 commit chain (in landing order):**

| Commit | Slice | Description |
|---|---|---|
| `22fbff0` | M5.1a | feat: add action outcome schema foundation |
| `d1d35d0` | M5.2 | feat: add execution precondition service |
| `ab430a2` | M5.3 | feat: add deterministic stockout action simulator |
| `a960637` | M5.4.1 | feat: add route-free action execution service |
| `ea3ebbe` | M5.4.2 | feat: add execute action route |
| `96edc9f` | M5.5.1 | feat: add route-free outcome recording service |
| `6745893` | M5.5.2 | feat: add record outcome route |
| `dcb3675` | — | docs: add M5 backend closeout audit |
| `8babe4f` | M5.6 | feat: add close incident lifecycle guard |
| `832a7b6` | M5.7.1 | feat: add frontend ops action outcome api clients |
| `b0302c0` | M5.7.2 | feat: add frontend ops action execution panel |
| `2ce55f1` | M5.7.3 | feat: add frontend ops record outcome panel |
| `ea34c8c` | M5.7.4 | feat: add frontend ops close incident panel |

This document is the M5.8 closeout. The M5.8 commit (when made)
will add `frontend_ops/src/__tests__/M5OperatorFlow.test.tsx` and
this audit file; no production code changes.

---

## 3. Backend route surface

The Operations API surface is exactly **11 (path, method)
entries**:

| Method | Path | Source slice |
|---|---|---|
| GET  | `/ops/health` | M1 |
| POST | `/ops/incidents` | M2.2 |
| GET  | `/ops/incidents` | M2.3 |
| GET  | `/ops/incidents/{incident_id}` | M2.4 |
| POST | `/ops/incidents/{incident_id}/events` | M2.5 |
| POST | `/ops/incidents/{incident_id}/status-transition` | M2.6 (+ M5.6 guard) |
| POST | `/ops/incidents/{incident_id}/human-decision` | M2.7 |
| GET  | `/ops/incidents/{incident_id}/audit` | M2.8 |
| POST | `/ops/incidents/{incident_id}/run-recommendation` | M3.6b |
| POST | `/ops/incidents/{incident_id}/execute-action` | M5.4.2 |
| POST | `/ops/incidents/{incident_id}/record-outcome` | M5.5.2 |

Closed-vocabulary invariants:

- **No PUT.** Anywhere on `backend_ops`.
- **No PATCH.** Anywhere on `backend_ops`.
- **No DELETE.** Anywhere on `backend_ops`.
- **B5 `backend/` remains GET-only.** Verified by
  `backend/tests/test_route_scan_get_only.py`.

The M5.6 lifecycle guard is wired into the existing
`status-transition` route — no new route was added for the close
path. The route surface today is therefore **the same 11 routes
that existed at the M5.5.2 closeout**; M5.6 strengthened the
service-layer behaviour of an existing route.

---

## 4. `frontend_ops` M5 flow — panels and responsibilities

The Operator Console surfaces six panels on the incident detail
page (in render order):

| Panel | Writes | Does NOT write |
|---|---|---|
| **RunRecommendationPanel** (M4.8) | One `recommendations` row + one `policy_decisions` row + one `audit_logs` row (`event_name="recommendation.run"`). | Action attempt, observed outcome, incident status, OracleTruth, `data/cases/`, no LLM call. |
| **HumanDecisionPanel** (M4.7) | One `human_decisions` row + one `audit_logs` row (`event_name="incident.human_decision.signed"`). | Incident status, action attempt, observed outcome, OracleTruth, `data/cases/`. |
| **ActionExecutionPanel** (M5.7.2) | One `action_attempts` row + one `audit_logs` row (`event_name="action.execution.attempted"`). FAILED simulator results are recorded as `status="FAILED"` (audit evidence, not a network failure). | Observed outcome, incident status, OracleTruth, `data/cases/`, `evaluation.py`, `action_code_mapper.py`. The simulator's `outcome_candidate_json` is shown as a clearly-labelled *preview* and is **never** persisted by this panel. |
| **RecordOutcomePanel** (M5.7.3) | One `observed_outcomes` row + one `audit_logs` row (`event_name="outcome.observed.recorded"`). | Incident status, the referenced `action_attempts` row, OracleTruth, `data/cases/`, `evaluation.py`, `action_code_mapper.py`. v0.1 service-layer rule: one outcome per `action_attempt_id` (second submit returns 409 `OUTCOME_ALREADY_RECORDED`). |
| **CloseIncidentPanel** (M5.7.4) | One in-place `incidents.status = "RESOLVED"` mutation + one `audit_logs` row (`event_name="incident.status.transitioned"`). The M5.6 backend guard requires `action_attempts` + `observed_outcomes` evidence; missing evidence returns 409 with `CLOSE_INCIDENT_REQUIRES_ACTION_ATTEMPT` / `CLOSE_INCIDENT_REQUIRES_OBSERVED_OUTCOME`. | Action attempt, observed outcome, OracleTruth, `data/cases/`, `evaluation.py`, `action_code_mapper.py`. Only `RESOLVED` is reachable; `RESOLVED → CLOSED` archival is not exposed. |
| **AuditTimeline** (M2.8 read) | Read-only. | n/a. Refetches when any of the five write panels above triggers `bumpAudit`. |

**Audit refresh wiring.** Each successful write panel calls a
parent-supplied callback (`onRecommendationRun` /
`onDecisionSigned` / `onActionExecuted` / `onOutcomeRecorded` /
`onIncidentResolved`); `IncidentDetail` bumps a
`auditRefreshKey` which forces `AuditTimeline` to refetch. The
M5.8 smoke test
(`frontend_ops/src/__tests__/M5OperatorFlow.test.tsx`) drives
all five panels and asserts the audit timeline is refetched once
per successful write (six total `fetchIncidentAudit` calls
including the initial mount).

---

## 5. Truth and governance boundary

M5 preserves the truth-type separation locked by the M3.1a
contract (`M3_TRUTH_RECOMMENDATION_CONTRACT.md` §4) and RFC
§15.3:

- **GovernanceTruth** remains recommendation/policy evidence.
  M5 reads
  `recommendations.governance_truth_json["recommended_action"]`
  on the AUTO_EXECUTE path; nothing in M5 mutates it.
- **HumanSignedDecision** remains human decision evidence. M5
  reads `human_decisions.selected_action_type` on the
  HUMAN_REQUIRED path; nothing in M5 mutates it.
- **EffectiveDecision** is now represented operationally by the
  pair `(action_attempts row, audit_logs row with
  event_name="action.execution.attempted")`. The pair carries the
  actor, the policy decision id, the optional human decision id,
  the simulator reason code, and the simulator version.
- **ObservedOutcome** is operational evidence. It lives in
  `observed_outcomes` (M5.1a) plus the matching audit row
  (`event_name="outcome.observed.recorded"`).
- **`ObservedOutcome` is *not* `OracleTruth`.** No backend code
  path promotes an observation to the L1 benchmark, and no
  frontend code surfaces `oracle_truth_id`, `case_id`,
  `evaluation_id`, or `llm_response` as a data field.
- **`ObservedOutcome` does not write to `data/cases/`.** Grep +
  AST tests in `test_outcome_recording_service_m5.py` confirm no
  executable reference to `data/cases/`, `evaluation.py`,
  `src/evaluation.py`, `action_code_mapper.py`, or
  `src/action_code_mapper.py` exists in the M5.5.1 service or
  repository, and the M5.6 lifecycle guard is a pure read-only
  check that does not write to the L1 surface either.
- **`evaluation.py` and `action_code_mapper.py` are not
  modified.** L1 research core remains untouched by Path P
  runtime.
- **`AuditLog` remains append-only.** The M2.10 `audit_logs`
  trigger and the M3.8 / pre-M4 hardening triggers all continue
  to reject UPDATE / DELETE at the DB layer; the new
  `action.execution.attempted`, `outcome.observed.recorded`, and
  `incident.status.transitioned` rows fall under the same
  protection.
- **Bundle remains evidence package; Postgres remains operations
  store.** M5 does not add bundle writes, evidence-export
  routes, or any cross-store promotion path. The two stores
  remain conceptually disjoint per
  `PRODUCTIZATION_BOUNDARY.md`.

---

## 6. End-to-end flow

A complete supervised close on a stockout incident produces the
following audit timeline (in `audit_logs.created_at ASC, id ASC`
order):

```
1. recommendation.run                 (M3.6b — operator runs the
                                       rules-first kernel + policy
                                       gate)
2. incident.human_decision.signed     (M2.7 — only on the
                                       HUMAN_REQUIRED path)
3. action.execution.attempted         (M5.4.2 — operator executes
                                       the approved action; FAILED
                                       attempts are recorded too)
4. outcome.observed.recorded          (M5.5.2 — operator records
                                       what was observed)
5. incident.status.transitioned       (M2.6 + M5.6 guard — operator
                                       transitions the incident to
                                       RESOLVED only after action +
                                       outcome evidence exists)
```

`AUTO_EXECUTE` paths skip step 2 but still produce 1, 3, 4, 5.
The `RESOLVED → CLOSED` archival edge is not exposed by the
Operator Console in v0.1.

In the Operator Console, every successful write triggers an
audit-timeline refresh in the same page session:

```
operator clicks panel   → opsApi POST → backend writes one
                                        row + one audit row →
                       ← 201 response
                                        →
panel calls bumpAudit  → IncidentDetail bumps auditRefreshKey →
                       AuditTimeline refetches
                                        → new audit row appears
                                          immediately
```

The IncidentDetail page does NOT refetch the incident header
itself after a status transition; the `CloseIncidentPanel`
surfaces the post-transition status from the response and tells
the operator to reload for the page header to update.

---

## 7. Tests / verification

Latest known results from the M5.8 closeout run.

### Backend

| Suite | Result |
|---|---|
| `backend/tests/test_route_scan_get_only.py` (B5 GET-only scan) | **2 passed** |
| `backend_ops/tests/test_close_incident_lifecycle_m5.py` (M5.6) | **21 passed** |
| `backend_ops/tests/test_execute_action_api_m5.py` (M5.4.2) | **25 passed** |
| `backend_ops/tests/test_record_outcome_api_m5.py` (M5.5.2) | **33 passed** |
| Full `python3 -m pytest backend_ops/tests -q` after M5.6 | **1678 passed, 1 skipped** |
| Live DB gate: `OPS_RUN_LIVE_DB_TESTS=1 python3 -m pytest tests/test_live_db_infra.py -q` against local Postgres after M5.8 review | **23 passed** |

The skipped test in the full backend suite is the gated live-DB
suite (`backend_ops/tests/test_live_db_infra.py`), which is opt-in
via `OPS_RUN_LIVE_DB_TESTS=1` + `OPS_DATABASE_URL=...`. For this
M5 closeout, that live-DB gate **was rerun manually** against local
Postgres and passed (`23 passed`). It pinned Alembic head
`0010_action_outcomes`; no new migration has landed since M5.1a.

### Frontend

| Suite | Result |
|---|---|
| Full `cd frontend_ops && npm run test -- --run` after M5.7.4 | **174 passed (18 files)** |
| `cd frontend_ops && npm run typecheck` after M5.7.4 | clean (no output, exit 0) |
| **NEW** — `M5OperatorFlow.test.tsx` (M5.8 smoke) | **9 passed** |

The M5.8 smoke suite drives all five M5 write panels through the
mounted `IncidentDetail` workspace and asserts:

- the workspace mounts every panel + the audit timeline;
- the full happy-path sequence calls each `opsApi` write client
  once, in order, with the expected payload, and refetches the
  audit timeline once per successful write;
- a FAILED simulator result is rendered as audit evidence, not as
  a network error;
- the M5.6 lifecycle guard's `CLOSE_INCIDENT_REQUIRES_ACTION_ATTEMPT`
  / `CLOSE_INCIDENT_REQUIRES_OBSERVED_OUTCOME` reason codes
  surface clearly with their human-readable labels;
- no chatbot-first controls render anywhere in the workspace;
- the rendered DOM never carries `oracle_truth_id`, `case_id`,
  `evaluation_id`, `llm_response`, or `chain_of_thought` as a
  data value;
- no history-style read route (recommendation / action /
  outcome) is consulted by the flow.

### What was *not* re-run for this closeout

- An end-to-end browser walkthrough against a real backend (no
  Playwright / similar harness exists yet).

The live-DB gate **was** rerun manually after M5.8 review and
passed (`23 passed`). A broader live-backend browser walkthrough
remains candidate M6 work.

---

## 8. Known limitations

The following are honest gaps at the M5 exit. None of them blocks
the demo path; each is real follow-up.

- **No live ERP / WMS / TMS integration.** The M5.3 simulator is
  the only "execution" that runs; it does not call any external
  system, talk to a carrier, or move stock.
- **No real LLM.** No API key, no SDK import, no prompt request.
  The M3.10a `llm_call_logs` table remains a placeholder.
- **No production auth.** Demo identity continues to ride on
  the seeded `X-Demo-User-Email` header (ADR-005).
- **No end-to-end browser test against a live backend.** The
  M5.8 smoke suite stops at the React Testing Library + mocked
  `opsApi` boundary.
- **`frontend_ops` does not read persisted recommendation /
  action / outcome history after a page refresh.** Every panel
  shows current page-session results plus the persistent audit
  timeline.
- **The incident header is not refetched after a resolve.**
  `CloseIncidentPanel` displays the post-transition status from
  the response and tells the operator to reload to refresh the
  page header.
- **No observed-outcome GET / history route.**
- **No recommendation-history read route.**
- **No append-only DB trigger for `action_attempts` /
  `observed_outcomes`.** M2.10 / M3.8 / pre-M4 already apply the
  trigger pattern to `audit_logs`, `human_decisions`,
  `recommendations`, `policy_decisions`, `prompt_versions`,
  `llm_call_logs`. M5 tables have only the service-layer +
  repository-surface guards today.
- **Duplicate observed outcome is service-layer blocked, not DB
  constrained.** A direct insert against `observed_outcomes`
  (bypassing the service) could write a second row for the same
  `action_attempt_id`. The HTTP path does not expose this; a
  future hardening slice may add a DB UNIQUE constraint *if* the
  product confirms option B (one outcome per attempt) is
  permanent.
- **Carrier-delay support remains second priority.** The M5
  simulator only supports stockout incidents; non-stockout
  incidents fall through to a deterministic FAILED with
  `UNSUPPORTED_INCIDENT_TYPE`.
- **`outcome_status` vocabulary is schema/service constrained
  but not DB-CHECK constrained.** The frontend exposes a
  suggested-values datalist; the backend service trusts the
  schema. A future M5 hardening slice may lock a closed
  vocabulary at the DB layer once the values are finalised.

---

## 9. Recommended next milestone

M5 closes the supervised-execution loop. **M6 should be
hardening / demo readiness rather than new domain expansion**,
unless the user explicitly prioritises carrier delay.

Candidate M6 slices, in suggested ordering:

### A. Compose health / migration / seeded live-backend workflow

The gated live-DB infrastructure suite has already been rerun for
this closeout (`23 passed`). M6 should extend that into a fuller
demo-readiness workflow: compose healthchecks, explicit migration
and seed steps, and live-route smoke for the M5.4.2 / M5.5.2 /
M5.6 paths against a freshly-seeded DB.

### B. Operator Console polish + full manual demo script

Tighten the empty-state copy, the audit-timeline density, and
the page-header refresh story (see §8). Write a short manual
demo script that walks an operator through the full stockout
loop with seeded data. No new features — just a polished demo.

### C. Backend hardening for `action_attempts` /
`observed_outcomes` immutability

Extend the M2.10 / M3.8 / pre-M4 `BEFORE UPDATE OR DELETE`
trigger pattern to the M5 tables. Decide whether to lock the
`outcome_status` closed vocabulary at the DB layer and whether
to add a UNIQUE constraint on
`observed_outcomes.action_attempt_id`. Both decisions are real
product calls; the closeout audit (§8) flags them as deferred.

### D. Optional read routes for history surfaces

Add `GET /ops/incidents/{id}/recommendations`,
`GET /ops/incidents/{id}/action-attempts`,
`GET /ops/incidents/{id}/observed-outcomes`. The current panels
show only page-session state; a read route would let the
Operator Console render persistent history after a refresh and
would let M6 demo replays read the full chain without spelunking
the audit timeline.

### E. Carrier-delay support — **only after A–D**

Carrier delay is real product expansion (new incident type,
new simulator branch, new closed action vocabulary). It is the
right next-domain step but should follow the hardening loop;
shipping carrier-delay before §A would compound risk.

### How to choose

A → B → C → D → E is a defensible engineering ordering. If the
forcing function is **a demo deadline**, run §B first to make the
existing supervised loop look polished, then circle back to §A.
If the forcing function is **product correctness**, run §A first
to confirm the locked invariants survive real Postgres, then
proceed to §C.

---

*End of M5 Closeout Audit. M5 is locked. The next slice should
explicitly choose one of §A–§E above, not improvise a new domain.*
