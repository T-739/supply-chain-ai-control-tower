# M3.7 Evidence Refs / Recommendation Payload Contract

**Slice:** M3.7 — Evidence-ref / payload hardening for the M3
recommendation run path.
**Status:** Hardening + tests only. **No new route, no migration, no
prompt registry, no LLM, no action, no outcome.**
**Date:** 2026-05-03.
**Companion documents:**
[M3_TRUTH_RECOMMENDATION_CONTRACT.md](M3_TRUTH_RECOMMENDATION_CONTRACT.md)
(M3.1a contract);
[M3_1B_SCHEMA_MAPPING.md](M3_1B_SCHEMA_MAPPING.md) (M3.1b Pydantic
schema mapping);
[M3_2_FIELD_MAPPING.md](M3_2_FIELD_MAPPING.md) (M3.2 DB field map);
[ADR/ADR-006-recommendation-strategy.md](ADR/ADR-006-recommendation-strategy.md)
(rules-first kernel; LLM seam optional).

This file pins the **payload-shape contract** for the four JSONB
columns on `recommendations` plus the `audit_logs.after_json` shape
for the `recommendation.run` event. Every later M3 (and M5, M7)
slice that touches these payloads must agree with this contract or
amend it explicitly. The matching tests live in
`backend_ops/tests/test_recommendation_evidence_contract_m3.py`.

---

## 1. Scope and non-scope

**In scope (M3.7):**

- Lock the minimum-shape contract for the four `recommendations`
  JSONB columns and the `audit_logs.after_json` shape for
  `recommendation.run`.
- Add `operations_output_json.rationale_summary` (closed-vocabulary,
  paired 1:1 with `rationale_code`) so a downstream reader can
  render a one-line "why" without re-deriving it from the code.
- Add a focused test module that locks every required field, every
  forbidden field, and every "no L1 / no LLM / no chain-of-thought"
  rule.

**Out of scope (deferred to later slices):**

- No new HTTP route. The M3.6b 9-route surface is unchanged.
- No new DB migration. Alembic head stays `0005_recommendations`.
- No `prompt_versions` (M3.9), no `llm_call_logs` (M3.10), no
  `action_attempts` / `observed_outcomes` (M5), no
  `evidence_exports` / B5 bundle writing (M7).
- No `frontend_ops/`. No `IncidentDetailResponse` change.
- No new repository. No model change.
- No recommendation read route — `GET /ops/incidents/{id}/recommendations`
  remains an M4-window decision per the M3.1a contract §7.

---

## 2. Source-of-truth & evidence semantics

- **`Recommendation` is the evidence-bearing record.** The four
  JSONB columns plus `model_version` / `policy_version` / `created_at`
  are the durable, immutable snapshot of what the kernel and the
  policy gate produced at run time.
- **`AuditLog` for `recommendation.run` is a pointer**, not a
  payload duplicate. It carries the run-pair ids plus the policy
  decision summary, so the future audit timeline can reconstruct
  the sequence of events without re-walking the recommendation
  payload.
- **Evidence refs are stable identifiers, not natural-language
  reasoning.** Strings such as `incident:<id>`, `event:<id>`,
  `stockout_units`, `sla_hours_remaining`, `alternate_warehouse`,
  `expedite_available`, `revenue_at_risk`, `cost_estimate`. No
  free-form prose. No LLM-generated chain-of-thought.
- **Production evidence refs are operational evidence, not
  OracleTruth.** Per RFC §6.5 / §15.3 #3 and
  `PRODUCTIZATION_BOUNDARY.md` §2.4 / §2.7, observed production
  evidence may inform memory but never auto-becomes OracleTruth.
  M3.7 does not change that posture.
- **`retrieval_evidence_json.mode == "rules_only_no_retrieval"`.**
  M3 is rules-first per ADR-006; no retrieval / RAG claim is made.
  A future LLM-augmented kernel may emit a different mode but only
  via a slice that updates this contract in the same PR.
- **No B5 bundle writing in M3.7.** B5 stays GET-only per
  `PRODUCTIZATION_BOUNDARY.md` §2.1; bundle writing is M7's
  exporter, not anything M3 does.

---

## 3. `governance_truth_json` minimum-shape contract

Stored in `recommendations.governance_truth_json` (RFC §10.4 +
M3.2). Validated on the kernel side by the M3.1b
`GovernanceTruth` Pydantic model (`extra="forbid"`, `frozen=True`),
so the JSONB shape cannot drift silently.

| Field | Type | Notes |
|---|---|---|
| `risk_level` | `Literal["LOW", "MEDIUM", "HIGH"]` | Mirrors the M3.4 kernel risk classifier. |
| `recommended_action` | `Literal["EXPEDITE", "TRANSFER", "COMPENSATE", "NO_ACTION"]` | Bounded action set per ADR-006. |
| `recommended_candidate_type` | `str` (locked to `"RULE_BASED_STOCKOUT_ACTION"` for M3) | Stable identifier — distinguishes rule-kernel candidates from any future LLM-generated candidate. |
| `governance_version` | `str` (locked to `STOCKOUT_RULES_MODEL_VERSION = "stockout_rules_v1"` for M3) | Versions the kernel that produced this snapshot. |
| `evidence_refs` | `list[str]` | Stable identifiers; see "Evidence ref ordering" below. |

