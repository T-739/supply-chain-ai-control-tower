"""M3.3 repository tests for `recommendations` and
`policy_decisions`.

The two new repositories are insert/read-only and follow the M2.1
repository style. Tests below mirror the M2 style (fake-session
behavior + AST checks for discipline) so a live DB is not required.
"""

from __future__ import annotations

import ast
import inspect
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pytest

from backend_ops.app.models.recommendations import (
    PolicyDecision,
    Recommendation,
)
from backend_ops.app.repositories import policy_decisions as pd_repo
from backend_ops.app.repositories import recommendations as rec_repo

REPOS_DIR = (
    Path(__file__).resolve().parent.parent / "app" / "repositories"
)
REC_REPO_MODULE_PATH = REPOS_DIR / "recommendations.py"
PD_REPO_MODULE_PATH = REPOS_DIR / "policy_decisions.py"


# --- Fakes -----------------------------------------------------------------


class _FakeSession:
    """Minimal in-memory stand-in for a SQLAlchemy `Session`.

    Implements just enough of the interface used by the M3.3
    repositories: `add`, `get`, and `execute(stmt).scalars()` for the
    `select(...)` statements those repositories build. Statements are
    parsed via the SQLAlchemy expression objects themselves rather
    than re-implementing SQL.
    """

    def __init__(self) -> None:
        self.added: list[Any] = []
        # Keyed by (model_class, primary_key_string).
        self._rows_by_pk: dict[tuple[type, str], Any] = {}

    # The repositories call session.add(obj) on insert.
    def add(self, obj: Any) -> None:
        self.added.append(obj)
        # Make subsequent get/select calls see the row as if flushed.
        self._rows_by_pk[(type(obj), obj.id)] = obj

    # session.get(Model, primary_key)
    def get(self, model: type, pk: str) -> Any | None:
        return self._rows_by_pk.get((model, pk))

    # session.execute(select(Model).where(...).order_by(...).limit(?))
    def execute(self, stmt: Any) -> "_FakeResult":
        rows = self._evaluate_select(stmt)
        return _FakeResult(rows)

    # Helpers ---------------------------------------------------------------

    def seed(self, *rows: Any) -> None:
        """Populate the fake session with pre-existing rows without
        going through `add`.
        """
        for row in rows:
            self._rows_by_pk[(type(row), row.id)] = row

    def _evaluate_select(self, stmt: Any) -> list[Any]:
        # Determine the entity being selected.
        from sqlalchemy.sql import Select

        assert isinstance(stmt, Select), (
            f"_FakeSession only supports Select statements; got "
            f"{type(stmt).__name__}"
        )
        # Pull the single FROM entity.
        entities = list(stmt.get_final_froms())
        assert len(entities) == 1, (
            f"_FakeSession only supports single-entity selects; got "
            f"{entities!r}"
        )
        table = entities[0]
        model = _model_from_table(table)
        candidates = [
            row for (cls, _pk), row in self._rows_by_pk.items()
            if cls is model
        ]
        # Apply `where` predicates by re-running them in Python.
        filtered = [row for row in candidates if _matches_where(row, stmt)]
        # Apply ordering.
        ordered = _apply_order_by(filtered, stmt)
        # Apply limit.
        limit = stmt._limit_clause.value if stmt._limit_clause is not None else None
        if limit is not None:
            ordered = ordered[: int(limit)]
        return ordered


def _model_from_table(table: Any) -> type:
    """Map a SQLAlchemy `Table` back to the ORM model class."""
    name = table.name
    return {
        "recommendations": Recommendation,
        "policy_decisions": PolicyDecision,
    }[name]


def _matches_where(row: Any, stmt: Any) -> bool:
    """Re-evaluate the `Select`'s where-clause against a row in
    Python. Only equality comparisons against ORM attributes are
    supported because that's all the M3.3 repositories use."""
    from sqlalchemy.sql.elements import BinaryExpression
    from sqlalchemy.sql.operators import eq

    where = stmt.whereclause
    if where is None:
        return True
    # The repo statements use a single `Column == value` predicate.
    assert isinstance(where, BinaryExpression), (
        f"_FakeSession only supports a single equality predicate; got "
        f"{where!r}"
    )
    assert where.operator is eq, (
        f"_FakeSession only supports `==` predicates; got "
        f"{where.operator!r}"
    )
    column = where.left
    value = where.right.value
    return getattr(row, column.key) == value


