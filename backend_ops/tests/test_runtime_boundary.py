"""Runtime boundary checks for backend_ops application code.

`backend_ops` runtime code (everything under `backend_ops/app/` plus
`backend_ops/__init__.py`) MUST NOT import the B5 BFF, the research
core, or the L1 oracle artifacts. It must also not reference
`data/cases/` as a filesystem path, even in a string literal.

The Alembic env (`backend_ops/alembic/env.py`) is intentionally
excluded — it is invoked only by the alembic CLI, not by an HTTP
request handler. Tests are excluded for the obvious reason.

Uses AST so that protective comments / docstrings that mention the
forbidden module names (e.g. inside `PRODUCTIZATION_BOUNDARY.md`-style
prose at the top of a file) do not trigger false positives.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

BACKEND_OPS_ROOT = Path(__file__).resolve().parent.parent

# Directories scanned. Anything under these counts as runtime code.
_RUNTIME_GLOBS = (
    BACKEND_OPS_ROOT / "__init__.py",
    *(BACKEND_OPS_ROOT / "app").rglob("*.py"),
)

# Forbidden top-level package / module names. `backend_ops` is allowed;
# we match `backend` exactly so `backend_ops` is not flagged.
_FORBIDDEN_TOP_LEVELS = {
    "backend",
    "src",
    "scripts",
    "tools",
    "data",
    "evaluation",
    "action_code_mapper",
}

_FORBIDDEN_PATH_FRAGMENTS = ("data/cases",)


def _runtime_files() -> list[Path]:
    files: list[Path] = []
    for entry in _RUNTIME_GLOBS:
        if isinstance(entry, Path) and entry.is_file():
            files.append(entry)
        else:
            files.extend(entry)  # rglob iterator
    # Filter out __pycache__ artefacts just in case.
    return [
        p for p in sorted({f.resolve() for f in files})
        if "__pycache__" not in p.parts
    ]


def _module_top_level(name: str) -> str:
    return name.split(".", 1)[0]


@pytest.mark.parametrize("path", _runtime_files(), ids=lambda p: p.name)
def test_no_forbidden_imports(path: Path) -> None:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    offenders: list[tuple[int, str]] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                top = _module_top_level(alias.name)
                if top in _FORBIDDEN_TOP_LEVELS:
                    offenders.append((node.lineno, alias.name))
        elif isinstance(node, ast.ImportFrom):
            # Relative imports (level > 0) stay inside backend_ops.
            if node.level and node.level > 0:
                continue
            if node.module is None:
                continue
            top = _module_top_level(node.module)
            if top in _FORBIDDEN_TOP_LEVELS:
                offenders.append((node.lineno, node.module))

    assert not offenders, (
        f"{path.relative_to(BACKEND_OPS_ROOT.parent)} imports forbidden "
        f"modules: {offenders}. backend_ops runtime must not depend on "
        "B5 / src / scripts / tools / data / L1 evaluation core."
    )


def _docstring_constant_ids(tree: ast.AST) -> set[int]:
    """Identify every string Constant that is a docstring on a Module,
    ClassDef, FunctionDef, or AsyncFunctionDef. These are protective
    prose (e.g. naming the L1 boundary so the rule is visible at the
    top of a file); they are not runtime references."""
    ids: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(
            node,
            (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef),
        ):
            body = getattr(node, "body", None) or []
            if (
                body
                and isinstance(body[0], ast.Expr)
                and isinstance(body[0].value, ast.Constant)
                and isinstance(body[0].value.value, str)
            ):
                ids.add(id(body[0].value))
    return ids


@pytest.mark.parametrize("path", _runtime_files(), ids=lambda p: p.name)
def test_no_data_cases_path_reference(path: Path) -> None:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    docstring_ids = _docstring_constant_ids(tree)

    offenders: list[tuple[int, str]] = []
    for node in ast.walk(tree):
        if not (isinstance(node, ast.Constant) and isinstance(node.value, str)):
            continue
        if id(node) in docstring_ids:
            continue  # protective prose, not a runtime path
        for fragment in _FORBIDDEN_PATH_FRAGMENTS:
            if fragment in node.value:
                offenders.append((node.lineno, node.value))

    assert not offenders, (
        f"{path.relative_to(BACKEND_OPS_ROOT.parent)} references the L1 "
        f"oracle path: {offenders}. data/cases/ is read-only research "
        "data and Path P runtime must not touch it."
    )


def test_runtime_file_set_is_non_empty() -> None:
    # Sanity: if the glob fails silently, the parametrized tests above
    # would pass vacuously.
    files = _runtime_files()
    assert any(p.name == "main.py" for p in files), (
        f"runtime scan missed app/main.py; scanned: {[p.name for p in files]}"
    )
