"""M2 product invariant suite.

This module is the single, readable home for the cross-cutting M2
invariants introduced across slices M2.1a → M2.8. It deliberately
overlaps with — but does not replace — the per-endpoint test files.
The per-endpoint tests assert behavior; this file asserts the
*shape* of the system as a whole, so a future slice that drifts
from the M2 contract fails here loudly with one diagnostic instead
of in twelve different files.

Invariants covered (numbered to match the M2.9 prompt):

    1. Route surface
    2. B5 read-only (verified externally; see comment below)
    3. L1 isolation
    4. Repository surface
    5. Mutation invariant (only `incidents.set_status` mutates rows)
    6. Transaction boundary (only `db/dependencies.get_db_session`)
    7. Audit event vocabulary
    8. Write-path audit invariant
    9. Human decision invariant
   10. Demo identity invariant
   11. Audit timeline read invariant
   12. No future-milestone leak

Tests use AST and ORM-route inspection only — no live Postgres, no
SQLAlchemy session, and no monkeypatching of the running app. They
read the code on disk.

Per `PRODUCTIZATION_BOUNDARY.md` §4 / §2.8:
- The append-only `events`, `audit_logs`, `human_decisions` tables
  must remain immutable at every layer above the DB. M2.10 will
  add the DB-level trigger; until then, the Python-side guarantees
  asserted here are the contract.
- The B5 GET-only constraint is enforced by
  `backend/tests/test_route_scan_get_only.py` (run separately by
  the slice command list).
"""

from __future__ import annotations

import ast
import importlib
import re
from collections.abc import Iterable
from pathlib import Path

import pytest
from starlette.routing import Route

from backend_ops.app.main import app

BACKEND_OPS_ROOT = Path(__file__).resolve().parent.parent
APP_ROOT = BACKEND_OPS_ROOT / "app"
API_DIR = APP_ROOT / "api"
SERVICES_DIR = APP_ROOT / "services"
REPOSITORIES_DIR = APP_ROOT / "repositories"


# --------------------------------------------------------------------------- #
# Shared utilities                                                            #
# --------------------------------------------------------------------------- #


def _python_files(*roots: Path) -> list[Path]:
    files: list[Path] = []
    for root in roots:
        for path in root.rglob("*.py"):
            if "__pycache__" in path.parts:
                continue
            files.append(path)
    return sorted({p.resolve() for p in files})


def _module_docstring_const_ids(tree: ast.AST) -> set[int]:
    """`id()`s of leading docstring `ast.Constant` nodes.

    Used to skip protective prose when a test scans for forbidden
    string fragments — a docstring that says "do not import
    `data/cases`" must not be flagged.
    """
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


def _public_function_names(module_name: str) -> set[str]:
    mod = importlib.import_module(module_name)
    src = open(mod.__file__, encoding="utf-8").read()
    tree = ast.parse(src)
    return {
        node.name
        for node in tree.body
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        and not node.name.startswith("_")
    }


def _find_function(tree: ast.AST, name: str) -> ast.FunctionDef | None:
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name == name:
            return node
    return None


# --------------------------------------------------------------------------- #
# 1. Route surface invariant                                                  #
# --------------------------------------------------------------------------- #

EXPECTED_ROUTE_SURFACE: set[tuple[str, str]] = {
    ("/ops/health", "GET"),
    ("/ops/incidents", "POST"),
    ("/ops/incidents", "GET"),
    ("/ops/incidents/{incident_id}", "GET"),
    ("/ops/incidents/{incident_id}/events", "POST"),
    ("/ops/incidents/{incident_id}/status-transition", "POST"),
    ("/ops/incidents/{incident_id}/human-decision", "POST"),
    ("/ops/incidents/{incident_id}/audit", "GET"),
    # M3.6b — operator-triggered run-recommendation endpoint.
    ("/ops/incidents/{incident_id}/run-recommendation", "POST"),
    # M5.4.2 — operator-triggered execute-action endpoint. Wraps the
    # M5.4.1 service; writes one `action_attempts` row + one
    # `audit_logs` row per call.
    ("/ops/incidents/{incident_id}/execute-action", "POST"),
    # M5.5.2 — operator-triggered record-outcome endpoint. Wraps the
    # M5.5.1 service; writes one `observed_outcomes` row + one
    # `audit_logs` row per call.
    ("/ops/incidents/{incident_id}/record-outcome", "POST"),
    # M7.3b — operator-triggered single-incident evidence export
    # endpoint. Composes the M7.2a snapshot collector + the M7.2b
    # route-free bundle writer + the M7.3a `evidence_exports`
    # persistence row + one `audit_logs` row
    # (`event_name="evidence.exported"`) per call.
    ("/ops/incidents/{incident_id}/export-bundle", "POST"),
    # M6.2 — top-level supply-network CRUD foundation. Creates one
    # `supply_networks` row plus one entity-scoped audit row
    # (`event_name="network.created"`, `entity_type="SUPPLY_NETWORK"`,
    # `entity_id=<network_id>`, `incident_id=NULL`).
    ("/ops/networks", "POST"),
    ("/ops/networks", "GET"),
    ("/ops/networks/{network_id}", "GET"),
    # M6.4 — top-level supply-network read-only child
    # resource list routes (warehouses / inventory /
    # suppliers / carriers / customer-zones).
    ("/ops/networks/{network_id}/warehouses", "GET"),
    ("/ops/networks/{network_id}/inventory", "GET"),
    ("/ops/networks/{network_id}/suppliers", "GET"),
    ("/ops/networks/{network_id}/carriers", "GET"),
    ("/ops/networks/{network_id}/customer-zones", "GET"),
    # M6.7 — operator-triggered stockout-incident
    # generation route. Wraps the M6.6 route-free service.
    ("/ops/networks/{network_id}/stockout-incidents", "POST"),
        # M6.9 — read-only stockout candidate list route.
        ("/ops/networks/{network_id}/stockout-candidates", "GET"),
}