def _apply_order_by(rows: list[Any], stmt: Any) -> list[Any]:
    if not stmt._order_by_clauses:
        return rows
    ordered = list(rows)
    # Sort by the rightmost order key first so multi-key sorts compose
    # correctly (Python's sort is stable).
    for clause in reversed(stmt._order_by_clauses):
        column = clause.element
        descending = clause.modifier is not None and "desc" in str(
            clause.modifier
        )
        ordered.sort(
            key=lambda r, col=column: getattr(r, col.key),
            reverse=descending,
        )
    return ordered


class _FakeResult:
    def __init__(self, rows: list[Any]) -> None:
        self._rows = rows

    def scalars(self) -> "_FakeScalars":
        return _FakeScalars(self._rows)


class _FakeScalars:
    def __init__(self, rows: list[Any]) -> None:
        self._rows = rows

    def all(self) -> list[Any]:
        return list(self._rows)

    def first(self) -> Any | None:
        return self._rows[0] if self._rows else None


# --- Row factories ---------------------------------------------------------


def _utc(year: int, month: int, day: int, *, hour: int = 0) -> datetime:
    return datetime(year, month, day, hour, tzinfo=timezone.utc)


def _make_recommendation(
    *,
    rec_id: str,
    incident_id: str,
    created_at: datetime,
) -> Recommendation:
    return Recommendation(
        id=rec_id,
        incident_id=incident_id,
        governance_truth_json={"risk_level": "MEDIUM"},
        operations_output_json={},
        cost_output_json={},
        retrieval_evidence_json={},
        model_version="rules-stockout-1",
        policy_version="policy-1",
        created_at=created_at,
    )


def _make_policy_decision(
    *,
    pol_id: str,
    incident_id: str,
    recommendation_id: str,
    created_at: datetime,
    route: str = "HUMAN_REQUIRED",
    risk_level: str = "HIGH",
    reason_code: str = "SLA_RISK",
) -> PolicyDecision:
    return PolicyDecision(
        id=pol_id,
        incident_id=incident_id,
        recommendation_id=recommendation_id,
        route=route,
        risk_level=risk_level,
        reason_code=reason_code,
        policy_version="policy-1",
        created_at=created_at,
    )


# --- Recommendation repository behavior ------------------------------------


def test_recommendation_repo_add_persists_and_returns_object() -> None:
    session = _FakeSession()
    rec = _make_recommendation(
        rec_id="rec_a", incident_id="inc_1", created_at=_utc(2026, 5, 1)
    )
    returned = rec_repo.add(session, rec)
    assert returned is rec
    assert session.added == [rec]
    # add() must not commit/rollback; the FakeSession has no such
    # methods, so the call would raise if it did.


def test_recommendation_repo_get_by_id_returns_match_or_none() -> None:
    session = _FakeSession()
    rec_a = _make_recommendation(
        rec_id="rec_a", incident_id="inc_1", created_at=_utc(2026, 5, 1)
    )
    session.seed(rec_a)
    assert rec_repo.get_by_id(session, "rec_a") is rec_a
    assert rec_repo.get_by_id(session, "rec_missing") is None


def test_recommendation_repo_list_for_incident_filters_by_incident() -> None:
    session = _FakeSession()
    rec_a = _make_recommendation(
        rec_id="rec_a", incident_id="inc_1", created_at=_utc(2026, 5, 1)
    )
    rec_b = _make_recommendation(
        rec_id="rec_b", incident_id="inc_2", created_at=_utc(2026, 5, 2)
    )
    session.seed(rec_a, rec_b)
    rows = list(rec_repo.list_for_incident(session, "inc_1"))
    assert rows == [rec_a]


def test_recommendation_repo_list_for_incident_orders_newest_first() -> None:
    session = _FakeSession()
    older = _make_recommendation(
        rec_id="rec_old", incident_id="inc_1", created_at=_utc(2026, 5, 1)
    )
    newer = _make_recommendation(
        rec_id="rec_new", incident_id="inc_1", created_at=_utc(2026, 5, 3)
    )
    middle = _make_recommendation(
        rec_id="rec_mid", incident_id="inc_1", created_at=_utc(2026, 5, 2)
    )
    session.seed(older, newer, middle)
    rows = list(rec_repo.list_for_incident(session, "inc_1"))
    # created_at DESC: newest first.
    assert [r.id for r in rows] == ["rec_new", "rec_mid", "rec_old"]


