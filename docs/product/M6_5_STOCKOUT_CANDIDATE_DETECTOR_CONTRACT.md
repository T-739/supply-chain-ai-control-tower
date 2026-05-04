# M6.5 Stockout Candidate Detector Foundation — Contract

**Slice:** M6.5 — Stockout Candidate Detector Foundation.
**Status:** Route-free, write-free product-domain detector.
**Date:** 2026-05-04.
**Source of truth:**
- RFC §10.2 + §12 — configurable twin tables and user-configurable
  twin objects.
- Roadmap v1.1 §9 — M6 stockout-first direction.
- [M6_1_NETWORK_TABLES_FIELD_MAPPING.md](M6_1_NETWORK_TABLES_FIELD_MAPPING.md)
  — `inventory.quantity_on_hand`, `reorder_point`, `safety_stock`
  field semantics.
- [M6_3_NETWORK_SEED_FIXTURES_CONTRACT.md](M6_3_NETWORK_SEED_FIXTURES_CONTRACT.md)
  — the deterministic seed rows the detector reasons against
  (the M6.3 low-stock fixture is `SKU_DEMO_LOW` at
  `wh_demo_east`, qty `5`, reorder point `20`, safety stock
  `10`).
- [M6_4_CHILD_RESOURCE_READ_API_CONTRACT.md](M6_4_CHILD_RESOURCE_READ_API_CONTRACT.md)
  — the M6.4 inventory read helper the detector calls.
- [PRODUCTIZATION_BOUNDARY.md](PRODUCTIZATION_BOUNDARY.md) — B5
  GET-only, `/ops` POST-only writes, no L1 read, no real LLM.
- [ADR/ADR-007-demo-incident-strategy.md](ADR/ADR-007-demo-incident-strategy.md)
  — stockout-first; carrier delay deferred.

---

## 1. Reason for this slice

M6.4 made the configurable twin readable over HTTP. The next
domain-expansion slice the roadmap calls for is **stockout
generation from inventory** (M6.6). Before generating an
incident, the system needs a deterministic, reviewable rule for
"which inventory row counts as low-stock right now". That rule
is the M6.5 detector.

Keeping the detector route-free and write-free in M6.5 means:

- the rule is unit-testable in isolation against the M6.3 seed
  fixtures;
- M6.6 can choose how an incident is materialised
  (operator-triggered route, scheduled job, mock webhook) without
  re-deriving the rule;
- the detector cannot prematurely create incidents, events, or
  audit rows before the M6.6 contract pins the audit-event name,
  the actor identity, and the incident lifecycle.

## 2. Decision

Add a pure module
`backend_ops/app/services/stockout_candidates.py` that exposes:

- `detect_stockout_candidates(session, network_id) -> list[StockoutCandidate]`
- a frozen `StockoutCandidate` dataclass with the closed shape.

Plus a matching read schema module
`backend_ops/app/schemas/stockout_candidates.py` with:

- `StockoutCandidateRead` — Pydantic v2, `extra="forbid"`,
  `from_attributes=True`, closed Literal vocabulary on
  `severity_hint` and `reason_code`.
- `ListStockoutCandidatesResponse` — paired list shape, exists
  today so a future read route can adopt it without redefining
  the contract.

The detector reuses the existing M6.4 inventory read helper
(`networks_repo.list_inventory_for_network`) and the existing
`get_supply_network_or_raise` service so that:

- unknown `network_id` raises `NotFoundError` exactly the same
  way the M6.4 child reads do;
- the inventory ordering (`(warehouse_id, sku)`) matches what
  M6.4 already promises.

## 3. Detector rule

An inventory row produces exactly one stockout candidate when:

```
inventory.quantity_on_hand <= inventory.reorder_point
AND inventory.reorder_point IS NOT NULL
```

Rows whose `reorder_point IS NULL` are **not** candidates — there
is no operator-configured threshold to compare against, so the
detector cannot decide whether the row is low-stock. (The M6.1
schema makes `reorder_point` nullable for exactly this reason.)

Rows whose `quantity_on_hand > reorder_point` are not low-stock
and are silently dropped.

## 4. Candidate fields

Every `StockoutCandidate` carries:

| Field | Type | Source |
|---|---|---|
| `candidate_id` | `str` | `f"stockout_candidate_{network_id}_{warehouse_id}_{sku}"` — deterministic, no UUID, no clock. |
| `network_id` | `str` | from the `inventory` row. |
| `warehouse_id` | `str` | from the `inventory` row. |
| `sku` | `str` | from the `inventory` row. |
| `quantity_on_hand` | `float`, ≥ 0 | from the `inventory` row. |
| `reorder_point` | `float`, ≥ 0 | from the `inventory` row (always non-null on candidates). |
| `safety_stock` | `float \| None`, ≥ 0 when set | from the `inventory` row. |
| `shortage_units` | `float`, ≥ 0 | `max(reorder_point - quantity_on_hand, 0)`. |
| `severity_hint` | `Literal["HIGH", "MEDIUM"]` | `HIGH` when `safety_stock IS NOT NULL AND quantity_on_hand <= safety_stock`; `MEDIUM` otherwise (including the `safety_stock IS NULL` case). |
| `reason_code` | `Literal["INVENTORY_BELOW_REORDER_POINT"]` | The only reason code v0.1 emits. |

The list is ordered by `(warehouse_id, sku)` so successive calls
return identical output for identical input.

## 5. Why route-free

M6.5 deliberately does **not** add an HTTP route. The reasons:

- **Incident generation owns the audit-event name.** The first
  time a candidate becomes an `incidents` row it earns an audit
  row. The closed event name (`incident.generated_from_twin`?
  reuse `incident.seeded`? something else?) is M6.6's decision.
  Exposing the detector now would either ship a write surface
  M6.5 cannot honour, or invent an audit name M6.6 would
  immediately want to rename.
- **Read-only exposure can be added later cheaply.** The closed
  `StockoutCandidateRead` / `ListStockoutCandidatesResponse`
  shapes are pinned today. A future slice can wrap the existing
  service in a `GET /ops/networks/{network_id}/stockout-candidates`
  route in a small, narrow change.
- **A pure detector is the smallest defensible step.** The M5 /
  M6 series has consistently kept the schema → repo → service →
  route progression as separate slices for the same reason: each
  layer is auditable in isolation.

## 6. Explicit non-scope

This slice deliberately does NOT add:

- **No HTTP route.** No GET, POST, PUT, PATCH, DELETE. The
  `/ops` route surface remains exactly the **19 entries** that
  closed M6.4.
- **No incident creation.** The detector returns plain dataclass
  objects; nothing in the inventory or `incidents` tables is
  written.
- **No event append.** No row in `events`.
- **No audit-log write.** No row in `audit_logs`. The M2.10 /
  M3.8 / pre-M4 / M6.2.0 append-only triggers continue to apply
  unchanged.
- **No `incidents.network_id` FK.** Still deferred per
  [M6_1_NETWORK_TABLES_FIELD_MAPPING.md](M6_1_NETWORK_TABLES_FIELD_MAPPING.md)
  §4 and reaffirmed by [M6_2_CLOSEOUT_AUDIT.md](M6_2_CLOSEOUT_AUDIT.md)
  §9 / [M6_3_NETWORK_SEED_FIXTURES_CONTRACT.md](M6_3_NETWORK_SEED_FIXTURES_CONTRACT.md)
  §4.
- **No recommendation runtime change.** The M3.4 stockout rules
  kernel and the M3.5 policy gate are untouched.
- **No frontend UI.**
- **No CSV / JSON / mock webhook.**
- **No carrier-delay support.**
- **No real LLM SDK import.**
- **No production auth.**
- **No evidence-export route, no bundle write.**
- **No L1 research-core read or write.** No reference to
  `data/cases/`, `evaluation.py`, `src/evaluation.py`,
  `action_code_mapper.py`, or `src/action_code_mapper.py`.
- **No new migration.** Alembic head remains
  `0012_audit_log_scope_gen` (M6.2.0).
- **No seed change.** The M6.3 fixtures are unchanged. The
  detector is validated against the existing seed.

## 7. Behavior on the M6.3 seed

Running `detect_stockout_candidates(session, "net_demo_stockout")`
against the seeded DB returns **exactly one** candidate:

| Field | Value |
|---|---|
| `candidate_id` | `stockout_candidate_net_demo_stockout_wh_demo_east_SKU_DEMO_LOW` |
| `network_id` | `net_demo_stockout` |
| `warehouse_id` | `wh_demo_east` |
| `sku` | `SKU_DEMO_LOW` |
| `quantity_on_hand` | `5.0` |
| `reorder_point` | `20.0` |
| `safety_stock` | `10.0` |
| `shortage_units` | `15.0` (= 20 − 5) |
| `severity_hint` | `MEDIUM` (5 > 10 ⇒ above safety stock; not HIGH) |
| `reason_code` | `INVENTORY_BELOW_REORDER_POINT` |

