"""M3.10a Alembic migration tests for `0008_llm_call_logs`.

Static checks against the migration source. The chain-level checks
(head pointer, down_revision wiring) live in
`test_alembic_revisions.py`; this file focuses on the *contents* of
the M3.10a revision specifically.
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
M3_10A_FILE = VERSIONS_DIR / "0008_llm_call_logs.py"

ALEMBIC_VERSION_NUM_MAX_LENGTH = 32

REV_M3_10A = "0008_llm_call_logs"
DOWN_REV_M3_10A = "0007_prompt_versions"

M3_10A_NEW_TABLES = {"llm_call_logs"}

M3_10A_FORBIDDEN_TABLES = {
    "action_attempts",
    "observed_outcomes",
    "evidence_exports",
    "supply_networks",
    "suppliers",
    "warehouses",
    "carriers",
    "customer_zones",
    "inventory",
    "cost_policies",
    "sla_policies",
}

M3_10A_FORBIDDEN_TOKENS = (
    # Provider SDKs / providers
    "openai",
    "anthropic",
    "azure_openai",
    "google_genai",
    # Prompt body / response storage
    "prompt_text",
    "prompt_template",
    "rendered_prompt",
    "system_prompt",
    "user_prompt",
    "llm_response",
    "response_text",
    "completion_text",
    "chain_of_thought",
    # Secrets
    "api_key",
    "api_secret",
    "credentials",
    "auth_token",
    # L1 / Path B-C
    "data/cases",
    "evaluation.py",
    "action_code_mapper",
    "src/event_loop_c",
    "src/session",
    "bundles",
)


def _load_revision_module() -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        f"backend_ops_alembic_{M3_10A_FILE.stem}", M3_10A_FILE
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _executable_section() -> str:
    source = M3_10A_FILE.read_text(encoding="utf-8")
    no_comments = "\n".join(
        line for line in source.splitlines() if not line.lstrip().startswith("#")
    )
    return re.sub(r'^\s*""".*?"""', "", no_comments, count=1, flags=re.DOTALL)


# --- File presence + module metadata --------------------------------------


def test_m3_10a_file_exists() -> None:
    assert M3_10A_FILE.is_file(), f"missing M3.10a migration at {M3_10A_FILE}"


def test_m3_10a_module_loads_with_correct_pointers() -> None:
    module = _load_revision_module()
    assert module.revision == REV_M3_10A
    assert module.down_revision == DOWN_REV_M3_10A
    assert callable(module.upgrade) and callable(module.downgrade)


def test_m3_10a_revision_id_fits_alembic_version_num() -> None:
    assert len(REV_M3_10A) <= ALEMBIC_VERSION_NUM_MAX_LENGTH


# --- Table content --------------------------------------------------------


def test_m3_10a_creates_llm_call_logs_table() -> None:
    body = _executable_section()
    created = set(re.findall(r'create_table\(\s*"([^"]+)"', body))
    assert created == M3_10A_NEW_TABLES, (
        f"M3.10a must create only {M3_10A_NEW_TABLES}; created {created}"
    )


def test_m3_10a_adds_nullable_recommendations_llm_call_log_id() -> None:
    body = _executable_section()
    pattern = re.compile(
        r'add_column\(\s*"recommendations"\s*,\s*'
        r'sa\.Column\(\s*"llm_call_log_id"',
        re.DOTALL,
    )
    assert pattern.search(body), (
        "expected `add_column(\"recommendations\", sa.Column("
        "\"llm_call_log_id\", ...))`"
    )
    assert "nullable=True" in body


def test_m3_10a_adds_fk_from_recommendations_to_llm_call_logs() -> None:
    body = _executable_section()
    assert "fk_recommendations_llm_call_log_id" in body
    pattern = re.compile(
        r'create_foreign_key\(\s*"fk_recommendations_llm_call_log_id"\s*,\s*'
        r'"recommendations"\s*,\s*"llm_call_logs"\s*,\s*'
        r'\["llm_call_log_id"\]\s*,\s*\["id"\]',
        re.DOTALL,
    )
    assert pattern.search(body)
    assert 'ondelete="RESTRICT"' in body


def test_m3_10a_adds_fk_from_llm_call_logs_to_prompt_versions() -> None:
    body = _executable_section()
    assert "fk_llm_call_logs_prompt_version_id" in body
    pattern = re.compile(
        r'ForeignKeyConstraint\([^)]*'
        r'"fk_llm_call_logs_prompt_version_id"',
        re.DOTALL,
    )
    assert pattern.search(body)


def test_m3_10a_call_status_check_uses_closed_three_value_vocabulary() -> None:
    body = _executable_section()
    assert "ck_llm_call_logs_call_status" in body
    module = _load_revision_module()
    assert tuple(module._CALL_STATUSES) == ("RECORDED", "FAILED", "SKIPPED")


def test_m3_10a_indexes_llm_call_log_id_on_recommendations() -> None:
    body = _executable_section()
    assert "ix_recommendations_llm_call_log_id" in body


def test_m3_10a_creates_expected_indexes_on_llm_call_logs() -> None:
    body = _executable_section()
    indexes = set(re.findall(r'create_index\(\s*"([^"]+)"', body))
    expected = {
        "ix_llm_call_logs_prompt_version_id",
        "ix_llm_call_logs_model",
        "ix_llm_call_logs_call_status",
        "ix_llm_call_logs_created_at",
        "ix_recommendations_llm_call_log_id",
    }
    assert indexes == expected, (
        f"M3.10a indexes mismatch. Got {indexes}; expected {expected}."
    )


# --- Forbidden content ----------------------------------------------------


@pytest.mark.parametrize("forbidden", sorted(M3_10A_FORBIDDEN_TABLES))
def test_m3_10a_does_not_mention_future_tables(forbidden: str) -> None:
    body = _executable_section()
    assert forbidden not in body, (
        f"0008_llm_call_logs.py references future table {forbidden!r}"
    )


@pytest.mark.parametrize("forbidden", M3_10A_FORBIDDEN_TOKENS)
def test_m3_10a_does_not_reference_provider_secrets_or_l1_or_prompt_text(
    forbidden: str,
) -> None:
    body = _executable_section()
    assert forbidden not in body, (
        f"0008_llm_call_logs.py references forbidden token {forbidden!r}"
    )


def test_m3_10a_does_not_drop_or_replace_audit_logs_trigger() -> None:
    body = _executable_section()
    for token in (
        "audit_logs_append_only_trigger",
        "prevent_audit_logs_update_delete",
    ):
        assert token not in body


def test_m3_10a_does_not_drop_or_replace_recommendation_or_policy_triggers() -> None:
    body = _executable_section()
    for token in (
        "recommendations_append_only_trigger",
        "policy_decisions_append_only_trigger",
        "prevent_recommendations_update_delete",
        "prevent_policy_decisions_update_delete",
    ):
        assert token not in body


def test_m3_10a_does_not_install_new_triggers() -> None:
    body = _executable_section()
    for token in (
        "CREATE TRIGGER",
        "DROP TRIGGER",
        "CREATE OR REPLACE FUNCTION",
    ):
        assert token not in body


def test_m3_10a_does_not_seed_llm_call_log_rows() -> None:
    body = _executable_section()
    assert "INSERT INTO" not in body.upper()
    assert "bulk_insert" not in body
    assert "op.bulk_insert" not in body


def test_m3_10a_does_not_touch_prompt_versions_table() -> None:
    body = _executable_section()
    # The migration may name `prompt_versions` in the FK target, but
    # must NOT alter / drop / re-seed it.
    forbidden_ddl = (
        'create_table("prompt_versions"',
        'drop_table("prompt_versions"',
        'add_column("prompt_versions"',
        'drop_column("prompt_versions"',
        'alter_column("prompt_versions"',
    )
    for token in forbidden_ddl:
        assert token not in body


def test_m3_10a_does_not_import_forbidden_top_levels() -> None:
    forbidden_tops = {
        "data",
        "evaluation",
        "src",
        "scripts",
        "tools",
        "backend",
        "action_code_mapper",
        # Provider SDKs explicitly forbidden in this slice.
        "openai",
        "anthropic",
    }
    tree = ast.parse(M3_10A_FILE.read_text(encoding="utf-8"))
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


def test_m3_10a_downgrade_drops_llm_call_logs_table() -> None:
    body = _executable_section()
    assert 'drop_table("llm_call_logs")' in body


def test_m3_10a_downgrade_drops_fk_index_and_column_from_recommendations() -> None:
    body = _executable_section()
    assert "drop_constraint" in body
    assert "fk_recommendations_llm_call_log_id" in body
    assert (
        'drop_column("recommendations", "llm_call_log_id")' in body
    )


def test_m3_10a_downgrade_does_not_drop_prompt_versions_or_recommendations() -> None:
    body = _executable_section()
    assert 'drop_table("recommendations")' not in body
    assert 'drop_table("policy_decisions")' not in body
    assert 'drop_table("prompt_versions")' not in body


def test_m3_10a_downgrade_drops_all_indexes_it_creates() -> None:
    body = _executable_section()
    created = set(re.findall(r'create_index\(\s*"([^"]+)"', body))
    dropped = set(re.findall(r'drop_index\(\s*"([^"]+)"', body))
    missing = created - dropped
    assert not missing, (
        f"M3.10a downgrade missing drop_index for: {missing}"
    )
