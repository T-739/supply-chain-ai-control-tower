"""M3.10b no-op LLM provider seam tests.

Three coverage areas:

A. Interface behavior — `NullLLMProvider` returns a deterministic
   `SKIPPED` result with the right shape.
B. Boundary — the seam imports nothing it shouldn't, contains no
   prompt-text / response / secret field names, and uses no clock /
   random / uuid.
C. Runtime non-wiring — no service / repository / API code imports
   the seam; the M3 recommendation runtime is unchanged; route
   surface and Alembic head are unchanged.
"""

from __future__ import annotations

import ast
import dataclasses
from pathlib import Path

import pytest

from backend_ops.app.llm import provider as llm_provider
from backend_ops.app.llm.provider import (
    LLMCallStatus,
    LLMProvider,
    LLMProviderRequest,
    LLMProviderResult,
    NullLLMProvider,
)

LLM_PKG_DIR = (
    Path(__file__).resolve().parent.parent / "app" / "llm"
)
LLM_PKG_FILES = sorted(LLM_PKG_DIR.rglob("*.py"))
PROVIDER_PATH = LLM_PKG_DIR / "provider.py"
INIT_PATH = LLM_PKG_DIR / "__init__.py"


# --- A. Interface behavior ------------------------------------------------


def _request(**overrides) -> LLMProviderRequest:
    base = {
        "prompt_version_id": "pv_stockout_recommender_1_0",
        "target_agent": "stockout_recommender",
        "model": "noop",
    }
    base.update(overrides)
    return LLMProviderRequest(**base)


def test_null_provider_returns_skipped_status() -> None:
    result = NullLLMProvider().call(_request())
    assert result.call_status == "SKIPPED"


def test_null_provider_result_carries_required_routing_fields() -> None:
    req = _request(model="custom-noop", prompt_version_id="pv_test")
    result = NullLLMProvider().call(req)
    assert result.model == "custom-noop"
    assert result.prompt_version_id == "pv_test"


def test_null_provider_result_token_estimate_and_latency_are_none() -> None:
    result = NullLLMProvider().call(_request())
    assert result.token_estimate is None
    assert result.latency_ms is None


def test_null_provider_result_default_provider_name_is_null() -> None:
    result = NullLLMProvider().call(_request())
    assert result.provider_name == "null"


def test_null_provider_result_is_deterministic() -> None:
    """Same input → byte-identical serialized output (frozen
    dataclass + no clock / random / uuid).
    """
    req = _request()
    a = dataclasses.asdict(NullLLMProvider().call(req))
    b = dataclasses.asdict(NullLLMProvider().call(req))
    assert a == b


def test_null_provider_implements_protocol() -> None:
    """Structural compatibility: a `NullLLMProvider` instance must be
    usable wherever the `LLMProvider` Protocol is expected.
    """

    def _accepts_provider(p: LLMProvider) -> str:
        return p.call(_request()).call_status

    assert _accepts_provider(NullLLMProvider()) == "SKIPPED"


def test_request_is_frozen() -> None:
    req = _request()
    with pytest.raises(dataclasses.FrozenInstanceError):
        req.model = "tampered"  # type: ignore[misc]


def test_result_is_frozen() -> None:
    result = NullLLMProvider().call(_request())
    with pytest.raises(dataclasses.FrozenInstanceError):
        result.call_status = "RECORDED"  # type: ignore[misc]


def test_request_metadata_default_factory_is_unshared() -> None:
    a = LLMProviderRequest(
        prompt_version_id="pv_a", target_agent="stockout_recommender"
    )
    b = LLMProviderRequest(
        prompt_version_id="pv_b", target_agent="stockout_recommender"
    )
    assert a.metadata == {}
    assert b.metadata == {}
    assert a.metadata is not b.metadata


def test_llm_call_status_literal_only_permits_skipped_in_m3_10b() -> None:
    from typing import get_args

    assert tuple(get_args(LLMCallStatus)) == ("SKIPPED",)


# --- B. Boundary ----------------------------------------------------------


