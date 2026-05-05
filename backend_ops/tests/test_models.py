"""M1.5 / M1.6 model-registry tests.

Verifies that `Base.metadata` carries exactly the tables this slice is
allowed to introduce, that key columns and check constraints are
present, and that no future-milestone tables have leaked in.

Pure-Python checks — no DB connection.
"""

from __future__ import annotations

import pytest
from sqlalchemy import CheckConstraint, ForeignKeyConstraint, Index, Table

from backend_ops.app import models  # noqa: F401  (registers metadata)
from backend_ops.app.db.base import Base

ALLOWED_TABLES = {
    # Identity (M1.5)
    "organizations",
    "roles",
    "users",
    # Initial operations (M1.6)
    "incidents",
    "events",
    "audit_logs",
    "human_decisions",
    # Recommendations (M3.2)
    "recommendations",
    "policy_decisions",
    # Prompt registry (M3.9a)
    "prompt_versions",
    # LLM call log placeholder (M3.10a)
    "llm_call_logs",
    # Action / outcome schema foundation (M5.1a)
    "action_attempts",
    "observed_outcomes",
    # Configurable-twin schema foundation (M6.1)
    "supply_networks",
    "suppliers",
    "warehouses",
    "carriers",
    "customer_zones",
    "inventory",
    "cost_policies",
    "sla_policies",
    # Evidence export persistence (M7.3a)
    "evidence_exports",
}

# After M6.1 the configurable-twin tables are legitimately registered
# alongside the M1–M5 tables. After M7.3a the `evidence_exports`
# pointer table is also legitimately registered. No further future-
# only table is currently expected; the set below is kept as a seam
# so a later slice can list still-future tables without changing
# the test surface.
FORBIDDEN_FUTURE_TABLES: set[str] = set()


def _table(name: str) -> Table:
    table = Base.metadata.tables.get(name)
    assert table is not None, f"expected table {name!r} on Base.metadata"
    return table


def _column_names(name: str) -> set[str]:
    return {col.name for col in _table(name).columns}


def _check_constraints(name: str) -> dict[str, CheckConstraint]:
    return {
        c.name: c
        for c in _table(name).constraints
        if isinstance(c, CheckConstraint) and c.name is not None
    }


def _foreign_keys(name: str) -> list[ForeignKeyConstraint]:
    return [
        c
        for c in _table(name).constraints
        if isinstance(c, ForeignKeyConstraint)
    ]


def _indexed_columns(name: str) -> set[frozenset[str]]:
    return {
        frozenset(col.name for col in idx.columns)
        for idx in _table(name).indexes
        if isinstance(idx, Index)
    }


# ---------------------------------------------------------------------------
# Registry shape
# ---------------------------------------------------------------------------


def test_metadata_contains_exactly_the_allowed_tables() -> None:
    assert set(Base.metadata.tables) == ALLOWED_TABLES, (
        "Base.metadata must contain only M1.5/M1.6 tables. "
        f"Extra: {set(Base.metadata.tables) - ALLOWED_TABLES}; "
        f"Missing: {ALLOWED_TABLES - set(Base.metadata.tables)}"
    )


def test_metadata_does_not_contain_future_tables() -> None:
    """No table outside the closed `ALLOWED_TABLES` set may
    appear on `Base.metadata`. After M7.3a the `evidence_exports`
    table is admitted into `ALLOWED_TABLES`; the matching
    `FORBIDDEN_FUTURE_TABLES` seam is now empty but kept so a
    later slice can list a still-future table without changing
    the test surface."""
    leaked = FORBIDDEN_FUTURE_TABLES & set(Base.metadata.tables)
    assert not leaked, (
        f"Forbidden future tables found on Base.metadata: {leaked}."
    )


# ---------------------------------------------------------------------------
# Identity tables (M1.5)
# ---------------------------------------------------------------------------


def test_organizations_columns_and_unique() -> None:
    assert _column_names("organizations") >= {"id", "name", "created_at"}
    table = _table("organizations")
    assert table.c.name.unique or any(
        "name" in {col.name for col in c.columns}
        for c in table.constraints
        if c.__class__.__name__ == "UniqueConstraint"
    )
    assert table.c.name.nullable is False


def test_roles_columns_and_unique() -> None:
    assert _column_names("roles") >= {
        "id",
        "name",
        "description",
        "created_at",
    }
    table = _table("roles")
    assert table.c.name.nullable is False


def test_users_columns_fks_and_unique() -> None:
    assert _column_names("users") >= {
        "id",
        "organization_id",
        "role_id",
        "email",
        "display_name",
        "is_active",
        "created_at",
    }
    table = _table("users")
    assert table.c.email.nullable is False
    fk_targets = {
        tuple(sorted(fk.column.table.name for fk in fkc.elements))
        for fkc in _foreign_keys("users")
    }
    # Two FKs: users.organization_id -> organizations(id), users.role_id -> roles(id)
    target_tables = {
        fk.column.table.name
        for fkc in _foreign_keys("users")
        for fk in fkc.elements
    }
    assert {"organizations", "roles"} <= target_tables
    # email must be unique
    assert any(
        "email" in {col.name for col in c.columns}
        for c in table.constraints
        if c.__class__.__name__ == "UniqueConstraint"
    ) or table.c.email.unique


