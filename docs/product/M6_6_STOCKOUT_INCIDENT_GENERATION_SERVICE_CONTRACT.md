# M6.6 Route-Free Stockout Incident Generation Service — Contract

**Slice:** M6.6 — Route-Free Stockout Incident Generation Service.
**Status:** Route-free service only. No HTTP route, no UI, no
operator trigger semantics yet.
**Date:** 2026-05-04.
**Source of truth:**
- RFC §6.1 / §10.4 — Incident, Event, AuditLog field semantics.
- Roadmap v1.1 §9 — M6 stockout-first direction.
- [PRODUCTIZATION_BOUNDARY.md](PRODUCTIZATION_BOUNDARY.md) — B5
  GET-only, `/ops` POST-only, no L1 read, no real LLM.
- [M6_3_NETWORK_SEED_FIXTURES_CONTRACT.md](M6_3_NETWORK_SEED_FIXTURES_CONTRACT.md)
  — the deterministic inventory the detector reads.
- [M6_5_STOCKOUT_CANDIDATE_DETECTOR_CONTRACT.md](M6_5_STOCKOUT_CANDIDATE_DETECTOR_CONTRACT.md)
  — the detector this service consumes.
- [M6_2_0_AUDIT_LOG_SCOPE_GENERALIZATION_CONTRACT.md](M6_2_0_AUDIT_LOG_SCOPE_GENERALIZATION_CONTRACT.md)
  — the generalised audit table this service writes to.
- [ADR/ADR-004-event-append-strategy.md](ADR/ADR-004-event-append-strategy.md)
  — every product write also writes one audit row.
- [ADR/ADR-005-demo-identity-strategy.md](ADR/ADR-005-demo-identity-strategy.md)
  — demo identity is the seeded user.
- [ADR/ADR-007-demo-incident-strategy.md](ADR/ADR-007-demo-incident-strategy.md)
  — stockout-first; carrier delay deferred.

---

## 1. Reason for this slice

M6.5 added a route-free detector that finds low-stock inventory
rows and produces deterministic candidate dataclass objects.
M6.6 takes the next step: it materialises one of those candidates
into an actual incident, initial event, and audit row in the
operations store, so the M5 supervised stockout loop has more
realistic data to drive against than the M1.7 hand-seeded
incidents.

Keeping this slice **route-free** lets the route-shape decisions —
who triggers generation (operator click? scheduled job? mock
webhook?), how the request body is shaped, what 4xx codes the
operator-facing surface returns — happen in their own slice. The
underlying write contract is small and auditable today.

## 2. Decision

Add `backend_ops/app/services/stockout_generation.py` with one
public function:

```
generate_stockout_incident_from_candidate(
    session, *, network_id, candidate_id, actor_user,
    incident_id=None, event_id=None, audit_log_id=None,
) -> GenerateStockoutIncidentResult
```

The matching closed-shape Pydantic schema
`GeneratedStockoutIncidentRead` lives in
`backend_ops/app/schemas/stockout_candidates.py` so a future
HTTP-route slice has a contract to bind to.

A new repo helper
`incidents_repo.list_for_network_and_statuses(session,
network_id, statuses)` powers the duplicate guard without
scanning the whole `incidents` table.

## 3. Behaviour

A successful call performs **exactly three** writes inside the
caller's transaction:

| Row | Table | Closed values |
|---|---|---|
| Incident | `incidents` | `incident_type="stockout"`, `status="OPEN"`, `severity=candidate.severity_hint`, `organization_id=actor_user.organization_id`, `network_id=candidate.network_id`, `title="Stockout risk for {sku} at {warehouse_id}"` |
| Event | `events` | `event_type="stockout_candidate.detected"`, `source_type="MOCK_CONNECTOR"`, `payload_json=<closed shape, see §4>` |
| Audit | `audit_logs` (incident-scoped) | `event_name="incident.generated_from_stockout_candidate"`, `incident_id=<new>`, `entity_type="INCIDENT"`, `entity_id=<new>`, `actor_type="USER"`, `actor_id=actor_user.id`, `after_json={incident_id, network_id, candidate_id, event_id, incident_type, status, severity}` |