_FRAMEWORK_PATHS = {
    "/docs",
    "/redoc",
    "/openapi.json",
    "/docs/oauth2-redirect",
}

_BUSINESS_METHODS = {"GET", "POST", "PUT", "PATCH", "DELETE"}


def _observed_business_routes() -> set[tuple[str, str]]:
    observed: set[tuple[str, str]] = set()
    for route in app.routes:
        if not isinstance(route, Route):
            continue
        if route.path in _FRAMEWORK_PATHS:
            continue
        for method in route.methods or set():
            if method in _BUSINESS_METHODS:
                observed.add((route.path, method))
    return observed


def test_invariant_1_route_surface_matches_m2_contract() -> None:
    observed = _observed_business_routes()
    assert observed == EXPECTED_ROUTE_SURFACE, (
        "M2 product route surface drifted. Expected:\n  "
        + "\n  ".join(f"{m} {p}" for p, m in sorted(EXPECTED_ROUTE_SURFACE))
        + "\nObserved:\n  "
        + "\n  ".join(f"{m} {p}" for p, m in sorted(observed))
    )


def test_invariant_1_no_put_patch_delete_under_ops() -> None:
    forbidden = {"PUT", "PATCH", "DELETE"}
    illegal: set[tuple[str, str]] = set()
    for route in app.routes:
        if not isinstance(route, Route):
            continue
        for method in route.methods or set():
            if method in forbidden and route.path.startswith("/ops"):
                illegal.add((route.path, method))
    assert not illegal, (
        f"backend_ops must not register PUT/PATCH/DELETE under /ops; "
        f"saw: {sorted(illegal)}"
    )


# --------------------------------------------------------------------------- #
# 2. B5 read-only invariant                                                   #
# --------------------------------------------------------------------------- #
#
# B5 is enforced by an external test file
# (`backend/tests/test_route_scan_get_only.py`) which is run by the slice's
# acceptance command. The M2.9 prompt explicitly defers to that test rather
# than re-implementing it here; this module only verifies that the
# productization workspace has not started a parallel test for `/backend`
# that might drift from the original.


def test_invariant_2_no_backend_tests_added_under_backend_ops() -> None:
    """Defensive: this test directory must not contain any test
    that imports from B5's `backend.` package — that would couple
    backend_ops tests to the read-only B5 stack and risk masking a
    real B5 regression."""
    offenders: list[tuple[Path, int, str]] = []
    for path in _python_files(BACKEND_OPS_ROOT / "tests"):
        if path.name == Path(__file__).name:
            # Skip self.
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    if alias.name == "backend" or alias.name.startswith(
                        "backend."
                    ):
                        offenders.append((path, node.lineno, alias.name))
            elif isinstance(node, ast.ImportFrom):
                if node.module and (
                    node.module == "backend" or node.module.startswith("backend.")
                ):
                    offenders.append((path, node.lineno, node.module))
    assert not offenders, (
        "backend_ops/tests must not import from B5 `backend.`; "
        f"offenders: {offenders}"
    )


# --------------------------------------------------------------------------- #
# 3. L1 isolation invariant                                                   #
# --------------------------------------------------------------------------- #

_FORBIDDEN_TOP_LEVELS = {
    "backend",
    "src",
    "scripts",
    "tools",
    "data",
    "evaluation",
    "action_code_mapper",
}

_FORBIDDEN_PATH_FRAGMENTS = (
    "data/cases",
    "src/evaluation",
    "src/action_code_mapper",
)


def _runtime_app_files() -> list[Path]:
    return _python_files(APP_ROOT)


