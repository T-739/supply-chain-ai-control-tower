# ADR-004: Event Append Strategy

## Status

Accepted (M0.5). Resolves the RFC §25 open question on append-event
semantics.

## Context

Each `Incident` accumulates a stream of `Event` records over its lifetime:
the original triggering event, follow-up signals from CSV imports, mock
webhooks, manual operator entries, and the like. The RFC requires that this
stream be **operational evidence**, distinct from `OracleTruth`, and visible
in audit. Two questions had to be pinned:

1. Is the event history append-only, or may events be edited / deleted?
2. Where do events enter the system — only via a dedicated append endpoint,
   or also at incident creation time?

## Decision

- **Event history is append-only.** Events are inserted, never updated and
  never deleted. The DB schema enforces this with the same posture as
  `audit_logs`: services and repositories expose insert and read paths only;
  no UPDATE / DELETE method is offered.
- **`POST /ops/incidents` MAY create an initial event.** When the request
  body carries an initial event payload, the incident is created together
  with one initial `events` row in the same transaction, and one
  `audit_logs` row records the creation. If no initial event is supplied,
  no `events` row is inserted at creation.
- **`POST /ops/incidents/{id}/events` appends additional events.** This is
  the long-term ingestion endpoint, used by mock webhooks (M6.5), CSV / JSON
  importers (M6.3 / M6.4), and manual operator entries. Each successful
  append writes one `events` row plus one `audit_logs` row, transactionally.
- **Events are operational records, not OracleTruth.** They describe what
  the operations system observed, not benchmark answers. They MUST NOT be
  promoted into `data/cases/`.

## Rationale

- Append-only event history is the only shape that lets the audit trail
  reconstruct what the operator saw at each decision point. Editing or
  deleting events would silently rewrite history.
- Allowing an initial event at incident creation removes a needless
  two-call dance for the common case ("an alert came in"), while keeping
  the dedicated append endpoint as the canonical long-term ingress.
- The same append-only posture as `audit_logs` simplifies reasoning: two
  tables, one rule, one DB-level enforcement story (extending the M2.10
  trigger pattern to `events` if needed in M2 or M6 hardening).
- Treating events as operational (not oracle) keeps the L1 isolation
  enforced by `PRODUCTIZATION_BOUNDARY.md` §2.4 intact even as more event
  sources are added.

## Consequences

- The Pydantic schema for `POST /ops/incidents` includes an optional
  `initial_event` field; when present, validation rules match the dedicated
  append endpoint's schema.
- `POST /ops/incidents/{id}/events` has no PUT or DELETE counterpart.
- The audit timeline (`GET /ops/incidents/{id}/audit`) renders incident
  creation + initial event as two distinct audit rows when both happen,
  and as one row when only the incident is created.
- A future bulk import (M6.3 / M6.4) reuses the same insert-and-audit code
  path; bulk failures roll back per-event, never rewrite an inserted event.
- Replays / re-imports do not modify prior `events` rows; they insert new
  ones with their own `received_at` timestamps and an explicit
  `source_type` (`CSV` / `WEBHOOK` / `MANUAL` / `MOCK_CONNECTOR` per RFC
  §10.4). De-duplication, if added later, is done at read or analytics
  time, not by deleting rows.

## Non-goals

- Real ERP / WMS / TMS event ingestion in v0.1.
- Event correlation or merging at write time (B2 correlator-style work is
  out of scope until the product backbone exists; see boundary §2.6).
- Event editing UI in `frontend_ops/`.

## Follow-up checks

- M2.5 append-event test confirms event history is append-only and that
  each append writes exactly one audit row.
- M2 product invariant test verifies no UPDATE/DELETE path exists for
  `events`.
- M6.5 mock webhook reuses the same append path; no new write surface.
