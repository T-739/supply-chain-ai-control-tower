# ADR-005: Demo Identity Strategy

## Status

Accepted (M0.5). Resolves RFC §25 Q5.

## Context

`HumanSignedDecision` requires a real `user_id` and `role` so that
APPROVE / REJECT / OVERRIDE / REQUEST_MORE_INFO actions are attributable.
The RFC explicitly lists full OAuth / SSO as a v0.1 non-goal but also
requires identity on every signed decision. v0.1 is a local portfolio-grade
demo, not a production deployment, and adding a full auth stack would
expand the scope by an order of magnitude without improving the
demonstrable governance story.

## Decision

v0.1 uses **seeded demo users** plus a future **`X-Demo-User-Email`
HTTP header** for identity, with no password login, no OAuth, no SSO, and
no full session system.

Seeded users (created by the M1.7 seed script):

- `ops_manager@example.com` — role `OPS_MANAGER`
- `approver@example.com` — role `APPROVER`
- `admin@example.com` — role `ADMIN`

Identity flow:

- The `frontend_ops/` Operator Console (M4.3) provides a user switcher that
  stores the chosen email in `localStorage` and sends it on every API call
  as the `X-Demo-User-Email` header.
- `backend_ops/` resolves `X-Demo-User-Email` to the corresponding seeded
  user. A missing or unknown header is rejected with `401 Unauthorized`.
- The resolved `user_id` and `role` are written into `human_decisions`
  (per RFC §10.4) and into the `audit_logs` actor fields for every product
  write.

## Rationale

- Seeded users give signed decisions a real identity so the audit story
  works end-to-end without inventing a fake "system user".
- A header-based identity keeps the API stateless and easy to test from
  cURL / Postman / pytest.
- Skipping passwords, OAuth, and sessions keeps the local demo runnable in
  one Compose `up`, with no API keys, secrets, or external auth provider
  setup required.
- The boundary between "demo identity" and "production identity" is sharp:
  v0.1 has none of the trappings of production auth and should never be
  mistaken for it. Any later production deployment swaps this layer for a
  real auth provider without changing the audit shape.

## Consequences

- The seed script (M1.7) is the source of truth for the demo identity set.
  Adding a user means editing the seed script and re-running it; there is
  no UI to create users in v0.1.
- Tests rely on the same seeded users. The "demo user header test" (M4)
  verifies header → seeded-user resolution and the rejection of missing /
  unknown headers.
- `SAFE_CLAIMS.md` (M8.7) must explicitly state that v0.1 has no
  production auth, that the user switcher is a demo affordance, and that
  the system is not deployed publicly.
- `frontend_ops/` and `backend_ops/` carry a constant string for the
  header name; `shared/` may host this literal once it is needed in more
  than one place.

## Non-goals

- Password login, password reset, MFA.
- OAuth, OIDC, SAML, or any external identity provider.
- Session cookies, CSRF tokens, refresh tokens.
- Per-user access control beyond the three seeded roles.
- Multi-tenant identity federation.

## Follow-up checks

- M1.5 (identity tables) and M1.7 (seed script) PRs include the three
  seeded emails verbatim and the role assignments above.
- M2.7 (human decision endpoint) test confirms `human_decisions.user_id`
  is populated from the resolved seeded user.
- M4 demo user header test passes.
- `SAFE_CLAIMS.md` (M8.7) calls out the demo-only nature of identity.