@pytest.mark.parametrize(
    "path", _runtime_app_files(), ids=lambda p: str(p.relative_to(APP_ROOT))
)
def test_invariant_3_no_forbidden_imports(path: Path) -> None:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    offenders: list[tuple[int, str]] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                top = alias.name.split(".", 1)[0]
                if top in _FORBIDDEN_TOP_LEVELS:
                    offenders.append((node.lineno, alias.name))
        elif isinstance(node, ast.ImportFrom):
            if node.level and node.level > 0:
                continue
            if node.module is None:
                continue
            top = node.module.split(".", 1)[0]
            if top in _FORBIDDEN_TOP_LEVELS:
                offenders.append((node.lineno, node.module))

    assert not offenders, (
        f"{path.relative_to(BACKEND_OPS_ROOT)} imports forbidden modules: "
        f"{offenders}. backend_ops runtime must not depend on B5 / src / "
        "scripts / tools / data / L1 evaluation core."
    )


@pytest.mark.parametrize(
    "path", _runtime_app_files(), ids=lambda p: str(p.relative_to(APP_ROOT))
)
def test_invariant_3_no_forbidden_path_strings(path: Path) -> None:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    docstring_ids = _module_docstring_const_ids(tree)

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
        f"{path.relative_to(BACKEND_OPS_ROOT)} references forbidden L1 / "
        f"research path fragments at runtime: {offenders}."
    )


# --------------------------------------------------------------------------- #
# 4. Repository surface invariant                                             #
# --------------------------------------------------------------------------- #

EXPECTED_REPO_SURFACES: dict[str, set[str]] = {
    "backend_ops.app.repositories.events": {
        "add",
        "get_by_id",
        "list_for_incident",
    },
    "backend_ops.app.repositories.audit_logs": {
        "add",
        "get_by_id",
        "list_for_incident",
    },
    "backend_ops.app.repositories.human_decisions": {
        "add",
        "get_by_id",
        "list_for_incident",
    },
    "backend_ops.app.repositories.incidents": {
        "add",
        "get_by_id",
        "list_all",
        # M6.6 — duplicate-guard helper for the route-free stockout
        # incident generation service. Returns active-status incidents
        # for a given `network_id` so the service can detect a prior
        # incident referencing the same candidate without scanning the
        # entire `incidents` table.
        "list_for_network_and_statuses",
        "set_status",
    },
    "backend_ops.app.repositories.recommendations": {
        "add",
        "get_by_id",
        "list_for_incident",
        "get_latest_for_incident",
    },
    "backend_ops.app.repositories.policy_decisions": {
        "add",
        "get_by_id",
        "get_by_recommendation_id",
        "list_for_incident",
    },
    "backend_ops.app.repositories.prompt_versions": {
        "add",
        "get_by_id",
        "get_latest_passing_for_target_agent",
        "list_for_target_agent",
    },
}


@pytest.mark.parametrize(
    "module_name,expected", sorted(EXPECTED_REPO_SURFACES.items())
)
def test_invariant_4_repository_public_surface(
    module_name: str, expected: set[str]
) -> None:
    public = _public_function_names(module_name)
    assert public == expected, (
        f"{module_name} public surface drifted. Expected: {sorted(expected)}; "
        f"got: {sorted(public)}."
    )


_APPEND_ONLY_REPO_MODULES = (
    "backend_ops.app.repositories.events",
    "backend_ops.app.repositories.audit_logs",
    "backend_ops.app.repositories.human_decisions",
    # M3.3 — recommendations and policy_decisions are also append-only.
    "backend_ops.app.repositories.recommendations",
    "backend_ops.app.repositories.policy_decisions",
    # M3.9b — prompt_versions registry is append-only.
    "backend_ops.app.repositories.prompt_versions",
)
_FORBIDDEN_MUTATION_VERBS = ("update", "delete", "remove", "drop", "patch", "set")


@pytest.mark.parametrize("module_name", _APPEND_ONLY_REPO_MODULES)
def test_invariant_4_append_only_repos_have_no_mutators(
    module_name: str,
) -> None:
    public = _public_function_names(module_name)
    leaked = sorted(
        n
        for n in public
        if any(
            n.lower().startswith(verb) or n.lower() == verb
            for verb in _FORBIDDEN_MUTATION_VERBS
        )
    )
    assert not leaked, (
        f"{module_name} is append-only; mutators must not exist; saw: {leaked}."
    )


# --------------------------------------------------------------------------- #
# 5. Mutation invariant                                                       #
# --------------------------------------------------------------------------- #


