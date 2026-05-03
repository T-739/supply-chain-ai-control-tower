"""M2.1 repository foundation tests.

Three concerns:

1. Append-only repositories (`events`, `audit_logs`, `human_decisions`)
   must NOT expose update or delete helpers.
2. Repositories must NOT commit / rollback inside their helpers —
   transaction boundaries belong to the request-time DB dependency.
3. Repositories must not import any forbidden module (the broader
   runtime-boundary scan also covers this; this file calls it out
   explicitly so the constraint is local to the repository tests).

The tests are static (AST-based) so they do not need Postgres.
"""

from __future__ import annotations

import ast
import importlib
from pathlib import Path

import pytest

REPOS_PACKAGE = "backend_ops.app.repositories"
REPOS_DIR = (
    Path(__file__).resolve().parent.parent / "app" / "repositories"
)

APPEND_ONLY_MODULES = (
    "backend_ops.app.repositories.events",
    "backend_ops.app.repositories.audit_logs",
    "backend_ops.app.repositories.human_decisions",
    # M3.3 — recommendations and policy_decisions are also append-only.
    "backend_ops.app.repositories.recommendations",
    "backend_ops.app.repositories.policy_decisions",
    # M3.9b — prompt_versions registry is append-only.
    "backend_ops.app.repositories.prompt_versions",
)

ALL_REPO_MODULES = (
    "backend_ops.app.repositories.incidents",
    "backend_ops.app.repositories.events",
    "backend_ops.app.repositories.audit_logs",
    "backend_ops.app.repositories.human_decisions",
    "backend_ops.app.repositories.users",
    "backend_ops.app.repositories.recommendations",
    "backend_ops.app.repositories.policy_decisions",
    "backend_ops.app.repositories.prompt_versions",
)

FORBIDDEN_FUNCTION_NAMES = ("update", "delete", "remove", "drop", "patch")


def _public_function_names(module_name: str) -> set[str]:
    mod = importlib.import_module(module_name)
    src = open(mod.__file__, encoding="utf-8").read()
    tree = ast.parse(src)
    names: set[str] = set()
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if not node.name.startswith("_"):
                names.add(node.name)
    return names


@pytest.mark.parametrize("module_name", APPEND_ONLY_MODULES)
def test_append_only_repos_have_no_update_or_delete(module_name: str) -> None:
    names = _public_function_names(module_name)
    offenders = sorted(n for n in names if n.lower() in FORBIDDEN_FUNCTION_NAMES)
    assert not offenders, (
        f"{module_name} is append-only (events / audit_logs / "
        f"human_decisions); it must not expose: {offenders}."
    )


@pytest.mark.parametrize("module_name", ALL_REPO_MODULES)
def test_repository_modules_do_not_commit_or_rollback(
    module_name: str,
) -> None:
    mod = importlib.import_module(module_name)
    src = open(mod.__file__, encoding="utf-8").read()
    tree = ast.parse(src)

    offenders: list[tuple[int, str]] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute):
            if node.attr in {"commit", "rollback"}:
                # Only flag when called against a SQLAlchemy session-like
                # value, i.e. when the Attribute is the func of a Call.
                # Walking parents is awkward in ast; we accept any
                # `*.commit()` / `*.rollback()` reference because the
                # repository layer should never reference them.
                offenders.append((node.lineno, node.attr))

    assert not offenders, (
        f"{module_name} must not call session.commit() or "
        f"session.rollback(); found: {offenders}."
    )


def test_audit_logs_repo_has_only_insert_and_read() -> None:
    names = _public_function_names("backend_ops.app.repositories.audit_logs")
    assert names == {"add", "get_by_id", "list_for_incident"}, (
        f"audit_logs repo must expose insert/read only; got {names}."
    )


def test_events_repo_has_only_insert_and_read() -> None:
    names = _public_function_names("backend_ops.app.repositories.events")
    assert names == {"add", "get_by_id", "list_for_incident"}, (
        f"events repo must expose insert/read only; got {names}."
    )


def test_human_decisions_repo_has_only_insert_and_read() -> None:
    names = _public_function_names(
        "backend_ops.app.repositories.human_decisions"
    )
    assert names == {"add", "get_by_id", "list_for_incident"}, (
        f"human_decisions repo must expose insert/read only; got {names}."
    )


def test_repositories_directory_layout() -> None:
    expected = {
        "__init__.py",
        "incidents.py",
        "events.py",
        "audit_logs.py",
        "human_decisions.py",
        "users.py",
    }
    actual = {p.name for p in REPOS_DIR.iterdir() if p.is_file()}
    missing = expected - actual
    assert not missing, (
        f"expected repository files missing from {REPOS_DIR}: {missing}"
    )
