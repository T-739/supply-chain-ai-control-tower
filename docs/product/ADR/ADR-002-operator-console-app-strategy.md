# ADR-002: Operator Console App Strategy

## Status

Accepted (M0.5). Resolves RFC §25 Q2.

## Context

The product needs a write-enabled UI (incident queue, decision workspace,
action monitor, audit timeline, export trigger). The existing `frontend/` is
the B5 Evidence Console: a Next.js 14 read-only app whose `package.json`
description explicitly states it "consumes the B5 BFF only". Two candidates
were considered:

1. Add the operator UI to the existing `frontend/` app (shared codebase, two
   modes: read-only evidence vs. write-enabled operator).
2. Stand up a new Next.js app, `frontend_ops/`, that talks only to the
   future `backend_ops/` write API.

## Decision

The Operator Console is a new, independent `frontend_ops/` Next.js app. The
existing `frontend/` remains the B5 Evidence Console and is **not** turned
into the write surface.

`frontend_ops/` does not exist yet; it is created by Roadmap slice M4.1.

## Rationale

- The B5 GET-only invariant is currently enforced by
  `backend/tests/test_route_scan_get_only.py` and by the read-only mount of
  `bundles/` in `docker-compose.yml`. Adding write capability into the same
  frontend surface would invite the same write capability to grow on the BFF
  side.
- Two physically separate apps make it impossible for the operator UI to
  accidentally call B5 endpoints, and impossible for B5 demo viewers to
  accidentally see write controls.
- The cost of a second Next.js app is modest (Tailwind + a thin API client),
  and is dwarfed by the audit and boundary benefits.

## Consequences

- `frontend_ops/` has its own `package.json`, `next.config.js`, build, and
  test setup. It is added to `docker-compose.yml` as an additional service
  in M4.10 without modifying the existing `frontend` service block.
- `shared/` may host minimal shared schema literals (e.g., enum values) but
  not full UI components in v0.1.
- Documentation must distinguish "Evidence Console" (B5 / `frontend/`) from
  "Operator Console" (`frontend_ops/`) consistently. `README_PRODUCT.md`
  (M8.1) must make this split explicit.
- A reviewer running `docker compose up` should see two distinct UIs on
  separate ports.

## Non-goals

- Sharing UI components or a shared design system between `frontend/` and
  `frontend_ops/` in v0.1.
- Migrating B5 Evidence Console screens into `frontend_ops/`.
- Single-sign-on or shared session between the two apps. (Tied to ADR-005.)

## Follow-up checks

- M4 acceptance row (`PRODUCT_ACCEPTANCE_MATRIX.md` §2) verifies the new app
  exists, runs in Compose, and does not modify `frontend/`.
- B5 GET-only test continues to pass at every milestone.