def _all_repository_public_funcs() -> list[tuple[str, str]]:
    """(module_name, func_name) pairs for every public repo helper."""
    pairs: list[tuple[str, str]] = []
    for path in _python_files(REPOSITORIES_DIR):
        # Relative module name like "backend_ops.app.repositories.incidents"
        rel = path.relative_to(BACKEND_OPS_ROOT.parent)
        module_name = ".".join(rel.with_suffix("").parts)
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in tree.body:
            if isinstance(
                node, (ast.FunctionDef, ast.AsyncFunctionDef)
            ) and not node.name.startswith("_"):
                pairs.append((module_name, node.name))
    return pairs


def test_invariant_5_only_mutator_in_repositories_is_set_status() -> None:
    """Across every public function in `backend_ops/app/repositories/`,
    only `incidents.set_status` is allowed to be a mutator. Everything
    else is read-or-insert-only.
    """
    mutators: list[tuple[str, str]] = []
    for module_name, func_name in _all_repository_public_funcs():
        if any(
            func_name.lower().startswith(v) or func_name.lower() == v
            for v in _FORBIDDEN_MUTATION_VERBS
        ):
            mutators.append((module_name, func_name))

    assert mutators == [
        ("backend_ops.app.repositories.incidents", "set_status")
    ], (
        f"only `incidents.set_status` may be a repository mutator; "
        f"saw: {mutators}."
    )


def test_invariant_5_set_status_only_assigns_status_and_updated_at() -> None:
    """AST inspection of `set_status` body: only `incident.status` and
    `incident.updated_at` may be assigned. Any other attribute
    assignment would expand the mutation surface beyond what M2.6
    declared.
    """
    src = (REPOSITORIES_DIR / "incidents.py").read_text(encoding="utf-8")
    tree = ast.parse(src)
    fn = _find_function(tree, "set_status")
    assert fn is not None, "incidents.set_status function must exist"

    assigned_targets: list[tuple[str, str]] = []
    for node in ast.walk(fn):
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if (
                    isinstance(target, ast.Attribute)
                    and isinstance(target.value, ast.Name)
                ):
                    assigned_targets.append((target.value.id, target.attr))
        elif isinstance(node, ast.AugAssign):
            if (
                isinstance(node.target, ast.Attribute)
                and isinstance(node.target.value, ast.Name)
            ):
                assigned_targets.append(
                    (node.target.value.id, node.target.attr)
                )

    assert sorted(assigned_targets) == sorted(
        [("incident", "status"), ("incident", "updated_at")]
    ), (
        "set_status must mutate only incident.status and incident.updated_at; "
        f"saw assignments: {assigned_targets}"
    )


# --------------------------------------------------------------------------- #
# 6. Transaction boundary invariant                                           #
# --------------------------------------------------------------------------- #


_TRANSACTION_OWNED_DIRS = (API_DIR, SERVICES_DIR, REPOSITORIES_DIR)


@pytest.mark.parametrize(
    "path",
    _python_files(*_TRANSACTION_OWNED_DIRS),
    ids=lambda p: str(p.relative_to(APP_ROOT)),
)
def test_invariant_6_no_commit_or_rollback_in_api_services_repos(
    path: Path,
) -> None:
    """Only `db/dependencies.get_db_session` may call `commit` /
    `rollback`. Any reference inside api / services / repositories
    is a transaction-boundary leak.
    """
    tree = ast.parse(path.read_text(encoding="utf-8"))
    offenders: list[tuple[int, str]] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute) and node.attr in {
            "commit",
            "rollback",
        }:
            offenders.append((node.lineno, node.attr))
    assert not offenders, (
        f"{path.relative_to(BACKEND_OPS_ROOT)} calls "
        f"`session.commit()` / `session.rollback()`: {offenders}. "
        "The transaction owner is "
        "`backend_ops.app.db.dependencies.get_db_session` only."
    )


def test_invariant_6_dependencies_module_does_own_transaction() -> None:
    """Sanity check: the dependency module's source DOES contain
    `commit` and `rollback` text — otherwise transaction ownership
    has been silently moved or removed."""
    src = (APP_ROOT / "db" / "dependencies.py").read_text(encoding="utf-8")
    assert ".commit()" in src
    assert ".rollback()" in src


# --------------------------------------------------------------------------- #
# 7. Audit event vocabulary invariant                                         #
# --------------------------------------------------------------------------- #

ALLOWED_INCIDENT_AUDIT_EVENT_NAMES: frozenset[str] = frozenset(
    {
        "incident.created",
        "incident.event.appended",
        "incident.status.transitioned",
        "incident.human_decision.signed",
        # M3.6a — recommendation run service writes one audit row per
        # `POST /ops/incidents/{id}/run-recommendation` call (the route
        # itself lands in M3.6b). Per the M3.1a contract §6 this is
        # the only new audit event name introduced in M3; `policy.decided`
        # is intentionally NOT a second audit row.
        "recommendation.run",
        # M6.6 — route-free stockout incident generation service
        # writes one audit row per generated incident (closed event
        # name; mapped to the incident's own timeline via
        # `entity_type="INCIDENT"`).
        "incident.generated_from_stockout_candidate",
    }
)

