# M6.0 Demo Readiness Gate — Closeout

**Status:** Complete.
**Slice:** Originally discussed as "M6.1 Compose / Live DB / Demo
Readiness Hardening". Recorded going forward as
**`M6.0 — Demo Readiness Gate`** (canonical name); the alias
`M6.1a — Compose / Live DB / Demo Readiness Hardening` may appear in
commit history and prose, and refers to the same slice.
**Original Roadmap M6.1 — Network Tables remains _not started_.**
**Date:** 2026-05-04.
**Companion documents:**
[PRODUCTIZATION_ROADMAP_v1_1.md](../PRODUCTIZATION_ROADMAP_v1_1.md),
[PRODUCTIZATION_ROADMAP_ADDENDUM_M6_0.md](PRODUCTIZATION_ROADMAP_ADDENDUM_M6_0.md),
[PRODUCTIZATION_BOUNDARY.md](PRODUCTIZATION_BOUNDARY.md),
[PRODUCT_ACCEPTANCE_MATRIX.md](PRODUCT_ACCEPTANCE_MATRIX.md),
[M5_CLOSEOUT_AUDIT.md](M5_CLOSEOUT_AUDIT.md),
[M5_BACKEND_CLOSEOUT_AUDIT.md](M5_BACKEND_CLOSEOUT_AUDIT.md),
[M6_1_DEMO_READINESS_RUNBOOK.md](M6_1_DEMO_READINESS_RUNBOOK.md),
[ADR/ADR-003-database-layer-strategy.md](ADR/ADR-003-database-layer-strategy.md),
[ADR/ADR-005-demo-identity-strategy.md](ADR/ADR-005-demo-identity-strategy.md),
[ADR/ADR-007-demo-incident-strategy.md](ADR/ADR-007-demo-incident-strategy.md).

---

## 1. Executive verdict

The slice that landed before this closeout is the **demo-readiness
gate** that sits between M5 (supervised stockout operator loop) and
the M6 configurable-twin domain expansion. It is **not** the
original Roadmap v1.1 M6.1 ("Network tables"). The naming has been
reconciled: this slice is now formally `M6.0 — Demo Readiness Gate`
(or, if a sub-slice label is preferred, the alias
`M6.1a — Compose / Live DB / Demo Readiness Hardening`).

This is an **intentional sequencing adjustment, not a product-spec
change.** Roadmap v1.1 still defines the canonical milestone shape;
the addendum
([PRODUCTIZATION_ROADMAP_ADDENDUM_M6_0.md](PRODUCTIZATION_ROADMAP_ADDENDUM_M6_0.md))
records the adjustment without rewriting the roadmap.

The original Roadmap M6.1 — Network Tables (`networks`,
`suppliers`, `warehouses`, `carriers`, `customer_zones`,
`inventory`, `SLA`, `cost_policies`) **remains not started**. No
network table, no migration, no CRUD, and no carrier-delay
implementation has been added.

---

## 2. Reason for the adjustment

- M5 closed the supervised stockout operator loop end-to-end.
  ([M5_CLOSEOUT_AUDIT.md](M5_CLOSEOUT_AUDIT.md))
- Before expanding into configurable twin / network modeling, the
  project needed a fresh-checkout demo readiness gate so that any
  reviewer or contributor can bring the supervised loop up against
  real Postgres without spelunking the test suite.
- M4 / M5 closed with a small set of known hardening follow-ups —
  Compose health, an explicit migration + seed runbook, and a
  live-route smoke test. Pulling those forward into a dedicated
  pre-domain-expansion gate keeps the M6 configurable-twin work
  honest: when network tables land, the demo path they extend is
  already known to work.
- Sequence the "boring" hardening before the schema expansion to
  avoid compounding risk on top of an unverified demo path.

---

## 3. What landed in this slice

- **Compose healthcheck for `operations_api`.** Stdlib-only
  Python `urllib.request` probe against `GET /ops/health`; mirrors
  the B5 backend pattern, no curl/wget required in the image.
- **`operator_console` waits for healthy `operations_api`.**
  `depends_on` switched from `- operations_api` to
  `condition: service_healthy`, so the UI never boots against a
  half-started API.
- **Fresh-checkout demo readiness runbook** at
  [M6_1_DEMO_READINESS_RUNBOOK.md](M6_1_DEMO_READINESS_RUNBOOK.md):
  prerequisites, Postgres bring-up, explicit `alembic upgrade
  head`, `python3 -m backend_ops.scripts.seed_demo`, the gated
  live-DB infrastructure suite, the new live-route smoke, expected
  URLs (3000 / 3100 / 8001 / 8002), ADR-005 demo identity headers,
  deliberate Postgres reset via `docker compose down -v`, and six
  common failure modes.
- **Gated live M5 route smoke test against real Postgres** at
  `backend_ops/tests/test_live_demo_flow_m6.py`. Same gate as
  `test_live_db_infra.py` (`OPS_RUN_LIVE_DB_TESTS=1` +
  `OPS_DATABASE_URL`); rebuilds + reseeds; drives one seeded
  stockout incident through `run-recommendation` → optional
  `human-decision` → `execute-action` → `record-outcome` →
  `status-transition: RESOLVED` via FastAPI `TestClient`; asserts
  the closed M5 audit-event subsequence and forbids
  `oracle_truth_id` / `case_id` / `evaluation_id` / `llm_response`
  / `chain_of_thought` from any response body.
- **README pointer** from `frontend_ops/README.md` to the new
  runbook.

