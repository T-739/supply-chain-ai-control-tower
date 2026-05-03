"""M3.9a Alembic migration tests for `0007_prompt_versions`.

Static checks against the migration source. The chain-level checks
(head pointer, down_revision wiring) live in
`test_alembic_revisions.py`; this file focuses on the *contents* of
the M3.9a revision specifically.
"""

from __future__ import annotations

import ast
import importlib.util
import re
from pathlib import Path
from types import ModuleType

import pytest

BACKEND_OPS_ROOT = Path(__file__).resolve().parent.parent
VERSIONS_DIR = BACKEND_OPS_ROOT / "alembic" / "versions"
M3_9A_FILE = VERSIONS_DIR / "0007_prompt_versions.py"

ALEMBIC_VERSION_NUM_MAX_LENGTH = 32

REV_M3_9A = "0007_prompt_versions"
DOWN_REV_M3_9A = "0006_recommendation_guards"

M3_9A_NEW_TABLES = {"prompt_versions"}

M3_9A_FORBIDDEN_TABLES = {
    # M3.10
    "llm_call_logs",
    # M5
    "action_attempts",
    "observed_outcomes",
    # M7
    "evidence_exports",
    # M6
    "supply_networks",
    "suppliers",
    "warehouses",
    "carriers",
    "customer_zones",
    "inventory",
    "cost_policies",
    "sla_policies",
}

M3_9A_FORBIDDEN_PATH_TOKENS = (
    "data/cases",
    "evaluation.py",
    "action_code_mapper",
    "src/event_loop_c",
    "src/session",
    "bundles",
)


def _load_revision_module() -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        f"backend_ops_alembic_{M3_9A_FILE.stem}", M3_9A_FILE
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _executable_section() -> str:
    source = M3_9A_FILE.read_text(encoding="utf-8")
    no_comments = "\n".join(
        line for line in source.splitlines() if not line.lstrip().startswith("#")
    )
    return re.sub(r'^\s*""".*?"""', "", no_comments, count=1, flags=re.DOTALL)


# --- File presence + module metadata --------------------------------------


def test_m3_9a_file_exists() -> None:
    assert M3_9A_FILE.is_file(), f"missing M3.9a migration at {M3_9A_FILE}"


def test_m3_9a_module_loads_with_correct_pointers() -> None:
    module = _load_revision_module()
    assert module.revision == REV_M3_9A
    assert module.down_revision == DOWN_REV_M3_9A
    assert callable(module.upgrade) and callable(module.downgrade)


def test_m3_9a_revision_id_fits_alembic_version_num() -> None:
    assert len(REV_M3_9A) <= ALEMBIC_VERSION_NUM_MAX_LENGTH


# --- Table content --------------------------------------------------------


def test_m3_9a_creates_prompt_versions_table() -> None:
    body = _executable_section()
    created = set(re.findall(r'create_table\(\s*"([^"]+)"', body))
    assert created == M3_9A_NEW_TABLES, (
        f"M3.9a must create only {M3_9A_NEW_TABLES}; created {created}"
    )


def test_m3_9a_adds_nullable_recommendations_prompt_version_id() -> None:
    body = _executable_section()
    # The migration uses `op.add_column("recommendations", sa.Column(
    # "prompt_version_id", sa.String(length=64), nullable=True))`.
    pattern = re.compile(
        r'add_column\(\s*"recommendations"\s*,\s*'
        r'sa\.Column\(\s*"prompt_version_id"',
        re.DOTALL,
    )
    assert pattern.search(body), (
        "expected `add_column(\"recommendations\", sa.Column("
        "\"prompt_version_id\", ...))`"
    )
    # And `nullable=True` somewhere in the same add_column call.
    assert "nullable=True" in body


def test_m3_9a_adds_fk_from_recommendations_to_prompt_versions() -> None:
    body = _executable_section()
    # Match the named create_foreign_key call.
    assert "fk_recommendations_prompt_version_id" in body
    assert '"prompt_versions"' in body
    pattern = re.compile(
        r'create_foreign_key\(\s*"fk_recommendations_prompt_version_id"\s*,\s*'
        r'"recommendations"\s*,\s*"prompt_versions"\s*,\s*'
        r'\["prompt_version_id"\]\s*,\s*\["id"\]',
        re.DOTALL,
    )
    assert pattern.search(body), (
        "expected create_foreign_key(\"fk_recommendations_prompt_version_id\", "
        "\"recommendations\", \"prompt_versions\", [\"prompt_version_id\"], "
        "[\"id\"])"
    )
    assert 'ondelete="RESTRICT"' in body


