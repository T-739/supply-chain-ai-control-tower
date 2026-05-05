"""M5.1a model-registry tests for `action_attempts` and
`observed_outcomes`.

Pure-Python checks against `Base.metadata` — no live DB. The matching
Alembic migration is exercised by
`test_action_outcomes_migration_m5.py`.

This slice is **schema foundation only**: no repository, service, or
HTTP route is introduced. Tests below also assert that the model
module does not change the live FastAPI route surface.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from sqlalchemy import CheckConstraint, ForeignKeyConstraint, Index, Table
from sqlalchemy.dialects.postgresql import JSONB

from backend_ops.app import models  # noqa: F401  (registers metadata)
from backend_ops.app.db.base import Base
from backend_ops.app.models.action_outcomes import (
    ActionAttempt,
    ObservedOutcome,
)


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


# --- Both tables present on metadata ---------------------------------------


def test_metadata_contains_action_attempts_and_observed_outcomes() -> None:
    assert "action_attempts" in Base.metadata.tables
    assert "observed_outcomes" in Base.metadata.tables


# --- ActionAttempt table ---------------------------------------------------


def test_action_attempt_tablename() -> None:
    assert ActionAttempt.__tablename__ == "action_attempts"


def test_action_attempts_columns_match_rfc_minimal_field_set() -> None:
    cols = _column_names("action_attempts")
    assert cols == {
        "id",
        "incident_id",
        "action_type",
        "status",
        "request_payload_json",
        "response_payload_json",
        "created_at",
        "completed_at",
    }


def test_action_attempts_nullability() -> None:
    table = _table("action_attempts")
    assert table.c.id.nullable is False
    assert table.c.incident_id.nullable is False
    assert table.c.action_type.nullable is False
    assert table.c.status.nullable is False
    assert table.c.request_payload_json.nullable is False
    # PENDING attempts may not have a response yet.
    assert table.c.response_payload_json.nullable is True
    assert table.c.created_at.nullable is False
    # PENDING attempts have no completion timestamp.
    assert table.c.completed_at.nullable is True


def test_action_attempts_payload_columns_use_jsonb() -> None:
    table = _table("action_attempts")
    assert isinstance(table.c.request_payload_json.type, JSONB)
    assert isinstance(table.c.response_payload_json.type, JSONB)


def test_action_attempts_created_at_has_server_default() -> None:
    table = _table("action_attempts")
    assert table.c.created_at.server_default is not None


def test_action_attempts_action_type_check_lists_exact_vocabulary() -> None:
    checks = _check_constraints("action_attempts")
    assert "ck_action_attempts_action_type" in checks
    sql = str(checks["ck_action_attempts_action_type"].sqltext)
    for v in ("EXPEDITE", "TRANSFER", "COMPENSATE", "NO_ACTION"):
        assert f"'{v}'" in sql, v
    # No leakage from sibling vocabularies.
    for forbidden in ("'PENDING'", "'EXECUTED'", "'APPROVE'", "'REJECT'"):
        assert forbidden not in sql


def test_action_attempts_status_check_lists_exact_vocabulary() -> None:
    checks = _check_constraints("action_attempts")
    assert "ck_action_attempts_status" in checks
    sql = str(checks["ck_action_attempts_status"].sqltext)
    for v in ("PENDING", "EXECUTED", "FAILED", "CANCELLED"):
        assert f"'{v}'" in sql, v
    for forbidden in (
        "'EXPEDITE'",
        "'TRANSFER'",
        "'OPEN'",
        "'WAITING_HUMAN'",
    ):
        assert forbidden not in sql


def test_action_attempts_fk_to_incidents_uses_restrict() -> None:
    fks = _foreign_keys("action_attempts")
    incident_fk = next(
        (
            fkc
            for fkc in fks
            for fk in fkc.elements
            if fk.column.table.name == "incidents"
        ),
        None,
    )
    assert incident_fk is not None, (
        "action_attempts must carry an FK to incidents.id"
    )
    assert incident_fk.ondelete == "RESTRICT", (
        "action_attempts.incident_id must use ON DELETE RESTRICT to "
        f"protect operational evidence; saw {incident_fk.ondelete!r}."
    )


def test_action_attempts_indexes_cover_incident_id_and_status() -> None:
    indexed = _indexed_columns("action_attempts")
    assert frozenset({"incident_id"}) in indexed
    assert frozenset({"status"}) in indexed


# --- ObservedOutcome table -------------------------------------------------


def test_observed_outcome_tablename() -> None:
    assert ObservedOutcome.__tablename__ == "observed_outcomes"


def test_observed_outcomes_columns_match_rfc_minimal_field_set() -> None:
    cols = _column_names("observed_outcomes")
    assert cols == {
        "id",
        "incident_id",
        "action_attempt_id",
        "cost_actual",
        "sla_preserved",
        "delay_hours",
        "customer_impact",
        "outcome_status",
        "recorded_at",
    }


def test_observed_outcomes_nullability() -> None:
    table = _table("observed_outcomes")
    assert table.c.id.nullable is False
    assert table.c.incident_id.nullable is False
    assert table.c.action_attempt_id.nullable is False
    assert table.c.cost_actual.nullable is False
    assert table.c.sla_preserved.nullable is False
    assert table.c.delay_hours.nullable is False
    # `customer_impact` is free-form; nullable in M5.1a until M5.5
    # decides on a closed vocabulary.
    assert table.c.customer_impact.nullable is True
    assert table.c.outcome_status.nullable is False
    assert table.c.recorded_at.nullable is False


def test_observed_outcomes_recorded_at_has_server_default() -> None:
    table = _table("observed_outcomes")
    assert table.c.recorded_at.server_default is not None


def test_observed_outcomes_fks_use_restrict() -> None:
    fks = _foreign_keys("observed_outcomes")
    by_target = {
        fk.column.table.name: fkc
        for fkc in fks
        for fk in fkc.elements
    }
    assert "incidents" in by_target, (
        "observed_outcomes must carry an FK to incidents.id"
    )
    assert "action_attempts" in by_target, (
        "observed_outcomes must carry an FK to action_attempts.id"
    )
    assert by_target["incidents"].ondelete == "RESTRICT", (
        "observed_outcomes.incident_id must use ON DELETE RESTRICT."
    )
    assert by_target["action_attempts"].ondelete == "RESTRICT", (
        "observed_outcomes.action_attempt_id must use ON DELETE "
        "RESTRICT."
    )


def test_observed_outcomes_non_negative_checks_present() -> None:
    checks = _check_constraints("observed_outcomes")
    assert "ck_observed_outcomes_cost_actual_non_negative" in checks
    assert "ck_observed_outcomes_delay_hours_non_negative" in checks


def test_observed_outcomes_has_no_outcome_status_check_constraint() -> None:
    """The closed `outcome_status` vocabulary is deferred to M5.5
    endpoint validation per the M5.1a slice scope. No DB CHECK is
    introduced here, and no Literal is pinned in the schema.
    """
    checks = _check_constraints("observed_outcomes")
    for name in checks:
        assert "outcome_status" not in name, (
            f"M5.1a must not introduce an outcome_status CHECK; "
            f"saw {name!r}."
        )


def test_observed_outcomes_indexes_cover_required_columns() -> None:
    indexed = _indexed_columns("observed_outcomes")
    assert frozenset({"incident_id"}) in indexed
    assert frozenset({"action_attempt_id"}) in indexed
    assert frozenset({"recorded_at"}) in indexed


# --- Cross-cutting boundary checks ----------------------------------------


def test_action_outcome_module_does_not_import_l1_or_path_bc() -> None:
    """`backend_ops/app/models/action_outcomes.py` must not import
    Path B/C runtime, L1 research-core artifacts, or any LLM provider
    SDK.
    """
    import ast

    path = (
        Path(__file__).resolve().parent.parent
        / "app"
        / "models"
        / "action_outcomes.py"
    )
    tree = ast.parse(path.read_text(encoding="utf-8"))

    forbidden_top_levels = {
        "data",
        "evaluation",
        "src",
        "scripts",
        "tools",
        "backend",
        "action_code_mapper",
        "openai",
        "anthropic",
    }
    offenders: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name.split(".", 1)[0] in forbidden_top_levels:
                    offenders.append(alias.name)
        elif isinstance(node, ast.ImportFrom):
            if node.module is None:
                continue
            if node.module.split(".", 1)[0] in forbidden_top_levels:
                offenders.append(node.module)

    assert not offenders, (
        f"M5.1a model module imports forbidden top-level package(s): "
        f"{offenders}"
    )


def test_action_outcome_schema_module_does_not_import_models() -> None:
    """Per ADR-003, schemas must remain independent of SQLAlchemy
    models. Lock that boundary at the AST level for the new module.
    """
    import ast

    path = (
        Path(__file__).resolve().parent.parent
        / "app"
        / "schemas"
        / "action_outcomes.py"
    )
    tree = ast.parse(path.read_text(encoding="utf-8"))
    offenders: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            if node.module is None:
                continue
            if node.module.startswith("sqlalchemy"):
                offenders.append(node.module)
            if node.module.startswith("backend_ops.app.models"):
                offenders.append(node.module)
        elif isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name.startswith("sqlalchemy"):
                    offenders.append(alias.name)

    assert not offenders, (
        f"M5.1a schema module imports forbidden module(s): {offenders}"
    )


def test_action_outcome_models_have_correct_class_names() -> None:
    """The model classes must match the exported names — guards
    against rename drift that would break service imports later.
    """
    assert ActionAttempt.__name__ == "ActionAttempt"
    assert ObservedOutcome.__name__ == "ObservedOutcome"
    # Both must be exported from the model package init for the
    # Alembic env to register them.
    assert hasattr(models, "ActionAttempt")
    assert hasattr(models, "ObservedOutcome")


# --- Route surface unchanged in M5.1a -------------------------------------


def test_m5_1a_models_did_not_register_a_new_route() -> None:
    """Importing the M5.1a model + schema modules must not change
    the live FastAPI `/ops` route surface beyond what later slices
    legitimately add. After M5.5.2 the surface contains the M3.6b
    set plus `execute-action` and `record-outcome`.
    """
    from starlette.routing import Route

    from backend_ops.app.main import app

    expected = {
        "/ops/health",
        "/ops/incidents",
        "/ops/incidents/{incident_id}",
        "/ops/incidents/{incident_id}/events",
        "/ops/incidents/{incident_id}/status-transition",
        "/ops/incidents/{incident_id}/human-decision",
        "/ops/incidents/{incident_id}/audit",
        "/ops/incidents/{incident_id}/run-recommendation",
        # M5.4.2 — operator-triggered execute-action endpoint.
        "/ops/incidents/{incident_id}/execute-action",
        # M5.5.2 — operator-triggered record-outcome endpoint.
        "/ops/incidents/{incident_id}/record-outcome",
        # M6.2 — top-level supply-network CRUD foundation.
        "/ops/networks",
        "/ops/networks/{network_id}",
        # M6.4 — top-level supply-network read-only child
        # resource list routes (warehouses / inventory /
        # suppliers / carriers / customer-zones).
        "/ops/networks/{network_id}/warehouses",
        "/ops/networks/{network_id}/inventory",
        "/ops/networks/{network_id}/suppliers",
        "/ops/networks/{network_id}/carriers",
        "/ops/networks/{network_id}/customer-zones",
        # M6.7 — operator-triggered stockout-incident generation
        # route. Wraps the M6.6 route-free service.
        "/ops/networks/{network_id}/stockout-incidents",
        "/ops/networks/{network_id}/stockout-candidates",
        "/ops/incidents/{incident_id}/export-bundle",
    }
    actual = {
        route.path
        for route in app.routes
        if isinstance(route, Route) and route.path.startswith("/ops")
    }
    assert actual == expected, (
        f"unexpected /ops route diff: {actual ^ expected}"
    )

    # No evidence-export route exists yet — that's M7 territory.
    for route in app.routes:
        if not isinstance(route, Route):
            continue
        for forbidden in (
            "/evidence-export",
            "/export-evidence",
            "/observed-outcomes",
        ):
            assert forbidden not in route.path, (
                f"`{forbidden}` is future-slice territory; "
                f"saw {route.path!r}."
            )


@pytest.mark.parametrize(
    "forbidden_method",
    ["PUT", "PATCH", "DELETE"],
)
def test_no_put_patch_delete_under_ops_after_m5_1a(
    forbidden_method: str,
) -> None:
    from starlette.routing import Route

    from backend_ops.app.main import app

    illegal: list[str] = []
    for route in app.routes:
        if not isinstance(route, Route):
            continue
        if not route.path.startswith("/ops"):
            continue
        if forbidden_method in (route.methods or set()):
            illegal.append(route.path)
    assert not illegal, illegal
