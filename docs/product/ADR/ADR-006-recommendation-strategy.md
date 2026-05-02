# ADR-006: Recommendation Strategy

## Status

Accepted (M0.5). Resolves RFC §25 Q6.

## Context

The product's first recommendation must:

- be deterministic enough to demo and to test;
- produce an immutable `GovernanceTruth` per recommendation;
- carry evidence refs that the Operator Console can render;
- record `prompt_version` and LLM call metadata when an LLM is involved;
- not depend on `data/cases/`, `evaluation.py`, or `action_code_mapper.py`
  at request time (per `PRODUCTIZATION_BOUNDARY.md` §2.4).

The existing Path B / Path C runtime under `src/` is research-grade,
artifact-driven, and tightly coupled to the L1 oracle workflow. Wiring it
into the live Operations API request path would import research-core
behavior and L1 dependencies into the product runtime, in violation of the
boundary.

## Decision

The first product recommendation path is a **new, deterministic,
rules-first product recommendation kernel**, built fresh under
`backend_ops/`. The existing Path B / Path C runtime is read-only reference
during the early product slices.

- The kernel is rules-first: deterministic logic over incident type,
  inventory gap, candidate warehouses, SLA policy, and cost assumptions.
- Allowed first-version actions for stockout (per RFC §10.4
  `action_attempts.action_type`): `EXPEDITE`, `TRANSFER`, `COMPENSATE`,
  `NO_ACTION`.
- The kernel produces a `GovernanceTruth` snapshot stored in
  `recommendations.governance_truth_json` and is **immutable per
  recommendation row**.
- An LLM provider seam (M3.7) exists as an interface only; the kernel runs
  rules-first and the LLM is optional. When the LLM is invoked, the call
  is logged with `model`, `prompt_version`, `token_estimate`, `latency_ms`
  (M3.10) and the prompt is registered (M3.9).
- During M1–M3, **Path B/C runtime is not wired into Path P.** No
  `backend_ops/` request handler imports from `src/event_loop_c.py`,
  `src/session/`, `src/agent_memory/`, `src/adaptive/`, `src/correlator/`,
  or `src/replan/`.

## Rationale

- A fresh rules-first kernel is the smallest thing that gives the demo a
  governed recommendation with explicit evidence refs and an immutable
  GovernanceTruth.
- Rules-first means the demo is reproducible without any API key or model
  download; the LLM seam preserves the upgrade path.
- Keeping Path B/C out of the request path protects the L1 isolation
  boundary and lets Path B/C continue to evolve as the research / evidence
  runtime without entangling the product write path.
- The decision is reversible: if a future milestone genuinely needs Path
  B/C behavior in the product runtime, the work to extract a shared
  decision kernel is bounded and explicit, and would be governed by a new
  ADR.

## Consequences

- M3.3 (stockout rules kernel) lives under `backend_ops/.../recommendation/`,
  not under `src/`.
- M3.9 (prompt registry) and M3.10 (LLM call log placeholder) are required
  even before any LLM is actually called, so the prompt-versioning posture
  is in place from the first recommendation.
- The recommendation immutability test (M3.8) holds for every milestone
  from M3 onward.
- Any future "use Path C overlay in Path P" work requires a new ADR and an
  explicit human-approved slice; it does not fit into M1–M3.
- `evidence_refs` for stockout include at minimum: stockout context,
  inventory gap by SKU/warehouse, candidate warehouses, customer-zone
  impact, and the cost / SLA assumptions used. The exact field shape is
  pinned in M3.6 against RFC §10.4.

## Non-goals

- LLM-direct execution of business actions. LLMs may propose; the
  deterministic kernel and policy gate route; humans sign.
- Wiring Path B (`src/event_loop.py`) or Path C (`src/event_loop_c.py`)
  into the product write path in v0.1.
- A shared decision kernel package (`packages/decision_kernel/` per RFC
  §4.D2) in v0.1 — that is a v0.2+ refactor.
- Any auto-promotion from product recommendations to benchmark cases.

## Follow-up checks

- M3.1 truth-schema PR carries the RFC §10.4 mapping for
  `recommendations`, `policy_decisions`, and the GovernanceTruth /
  EffectiveDecision split.
- M3.3 stockout kernel: integration test produces a deterministic
  recommendation for a fixed seed.
- M3.8 immutability test: override / rerun does not mutate prior
  `governance_truth_json`.
- M3.9 prompt registry test: prompt metadata fields are present even when
  no LLM is configured.
- "No L1 read from runtime" check: no `backend_ops/` runtime module
  imports from `data/cases/`, `evaluation.py`, `src/evaluation.py`,
  `action_code_mapper.py`, or `src/action_code_mapper.py`.
