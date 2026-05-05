"""M1.5 / M1.6 / M2.10 / M3.2 Alembic revision tests.

Verifies the revision chain (0001 -> 0002 -> 0003 -> 0004 -> 0005),
that each new revision creates only the tables allowed for its slice,
and that no forbidden future tables are referenced. Uses Alembic's
ScriptDirectory API so a live DB is not required.
"""

from __future__ import annotations

import importlib.util
import re
from pathlib import Path
from types import ModuleType

import pytest
from alembic.config import Config
from alembic.script import ScriptDirectory

BACKEND_OPS_ROOT = Path(__file__).resolve().parent.parent
ALEMBIC_INI = BACKEND_OPS_ROOT / "alembic.ini"
VERSIONS_DIR = BACKEND_OPS_ROOT / "alembic" / "versions"

REV_BASELINE = "0001_baseline"
REV_IDENTITY = "0002_identity_tables"
REV_OPS = "0003_initial_ops_tables"
REV_AUDIT_TRIGGER = "0004_audit_logs_append_only"
REV_RECOMMENDATIONS = "0005_recommendations"
REV_RECOMMENDATION_GUARDS = "0006_recommendation_guards"
REV_PROMPT_VERSIONS = "0007_prompt_versions"
REV_LLM_CALL_LOGS = "0008_llm_call_logs"
REV_PRE_M4_GUARDS = "0009_pre_m4_guards"
REV_ACTION_OUTCOMES = "0010_action_outcomes"
REV_NETWORK_TABLES = "0011_network_tables"
# M6.2.0 — descriptive on-disk filename is
# `0012_audit_log_scope_generalization.py`; the in-file revision id
# is shortened to fit Postgres' alembic_version.version_num
# VARCHAR(32) limit.
REV_AUDIT_LOG_SCOPE_GEN = "0012_audit_log_scope_gen"
# M7.3a — `evidence_exports` persistence.
REV_EVIDENCE_EXPORTS = "0013_evidence_exports"

IDENTITY_TABLES = {"organizations", "roles", "users"}
OPS_TABLES = {"incidents", "events", "audit_logs", "human_decisions"}
RECOMMENDATION_TABLES = {"recommendations", "policy_decisions"}
ACTION_OUTCOME_TABLES = {"action_attempts", "observed_outcomes"}
NETWORK_TABLES = {
    "supply_networks",
    "suppliers",
    "warehouses",
    "carriers",
    "customer_zones",
    "inventory",
    "cost_policies",
    "sla_policies",
}

# After M6.1 the configurable-twin tables are legitimately created
# by 0011. The set below is the remaining future-only set; we keep
# the configurable-twin names in the parametrize matrix for the M5
# and earlier revisions so old migrations cannot regress and start
# referencing them.
FORBIDDEN_FUTURE_TABLES = {
    "evidence_exports",
}

# Tables that must not be referenced by any pre-M6.1 revision file.
# This reuses FORBIDDEN_FUTURE_TABLES (still-future) plus the M6.1
# tables (legitimately created in 0011 but must not appear in
# 0002–0010).
FORBIDDEN_TABLES_FOR_PRE_M6_1_REVISIONS = (
    FORBIDDEN_FUTURE_TABLES | NETWORK_TABLES
)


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
    """Return the source of a revision file with comments and the
    module docstring stripped, so structural checks do not match
    explanatory prose."""
    source = (VERSIONS_DIR / file_name).read_text(encoding="utf-8")
    no_comments = "\n".join(
        line for line in source.splitlines() if not line.lstrip().startswith("#")
    )
    return re.sub(r'^\s*""".*?"""', "", no_comments, count=1, flags=re.DOTALL)


# ---------------------------------------------------------------------------
# Chain
# ---------------------------------------------------------------------------


# Postgres' default `alembic_version.version_num` column is
# VARCHAR(32). Any revision id longer than 32 characters fails
# `alembic upgrade head` with
# `value too long for type character varying(32)`. Locking the
# limit here prevents the failure mode from recurring.
ALEMBIC_VERSION_NUM_MAX_LENGTH = 32


def test_alembic_heads_reports_evidence_exports_as_head() -> None:
    # After M7.3a the head is `0013_evidence_exports`. The previous
    # head (`0012_audit_log_scope_gen`) is now the immediate
    # ancestor.
    heads = list(_script_dir().get_heads())
    assert heads == [REV_EVIDENCE_EXPORTS], (
        f"unexpected heads: {heads}"
    )


