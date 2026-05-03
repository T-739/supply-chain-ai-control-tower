# M3 Truth / Recommendation Contract

**Slice:** M3.1a — Truth / Recommendation Contract Plan
**Status:** M3.1a design contract; implementation not started.
**Workspace:** `supply-chain-ai-control-tower` (productization workspace).
**Date:** 2026-05-03.
**Companion documents:**
[PRODUCTIZATION_BOUNDARY.md](PRODUCTIZATION_BOUNDARY.md),
[PRODUCT_ACCEPTANCE_MATRIX.md](PRODUCT_ACCEPTANCE_MATRIX.md),
[M0_M1_ENGINEERING_SUMMARY.md](M0_M1_ENGINEERING_SUMMARY.md),
[M2_ENGINEERING_SUMMARY.md](M2_ENGINEERING_SUMMARY.md),
[M2_CLOSEOUT_AUDIT.md](M2_CLOSEOUT_AUDIT.md),
[ADR/ADR-003-database-layer-strategy.md](ADR/ADR-003-database-layer-strategy.md),
[ADR/ADR-004-event-append-strategy.md](ADR/ADR-004-event-append-strategy.md),
[ADR/ADR-005-demo-identity-strategy.md](ADR/ADR-005-demo-identity-strategy.md),
[ADR/ADR-006-recommendation-strategy.md](ADR/ADR-006-recommendation-strategy.md),
[ADR/ADR-007-demo-incident-strategy.md](ADR/ADR-007-demo-incident-strategy.md).

> **This document does not implement code.** It is the M3.1a design contract
> that fixes the truth-type semantics, recommended field set, audit event
> name, and read-shape decision **before** any M3 schema, migration, or
> route lands. Every later M3 slice (M3.1b → M3.10) must agree with this
> contract or amend it explicitly in the same PR.
>
> M2 closeout (`M2_CLOSEOUT_AUDIT.md` §12) explicitly authorized M3 to
> begin from a schema-and-roadmap design step rather than from a feature
> endpoint; this file is that step.

---

## 1. Source-of-truth hierarchy

This contract obeys the boundary's document hierarchy
(`PRODUCTIZATION_BOUNDARY.md` §1) and `PRODUCT_ACCEPTANCE_MATRIX.md` §1.
Restated for M3:

| Layer | Owns for M3 |
|---|---|
| **RFC** — `docs/Supply_Chain_AI_Control_Tower_Productization_RFC_v0_1.md` | Product semantics: truth types (RFC §6.1–§6.5), minimal field drafts (RFC §10.4 `recommendations` / `policy_decisions`), API boundary (RFC §11), runtime mode (RFC §13), prompt versioning (RFC §13.3), product invariants (RFC §15.3). |
| **Roadmap** — `docs/PRODUCTIZATION_ROADMAP_v1_1.md` | Slice sequence M3.1 → M3.10 (Roadmap §6), including which slice introduces tables, kernel, policy gate, run endpoint, prompt registry, and LLM seam. |
| **Boundary docs** — `PRODUCTIZATION_BOUNDARY.md`, `FILE_OWNERSHIP_MAP.md` | Execution guardrails: B5 read-only, L1 isolation (§2.4), audit append-only (§2.8), no PUT/PATCH/DELETE under `/ops`. |
| **ADRs** — ADR-003, ADR-004, ADR-005, ADR-006, ADR-007 | Locked answers to RFC §25 open questions that bear on M3: SQLAlchemy 2.0 + Alembic + separate Pydantic schemas, append-only event history, demo identity, rules-first recommendation kernel, stockout-first incident type. |
| **Acceptance Matrix** — `PRODUCT_ACCEPTANCE_MATRIX.md` | M3 row: required deliverables, required tests, forbidden changes, exit criteria. |

**Conflict rule for M3:** if a Roadmap slice would force a deviation from
the RFC §10.4 minimal field set or from RFC §6.x truth-type semantics,
the slice **stops** and the human is asked. The Roadmap does not get to
collapse `OracleTruth` ↔ `GovernanceTruth`, `GovernanceTruth` ↔
`EffectiveDecision`, or `ObservedOutcome` ↔ `OracleTruth`.

---

## 2. M3 scope (in)

