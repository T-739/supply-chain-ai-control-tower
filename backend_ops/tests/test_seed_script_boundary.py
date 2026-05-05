"""M1.7 boundary tests for the seed module + CLI.

Two layers of protection:

1. The seed module under `backend_ops/app/seed/` is also covered by
   the existing `test_runtime_boundary.py` (it scans
   `backend_ops/app/**/*.py`). This file adds an explicit, narrower
   check so a regression there is unambiguously a seed regression.
2. The CLI lives at `backend_ops/scripts/seed_demo.py` and is NOT
   under `app/`. The runtime scanner does not see it. This file
   covers it directly.

Also asserts that adding the seed code did not register any new HTTP
route on the FastAPI app (only `GET /ops/health` exists in M1).
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest
from starlette.routing import Route

from backend_ops.app.main import app

BACKEND_OPS_ROOT = Path(__file__).resolve().parent.parent

SEED_FILES = sorted(
    [
        BACKEND_OPS_ROOT / "app" / "seed" / "__init__.py",
        BACKEND_OPS_ROOT / "app" / "seed" / "demo_seed.py",
        BACKEND_OPS_ROOT / "scripts" / "__init__.py",
        BACKEND_OPS_ROOT / "scripts" / "seed_demo.py",
    ],
    key=lambda p: str(p),
)

# Top-level package / module names the seed code MUST NOT import.
# `backend_ops` is allowed; `backend` (the B5 BFF) is forbidden.
_FORBIDDEN_TOP_LEVELS = {
    "backend",
    "src",
    "scripts",  # the bare top-level scripts/ directory at the repo root
    "tools",
    "data",
    "evaluation",
    "action_code_mapper",
}

_FORBIDDEN_PATH_FRAGMENTS = ("data/cases",)


def _docstring_constant_ids(tree: ast.AST) -> set[int]:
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


def _module_top_level(name: str) -> str:
    return name.split(".", 1)[0]


@pytest.mark.parametrize("path", SEED_FILES, ids=lambda p: f"{p.parent.name}/{p.name}")
def test_seed_file_has_no_forbidden_imports(path: Path) -> None:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    offenders: list[tuple[int, str]] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                top = _module_top_level(alias.name)
                if top in _FORBIDDEN_TOP_LEVELS:
                    offenders.append((node.lineno, alias.name))
        elif isinstance(node, ast.ImportFrom):
            if node.level and node.level > 0:
                continue
            if node.module is None:
                continue
            top = _module_top_level(node.module)
            if top in _FORBIDDEN_TOP_LEVELS:
                offenders.append((node.lineno, node.module))

    assert not offenders, (
        f"{path.relative_to(BACKEND_OPS_ROOT.parent)} imports forbidden "
        f"modules: {offenders}. Seed code must not depend on B5, src/, "
        "scripts/, tools/, data/, or the L1 evaluation core."
    )


@pytest.mark.parametrize("path", SEED_FILES, ids=lambda p: f"{p.parent.name}/{p.name}")
def test_seed_file_has_no_data_cases_path_reference(path: Path) -> None:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    docstring_ids = _docstring_constant_ids(tree)

    offenders: list[tuple[int, str]] = []
    for node in ast.walk(tree):
        if not (isinstance(node, ast.Constant) and isinstance(node.value, str)):
            continue
        if id(node) in docstring_ids:
            continue
        for fragment in _FORBIDDEN_PATH_FRAGMENTS:
            if fragment in node.value:
                offenders.append((node.lineno, node.value))

    assert not offenders, (
        f"{path.relative_to(BACKEND_OPS_ROOT.parent)} references the L1 "
        f"oracle path: {offenders}. data/cases/ is read-only research "
        "data and the seed must not touch it."
    )


def test_seed_files_exist() -> None:
    # Sanity: protect against the parametrize iterables silently
    # collapsing if the directories are renamed.
    for path in SEED_FILES:
        assert path.is_file(), f"missing expected seed file: {path}"


# ---------------------------------------------------------------------------
# Adding the seed code did not bring new HTTP routes
# ---------------------------------------------------------------------------


def test_only_expected_business_routes_after_seed_module_imports() -> None:
    """Importing the seed module (transitively pulled in by
    `backend_ops.app.models`) must not register any extra route
    beyond the M2.4 product surface.
    """
    paths = {route.path for route in app.routes if isinstance(route, Route)}
    assert "/ops/health" in paths
    business_paths = paths - {
        # Framework auto-routes that ship with FastAPI:
        "/openapi.json",
        "/docs",
        "/docs/oauth2-redirect",
        "/redoc",
    }
    assert business_paths == {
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
        # M7.3b — operator-triggered single-incident evidence
        # export endpoint. Composes the M7.2a snapshot collector,
        # M7.2b route-free bundle writer, and M7.3a `evidence_exports`
        # persistence row.
        "/ops/incidents/{incident_id}/export-bundle",
    }, (
        f"unexpected business routes registered: {business_paths}"
    )


def test_only_expected_write_methods_on_app() -> None:
    """M5.5.2 POST surface:
       - POST /ops/incidents
       - POST /ops/incidents/{incident_id}/events
       - POST /ops/incidents/{incident_id}/status-transition
       - POST /ops/incidents/{incident_id}/human-decision
       - POST /ops/incidents/{incident_id}/run-recommendation
       - POST /ops/incidents/{incident_id}/execute-action
       - POST /ops/incidents/{incident_id}/record-outcome

    PUT / PATCH / DELETE remain forbidden across `backend_ops` until
    a future slice both needs one and updates this test in the same
    PR.
    """
    forbidden = {"PUT", "PATCH", "DELETE"}
    observed_writes: set[tuple[str, str]] = set()
    illegal: list[tuple[str, str]] = []
    for route in app.routes:
        if isinstance(route, Route):
            for m in route.methods or set():
                if m == "POST":
                    observed_writes.add((route.path, m))
                if m in forbidden:
                    illegal.append((route.path, m))
    assert observed_writes == {
        ("/ops/incidents", "POST"),
        ("/ops/incidents/{incident_id}/events", "POST"),
        ("/ops/incidents/{incident_id}/status-transition", "POST"),
        ("/ops/incidents/{incident_id}/human-decision", "POST"),
        ("/ops/incidents/{incident_id}/run-recommendation", "POST"),
        # M5.4.2 — operator-triggered execute-action endpoint.
        ("/ops/incidents/{incident_id}/execute-action", "POST"),
        # M5.5.2 — operator-triggered record-outcome endpoint.
        ("/ops/incidents/{incident_id}/record-outcome", "POST"),
        # M6.2 — top-level supply-network CRUD foundation.
        ("/ops/networks", "POST"),
        # M6.7 — operator-triggered stockout-incident generation
        # route. Wraps the M6.6 route-free service.
        ("/ops/networks/{network_id}/stockout-incidents", "POST"),
        ("/ops/incidents/{incident_id}/export-bundle", "POST"),
    }, (
        f"unexpected POST surface: {sorted(observed_writes)}"
    )
    assert not illegal, (
        f"backend_ops must not register PUT/PATCH/DELETE; saw: {illegal}"
    )