def test_recommendation_repo_list_for_incident_id_asc_tiebreaker() -> None:
    session = _FakeSession()
    same = _utc(2026, 5, 1, hour=12)
    rec_b = _make_recommendation(
        rec_id="rec_b", incident_id="inc_1", created_at=same
    )
    rec_a = _make_recommendation(
        rec_id="rec_a", incident_id="inc_1", created_at=same
    )
    session.seed(rec_b, rec_a)
    rows = list(rec_repo.list_for_incident(session, "inc_1"))
    # Same created_at — id ASC kicks in: a before b.
    assert [r.id for r in rows] == ["rec_a", "rec_b"]


def test_recommendation_repo_get_latest_for_incident_returns_newest() -> None:
    session = _FakeSession()
    older = _make_recommendation(
        rec_id="rec_old", incident_id="inc_1", created_at=_utc(2026, 5, 1)
    )
    newer = _make_recommendation(
        rec_id="rec_new", incident_id="inc_1", created_at=_utc(2026, 5, 3)
    )
    session.seed(older, newer)
    assert rec_repo.get_latest_for_incident(session, "inc_1") is newer


def test_recommendation_repo_get_latest_for_incident_returns_none_when_empty() -> None:
    session = _FakeSession()
    assert rec_repo.get_latest_for_incident(session, "inc_missing") is None


def test_recommendation_repo_get_latest_matches_first_of_list() -> None:
    """`get_latest_for_incident` must use the same deterministic
    ordering as `list_for_incident` so the two never disagree.
    """
    session = _FakeSession()
    rows = [
        _make_recommendation(
            rec_id="rec_1", incident_id="inc_1", created_at=_utc(2026, 5, 1)
        ),
        _make_recommendation(
            rec_id="rec_2", incident_id="inc_1", created_at=_utc(2026, 5, 2)
        ),
        _make_recommendation(
            rec_id="rec_3", incident_id="inc_1", created_at=_utc(2026, 5, 3)
        ),
    ]
    session.seed(*rows)
    listed = list(rec_repo.list_for_incident(session, "inc_1"))
    latest = rec_repo.get_latest_for_incident(session, "inc_1")
    assert latest is listed[0]


# --- PolicyDecision repository behavior ------------------------------------


def test_policy_decisions_repo_add_persists_and_returns_object() -> None:
    session = _FakeSession()
    pol = _make_policy_decision(
        pol_id="pol_a",
        incident_id="inc_1",
        recommendation_id="rec_a",
        created_at=_utc(2026, 5, 1),
    )
    returned = pd_repo.add(session, pol)
    assert returned is pol
    assert session.added == [pol]


def test_policy_decisions_repo_get_by_id_returns_match_or_none() -> None:
    session = _FakeSession()
    pol = _make_policy_decision(
        pol_id="pol_a",
        incident_id="inc_1",
        recommendation_id="rec_a",
        created_at=_utc(2026, 5, 1),
    )
    session.seed(pol)
    assert pd_repo.get_by_id(session, "pol_a") is pol
    assert pd_repo.get_by_id(session, "pol_missing") is None


def test_policy_decisions_repo_get_by_recommendation_id_returns_match() -> None:
    session = _FakeSession()
    pol = _make_policy_decision(
        pol_id="pol_a",
        incident_id="inc_1",
        recommendation_id="rec_a",
        created_at=_utc(2026, 5, 1),
    )
    session.seed(pol)
    assert pd_repo.get_by_recommendation_id(session, "rec_a") is pol


def test_policy_decisions_repo_get_by_recommendation_id_returns_none_when_absent() -> None:
    session = _FakeSession()
    assert pd_repo.get_by_recommendation_id(session, "rec_missing") is None


def test_policy_decisions_repo_list_for_incident_filters_by_incident() -> None:
    session = _FakeSession()
    pol_a = _make_policy_decision(
        pol_id="pol_a",
        incident_id="inc_1",
        recommendation_id="rec_a",
        created_at=_utc(2026, 5, 1),
    )
    pol_b = _make_policy_decision(
        pol_id="pol_b",
        incident_id="inc_2",
        recommendation_id="rec_b",
        created_at=_utc(2026, 5, 2),
    )
    session.seed(pol_a, pol_b)
    rows = list(pd_repo.list_for_incident(session, "inc_1"))
    assert rows == [pol_a]