_FORBIDDEN_PROVIDER_TOPS = {
    # Provider SDKs explicitly forbidden.
    "openai",
    "anthropic",
    "google",
    "cohere",
    "mistralai",
    "azure",
    # Persistence / web framework / DB layers.
    "sqlalchemy",
    "fastapi",
    "starlette",
    "pydantic",
    # L1 research core / Path B-C.
    "data",
    "evaluation",
    "src",
    "scripts",
    "tools",
    "backend",
    "action_code_mapper",
}
_FORBIDDEN_PROVIDER_PREFIXES = (
    "backend_ops.app.models",
    "backend_ops.app.repositories",
    "backend_ops.app.services",
    "backend_ops.app.api",
    "backend_ops.app.db",
    "backend_ops.app.kernels",
    "backend_ops.app.schemas",
    "backend_ops.app.core",
    "backend_ops.app.seed",
)


def _module_top_level(name: str) -> str:
    return name.split(".", 1)[0]


@pytest.mark.parametrize(
    "path", LLM_PKG_FILES, ids=lambda p: p.name
)
def test_llm_pkg_does_not_import_forbidden_modules(path: Path) -> None:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    offenders: list[tuple[int, str]] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                top = _module_top_level(alias.name)
                if top in _FORBIDDEN_PROVIDER_TOPS or any(
                    alias.name == p or alias.name.startswith(p + ".")
                    for p in _FORBIDDEN_PROVIDER_PREFIXES
                ):
                    offenders.append((node.lineno, alias.name))
        elif isinstance(node, ast.ImportFrom):
            if node.level and node.level > 0:
                continue
            if node.module is None:
                continue
            top = _module_top_level(node.module)
            if top in _FORBIDDEN_PROVIDER_TOPS or any(
                node.module == p or node.module.startswith(p + ".")
                for p in _FORBIDDEN_PROVIDER_PREFIXES
            ):
                offenders.append((node.lineno, node.module))
    assert not offenders, offenders


@pytest.mark.parametrize(
    "path", LLM_PKG_FILES, ids=lambda p: p.name
)
def test_llm_pkg_does_not_use_clock_random_or_uuid(path: Path) -> None:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    forbidden_imports = {
        "random",
        "uuid",
        "secrets",
        "time",
        "os",
        "socket",
    }
    forbidden_attrs = {
        "now",
        "utcnow",
        "uuid4",
        "uuid1",
        "time",
        "monotonic",
    }
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                assert alias.name not in forbidden_imports, (
                    f"{path.name} imports {alias.name!r}"
                )
        elif isinstance(node, ast.ImportFrom):
            if node.module in forbidden_imports:
                pytest.fail(
                    f"{path.name} from-imports {node.module!r}"
                )
        elif isinstance(node, ast.Attribute):
            if node.attr in forbidden_attrs:
                pytest.fail(
                    f"{path.name} references {node.attr!r}"
                )


_FORBIDDEN_FIELD_TOKENS = (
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
    "credentials",
    "auth_token",
)


@pytest.mark.parametrize("token", _FORBIDDEN_FIELD_TOKENS)
def test_llm_pkg_source_does_not_contain_prompt_or_secret_field_names(
    token: str,
) -> None:
    """Substring scan against the seam source. Docstring text on
    `provider.py` legitimately enumerates these names as forbidden,
    so we scan the AST's string-constant list outside docstrings —
    a real *field name* would appear as an `arg` or attribute name.
    """
    # We allow the docstring to mention the names (it explicitly
    # forbids them). Forbid the names from appearing as identifiers:
    # FunctionDef.args, ClassDef field names, Attribute access.
    tree = ast.parse(PROVIDER_PATH.read_text(encoding="utf-8"))
    bad_identifiers: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.arg) and node.arg == token:
            bad_identifiers.append(f"arg {node.arg}")
        elif isinstance(node, ast.AnnAssign) and isinstance(
            node.target, ast.Name
        ) and node.target.id == token:
            bad_identifiers.append(f"field {node.target.id}")
        elif isinstance(node, ast.Attribute) and node.attr == token:
            bad_identifiers.append(f"attr {node.attr}")
    assert not bad_identifiers, (
        f"{PROVIDER_PATH.name} declares forbidden identifier "
        f"{token!r}: {bad_identifiers}"
    )


