# ADR-003: Database Layer Strategy

## Status

Accepted (M0.5). Resolves RFC §25 Q3.

## Context

The Operations API needs a persistence layer for incidents, events,
recommendations, policy decisions, human-signed decisions, action attempts,
observed outcomes, and append-only audit logs. Two candidate stacks were
considered:

1. **SQLAlchemy 2.0 + Alembic + separate Pydantic schemas.** DB models and
   API schemas are explicit and distinct.
2. **SQLModel (DB model = API schema).** Faster CRUD scaffolding, less code,
   one source of truth per table.

The system is audit-heavy: every write must produce an `audit_logs` row;
`audit_logs` itself is append-only at the DB level (Roadmap M2.10);
`recommendations.governance_truth_json` is immutable per recommendation;
`HumanSignedDecision` and `ObservedOutcome` are auditable artifacts whose
on-the-wire shape may legitimately differ from the DB shape (e.g., redacted
or composed fields).

The RFC explicitly lists both SQLAlchemy 2.0 and SQLModel as acceptable but
emphasizes Alembic, PostgreSQL, and schema discipline.

## Decision

The Operations API uses:

- **SQLAlchemy 2.0** with typed declarative mapping (`Mapped[...]`,
  `mapped_column`) for all DB models. No `create_all` shortcut in any
  environment.
- **Alembic** for schema migrations from M1.4 onward. Migrations are
  reviewable diffs; the migration tree must rebuild from `base` on a clean
  DB at every milestone.
- **Separate Pydantic v2 schemas** for API request and response shapes. DB
  models live under `backend_ops/.../models/`; API schemas live under
  `backend_ops/.../schemas/`. The two import directions are: routes import
  schemas; services and repositories import models; schemas never import
  models directly.

SQLModel is **not** used as the main DB layer in v0.1.

## Rationale

- Audit and immutability invariants are easier to enforce when the DB shape
  is allowed to differ from the API shape. Examples: `audit_logs` carries
  `before_state` / `after_state` JSON columns that are never returned
  verbatim by the API; `recommendations.governance_truth_json` is a snapshot
  whose API representation may be flattened.
- Alembic migrations make the schema reviewable PR-by-PR and rebuildable
  from scratch in CI and local Compose.
- SQLAlchemy 2.0's typed declarative API gives most of SQLModel's developer
  ergonomics without merging the two schema layers.
- The cost of writing a Pydantic schema next to a SQLAlchemy model is small
  and pays off the first time an API field needs to differ from a column.

## Consequences

- M1.2 dependency setup adds `sqlalchemy>=2`, `alembic`, `psycopg[binary]`
  (or `psycopg2-binary` if the team prefers), `pydantic>=2`, and `pytest`
  to `backend_ops/` (or to a top-level project file if the team chooses to
  introduce one — that sub-decision is for M1.2, not this ADR).
- Every schema PR from M1.6 onward includes both a SQLAlchemy model and a
  Pydantic schema (or explicitly states that a schema is not yet needed),
  plus the RFC §10.4 field mapping required by `PRODUCT_ACCEPTANCE_MATRIX.md`
  §4.
- A migration rebuild test runs at M1.9 and is kept green forever.
- The B5 stack (`backend/`) is not affected. It does not use Postgres and
  remains GET-only on bundle artifacts.

## Non-goals

- Adopting an ORM other than SQLAlchemy.
- Auto-generating Pydantic schemas from SQLAlchemy models in v0.1; explicit
  separation is the point.
- Database role / grant hardening at M1; the M2.10 trigger is the first
  hardening step, and DB-role hardening is M7.9.
- Multi-tenant database isolation in v0.1 (single Postgres database with an
  `organization_id` column is sufficient for the demo).

## Follow-up checks

- M1.4 (Alembic scaffold): `alembic upgrade head` and the rebuild test
  pass.
- M1.6 (initial ops tables) PR carries an RFC §10.4 field mapping table.
- M2.10 (audit DB trigger) test confirms `UPDATE audit_logs` and
  `DELETE audit_logs` raise.
- M3.1 (truth schemas): each new schema PR includes both DB model and API
  schema, plus the RFC §10.4 mapping.
