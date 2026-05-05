# M7.9 — Optional DB Role / Grant Hardening Decision Note

Slice ID: **M7.9** (documentation-only). This note closes
M7.9 as an explicit decision: the optional database
role / grant hardening originally scoped against
`audit_logs` and `evidence_exports` is **deferred** for the
v0.1 local demo. M7.9 lands no migration, no code, no
schema change, and no test change. With it closed, the M7
product / evidence bridge is complete and ready to hand off
to M8.

---

## 1. Executive verdict

- **Status: `DEFERRED / NOT IMPLEMENTED FOR V0.1 LOCAL
  DEMO`.**
- The M7.9 optional database role / grant hardening idea
  (revoke `UPDATE` / `DELETE` on `audit_logs` and
  `evidence_exports` for the application role at the
  Postgres grant layer) has been reviewed and **will not**
  be added in this slice.
- The M7 product / evidence bridge (M7.1 → M7.8) is
  complete without this optional hardening: the
  service-, model-, and test-layer protections that already
  enforce append-only audit and pointer-only
  `evidence_exports` semantics are sufficient for the v0.1
  local portfolio-grade demo.
- **M7 is ready to close and hand off to M8** (portfolio
  packaging, README, architecture diagrams, screenshots,
  safe-claims narrative, demo script, local demo
  packaging).
- No B5 code change, no `backend_ops` code change, no
  Alembic migration, and no schema change is required to
  close M7.

---

## 2. Scope

- **Documentation-only.** This slice adds exactly one new
  file: `docs/product/M7_9_DB_ROLE_GRANT_HARDENING_DECISION.md`.
- It does **not** change DB schema, Alembic, application
  code, tests, routes, frontend, frontend_ops, bundles, or
  any showcase fixture.
- It evaluates whether to implement application-role grant
  restrictions on `audit_logs` and `evidence_exports`
  **right now** at the Postgres grant layer, against the
  current local Compose / dev profile, and concludes that
  the benefit does not justify the brittleness for the
  v0.1 demo.
- The decision applies to the v0.1 local demo only; a
  future production-deployment hardening slice may revisit
  the choice with full topology context (see §7).

---

## 3. Original M7.9 intent

The M7.9 optional hardening, as captured by the M7
roadmap, was scoped to:

- **Restrict the application database role's permissions
  on `audit_logs`.** Specifically, revoke `UPDATE` and
  `DELETE` from the application role so the grant layer
  becomes the last line of defence against any code path
  that tried to mutate or delete an audit row, beyond the
  already-existing service / model / test guards.
- **Restrict the application database role's permissions
  on `evidence_exports`.** Apply the same posture so
  rows representing exported product bundles cannot be
  silently rewritten or removed by a buggy or hostile code
  path.
- Keep the change **local-only** (a Compose / dev
  Postgres) and explicitly **non-blocking** for the demo,
  since the existing append-only protections are already
  multi-layered.
- Note up-front the **migration permission complexity**:
  any grant / revoke statements interact with the
  application role's identity, the migration role's
  identity, schema ownership, superuser status, and the
  developer-laptop vs CI vs production-Postgres
  differences in those identities.

---

## 4. Existing protections already in place

The existing append-only and pointer-only invariants do
**not** depend on a Postgres grant layer. They are enforced
at multiple layers above the grant layer, and have been
green at every milestone.

- **`audit_logs` append-only posture.** Earlier milestones
  already pin this end to end:
  - service helpers append rows only (no UPDATE / DELETE
    helpers exist on the audit-write path);
  - SQLAlchemy model and Pydantic schema posture is
    pointer-only (`extra="forbid"` on the read schema —
    drift would fail at the API boundary);
  - DB CHECK constraints on the audit-row vocabulary;
  - the M2 / M3 / M5 closeout audits and the per-route
    M3.6b / M5.4.2 / M5.5.2 / M5.7.4 / M6.7 / M7.3b
    response tests pin the exact `event_name` literal at
    every write site;
  - the route surface remains exactly 22 path-method
    entries with no `PUT` / `PATCH` / `DELETE` under
    `/ops`, so no HTTP write path exists that could mutate
    or delete an audit row.
- **`evidence_exports` is pointer-only, not OracleTruth,
  not audit payload, not bundle replacement.**
  - The M7.3a model / schema (`EvidenceExportRead`,
    `extra="forbid"`) carries only `id`, `incident_id`,
    `bundle_id`, `export_status`, `bundle_path`,
    `created_at`. No payload fields. No oracle / case /
    evaluation / LLM / secret keys.
  - The M7.3b export endpoint is the only writer; it
    inserts exactly one new row per successful export,
    inside the same transaction as the
    `evidence.exported` audit row.
  - The bundle on disk is the evidence package; the
    `evidence_exports` row is a pointer. Postgres remains
    the operations store, the bundle is regeneratable from
    Postgres + the deterministic exporter, and the table
    has no UPDATE-style usage anywhere in the codebase.