The service also flushes once at the end so server-default
timestamps populate on the returned ORM rows; flush is not
commit. The FastAPI request-time DB dependency (or a script
caller's `session_scope`) owns commit / rollback / close.

## 4. Generated event payload

```jsonc
{
  "candidate_id":      "stockout_candidate_<network>_<wh>_<sku>",
  "network_id":        "<network>",
  "warehouse_id":      "<wh>",
  "sku":               "<sku>",
  "quantity_on_hand":  <float>,
  "reorder_point":     <float>,
  "safety_stock":      <float | null>,
  "shortage_units":    <float >= 0>,
  "severity_hint":     "HIGH" | "MEDIUM",
  "reason_code":       "INVENTORY_BELOW_REORDER_POINT",
  "detector_version":  "m6.5"
}
```

The payload is JSONB. **Forbidden keys** (a payload-text scan in
the new test file rejects them): `oracle_truth_id`, `case_id`,
`evaluation_id`, `llm_response`, `chain_of_thought`, `prompt`.

## 5. Candidate validation

The service runs the M6.5 detector against the requested
`network_id` and matches the result list by `candidate_id`. If
no match is found, it raises
`ConflictError("STOCKOUT_CANDIDATE_NOT_FOUND")` (closed reason
code).

The detector itself raises `NotFoundError` for an unknown
`network_id` (mapped to 404 by the app-level handler when a
future route exposes the service).

## 6. Duplicate guard

Active incident statuses block a duplicate generation:

- `OPEN`
- `WAITING_HUMAN`
- `ACTION_SUBMITTED`

If the network already has an incident in one of those statuses
whose initial event references the same `candidate_id`, the
service raises
`ConflictError("STOCKOUT_CANDIDATE_ALREADY_HAS_ACTIVE_INCIDENT")`
and writes nothing.

`RESOLVED` and `CLOSED` incidents do **not** block — an operator
can re-generate from the same candidate after a previous
incident has been resolved through the M5 supervised loop.

The duplicate guard is service-layer only. No DB UNIQUE
constraint is added; that decision belongs to the slice that
ships the matching HTTP route, since route-level idempotency is
the natural enforcement layer.

The duplicate scan is naturally restricted because the seeded
M1-M5 incidents all carry `network_id IS NULL`; the new
`incidents_repo.list_for_network_and_statuses` helper only
returns incidents the M6.6 service itself has generated.

## 7. Why route-free

- Route-shape decisions belong in their own slice (operator
  trigger? scheduled job? mock webhook?).
- The audit-event name and the closed reason codes lock today;
  the future route can adopt them without renaming.
- The result schema (`GeneratedStockoutIncidentRead`) is pinned
  today so service tests and a future route share the contract.
- Existing M2.6 / M5.6 / M5.4.2 / M5.5.2 boundary tests do not
  need to admit a new route, which keeps the M6.6 review
  surface small.

## 8. Explicit non-scope

This slice deliberately does NOT add:

- **No HTTP route.** No GET, POST, PUT, PATCH, DELETE. The
  `/ops` route surface remains exactly the **19 entries** that
  closed M6.4.
- **No second audit row.** Only the incident-scoped
  `incident.generated_from_stockout_candidate` row is written. A
  network-scoped (`entity_type="SUPPLY_NETWORK"`) audit row is
  *not* added — the audit row belongs to the new incident's
  timeline.
- **No `incidents.network_id` FK.** Still deferred per
  [M6_1_NETWORK_TABLES_FIELD_MAPPING.md](M6_1_NETWORK_TABLES_FIELD_MAPPING.md)
  §4. The new incidents legitimately set the column; the seeded
  M1-M5 incidents continue to leave it NULL.
- **No mutation of seeded incidents.** The M1-M5 seeded
  incidents are unchanged.
- **No recommendation runtime change.** The M3.4 stockout rules
  kernel and the M3.5 policy gate are untouched.
- **No action attempt or observed outcome write.** M5 services
  remain the only path to those rows.
- **No evidence-export route, no bundle write.** M7 territory.
- **No CSV / JSON / mock webhook ingestion.** Original Roadmap
  M6.3 alternative / M6.4 / M6.5 in v1.1.
- **No carrier-delay support.** Deferred per ADR-007.
- **No real LLM.**
- **No production auth.** Demo identity continues to be the
  seeded `X-Demo-User-Email` user via `ADR-005`.
- **No L1 research-core read or write.** No reference to
  `data/cases/`, `evaluation.py`, `src/evaluation.py`,
  `action_code_mapper.py`, or `src/action_code_mapper.py`.
- **No new migration.** Alembic head remains
  `0012_audit_log_scope_gen` (M6.2.0).
- **No seed change.** The M6.3 fixtures are unchanged.

## 9. Tests

| Test file | What it locks |
|---|---|
| `test_stockout_incident_generation_m6.py` (new) | (A) Successful generation: exactly one new `Incident` (status=OPEN, severity=candidate.severity_hint, network_id=candidate.network_id, organization_id=actor_user.organization_id, title contains SKU + warehouse), exactly one `Event` (event_type=`stockout_candidate.detected`, source_type=`MOCK_CONNECTOR`, payload carries every candidate field plus `detector_version="m6.5"`, no L1 / LLM keys), exactly one incident-scoped `AuditLog` (`event_name="incident.generated_from_stockout_candidate"`, `entity_type="INCIDENT"`, `entity_id` matches new incident, `actor_type="USER"`, `actor_id=actor_user.id`, `after_json` carries `incident_id, network_id, candidate_id, event_id, incident_type, status, severity`). (B) Unknown candidate id under existing network → `ConflictError("STOCKOUT_CANDIDATE_NOT_FOUND")`. Unknown network id → `NotFoundError`. (C) Duplicate guard: a second generation with the same candidate while the first incident is `OPEN` / `WAITING_HUMAN` / `ACTION_SUBMITTED` raises `ConflictError("STOCKOUT_CANDIDATE_ALREADY_HAS_ACTIVE_INCIDENT")` and writes nothing. A `RESOLVED` incident does not block — generation succeeds again with a fresh incident id. (D) No extra writes: no `ActionAttempt`, `ObservedOutcome`, `Recommendation`, `PolicyDecision`, or network child row is staged; no second audit row. (E) Transaction boundary: service / new repo helper do not call `session.commit(` or `session.rollback(`. (F) Route surface: still exactly 19 entries; no PUT / PATCH / DELETE; no `/ops/networks/{network_id}/stockout-incidents` etc. (G) Boundary scan: new modules import nothing from `backend.`, `src.`, `scripts.`, `tools.`, `data.`, `evaluation`, `action_code_mapper`, `openai`, `anthropic`, `cohere`, `mistralai`; no router import. Pydantic round-trip: the result validates via `GeneratedStockoutIncidentRead.model_validate(...)`. |

The new test file uses the existing M5/M6.5 fake-session pattern
(supports `add` / `get` / `flush` / `execute(Select(...))`) so it
mirrors the in-memory tests already on the suite without
duplicating Postgres setup.

## 10. Live-DB optional

If `OPS_RUN_LIVE_DB_TESTS=1` and `OPS_DATABASE_URL` are set, an
optional live test runs the generation service against real
Postgres after the M6.3 seed and asserts that exactly one new
incident + event + audit row land. The new incident's
`network_id` is `net_demo_stockout`; the seeded incidents keep
`network_id IS NULL`. The supervised stockout demo flow
(`test_live_demo_flow_m6.py`) continues to drive end-to-end —
the new incident does not interfere because it carries a fresh
deterministic id and the demo flow keys off the seeded
walkthrough incident.

## 11. Boundary result

After M6.6 every product boundary set in earlier closeouts still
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
- No twin-context recommendation update (still M6.7 territory).
- No frontend UI.
- No new HTTP route.
- `/ops` route surface remains exactly **19 entries**.
- No PUT / PATCH / DELETE.
- No new migration; Alembic head remains
  `0012_audit_log_scope_gen`.
- No seed change.
- M5 supervised stockout demo continues to drive end-to-end.

---

*End of M6.6 Route-Free Stockout Incident Generation Service
contract. The configurable twin can now produce real incidents
from detected candidates; the HTTP route, UI, and operator
trigger semantics remain deferred.*
