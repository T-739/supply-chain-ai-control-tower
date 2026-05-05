# Product Evidence Export Contract

**Slice:** M7.1 — Product Evidence Export Contract.
**Status:** Documentation-only contract freeze for the M7 evidence-export
surface. **No route, no migration, no exporter implementation, no
frontend UI, no B5 code change.** Every later M7 slice (M7.2a, M7.2b,
M7.3a, M7.3b, M7.4, M7.5, M7.6, M7.7, M7.8, M7.9) must agree with this
file or amend it explicitly in the same PR.
**Date:** 2026-05-04.
**Workspace:** `supply-chain-ai-control-tower`.
**Companion documents:**
[PRODUCTIZATION_BOUNDARY.md](PRODUCTIZATION_BOUNDARY.md),
[PRODUCT_ACCEPTANCE_MATRIX.md](PRODUCT_ACCEPTANCE_MATRIX.md),
[PRODUCTIZATION_ROADMAP_v1_1.md](../PRODUCTIZATION_ROADMAP_v1_1.md),
[Supply_Chain_AI_Control_Tower_Productization_RFC_v0_1.md](../Supply_Chain_AI_Control_Tower_Productization_RFC_v0_1.md),
[B5_BUNDLE_CONTRACT.md](../B5_BUNDLE_CONTRACT.md),
[M3_TRUTH_RECOMMENDATION_CONTRACT.md](M3_TRUTH_RECOMMENDATION_CONTRACT.md),
[M3_7_EVIDENCE_REF_CONTRACT.md](M3_7_EVIDENCE_REF_CONTRACT.md),
[M5_CLOSEOUT_AUDIT.md](M5_CLOSEOUT_AUDIT.md),
[M6_2_0_AUDIT_LOG_SCOPE_GENERALIZATION_CONTRACT.md](M6_2_0_AUDIT_LOG_SCOPE_GENERALIZATION_CONTRACT.md),
[M6_PRODUCT_BACKBONE_INTEGRATION_AUDIT.md](M6_PRODUCT_BACKBONE_INTEGRATION_AUDIT.md).

> This document does not implement code. It pins the
> Operations-DB → product-evidence-bundle contract before any
> exporter, table, route, renderer, fixture, gate, or UI lands.
> If a later M7 slice cannot honour a clause here, it must update
> this contract in the same PR rather than silently diverge.

---

## 1. Status / slice identity

- **Slice:** `M7.1 — Product Evidence Export Contract`.
- **Type:** Documentation-only.
- **Scope of M7.1 (negative):**
  - No exporter package, module, or function.
  - No `evidence_exports` SQLAlchemy model.
  - No Alembic migration (head remains as last shipped by M6.x).
  - No `POST /ops/incidents/{incident_id}/export-bundle` route.
  - No `backend_ops/` code change.
  - No `backend/` (B5 BFF) code change.
  - No `frontend/` (B5 Evidence Console) change.
  - No `frontend_ops/` change.
  - No filesystem write under `bundles/`.
  - No mutation of any existing showcase bundle.
  - No new test, fixture, or runbook.
  - No L1 research-core read or write
    (`data/cases/`, `evaluation.py`, `src/evaluation.py`,
    `action_code_mapper.py`, `src/action_code_mapper.py`).
  - No real LLM provider integration, API key, SDK call, or prompt
    body capture.

The only allowed file change for this slice is this document.

---

## 2. Source-of-truth hierarchy

This contract obeys the document hierarchy already pinned in
[PRODUCTIZATION_BOUNDARY.md §1](PRODUCTIZATION_BOUNDARY.md):

| Document | Role | Authority for M7 |
|---|---|---|
| **RFC** (`docs/Supply_Chain_AI_Control_Tower_Productization_RFC_v0_1.md`) | Product specification | Owns: bundle-as-evidence-package semantics (§9.1), Operations-API-as-write-path (§11.2), B5 GET-only rule (§11.1), `evidence_exports` minimum field draft (§10.4), truth-type separation (GovernanceTruth / PolicyDecision / HumanSignedDecision / ObservedOutcome / AuditLog), and the §15.3 #3 "ObservedOutcome ≠ OracleTruth" rule. |
| **Roadmap v1.1 §10** (`docs/PRODUCTIZATION_ROADMAP_v1_1.md`) | Engineering execution plan for M7 | Owns: M7.1–M7.9 ordering, "B5 1.0 pure-superset" target, "no MAJOR bump" rule, slice cadence. |
| **Boundary docs** (`PRODUCTIZATION_BOUNDARY.md`, `FILE_OWNERSHIP_MAP.md`) | Claude Code execution guardrails | Cited by every M7 coding prompt. M7 cannot violate §2.1 (B5 GET-only), §2.4 (L1 frozen), §2.5 (Postgres ≠ bundle), §2.7 (ObservedOutcome ≠ OracleTruth), §2.8 (audit append-only). |
| **B5 Bundle Contract** (`docs/B5_BUNDLE_CONTRACT.md`) | Read-only contract consumed by B5 | Pins the existing 1.0 bundle layout that the product export must remain a pure superset of. |

**Conflict resolution rule (M7-specific):**

- If the Roadmap and the RFC disagree on **product meaning** for
  M7 — what fields the bundle carries, what the truth types mean,
  whether B5 may receive a write route — **the RFC wins**. This
  matches `PRODUCTIZATION_BOUNDARY.md §1`.
- If the Roadmap and the RFC disagree on **engineering sequence**
  for M7 — slice order, when fixtures land, when the operator UI
  lands — **the Roadmap wins**.
- If a clause in this contract cannot be reconciled with the RFC
  or the B5 bundle contract, **stop and report**. Do not invent
  a compromise.

