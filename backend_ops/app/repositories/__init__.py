"""Repository layer for the Operations API.

Repositories are thin wrappers around SQLAlchemy `Session` calls
(`session.add`, `session.get`, `select(...)`). They MUST NOT commit
or roll back — the request-time dependency
(`backend_ops.app.db.dependencies.get_db_session`) owns transaction
boundaries, and the service layer composes higher-level workflows.

Per ADR-004 the `events`, `audit_logs`, and `human_decisions` tables
are append-only at the operational level; the repositories in this
package therefore expose **insert and read methods only** for those
tables. There is no update or delete helper anywhere in this package
for those three tables.
"""
