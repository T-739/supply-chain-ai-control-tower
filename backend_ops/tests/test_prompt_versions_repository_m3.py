"""M3.9b prompt-versions repository tests.

The repository is insert/read-only and follows the M3.3 repo style.
Tests use a small fake session that supports `add` / `get` plus the
`select(...)` surface the two read helpers build — no live DB.
"""

from __future__ import annotations

import ast
import inspect
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pytest

from backend_ops.app.core.prompt_version_constants import (
    PROMPT_REGRESSION_FAILING,
    PROMPT_REGRESSION_PASSING,
    PROMPT_REGRESSION_UNKNOWN,
)
from backend_ops.app.models.prompt_versions import PromptVersion
from backend_ops.app.repositories import prompt_versions as pv_repo

REPOS_DIR = (
    Path(__file__).resolve().parent.parent / "app" / "repositories"
)
PV_REPO_PATH = REPOS_DIR / "prompt_versions.py"


# --- Fake session ---------------------------------------------------------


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


class _FakeSession:
    def __init__(self) -> None:
        self.added: list[Any] = []
        self._rows_by_pk: dict[tuple[type, str], Any] = {}

    def add(self, obj: Any) -> None:
        self.added.append(obj)
        if hasattr(obj, "id") and obj.id:
            self._rows_by_pk[(type(obj), obj.id)] = obj

    def seed(self, *rows: Any) -> None:
        for row in rows:
            self._rows_by_pk[(type(row), row.id)] = row

    def get(self, model: type, ident: str) -> Any | None:
        return self._rows_by_pk.get((model, ident))

    def execute(self, stmt: Any) -> _FakeResult:
        from sqlalchemy.sql import Select

        assert isinstance(stmt, Select), (
            f"only Select supported; got {type(stmt).__name__}"
        )
        entities = list(stmt.get_final_froms())
        assert len(entities) == 1
        table = entities[0]
        assert table.name == "prompt_versions"
        rows = [
            row for (cls, _pk), row in self._rows_by_pk.items()
            if cls is PromptVersion and self._matches_where(row, stmt)
        ]
        rows = self._apply_order_by(rows, stmt)
        if stmt._limit_clause is not None:
            rows = rows[: int(stmt._limit_clause.value)]
        return _FakeResult(rows)

    @staticmethod
    def _matches_where(row: Any, stmt: Any) -> bool:
        from sqlalchemy.sql.elements import (
            BinaryExpression,
            BooleanClauseList,
        )
        from sqlalchemy.sql.operators import and_, eq

        where = stmt.whereclause
        if where is None:
            return True

        def _check(predicate: Any) -> bool:
            if isinstance(predicate, BinaryExpression):
                assert predicate.operator is eq
                column = predicate.left
                value = predicate.right.value
                return getattr(row, column.key) == value
            if (
                isinstance(predicate, BooleanClauseList)
                and predicate.operator is and_
            ):
                return all(_check(c) for c in predicate.clauses)
            raise AssertionError(f"unsupported predicate: {predicate!r}")

        return _check(where)

    @staticmethod
    def _apply_order_by(rows: list[Any], stmt: Any) -> list[Any]:
        if not stmt._order_by_clauses:
            return rows
        ordered = list(rows)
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


def _utc(year: int, month: int, day: int, *, hour: int = 0) -> datetime:
    return datetime(year, month, day, hour, tzinfo=timezone.utc)


def _make_pv(
    *,
    pv_id: str,
    target_agent: str = "stockout_recommender",
    regression_status: str = PROMPT_REGRESSION_PASSING,
    created_at: datetime | None = None,
) -> PromptVersion:
    return PromptVersion(
        id=pv_id,
        prompt_id="stockout_recommender",
        prompt_version="1.0",
        target_agent=target_agent,
        change_note="seed",
        regression_status=regression_status,
        created_at=created_at or _utc(2026, 5, 1),
    )


# --- Behavior --------------------------------------------------------------


def test_pv_repo_add_persists_and_returns_object() -> None:
    session = _FakeSession()
    pv = _make_pv(pv_id="pv_a")
    returned = pv_repo.add(session, pv)
    assert returned is pv
    assert session.added == [pv]


def test_pv_repo_get_by_id_returns_match_or_none() -> None:
    session = _FakeSession()
    pv = _make_pv(pv_id="pv_a")
    session.seed(pv)
    assert pv_repo.get_by_id(session, "pv_a") is pv
    assert pv_repo.get_by_id(session, "pv_missing") is None


def test_pv_repo_get_latest_passing_ignores_failing_and_unknown() -> None:
    session = _FakeSession()
    failing = _make_pv(
        pv_id="pv_failing",
        regression_status=PROMPT_REGRESSION_FAILING,
        created_at=_utc(2026, 5, 5),
    )
    unknown = _make_pv(
        pv_id="pv_unknown",
        regression_status=PROMPT_REGRESSION_UNKNOWN,
        created_at=_utc(2026, 5, 4),
    )
    passing = _make_pv(
        pv_id="pv_passing",
        regression_status=PROMPT_REGRESSION_PASSING,
        created_at=_utc(2026, 5, 1),
    )
    session.seed(failing, unknown, passing)
    assert (
        pv_repo.get_latest_passing_for_target_agent(
            session, "stockout_recommender"
        )
        is passing
    )


def test_pv_repo_get_latest_passing_returns_newest_passing() -> None:
    session = _FakeSession()
    older = _make_pv(pv_id="pv_old", created_at=_utc(2026, 5, 1))
    newer = _make_pv(pv_id="pv_new", created_at=_utc(2026, 5, 5))
    session.seed(older, newer)
    latest = pv_repo.get_latest_passing_for_target_agent(
        session, "stockout_recommender"
    )
    assert latest is newer