def test_llm_pkg_imports_only_stdlib_helpers() -> None:
    """Whitelist: the seam may only import from `dataclasses` and
    `typing`. Any new top-level dependency in M3.10b would be a
    boundary regression.
    """
    allowed_modules = {"__future__", "dataclasses", "typing"}
    tree = ast.parse(PROVIDER_PATH.read_text(encoding="utf-8"))
    actual_modules: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                actual_modules.add(_module_top_level(alias.name))
        elif isinstance(node, ast.ImportFrom):
            if node.level and node.level > 0:
                continue
            if node.module is None:
                continue
            actual_modules.add(_module_top_level(node.module))
    assert actual_modules <= allowed_modules, (
        f"{PROVIDER_PATH.name} imports beyond the allowlist: "
        f"{actual_modules - allowed_modules}"
    )


# --- C. Runtime non-wiring -----------------------------------------------


_BACKEND_OPS_APP = (
    Path(__file__).resolve().parent.parent / "app"
)
_RUNTIME_DIRS = (
    _BACKEND_OPS_APP / "services",
    _BACKEND_OPS_APP / "repositories",
    _BACKEND_OPS_APP / "api",
    _BACKEND_OPS_APP / "kernels",
    _BACKEND_OPS_APP / "schemas",
    _BACKEND_OPS_APP / "models",
)


def _python_files(*roots: Path) -> list[Path]:
    files: list[Path] = []
    for root in roots:
        if not root.exists():
            continue
        for path in root.rglob("*.py"):
            if "__pycache__" in path.parts:
                continue
            files.append(path)
    return sorted(files)


def test_no_runtime_module_imports_the_llm_seam() -> None:
    """`backend_ops.app.llm` must remain a placeholder. No
    service / repository / API / kernel / schema / model module
    may import from it in M3.10b.
    """
    forbidden_prefixes = (
        "backend_ops.app.llm",
    )
    offenders: list[tuple[str, str]] = []
    for path in _python_files(*_RUNTIME_DIRS):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    if any(
                        alias.name == p or alias.name.startswith(p + ".")
                        for p in forbidden_prefixes
                    ):
                        offenders.append((path.name, alias.name))
            elif isinstance(node, ast.ImportFrom):
                if node.module is None:
                    continue
                if any(
                    node.module == p or node.module.startswith(p + ".")
                    for p in forbidden_prefixes
                ):
                    offenders.append((path.name, node.module))
    assert not offenders, (
        f"M3.10b runtime must not import the LLM seam; offenders: "
        f"{offenders}"
    )


def test_recommendation_run_still_leaves_llm_call_log_id_null() -> None:
    """Run the M3.6a service against a stub session and assert the
    new recommendation still has `llm_call_log_id = None`. Reuses
    the M3.6a service-test FakeSession + autouse prompt-version
    monkeypatch via direct import.
    """
    from backend_ops.tests.test_recommendation_service_m3 import (
        _make_event,
        _seed_with_incident,
        _utc,
    )
    from backend_ops.app.services.recommendations import (
        run_stockout_recommendation,
    )

    # Patch the prompt-version lookup directly here (no autouse in
    # this test module).
    from types import SimpleNamespace
    from unittest.mock import patch

    pv_stub = SimpleNamespace(id="pv_stockout_recommender_1_0")
    with patch(
        "backend_ops.app.repositories.prompt_versions."
        "get_latest_passing_for_target_agent",
        lambda session, target_agent: pv_stub,
    ):
        session, _ = _seed_with_incident(
            events=[
                _make_event(
                    event_id="evt_1",
                    incident_id="inc_a",
                    received_at=_utc(2026, 5, 1),
                    payload={"stockout_units": 5},
                )
            ],
        )
        result = run_stockout_recommendation(session, "inc_a")

    assert result.recommendation.llm_call_log_id is None, (
        "M3.10b must not bind llm_call_log_id; the seam is "
        "interface-only."
    )