- **B5 stays GET-only.** The
  `backend/tests/test_route_scan_get_only.py` invariant
  still passes (2 passed, every milestone). B5 cannot
  reach into the operations store at all — it only reads
  bundle files under its read-only mount — so it cannot
  contribute an UPDATE / DELETE path on either table.
- **Product export does not mutate existing showcase
  bundles.** The M7.2b writer's no-overwrite invariant
  (`EvidenceBundleAlreadyExistsError`) plus the
  deterministic `ops_export_<incident_id>_<12-hex>`
  namespace guarantee that running the exporter against an
  already-resolved incident either returns the existing
  bundle or raises — it never silently rewrites an
  existing directory, and the showcase fixtures from
  earlier milestones remain authoritative for the
  research-side demo.
- **`ObservedOutcome` is operational evidence, not
  `OracleTruth`.** RFC §15.3 #3 and
  [docs/product/PRODUCTIZATION_BOUNDARY.md](PRODUCTIZATION_BOUNDARY.md)
  §2.4 forbid treating recorded outcomes as benchmark
  truth, and the M7 export contract §10 rejects oracle /
  L1-case / chain-of-thought / prompt / LLM / secret keys
  at the bundle layer.

The grant layer would have been a defence-in-depth
addition, not a replacement for any of the above.

---

## 5. Why not implement the grant migration now

The decision rests on five concrete reasons specific to
the v0.1 local demo posture:

1. **v0.1 is a local portfolio-grade demo, not a
   production deployment.** The single Compose Postgres
   instance is owned by the demo developer; there is no
   multi-tenant role split, no staging / prod role
   separation, and no audit / compliance regime that needs
   the grant layer to certify the append-only posture.
   The audience for M7 is an instructor / reviewer running
   the M7.8 runbook on a laptop.
2. **Current local / dev DB role setup may not match
   production role ownership.** The local Compose stack
   uses a single `control_tower` user that owns the
   schema, runs migrations, and serves the FastAPI app.
   A real production deployment is expected to split
   migration role, schema-owner role, and application
   role; baking grant statements against today's local
   role naming would either be a no-op or actively
   misleading once production roles exist.
3. **Grant / revoke migrations are sensitive to DB owner,
   schema owner, superuser status, and CI / local
   Postgres differences.** They are notorious for breaking
   silently across Postgres versions, against managed
   Postgres (which forbids superuser operations), and
   between CI test profiles and operator laptops. Each of
   those edge cases would need its own live-DB test
   profile to keep the migration durable; that test
   plumbing does not exist for M7.9 today.
4. **Implementing role / grant hardening now risks brittle
   migrations without increasing demo value.** The audit
   append-only invariant is already enforced at the
   service, model, schema, route-surface, and test
   layers; a grant-layer revoke would not change demo
   behaviour. Any breakage of `alembic upgrade head` on
   developer laptops or in CI would, however, immediately
   block the M7.8 runbook and block the M8 packaging
   slice.
5. **The roadmap explicitly marks M7.9 optional and
   non-blocking.** The roadmap pinned this slice as "not
   blocking demo" and "migration permission complexity
   noted as risk." The right next milestone is M8
   (portfolio packaging) given the demo is functionally
   complete.

A future production-deployment slice is the stronger
location for this hardening, when the deployment topology
and the role split are known.

---

## 6. Decision

For the v0.1 local demo, M7.9 explicitly decides:

- **Do not add an Alembic migration for grant / revoke**
  on `audit_logs` or `evidence_exports`. No new revision
  is created; Alembic head remains
  `0013_evidence_exports`.
- **Do not change the schema** of `audit_logs` or
  `evidence_exports` (no columns added, removed, or
  retyped, no constraints altered).
- **Do not change application code** in `backend/`,
  `backend_ops/`, `frontend/`, `frontend_ops/`, `src/`, or
  `tools/`.
- **Do not change tests, fixtures, or showcase bundles.**
- **Defer DB role / grant hardening** to a future
  production-deployment / security-hardening slice that
  has explicit deployment context.
- **If the work is revived later**, it must be done as an
  explicit security slice with live-DB validation against
  a representative production-shaped Postgres role layout
  — not as a drive-by addition to a code slice.

---

## 7. Future hardening recommendation

If a future production-hardening slice picks this up, it
should:

- **Define the role split explicitly.** At minimum:
  - an **owner role** that owns the schema and is the
    target of `ALTER` privileges,
  - a **migration role** that runs Alembic upgrades and
    has the `CREATE` / `ALTER` / `GRANT` privileges on
    the schema,
  - an **application role** that runs the FastAPI app
    and has only the runtime privileges it needs.
- **Document required privileges.** Per table, in plain
  text, with the rationale for each grant. At minimum
  `audit_logs` and `evidence_exports` would receive
  `INSERT` and `SELECT` for the application role and
  `UPDATE` / `DELETE` revoked.