**Why M7 exists at all** (restated for posterity):

- Postgres is the operations system of record (RFC §10, Boundary
  §2.5).
- Bundles are the read-only evidence package format consumed by
  B5 (B5 Bundle Contract §1, Boundary §2.1).
- B5 is GET-only (RFC §11.1, Boundary §2.1) and must not become a
  runtime/exporter.
- Therefore the Operations API needs an export seam that *reads*
  Postgres, *writes* a new bundle directory, and leaves B5
  untouched. M7 is that seam.

Postgres does not replace bundles, and bundles do not replace
Postgres. M7 only **projects** Postgres records into the bundle
shape so B5 can review them. The Operations DB remains the
authoritative live store after export.

---

## 3. Scope

### 3.1 In scope for the M7 contract (defined here, implemented later)

1. The Operations-DB → product-evidence-bundle field mapping for
   the incident-centric tables already shipped by M2–M6:
   `incidents`, `events`, `recommendations`, `policy_decisions`,
   `human_decisions`, `action_attempts`, `observed_outcomes`,
   `audit_logs`.
2. A bundle layout that is a **pure superset** of the B5 1.0
   contract (`bundle_schema_version = "1.0"`).
3. The first implementation target: `bundle_kind = "single_incident"`.
4. A contract-level reservation for `bundle_kind = "demo_session"`
   (multiple closed incidents grouped under one bundle id) so the
   exporter package and the metadata schema do not have to break
   compatibility when that lane is later implemented.
5. Required follow-on M7 artifacts (each its own slice):
   - **M7.2a** read-only Evidence Snapshot Collector
     (DB → in-memory snapshot, no filesystem write).
   - **M7.2b** route-free Exporter Package
     (snapshot → on-disk bundle directory, no HTTP).
   - **M7.3a** `evidence_exports` table + Alembic migration.
   - **M7.3b** `POST /ops/incidents/{incident_id}/export-bundle`
     endpoint that orchestrates collector → exporter →
     `evidence_exports` row + audit log.
   - **M7.4** `review_report.md` / `audit_report.md` renderer.
   - **M7.5** B5 compatibility decision gate (does B5 need
     code changes?).
   - **M7.6** export fixture tests (B5 reads the exported
     bundle without route-scan regression).
   - **M7.7** Operator Console export trigger UI in
     `frontend_ops/`.
   - **M7.8** end-to-end demo runbook
     (operator → export → B5 review).
   - **M7.9** *optional* DB role / grant hardening on
     `audit_logs` and `evidence_exports`.

### 3.2 Out of scope for M7.1 (this slice)

- No `POST /ops/incidents/{incident_id}/export-bundle` route.
- No `evidence_exports` SQLAlchemy model.
- No Alembic migration (head stays where M6.x left it).
- No filesystem bundle writing under `bundles/` or anywhere else.
- No `backend_ops/` code, no `backend/` code, no `frontend/`
  code, no `frontend_ops/` code.
- No new test or fixture file.
- No mutation of any existing bundle (showcase or otherwise).
- No L1 research-core read, import, write, or path-constant.
- No real LLM provider integration.
- No `prompt_versions` / `llm_call_logs` payload promotion. Those
  tables stay placeholders per M3.10a until a future slice
  legitimately wires them.
- No `policy_experiment` or `showcase` bundle kinds (deferred —
  see §4).

### 3.3 Deferred bundle kinds (out of scope until future M-slice)

- `bundle_kind = "policy_experiment"` — multi-policy comparison
  bundle. Reserved name only; no contract surface beyond the
  enum value. Will need its own RFC-level slice when the product
  story justifies it.
- `bundle_kind = "showcase"` — curated narrative bundle for
  portfolio packaging. Reserved name only. Showcase bundles
  produced by the existing `tools/bundler/` are research-side
  and **must not be mutated** by anything M7 ships.

### 3.4 Out of scope forever (negative invariants)

- No write route on `backend/`. B5 stays GET-only.
- No B5 model / route / UI change unless M7.5's compatibility
  gate explicitly authorises it as a MINOR additive change.
- No mutation of `bundles/<existing showcase bundle id>/` for any
  reason.
