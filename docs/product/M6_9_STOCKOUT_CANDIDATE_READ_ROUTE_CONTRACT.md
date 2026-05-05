# M6.9 Stockout Candidate Read API Route — Contract

**Slice:** M6.9 — Stockout Candidate Read API Route.
**Status:** One read-only detector route. Exposes the existing
M6.5 route-free `detect_stockout_candidates` service through one
HTTP endpoint so a future Operator Console can list candidate
stockout risks before generating incidents.
**Date:** 2026-05-04.

**Source of truth:**
- [M6_5_STOCKOUT_CANDIDATE_DETECTOR_CONTRACT.md](M6_5_STOCKOUT_CANDIDATE_DETECTOR_CONTRACT.md)
  — the route-free detector this route wraps.
- [M6_7_STOCKOUT_INCIDENT_GENERATION_ROUTE_CONTRACT.md](M6_7_STOCKOUT_INCIDENT_GENERATION_ROUTE_CONTRACT.md)
  — the matching POST companion the Operator Console would call
  after the read.
- [PRODUCTIZATION_BOUNDARY.md](PRODUCTIZATION_BOUNDARY.md) — B5
  GET-only on `backend/`, `/ops` reads do not require demo
  identity, no L1 read, no real LLM, no production auth.
- [ADR/ADR-007-demo-incident-strategy.md](ADR/ADR-007-demo-incident-strategy.md)
  — stockout-first; carrier delay deferred.

---

## 1. Scope

What this slice adds:

- One new HTTP route under the existing networks router:

  `GET /ops/networks/{network_id}/stockout-candidates`

- Wires the M6.5 detector (`detect_stockout_candidates`) and the
  existing `ListStockoutCandidatesResponse` Pydantic schema
  through a thin route handler. No new schema, no new service,
  no new repository.
- A new test file
  `backend_ops/tests/test_stockout_candidate_route_m6.py`
  (22 tests covering route surface, successful read, unknown
  network, empty list, read auth, no side effects, response
  shape, and existing-workflow probes).
- Updates to every existing route-surface invariant test so the
  central pin in `test_product_invariants_m2.py` and the per-
  slice mirror tests now admit the 21-route shape.

After this slice the `/ops` route surface is **exactly 21
(path, method) entries** (the 20 entries pinned by M6.7 plus the
1 M6.9 read route). Still no PUT, no PATCH, no DELETE.

The route is the thinnest possible adapter around the M6.5
service — it does not duplicate detection logic, does not call
`commit` / `rollback`, and does not consult any write surface.

## 2. Route

### 2.1 `GET /ops/networks/{network_id}/stockout-candidates`

List the deterministic stockout candidates for one supply
network.

**Request**

```
GET /ops/networks/{network_id}/stockout-candidates
```

- No request body. No required headers.
- The path parameter `network_id` is the source of truth for the
  scope. The route does not accept any query parameters in v0.1.

**Auth (read-route convention)**

- **No `X-Demo-User-Email` required.** Per the M2 / M3 / M5 /
  M6.2 / M6.4 read-route convention, only writes require demo
  identity. An accidentally-supplied header for an unknown user
  must not turn the read into a 401; the response is still 200.
- The route does not declare `Depends(resolve_demo_user)` and
  no audit row is appended for reads.

**Response (200 OK)** (`ListStockoutCandidatesResponse`,
`extra="forbid"`):

```jsonc
{
  "network_id": "net_demo_stockout",
  "candidates": [
    {
      "candidate_id":     "stockout_candidate_net_demo_stockout_wh_demo_east_SKU_DEMO_LOW",
      "network_id":       "net_demo_stockout",
      "warehouse_id":     "wh_demo_east",
      "sku":              "SKU_DEMO_LOW",
      "quantity_on_hand": 5.0,
      "reorder_point":    20.0,
      "safety_stock":     10.0,
      "shortage_units":   15.0,
      "severity_hint":    "HIGH",
      "reason_code":      "INVENTORY_BELOW_REORDER_POINT"
    }
  ],
  "count": 1
}
```

- `network_id` mirrors the path parameter so the caller can
  verify round-trip without inspecting per-candidate fields.
- `candidates` is the M6.5 detector output, ordered
  `(warehouse_id, sku)` ascending (the M6.5 contract).
- `count == len(candidates)` always.
- Each candidate carries the closed M6.5 schema fields only:
  `candidate_id`, `network_id`, `warehouse_id`, `sku`,
  `quantity_on_hand`, `reorder_point`, `safety_stock`,
  `shortage_units`, `severity_hint`, `reason_code`.
- `severity_hint` is the closed Literal `"HIGH" | "MEDIUM"`.
- `reason_code` is the closed Literal
  `"INVENTORY_BELOW_REORDER_POINT"`.

**Errors**

- **Unknown `network_id` → 404** via the existing
  `NotFoundError` handler (the M6.5 detector calls
  `get_supply_network_or_raise` first).
