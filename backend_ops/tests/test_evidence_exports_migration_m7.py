"""M7.3a `evidence_exports` Alembic migration tests.

Static checks against the `0013_evidence_exports.py` migration
file. No live DB. The runtime upgrade behavior is exercised
by the existing `test_alembic_revisions.py` chain test plus
the gated live-DB infrastructure under `test_live_db_infra.py`.
"""

from __future__ import annotations

import importlib.util
import re
from pathlib import Path
from types import ModuleType

from alembic.config import Config
from alembic.script import ScriptDirectory

BACKEND_OPS_ROOT = Path(__file__).resolve().parent.parent
ALEMBIC_INI = BACKEND_OPS_ROOT / "alembic.ini"
VERSIONS_DIR = BACKEND_OPS_ROOT / "alembic" / "versions"

REV_AUDIT_LOG_SCOPE_GEN = "0012_audit_log_scope_gen"
REV_EVIDENCE_EXPORTS = "0013_evidence_exports"
ALEMBIC_VERSION_NUM_MAX_LENGTH = 32


def _script_dir() -> ScriptDirectory:
    return ScriptDirectory.from_config(Config(str(ALEMBIC_INI)))


def _load_revision_module(file_name: str) -> ModuleType:
    path = VERSIONS_DIR / file_name
    spec = importlib.util.spec_from_file_location(
        f"backend_ops_alembic_{path.stem}", path
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _executable_section(file_name: str) -> str:
    source = (VERSIONS_DIR / file_name).read_text(encoding="utf-8")
    no_comments = "\n".join(
        line for line in source.splitlines()
        if not line.lstrip().startswith("#")
    )
    return re.sub(
        r'^\s*""".*?"""', "", no_comments, count=1, flags=re.DOTALL
    )


# --- 1. File exists and pointers are correct -----------------------------


def test_revision_file_exists() -> None:
    assert (VERSIONS_DIR / "0013_evidence_exports.py").is_file()


def test_revision_module_loads_with_correct_pointers() -> None:
    module = _load_revision_module("0013_evidence_exports.py")
    assert module.revision == REV_EVIDENCE_EXPORTS
    assert module.down_revision == REV_AUDIT_LOG_SCOPE_GEN
    assert callable(module.upgrade) and callable(module.downgrade)


def test_revision_id_fits_alembic_version_num() -> None:
    assert (
        len(REV_EVIDENCE_EXPORTS) <= ALEMBIC_VERSION_NUM_MAX_LENGTH
    ), len(REV_EVIDENCE_EXPORTS)


# --- 2. ScriptDirectory chain integration -------------------------------


def test_alembic_head_is_evidence_exports() -> None:
    heads = list(_script_dir().get_heads())
    assert heads == [REV_EVIDENCE_EXPORTS], heads


def test_walk_revisions_includes_evidence_exports_at_top() -> None:
    chain_top_down = [r.revision for r in _script_dir().walk_revisions()]
    assert chain_top_down[0] == REV_EVIDENCE_EXPORTS
    assert chain_top_down[1] == REV_AUDIT_LOG_SCOPE_GEN


# --- 3. Upgrade creates only the new table ------------------------------


def test_upgrade_creates_only_evidence_exports() -> None:
    body = _executable_section("0013_evidence_exports.py")
    created = set(re.findall(r'create_table\(\s*"([^"]+)"', body))
    assert created == {"evidence_exports"}, created


def test_upgrade_creates_two_named_indexes() -> None:
    body = _executable_section("0013_evidence_exports.py")
    indexes = set(re.findall(r'create_index\(\s*"([^"]+)"', body))
    assert indexes == {
        "ix_evidence_exports_incident_id",
        "ix_evidence_exports_incident_created_at",
    }, indexes


def test_upgrade_declares_named_fk_with_restrict() -> None:
    body = _executable_section("0013_evidence_exports.py")
    assert "fk_evidence_exports_incident_id" in body
    assert 'ondelete="RESTRICT"' in body or "ondelete='RESTRICT'" in body
    assert 'ondelete="CASCADE"' not in body
    assert "ondelete='CASCADE'" not in body


def test_upgrade_declares_named_unique_on_bundle_id() -> None:
    body = _executable_section("0013_evidence_exports.py")
    assert "uq_evidence_exports_bundle_id" in body
    assert "UniqueConstraint" in body


def test_upgrade_declares_named_check_for_export_status() -> None:
    body = _executable_section("0013_evidence_exports.py")
    assert "ck_evidence_exports_export_status" in body
    assert "SUCCEEDED" in body
    assert "FAILED" in body


def test_upgrade_does_not_reference_other_tables() -> None:
    body = _executable_section("0013_evidence_exports.py")
    forbidden = (
        "audit_logs",  # M7.3b appends the audit row, not this slice
        "policy_decisions",
        "human_decisions",
        "action_attempts",
        "observed_outcomes",
        "recommendations",
        "supply_networks",
        "events",
    )
    for token in forbidden:
        assert (
            f'create_table("{token}"' not in body
            and f"create_table('{token}'" not in body
        ), token


# --- 4. Downgrade drops the table and indexes ---------------------------


def test_downgrade_drops_evidence_exports() -> None:
    body = _executable_section("0013_evidence_exports.py")
    dropped_tables = set(re.findall(r'drop_table\(\s*"([^"]+)"', body))
    assert "evidence_exports" in dropped_tables, dropped_tables
    dropped_indexes = set(
        re.findall(r'drop_index\(\s*"([^"]+)"', body)
    )
    assert dropped_indexes == {
        "ix_evidence_exports_incident_id",
        "ix_evidence_exports_incident_created_at",
    }, dropped_indexes


# --- 5. No service / route / collector / writer references --------------


def test_revision_does_not_orchestrate_collector_or_writer() -> None:
    body = _executable_section("0013_evidence_exports.py")
    forbidden = (
        "collect_single_incident_evidence_snapshot",
        "write_single_incident_evidence_bundle",
        "EvidenceBundleWriteResult",
        "POST",
        "fastapi",
        "Router",
    )
    for token in forbidden:
        assert token not in body, token


# --- 6. Did not touch any earlier migration -----------------------------


def test_earlier_migration_files_unchanged_set() -> None:
    """Sanity: no other migration file got renamed or lost."""
    expected = {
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
    }
    actual = {
        path.name
        for path in VERSIONS_DIR.glob("*.py")
        if path.is_file()
    }
    assert actual == expected, actual.symmetric_difference(expected)