# ---------------------------------------------------------------------------
# Operations tables (M1.6)
# ---------------------------------------------------------------------------


def test_incidents_columns_status_check_and_indexes() -> None:
    cols = _column_names("incidents")
    assert {
        "id",
        "organization_id",
        "network_id",
        "title",
        "incident_type",
        "severity",
        "status",
        "created_at",
        "updated_at",
        "sla_deadline_at",
    } <= cols
    assert "ck_incidents_status" in _check_constraints("incidents")
    indexed = _indexed_columns("incidents")
    assert frozenset({"status"}) in indexed
    assert frozenset({"organization_id"}) in indexed
    assert frozenset({"incident_type"}) in indexed


def test_events_columns_source_check_and_indexes() -> None:
    cols = _column_names("events")
    assert {
        "id",
        "incident_id",
        "event_type",
        "source_type",
        "payload_json",
        "received_at",
    } <= cols
    assert "ck_events_source_type" in _check_constraints("events")
    indexed = _indexed_columns("events")
    assert frozenset({"incident_id"}) in indexed
    assert frozenset({"event_type"}) in indexed


def test_audit_logs_columns_actor_check_and_indexes() -> None:
    cols = _column_names("audit_logs")
    assert {
        "id",
        "incident_id",
        "actor_type",
        "actor_id",
        "event_name",
        "before_json",
        "after_json",
        "created_at",
    } <= cols
    assert "ck_audit_logs_actor_type" in _check_constraints("audit_logs")
    indexed = _indexed_columns("audit_logs")
    assert frozenset({"incident_id"}) in indexed
    assert frozenset({"created_at"}) in indexed


def test_human_decisions_columns_checks_and_indexes() -> None:
    cols = _column_names("human_decisions")
    assert {
        "id",
        "incident_id",
        "user_id",
        "role",
        "decision_type",
        "selected_action_type",
        "rationale",
        "signed_at",
    } <= cols
    checks = _check_constraints("human_decisions")
    assert "ck_human_decisions_decision_type" in checks
    assert "ck_human_decisions_selected_action_type" in checks

    indexed = _indexed_columns("human_decisions")
    assert frozenset({"incident_id"}) in indexed
    assert frozenset({"user_id"}) in indexed

    # rationale must remain nullable at the DB layer; service layer
    # enforces the REJECT/OVERRIDE rule (M2.7).
    assert _table("human_decisions").c.rationale.nullable is True
    # selected_action_type must be nullable (REQUEST_MORE_INFO has none).
    assert _table("human_decisions").c.selected_action_type.nullable is True


def test_human_decisions_fk_targets_users_and_incidents() -> None:
    targets = {
        fk.column.table.name
        for fkc in _foreign_keys("human_decisions")
        for fk in fkc.elements
    }
    assert {"users", "incidents"} <= targets


# ---------------------------------------------------------------------------
# Append-only / no-cascade-delete invariants
# ---------------------------------------------------------------------------


def _incident_fk_ondelete(child_table: str) -> str | None:
    """Return the ondelete clause for the FK that targets incidents.id."""
    for fkc in _foreign_keys(child_table):
        for fk in fkc.elements:
            if fk.column.table.name == "incidents":
                return fkc.ondelete
    raise AssertionError(
        f"{child_table} has no FK targeting incidents.id"
    )


@pytest.mark.parametrize(
    "child_table",
    ["events", "audit_logs", "human_decisions"],
)
def test_incident_child_fk_uses_restrict_not_cascade(child_table: str) -> None:
    ondelete = _incident_fk_ondelete(child_table)
    assert ondelete == "RESTRICT", (
        f"{child_table}.incident_id must use ON DELETE RESTRICT to "
        f"protect operational evidence; saw {ondelete!r}. CASCADE would "
        "let an incident delete silently take its events / audit / "
        "human-decision rows with it, which violates the audit "
        "boundary."
    )


@pytest.mark.parametrize(
    "rel_attr",
    ["events", "audit_logs", "human_decisions"],
)
def test_incident_relationship_does_not_cascade_delete(rel_attr: str) -> None:
    from backend_ops.app.models import Incident

    cascade = getattr(Incident, rel_attr).property.cascade
    assert cascade.delete is False, (
        f"Incident.{rel_attr} relationship must not include 'delete' "
        "cascade; child rows are append-only operational evidence."
    )
    assert cascade.delete_orphan is False, (
        f"Incident.{rel_attr} relationship must not include "
        "'delete-orphan' cascade; ORM-level removal must not silently "
        "drop evidence rows."
    )


# ---------------------------------------------------------------------------
# users.is_active default consistency
# ---------------------------------------------------------------------------


def test_users_is_active_has_server_default_true() -> None:
    column = _table("users").c.is_active
    assert column.nullable is False
    assert column.server_default is not None, (
        "users.is_active must carry a server_default so DB inserts that "
        "omit the column still mark the user active. The Python-side "
        "default=True is not enough on its own."
    )
    rendered = str(column.server_default.arg).strip().lower()
    assert rendered == "true", (
        f"users.is_active server_default should render as TRUE; got "
        f"{rendered!r}."
    )