Wait — let me double-check the severity. The seed has
`quantity_on_hand=5`, `safety_stock=10`. The HIGH rule is
`quantity_on_hand <= safety_stock` ⇒ `5 <= 10` is **true**, so
the seeded candidate is **HIGH** (`MEDIUM` would only fire if
`quantity_on_hand > safety_stock` or `safety_stock IS NULL`).

Replacing the line above:

| Field | Value |
|---|---|
| `severity_hint` | `HIGH` (5 ≤ 10 ⇒ at or below the safety floor) |

`SKU_DEMO_HEALTHY` (qty `200`, reorder `50`, safety `25`) does
**not** become a candidate — `200 > 50`.

A future M6.6 slice can lift this candidate into a stockout
incident with deterministic content.

## 8. Tests

| Test file | What it locks |
|---|---|
| `test_stockout_candidate_detector_m6.py` (new) | (A) Detector over the M6.3 seeded inventory builds exactly one candidate matching the field table in §7; `SKU_DEMO_HEALTHY` produces no candidate. (B) An "all healthy" inventory set produces an empty list. (C) An inventory row with `reorder_point=None` is silently dropped — no candidate. (D) Unknown `network_id` raises `NotFoundError` from the existing `get_supply_network_or_raise`. (E) Repeated calls with the same seed produce identical candidate lists; `candidate_id` is stable across calls. (F) Multiple low-stock rows are sorted by `(warehouse_id, sku)`. (G) The detector stages no `Incident` / `Event` / `AuditLog` / `Inventory` row; no `commit` / `rollback` is called; no `Inventory` row is mutated. (H) Module-level boundary scan: the detector module imports nothing from `backend.`, `src.`, `scripts.`, `tools.`, `data.`, `evaluation`, `action_code_mapper`, `openai`, `anthropic`, `cohere`, `mistralai`; no `APIRouter`, `@router.*`, `FastAPI(`, or `include_router` is referenced; the live `/ops` route surface remains exactly 19 entries; no PUT / PATCH / DELETE. (I) `StockoutCandidateRead` validates a representative dict; rejects negative numerics; rejects invalid `severity_hint`; rejects invalid `reason_code`; rejects stray fields; the schema module imports nothing from `backend_ops.app.models.*` or `sqlalchemy`. |

The existing M2/M3/M5/M6.2/M6.4 route-surface invariants remain
unchanged; the tests above re-assert that **no route is added**.

## 9. Optional live-DB assertion

If `OPS_RUN_LIVE_DB_TESTS=1` and `OPS_DATABASE_URL` are set, an
optional live test in
`backend_ops/tests/test_live_db_infra.py` calls
`detect_stockout_candidates(session, "net_demo_stockout")`
against real Postgres after the seed and asserts exactly one
candidate matches the field table in §7. This guards against
JSON / type-coercion drift between the SQLAlchemy ORM rows and
the dataclass shape that a unit test against an in-memory model
cannot catch.

## 10. Boundary result

After M6.5 every product boundary set in earlier closeouts still
holds:

- B5 `backend/` GET-only — green.
- `frontend/`, `frontend_ops/`, `bundles/`, `tools/bundler/` —
  untouched.
- L1 research-core isolation — untouched.
- No Path B / C runtime import.
- No real LLM SDK import.
- No production auth.
- No carrier-delay support.
- No evidence-export route.
- No CSV / JSON / mock-webhook ingestion.
- No twin-driven incident generation (still M6.6 territory).
- No twin-context recommendation update (still M6.7 territory).
- No frontend UI.
- No new HTTP write surface.
- No new HTTP read surface (M6.5 is route-free).
- `/ops` route surface remains exactly **19 entries**.
- No PUT / PATCH / DELETE.
- No new migration; Alembic head remains
  `0012_audit_log_scope_gen`.
- No seed change.
- No `audit_logs` rows written by this slice.
- M5 supervised stockout demo continues to drive end-to-end.

---

*End of M6.5 Stockout Candidate Detector Foundation contract.
The configurable twin can now answer "which inventory row is
low-stock right now"; M6.6 can lift the answer into an incident
when its contract is ready.*