In-scope for M3, per `PRODUCT_ACCEPTANCE_MATRIX.md` §M3 and Roadmap §6:

- A new **rules-first stockout recommendation kernel** under
  `backend_ops/.../recommendation/`, deterministic, with no LLM
  dependency at request time (ADR-006).
- New `recommendations` table (RFC §10.4), with the GovernanceTruth
  snapshot stored in `recommendations.governance_truth_json` as an
  immutable JSONB blob.
- New `policy_decisions` table (RFC §10.4) carrying the policy route
  (`AUTO_EXECUTE | HUMAN_REQUIRED`), `risk_level`, `reason_code`, and
  `policy_version`.
- A `GovernanceTruth` snapshot per recommendation row, never rewritten;
  rerun creates a new row.
- A deterministic policy gate that emits exactly one `policy_decisions`
  row per recommendation. Routes high-severity / SLA-risk / cost-risk
  stockouts to `HUMAN_REQUIRED`.
- Evidence refs (`retrieval_evidence_json`) including stockout context,
  inventory gap by SKU/warehouse, candidate warehouses, customer-zone
  impact, and the cost / SLA assumptions used by the kernel
  (per ADR-006 "Consequences").
- A prompt registry and an LLM provider seam **later in M3** (M3.7,
  M3.9, M3.10) — interface only, no key required, rules-first remains
  the default.
- The new write endpoint **later in M3** (M3.5):
  `POST /ops/incidents/{incident_id}/run-recommendation`, which writes
  one `recommendations` row, one `policy_decisions` row, and exactly
  one `audit_logs` row per call.

---

## 3. M3 non-scope (out)

Explicitly out-of-scope for M3. Each item is owned by a later milestone
and **must not** be implemented in any M3 slice:

- **Action execution.** No `execute_action` code path. (M5)
- **`action_attempts` table.** Not created in M3. (M5.1)
- **`observed_outcomes` table.** Not created in M3. (M5.1)
- **`POST /ops/incidents/{incident_id}/record-outcome`** endpoint. (M5.5)
- **Evidence export / B5 bundle writing.** No `evidence_exports` table,
  no exporter, no `POST /ops/incidents/{id}/export-bundle`. (M7)
- **`frontend_ops/`.** No Operator Console code. M3 is backend-only.
  (M4)
- **Path B / Path C runtime integration.** No import of
  `src/event_loop_c.py`, `src/session/`, `src/agent_memory/`,
  `src/adaptive/`, `src/correlator/`, `src/replan/` from any
  `backend_ops/app/` runtime module. (ADR-006)
- **L1 research core read/import/write.** No read of `data/cases/`,
  `evaluation.py`, `src/evaluation.py`, `action_code_mapper.py`, or
  `src/action_code_mapper.py` from any `backend_ops/app/` runtime path.
  (Boundary §2.4)
- **LLM-required runtime behavior.** The LLM seam is optional; if no
  provider is configured the kernel still runs to completion in
  rules-first mode. No code path may raise because an LLM was absent.
  (ADR-006, RFC §13.2)
- **`networks` / `inventory` / supply-chain twin tables.** Not created
  in M3. (M6)
- **Modification of M2.7 `human_decisions`** schema, service, or route.
  M2.7 stays as-is; M3 does not touch it.

---

## 4. Truth / record type separation

This table extends `PRODUCT_ACCEPTANCE_MATRIX.md` §3 with the **M3
treatment** column. Every later M3 slice must agree with this row's
"M3 treatment" cell.