### Evidence ref ordering and content

`governance_truth_json.evidence_refs` MUST:

1. Include `incident:<incident_id>` exactly once.
2. Include `event:<latest_event_id>` exactly once **iff** the
   incident has at least one event. Latest is picked
   deterministically by `received_at ASC, id ASC` (per the M3.6a
   service helper).
3. Include at least one stockout-rule evidence ref from the closed
   set: `stockout_units`, `affected_order_count`,
   `sla_hours_remaining`, `alternate_warehouse`,
   `expedite_available`, `revenue_at_risk`, `cost_estimate`.
4. Be **stable / deterministic**: same input → byte-identical
   list, including ordering. Caller-supplied refs come first
   (preserving order); kernel-derived refs follow in canonical
   order (per `_build_evidence_refs` in
   `kernels/stockout_rules.py`).
5. Have **no duplicates** (first occurrence wins).
6. Contain only stable identifier strings — no free-form prose, no
   LLM text, no chain-of-thought.

### Forbidden in `governance_truth_json`

- No `chain_of_thought`, `reasoning`, `thought_process`, `prompt`,
  `llm_response`, `prompt_version_id`, or `llm_call_log_id`
  fields. (LLM / prompt fields belong to M3.9 / M3.10 if added at
  all, and would require a contract update first.)
- No execution / outcome fields (`execution_status`, `executed_at`,
  `action_attempt_id`, `observed_outcome`, etc.) — those belong to
  M5.

---

## 4. `operations_output_json` minimum-shape contract

| Field | Type | Notes |
|---|---|---|
| `incident_type` | `str` (locked to `"stockout"` for M3) | Today the kernel only handles stockouts; carrier delay is M6+. |
| `stockout_units` | `int >= 0` | From the latest event payload. |
| `affected_order_count` | `int >= 0` | From the latest event payload (default 0). |
| `recommended_action` | `Literal["EXPEDITE", "TRANSFER", "COMPENSATE", "NO_ACTION"]` | Mirrors `governance_truth.recommended_action`. |
| `risk_level` | `Literal["LOW", "MEDIUM", "HIGH"]` | Mirrors `governance_truth.risk_level`. |
| `rationale_code` | `str` (one of the closed `STOCKOUT_RATIONALE_*` constants) | Closed vocabulary. |
| `rationale_summary` | `str` (one of the closed `_STOCKOUT_RATIONALE_SUMMARIES` values) | M3.7 addition. Closed mapping in `kernels/stockout_rules.py`. Short, deterministic, no chain-of-thought. |

### Forbidden in `operations_output_json`

- No `chain_of_thought`, `prompt`, `llm_response`, `reasoning`
  prose, or any other LLM-shaped field.
- No `action_attempt_id`, `executed_at`, `outcome` fields.

---

## 5. `cost_output_json` minimum-shape contract

| Field | Type | Notes |
|---|---|---|
| `candidate_costs` | `dict[str, float]` keyed by the four bounded actions | Includes deterministic default costs (transfer 100.0, expedite 250.0, compensate 75.0, no_action 0.0) when caller-supplied estimates are absent. |
| `selected_action` | `Literal["EXPEDITE", "TRANSFER", "COMPENSATE", "NO_ACTION"]` | Mirrors `operations_output_json.recommended_action`. |
| `selected_estimated_cost` | `float >= 0.0` | The cost for the selected action from `candidate_costs`. |

### Rules

- Cost defaults stay deterministic. Same input → same `candidate_costs`.
- No external calls. No L1 read. No retrieval / oracle data.
- No `payment_processor`, `vendor_api`, or any I/O-shaped field.

---

## 6. `retrieval_evidence_json` minimum-shape contract

| Field | Type | Notes |
|---|---|---|
| `mode` | `Literal["rules_only_no_retrieval"]` for M3 | Locked. A future kernel may emit a different value but only via a slice that updates this contract. |
| `evidence_refs` | `list[str]` | Same shape as `governance_truth_json.evidence_refs` (today they are byte-identical because the kernel emits the same list to both). |
| `kernel_version` | `str` (locked to `STOCKOUT_RULES_MODEL_VERSION = "stockout_rules_v1"` for M3) | Mirrors `recommendations.model_version` for the same row. |

### Rules

- `mode` is the discriminator. `"rules_only_no_retrieval"` declares
  that the kernel did **not** consult any retrieval store, RAG
  index, vector DB, or oracle dataset.
- No L1 paths (`data/cases/...`), no bundle paths (`bundles/...`),
  no file paths of any kind.
