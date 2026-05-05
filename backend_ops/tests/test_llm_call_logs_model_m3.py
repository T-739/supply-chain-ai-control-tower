"""M3.10a model-registry tests for `llm_call_logs` and the new
nullable FK on `recommendations.llm_call_log_id`.

Pure-Python checks against `Base.metadata` — no live DB. The
matching Alembic migration is exercised by
`test_llm_call_logs_migration_m3.py`.
"""

from __future__ import annotations

import pytest
from sqlalchemy import (
    CheckConstraint,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    Table,
)

from backend_ops.app import models  # noqa: F401  (registers metadata)
from backend_ops.app.db.base import Base
from backend_ops.app.models.llm_call_logs import LLMCallLog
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


def _indexed_columns(name: str) -> set[frozenset[str]]:
    return {
        frozenset(col.name for col in idx.columns)
        for idx in _table(name).indexes
        if isinstance(idx, Index)
    }


# --- llm_call_logs table --------------------------------------------------


def test_llm_call_logs_tablename() -> None:
    assert LLMCallLog.__tablename__ == "llm_call_logs"


def test_llm_call_logs_columns_match_minimum_field_set() -> None:
    cols = _column_names("llm_call_logs")
    assert cols == {
        "id",
        "prompt_version_id",
        "model",
        "token_estimate",
        "latency_ms",
        "call_status",
        "created_at",
    }


def test_llm_call_logs_required_columns_are_not_null() -> None:
    table = _table("llm_call_logs")
    for required in (
        "id",
        "prompt_version_id",
        "model",
        "call_status",
        "created_at",
    ):
        assert table.c[required].nullable is False


def test_llm_call_logs_optional_columns_are_nullable() -> None:
    table = _table("llm_call_logs")
    assert table.c.token_estimate.nullable is True
    assert table.c.latency_ms.nullable is True


def test_llm_call_logs_token_estimate_is_integer() -> None:
    table = _table("llm_call_logs")
    assert isinstance(table.c.token_estimate.type, Integer)


def test_llm_call_logs_latency_ms_is_integer() -> None:
    table = _table("llm_call_logs")
    assert isinstance(table.c.latency_ms.type, Integer)


def test_llm_call_logs_prompt_version_id_fk_uses_restrict() -> None:
    fks = _foreign_keys("llm_call_logs")
    pv_fks = [
        fk for fk in fks
        if {col for col in fk.column_keys} == {"prompt_version_id"}
    ]
    assert len(pv_fks) == 1
    fk = pv_fks[0]
    assert {elem.target_fullname for elem in fk.elements} == {
        "prompt_versions.id"
    }
    assert fk.ondelete == "RESTRICT"


def test_llm_call_logs_call_status_check_lists_exactly_three_values() -> None:
    checks = _check_constraints("llm_call_logs")
    check = checks.get("ck_llm_call_logs_call_status")
    assert check is not None, sorted(checks)
    sql = str(check.sqltext)
    for v in ("RECORDED", "FAILED", "SKIPPED"):
        assert f"'{v}'" in sql
    for forbidden in ("'OK'", "'ERROR'", "'PENDING'"):
        assert forbidden not in sql


def test_llm_call_logs_useful_indexes_present() -> None:
    indexed = _indexed_columns("llm_call_logs")
    for required in (
        frozenset({"prompt_version_id"}),
        frozenset({"model"}),
        frozenset({"call_status"}),
        frozenset({"created_at"}),
    ):
        assert required in indexed, indexed


def test_llm_call_logs_has_no_prompt_text_response_or_secret_fields() -> None:
    cols = _column_names("llm_call_logs")
    for forbidden in (
        "prompt_text",
        "prompt_template",
        "rendered_prompt",
        "system_prompt",
        "user_prompt",
        "llm_response",
        "response_text",
        "completion_text",
        "raw_request_json",
        "raw_response_json",
        "chain_of_thought",
        "api_key",
        "api_secret",
        "secret",
        "credentials",
        "auth_token",
    ):
        assert forbidden not in cols, (
            f"M3.10a must store metadata only; {forbidden!r} would be "
            "prompt-text or secret-bearing."
        )


# --- recommendations.llm_call_log_id FK (added in M3.10a) ----------------


def test_recommendations_has_llm_call_log_id_column() -> None:
    assert "llm_call_log_id" in _column_names("recommendations")


def test_recommendations_llm_call_log_id_is_nullable() -> None:
    table = _table("recommendations")
    assert table.c.llm_call_log_id.nullable is True, (
        "llm_call_log_id must be nullable in M3.10a — the M3.6/M3.9b "
        "service is unchanged and continues to insert NULL until an "
        "explicit M3.10b+ slice wires the LLM seam."
    )


def test_recommendations_llm_call_log_id_fk_uses_restrict() -> None:
    fks = _foreign_keys("recommendations")
    matching = [
        fk for fk in fks
        if {col for col in fk.column_keys} == {"llm_call_log_id"}
    ]
    assert len(matching) == 1, (
        "recommendations.llm_call_log_id must declare exactly one FK"
    )
    fk = matching[0]
    referred = {elem.target_fullname for elem in fk.elements}
    assert referred == {"llm_call_logs.id"}
    assert fk.ondelete == "RESTRICT"


def test_recommendations_llm_call_log_id_is_indexed() -> None:
    indexed = _indexed_columns("recommendations")
    assert frozenset({"llm_call_log_id"}) in indexed


# --- Cross-cutting ---------------------------------------------------------


def test_metadata_contains_llm_call_logs() -> None:
    assert "llm_call_logs" in Base.metadata.tables


def test_metadata_authorizes_evidence_exports_after_m7_3a() -> None:
    # M5.1a authorized `action_attempts` / `observed_outcomes`;
    # M7.3a now legitimately registers `evidence_exports` on
    # `Base.metadata`. The table is the persistence pointer for
    # product evidence exports; the matching write route is
    # M7.3b territory.
    assert "evidence_exports" in Base.metadata.tables


# --- Route surface: M3.10a must not register a new HTTP route -------------


def test_no_new_route_registered_in_m3_10a() -> None:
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
    assert actual_paths == expected_paths


@pytest.mark.parametrize("forbidden_method", ["PUT", "PATCH", "DELETE"])
def test_no_put_patch_delete_under_ops_in_m3_10a(forbidden_method: str) -> None:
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
    assert not offenders
