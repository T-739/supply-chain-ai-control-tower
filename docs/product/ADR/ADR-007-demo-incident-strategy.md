# ADR-007: Demo Incident Strategy

## Status

Accepted (M0.5). Resolves RFC §25 Q7. **Specializes** the RFC §16.3 demo
script ordering for v0.1; the RFC product principles are unchanged.

## Context

The product needs a primary demo incident type that can be told end-to-end
in the 8–10 minute portfolio walkthrough (M8.4). Two scenarios are within
scope of the RFC's logistics / e-commerce fulfillment positioning:

- **Stockout** — inventory gap at a warehouse threatens an SLA window;
  candidate actions are `TRANSFER` (move stock from another warehouse),
  `EXPEDITE` (fast replenishment), `COMPENSATE` (offer the customer
  something), or `NO_ACTION`.
- **Carrier delay** — a carrier's lane is degraded; candidate actions are
  re-route, escalate, compensate, or accept.

The RFC §16.3 demo script currently emphasizes carrier delay. Walking the
two scenarios end-to-end against the rules-first kernel (ADR-006) shows
that stockout is easier to make crisp:

- The bounded action set maps cleanly onto a small inventory-and-warehouse
  twin.
- "Inventory gap → candidate warehouses → SLA risk → cost trade-off" is a
  legible chain of evidence for a non-specialist reviewer.
- Carrier delay introduces an extra layer (carrier capacity, lane status)
  that adds narrative load without adding governance value for the first
  demo.

## Decision

The first demo incident type is **stockout**. Carrier delay is the second
priority and is added only after the stockout end-to-end path is stable.

This intentionally **revises the RFC §16.3 demo script emphasis** from
carrier delay to stockout for v0.1. All other RFC product principles
(governance truth, policy gate, human signed decision, observed outcome,
audit trail, evidence export) stand unchanged. Only the demo-scenario
ordering is specialized by this ADR.

Rollout:

- M1.7 seeds 5–10 sample stockout incidents, including one full-walkthrough
  seed.
- M3.3 implements the stockout rules kernel.
- M6.6 generates stockout incidents from a configurable network.
- M6.9 ships the stockout-first reproducible demo dataset.
- M8.4 demo script is rewritten around stockout.
- Carrier delay is introduced as a second incident type **after M6** when
  the stockout path is stable; no earlier slice may add carrier-delay
  rules to the kernel.

## Rationale

- Stockout matches the RFC's stated primary user (e-commerce / fulfillment
  ops manager) more directly than carrier delay.
- A bounded, deterministic action set keeps the rules-first kernel
  (ADR-006) genuinely demoable without an LLM.
- Sequencing avoids splitting attention across two scenarios before either
  is stable; carrier delay benefits from the network model that M6
  introduces, so deferring it costs nothing.

## Consequences

- The RFC §16.3 wording is now superseded for v0.1 by this ADR. A future
  RFC revision should record the change inline; until then, this ADR is
  the binding source.
- Seed data, recommendation kernel, evidence refs, demo dataset, and demo
  script are all stockout-shaped through M6.
- Adding carrier delay later does not break the stockout path: the
  recommendation kernel dispatches by `incident_type`; rules for one type
  are isolated from rules for another.
- The RFC §10.4 `events.source_type` enum (`CSV | WEBHOOK | MANUAL |
  MOCK_CONNECTOR`) and `action_attempts.action_type` enum (`EXPEDITE |
  TRANSFER | COMPENSATE | NO_ACTION`) are sufficient for stockout; no enum
  changes are needed in M1–M5.
- The carriers table is still present in M6.1 (per the Roadmap §10
  reminder), even though carrier-delay incidents are not implemented in
  M6.

## Non-goals

- Replacing carrier delay entirely; it is deferred, not deleted.
- Adding more than two incident types in v0.1.
- Building a generic incident-type plug-in framework; the kernel dispatches
  by type with simple, explicit code.

## Follow-up checks

- M1.7 seed test confirms stockout incidents are seeded; no carrier-delay
  data is seeded by default.
- M3.3 stockout kernel test passes; no carrier-delay branch exists.
- M6.6 stockout incident generation test passes against a sample network.
- M8.4 demo script uses stockout and runs end-to-end against the local
  Compose stack.
- A future "M6+ carrier delay" slice, when proposed, must reference this
  ADR and confirm that the stockout path is stable before adding the
  second type.