- `evidence_refs` is a deterministic subset/superset of
  `governance_truth_json.evidence_refs` — for M3 they are the
  same list, asserted by a kernel test.

---

## 7. `audit_logs.after_json` minimum-shape contract for `recommendation.run`

Per the M3.1a contract §6 the M3 audit vocabulary grows by exactly
one name (`recommendation.run`) and `policy.decided` is **not**
introduced. The audit row's `after_json` is a compact pointer, not
a payload duplicate.

### Required keys

| Key | Type | Notes |
|---|---|---|
| `incident_id` | `str` | The incident the run was triggered against. |
| `recommendation_id` | `str` | The newly-written `recommendations.id`. |
| `policy_decision_id` | `str` | The newly-written `policy_decisions.id`. |
| `policy_route` | `Literal["AUTO_EXECUTE", "HUMAN_REQUIRED"]` | Mirrors `policy_decisions.route`. |
| `risk_level` | `Literal["LOW", "MEDIUM", "HIGH"]` | Mirrors `policy_decisions.risk_level`. |
| `policy_version` | `str` | Mirrors `policy_decisions.policy_version`. |
| `reason_code` | `str` (one of the closed `POLICY_REASON_*` constants) | Mirrors `policy_decisions.reason_code`. |
| `model_version` | `str` | Mirrors `recommendations.model_version`. |

### Forbidden keys

- `governance_truth_json` (full payload — duplicates the
  `recommendations` row).
- `operations_output_json` (full payload).
- `cost_output_json` (full payload).
- `retrieval_evidence_json` (full payload).
- `chain_of_thought`, `reasoning`, `prompt`, `llm_response`.
- `event_payload` / raw event payload from any event the kernel
  read.

### Other rules

- Exactly **one** `audit_logs` row per successful
  `POST /run-recommendation` call. No second `policy.decided`
  audit row in M3.
- Audit append-only at service / repo / DB layer (the M2.10
  trigger continues to enforce DB-level immutability).

---

## 8. `RunRecommendationResponse` shape (unchanged)

The M3.6b endpoint returns the M3.1b `RunRecommendationResponse`:

| Field | Type | Notes |
|---|---|---|
| `recommendation` | `RecommendationRead` | Includes typed `governance_truth: GovernanceTruth` and the three JSON payload blocks. |
| `policy_decision` | `PolicyDecisionRead` | Includes the beyond-RFC `recommendation_id` linking back to the recommendation. |
| `audit_event_name` | `Literal["recommendation.run"]` | Defaulted from the M3.1b constant. |

### Response forbidden fields (negative shape)

- No raw `AuditLog` (audit reads stay behind
  `GET /ops/incidents/{id}/audit`).
- No `action_attempt`, `observed_outcome`, `prompt_versions`,
  `llm_call_logs`, `bundle_path`.
- The endpoint must not mutate `incident.status`.

---

## 9. M3.7 changes — minimal

- `backend_ops/app/kernels/stockout_rules.py`:
  - Added a private closed mapping `_STOCKOUT_RATIONALE_SUMMARIES`
    paired 1:1 with the existing `STOCKOUT_RATIONALE_*` codes.
  - Added `rationale_summary` to `operations_output_json`,
    looked up from that mapping. Empty string is only possible if
    the rationale code is absent from the mapping — locked by a
    kernel test.
- `docs/product/M3_7_EVIDENCE_REF_CONTRACT.md`:
  - This file.
- `backend_ops/tests/test_recommendation_evidence_contract_m3.py`:
  - Locks every required key, every forbidden key, every
    deterministic-ordering rule, and every "no L1 / no LLM / no
    chain-of-thought" boundary.

No DB model, migration, repository, route, service, or schema
module was changed. No prompt registry, LLM seam, action, or
outcome was added.

---

## 10. Follow-ups for M3.8

1. **DB-level immutability hardening.** Mirror the M2.10 pattern
   onto `recommendations` (and probably `human_decisions` per the
   M2 closeout audit risk M-2). The M3.7 contract pins the
   immutable shape; M3.8 can add the matching trigger.
2. **Live-DB rerun-immutability test.** With the contract locked,
   M3.8 can add a live test that runs the endpoint twice against
   real Postgres and asserts the prior row's `governance_truth_json`
   is byte-identical after the second run.
3. **Reason-code DB CHECK.** With the closed `POLICY_REASON_CODES`
   tuple and this contract locking it, M3.8 may add
   `ck_policy_decisions_reason_code`.
4. **Recommendation read route.** Per the M3.1a contract §7, M4
   prefers a dedicated read route. M3.7 still does not add it; M4
   owns the slot.
5. **`prompt_versions` / `llm_call_logs`.** M3.9 / M3.10 own
   these. The M3.7 forbidden-keys lists above will need an update
   if/when those fields legitimately land on `audit_logs.after_json`
   or on the JSONB payloads.

---

*End of M3.7 evidence-ref / payload contract.*