# Match e.g. "incident.created", "incident.event.appended",
# "recommendation.run". A permissive regex is fine because we collect
# every match and diff against the whitelist.
_INCIDENT_EVENT_RE = re.compile(r"^(?:incident|recommendation)\.[a-z_.]+$")


def _string_constants_outside_docstrings(tree: ast.AST) -> Iterable[str]:
    docstring_ids = _module_docstring_const_ids(tree)
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.Constant)
            and isinstance(node.value, str)
            and id(node) not in docstring_ids
        ):
            yield node.value


def test_invariant_7_audit_event_vocabulary_is_closed() -> None:
    """Every `"incident.*"` string constant in `backend_ops/app/services/`
    (outside docstrings) must be in the closed M2 vocabulary."""
    seen: set[str] = set()
    for path in _python_files(SERVICES_DIR):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for value in _string_constants_outside_docstrings(tree):
            if _INCIDENT_EVENT_RE.fullmatch(value):
                seen.add(value)

    illegal = seen - ALLOWED_INCIDENT_AUDIT_EVENT_NAMES
    assert not illegal, (
        "M2 audit event vocabulary leak. Allowed names: "
        f"{sorted(ALLOWED_INCIDENT_AUDIT_EVENT_NAMES)}; saw extras: "
        f"{sorted(illegal)}."
    )

    # And every allowed name must actually appear somewhere in
    # services — otherwise an event_name has been dropped silently.
    missing = ALLOWED_INCIDENT_AUDIT_EVENT_NAMES - seen
    assert not missing, (
        "Closed M2 audit vocabulary went missing from services/: "
        f"{sorted(missing)}."
    )


# --------------------------------------------------------------------------- #
# 8. Write-path audit invariant                                               #
# --------------------------------------------------------------------------- #


def _count_append_audit_log_calls(fn: ast.FunctionDef) -> int:
    count = 0
    for node in ast.walk(fn):
        if isinstance(node, ast.Call):
            f = node.func
            if isinstance(f, ast.Attribute) and f.attr == "append_audit_log":
                count += 1
            elif isinstance(f, ast.Name) and f.id == "append_audit_log":
                count += 1
    return count


_WRITE_SERVICE_FUNCTIONS: tuple[tuple[Path, str, int], ...] = (
    # (file, function_name, expected_append_audit_log_call_count)
    # `create_incident` always appends 1 audit row, plus an additional
    # one inside the `if initial_event is not None` branch — total of 2
    # static call sites in the AST.
    (SERVICES_DIR / "incidents.py", "create_incident", 2),
    (SERVICES_DIR / "events.py", "append_event", 1),
    (SERVICES_DIR / "incidents.py", "transition_incident_status", 1),
    (SERVICES_DIR / "human_decisions.py", "sign_decision", 1),
    # M3.6a — `run_stockout_recommendation` writes exactly one audit
    # row (`recommendation.run`) per call. The M3.1a contract §6
    # explicitly forbids splitting into a second `policy.decided`
    # audit row in M3 without an Acceptance Matrix amendment.
    (
        SERVICES_DIR / "recommendations.py",
        "run_stockout_recommendation",
        1,
    ),
)


@pytest.mark.parametrize(
    "path,func_name,expected_calls",
    _WRITE_SERVICE_FUNCTIONS,
    ids=lambda v: str(v) if not isinstance(v, Path) else v.name,
)
def test_invariant_8_each_write_path_appends_audit(
    path: Path, func_name: str, expected_calls: int
) -> None:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    fn = _find_function(tree, func_name)
    assert fn is not None, (
        f"expected service function {func_name} in {path.name}"
    )
    actual = _count_append_audit_log_calls(fn)
    assert actual == expected_calls, (
        f"{path.name}::{func_name} must call append_audit_log "
        f"{expected_calls} time(s); saw {actual}."
    )


# --------------------------------------------------------------------------- #
# 9. Human decision invariant                                                 #
# --------------------------------------------------------------------------- #


def test_invariant_9_decision_types_requiring_rationale_are_reject_and_override() -> None:
    """The service-layer rationale rule applies to exactly REJECT
    and OVERRIDE."""
    from backend_ops.app.services.human_decisions import (
        DECISION_TYPES_REQUIRING_RATIONALE,
    )

    assert set(DECISION_TYPES_REQUIRING_RATIONALE) == {"REJECT", "OVERRIDE"}