def test_policy_decisions_repo_list_for_incident_orders_newest_first() -> None:
    session = _FakeSession()
    older = _make_policy_decision(
        pol_id="pol_old",
        incident_id="inc_1",
        recommendation_id="rec_old",
        created_at=_utc(2026, 5, 1),
    )
    newer = _make_policy_decision(
        pol_id="pol_new",
        incident_id="inc_1",
        recommendation_id="rec_new",
        created_at=_utc(2026, 5, 3),
    )
    session.seed(older, newer)
    rows = list(pd_repo.list_for_incident(session, "inc_1"))
    assert [r.id for r in rows] == ["pol_new", "pol_old"]


def test_policy_decisions_repo_list_for_incident_id_asc_tiebreaker() -> None:
    session = _FakeSession()
    same = _utc(2026, 5, 1, hour=12)
    pol_b = _make_policy_decision(
        pol_id="pol_b",
        incident_id="inc_1",
        recommendation_id="rec_b",
        created_at=same,
    )
    pol_a = _make_policy_decision(
        pol_id="pol_a",
        incident_id="inc_1",
        recommendation_id="rec_a",
        created_at=same,
    )
    session.seed(pol_b, pol_a)
    rows = list(pd_repo.list_for_incident(session, "inc_1"))
    assert [r.id for r in rows] == ["pol_a", "pol_b"]


# --- Repository discipline / append-only checks ----------------------------


_FORBIDDEN_VERBS = (
    "update",
    "delete",
    "remove",
    "drop",
    "patch",
    "set",
    "mutate",
)


def _public_function_names(module_path: Path) -> set[str]:
    tree = ast.parse(module_path.read_text(encoding="utf-8"))
    names: set[str] = set()
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if not node.name.startswith("_"):
                names.add(node.name)
    return names


@pytest.mark.parametrize(
    "module_path",
    [REC_REPO_MODULE_PATH, PD_REPO_MODULE_PATH],
    ids=lambda p: p.name,
)
def test_m3_repos_have_no_mutator_named_functions(module_path: Path) -> None:
    names = _public_function_names(module_path)
    leaked = sorted(
        n for n in names
        if any(
            n.lower().startswith(v) or n.lower() == v
            for v in _FORBIDDEN_VERBS
        )
    )
    assert not leaked, (
        f"{module_path.name} is append-only; mutator names not allowed; "
        f"saw: {leaked}"
    )


def test_recommendations_repo_public_surface_exact() -> None:
    names = _public_function_names(REC_REPO_MODULE_PATH)
    assert names == {
        "add",
        "get_by_id",
        "list_for_incident",
        "get_latest_for_incident",
    }, f"recommendations repo public surface drifted; got {sorted(names)}"


def test_policy_decisions_repo_public_surface_exact() -> None:
    names = _public_function_names(PD_REPO_MODULE_PATH)
    assert names == {
        "add",
        "get_by_id",
        "get_by_recommendation_id",
        "list_for_incident",
    }, f"policy_decisions repo public surface drifted; got {sorted(names)}"


@pytest.mark.parametrize(
    "module_path",
    [REC_REPO_MODULE_PATH, PD_REPO_MODULE_PATH],
    ids=lambda p: p.name,
)
def test_m3_repos_have_no_commit_rollback_or_delete_call(
    module_path: Path,
) -> None:
    """No `commit()`, `rollback()`, or `delete()` references anywhere
    in the new repo modules. Also flag SQLAlchemy `update(...)` /
    `delete(...)` imports.
    """
    src = module_path.read_text(encoding="utf-8")
    tree = ast.parse(src)

    attr_offenders: list[tuple[int, str]] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute):
            if node.attr in {"commit", "rollback", "delete"}:
                attr_offenders.append((node.lineno, node.attr))

    assert not attr_offenders, (
        f"{module_path.name} must not reference commit/rollback/delete; "
        f"found: {attr_offenders}"
    )

    # No `from sqlalchemy import update` / `delete`.
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module == "sqlalchemy":
            for alias in node.names:
                assert alias.name not in {"update", "delete"}, (
                    f"{module_path.name} must not import sqlalchemy.{alias.name}; "
                    "M3.3 repositories are insert/read-only."
                )