def test_pv_repo_get_latest_passing_id_asc_tiebreaker() -> None:
    session = _FakeSession()
    same = _utc(2026, 5, 1, hour=12)
    pv_b = _make_pv(pv_id="pv_b", created_at=same)
    pv_a = _make_pv(pv_id="pv_a", created_at=same)
    session.seed(pv_b, pv_a)
    latest = pv_repo.get_latest_passing_for_target_agent(
        session, "stockout_recommender"
    )
    # Same created_at → id ASC tiebreak picks pv_a.
    assert latest is pv_a


def test_pv_repo_get_latest_passing_returns_none_when_no_passing() -> None:
    session = _FakeSession()
    session.seed(
        _make_pv(
            pv_id="pv_only_failing",
            regression_status=PROMPT_REGRESSION_FAILING,
        )
    )
    assert (
        pv_repo.get_latest_passing_for_target_agent(
            session, "stockout_recommender"
        )
        is None
    )


def test_pv_repo_get_latest_passing_filters_by_target_agent() -> None:
    session = _FakeSession()
    other = _make_pv(
        pv_id="pv_other_agent",
        target_agent="other_agent",
        created_at=_utc(2026, 5, 5),
    )
    stockout = _make_pv(
        pv_id="pv_stockout",
        target_agent="stockout_recommender",
        created_at=_utc(2026, 5, 1),
    )
    session.seed(other, stockout)
    latest = pv_repo.get_latest_passing_for_target_agent(
        session, "stockout_recommender"
    )
    assert latest is stockout


def test_pv_repo_list_for_target_agent_filters_and_orders() -> None:
    session = _FakeSession()
    pv_a = _make_pv(pv_id="pv_a", created_at=_utc(2026, 5, 1))
    pv_b = _make_pv(pv_id="pv_b", created_at=_utc(2026, 5, 5))
    pv_other = _make_pv(
        pv_id="pv_other_agent",
        target_agent="other_agent",
        created_at=_utc(2026, 5, 3),
    )
    session.seed(pv_a, pv_b, pv_other)
    rows = list(
        pv_repo.list_for_target_agent(session, "stockout_recommender")
    )
    assert [r.id for r in rows] == ["pv_b", "pv_a"]


# --- Discipline -----------------------------------------------------------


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


def test_pv_repo_public_surface_exact() -> None:
    names = _public_function_names(PV_REPO_PATH)
    assert names == {
        "add",
        "get_by_id",
        "get_latest_passing_for_target_agent",
        "list_for_target_agent",
    }


def test_pv_repo_has_no_mutator_named_functions() -> None:
    names = _public_function_names(PV_REPO_PATH)
    leaked = sorted(
        n for n in names
        if any(
            n.lower().startswith(v) or n.lower() == v
            for v in _FORBIDDEN_VERBS
        )
    )
    assert not leaked


def test_pv_repo_has_no_commit_rollback_or_delete_call() -> None:
    src = PV_REPO_PATH.read_text(encoding="utf-8")
    tree = ast.parse(src)
    offenders: list[tuple[int, str]] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute):
            if node.attr in {"commit", "rollback", "delete"}:
                offenders.append((node.lineno, node.attr))
    assert not offenders, offenders
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module == "sqlalchemy":
            for alias in node.names:
                assert alias.name not in {"update", "delete"}


_FORBIDDEN_TOPS = {
    "data",
    "evaluation",
    "src",
    "scripts",
    "tools",
    "backend",
    "action_code_mapper",
}
_FORBIDDEN_PREFIXES = (
    "backend_ops.app.services",
    "backend_ops.app.api",
    # The audit-writing seam is service-layer; repos must not import.
    "backend_ops.app.repositories.audit_logs",
)


def test_pv_repo_does_not_import_services_or_api_or_audit() -> None:
    tree = ast.parse(PV_REPO_PATH.read_text(encoding="utf-8"))
    offenders: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            if node.module is None:
                continue
            top = node.module.split(".", 1)[0]
            if top in _FORBIDDEN_TOPS or any(
                node.module == p or node.module.startswith(p + ".")
                for p in _FORBIDDEN_PREFIXES
            ):
                offenders.append(node.module)
        elif isinstance(node, ast.Import):
            for alias in node.names:
                top = alias.name.split(".", 1)[0]
                if top in _FORBIDDEN_TOPS or any(
                    alias.name == p or alias.name.startswith(p + ".")
                    for p in _FORBIDDEN_PREFIXES
                ):
                    offenders.append(alias.name)
    assert not offenders, offenders


def test_pv_repo_does_not_import_llm_provider_or_path_bc_or_l1() -> None:
    src = PV_REPO_PATH.read_text(encoding="utf-8")
    for forbidden in (
        "anthropic",
        "openai",
        "src.event_loop_c",
        "src.session",
        "data.cases",
        "src.evaluation",
    ):
        assert forbidden not in src


@pytest.mark.parametrize(
    "func",
    [
        pv_repo.add,
        pv_repo.get_by_id,
        pv_repo.get_latest_passing_for_target_agent,
        pv_repo.list_for_target_agent,
    ],
    ids=lambda f: f.__name__,
)
def test_pv_repo_function_takes_session_first(func: Any) -> None:
    sig = inspect.signature(func)
    params = list(sig.parameters.values())
    assert params and params[0].name == "session"