The runbook filename keeps its "M6_1" prefix for now to match the
slice's working title at the time it was authored. The addendum
records the canonical name (`M6.0 Demo Readiness Gate`) and the
filename will be renamed only if a future slice has an independent
reason to touch the file.

---

## 4. What did NOT land

This slice was a hardening gate, not domain expansion. None of the
following were added:

- **No network tables.** `networks`, `suppliers`, `warehouses`,
  `carriers`, `customer_zones`, `inventory`, `SLA`, `cost_policies`
  remain absent (original Roadmap M6.1 still owns them).
- **No configurable twin.**
- **No network CRUD route** (original Roadmap M6.2).
- **No CSV import** (original Roadmap M6.3).
- **No JSON import** (original Roadmap M6.4).
- **No mock webhook** (original Roadmap M6.5).
- **No twin-driven stockout incident generation** (original
  Roadmap M6.6).
- **No twin-context recommendation kernel update** (original
  Roadmap M6.7).
- **No carrier-delay implementation.** Per ADR-007 carrier delay
  is the second incident type and is deferred until the stockout
  configurable-twin foundation is stable.
- **No recommendation-history read route.**
- **No action / outcome history read route.**
- **No evidence-export route, no bundle write** (M7 territory).
- **No real LLM SDK import or API key.**
- **No production authentication.** Demo identity continues to
  ride on the seeded `X-Demo-User-Email` header (ADR-005).
- **No Alembic migration.** Head remains `0010_action_outcomes`.

---

## 5. Boundary result

After this slice the product boundaries hold exactly as they did
at the M5 closeout:

- The `/ops` route surface is still **exactly 11 (path, method)
  entries**:

  | Method | Path |
  |---|---|
  | GET | `/ops/health` |
  | POST | `/ops/incidents` |
  | GET | `/ops/incidents` |
  | GET | `/ops/incidents/{incident_id}` |
  | POST | `/ops/incidents/{incident_id}/events` |
  | POST | `/ops/incidents/{incident_id}/status-transition` |
  | POST | `/ops/incidents/{incident_id}/human-decision` |
  | GET | `/ops/incidents/{incident_id}/audit` |
  | POST | `/ops/incidents/{incident_id}/run-recommendation` |
  | POST | `/ops/incidents/{incident_id}/execute-action` |
  | POST | `/ops/incidents/{incident_id}/record-outcome` |

- **No PUT, no PATCH, no DELETE** anywhere on `/ops`.
- **B5 `backend/` remains GET-only.** Verified by
  `backend/tests/test_route_scan_get_only.py`.
- **`frontend/` remains the B5 Evidence Console** (read-only).
- **`frontend_ops/` remains the Operator Console** (write-enabled).
- **Postgres remains the operations store.** Bundles remain
  evidence packages. The two stores stay conceptually disjoint per
  [PRODUCTIZATION_BOUNDARY.md](PRODUCTIZATION_BOUNDARY.md).
- **`ObservedOutcome` remains operational evidence and is _not_
  `OracleTruth`.** No code path in the Operations API runtime
  promotes an observation into `data/cases/`.
- **L1 research core remains isolated.** The Operations API
  runtime does not read or import `evaluation.py`,
  `src/evaluation.py`, `action_code_mapper.py`, or
  `src/action_code_mapper.py`.
- **`audit_logs` remains append-only at the DB layer.** The M2.10
  / M3.8 / pre-M4 hardening triggers are unchanged.

---

## 6. Test evidence from the completed slice

Captured at the time the demo-readiness slice landed:

| Check | Result |
|---|---|
| `python3 -m pytest backend/tests/test_route_scan_get_only.py -q` | **2 passed** |
| `python3 -m pytest backend_ops/tests -q` | **1678 passed, 2 skipped** (the two gated live-DB files) |
| `cd frontend_ops && npm run typecheck` | clean (exit 0) |
| `cd frontend_ops && npm run test -- --run` | **183 passed (19 files)** |
| `docker compose config` | valid (operations_api healthcheck wired; operator_console waits on `service_healthy`) |

The two skipped tests are the gated live-Postgres files
(`test_live_db_infra.py` and `test_live_demo_flow_m6.py`); both
require `OPS_RUN_LIVE_DB_TESTS=1` plus a reachable
`OPS_DATABASE_URL`. The runbook documents how to opt in.

---

## 7. Recommended next slice

`M6.1 — Network Tables Foundation`.

Scope (matches original Roadmap v1.1 M6.1):

- `networks`, `suppliers`, `warehouses`, `carriers`,
  `customer_zones`, `inventory`, `SLA`, `cost_policies`.
- Each table carries an `organization_id`.
- One Alembic migration that introduces the new tables atomically.
- No CRUD endpoints in this slice (M6.2's job).
- No CSV / JSON import in this slice (M6.3 / M6.4's job).
- No carrier-delay incident type. Carrier delay is the second
  incident type per ADR-007 and ships only after the stockout
  configurable-twin foundation is stable (M6.7+).

What this next slice should **not** do, to keep the gate honest:

- Do not start carrier delay.
- Do not add network CRUD.
- Do not start mutating the M5 `/ops` route surface.
- Do not import any L1 research-core file.
- Do not introduce a real LLM SDK or production auth.

---

*End of M6.0 Demo Readiness Gate Closeout. The supervised stockout
loop is reproducible from a fresh checkout; the configurable twin
work begins with the original Roadmap M6.1 — Network Tables.*