- **Empty candidate list is a valid 200**, not a 404. A network
  whose inventory rows are all healthy returns
  `{"network_id": ..., "candidates": [], "count": 0}`.
- No 401 / 403 / 409 codes apply to this route (read-only, no
  demo identity, no write conflict surface).
- 422 is unreachable because there is no request body to
  validate.

**Example response — seeded `net_demo_stockout`**

The M6.3 demo seed places one low-stock inventory row at
`(network=net_demo_stockout, warehouse=wh_demo_east, sku=SKU_DEMO_LOW)`
with `quantity_on_hand=5`, `reorder_point=20`, `safety_stock=10`.
The seeded healthy SKU at `wh_demo_west` is not returned.

```json
{
  "network_id": "net_demo_stockout",
  "candidates": [
    {
      "candidate_id":     "stockout_candidate_net_demo_stockout_wh_demo_east_SKU_DEMO_LOW",
      "network_id":       "net_demo_stockout",
      "warehouse_id":     "wh_demo_east",
      "sku":              "SKU_DEMO_LOW",
      "quantity_on_hand": 5.0,
      "reorder_point":    20.0,
      "safety_stock":     10.0,
      "shortage_units":   15.0,
      "severity_hint":    "HIGH",
      "reason_code":      "INVENTORY_BELOW_REORDER_POINT"
    }
  ],
  "count": 1
}
```

## 3. Side effects

A successful 200 produces **zero** rows:

- No `incidents` row.
- No `events` row.
- No `audit_logs` row (reads do not write audit per the
  PRODUCTIZATION_BOUNDARY §2.8 contract — only writes append).
- No `inventory` mutation.
- No `supply_networks` mutation.
- No `recommendations` / `policy_decisions` /
  `human_decisions` / `action_attempts` / `observed_outcomes`
  row.
- No bundle write.
- The route never calls `commit` / `rollback` directly. The
  surrounding `get_db_session` dependency commits over a
  zero-write transaction.

The M6.5 detector itself is pure (no DB write, no clock, no
random, no LLM); the route inherits that purity.

## 4. Relationship to M6.7

- The M6.9 read and the M6.7 POST share the same path prefix
  (`/ops/networks/{network_id}/...`) but are independent routes.
- The read does **not** consult the M6.6/M6.7 duplicate-active
  guard. As long as inventory remains low, `GET stockout-
  candidates` keeps returning the same candidate even if a
  generation has already produced an active incident.
- The POST companion (`POST /ops/networks/{network_id}/stockout-
  incidents`) continues to be the **only** stockout generation
  path. M6.9 does not generate, transition, or otherwise mutate
  any incident.

## 5. Non-scope / deferrals

This slice deliberately does **not**:

- **Generate incidents.** Generation remains M6.7 only.
- **Add a frontend.** The Operator Console (`frontend_ops/`) is
  unchanged. A future slice can wire a list panel on top of this
  route.
- **Change recommendation logic.** The M3.4 stockout rules
  kernel and the M3.5 policy gate are untouched.
- **Execute actions or record observed outcomes.** M5.4.2 /
  M5.5.2 are untouched.
- **Add evidence export.** M7 territory.
- **Use a real LLM provider.** The M3.10a `llm_call_logs`
  placeholder remains unwired.
- **Introduce production auth.** Demo identity stays seeded; this
  route does not consult identity at all.
- **Add carrier-delay support.** Deferred per ADR-007.
- **Add CSV / JSON / mock-webhook ingestion.** No new
  ingestion path.
- **Add child-resource write APIs.** No POST under
  `/ops/networks/{id}/<child>`; no PUT / PATCH / DELETE
  anywhere.
- **Add the `incidents.network_id` FK.** Still deferred per
  [M6_1_NETWORK_TABLES_FIELD_MAPPING.md](M6_1_NETWORK_TABLES_FIELD_MAPPING.md)
  §4.
- **Read or write the L1 research core**
  (`data/cases/`, `evaluation.py`, `src/evaluation.py`,
  `action_code_mapper.py`, `src/action_code_mapper.py`).
- **Add an Alembic migration.** Alembic head remains
  `0012_audit_log_scope_gen` (M6.2.0).

## 6. Route surface after M6.9

- **Exactly 21 path-method entries** under `/ops`.
- The 20 M6.7 entries plus the 1 M6.9 read entry:
  `GET /ops/networks/{network_id}/stockout-candidates`.
- Still **no PUT, PATCH, or DELETE** anywhere under `/ops`.
- The M6.7 generation POST
  (`POST /ops/networks/{network_id}/stockout-incidents`)
  remains the only stockout generation path.

The full surface is recorded in
[`backend_ops/tests/test_product_invariants_m2.py`](../../backend_ops/tests/test_product_invariants_m2.py)
and mirrored across the per-slice route-surface tests.