def test_invariant_9_human_decision_service_does_not_mutate_incident() -> None:
    """`sign_decision` must not assign to `incident.<anything>` —
    M2.6 owns lifecycle transitions, not M2.7."""
    src = (SERVICES_DIR / "human_decisions.py").read_text(encoding="utf-8")
    tree = ast.parse(src)
    fn = _find_function(tree, "sign_decision")
    assert fn is not None

    for node in ast.walk(fn):
        targets = []
        if isinstance(node, ast.Assign):
            targets = list(node.targets)
        elif isinstance(node, ast.AugAssign):
            targets = [node.target]
        for target in targets:
            if (
                isinstance(target, ast.Attribute)
                and isinstance(target.value, ast.Name)
                and target.value.id == "incident"
            ):
                raise AssertionError(
                    f"sign_decision assigned to incident.{target.attr} "
                    f"at line {target.lineno}; human-decision service "
                    "must not mutate incident state."
                )


def test_invariant_9_human_decision_service_does_not_execute_actions() -> None:
    """Defensive: M5 owns action execution. The human-decision
    module must not import an `execute_action` symbol or contain
    obvious action-execution call sites.
    """
    src = (SERVICES_DIR / "human_decisions.py").read_text(encoding="utf-8")
    tree = ast.parse(src)

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                assert "execute_action" not in alias.name, alias.name
                assert "action_executor" not in alias.name, alias.name
        elif isinstance(node, ast.ImportFrom):
            if node.module:
                assert "execute_action" not in node.module, node.module
                assert "action_executor" not in node.module, node.module
        elif isinstance(node, ast.Call):
            f = node.func
            name = getattr(f, "attr", None) or getattr(f, "id", None)
            if name in {"execute_action", "execute"}:
                raise AssertionError(
                    f"sign_decision must not invoke {name!r}"
                )


def test_invariant_9_route_returns_201_for_signed_decision() -> None:
    """Ensures the human-decision route registers 201 — proxy for
    "the route appends, never updates"."""
    found = False
    for route in app.routes:
        if (
            isinstance(route, Route)
            and route.path == "/ops/incidents/{incident_id}/human-decision"
            and "POST" in (route.methods or set())
        ):
            assert route.status_code == 201
            found = True
    assert found, "human-decision POST route must exist"


# --------------------------------------------------------------------------- #
# 10. Demo identity invariant                                                 #
# --------------------------------------------------------------------------- #


def test_invariant_10_demo_user_header_name_is_canonical() -> None:
    from backend_ops.app.api.dependencies import DEMO_USER_HEADER_NAME

    assert DEMO_USER_HEADER_NAME == "X-Demo-User-Email"


def test_invariant_10_resolve_demo_user_uses_get_db_session_and_users_repo() -> None:
    """AST inspection: `resolve_demo_user` must depend on
    `get_db_session` and call `users_repo.get_by_email`. Without
    either, the dependency would either skip authn or talk to a
    different identity store."""
    src = (API_DIR / "dependencies.py").read_text(encoding="utf-8")
    tree = ast.parse(src)
    fn = _find_function(tree, "resolve_demo_user")
    assert fn is not None

    # Default-value inspection: the session arg must be `Depends(get_db_session)`.
    depends_on_get_db_session = False
    for default in fn.args.kw_defaults + list(fn.args.defaults):
        if default is None:
            continue
        if (
            isinstance(default, ast.Call)
            and isinstance(default.func, ast.Name)
            and default.func.id == "Depends"
            and default.args
            and isinstance(default.args[0], ast.Name)
            and default.args[0].id == "get_db_session"
        ):
            depends_on_get_db_session = True
    assert depends_on_get_db_session, (
        "resolve_demo_user must use Depends(get_db_session)."
    )

    # Body must call `users_repo.get_by_email` somewhere.
    calls_get_by_email = False
    for node in ast.walk(fn):
        if isinstance(node, ast.Call):
            f = node.func
            if (
                isinstance(f, ast.Attribute)
                and f.attr == "get_by_email"
                and isinstance(f.value, ast.Name)
                and f.value.id == "users_repo"
            ):
                calls_get_by_email = True
    assert calls_get_by_email, (
        "resolve_demo_user must call users_repo.get_by_email."
    )