def test_route_surface_unchanged_after_m3_10b() -> None:
    from starlette.routing import Route

    from backend_ops.app.main import app

    expected = {
        ("/ops/health", "GET"),
        ("/ops/incidents", "POST"),
        ("/ops/incidents", "GET"),
        ("/ops/incidents/{incident_id}", "GET"),
        ("/ops/incidents/{incident_id}/events", "POST"),
        ("/ops/incidents/{incident_id}/status-transition", "POST"),
        ("/ops/incidents/{incident_id}/human-decision", "POST"),
        ("/ops/incidents/{incident_id}/audit", "GET"),
        ("/ops/incidents/{incident_id}/run-recommendation", "POST"),
        # M5.4.2 — operator-triggered execute-action endpoint.
        ("/ops/incidents/{incident_id}/execute-action", "POST"),
        # M5.5.2 — operator-triggered record-outcome endpoint.
        ("/ops/incidents/{incident_id}/record-outcome", "POST"),
        # M6.2 — top-level supply-network CRUD foundation.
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
        ("/ops/incidents/{incident_id}/export-bundle", "POST"),
    }
    actual: set[tuple[str, str]] = set()
    for route in app.routes:
        if not isinstance(route, Route):
            continue
        if not route.path.startswith("/ops"):
            continue
        for m in route.methods or set():
            if m in {"GET", "POST", "PUT", "PATCH", "DELETE"}:
                actual.add((route.path, m))
    assert actual == expected


@pytest.mark.parametrize("forbidden_method", ["PUT", "PATCH", "DELETE"])
def test_no_put_patch_delete_under_ops_in_m3_10b(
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


def test_alembic_head_unchanged_after_m3_10b() -> None:
    """The on-disk migration list is the same as M3.10a — M3.10b
    adds no migration."""
    versions_dir = (
        Path(__file__).resolve().parent.parent / "alembic" / "versions"
    )
    versions = sorted(
        p.name
        for p in versions_dir.iterdir()
        if p.is_file() and p.suffix == ".py" and not p.name.startswith("_")
    )
    # M5.1a appended `0010_action_outcomes.py` (schema foundation
    # only — no new route, no LLM seam impact). M6.1 appended
    # `0011_network_tables.py` (configurable-twin schema foundation
    # only — no new route, no LLM seam impact). M6.2.0 appended
    # `0012_audit_log_scope_generalization.py` (audit-table
    # generalization only — no new route, no LLM seam impact).
    # M7.3a appended `0013_evidence_exports.py` (evidence-export
    # persistence foundation only — no new route, no LLM seam
    # impact).
    assert versions == [
        "0001_baseline.py",
        "0002_identity_tables.py",
        "0003_initial_ops_tables.py",
        "0004_audit_logs_append_only.py",
        "0005_recommendations.py",
        "0006_recommendation_guards.py",
        "0007_prompt_versions.py",
        "0008_llm_call_logs.py",
        "0009_pre_m4_guards.py",
        "0010_action_outcomes.py",
        "0011_network_tables.py",
        "0012_audit_log_scope_generalization.py",
        "0013_evidence_exports.py",
    ]


def test_module_path_is_pure_llm_package() -> None:
    """The seam lives under `backend_ops/app/llm/` and nowhere else.
    No `services/llm.py`, no `api/llm.py`, no `repositories/llm.py`.
    """
    forbidden_locations = (
        _BACKEND_OPS_APP / "services" / "llm.py",
        _BACKEND_OPS_APP / "api" / "llm.py",
        _BACKEND_OPS_APP / "repositories" / "llm.py",
        _BACKEND_OPS_APP / "kernels" / "llm.py",
    )
    for path in forbidden_locations:
        assert not path.exists(), (
            f"M3.10b must not place LLM seam at {path}; "
            "it belongs only under backend_ops/app/llm/."
        )