- No promotion of `ObservedOutcome` rows into `data/cases/` or
  any oracle artifact (RFC §15.3 #3, Boundary §2.7).
- No automatic benchmark expansion from production data
  (RFC §20 #11).

---

## 4. Bundle kinds

The product evidence exporter must distinguish bundle shapes via a
single explicit `bundle_kind` field on `metadata.json`. The closed
vocabulary at the contract level is:

| `bundle_kind` | Implementation status | Meaning |
|---|---|---|
| `single_incident` | **First implementation target** (M7.2a–M7.7). | Exactly one closed `incidents.id` is exported. The `incidents/{incident_id}/` subtree contains exactly one entry. |
| `demo_session` | Contract-supported, deferred implementation (post-M7.7 if needed). | A grouped set of closed incidents exported under one bundle id, e.g. for an end-to-end stockout demo run. The `incidents/{incident_id}/` subtree contains one directory per incident. |
| `policy_experiment` | **Reserved name only — out of scope for M7.** | Multi-policy comparison bundle. Future RFC-level slice owns this. |
| `showcase` | **Reserved name only — out of scope for M7.** | Curated portfolio narrative. Owned by research side, not the operations exporter. |

Rules:

- `single_incident` is the only `bundle_kind` the M7.2b exporter
  package and the M7.3b endpoint must produce.
- A `demo_session` bundle, if and when implemented, must reuse
  the same per-incident file layout defined in §5; it adds
  multiple incident subtrees, not new incident-level shapes.
- `policy_experiment` and `showcase` must not be emitted by any
  M7 slice. If a future slice legitimately needs them, it must
  amend this contract first.

---

## 5. Product bundle layout

### 5.1 Pure-superset target

The B5 1.0 layout (per `docs/B5_BUNDLE_CONTRACT.md §1`) is:

```text
bundles/{bundle_id}/
  metadata.json
  sessions/{tag}/session_artifact.json
  sessions/{tag}/memory.jsonl      # optional
  compare_report.json              # optional
  thesis_report.md                 # optional
```

The product evidence bundle is defined as a **pure superset** of
this layout: every B5 1.0 file path that may exist in a B5 1.0
bundle is *permitted* in a product evidence bundle, and the
product bundle adds new file paths under `incidents/` and two new
top-level reports. It removes nothing. It renames nothing. It
mutates no existing B5 1.0 file.

### 5.2 Proposed `single_incident` layout

```text
bundles/{bundle_id}/
  metadata.json
  sessions/{tag}/session_artifact.json   # optional, see §5.4
  incidents/{incident_id}/incident.json
  incidents/{incident_id}/events.json
  incidents/{incident_id}/recommendations.json
  incidents/{incident_id}/policy_decisions.json
  incidents/{incident_id}/human_decisions.json
  incidents/{incident_id}/action_attempts.json
  incidents/{incident_id}/observed_outcomes.json
  incidents/{incident_id}/audit_log.json
  review_report.md                       # M7.4 renderer output
  audit_report.md                        # M7.4 renderer output
```

### 5.3 Proposed `demo_session` layout (contract-only)

```text
bundles/{bundle_id}/
  metadata.json
  sessions/{tag}/session_artifact.json   # optional
  incidents/{incident_id_1}/...          # same shape as §5.2
  incidents/{incident_id_2}/...
  incidents/{incident_id_N}/...
  review_report.md                       # whole-session narrative
  audit_report.md                        # whole-session timeline
```

### 5.4 Optional B5 1.0 files

The B5 1.0 optional files (`sessions/{tag}/session_artifact.json`,
`sessions/{tag}/memory.jsonl`, `compare_report.json`,
`thesis_report.md`) are **not produced** by the M7.2b exporter
in M7. Product evidence bundles do not synthesize fake session
artifacts, fake memory rows, fake compare reports, or fake
thesis reports.

A consumer reading a product evidence bundle MUST tolerate the
absence of every B5 1.0 optional file (the existing B5 bundle
contract §4 already requires this). The product exporter MUST
NOT create empty placeholder files just to "look like" a B5 1.0
bundle.

### 5.5 Compatibility-decision-point caveat

This layout is the intended target. It is not declared final
until the M7.5 compatibility gate inspects the running B5 BFF
(`backend/repository/bundle_repository.py`,
`backend/models/bundle_models.py`, the
`backend/tests/test_route_scan_get_only.py` invariant) and
confirms that:

1. The B5 bundle repository's directory walk does not raise on
   a bundle that has `incidents/`, `review_report.md`, or
   `audit_report.md` siblings of `metadata.json`.
2. The B5 metadata schema tolerates the new `metadata.json`
   fields described in §6 (either by ignoring unknown keys, or
   via a MINOR-bump field addition limited to `backend/`).

If M7.5 finds either condition broken, **stop and report**
before mutating B5. Do not change the B5 read path on the M7.1
contract's authority.

---

## 6. `metadata.json` contract

The product evidence bundle's `metadata.json` is a **superset**
of the B5 1.0 `metadata.json` shape. Every B5 1.0 required
field stays in place (§6.1). New product-export fields are
added (§6.2). Forbidden content is enumerated (§6.3).

### 6.1 Inherited from B5 1.0

`bundle_schema_version`, `bundle_id`, `variant_set`,
`variant_tags`, `session_ids`, `has_compare_report`,
`has_thesis_report`, `source.kind`, `source.origin`,
`source.notes`, `produced_by`, `warnings`. See B5 Bundle
Contract §3 for shapes.

For a product evidence bundle:

- `bundle_schema_version` stays `"1.0"` so long as the M7.5
  gate confirms pure-superset compatibility. If the gate
  finds that any B5 1.0 *required* field's semantics have to
  change, the slice must stop and report instead of bumping.
- `variant_set = "custom"` is the safe default for product
  exports (the product bundle's "variants" are incidents, not
  research session tags).
- `variant_tags` — B5 1.0 metadata requires `variant_tags` to
  be **ordered and non-empty** (B5 Bundle Contract §3 pins
  `// ordered, non-empty`). M7.1 therefore **does not authorize
  `variant_tags = []`** as B5 1.0-compatible. Product export
  has no research session variants, so M7.5 must choose one
  of the following compatibility paths:
  1. Use a single non-empty product metadata tag such as
     `["operations_export"]` and verify empirically that the
     B5 repository tolerates a bundle whose `variant_tags`
     entry has no matching `sessions/{tag}/` directory; or
  2. Land a MINOR additive B5 compatibility change that
     explicitly allows product bundles without session
     variants (e.g. relaxing the non-empty constraint when
     `bundle_kind` is a product `bundle_kind`); or
  3. Stop and report if neither option preserves B5
     read-only compatibility.
- `session_ids` — `session_ids = {}` is potentially valid for
  product exports that do not include any session subtree,
  but **only** if the M7.5 path selected above confirms B5
  tolerates an empty `session_ids` map. Until M7.5 decides,
  M7.1 does not authorize `session_ids = {}` as
  unconditionally compatible.
- `has_compare_report = false` and
  `has_thesis_report = false` are required for product
  exports (the M7.2b exporter does not produce them).
- `source.kind` — Product semantic source kind is
  `operations_export`. B5 1.0 `source.kind` (per B5 Bundle
  Contract §3) currently supports only the closed literal set
  `"harness_repackage" | "fixture_builder" | "unknown"`. M7.1
  **does not decide** whether the emitted
  `metadata.source.kind` value is `"operations_export"` (a
  new literal) or `"unknown"` (the safe-fallback existing
  literal). M7.5 must choose:
  1. MINOR additive B5 model change that adds
     `"operations_export"` to the accepted `source.kind`
     literal set; or
  2. Keep `source.kind = "unknown"` for B5 1.0
     compatibility and carry product semantics via
     `bundle_kind`, `operation_export_version`,
     `source.origin`, and/or `source.notes`; or
  3. Stop and report if neither is safe.
  No clause in this contract claims that B5 already accepts
  arbitrary unknown `source.kind` values; the literal set is
  closed until M7.5 changes it.
- `produced_by` carries the exporter package's semver string,
  not the research bundler's.
- `warnings` is always present, possibly empty.

### 6.2 Added by product evidence export

| Field | Type | Notes |
|---|---|---|
| `bundle_kind` | `"single_incident" \| "demo_session"` (closed for M7) | See §4. `"policy_experiment"` and `"showcase"` are reserved but not emitted. |
| `source.kind` | M7.5 decision field; product semantic is `operations_export`, emitted B5-compatible value TBD. | The closed B5 1.0 literal set is `"harness_repackage" \| "fixture_builder" \| "unknown"`. M7.1 records the product semantic but does **not** decide the emitted value. M7.5 selects one of: add `"operations_export"` as a MINOR-additive new literal; or emit `"unknown"` and carry product semantics via `bundle_kind` / `operation_export_version` / `source.origin` / `source.notes`; or stop and report. See §6.1 and §12. |
| `source.origin` | string | Free-form identifier — e.g. the Operations API process id, the operator's `X-Demo-User-Email`, or the export request id. No secret material. |
| `operation_export_version` | string (semver) | The exporter package's contract version; mirrors `produced_by` but is named explicitly to allow B5 to recognise it without parsing the bundler string. |
| `incident_ids` | `list[str]` (non-empty for `bundle_kind` of `single_incident` or `demo_session`) | Ordered list of `incidents.id` values whose subtrees appear under `incidents/`. For `single_incident`, length is exactly 1. |
| `organization_id` | string | The owning organization. v0.1 uses a single seeded organization (RFC §21 Risk 4); the field is still recorded for forward compatibility. |
| `network_id` | `string \| null` | The supply-network id the incident belongs to, or `null` if the incident has no network association (legacy M1–M5 walkthrough incidents). |
| `created_from` | `dict` (closed shape) | `{ "incident_status": "RESOLVED" \| "CLOSED", "exported_via_route": false }` for M7.1 (the contract is documentation-only, so no route has yet exported anything). M7.3b will flip `exported_via_route` to `true` when the route writes the bundle. |
| `created_at` | ISO-8601 UTC string | Bundle creation timestamp from the exporter, not from any DB row. |
| `warnings` | `list[str]` | Deterministic, non-empty only when a row was missing or a tolerated optional artifact was absent (e.g. an incident with zero observed outcomes). |
| `b5_compatibility` | `dict` | `{ "target_schema_version": "1.0", "pure_superset_intent": true, "decision_gate": "M7.5_pending" }` for M7.1. M7.5 updates the values to record the decision. |

All fields are written with sorted keys, UTF-8 encoding, and
trailing newline. Same input → byte-identical bytes (the
exporter is deterministic).

### 6.3 Forbidden in `metadata.json`

The metadata file MUST NOT contain any of:

- `oracle_truth_id`, `oracle_truth`, or any L1 oracle reference.
- `case_id` or any pointer into `data/cases/`.
- `evaluation_id` or any reference to `evaluation.py` /
  `src/evaluation.py`.
- `chain_of_thought`, `reasoning`, `thought_process`.
- `prompt`, `prompt_body`, `prompt_text`, `system_prompt`.
- `llm_response`, `llm_raw_response`, `llm_completion`.
- `api_key`, `secret`, `provider_credentials`, `bearer_token`.
- File paths under `data/cases/` or anywhere outside the export
  bundle directory.
- Any field describing a benchmark verdict (`oracle_correct`,
  `is_truth`, `benchmark_match`).

These forbiddens are repeated in §10 for the per-incident files.

---

## 7. DB-to-bundle mapping

The mapping below is the contract for the M7.2a snapshot
collector and the M7.2b exporter package. Field names use the
actual columns shipped through M2–M6 (verified against
`backend_ops/app/models/operations.py`,
`backend_ops/app/models/recommendations.py`,
`backend_ops/app/models/action_outcomes.py`).

### 7.1 `incidents` → `incidents/{incident_id}/incident.json`

One JSON object per incident. Owns the per-incident root
record. Keys (sorted, frozen for M7):

`id`, `organization_id`, `network_id`, `title`,
`incident_type`, `severity`, `status`, `created_at`,
`updated_at`, `sla_deadline_at`.

Required invariant: `status` MUST be `"RESOLVED"` or `"CLOSED"`
at export time (M5.6 close-incident lifecycle guard already
enforces the legal transitions). The exporter MUST refuse to
export an incident in `OPEN`, `WAITING_HUMAN`, or
`ACTION_SUBMITTED` and emit a `warnings` entry if any caller
attempts to.

### 7.2 `events` → `incidents/{incident_id}/events.json`

JSON array of all `events` rows for the incident. Owns the
per-incident event timeline. Per-row keys (sorted):

`id`, `incident_id`, `event_type`, `source_type`,
`payload_json`, `received_at`.

`payload_json` is preserved as recorded. Forbidden content
(§10) still applies — if the historical payload contains any
forbidden field, M7.5 must decide whether to redact-on-export
or reject-on-export. Default for M7.1 contract: **reject-on-
export with an explicit warning**, never silent redaction.

### 7.3 `recommendations` → `incidents/{incident_id}/recommendations.json`

JSON array of all `recommendations` rows for the incident.
Owns the per-incident GovernanceTruth snapshots and the cost /
operations / retrieval payloads. Per-row keys (sorted):

`id`, `incident_id`, `governance_truth_json`,
`operations_output_json`, `cost_output_json`,
`retrieval_evidence_json`, `model_version`, `policy_version`,
`created_at`.

The four JSONB blocks are preserved verbatim from
`recommendations`. M3.7's evidence-ref / payload contract
(`docs/product/M3_7_EVIDENCE_REF_CONTRACT.md`) already pins
their forbidden-fields list — the exporter does not have to
re-validate them, but it MUST refuse to write any payload that
contains a forbidden key (§10).

### 7.4 `policy_decisions` → `incidents/{incident_id}/policy_decisions.json`

JSON array of all `policy_decisions` rows. Owns the
per-incident PolicyDecision snapshots. Per-row keys (sorted):

`id`, `incident_id`, `recommendation_id`, `route`,
`risk_level`, `reason_code`, `policy_version`, `created_at`.

`recommendation_id` is the M3 beyond-RFC link from
`policy_decisions` to its `recommendations` row.

### 7.5 `human_decisions` → `incidents/{incident_id}/human_decisions.json`

JSON array of all `human_decisions` rows. Owns the
per-incident HumanSignedDecision snapshots. Per-row keys
(sorted):

`id`, `incident_id`, `user_id`, `decision_type`,
`selected_action_type`, `rationale`, `signed_at`.

`user_id` is the seeded demo identity from M2.5 / M2.6 (the
`X-Demo-User-Email`-resolved user). Not a credential.

### 7.6 `action_attempts` → `incidents/{incident_id}/action_attempts.json`

JSON array of all `action_attempts` rows. Owns the
per-incident action-attempt history. Per-row keys (sorted):

`id`, `incident_id`, `action_type`, `status`,
`request_payload_json`, `response_payload_json`, `created_at`,
`completed_at`.

`response_payload_json` carries the deterministic stockout
simulator's output (M5.3) and is JSON-safe by construction.

### 7.7 `observed_outcomes` → `incidents/{incident_id}/observed_outcomes.json`

JSON array of all `observed_outcomes` rows. Owns the
per-incident ObservedOutcome timeline. Per-row keys (sorted):

`id`, `incident_id`, `action_attempt_id`, `cost_actual`,
`sla_preserved`, `delay_hours`, `customer_impact`,
`outcome_status`, `recorded_at`.

ObservedOutcome rows are operational evidence (Boundary §2.7,
RFC §15.3 #3). They MUST NOT be tagged as benchmark truth in
the bundle.

### 7.8 `audit_logs` → `incidents/{incident_id}/audit_log.json`

JSON array of all `audit_logs` rows scoped to the incident.
Owns the per-incident audit timeline. Per-row keys (sorted):

`id`, `incident_id`, `entity_type`, `entity_id`,
`actor_type`, `actor_id`, `event_name`, `before_json`,
`after_json`, `created_at`.

The query is `entity_type = 'INCIDENT' AND incident_id = :id`
per the M6.2.0 audit-log scope generalization contract. Only
incident-scoped audit rows appear here. Network-scoped audit
rows (`entity_type = 'SUPPLY_NETWORK'`) are deliberately
out of scope for the per-incident bundle.

### 7.9 `evidence_exports` (later) → metadata.json + audit_log.json

`evidence_exports` is the M7.3a row that records *that the
bundle was exported*. It is **not** carried as its own bundle
file. Its salient fields appear in `metadata.json` (§6.2:
`source.origin`, `created_from`, `created_at`,
`operation_export_version`) and the corresponding audit row
(`event_name = "evidence.exported"`, written by M7.3b)
appears in `audit_log.json` like any other audit row.

### 7.10 Out-of-scope tables

`prompt_versions`, `llm_call_logs`, identity tables
(`organizations`, `roles`, `users`), and all configurable-twin
tables (`supply_networks`, `suppliers`, `warehouses`,
`carriers`, `customer_zones`, `inventory`, `cost_policies`,
`sla_policies`) are **not** carried in the per-incident
bundle. The bundle is incident-evidence, not a database
snapshot. Future slices may extend the contract if the demo
story requires them.

---

## 8. Truth separation rules

Every later M7 slice MUST preserve these truth-type boundaries:

- **OracleTruth is absent from product export.** No L1 oracle
  field, no `data/cases/` reference, no `oracle_correct` /
  `is_truth` tag appears in any bundle file or metadata
  field. Restated from RFC §15.3 #3 and Boundary §2.4.
- **GovernanceTruth comes only from
  `recommendations.governance_truth_json`.** No other DB
  column or computed value is allowed to alias as
  GovernanceTruth in the bundle. M3.7 already pins the shape;
  M7 only carries it verbatim.
- **PolicyDecision comes only from `policy_decisions`.** The
  bundle does not synthesize a "policy summary" from
  recommendations or audit rows.
- **HumanSignedDecision comes only from `human_decisions`.**
  No "default human decision" is fabricated for incidents
  that closed without one (use a deterministic
  `human_decisions.json: []` instead).
- **EffectiveDecision (if needed by the M7.4 review report)
  is a derived projection only.** It must be recomputed on
  read from the per-incident files; it MUST NOT be written
  back as a column on any DB row, MUST NOT overwrite
  GovernanceTruth, and MUST NOT be re-emitted as its own
  bundle file. The review report may render an
  EffectiveDecision summary line; the audit timeline must
  still reflect the underlying GovernanceTruth /
  PolicyDecision / HumanSignedDecision rows separately.
- **ObservedOutcome comes only from `observed_outcomes`.**
- **ObservedOutcome is operational evidence, not OracleTruth.**
  Restated from RFC §15.3 #3 and Boundary §2.7. The bundle
  MUST NOT tag any ObservedOutcome row with a
  benchmark-truth flag, and MUST NOT auto-promote any row
  into `data/cases/`.
- **AuditLog is the timeline / pointer record, not a payload
  duplicate.** The audit row's `before_json` / `after_json`
  remain the M3.1a / M3.7 / M5 minimum-shape pointers.
  Per-record evidence belongs in the corresponding payload
  file (recommendations, policy_decisions, etc.), not
  duplicated under the audit row.

---

## 9. Deterministic ordering rules

The exporter MUST produce byte-identical bundles for
byte-identical Postgres state. The ordering rules below are
the sole permitted ordering for each per-incident JSON array.

| File | Ordering |
|---|---|
| `events.json` | `received_at ASC, id ASC` |
| `recommendations.json` | `created_at ASC, id ASC` |
| `policy_decisions.json` | `created_at ASC, id ASC` |
| `human_decisions.json` | `signed_at ASC, id ASC` |
| `action_attempts.json` | `created_at ASC, id ASC` |
| `observed_outcomes.json` | `recorded_at ASC, id ASC` |
| `audit_log.json` | `created_at ASC, id ASC` |
| `metadata.json:incident_ids` | lexicographic ASC over `incidents.id` |

If a future schema change renames any of these columns, the
exporter MUST be updated in the same PR that renames the
column, and this contract MUST be amended in the same PR.

`(id ASC)` is the deterministic tie-breaker because all
operations tables use string ULID-like ids whose lexicographic
order is monotonic with creation order in practice; it is
chosen here only to break ties at sub-second resolution, not
as a primary sort key.

JSON keys within every object are sorted ASC. Floating-point
fields (`cost_actual`, `delay_hours`, `selected_estimated_cost`)
are written with Python's default `repr`-like canonicalization
provided by `json.dumps(..., sort_keys=True,
ensure_ascii=False, separators=(",", ":"))` — the M7.2b slice
will pin the exact serializer choice.

---

## 10. Forbidden fields / forbidden content

No bundle file (any `metadata.json`, any per-incident JSON,
any `review_report.md`, any `audit_report.md`) may contain
any of:

**L1 / oracle leakage:**

- `oracle_truth_id`
- `oracle_truth`
- `case_id`
- `evaluation_id`
- string paths beginning with `data/cases/` or pointing
  inside it
- string paths to `evaluation.py` or `src/evaluation.py`
- string paths to `action_code_mapper.py` or
  `src/action_code_mapper.py`
- raw L1 case content (any payload sourced from
  `data/cases/`)

**LLM / chain-of-thought leakage:**

- `chain_of_thought`
- `reasoning`, `thought_process`, `thoughts`
- `prompt`, `prompt_body`, `prompt_text`, `system_prompt`
- `llm_response`, `llm_raw_response`, `llm_completion`
- hidden reasoning traces or "behind the model" narration

**Secrets:**

- `api_key`, `apiKey`, `API_KEY`
- `secret`, `secret_key`, `client_secret`
- `provider_credentials`, `bearer_token`, `password`
- `Authorization` header values

**Behavioural forbiddens** (cannot appear as a side-effect
of the exporter):

- Automatic benchmark expansion: no exporter slice may
  *also* write a row into `data/cases/` or any oracle
  artifact.
- Production-as-truth claims: no field in any bundle file
  may assert that a production outcome equals or replaces
  benchmark truth.
- Showcase-bundle mutation: no exporter slice may modify
  any existing bundle directory under `bundles/`. The
  exporter creates new directories only.

If an upstream payload (e.g. `events.payload_json`) contains
a forbidden field at export time, the exporter MUST
reject-on-export and emit a `warnings` entry rather than
silently strip the field. Silent redaction would weaken the
audit trail.

---

## 11. Export root / overwrite policy

### 11.1 Export root

The intended export root for product evidence bundles is
`bundles/`, the same directory B5 already mounts read-only
(per `docker-compose.yml`). M7.5 confirms this; until then
M7.1 records the *intent* and the constraints, not the path
constant.

### 11.2 Bundle id namespacing

Product-exported bundle ids MUST be deterministic and
namespaced to avoid collision with any existing showcase or
research-side bundle id under `bundles/`. The intended
convention for `single_incident` bundles is:

```text
ops_export_<incident_id>_<stable_suffix>
```

where:

- `ops_export_` is the fixed namespace prefix and is the
  only prefix B5 / fixture tests need to recognise to
  classify a product export.
- `<incident_id>` is the source `incidents.id`.
- `<stable_suffix>` is a deterministic short suffix (e.g.
  the first 12 chars of a hash of `incident_id +
  exporter_version + created_at_minute`) — the exact
  algorithm is M7.2b's job; the contract only requires
  that it is deterministic for byte-identical input and
  collision-free against existing showcase bundle ids.

`demo_session` bundle ids, when implemented, will use a
parallel prefix (`ops_export_session_<session_id>_<suffix>`).
That prefix is reserved for the M7-future slice and is not
part of M7.1's invariant beyond name reservation.

### 11.3 Overwrite policy

The exporter MUST:

- Create a new bundle directory under
  `bundles/<bundle_id>/` and fail if `<bundle_id>` already
  exists. **No overwrite, no merge, no in-place update.**
- Never modify any file under any existing
  `bundles/<other_bundle_id>/` directory, regardless of
  whether that bundle is a showcase, a fixture, a previous
  product export, or anything else.
- Treat partial-write recovery (process killed mid-write)
  as M7.2b's responsibility. Acceptable strategies:
  write to a sibling temp dir and atomic-rename, or write
  to a final dir and rely on filesystem-level cleanup +
  retry. Either is acceptable so long as the
  no-overwrite invariant holds.

### 11.4 Read posture

B5 reads bundles read-only. M7 must not introduce any code
path on the B5 side (`backend/`, `frontend/`) that writes to
`bundles/`.

---

## 12. Compatibility policy

The M7.5 compatibility decision gate is the single chokepoint
for any potential B5-side change. The decision rules are:

1. **Pure-superset path (preferred).**
   If the M7.5 inspection confirms that a product evidence
   bundle as defined in §5 + §6 can be read by the unmodified
   B5 BFF (`backend/repository/bundle_repository.py` does not
   raise; `backend/models/bundle_models.py` does not reject;
   `backend/tests/test_route_scan_get_only.py` stays green;
   `backend/tests/` overall stays green), then **no B5 code
   change ships in M7**. `bundle_schema_version` stays
   `"1.0"`.

2. **MINOR additive path.**
   If the only B5 change required is adding optional fields
   to `backend/models/bundle_models.py` so the new
   `metadata.json` keys round-trip without `extra="forbid"`
   rejection, then a MINOR bump (`"1.0"` → `"1.1"`) is
   allowed. The bump must:
   - add only optional fields with safe defaults,
   - not change any existing required field's semantics,
   - keep the GET-only route-scan invariant green,
   - land in the same PR as the matching M7.6 fixture
     test.

3. **Stop-and-report path.**
   If M7.5 finds that the product bundle cannot be read by
   B5 without changing existing field semantics, dropping a
   B5 1.0 required field, adding a non-GET route, or
   modifying any read-path behaviour beyond an optional
   field addition, then the slice MUST stop and report.
   The required action is to amend this contract (and
   possibly the RFC) before any code lands. The slice MUST
   NOT:
   - add `POST` / `PUT` / `PATCH` / `DELETE` routes to
     `backend/`,
   - turn B5 into a runtime or an exporter,
   - mutate showcase bundles,
   - silently broaden B5's `bundle_schema_version`
     tolerance to swallow the breakage.

A MAJOR bump on `bundle_schema_version` is **not authorised**
by this contract. If M7 work appears to require one, that is
a stop-and-report event by definition.

### 12.1 Required compatibility checks for M7.5

M7.5 MUST run, at minimum, the following B5-side compatibility
checks before selecting a path. Each check has its own
pass/fail criterion; failing any check forces a path-2 (MINOR
additive) or path-3 (stop-and-report) outcome, never a silent
path-1 (pure-superset) declaration.

1. **Non-empty `variant_tags` compatibility.**
   B5 1.0 metadata pins `variant_tags` as ordered and
   non-empty (B5 Bundle Contract §3). M7.5 MUST verify, with
   an actual product-shape fixture, that:
   - the B5 metadata model accepts a non-empty
     `variant_tags` whose entries do not have matching
     `sessions/{tag}/` directories on disk (i.e. the
     `["operations_export"]` placeholder option from
     §6.1); **and**
   - `session_ids = {}` (or a partial map) is read without
     raising under that placeholder.
   If either sub-check fails, M7.5 must either land a MINOR
   additive B5 change that explicitly relaxes the constraint
   for product `bundle_kind` values, or stop and report.
2. **`source.kind` literal compatibility.**
   B5 1.0 closes `source.kind` to
   `"harness_repackage" | "fixture_builder" | "unknown"`
   (B5 Bundle Contract §3). M7.5 MUST verify that the
   chosen emitted value (`"operations_export"` or
   `"unknown"` per §6.1 / §6.2) is accepted by the B5
   metadata model **as it ships in `backend/`**, and not
   merely tolerated by a local relaxation. Specifically:
   - If the chosen path is path 1 (emit `"operations_export"`),
     M7.5 must add `"operations_export"` as a new accepted
     literal to the B5 metadata model in the same PR
     (MINOR additive path 2), since path 1 is not
     achievable without a B5 model change.
   - If the chosen path is path 2 (emit `"unknown"` and
     carry semantics elsewhere), M7.5 must verify that
     the B5 model already accepts `"unknown"` (it does
     per the B5 contract) and that no downstream B5 code
     branches on `"operations_export"` literally.
3. **`incidents/` and report siblings of `metadata.json`.**
   M7.5 MUST verify empirically that
   `backend/repository/bundle_repository.py` does not
   raise when it walks a bundle directory containing
   `incidents/`, `review_report.md`, or `audit_report.md`
   alongside `metadata.json`.
4. **`extra="forbid"` posture on B5 metadata models.**
   M7.5 MUST verify whether B5 metadata Pydantic models
   are configured `extra="forbid"`. If yes, any §6.2
   product-export field (e.g. `bundle_kind`,
   `incident_ids`, `organization_id`, `network_id`,
   `created_from`, `operation_export_version`,
   `b5_compatibility`) requires a MINOR additive change to
   the B5 model. M7.5 must record which fields cause
   forbid-rejection and ship the matching additive model
   change in the same PR as path 2.
5. **GET-only invariant.**
   `backend/tests/test_route_scan_get_only.py` MUST stay
   green across every M7 slice. No path under §12 may add
   a non-GET route to `backend/`.

If any of checks 1–4 push M7 into path 3 (stop-and-report),
the slice's deliverable is the report plus a contract
amendment, not a code workaround.

---

## 13. M7 implementation sequence

This is the corrected M7 sequence. Each row is the next
slice of work; nothing in this contract authorises any of
them to land before its predecessor.

| Slice | Title | Output | Touches |
|---|---|---|---|
| **M7.1** | Product Evidence Export Contract | This file. | `docs/product/PRODUCT_EVIDENCE_EXPORT_CONTRACT.md` only. |
| **M7.2a** | Read-only Evidence Snapshot Collector | `backend_ops/app/services/evidence_snapshot.py` (DB → in-memory snapshot, no filesystem write, no HTTP). | `backend_ops/app/services/`, `backend_ops/tests/`. |
| **M7.2b** | Route-free Exporter Package | `backend_ops/app/exporters/evidence_bundle/` (snapshot → on-disk bundle directory, no HTTP). | `backend_ops/app/exporters/`, `backend_ops/tests/`, `bundles/` (new dirs only, never mutating existing). |
| **M7.3a** | `evidence_exports` Persistence | New SQLAlchemy model + Alembic migration. | `backend_ops/app/models/`, `backend_ops/alembic/versions/`. |
| **M7.3b** | Single Incident Export Endpoint | `POST /ops/incidents/{incident_id}/export-bundle` route + service wiring + audit row + `evidence_exports` row. | `backend_ops/app/routers/`, `backend_ops/app/services/`, `backend_ops/tests/`. |
| **M7.4** | Review / Audit Report Renderer | `review_report.md` / `audit_report.md` template-based renderer. Fact-grounded, no thesis-style narration. | `backend_ops/app/exporters/evidence_bundle/`, `backend_ops/tests/`. |
| **M7.5** | B5 Compatibility Decision Gate | Decision note + gate test. | `docs/product/`, possibly `backend/models/bundle_models.py` (MINOR additive only, see §12 path 2). |
| **M7.6** | Export Fixture + B5 Read Tests | Fixture bundle + B5-reads-exported-bundle test + GET-only route scan still green. | `backend/tests/` (read fixture), `backend_ops/tests/` (export fixture), `bundles/` (new fixture dir). |
| **M7.7** | Operator Export UI | `frontend_ops/` export trigger button + status panel. | `frontend_ops/src/`, `frontend_ops/src/__tests__/`. |
| **M7.8** | End-to-End Demo Runbook | `docs/product/M7_8_DEMO_RUNBOOK.md`. | `docs/product/` only. |
| **M7.9** | Optional DB Role / Grant Hardening | App-role grant restrictions for `audit_logs` / `evidence_exports`. | `backend_ops/alembic/versions/`, `docs/product/`. Optional. |

The corrected sequence diverges from Roadmap v1.1 §10's
table by splitting M7.2 into M7.2a (read-only collector) and
M7.2b (route-free exporter package), and by splitting M7.3
into M7.3a (persistence) and M7.3b (endpoint). This split is
a Roadmap-side adjustment within the engineering plan and does
not change product meaning, so per the conflict-resolution
rule (§2) the Roadmap-side adjustment is allowed.

---

## 14. Acceptance criteria for M7.1

This slice (M7.1) is complete if and only if:

- [x] `docs/product/PRODUCT_EVIDENCE_EXPORT_CONTRACT.md` exists.
- [x] The contract defines the DB → bundle mapping for
      every M2–M6 incident-centric table (§7).
- [x] The contract protects B5 GET-only (§1, §11.4, §12).
- [x] The contract protects L1 / OracleTruth (§8, §10).
- [x] The contract states `evidence_exports` is required in
      M7.3a, not optional (§3.1, §13).
- [x] The contract states no implementation lands in M7.1
      (§1, §3.2).
- [x] **Working-tree expectations** (this file is the only
      change):
      - Before staging, `git status --short` shows only
        `?? docs/product/PRODUCT_EVIDENCE_EXPORT_CONTRACT.md`
        (the untracked new doc). No tracked file appears.
      - `git diff --name-only` is empty (it lists tracked
        modifications, of which there are none).
      - `git diff --cached --name-only` is empty unless the
        new doc has been intentionally staged.
      - If staged, `git diff --cached --name-only` may show
        only `docs/product/PRODUCT_EVIDENCE_EXPORT_CONTRACT.md`.
- [x] No code file is changed.
- [x] No existing bundle is changed.
- [x] No HTTP route is added.
- [x] No Alembic migration is added.
- [x] No `frontend/` or `frontend_ops/` file is changed.
- [x] No L1 research-core file is read or written by any
      change in this slice.

If any of the above fails, the slice MUST be reverted or the
divergence reported, not patched silently.

---

## 15. Stop-and-report conditions

Subsequent M7 slices (M7.2a onward) MUST stop and report
rather than work around any of:

- B5 1.0 pure-superset compatibility appears impossible
  without changes to `backend/`.
- The existing B5 bundle contract cannot tolerate the
  product export additions without breaking an invariant.
- Any requirement would force a `POST` / `PUT` / `PATCH` /
  `DELETE` route into `backend/`.
- Any requirement would force reading or writing the L1
  research core (`data/cases/`, `evaluation.py`,
  `src/evaluation.py`, `action_code_mapper.py`,
  `src/action_code_mapper.py`).
- Any requirement would turn `ObservedOutcome` into
  `OracleTruth`.
- Any requirement would require a real LLM provider, API
  key, or secret.
- Any layout decision risks mutating an existing
  showcase bundle under `bundles/`.

When a stop-and-report condition is hit, the slice's
deliverable is the report, not the partial implementation.

---

*End of M7.1 Product Evidence Export Contract. Next slice:
**M7.2a — Read-only Evidence Snapshot Collector**.*