def test_invariant_10_resolve_demo_user_handles_three_unauthorized_cases() -> None:
    """Lightweight unit check that the dep handles missing /
    unknown / inactive users with 401. This is also covered in
    detail by `test_human_decisions_api.py`; we keep a tiny
    duplicate here so the M2 invariant suite stands alone.
    """
    from types import SimpleNamespace

    from fastapi import HTTPException

    from backend_ops.app.api import dependencies as deps

    # Missing header.
    with pytest.raises(HTTPException) as exc_missing:
        deps.resolve_demo_user(x_demo_user_email=None, session=object())  # type: ignore[arg-type]
    assert exc_missing.value.status_code == 401

    # Unknown email — patch users_repo.get_by_email to return None.
    original_get_by_email = deps.users_repo.get_by_email
    try:
        deps.users_repo.get_by_email = lambda session, email: None  # type: ignore[assignment]
        with pytest.raises(HTTPException) as exc_unknown:
            deps.resolve_demo_user(
                x_demo_user_email="stranger@example.com",
                session=object(),  # type: ignore[arg-type]
            )
        assert exc_unknown.value.status_code == 401

        # Inactive seeded user.
        inactive = SimpleNamespace(
            id="user_x",
            email="x@example.com",
            is_active=False,
        )
        deps.users_repo.get_by_email = lambda session, email: inactive  # type: ignore[assignment]
        with pytest.raises(HTTPException) as exc_inactive:
            deps.resolve_demo_user(
                x_demo_user_email="x@example.com",
                session=object(),  # type: ignore[arg-type]
            )
        assert exc_inactive.value.status_code == 401
    finally:
        deps.users_repo.get_by_email = original_get_by_email  # type: ignore[assignment]


# --------------------------------------------------------------------------- #
# 11. Audit timeline read invariant                                           #
# --------------------------------------------------------------------------- #


def test_invariant_11_audit_timeline_route_is_get_only() -> None:
    """The audit timeline path `/ops/incidents/{incident_id}/audit`
    must only register a GET."""
    methods_for_audit_path: set[str] = set()
    for route in app.routes:
        if (
            isinstance(route, Route)
            and route.path == "/ops/incidents/{incident_id}/audit"
        ):
            methods_for_audit_path.update(route.methods or set())
    assert methods_for_audit_path & _BUSINESS_METHODS == {"GET"}, (
        "audit timeline path must only expose GET; saw "
        f"{sorted(methods_for_audit_path)}."
    )


def test_invariant_11_get_audit_timeline_calls_get_incident_first() -> None:
    """AST ordering check: in `services/incidents.get_audit_timeline`,
    the call to `get_incident_or_raise` must precede the call to
    `audit_logs_repo.list_for_incident` so a missing incident
    becomes 404 before any audit IO runs.
    """
    src = (SERVICES_DIR / "incidents.py").read_text(encoding="utf-8")
    tree = ast.parse(src)
    fn = _find_function(tree, "get_audit_timeline")
    assert fn is not None

    incident_check_line: int | None = None
    audit_list_line: int | None = None

    for node in ast.walk(fn):
        if not isinstance(node, ast.Call):
            continue
        f = node.func
        if isinstance(f, ast.Name) and f.id == "get_incident_or_raise":
            if incident_check_line is None or node.lineno < incident_check_line:
                incident_check_line = node.lineno
        elif (
            isinstance(f, ast.Attribute)
            and f.attr == "list_for_incident"
            and isinstance(f.value, ast.Name)
            and f.value.id == "audit_logs_repo"
        ):
            if audit_list_line is None or node.lineno < audit_list_line:
                audit_list_line = node.lineno

    assert incident_check_line is not None, (
        "get_audit_timeline must call get_incident_or_raise"
    )
    assert audit_list_line is not None, (
        "get_audit_timeline must call audit_logs_repo.list_for_incident"
    )
    assert incident_check_line < audit_list_line, (
        "get_audit_timeline must check the incident exists "
        "before reading audit rows; "
        f"get_incident_or_raise@L{incident_check_line} vs "
        f"audit_logs_repo.list_for_incident@L{audit_list_line}."
    )


def test_invariant_11_audit_timeline_does_not_append_audit() -> None:
    """The audit-timeline read path must not call
    `audit_service.append_audit_log` — a read endpoint that wrote
    to `audit_logs` would invert the append-only semantics.
    """
    src = (SERVICES_DIR / "incidents.py").read_text(encoding="utf-8")
    tree = ast.parse(src)
    fn = _find_function(tree, "get_audit_timeline")
    assert fn is not None
    appends = _count_append_audit_log_calls(fn)
    assert appends == 0, (
        f"get_audit_timeline must not call append_audit_log; saw {appends} call(s)."
    )


# --------------------------------------------------------------------------- #
# 12. No future-milestone leak invariant                                      #
# --------------------------------------------------------------------------- #


_FUTURE_MILESTONE_TOKENS: set[str] = {
    # M3 has begun (M3.1b introduces `recommendation` and
    # `policy_decision` symbols, M3.6b lands the
    # `/run-recommendation` route). The M3 tokens are therefore no
    # longer "future-milestone" leaks; the authoritative pin for the
    # M3.6b route is `EXPECTED_ROUTE_SURFACE` above.
    #
    # M5.1a legitimately introduces the `action_attempts` and
    # `observed_outcomes` *tables* (model + schema + migration only).
    # The matching write routes (`/execute-action`, `/record-outcome`)
    # remain forbidden until M5.3 / M5.5 — see
    # `_FUTURE_ROUTE_PATH_FRAGMENTS` below for the route-level guard.
}