- **Test against a real Postgres instance.** The existing
  M1.9 live-DB infrastructure
  (`backend_ops/tests/test_live_db_infra.py`, gated by
  `OPS_RUN_LIVE_DB_TESTS=1`) is the right hosting point.
  The hardening slice should add live-DB cases that:
  - verify `INSERT` on `audit_logs` and
    `evidence_exports` is allowed for the application
    role (the export and audit paths must keep working);
  - verify `SELECT` is allowed where the application
    needs it (audit timeline, evidence-export read);
  - verify `UPDATE` and `DELETE` on `audit_logs` and
    `evidence_exports` are **denied** for the
    application role with the expected
    `permission denied` error;
  - verify the migration role can still run
    `alembic upgrade head` and `alembic downgrade base`
    cleanly across the existing revision tree.
- **Preserve Alembic upgrade / downgrade behaviour.**
  Both directions must remain idempotent against an empty
  database and against an already-seeded one. The seed CLI
  flow documented in [M7_8_DEMO_RUNBOOK.md](M7_8_DEMO_RUNBOOK.md)
  §4.3 must keep working.
- **Avoid breaking the local demo seed / migration flow.**
  The hardening slice should provide a single role-bootstrap
  helper or migration step so a developer running the
  M7.8 runbook on a fresh laptop does not need to know
  the production role names; the demo identity stays the
  same `X-Demo-User-Email` header against the same three
  seeded users.

---

## 8. Relationship to M8

- **M7.9 is closed as deferred.** No further M7 work is
  required for the v0.1 local demo.
- **M8 is the recommended next milestone.** Its scope is
  portfolio packaging, the consumer-facing product
  README, the demo script, the architecture diagrams, the
  screenshots, the safe-claims narrative, and any
  small-scale local-demo packaging readiness items.
- The Compose **export-root vs B5 read-mount mismatch**
  identified in [M7_8_DEMO_RUNBOOK.md](M7_8_DEMO_RUNBOOK.md)
  §4.4 (the `operations_api` container writes inside the
  container at `/app/bundles`, while B5's `backend`
  bind-mounts the host's `./bundles/` read-only) should
  be treated as an **M8 demo packaging readiness item**,
  not as M7.9 DB-grant hardening. A small Compose tweak
  (adding a writable host-side bind mount on
  `operations_api`) would let pure-Compose mode complete
  the B5 step end-to-end; that change is out of scope for
  M7.9.
- **DB role / grant hardening is not an M8 deliverable
  either.** It belongs to a future production-hardening
  slice as described in §7.

---

## 9. Boundary verification

M7.9 did **not**:

- add or modify any HTTP route. The `/ops` route surface
  remains exactly **22 path-method entries** with no
  `PUT` / `PATCH` / `DELETE`; the B5
  `backend/tests/test_route_scan_get_only.py` invariant
  remains green (2 passed).
- change Alembic. The head remains
  **`0013_evidence_exports`**; no new revision was
  created.
- change DB schema. No model under
  `backend_ops/app/models/` was touched.
- change B5 backend. No file under `backend/` was
  modified. The B5 GET-only invariant is intact.
- change B5 frontend. No file under `frontend/` was
  modified.
- change Operator Console. No file under `frontend_ops/`
  was modified.
- touch L1 research core. No edit, read, or import of
  `data/cases/`, `evaluation.py`, `src/evaluation.py`,
  `action_code_mapper.py`, or `src/action_code_mapper.py`.
- import Path B / Path C runtime into `backend_ops/`.
- introduce LLM provider, SDK, API key, prompt body,
  generated narrative, or raw response.
- mutate any existing bundle under `bundles/`.

The only file added by this slice is this decision note.

---

## 10. M7 final status summary

| Slice  | Title                                                      | Status                              |
|-------:|------------------------------------------------------------|-------------------------------------|
| M7.1   | Product Evidence Export Contract                           | **complete**                        |
| M7.2a  | Read-only Evidence Snapshot Collector                      | **complete**                        |
| M7.2b  | Route-free Evidence Bundle Writer                          | **complete**                        |
| M7.3a  | `evidence_exports` Persistence                             | **complete**                        |
| M7.3b  | Single-Incident Export Endpoint                            | **complete**                        |
| M7.4   | Route-free Review / Audit Report Renderer (M7.4a + M7.4b)  | **complete**                        |
| M7.5   | B5 Compatibility Decision Gate + Additive Patch (M7.5a + M7.5b) | **complete**                   |
| M7.6   | Export Fixture + B5 Read Tests                             | **complete**                        |
| M7.7   | Operator Console Export Bundle Panel (M7.7a)               | **complete**                        |
| M7.8   | End-to-End Demo Runbook                                    | **complete**                        |
| M7.9   | Optional DB Role / Grant Hardening                         | **deferred / closed (this note)**   |

**Overall M7 status: complete for v0.1 demo, ready for
M8.**

Verified at the close of M7.9:

- `/ops` route surface = **22** path-method entries; no
  `PUT` / `PATCH` / `DELETE`.
- Alembic head = **`0013_evidence_exports`**.
- `backend/tests/test_route_scan_get_only.py` = **2
  passed**.
- Working tree clean apart from this single new doc.