def test_m3_9a_indexes_prompt_version_id_on_recommendations() -> None:
    body = _executable_section()
    assert "ix_recommendations_prompt_version_id" in body


def test_m3_9a_unique_constraint_on_prompt_version_target() -> None:
    body = _executable_section()
    assert "uq_prompt_versions_prompt_version_target" in body


def test_m3_9a_regression_status_check_uses_closed_three_value_vocabulary() -> None:
    body = _executable_section()
    assert "ck_prompt_versions_regression_status" in body
    # The closed vocabulary tuple is at module level.
    module = _load_revision_module()
    assert tuple(module._REGRESSION_STATUSES) == (
        "PASSING",
        "FAILING",
        "UNKNOWN",
    )


# --- Forbidden content ----------------------------------------------------


@pytest.mark.parametrize("forbidden", sorted(M3_9A_FORBIDDEN_TABLES))
def test_m3_9a_does_not_mention_future_tables(forbidden: str) -> None:
    body = _executable_section()
    assert forbidden not in body, (
        f"0007_prompt_versions.py references future table {forbidden!r}"
    )


@pytest.mark.parametrize("forbidden", M3_9A_FORBIDDEN_PATH_TOKENS)
def test_m3_9a_does_not_reference_l1_or_research_paths(forbidden: str) -> None:
    body = _executable_section()
    assert forbidden not in body, (
        f"0007_prompt_versions.py references forbidden path {forbidden!r}"
    )


def test_m3_9a_does_not_drop_or_replace_audit_logs_trigger() -> None:
    body = _executable_section()
    for token in (
        "audit_logs",
        "audit_logs_append_only_trigger",
        "prevent_audit_logs_update_delete",
    ):
        assert token not in body


def test_m3_9a_does_not_drop_or_replace_recommendation_or_policy_triggers() -> None:
    body = _executable_section()
    for token in (
        "recommendations_append_only_trigger",
        "policy_decisions_append_only_trigger",
        "prevent_recommendations_update_delete",
        "prevent_policy_decisions_update_delete",
    ):
        assert token not in body


def test_m3_9a_does_not_install_new_triggers() -> None:
    body = _executable_section()
    for token in ("CREATE TRIGGER", "DROP TRIGGER", "CREATE OR REPLACE FUNCTION"):
        assert token not in body, (
            f"M3.9a must not install/drop a trigger; found {token!r}"
        )


def test_m3_9a_does_not_seed_prompt_version_rows() -> None:
    body = _executable_section()
    # No INSERT INTO and no bulk_insert helper.
    assert "INSERT INTO" not in body.upper()
    assert "bulk_insert" not in body
    assert "op.bulk_insert" not in body


def test_m3_9a_does_not_import_forbidden_top_levels() -> None:
    forbidden_tops = {
        "data",
        "evaluation",
        "src",
        "scripts",
        "tools",
        "backend",
        "action_code_mapper",
    }
    tree = ast.parse(M3_9A_FILE.read_text(encoding="utf-8"))
    offenders: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name.split(".", 1)[0] in forbidden_tops:
                    offenders.append(alias.name)
        elif isinstance(node, ast.ImportFrom):
            if node.module is None:
                continue
            if node.module.split(".", 1)[0] in forbidden_tops:
                offenders.append(node.module)
    assert not offenders, offenders


# --- Downgrade ------------------------------------------------------------


def test_m3_9a_downgrade_drops_prompt_versions_table() -> None:
    body = _executable_section()
    assert 'drop_table("prompt_versions")' in body


def test_m3_9a_downgrade_drops_fk_index_and_column_from_recommendations() -> None:
    body = _executable_section()
    assert "drop_constraint" in body
    assert "fk_recommendations_prompt_version_id" in body
    assert (
        'drop_column("recommendations", "prompt_version_id")' in body
    )
    assert (
        'drop_index(\n        "ix_recommendations_prompt_version_id"' in body
        or 'drop_index("ix_recommendations_prompt_version_id"' in body
    )


def test_m3_9a_downgrade_does_not_drop_recommendations_table() -> None:
    body = _executable_section()
    assert 'drop_table("recommendations")' not in body
    assert 'drop_table("policy_decisions")' not in body


def test_m3_9a_downgrade_drops_all_indexes_it_creates() -> None:
    body = _executable_section()
    created = set(re.findall(r'create_index\(\s*"([^"]+)"', body))
    dropped = set(re.findall(r'drop_index\(\s*"([^"]+)"', body))
    missing = created - dropped
    assert not missing, (
        f"M3.9a downgrade missing drop_index for: {missing}"
    )