_FUTURE_ROUTE_PATH_FRAGMENTS = (
    # M3.6b landed `/run-recommendation`, so `/recommendation` and
    # `/recommendations` are no longer blockable substrings — the
    # `EXPECTED_ROUTE_SURFACE` set above is the authoritative pin.
    # M5.4.2 landed `/execute-action` and M5.5.2 landed
    # `/record-outcome`, so both have been removed here for the same
    # reason; the `EXPECTED_ROUTE_SURFACE` pin is now the single
    # source of truth for those routes. Remaining fragments still
    # guard M7 / future-slice territory.
    "/policy-decisions",
    "/actions",
    "/action-attempts",
    "/outcomes",
    "/observed-outcomes",
)


def test_invariant_12_no_future_milestone_files_in_app() -> None:
    """No file under `backend_ops/app/` may be named after a
    future-milestone concept. Docstring TODO comments referencing
    M3 / M5 are fine; real implementation files are not.
    """
    offenders: list[str] = []
    for path in _python_files(APP_ROOT):
        rel = path.relative_to(APP_ROOT)
        rel_str = str(rel).lower()
        for token in _FUTURE_MILESTONE_TOKENS:
            # Match token anywhere in the relative path. Because
            # the schema file `schemas/operations.py` deliberately
            # does NOT carry future-milestone words in its name,
            # any match here is a real leak.
            if token in rel_str:
                offenders.append(f"{rel}: contains token {token!r}")
    assert not offenders, (
        "Future-milestone files must not exist under backend_ops/app/; "
        f"offenders: {offenders}."
    )


def test_invariant_12_no_future_milestone_class_or_function_definitions() -> None:
    """Across `app/services/`, `app/api/`, `app/repositories/`,
    `app/schemas/`, `app/models/`, no class or function may be
    named after a future-milestone concept (case-insensitive).
    """
    scan_roots = (
        SERVICES_DIR,
        API_DIR,
        REPOSITORIES_DIR,
        APP_ROOT / "schemas",
        APP_ROOT / "models",
    )
    offenders: list[tuple[str, str]] = []
    for path in _python_files(*scan_roots):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(
                node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)
            ):
                name_lower = node.name.lower()
                for token in _FUTURE_MILESTONE_TOKENS:
                    if token in name_lower:
                        offenders.append(
                            (str(path.relative_to(APP_ROOT)), node.name)
                        )

    assert not offenders, (
        "Future-milestone class/function definitions must not exist; "
        f"offenders: {offenders}."
    )


# --------------------------------------------------------------------------- #
# 13. M2.10 audit_logs append-only DB hardening (static check)                #
# --------------------------------------------------------------------------- #
#
# The runtime behavior of the trigger is exercised by the gated
# live-DB tests in `test_live_db_infra.py`. The static invariant
# here just asserts the migration file exists at the canonical path
# and carries the trigger-shaped DDL — so a future slice that
# accidentally renames or removes the file is caught immediately
# without needing a live Postgres.


_M2_10_MIGRATION_PATH = (
    BACKEND_OPS_ROOT
    / "alembic"
    / "versions"
    / "0004_audit_logs_append_only.py"
)


def test_invariant_13_m2_10_migration_exists_and_protects_audit_logs() -> None:
    assert _M2_10_MIGRATION_PATH.is_file(), (
        f"expected M2.10 migration at {_M2_10_MIGRATION_PATH}"
    )
    body = _M2_10_MIGRATION_PATH.read_text(encoding="utf-8")
    # All four markers must be present in the migration body, not
    # just the docstring — the regex-free substring check is fine
    # because each marker is unique to the trigger DDL.
    for marker in (
        "audit_logs",
        "BEFORE UPDATE OR DELETE",
        "RAISE EXCEPTION",
        "CREATE TRIGGER",
        "DROP TRIGGER",
    ):
        assert marker in body, (
            f"M2.10 migration missing {marker!r}"
        )


def test_invariant_12_no_future_milestone_routes_registered() -> None:
    """Walking the live FastAPI app: no route may include a
    future-milestone path fragment. Comment TODOs in source code
    are fine; live routes are not.
    """
    illegal: list[tuple[str, str]] = []
    for route in app.routes:
        if not isinstance(route, Route):
            continue
        for fragment in _FUTURE_ROUTE_PATH_FRAGMENTS:
            if fragment in route.path:
                for method in route.methods or set():
                    illegal.append((route.path, method))
    assert not illegal, (
        "Future-milestone routes must not be registered in M2; "
        f"saw: {illegal}."
    )
