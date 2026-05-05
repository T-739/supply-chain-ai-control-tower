# Productization Roadmap Addendum — M6.0 Demo Readiness Gate

**Status:** Accepted (sequencing-only adjustment).
**Date:** 2026-05-04.
**Parent document:**
[PRODUCTIZATION_ROADMAP_v1_1.md](../PRODUCTIZATION_ROADMAP_v1_1.md).
**Companion document:**
[M6_0_DEMO_READINESS_CLOSEOUT.md](M6_0_DEMO_READINESS_CLOSEOUT.md).

---

## 1. Roadmap v1.1 remains valid

This addendum does **not** rewrite Roadmap v1.1. The milestone
structure, completion criteria, and product principles in the
parent roadmap continue to apply. Carrier delay remains second
priority per ADR-007. The M6 configurable-twin destination
(network model + twin-driven stockout generation + twin-context
recommendation) is unchanged.

---

## 2. Insertion: a pre-domain-expansion gate after M5

A new slice was inserted between M5 and the M6 configurable-twin
work:

> **`M6.0 — Demo Readiness Gate`** — fresh-checkout demo
> reliability hardening (Compose healthcheck for `operations_api`,
> `operator_console` waits on healthy `operations_api`,
> migration + seed runbook, gated live M5 route smoke test against
> real Postgres).

This slice is complete. See
[M6_0_DEMO_READINESS_CLOSEOUT.md](M6_0_DEMO_READINESS_CLOSEOUT.md)
for what landed, what did not land, and the test evidence.

The slice was **not** original Roadmap M6.1. No network table,
migration, CRUD, import, mock webhook, twin-driven generation,
twin-context recommendation, evidence export, real LLM, or
production auth was added. The `/ops` route surface remains the
exact 11-route shape that closed M5.

---

## 3. Original M6.1 Network Tables is deferred by one slice, not cancelled

Original Roadmap v1.1 M6.1 — Network Tables (`networks`,
`suppliers`, `warehouses`, `carriers`, `customer_zones`,
`inventory`, `SLA`, `cost_policies`) **remains not started**. It
is deferred by exactly one slice (so that M6.0 can land first);
its scope, completion criteria, and downstream dependencies
(M6.2 CRUD, M6.3 / M6.4 imports, M6.5 mock webhook, M6.6 twin-driven
generation, M6.7 twin-context recommendation, M6.8 config UI,
M6.9 demo dataset) are unchanged.

---

## 4. Reason for inserting M6.0

Demo reliability before schema expansion. Specifically:

- A fresh-checkout reviewer should be able to drive the supervised
  stockout loop end-to-end against real Postgres without spelunking
  the test suite.
- M4 / M5 closed with known hardening follow-ups (Compose health,
  explicit migration + seed runbook, live-route smoke). Pulling
  those forward into a dedicated gate keeps the M6 configurable
  -twin work honest: when network tables land, the demo path they
  extend is already known to work.
- This avoids compounding risk: a configurable-twin schema change
  layered on top of an unverified demo path is harder to debug
  than the same schema change layered on a known-good baseline.

---

## 5. Future naming

Going forward:

| Phase | Name | Status |
|---|---|---|
| Pre-domain-expansion gate | **`M6.0 — Demo Readiness Gate`** | **Complete** |
| Original Roadmap v1.1 M6.1 | **`M6.1 — Network Tables Foundation`** | Not started |
| Original Roadmap v1.1 M6.2 → M6.9 | (unchanged) | Not started |

If commit history or in-progress notes referenced the demo-readiness
slice as **`M6.1a — Compose / Live DB / Demo Readiness Hardening`**,
treat that label as an **alias only** for `M6.0 Demo Readiness
Gate`. The two names refer to the same slice; new documents and
future commit messages should use `M6.0`.

The runbook file itself
([M6_1_DEMO_READINESS_RUNBOOK.md](M6_1_DEMO_READINESS_RUNBOOK.md))
keeps its filename for now; the closeout doc and this addendum
record the canonical name. A future slice may rename the file if
there is an independent reason to touch it; renaming alone is not
worth a churn commit.

---

*End of Roadmap Addendum. Roadmap v1.1 stands; only the M6 entry
sequence is adjusted by one slice to land a demo-readiness gate
ahead of the network-tables foundation.*