def test_every_revision_id_fits_alembic_version_num() -> None:
    """Each revision id must be <= 32 chars so it fits in
    Postgres' default `alembic_version.version_num` column.
    """
    script = _script_dir()
    too_long: list[tuple[str, int]] = []
    for rev in script.walk_revisions():
        if len(rev.revision) > ALEMBIC_VERSION_NUM_MAX_LENGTH:
            too_long.append((rev.revision, len(rev.revision)))
    assert not too_long, (
        "revision id(s) exceed Postgres' VARCHAR(32) "
        f"alembic_version.version_num limit: {too_long}. "
        "`alembic upgrade head` will fail with "
        "'value too long for type character varying(32)'."
    )


def test_revision_chain_is_linear_baseline_to_evidence_exports() -> None:
    script = _script_dir()
    chain_top_down = [rev.revision for rev in script.walk_revisions()]
    # walk_revisions yields newest -> oldest by default.
    assert chain_top_down == [
        REV_EVIDENCE_EXPORTS,
        REV_AUDIT_LOG_SCOPE_GEN,
        REV_NETWORK_TABLES,
        REV_ACTION_OUTCOMES,
        REV_PRE_M4_GUARDS,
        REV_LLM_CALL_LOGS,
        REV_PROMPT_VERSIONS,
        REV_RECOMMENDATION_GUARDS,
        REV_RECOMMENDATIONS,
        REV_AUDIT_TRIGGER,
        REV_OPS,
        REV_IDENTITY,
        REV_BASELINE,
    ]


def test_each_revisions_down_revision_pointer_is_correct() -> None:
    script = _script_dir()
    rev_baseline = script.get_revision(REV_BASELINE)
    rev_identity = script.get_revision(REV_IDENTITY)
    rev_ops = script.get_revision(REV_OPS)
    rev_audit_trigger = script.get_revision(REV_AUDIT_TRIGGER)
    rev_recommendations = script.get_revision(REV_RECOMMENDATIONS)
    rev_rec_guards = script.get_revision(REV_RECOMMENDATION_GUARDS)
    rev_prompts = script.get_revision(REV_PROMPT_VERSIONS)
    rev_llm = script.get_revision(REV_LLM_CALL_LOGS)
    rev_pre_m4 = script.get_revision(REV_PRE_M4_GUARDS)
    rev_action_outcomes = script.get_revision(REV_ACTION_OUTCOMES)
    rev_network_tables = script.get_revision(REV_NETWORK_TABLES)
    rev_audit_log_scope_gen = script.get_revision(REV_AUDIT_LOG_SCOPE_GEN)
    rev_evidence_exports = script.get_revision(REV_EVIDENCE_EXPORTS)

    assert rev_baseline is not None and rev_baseline.down_revision is None
    assert rev_identity is not None and rev_identity.down_revision == REV_BASELINE
    assert rev_ops is not None and rev_ops.down_revision == REV_IDENTITY
    assert (
        rev_audit_trigger is not None
        and rev_audit_trigger.down_revision == REV_OPS
    )
    assert (
        rev_recommendations is not None
        and rev_recommendations.down_revision == REV_AUDIT_TRIGGER
    )
    assert (
        rev_rec_guards is not None
        and rev_rec_guards.down_revision == REV_RECOMMENDATIONS
    )
    assert (
        rev_prompts is not None
        and rev_prompts.down_revision == REV_RECOMMENDATION_GUARDS
    )
    assert (
        rev_llm is not None
        and rev_llm.down_revision == REV_PROMPT_VERSIONS
    )
    assert (
        rev_pre_m4 is not None
        and rev_pre_m4.down_revision == REV_LLM_CALL_LOGS
    )
    assert (
        rev_action_outcomes is not None
        and rev_action_outcomes.down_revision == REV_PRE_M4_GUARDS
    )
    assert (
        rev_network_tables is not None
        and rev_network_tables.down_revision == REV_ACTION_OUTCOMES
    )
    assert (
        rev_audit_log_scope_gen is not None
        and rev_audit_log_scope_gen.down_revision == REV_NETWORK_TABLES
    )
    assert (
        rev_evidence_exports is not None
        and rev_evidence_exports.down_revision == REV_AUDIT_LOG_SCOPE_GEN
    )


# ---------------------------------------------------------------------------
# Per-revision table content
# ---------------------------------------------------------------------------


