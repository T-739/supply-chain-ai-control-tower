"""M1.4 Alembic scaffold tests.

Verifies that the alembic config + env + empty baseline revision exist
and that the baseline is genuinely a no-op. Does not require a live
database — that arrives once Compose stands up Postgres.
"""

from __future__ import annotations

import configparser
import importlib.util
import re
from pathlib import Path
from types import ModuleType

import pytest

BACKEND_OPS_ROOT = Path(__file__).resolve().parent.parent
ALEMBIC_INI = BACKEND_OPS_ROOT / "alembic.ini"
ALEMBIC_DIR = BACKEND_OPS_ROOT / "alembic"
ENV_PY = ALEMBIC_DIR / "env.py"
SCRIPT_TEMPLATE = ALEMBIC_DIR / "script.py.mako"
VERSIONS_DIR = ALEMBIC_DIR / "versions"
BASELINE_PY = VERSIONS_DIR / "0001_baseline.py"

DDL_TOKENS = (
    "create_table",
    "drop_table",
    "add_column",
    "drop_column",
    "alter_column",
    "create_index",
    "drop_index",
    "create_foreign_key",
    "drop_constraint",
    "create_primary_key",
    "execute(",
    "rename_table",
)


def _load_module_from_path(name: str, path: Path) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None, (
        f"could not build import spec for {path}"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_alembic_ini_exists_and_points_at_local_dir() -> None:
    assert ALEMBIC_INI.is_file(), f"missing {ALEMBIC_INI}"

    parser = configparser.ConfigParser(interpolation=None)
    parser.read(ALEMBIC_INI)

    assert parser.has_section("alembic"), "alembic.ini missing [alembic] section"
    script_location = parser.get("alembic", "script_location")
    # Either "%(here)s/alembic" or an absolute path; both must resolve
    # to backend_ops/alembic.
    assert "alembic" in script_location, (
        f"script_location should reference the local alembic dir, got: "
        f"{script_location!r}"
    )

    # sqlalchemy.url must be empty in source — env.py reads it from
    # OPS_DATABASE_URL at run time so credentials never live in git.
    sa_url = parser.get("alembic", "sqlalchemy.url", fallback="").strip()
    assert sa_url == "", (
        "alembic.ini must not embed a sqlalchemy.url; the URL is read "
        f"from OPS_DATABASE_URL inside env.py. Got: {sa_url!r}"
    )


def test_alembic_env_and_template_exist() -> None:
    assert ENV_PY.is_file(), f"missing {ENV_PY}"
    assert SCRIPT_TEMPLATE.is_file(), f"missing {SCRIPT_TEMPLATE}"


def test_alembic_env_reads_ops_database_url_and_wires_base_metadata() -> None:
    source = ENV_PY.read_text(encoding="utf-8")
    assert "OPS_DATABASE_URL" in source, (
        "env.py must read OPS_DATABASE_URL from the environment"
    )
    # From M1.5/M1.6 onward the env wires Base.metadata so autogenerate
    # works against the model registry.
    assert re.search(
        r"^target_metadata\s*=\s*Base\.metadata\b",
        source,
        flags=re.MULTILINE,
    ), (
        "M1.5/M1.6 expects `target_metadata = Base.metadata`; the import "
        "of `backend_ops.app.models` populates the registry."
    )


def test_versions_directory_contains_expected_revisions() -> None:
    assert VERSIONS_DIR.is_dir(), f"missing {VERSIONS_DIR}"
    assert BASELINE_PY.is_file(), f"missing {BASELINE_PY}"

    revisions = sorted(
        p.name for p in VERSIONS_DIR.iterdir()
        if p.is_file() and p.suffix == ".py" and not p.name.startswith("_")
    )
    # M1.4 baseline + M1.5 identity + M1.6 initial ops + M2.10 audit
    # append-only trigger + M3.2 recommendations / policy_decisions
    # + M3.8 recommendation/policy append-only triggers + M3.9a
    # prompt_versions table + M3.10a llm_call_logs table + pre-M4
    # hardening (human_decisions/prompt_versions/llm_call_logs
    # triggers + reason_code CHECK) + M5.1a action_attempts /
    # observed_outcomes tables + M6.1 configurable-twin network
    # tables + M6.2.0 audit_logs scope generalization + M7.3a
    # evidence_exports persistence. Adding a new revision in a
    # later milestone must update this list explicitly.
    assert revisions == [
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
    ], f"unexpected revisions on disk: {revisions}"


def test_baseline_revision_module_loads_and_has_expected_metadata() -> None:
    module = _load_module_from_path(
        "backend_ops_alembic_baseline", BASELINE_PY
    )

    assert module.revision == "0001_baseline"
    assert module.down_revision is None
    assert module.branch_labels is None
    assert module.depends_on is None

    # Both callables must exist (even if no-op) so alembic can drive
    # them.
    assert callable(module.upgrade)
    assert callable(module.downgrade)

    # Calling the no-op upgrade/downgrade outside an alembic context
    # must not raise — they truly do nothing.
    module.upgrade()
    module.downgrade()


def test_baseline_revision_creates_no_tables() -> None:
    source = BASELINE_PY.read_text(encoding="utf-8")
    # Strip comments and the docstring so a token like `create_table`
    # appearing only in prose does not trip the structural check.
    code_lines = []
    for line in source.splitlines():
        stripped = line.lstrip()
        if stripped.startswith("#"):
            continue
        code_lines.append(line)
    code = "\n".join(code_lines)
    # Drop the module docstring (the first triple-quoted block).
    code_no_doc = re.sub(r'^\s*""".*?"""', "", code, count=1, flags=re.DOTALL)

    for token in DDL_TOKENS:
        assert token not in code_no_doc, (
            f"baseline revision must be a no-op but references {token!r}; "
            "DDL belongs in a new revision."
        )


@pytest.mark.parametrize(
    "forbidden_table",
    [
        "organizations",
        "users",
        "roles",
        "incidents",
        "events",
        "audit_logs",
        "human_decisions",
        "recommendations",
        "policy_decisions",
        "action_attempts",
        "observed_outcomes",
        "evidence_exports",
    ],
)
def test_baseline_revision_does_not_mention_application_tables(
    forbidden_table: str,
) -> None:
    source = BASELINE_PY.read_text(encoding="utf-8")
    # Only the docstring may mention these names (as forward references);
    # the executable section must not.
    docstring_match = re.match(r'\s*""".*?"""', source, flags=re.DOTALL)
    body = source[docstring_match.end():] if docstring_match else source
    assert forbidden_table not in body, (
        f"baseline revision references future application table "
        f"{forbidden_table!r}; that table belongs in a later M1 slice."
    )