| Truth type | Meaning | Current / future storage | May write | MUST NOT write | M3 treatment |
|---|---|---|---|---|---|
| **OracleTruth** | Hand-labeled L1 benchmark answer. The reference ruler. | L1 only: `data/cases/*.json`. **Never** any DB table in `backend_ops/`. | Explicit human curation against the research baseline (outside this workspace). | Path P / `backend_ops/` runtime; LLM call; production write path; auto-promotion from `ObservedOutcome` or `HumanSignedDecision`. | **No DB table is created for OracleTruth in M3 (or ever in `backend_ops/`).** No M3 runtime module reads or imports `data/cases/`. The truth-types Pydantic module (M3.1b) may define an `OracleTruthRef` type for documentation, but it must not have a SQLAlchemy mapping or be reachable from any HTTP handler at request time. |
| **GovernanceTruth** | What the governance / recommendation kernel recommended at the moment of recommendation. | `recommendations.governance_truth_json` (per RFC §10.4 + boundary §3). | The recommendation service, exactly once per `recommendations` row. | Adaptive policy code, human-decision code, UI code, any later override path, any LLM post-hoc rewrite. | **Stored as an immutable JSONB snapshot inside the `recommendations` row.** It is not its own table. Subsequent override or rerun creates a new `recommendations` row; it does not edit the prior one. The shape inside the JSONB matches RFC §6.2 (`risk_level`, `recommended_candidate_type`, `recommended_action`, `governance_version`, `evidence_refs`). |
| **EffectiveDecision** | What the system actually routed (and, after M5, executed). May differ from GovernanceTruth; the divergence is auditable. | `policy_decisions` (route + risk + reason + policy_version) and, in M5, `action_attempts` (execution status). | Policy gate service (M3); execution service (M5). | The recommendation service (it owns GovernanceTruth, not the effective path). | **In M3, EffectiveDecision is represented exclusively by `policy_decisions`.** The `execution_status` half of RFC §6.3 is deferred to M5 and is **not** stored in `policy_decisions` in M3. M3 must not add columns that pretend to encode action execution state. |
| **HumanSignedDecision** | What a human operator approved, rejected, overrode, or asked more info about. | `human_decisions` (already shipped in M1.6 + M2.7), plus `audit_logs`. | The human-decision service (`POST /ops/incidents/{id}/human-decision`), after demo identity resolution. | Any background job; any LLM agent; the recommendation service. | **M3 must not rewrite or modify `human_decisions`.** No schema migration touches it. The recommendation service does not write to it. M3 does not introduce any new `human_decisions.*` field. |
| **ObservedOutcome** | What actually happened after execution (or simulated execution). An operational record. | `observed_outcomes` (M5.1) + `audit_logs`. | The outcome-recording service (M5.5). | The benchmark layer; `data/cases/`; any auto-promotion path. | **M3 does not create `observed_outcomes`.** M3 may define `ObservedOutcomeRef` as a Pydantic / typing-only contract in the truth-types module so the field shapes are pinned, but no table, no migration, no route. The "ObservedOutcome ≠ OracleTruth" rule (RFC §15.3 #3) is preserved by not implementing the table at all. |
| **AuditLog** | Append-only record of every product write event. | `audit_logs` (M1.6, hardened in M2.10). | Every product write service, exactly once per business write, transactionally with the write. | Anyone updating or deleting a row. The DB rejects `UPDATE` / `DELETE` since `0004_audit_logs_append_only`. | **M3 writes append-only to `audit_logs`** for the run-recommendation endpoint. The DB trigger from M2.10 stays in the chain (the next migration's `down_revision` chains *up to* `0004_audit_logs_append_only`, never around it). M3 must not add UI, API, or tooling that updates or deletes an audit row. |

**Key M3 decisions encoded above:**

1. OracleTruth is L1 only. **M3 must not create an `oracle_truths` /
   `oracle_truth` / similar DB table.**
2. GovernanceTruth is stored as an **immutable JSONB snapshot** inside
   `recommendations.governance_truth_json`. It is never a separate table.
3. EffectiveDecision in M3 is represented by `policy_decisions`. Action
   execution status remains an M5 concern.
4. HumanSignedDecision already exists from M2.7. **M3 does not
   re-implement, rename, extend, or rewrite it.**
5. ObservedOutcome remains an M5 concern. M3 may define semantics
   (typing-only) but **must not create `observed_outcomes`.**
6. AuditLog remains append-only at service, repository, and DB layers.
   **M3 writes to it, never updates or deletes.**

---

## 5. RFC §10.4 field mapping plan

Per `PRODUCT_ACCEPTANCE_MATRIX.md` §4, every schema PR from M1.6
onward must include an RFC §10.4 field mapping table. The plans below
are the M3.1a-locked **field shapes**; the M3.2 schema PR must
reproduce these tables (or amend them in the same PR with explicit
justification).

### 5.1 `recommendations` (planned)

RFC §10.4 minimal fields:

| RFC §10.4 field | Planned PR field | Type / nullability | M3 note |
|---|---|---|---|
| `id` | `id` | `String(64)` PK, NOT NULL | UUID4 string, generated by service. Consistent with M1.6 incident IDs. |
| `incident_id` | `incident_id` | `String(64)` FK → `incidents.id`, NOT NULL | Cascade behavior: ON DELETE RESTRICT (incidents are not deleted in v0.1). |
| `governance_truth_json` | `governance_truth_json` | `JSONB`, NOT NULL | Immutable per row. Shape pinned by the truth-types Pydantic schema (M3.1b) and validated server-side before insert. |
| `operations_output_json` | `operations_output_json` | `JSONB`, NOT NULL | Operations-side recommendation payload (selected action, candidate ranking, etc.). Shape pinned in M3.3. |
| `cost_output_json` | `cost_output_json` | `JSONB`, NOT NULL | Cost-side payload (cost assumptions, expected delta). Shape pinned in M3.3. |
| `retrieval_evidence_json` | `retrieval_evidence_json` | `JSONB`, NOT NULL | Evidence refs per ADR-006 "Consequences": stockout context, inventory gap by SKU/warehouse, candidate warehouses, customer-zone impact, cost / SLA assumptions. |
| `model_version` | `model_version` | `String(64)`, NOT NULL | In rules-first mode, e.g. `"rules-stockout-1"`. When LLM is invoked, the LLM model identifier. |
| `policy_version` | `policy_version` | `String(64)`, NOT NULL | Identifier of the policy gate ruleset that scored this recommendation. Mirrors `policy_decisions.policy_version` for the same row. |
| `created_at` | `created_at` | `DateTime(timezone=True)`, NOT NULL, default now() | UTC. |

### 5.2 `policy_decisions` (planned)

RFC §10.4 minimal fields:

| RFC §10.4 field | Planned PR field | Type / nullability | M3 note |
|---|---|---|---|
| `id` | `id` | `String(64)` PK, NOT NULL | UUID4 string. |
| `incident_id` | `incident_id` | `String(64)` FK → `incidents.id`, NOT NULL | RESTRICT on delete. |
| `route` | `route` | enum-as-`String(32)` constrained to `{"AUTO_EXECUTE", "HUMAN_REQUIRED"}`, NOT NULL | DB-level CHECK constraint. M3 closed vocabulary; no third value introduced without ADR. |
| `risk_level` | `risk_level` | `String(16)` (`LOW` / `MEDIUM` / `HIGH`), NOT NULL | Closed vocabulary; CHECK constraint. |
| `reason_code` | `reason_code` | `String(64)`, NOT NULL | Machine code (e.g. `"SLA_RISK"`, `"COST_RISK"`, `"HIGH_SEVERITY"`, `"WITHIN_AUTO_THRESHOLD"`). Enumerated by M3.4. |
| `policy_version` | `policy_version` | `String(64)`, NOT NULL | Same `policy_version` as the matching `recommendations` row. |
| `created_at` | `created_at` | `DateTime(timezone=True)`, NOT NULL, default now() | UTC. |

### 5.3 Likely M3 fields beyond RFC §10.4 (design candidates)

These are **design candidates only** — not implemented in M3.1a, not
required to land in M3 at all, and explicitly marked "beyond RFC §10.4"
in the schema PR if any of them is later added.

| Candidate field | Where it would live | Why considered | Status |
|---|---|---|---|
| `recommendation_rule_version` | `recommendations` (extra column) | Distinguishes rule-kernel iteration from `model_version`. Could also be encoded inside `model_version` to keep RFC §10.4 minimal. | **Design candidate.** Default M3 plan: encode inside `model_version` and do **not** add the extra column. |
| `recommendation_status` | `recommendations` (extra column) | If the kernel ever needs `DRAFT` / `READY` / `SUPERSEDED`. | **Design candidate.** Default M3 plan: omit. Recommendations are written all-at-once; immutability is the contract. |
| `prompt_version_id` | `recommendations` (extra FK column → `prompt_versions.id`) | Required by RFC §13.3 prompt versioning **only when** an LLM is invoked. | **Design candidate, deferred to M3.9.** Not in the initial `recommendations` migration. |
| `llm_call_log_id` | `recommendations` (extra FK column → `llm_call_logs.id`) | Required by M3.10 if the LLM seam is used. | **Design candidate, deferred to M3.10.** Not in the initial `recommendations` migration. |
| `policy_decision_id` (back-reference) | `recommendations` (extra column, NOT NULL) | Would tie each recommendation to its single policy decision row. | **Design candidate.** Default M3 plan: don't add; instead enforce 1:1 by service contract and a `(incident_id, recommendation_id)` lookup pattern with `policy_decisions.recommendation_id`. The decision of which side carries the FK is locked in M3.2. |
| `recommendation_id` | `policy_decisions` (extra FK column → `recommendations.id`, NOT NULL) | Pairs a policy decision unambiguously with its recommendation. Beyond RFC §10.4 but practically required for the run endpoint to return the pair. | **Strong design candidate** for M3.2; if added, the M3.2 PR §10.4 mapping table marks it `N/A — added beyond §10.4` with a one-line justification. |

Each of the above must be either omitted at M3.2 or accompanied by a
mapping-table row that says `N/A — added beyond §10.4` with a
justification, per `PRODUCT_ACCEPTANCE_MATRIX.md` §4.

---

## 6. M3 audit event plan

The M2 audit vocabulary is **closed** (M2 invariant 7,
`test_invariant_7_audit_event_vocabulary_is_closed` — see
`M2_CLOSEOUT_AUDIT.md` §7.2). Today it is exactly:

```
incident.created
incident.event.appended
incident.status.transitioned
incident.human_decision.signed
```

**M3.1a decision:** the run-recommendation endpoint writes **one new
audit event name** in its first implementation:

```
recommendation.run
```

The audit row's `after_json` for `recommendation.run` MUST include at
least:

- `recommendation_id` — the new `recommendations.id`
- `policy_decision_id` — the new `policy_decisions.id`
- `policy_route` — `"AUTO_EXECUTE"` or `"HUMAN_REQUIRED"`
- `risk_level` — `"LOW"` / `"MEDIUM"` / `"HIGH"`
- `policy_version` — string

Additional `after_json` keys may be added later (e.g. `model_version`,
`reason_code`); the **minimum** set above is the contract.

**One audit event, not two.** M3 does **not** introduce
`policy.decided` as a second audit row in the same call. Reasons:

1. The recommendation and the policy decision are written in a single
   service transaction; one logical business write deserves one audit
   row.
2. Splitting into two audit rows would inflate the `audit_logs`
   timeline for every recommendation, complicating the M2.8
   `GET /ops/incidents/{id}/audit` read shape that M4 will render.
3. The `after_json` already carries `policy_route` and `risk_level`, so
   no information is lost.

A later M3 slice (or M5) MAY split into two audit rows **only if** the
Acceptance Matrix is updated in the same PR and M2 invariant 7 is
extended in the same PR. Either change requires explicit human
approval.

**Closed-vocabulary update obligation.** Adding `recommendation.run`
to the codebase requires the same PR to:

- update the closed audit vocabulary constant in `services/`;
- update `test_invariant_7_audit_event_vocabulary_is_closed` so it
  asserts both "no extras" and "no missing" for the **new** five-name
  set;
- update `PRODUCT_ACCEPTANCE_MATRIX.md` if any matrix row enumerates
  the audit vocabulary.

---

## 7. Recommendation read-shape decision

The M2 closeout flagged this as risk **L-5** (`M2_CLOSEOUT_AUDIT.md`
§11): does the recommendation appear inside `IncidentDetailResponse`,
or behind a separate route? **M3.1a decision:**

1. **Do not modify `IncidentDetailResponse` in M3.1a.** The frozen
   schema in `backend_ops/app/schemas/operations.py` stays
   byte-identical for this slice. M3.2 / M3.5 must also not extend it
   unless the change is documented as a forward-compatible optional
   field with a one-line addition to this contract.
2. **The M3.5 run endpoint response returns the newly created
   recommendation and policy decision.** Concretely, `POST
   /ops/incidents/{id}/run-recommendation` returns a body shaped like
   `{"recommendation": RecommendationRead, "policy_decision":
   PolicyDecisionRead}` (final field names locked in M3.5). This
   removes the need for the caller (M4 UI) to re-fetch the incident
   detail just to see what was created.
3. **For M4 UI consumption, prefer a dedicated read route.** Either:
   - `GET /ops/incidents/{id}/recommendations` (full history,
     paginated), or
   - `GET /ops/incidents/{id}/recommendations/latest` (latest only).

   The exact shape is locked in M4.2 (API client + Zod schemas), but
   M3 must not stuff the **full recommendation history** into
   `IncidentDetailResponse`. A single optional `latest_recommendation`
   summary may later be added to detail if M4 finds it ergonomically
   necessary, but only after the dedicated route exists.
4. This decision is locked by a future **M3 invariant** (e.g.
   `test_invariant_m3_incident_detail_response_unchanged_shape` and
   `test_invariant_m3_recommendation_history_not_in_incident_detail`)
   added in the M3.2 or M3.5 PR.

Rationale: keeping the M2 detail response stable preserves M2's
invariant test surface and avoids forcing every later milestone to
drag the recommendation history through the incident-detail call.
The dedicated route also matches the RFC §11.2 API boundary, which
already lists incident-level subresources separately from incident
detail.

---

## 8. Recommended M3 implementation sequence

This is a restatement of Roadmap §6 with M3.1a's split between the
**design** half (M3.1a, this doc) and the **schema** half (M3.1b),
and with M3.2 acknowledged as the first migration slice.

| Slice | Purpose | Notes from this contract |
|---|---|---|
| **M3.1a — Truth / Recommendation Contract Plan** | This doc. Pin truth-type semantics, field-mapping plan, audit event name, read-shape decision. | Deliverable: `M3_TRUTH_RECOMMENDATION_CONTRACT.md`. No code. **(this slice)** |
| **M3.1b — Product truth schemas (typing-only)** | Define Pydantic / typing schemas for `OracleTruthRef`, `GovernanceTruthRef`, `EffectiveDecisionRef`, `HumanSignedDecisionRef` (mirror of existing M2.7), `ObservedOutcomeRef`. RFC §10.4 mapping table per schema. | No DB tables yet. No `oracle_truths` table — ever. |
| **M3.2 — Recommendation / policy DB tables** | New SQLAlchemy models + Alembic migration `0005_recommendations_policy` (or shorter slug ≤ 32 chars). Creates `recommendations` and `policy_decisions` per §5 above. | Migration `down_revision = "0004_audit_logs_append_only"`. Revision id ≤ 32 chars (M2 §9.3). |
| **M3.3 — Repositories + services** | `recommendations_repo`, `policy_decisions_repo` (insert + read only, mirror M2 repository discipline). Recommendation service writing both rows in a single transaction. | No `update` / `delete` / `set_*` helpers. Single transaction owner remains `db/dependencies.get_db_session`. |
| **M3.4 — Stockout rules kernel** | New module under `backend_ops/.../recommendation/stockout/`. Deterministic; bounded actions per ADR-006: `EXPEDITE`, `TRANSFER`, `COMPENSATE`, `NO_ACTION`. | No L1 read. No Path B/C import. Inputs come from incident + (M3-local) static config; no `networks` / `inventory` table yet (M6). |
| **M3.5 — Policy gate** | Deterministic policy gate emitting `policy_decisions` row. Routes high-severity / SLA-risk / cost-risk stockouts to `HUMAN_REQUIRED`. | Reason codes are a closed vocabulary; CHECK constraint at DB level (§5.2). |
| **M3.6 — Run-recommendation endpoint** | `POST /ops/incidents/{incident_id}/run-recommendation`. Writes one recommendation + one policy decision + one `audit_logs` row (`recommendation.run`, see §6). Returns the pair (see §7). | Adds the run-recommendation route to the M2 8-route surface to make 9 routes; updates every "expected route surface" test in the same PR. |
| **M3.7 — Evidence refs** | Pin the `retrieval_evidence_json` shape produced by the kernel (stockout context, inventory gap, candidate warehouses, customer-zone impact, cost / SLA assumptions). | Pydantic shape only; no schema migration if §5.1 already accommodates it. |
| **M3.8 — Immutability tests** | `test_governance_truth_immutable_on_rerun`; `test_rerun_creates_new_recommendation_row`; `test_no_repository_helper_to_update_recommendation`. | Mirrors M2 invariant 4 (append-only repo surface) for the new repos. |
| **M3.9 — `prompt_versions` table + LLM seam interface** | New table (`prompt_id`, `prompt_version`, `target_agent`, `created_at`, `change_note`, `regression_status`). Interface only for LLM provider; no key required; no LLM dependency. | Adding `recommendations.prompt_version_id` is a design candidate (§5.3); decide in M3.9, not earlier. |
| **M3.10 — `llm_call_logs` placeholder** | Optional table or JSON field for `model`, `prompt_version`, `token_estimate`, `latency_ms`. | LLM absence still falls back to rules cleanly; no `raise` on missing LLM. |

---

## 9. Test and invariant plan

The tests below are required by `PRODUCT_ACCEPTANCE_MATRIX.md` §M3 and
extended here with M3.1a-specific items. Each test below names the
invariant it locks; the implementing slice owns the test file
(typically `backend_ops/tests/test_product_invariants_m3.py`,
`test_recommendations_api.py`, `test_policy_gate.py`,
`test_alembic_revisions.py`).

### 9.1 Boundary invariants (must remain green from M3 onward)

- **B5 GET-only route scan** — `backend/tests/test_route_scan_get_only.py`
  passes at every M3 slice.
- **No Path B/C runtime import in `backend_ops/app`** — AST scan in
  `backend_ops/tests/` (extend `test_runtime_boundary.py` if necessary)
  asserts no `backend_ops/app/**` module imports from
  `src/event_loop_c.py`, `src/event_loop.py`, `src/session/*`,
  `src/agent_memory/*`, `src/adaptive/*`, `src/correlator/*`,
  `src/replan/*`.
- **No L1 import / read / write** — extends M2 invariant 3 / 12. No
  runtime-reachable module under `backend_ops/app/` imports or opens
  `data/cases/`, `evaluation.py`, `src/evaluation.py`,
  `action_code_mapper.py`, or `src/action_code_mapper.py`.
- **No PUT / PATCH / DELETE under `/ops`** — extends M2 invariant 1 to
  the post-M3 route surface (8 routes plus the M3.6 run endpoint = 9
  routes). Asserts both the **route count** and the **per-method
  surface**.

### 9.2 M3 functional invariants

- **Run-recommendation atomic write counts.**
  `test_run_recommendation_writes_exactly_one_recommendation_one_policy_decision_one_audit_row`
  asserts that a single call to the run endpoint produces exactly:
  - 1 row inserted into `recommendations`,
  - 1 row inserted into `policy_decisions`,
  - 1 row inserted into `audit_logs` with `event_name =
    "recommendation.run"`.
- **Rerun preserves prior `GovernanceTruth`.**
  `test_rerun_creates_new_recommendation_and_does_not_mutate_prior_governance_truth`
  inserts a recommendation, calls the run endpoint a second time on
  the same incident, and asserts:
  - a second `recommendations` row exists;
  - the first row's `governance_truth_json` is byte-identical to its
    pre-rerun value.
- **Policy gate routing.**
  `test_policy_gate_routes_high_severity_stockout_to_human_required`,
  `test_policy_gate_routes_sla_risk_stockout_to_human_required`,
  `test_policy_gate_routes_cost_risk_stockout_to_human_required`,
  `test_policy_gate_routes_safe_stockout_to_auto_execute`. Each
  asserts the resulting `policy_decisions.route` and
  `policy_decisions.reason_code`.
- **Audit append-only stays green.** The M2.10 trigger
  (`audit_logs_append_only_trigger`) remains in the chain and
  continues to reject `UPDATE` / `DELETE` against `audit_logs`. The
  live tests
  `test_live_audit_logs_update_is_rejected_by_trigger`,
  `test_live_audit_logs_delete_is_rejected_by_trigger`,
  `test_live_audit_logs_insert_still_works_with_trigger` continue to
  pass against Postgres.
- **Closed audit vocabulary is correct after M3.6.** Extend
  `test_invariant_7_audit_event_vocabulary_is_closed` to assert the
  new closed set:
  ```
  incident.created
  incident.event.appended
  incident.status.transitioned
  incident.human_decision.signed
  recommendation.run
  ```
  Both "no extras" and "no missing" must be checked.
- **Repository surface stays append-only for new repos.**
  `test_recommendations_repo_public_surface_is_insert_and_read_only`,
  `test_policy_decisions_repo_public_surface_is_insert_and_read_only`.
  Mirrors M2 invariant 4.
- **Read-shape stability.**
  `test_invariant_m3_incident_detail_response_unchanged_shape` (M2's
  `IncidentDetailResponse` byte-identical fields), and
  `test_invariant_m3_recommendation_history_not_in_incident_detail`.

### 9.3 Migration and Alembic guards

- **Alembic revision id length ≤ 32 chars for the next migration.**
  Already locked by `test_every_revision_id_fits_alembic_version_num`
  (M2 §9.3); the M3.2 migration must pick a slug that fits. Suggested:
  `0005_recommendations` (20 chars) or `0005_recs_and_policy` (20
  chars). Avoid e.g. `0005_recommendations_and_policy_decisions` (40
  chars).
- **New chain is linear with M2.10.** M3.2 migration's
  `down_revision = "0004_audit_logs_append_only"`. No branch.
- **Migration rebuild test still passes** — the live
  `test_live_alembic_downgrade_upgrade_rebuild` keeps reaching the new
  M3 head after `alembic downgrade base` + `alembic upgrade head`.

---

## 10. Stop conditions

A later M3 slice **must stop** and request human approval if any of
the following becomes true. None of these may be silently worked
around.

1. **Field-mapping ambiguity.** A planned column on `recommendations`
   or `policy_decisions` cannot be mapped to an RFC §10.4 field and
   cannot be honestly documented as `N/A — added beyond §10.4` with a
   clean justification. Stop and revisit RFC §10.4 with the human.
2. **Path B / Path C import temptation.** The endpoint or kernel
   design starts to require importing
   `src/event_loop_c.py` / `src/event_loop.py` / `src/session/*` /
   `src/agent_memory/*` / `src/adaptive/*` / `src/correlator/*` /
   `src/replan/*` from any `backend_ops/app/` runtime module. Stop;
   ADR-006 forbids this and the slice must be redesigned.
3. **L1 read / import / write temptation.** Any runtime code path
   would read or write `data/cases/`, `evaluation.py`,
   `src/evaluation.py`, `action_code_mapper.py`, or
   `src/action_code_mapper.py`. Stop; boundary §2.4 forbids this.
4. **B5 write-route temptation.** The plan would require a `POST` /
   `PUT` / `PATCH` / `DELETE` route on `backend/`, or a new write
   route under any non-`/ops` surface. Stop; boundary §2.1 forbids
   this.
5. **Action execution or observed outcomes in M3.** The plan would
   require executing an action (M5) or recording an observed outcome
   (M5) inside M3. Stop; these belong to M5 and must not leak forward
   into M3.
6. **Audit collapse temptation.** The plan would update or delete an
   `audit_logs` row, or would route around the M2.10 trigger via raw
   SQL. Stop; boundary §2.8 and the DB trigger forbid this.
7. **GovernanceTruth mutation temptation.** Any code path would
   `UPDATE` `recommendations.governance_truth_json` after insert.
   Stop; the immutability invariant forbids this and the M3.8 test
   will fail.
8. **HUMAN_REQUIRED bypass temptation.** Any code path would let an
   `AUTO_EXECUTE` branch act on a recommendation routed to
   `HUMAN_REQUIRED`. Stop; boundary §4 #11 forbids this. (The actual
   execution is M5; the M3 contract is that the route is recorded
   honestly and is not silently rewritten.)
9. **Frontend creep.** The plan would touch `frontend/` or create
   `frontend_ops/` in M3. Stop; M4 owns the operator console.
10. **OracleTruth table temptation.** Any plan would create a table
    named `oracle_truths` / `oracle_truth` / similar in `backend_ops/`.
    Stop; OracleTruth lives in `data/cases/` only and never in the
    operations DB.

---

*End of M3.1a Truth / Recommendation Contract. Implementation does not
begin until the next slice (M3.1b or M3.2, per Roadmap §6) opens its
own PR against this contract.*