def test_baseline_remains_empty() -> None:
    body = _executable_section("0001_baseline.py")
    for token in (
        "create_table",
        "drop_table",
        "add_column",
        "execute(",
        "create_index",
    ):
        assert token not in body, (
            f"baseline must stay empty but references {token!r}"
        )


def test_0002_creates_only_identity_tables() -> None:
    body = _executable_section("0002_identity_tables.py")
    created = set(re.findall(r'create_table\(\s*"([^"]+)"', body))
    assert created == IDENTITY_TABLES, (
        f"0002 must create only identity tables; created {created}"
    )
    # And must not touch the ops set.
    for ops in OPS_TABLES:
        assert ops not in created
    # Module loads cleanly and exposes the metadata constants.
    module = _load_revision_module("0002_identity_tables.py")
    assert module.revision == REV_IDENTITY
    assert module.down_revision == REV_BASELINE
    assert callable(module.upgrade) and callable(module.downgrade)


def test_0003_creates_only_initial_ops_tables() -> None:
    body = _executable_section("0003_initial_ops_tables.py")
    created = set(re.findall(r'create_table\(\s*"([^"]+)"', body))
    assert created == OPS_TABLES, (
        f"0003 must create only initial ops tables; created {created}"
    )
    for ident in IDENTITY_TABLES:
        assert ident not in created
    module = _load_revision_module("0003_initial_ops_tables.py")
    assert module.revision == REV_OPS
    assert module.down_revision == REV_IDENTITY
    assert callable(module.upgrade) and callable(module.downgrade)


@pytest.mark.parametrize(
    "revision_file",
    [
        "0002_identity_tables.py",
        "0003_initial_ops_tables.py",
        "0004_audit_logs_append_only.py",
        "0005_recommendations.py",
        "0006_recommendation_guards.py",
        "0007_prompt_versions.py",
        "0008_llm_call_logs.py",
        "0009_pre_m4_guards.py",
        "0010_action_outcomes.py",
    ],
)
@pytest.mark.parametrize(
    "forbidden", sorted(FORBIDDEN_TABLES_FOR_PRE_M6_1_REVISIONS)
)
def test_revisions_do_not_mention_future_tables(
    revision_file: str, forbidden: str
) -> None:
    body = _executable_section(revision_file)
    assert forbidden not in body, (
        f"{revision_file} references future table {forbidden!r}; "
        "that table belongs in a later milestone."
    )


def test_0003_downgrade_drops_all_four_initial_ops_tables() -> None:
    body = _executable_section("0003_initial_ops_tables.py")
    dropped = set(re.findall(r'drop_table\(\s*"([^"]+)"', body))
    assert OPS_TABLES <= dropped, (
        f"0003 downgrade must drop all four ops tables; dropped {dropped}"
    )


def test_0002_downgrade_drops_all_three_identity_tables() -> None:
    body = _executable_section("0002_identity_tables.py")
    dropped = set(re.findall(r'drop_table\(\s*"([^"]+)"', body))
    assert IDENTITY_TABLES <= dropped, (
        f"0002 downgrade must drop all three identity tables; dropped "
        f"{dropped}"
    )


# ---------------------------------------------------------------------------
# Append-only invariants (no CASCADE) + is_active server default
# ---------------------------------------------------------------------------


def test_0003_does_not_cascade_delete_from_incidents() -> None:
    body = _executable_section("0003_initial_ops_tables.py")
    # No FK in 0003 may use ON DELETE CASCADE — every child of the
    # incidents table is append-only operational evidence.
    assert 'ondelete="CASCADE"' not in body and "ondelete='CASCADE'" not in body, (
        "0003 must not contain ondelete=CASCADE; events / audit_logs / "
        "human_decisions must use ON DELETE RESTRICT to protect "
        "operational evidence."
    )


