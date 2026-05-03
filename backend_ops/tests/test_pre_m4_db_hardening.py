"""Pre-M4 hardening migration static + invariant tests.

Locks the shape of `0009_pre_m4_guards`:

A. Migration shape (file exists, revision id, chain pointer, no
   table / column DDL).
B. `human_decisions` trigger (function + trigger names, BEFORE
   UPDATE OR DELETE on the right table, explicit messages,
   downgrade drops).
C. `prompt_versions` trigger — same shape.
D. `llm_call_logs` trigger — same shape.
E. `policy_decisions.reason_code` CHECK (closed five-value
   vocabulary, model + migration both declare it, downgrade
   drops).
F. No future-milestone leakage / no provider SDK / no L1 / Path
   B-C reference / no prompt-text / secret tokens.
G. Existing M2.10 / M3.8 triggers are not dropped or replaced.

The matching live-DB tests (real Postgres rejecting UPDATE / DELETE
on the three tables and rejecting an invalid reason_code via the
CHECK) live in `test_live_db_infra.py` under the
`OPS_RUN_LIVE_DB_TESTS=1` gate.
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
M_PRE_M4_FILE = VERSIONS_DIR / "0009_pre_m4_guards.py"

ALEMBIC_VERSION_NUM_MAX_LENGTH = 32

REV_PRE_M4 = "0009_pre_m4_guards"
DOWN_REV_PRE_M4 = "0008_llm_call_logs"

HD_TRIGGER_FN = "prevent_human_decisions_update_delete"
HD_TRIGGER = "human_decisions_append_only_trigger"
PV_TRIGGER_FN = "prevent_prompt_versions_update_delete"
PV_TRIGGER = "prompt_versions_append_only_trigger"
LL_TRIGGER_FN = "prevent_llm_call_logs_update_delete"
LL_TRIGGER = "llm_call_logs_append_only_trigger"

REASON_CODE_CHECK = "ck_policy_decisions_reason_code"
ALLOWED_REASON_CODES = (
    "HIGH_SEVERITY",
    "SLA_RISK",
    "COST_RISK",
    "NO_FEASIBLE_ACTION",
    "WITHIN_AUTO_THRESHOLD",
)


def _load_revision_module() -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        f"backend_ops_alembic_{M_PRE_M4_FILE.stem}", M_PRE_M4_FILE
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _executable_section() -> str:
    """Return the migration source minus comments and module
    docstring, so structural checks do not match explanatory prose."""
    source = M_PRE_M4_FILE.read_text(encoding="utf-8")
    no_comments = "\n".join(
        line for line in source.splitlines() if not line.lstrip().startswith("#")
    )
    return re.sub(r'^\s*""".*?"""', "", no_comments, count=1, flags=re.DOTALL)


# --- A. Migration shape --------------------------------------------------


def test_pre_m4_file_exists() -> None:
    assert M_PRE_M4_FILE.is_file()


def test_pre_m4_module_loads_with_correct_pointers() -> None:
    module = _load_revision_module()
    assert module.revision == REV_PRE_M4
    assert module.down_revision == DOWN_REV_PRE_M4
    assert callable(module.upgrade) and callable(module.downgrade)


def test_pre_m4_revision_id_fits_alembic_version_num() -> None:
    assert len(REV_PRE_M4) <= ALEMBIC_VERSION_NUM_MAX_LENGTH


def test_pre_m4_does_not_create_or_alter_tables() -> None:
    body = _executable_section()
    for token in (
        "create_table",
        "drop_table",
        "add_column",
        "drop_column",
        "alter_column",
    ):
        assert token not in body, (
            f"Pre-M4 hardening must not modify table structure; "
            f"references {token!r}"
        )


# --- B/C/D. Three trigger blocks ----------------------------------------


@pytest.mark.parametrize(
    "table,trigger_fn,trigger_name",
    [
        ("human_decisions", HD_TRIGGER_FN, HD_TRIGGER),
        ("prompt_versions", PV_TRIGGER_FN, PV_TRIGGER),
        ("llm_call_logs", LL_TRIGGER_FN, LL_TRIGGER),
    ],
)
def test_pre_m4_trigger_function_and_trigger_name_constants_match(
    table: str, trigger_fn: str, trigger_name: str
) -> None:
    """Each trigger function name and trigger name are exposed at
    module level. The `BEFORE UPDATE OR DELETE ON <table>` DDL
    appears in the migration via a single template (locked by
    `test_pre_m4_creates_before_update_or_delete_trigger_template`
    below) plus three per-table helper invocations (locked by
    `test_pre_m4_helper_invoked_for_each_table`).
    """
    module = _load_revision_module()
    assert trigger_fn in {
        module._HD_TRIGGER_FUNCTION_NAME,
        module._PV_TRIGGER_FUNCTION_NAME,
        module._LL_TRIGGER_FUNCTION_NAME,
    }
    assert trigger_name in {
        module._HD_TRIGGER_NAME,
        module._PV_TRIGGER_NAME,
        module._LL_TRIGGER_NAME,
    }


def test_pre_m4_creates_before_update_or_delete_trigger_template() -> None:
    """The shared trigger DDL template uses `{table}` so the
    rendered DDL becomes e.g. `BEFORE UPDATE OR DELETE ON
    human_decisions` for each table. The literal template is what
    appears in the source.
    """
    body = _executable_section()
    pattern = re.compile(
        r"BEFORE UPDATE OR DELETE\s+ON \{table\}",
    )
    assert pattern.search(body), (
        "expected `BEFORE UPDATE OR DELETE ON {table}` template"
    )
    # And `CREATE TRIGGER {trigger_name}` shows up in the same
    # template.
    assert "CREATE TRIGGER {trigger_name}" in body


def test_pre_m4_emits_explicit_update_and_delete_messages_via_template() -> None:
    """The migration uses a single helper that builds the SQL via
    an f-string template `'{table} is append-only; UPDATE is not
    allowed'` per table. The template literal appears in the
    source; the rendered messages (`human_decisions is
    append-only; UPDATE is not allowed`, etc.) are exercised by
    the live trigger tests.
    """
    body = _executable_section()
    assert "{table} is append-only; UPDATE is not allowed" in body
    assert "{table} is append-only; DELETE is not allowed" in body


@pytest.mark.parametrize(
    "table",
    ["human_decisions", "prompt_versions", "llm_call_logs"],
)
def test_pre_m4_helper_invoked_for_each_table(table: str) -> None:
    """Each table is named in the migration body in a `table=`
    keyword argument to the trigger-builder helper. Combined with
    the template assertion above this confirms the rendered message
    will read e.g. `human_decisions is append-only; UPDATE is not
    allowed`.
    """
    body = _executable_section()
    pattern = re.compile(
        r'_make_append_only_trigger_sql\([^)]*table=[\'\"]'
        + re.escape(table)
        + r'[\'\"]',
        re.DOTALL,
    )
    assert pattern.search(body), (
        f"expected `_make_append_only_trigger_sql(table={table!r}, ...)`"
    )


def test_pre_m4_uses_p0001_sqlstate_in_template() -> None:
    """The template raises with SQLSTATE P0001 (raise_exception),
    matching M2.10 / M3.8. One template, used for all three tables;
    the `USING ERRCODE = 'P0001'` clause appears twice in the
    template body (once for UPDATE, once for DELETE).
    """
    body = _executable_section()
    assert body.count("USING ERRCODE = 'P0001'") >= 2


@pytest.mark.parametrize(
    "table,trigger_fn,trigger_name",
    [
        ("human_decisions", HD_TRIGGER_FN, HD_TRIGGER),
        ("prompt_versions", PV_TRIGGER_FN, PV_TRIGGER),
        ("llm_call_logs", LL_TRIGGER_FN, LL_TRIGGER),
    ],
)
def test_pre_m4_downgrade_drops_each_trigger_and_function(
    table: str, trigger_fn: str, trigger_name: str
) -> None:
    body = _executable_section()
    assert "DROP TRIGGER IF EXISTS" in body
    assert f"ON {table}" in body
    assert "DROP FUNCTION IF EXISTS" in body
    # Constants are exposed at module level — assert their values
    # match the expected names.
    module = _load_revision_module()
    actual_trigger_fn = {
        "human_decisions": module._HD_TRIGGER_FUNCTION_NAME,
        "prompt_versions": module._PV_TRIGGER_FUNCTION_NAME,
        "llm_call_logs": module._LL_TRIGGER_FUNCTION_NAME,
    }[table]
    actual_trigger_name = {
        "human_decisions": module._HD_TRIGGER_NAME,
        "prompt_versions": module._PV_TRIGGER_NAME,
        "llm_call_logs": module._LL_TRIGGER_NAME,
    }[table]
    assert actual_trigger_fn == trigger_fn
    assert actual_trigger_name == trigger_name


# --- E. policy_decisions.reason_code CHECK ------------------------------


def test_pre_m4_creates_reason_code_check_constraint() -> None:
    body = _executable_section()
    assert REASON_CODE_CHECK in body
    assert "create_check_constraint" in body
    # Closed vocabulary tuple is at module level.
    module = _load_revision_module()
    assert tuple(module._POLICY_REASON_CODES) == ALLOWED_REASON_CODES


def test_pre_m4_reason_code_check_lists_exactly_five_values() -> None:
    """The closed reason-code vocabulary lives in the module-level
    `_POLICY_REASON_CODES` tuple; the values are passed through
    `_in_clause` at upgrade time. Asserting the tuple keeps drift
    from creeping in via either the migration or a future
    re-ordering.
    """
    module = _load_revision_module()
    assert tuple(module._POLICY_REASON_CODES) == ALLOWED_REASON_CODES
    body = _executable_section()
    # Each Python literal value (double-quoted) must appear in the
    # tuple definition.
    for v in ALLOWED_REASON_CODES:
        assert f'"{v}"' in body, v
    # No bogus reason codes leaked anywhere in the source.
    for forbidden in ("AUTO_OK", "BYPASS_REASON", "DEFER", "OK_NOW"):
        assert forbidden not in body, forbidden


def test_pre_m4_downgrade_drops_reason_code_check() -> None:
    body = _executable_section()
    # The migration calls `op.drop_constraint(_REASON_CODE_CHECK_NAME,
    # "policy_decisions", type_="check")`. Match on the constant
    # reference + the table + the type discriminator.
    assert "_REASON_CODE_CHECK_NAME" in body
    pattern = re.compile(
        r'drop_constraint\(\s*_REASON_CODE_CHECK_NAME\s*,\s*'
        r'[\'\"]policy_decisions[\'\"]\s*,\s*type_=[\'\"]check[\'\"]'
    )
    assert pattern.search(body), (
        "downgrade must call op.drop_constraint(_REASON_CODE_CHECK_NAME"
        ", 'policy_decisions', type_='check')"
    )
    # And the constant resolves to the canonical name.
    module = _load_revision_module()
    assert module._REASON_CODE_CHECK_NAME == REASON_CODE_CHECK


def test_policy_decision_model_carries_reason_code_check() -> None:
    """SQLAlchemy `Base.metadata` must declare the same CHECK so a
    fresh `metadata.create_all(engine)` (e.g. test fixtures that
    bypass Alembic) still applies the closed vocabulary."""
    from sqlalchemy import CheckConstraint

    from backend_ops.app import models  # noqa: F401  registers metadata
    from backend_ops.app.db.base import Base

    table = Base.metadata.tables["policy_decisions"]
    checks = {
        c.name: c
        for c in table.constraints
        if isinstance(c, CheckConstraint) and c.name is not None
    }
    assert REASON_CODE_CHECK in checks, sorted(checks)
    sql = str(checks[REASON_CODE_CHECK].sqltext)
    for v in ALLOWED_REASON_CODES:
        assert f"'{v}'" in sql, v


# --- F. No future leakage -----------------------------------------------


@pytest.mark.parametrize(
    "forbidden",
    [
        # Future tables / endpoints
        "action_attempts",
        "observed_outcomes",
        "evidence_exports",
        "export-bundle",
        "frontend_ops",
        "networks",
        "inventory",
        "carriers",
        "warehouses",
        # Provider SDKs / prompt body / secrets
        "openai",
        "anthropic",
        "prompt_text",
        "rendered_prompt",
        "response_text",
        "api_key",
        "credentials",
        # L1 / Path B-C / bundles
        "data/cases",
        "evaluation.py",
        "action_code_mapper",
        "src/event_loop_c",
        "src/session",
        "bundles",
    ],
)
def test_pre_m4_does_not_mention_forbidden_tokens(forbidden: str) -> None:
    body = _executable_section()
    assert forbidden not in body, (
        f"0009_pre_m4_guards.py references forbidden token "
        f"{forbidden!r}"
    )


def test_pre_m4_does_not_import_forbidden_top_levels() -> None:
    forbidden_tops = {
        "data",
        "evaluation",
        "src",
        "scripts",
        "tools",
        "backend",
        "action_code_mapper",
        "openai",
        "anthropic",
    }
    tree = ast.parse(M_PRE_M4_FILE.read_text(encoding="utf-8"))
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


# --- G. Existing trigger preservation ----------------------------------


def test_pre_m4_does_not_drop_or_replace_audit_logs_trigger() -> None:
    body = _executable_section()
    for token in (
        "audit_logs_append_only_trigger",
        "prevent_audit_logs_update_delete",
    ):
        assert token not in body
    # Defensive: must not even mention `audit_logs` (which would
    # normally show up only if a future change tried to fold the
    # M2.10 trigger into this file).
    assert "audit_logs" not in body


def test_pre_m4_does_not_drop_or_replace_recommendations_trigger() -> None:
    body = _executable_section()
    for token in (
        "recommendations_append_only_trigger",
        "prevent_recommendations_update_delete",
    ):
        assert token not in body
    # `recommendations` itself must not appear — the only references
    # in M3 hardening migrations are the M3.8 trigger that this file
    # must not touch.
    assert "recommendations" not in body


def test_pre_m4_does_not_drop_or_replace_policy_decisions_trigger() -> None:
    body = _executable_section()
    for token in (
        "policy_decisions_append_only_trigger",
        "prevent_policy_decisions_update_delete",
    ):
        assert token not in body
    # `policy_decisions` may legitimately appear here for the
    # reason_code CHECK addition. We allow that mention but forbid
    # any DROP/CREATE TRIGGER targeting it.
    pattern = re.compile(
        r"(CREATE|DROP)\s+TRIGGER[^;]*ON\s+policy_decisions",
        re.IGNORECASE,
    )
    assert not pattern.search(body), (
        "Pre-M4 hardening must not touch the M3.8 "
        "policy_decisions_append_only_trigger"
    )
