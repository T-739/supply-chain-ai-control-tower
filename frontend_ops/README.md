# frontend_ops — Operator Console

Write-enabled Operator Console for the **Supply Chain AI Control Tower**.

This is the surface where a human operator triages incidents, reviews
governed recommendations, and signs decisions that the policy gate then
routes to action. It is **incident-driven by design** — there is no chat
box and no free-form agent prompt as the entry point.

## How this app relates to `frontend/`

This repository contains **two** Next.js apps. They are separate on
purpose and must stay separate:

| App             | Role                                | Talks to                  | HTTP verbs |
|-----------------|-------------------------------------|---------------------------|------------|
| `frontend/`     | B5 Evidence Console (read-only)     | `backend/` (B5 BFF)       | GET only   |
| `frontend_ops/` | Operator Console (write-enabled)    | `backend_ops/` (Ops API)  | GET + writes (M4.2+) |

Why the split (see `docs/product/ADR/ADR-002-operator-console-app-strategy.md`):

- The B5 GET-only invariant is enforced by
  `backend/tests/test_route_scan_get_only.py`. Mixing write controls into
  the same UI surface invites the same write capability to grow on the
  BFF side.
- Two physically separate apps make it impossible for the operator UI to
  accidentally call B5 endpoints, and impossible for B5 demo viewers to
  accidentally see write controls.

**Do not modify `frontend/` to add operator write flows.**

## Current scope — M4.1 (skeleton only)

This slice ships **only the app skeleton**. The landing page renders a
non-chatbot Operator Console starting point with placeholder cards for
the sections later M4 slices will fill in.

### In scope for M4.1

- Standalone Next.js 14 / React 18 / TypeScript app under `frontend_ops/`.
- Minimal config: `package.json`, `tsconfig.json`, `next.config.js`,
  `next-env.d.ts`, `.gitignore`.
- App Router skeleton: `src/app/layout.tsx`, `src/app/page.tsx`,
  `src/app/globals.css`.
- Static landing page that:
  - Carries the product title `Supply Chain AI Control Tower` and the
    subtitle `Operator Console`.
  - States that the app is incident-driven, not a chatbot.
  - Reserves placeholder sections for **Incident Queue**,
    **Decision Workspace**, **Audit Timeline**, and **Demo User Context**.
  - Reserves a header placeholder for the future demo user switcher.
- Validation script: `npm run typecheck`.

### Out of scope for M4.1

The following deliberately do **not** ship in this slice:

- API client / Zod schemas (M4.2)
- Demo user switcher and `X-Demo-User-Email` wiring (M4.3)
- Incident Queue page (M4.4)
- Incident Detail page (M4.5)
- Decision Workspace form (M4.6)
- Audit Timeline UI (M4.7)
- Recommendation trigger button (M4.8)
- Frontend smoke tests (M4.9)
- `docker-compose.yml` `operator_console` service (M4.10)

No backend routes, no DB migrations, no calls to `backend_ops/`, no
imports from `backend/`, no reads of the L1 research core
(`data/cases/`, `evaluation.py`, `src/evaluation.py`,
`action_code_mapper.py`, `src/action_code_mapper.py`).

## Local development

Install once (lockfile is intentionally not committed in M4.1 — package
manager conventions across this repo are not yet fixed; M4.10 will
revisit when the Compose entry is added):

```bash
cd frontend_ops
npm install
```

Then either typecheck, build, or run the dev server:

```bash
npm run typecheck   # primary M4.1 validation
npm run build       # production build
npm run dev         # starts on http://localhost:3100
```

The dev port is **3100** to avoid colliding with the B5 frontend on 3000.

## Stack

- **Next.js 14** (App Router) — same major as `frontend/`, kept aligned
  to reduce mental switching cost between the two apps.
- **React 18** + **TypeScript 5** — same as `frontend/`.
- **Plain CSS** in `src/app/globals.css` — matches the `frontend/`
  convention. Tailwind is intentionally not introduced in M4.1 to keep
  the dependency surface minimal; if the team later decides to adopt
  it, that is a separate slice and applies to both apps consistently.

A test runner (Vitest, mirroring `frontend/`) will be added in M4.9
together with the first smoke tests; nothing in M4.1 needs it.

## Boundary reminders

- This app is part of the productization workspace and obeys
  `docs/product/PRODUCTIZATION_BOUNDARY.md`.
- Never add code here that imports from `backend/` or from the L1
  research core.
- Never add UI here that updates or deletes audit records — audit is
  append-only and the database trigger will reject such writes.
- Treat the Operator Console as supervised tooling: humans sign
  decisions; LLMs may produce candidates but never execute actions.