@pytest.mark.parametrize(
    "fk_constraint_name",
    [
        "fk_events_incident_id",
        "fk_audit_logs_incident_id",
        "fk_human_decisions_incident_id",
    ],
)
def test_0003_incident_child_fk_uses_restrict(fk_constraint_name: str) -> None:
    body = _executable_section("0003_initial_ops_tables.py")
    # Each named FK constraint must appear in a ForeignKeyConstraint(...)
    # block whose ondelete is RESTRICT. The block is the smallest
    # parenthesized region containing the constraint name.
    pattern = re.compile(
        r"ForeignKeyConstraint\([^)]*name=\""
        + re.escape(fk_constraint_name)
        + r"\"[^)]*\)",
        re.DOTALL,
    )
    matches = pattern.findall(body)
    assert matches, (
        f"could not locate ForeignKeyConstraint named {fk_constraint_name!r} "
        "in 0003_initial_ops_tables.py"
    )
    for block in matches:
        assert 'ondelete="RESTRICT"' in block or "ondelete='RESTRICT'" in block, (
            f"{fk_constraint_name} must use ondelete=RESTRICT; saw block:\n"
            f"{block}"
        )


def _extract_balanced_call_after(source: str, start_idx: int) -> str:
    """Return the substring from `start_idx` through the matching close
    paren of the first `(` at or after `start_idx`. Naive but correct
    for our well-formed migration source."""
    paren = source.find("(", start_idx)
    assert paren != -1, "no opening paren found after start_idx"
    depth = 0
    for cursor in range(paren, len(source)):
        ch = source[cursor]
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
            if depth == 0:
                return source[start_idx : cursor + 1]
    raise AssertionError("unbalanced parentheses")


# ---------------------------------------------------------------------------
# 0004 — audit_logs append-only trigger (M2.10)
# ---------------------------------------------------------------------------


def test_0004_module_loads_with_correct_pointers() -> None:
    module = _load_revision_module("0004_audit_logs_append_only.py")
    assert module.revision == REV_AUDIT_TRIGGER
    assert module.down_revision == REV_OPS
    assert callable(module.upgrade) and callable(module.downgrade)


def test_0004_creates_no_tables_and_no_columns() -> None:
    """The trigger revision must not touch table structure."""
    body = _executable_section("0004_audit_logs_append_only.py")
    for token in (
        "create_table",
        "drop_table",
        "add_column",
        "drop_column",
        "alter_column",
    ):
        assert token not in body, (
            f"0004 must not modify table structure; references {token!r}"
        )


def test_0004_upgrade_creates_trigger_function_and_trigger_on_audit_logs() -> None:
    body = _executable_section("0004_audit_logs_append_only.py")
    assert "audit_logs" in body, (
        "0004 must reference the audit_logs table"
    )
    assert "BEFORE UPDATE OR DELETE" in body, (
        "0004 must install a BEFORE UPDATE OR DELETE trigger"
    )
    assert "RAISE EXCEPTION" in body, (
        "0004 must raise an exception inside the trigger function"
    )
    assert "CREATE OR REPLACE FUNCTION" in body, (
        "0004 must create the trigger function"
    )
    assert "CREATE TRIGGER" in body, "0004 must create the trigger"


def test_0004_downgrade_drops_trigger_and_function() -> None:
    body = _executable_section("0004_audit_logs_append_only.py")
    assert "DROP TRIGGER" in body, (
        "0004 downgrade must drop the trigger"
    )
    assert "DROP FUNCTION" in body, (
        "0004 downgrade must drop the trigger function"
    )


def test_0004_does_not_touch_human_decisions_or_future_tables() -> None:
    """M2.10's scope is `audit_logs` only. Adding the same trigger
    pattern to `human_decisions` is a follow-up slice — this revision
    must not silently include it.
    """
    body = _executable_section("0004_audit_logs_append_only.py")
    forbidden = (
        "human_decisions",
        "recommendations",
        "policy_decisions",
        "action_attempts",
        "observed_outcomes",
    )
    for token in forbidden:
        assert token not in body, (
            f"0004 must not touch {token!r}; that belongs to a later slice"
        )


def test_0002_users_is_active_has_server_default_true() -> None:
    body = _executable_section("0002_identity_tables.py")
    # Tolerate multi-line `sa.Column(\n  "is_active", ...)` formatting.
    match = re.search(r'sa\.Column\(\s*"is_active"', body)
    assert match, (
        "could not locate the is_active sa.Column() block in "
        "0002_identity_tables.py"
    )
    block = _extract_balanced_call_after(body, match.start())
    assert "server_default" in block, (
        "0002 must add a server_default for users.is_active so DB-side "
        "inserts that omit the column still mark the user active. Saw "
        f"block:\n{block}"
    )
    assert (
        'sa.text("true")' in block
        or "sa.text('true')" in block
        or "sa.true()" in block
    ), (
        "0002 users.is_active server_default should render as TRUE; "
        f"saw block:\n{block}"
    )