@pytest.mark.parametrize(
    "module_path",
    [REC_REPO_MODULE_PATH, PD_REPO_MODULE_PATH],
    ids=lambda p: p.name,
)
def test_m3_repos_do_not_import_audit_or_services_or_api(
    module_path: Path,
) -> None:
    """Repositories must not depend on the audit-writing seam, on
    services, or on API modules."""
    tree = ast.parse(module_path.read_text(encoding="utf-8"))
    forbidden_modules = {
        "backend_ops.app.services",
        "backend_ops.app.api",
        # No audit writes from the repo layer (services own audit).
        "backend_ops.app.repositories.audit_logs",
        "backend_ops.app.models.operations",  # not needed; M3 models live elsewhere
    }
    # Allow the operations model module if needed in the future, but the
    # M3.3 repos for `recommendations` / `policy_decisions` should
    # specifically not need it. Filter out the audit and service ones
    # strictly.
    forbidden_strict = {
        "backend_ops.app.services",
        "backend_ops.app.api",
        "backend_ops.app.repositories.audit_logs",
    }
    offenders: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            if node.module is None:
                continue
            for forbidden in forbidden_strict:
                if node.module == forbidden or node.module.startswith(
                    forbidden + "."
                ):
                    offenders.append(node.module)
        elif isinstance(node, ast.Import):
            for alias in node.names:
                for forbidden in forbidden_strict:
                    if alias.name == forbidden or alias.name.startswith(
                        forbidden + "."
                    ):
                        offenders.append(alias.name)
    assert not offenders, (
        f"{module_path.name} must not import services / api / audit_logs "
        f"repo; found: {offenders}"
    )


# --- Boundary checks: forbidden top-level imports --------------------------


_FORBIDDEN_TOP_LEVELS = {
    "data",
    "evaluation",
    "src",
    "scripts",
    "tools",
    "backend",  # B5 BFF; matches exactly so backend_ops is allowed.
    "action_code_mapper",
}
_FORBIDDEN_FULL = {
    "data.cases",
    "src.evaluation",
    "src.action_code_mapper",
    "src.event_loop_c",
    "src.session",
    "tools.bundler",
}


def _module_top_level(name: str) -> str:
    return name.split(".", 1)[0]


@pytest.mark.parametrize(
    "module_path",
    [REC_REPO_MODULE_PATH, PD_REPO_MODULE_PATH],
    ids=lambda p: p.name,
)
def test_m3_repos_do_not_import_research_or_l1(module_path: Path) -> None:
    tree = ast.parse(module_path.read_text(encoding="utf-8"))
    offenders: list[tuple[int, str]] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                top = _module_top_level(alias.name)
                if top in _FORBIDDEN_TOP_LEVELS or alias.name in _FORBIDDEN_FULL:
                    offenders.append((node.lineno, alias.name))
        elif isinstance(node, ast.ImportFrom):
            if node.level and node.level > 0:
                continue
            if node.module is None:
                continue
            top = _module_top_level(node.module)
            if top in _FORBIDDEN_TOP_LEVELS or node.module in _FORBIDDEN_FULL:
                offenders.append((node.lineno, node.module))
    assert not offenders, (
        f"{module_path.name} imports forbidden modules: {offenders}"
    )


# --- Route surface: M3.3 must not register a new HTTP route ----------------


def test_no_new_route_registered_in_m3_3() -> None:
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
        "M3.3 must leave the M2 /ops route surface intact. "
        f"Extra: {actual_paths - expected_paths}; "
        f"Missing: {expected_paths - actual_paths}"
    )


@pytest.mark.parametrize("forbidden_method", ["PUT", "PATCH", "DELETE"])
def test_no_put_patch_delete_under_ops_in_m3_3(forbidden_method: str) -> None:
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
        f"M3.3 must not introduce {forbidden_method} under /ops; "
        f"offenders: {offenders}"
    )


# --- Sanity: signatures take a Session as first positional arg -------------


@pytest.mark.parametrize(
    "func",
    [
        rec_repo.add,
        rec_repo.get_by_id,
        rec_repo.list_for_incident,
        rec_repo.get_latest_for_incident,
        pd_repo.add,
        pd_repo.get_by_id,
        pd_repo.get_by_recommendation_id,
        pd_repo.list_for_incident,
    ],
    ids=lambda f: f"{f.__module__.split('.')[-1]}.{f.__name__}",
)
def test_m3_repo_function_takes_session_first(func: Any) -> None:
    sig = inspect.signature(func)
    params = list(sig.parameters.values())
    assert params, f"{func.__name__} has no parameters"
    assert params[0].name == "session", (
        f"{func.__name__} first parameter must be `session`; "
        f"got {params[0].name!r}"
    )
