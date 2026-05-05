"""M3.2 model-registry tests for `recommendations` and
`policy_decisions`.

Pure-Python checks against `Base.metadata` — no live DB. The
matching Alembic migration is exercised by
`test_recommendation_migration_m3.py`.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest
from sqlalchemy import (
    CheckConstraint,
    ForeignKeyConstraint,
    Index,
    Table,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB

from backend_ops.app import models  # noqa: F401  (registers metadata)
from backend_ops.app.db.base import Base
from backend_ops.app.models.recommendations import (
    PolicyDecision,
    Recommendation,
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


# --- Recommendation table ---------------------------------------------------


def test_recommendation_tablename() -> None:
    assert Recommendation.__tablename__ == "recommendations"


def test_recommendations_columns_match_rfc_minimal_field_set() -> None:
    cols = _column_names("recommendations")
    assert cols == {
        "id",
        "incident_id",
        "governance_truth_json",
        "operations_output_json",
        "cost_output_json",
        "retrieval_evidence_json",
        "model_version",
        "policy_version",
        "created_at",
        # Beyond RFC §10.4 — added in M3.9a as a nullable FK to
        # `prompt_versions.id`. M3.9b populates it on every fresh
        # recommendation.
        "prompt_version_id",
        # Beyond RFC §10.4 — added in M3.10a as a nullable FK to
        # `llm_call_logs.id`. Stays NULL until an explicit M3.10b+
        # slice wires the LLM seam.
        "llm_call_log_id",
    }


def test_recommendations_jsonb_columns_are_jsonb_typed() -> None:
    table = _table("recommendations")
    for json_col in (
        "governance_truth_json",
        "operations_output_json",
        "cost_output_json",
        "retrieval_evidence_json",
    ):
        col = table.c[json_col]
        assert isinstance(col.type, JSONB), (
            f"{json_col} must be JSONB; got {type(col.type).__name__}"
        )
        assert col.nullable is False, f"{json_col} must be NOT NULL"


def test_recommendations_required_columns_are_not_null() -> None:
    table = _table("recommendations")
    for required in (
        "id",
        "incident_id",
        "model_version",
        "policy_version",
        "created_at",
    ):
        assert table.c[required].nullable is False


def test_recommendations_incident_id_fk_uses_restrict() -> None:
    fks = _foreign_keys("recommendations")
    incident_fks = [
        fk for fk in fks
        if {col for col in fk.column_keys} == {"incident_id"}
    ]
    assert len(incident_fks) == 1
    fk = incident_fks[0]
    referred = {elem.target_fullname for elem in fk.elements}
    assert referred == {"incidents.id"}
    assert fk.ondelete == "RESTRICT"


def test_recommendations_incident_id_is_indexed_but_not_unique() -> None:
    indexed = _indexed_columns("recommendations")
    assert frozenset({"incident_id"}) in indexed, indexed
    # Not unique: reruns must create new rows for the same incident.
    table = _table("recommendations")
    assert not table.c.incident_id.unique
    for c in table.constraints:
        if isinstance(c, UniqueConstraint):
            cols = {col.name for col in c.columns}
            assert cols != {"incident_id"}, (
                "recommendations.incident_id must NOT be unique; rerun "
                "must be allowed."
            )


def test_recommendations_has_no_status_column() -> None:
    # M3.1b's `RECOMMENDATION_STATUS_PROPOSED` constant exists for
    # API/typing purposes only. The DB table stays aligned with RFC
    # §10.4 minimal fields (no status column).
    cols = _column_names("recommendations")
    assert "status" not in cols
    assert "recommendation_status" not in cols


def test_recommendations_llm_call_log_id_is_nullable() -> None:
    """M3.10a added a nullable `llm_call_log_id` FK as a placeholder.
    The M3.6/M3.9b service does NOT populate it; every fresh
    recommendation continues to leave it NULL until an explicit
    M3.10b+ slice wires an optional LLM seam.
    """
    table = _table("recommendations")
    assert "llm_call_log_id" in _column_names("recommendations")
    assert table.c.llm_call_log_id.nullable is True


def test_recommendations_has_no_action_or_execution_fields() -> None:
    # Action execution belongs to M5 (`action_attempts`).
    cols = _column_names("recommendations")
    for forbidden in (
        "action_attempt_id",
        "execution_status",
        "executed_at",
        "action_taken",
    ):
        assert forbidden not in cols


# --- PolicyDecision table ---------------------------------------------------


def test_policy_decision_tablename() -> None:
    assert PolicyDecision.__tablename__ == "policy_decisions"


def test_policy_decisions_columns_match_rfc_plus_recommendation_id() -> None:
    cols = _column_names("policy_decisions")
    assert cols == {
        "id",
        "incident_id",
        "recommendation_id",  # beyond RFC §10.4 — see M3_2_FIELD_MAPPING.md
        "route",
        "risk_level",
        "reason_code",
        "policy_version",
        "created_at",
    }


def test_policy_decisions_required_columns_are_not_null() -> None:
    table = _table("policy_decisions")
    for required in (
        "id",
        "incident_id",
        "recommendation_id",
        "route",
        "risk_level",
        "reason_code",
        "policy_version",
        "created_at",
    ):
        assert table.c[required].nullable is False


def test_policy_decisions_incident_id_fk_uses_restrict() -> None:
    fks = _foreign_keys("policy_decisions")
    incident_fks = [
        fk for fk in fks
        if {col for col in fk.column_keys} == {"incident_id"}
    ]
    assert len(incident_fks) == 1
    fk = incident_fks[0]
    assert {elem.target_fullname for elem in fk.elements} == {"incidents.id"}
    assert fk.ondelete == "RESTRICT"


def test_policy_decisions_recommendation_id_fk_uses_restrict() -> None:
    fks = _foreign_keys("policy_decisions")
    rec_fks = [
        fk for fk in fks
        if {col for col in fk.column_keys} == {"recommendation_id"}
    ]
    assert len(rec_fks) == 1
    fk = rec_fks[0]
    assert {elem.target_fullname for elem in fk.elements} == {
        "recommendations.id"
    }
    assert fk.ondelete == "RESTRICT"


def test_policy_decisions_recommendation_id_is_unique() -> None:
    uqs = _unique_constraints("policy_decisions")
    rec_uniques = [
        uq for uq in uqs
        if {col.name for col in uq.columns} == {"recommendation_id"}
    ]
    assert len(rec_uniques) == 1, (
        "policy_decisions.recommendation_id must carry exactly one "
        f"UniqueConstraint; saw {uqs}"
    )


def test_policy_decisions_incident_id_is_indexed_but_not_unique() -> None:
    indexed = _indexed_columns("policy_decisions")
    assert frozenset({"incident_id"}) in indexed
    table = _table("policy_decisions")
    assert not table.c.incident_id.unique
    for c in table.constraints:
        if isinstance(c, UniqueConstraint):
            cols = {col.name for col in c.columns}
            assert cols != {"incident_id"}, (
                "policy_decisions.incident_id must NOT be unique; rerun "
                "must be allowed."
            )


def test_policy_decisions_route_check_lists_exactly_two_values() -> None:
    checks = _check_constraints("policy_decisions")
    route_check = checks.get("ck_policy_decisions_route")
    assert route_check is not None, (
        f"missing ck_policy_decisions_route; saw {sorted(checks)}"
    )
    sql = str(route_check.sqltext)
    # Match the quoted whole values to avoid substring matches like
    # "AUTO" inside "AUTO_EXECUTE".
    assert "'AUTO_EXECUTE'" in sql
    assert "'HUMAN_REQUIRED'" in sql
    for forbidden in ("'BYPASS'", "'MANUAL'", "'DEFER'"):
        assert forbidden not in sql, (
            f"unexpected route value {forbidden!r} in route CHECK"
        )


def test_policy_decisions_risk_level_check_lists_exactly_three_values() -> None:
    checks = _check_constraints("policy_decisions")
    risk_check = checks.get("ck_policy_decisions_risk_level")
    assert risk_check is not None, (
        f"missing ck_policy_decisions_risk_level; saw {sorted(checks)}"
    )
    sql = str(risk_check.sqltext)
    for risk in ("LOW", "MEDIUM", "HIGH"):
        assert risk in sql
    for forbidden in ("CRITICAL", "URGENT", "NONE"):
        assert forbidden not in sql


def test_policy_decisions_reason_code_check_lists_exactly_five_values() -> None:
    """Pre-M4 hardening (migration 0009) added
    `ck_policy_decisions_reason_code` with the closed M3.5
    vocabulary. The model carries the matching `CheckConstraint`
    so a fresh `metadata.create_all(engine)` (test fixtures that
    bypass Alembic) still applies the constraint.
    """
    checks = _check_constraints("policy_decisions")
    check = checks.get("ck_policy_decisions_reason_code")
    assert check is not None, sorted(checks)
    sql = str(check.sqltext)
    for v in (
        "HIGH_SEVERITY",
        "SLA_RISK",
        "COST_RISK",
        "NO_FEASIBLE_ACTION",
        "WITHIN_AUTO_THRESHOLD",
    ):
        assert f"'{v}'" in sql, v
    for forbidden in ("'AUTO_OK'", "'BYPASS'", "'DEFER'", "'OK'"):
        assert forbidden not in sql


# --- Cross-cutting: M3.2 still does not own the M5 tables ------------------
#
# After M5.1a the `action_attempts` and `observed_outcomes` tables
# legitimately exist on `Base.metadata`. The M3.2 invariant is now
# strictly about column shape on `recommendations` /
# `policy_decisions` — the M3 tables must not silently grow an
# `action_*` or `observed_*` column. Cross-table existence is owned
# by `test_action_outcomes_models_m5.py`.


def test_recommendations_has_no_observed_outcome_columns() -> None:
    cols = _column_names("recommendations")
    for forbidden in (
        "observed_outcome_id",
        "outcome_status",
        "cost_actual",
        "delay_hours",
        "sla_preserved",
        "customer_impact",
    ):
        assert forbidden not in cols, (
            f"recommendations must not carry {forbidden!r}; that "
            "belongs on `observed_outcomes` (M5.1a)."
        )


def test_policy_decisions_has_no_observed_outcome_columns() -> None:
    cols = _column_names("policy_decisions")
    for forbidden in (
        "observed_outcome_id",
        "action_attempt_id",
        "outcome_status",
        "cost_actual",
        "delay_hours",
        "sla_preserved",
        "customer_impact",
    ):
        assert forbidden not in cols, (
            f"policy_decisions must not carry {forbidden!r}; that "
            "belongs on `observed_outcomes` (M5.1a)."
        )


def test_metadata_contains_llm_call_logs_after_m3_10a() -> None:
    # M3.9a registered `prompt_versions`; M3.10a registered
    # `llm_call_logs` (placeholder only — service / endpoint
    # behavior is unchanged).
    assert "llm_call_logs" in Base.metadata.tables


# --- Boundary check: model module imports ----------------------------------


_MODEL_MODULE_PATH = (
    Path(__file__).resolve().parent.parent
    / "app"
    / "models"
    / "recommendations.py"
)


def _module_top_level(name: str) -> str:
    return name.split(".", 1)[0]


def test_model_module_does_not_import_research_or_l1() -> None:
    forbidden_tops = {
        "data",
        "evaluation",
        "src",
        "scripts",
        "tools",
        "backend",  # B5 BFF; matches exactly so backend_ops is allowed.
        "action_code_mapper",
    }
    forbidden_full = {
        "data.cases",
        "src.evaluation",
        "src.action_code_mapper",
        "src.event_loop_c",
        "src.session",
    }

    tree = ast.parse(_MODEL_MODULE_PATH.read_text(encoding="utf-8"))
    offenders: list[tuple[int, str]] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                top = _module_top_level(alias.name)
                if top in forbidden_tops or alias.name in forbidden_full:
                    offenders.append((node.lineno, alias.name))
        elif isinstance(node, ast.ImportFrom):
            if node.level and node.level > 0:
                continue
            if node.module is None:
                continue
            top = _module_top_level(node.module)
            if top in forbidden_tops or node.module in forbidden_full:
                offenders.append((node.lineno, node.module))

    assert not offenders, (
        f"backend_ops/app/models/recommendations.py imports forbidden "
        f"modules: {offenders}"
    )


# --- Route surface: M3.2 must not register a new HTTP route ----------------


def test_no_new_route_registered_in_m3_2() -> None:
    """Importing the model module must not have side-effects on the
    FastAPI app's route surface. The M3.6 run-recommendation endpoint
    is a later slice; M3.2 stops at persistence.
    """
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
        "M3.2 must leave the surface intact (now M5 + M6.2 routes). "
        f"Extra: {actual_paths - expected_paths}; "
        f"Missing: {expected_paths - actual_paths}"
    )


@pytest.mark.parametrize("forbidden_method", ["PUT", "PATCH", "DELETE"])
def test_no_put_patch_delete_under_ops_in_m3_2(forbidden_method: str) -> None:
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
        f"M3.2 must not introduce {forbidden_method} under /ops; "
        f"offenders: {offenders}"
    )
