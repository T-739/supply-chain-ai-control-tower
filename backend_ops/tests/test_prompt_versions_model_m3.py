"""M3.9a model-registry tests for `prompt_versions` and the new
nullable FK on `recommendations.prompt_version_id`.

Pure-Python checks against `Base.metadata` — no live DB. The
matching Alembic migration is exercised by
`test_prompt_versions_migration_m3.py`.
"""

from __future__ import annotations

import pytest
from sqlalchemy import (
    CheckConstraint,
    ForeignKeyConstraint,
    Index,
    Table,
    UniqueConstraint,
)

from backend_ops.app import models  # noqa: F401  (registers metadata)
from backend_ops.app.db.base import Base
from backend_ops.app.models.prompt_versions import PromptVersion
from backend_ops.app.models.recommendations import Recommendation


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


def _unique_constraints(name: str) -> list[UniqueConstraint]:
    return [
        c
        for c in _table(name).constraints
        if isinstance(c, UniqueConstraint)
    ]


def _indexed_columns(name: str) -> set[frozenset[str]]:
    return {
        frozenset(col.name for col in idx.columns)
        for idx in _table(name).indexes
        if isinstance(idx, Index)
    }


# --- prompt_versions table --------------------------------------------------


def test_prompt_versions_tablename() -> None:
    assert PromptVersion.__tablename__ == "prompt_versions"


def test_prompt_versions_columns_match_rfc_minimal_field_set() -> None:
    cols = _column_names("prompt_versions")
    assert cols == {
        "id",
        "prompt_id",
        "prompt_version",
        "target_agent",
        "change_note",
        "regression_status",
        "created_at",
    }


def test_prompt_versions_required_columns_are_not_null() -> None:
    table = _table("prompt_versions")
    for required in (
        "id",
        "prompt_id",
        "prompt_version",
        "target_agent",
        "change_note",
        "regression_status",
        "created_at",
    ):
        assert table.c[required].nullable is False


def test_prompt_versions_unique_on_prompt_version_target_agent() -> None:
    uqs = _unique_constraints("prompt_versions")
    matching = [
        uq for uq in uqs
        if {col.name for col in uq.columns}
        == {"prompt_id", "prompt_version", "target_agent"}
    ]
    assert len(matching) == 1, (
        "prompt_versions must declare exactly one UniqueConstraint on "
        f"(prompt_id, prompt_version, target_agent); saw {uqs}"
    )


def test_prompt_versions_regression_status_check_lists_exactly_three_values() -> None:
    checks = _check_constraints("prompt_versions")
    check = checks.get("ck_prompt_versions_regression_status")
    assert check is not None, sorted(checks)
    sql = str(check.sqltext)
    for v in ("PASSING", "FAILING", "UNKNOWN"):
        assert f"'{v}'" in sql
    for forbidden in ("'PENDING'", "'FAILED'", "'OK'"):
        assert forbidden not in sql


def test_prompt_versions_useful_indexes_present() -> None:
    indexed = _indexed_columns("prompt_versions")
    for required in (
        frozenset({"prompt_id"}),
        frozenset({"target_agent"}),
        frozenset({"regression_status"}),
        frozenset({"created_at"}),
    ):
        assert required in indexed, indexed


def test_prompt_versions_has_no_prompt_text_or_secret_fields() -> None:
    cols = _column_names("prompt_versions")
    for forbidden in (
        "prompt_text",
        "prompt_template",
        "system_prompt",
        "api_key",
        "api_secret",
        "secret",
        "credentials",
        "auth_token",
    ):
        assert forbidden not in cols, (
            f"M3.9a must store prompt-version metadata only; "
            f"{forbidden!r} would be a secret-bearing field."
        )


# --- recommendations.prompt_version_id FK (added in M3.9a) ----------------


def test_recommendations_has_prompt_version_id_column() -> None:
    assert "prompt_version_id" in _column_names("recommendations")


def test_recommendations_prompt_version_id_is_nullable() -> None:
    table = _table("recommendations")
    assert table.c.prompt_version_id.nullable is True, (
        "prompt_version_id must be nullable in M3.9a so existing "
        "M3.6 recommendation rows remain valid and so M3.9b can "
        "land the default-binding service change separately."
    )


def test_recommendations_prompt_version_id_fk_uses_restrict() -> None:
    fks = _foreign_keys("recommendations")
    matching = [
        fk for fk in fks
        if {col for col in fk.column_keys} == {"prompt_version_id"}
    ]
    assert len(matching) == 1, (
        "recommendations.prompt_version_id must declare exactly one FK"
    )
    fk = matching[0]
    referred = {elem.target_fullname for elem in fk.elements}
    assert referred == {"prompt_versions.id"}
    assert fk.ondelete == "RESTRICT"


def test_recommendations_prompt_version_id_is_indexed() -> None:
    indexed = _indexed_columns("recommendations")
    assert frozenset({"prompt_version_id"}) in indexed


def test_recommendations_has_llm_call_log_id_nullable_after_m3_10a() -> None:
    cols = _column_names("recommendations")
    assert "llm_call_log_id" in cols
    table = _table("recommendations")
    assert table.c.llm_call_log_id.nullable is True


# --- Cross-cutting: no M5 leakage on metadata -----------------------------


def test_metadata_authorizes_evidence_exports_after_m7_3a() -> None:
    # M5.1a authorized `action_attempts` / `observed_outcomes`;
    # M7.3a now legitimately registers `evidence_exports` on
    # `Base.metadata`. The table is the persistence pointer for
    # product evidence exports; the matching write route is
    # M7.3b territory.
    assert "evidence_exports" in Base.metadata.tables


# --- Route surface: M3.9a must not register a new HTTP route --------------


def test_no_new_route_registered_in_m3_9a() -> None:
    from starlette.routing import Route

    from backend_ops.app.main import app

    expected_paths = {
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
    actual_paths = {
        route.path for route in app.routes
        if isinstance(route, Route) and route.path.startswith("/ops")
    }
    assert actual_paths == expected_paths, (
        "M3.9a must leave the /ops route surface intact "
        "(plus the M5.4.2 execute-action / M5.5.2 record-outcome / "
        "M6.2 supply-network routes added later). "
        f"Extra: {actual_paths - expected_paths}; "
        f"Missing: {expected_paths - actual_paths}"
    )


@pytest.mark.parametrize("forbidden_method", ["PUT", "PATCH", "DELETE"])
def test_no_put_patch_delete_under_ops_in_m3_9a(forbidden_method: str) -> None:
    from starlette.routing import Route

    from backend_ops.app.main import app

    offenders: list[str] = []
    for route in app.routes:
        if not isinstance(route, Route):
            continue
        if not route.path.startswith("/ops"):
            continue
        if forbidden_method in (route.methods or set()):
            offenders.append(route.path)
    assert not offenders, (
        f"M3.9a must not introduce {forbidden_method} under /ops; "
        f"offenders: {offenders}"
    )
