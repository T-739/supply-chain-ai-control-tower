"""M3.8 static immutability invariants for `recommendations` and
`policy_decisions`.

Locks the M3.8 Alembic migration shape (`0006_recommendation_guards`)
and re-asserts that no service or repository in `backend_ops/app`
mutates a prior recommendation or policy decision after insert.

The matching live-DB tests (real Postgres rejecting UPDATE / DELETE)
live in `test_live_db_infra.py` under the `OPS_RUN_LIVE_DB_TESTS=1`
gate.
"""

from __future__ import annotations

import ast
import importlib
import importlib.util
import re
from pathlib import Path
from types import ModuleType

import pytest

BACKEND_OPS_ROOT = Path(__file__).resolve().parent.parent
VERSIONS_DIR = BACKEND_OPS_ROOT / "alembic" / "versions"
M3_8_FILE = VERSIONS_DIR / "0006_recommendation_guards.py"
ALEMBIC_VERSION_NUM_MAX_LENGTH = 32

REV_M3_8 = "0006_recommendation_guards"
DOWN_REV_M3_8 = "0005_recommendations"

REC_TRIGGER_FN = "prevent_recommendations_update_delete"
REC_TRIGGER = "recommendations_append_only_trigger"
POL_TRIGGER_FN = "prevent_policy_decisions_update_delete"
POL_TRIGGER = "policy_decisions_append_only_trigger"


def _load_revision_module() -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        f"backend_ops_alembic_{M3_8_FILE.stem}", M3_8_FILE
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _executable_section() -> str:
    """Return the migration source minus comments and module
    docstring, so structural checks do not match explanatory prose."""
    source = M3_8_FILE.read_text(encoding="utf-8")
    no_comments = "\n".join(
        line for line in source.splitlines() if not line.lstrip().startswith("#")
    )
    return re.sub(r'^\s*""".*?"""', "", no_comments, count=1, flags=re.DOTALL)


# --- A. Migration existence / chain ---------------------------------------


def test_m3_8_file_exists() -> None:
    assert M3_8_FILE.is_file(), f"missing M3.8 migration at {M3_8_FILE}"


def test_m3_8_module_loads_with_correct_pointers() -> None:
    module = _load_revision_module()
    assert module.revision == REV_M3_8
    assert module.down_revision == DOWN_REV_M3_8
    assert callable(module.upgrade) and callable(module.downgrade)


def test_m3_8_revision_id_fits_alembic_version_num() -> None:
    assert len(REV_M3_8) <= ALEMBIC_VERSION_NUM_MAX_LENGTH


# --- B. Recommendations trigger (static) ----------------------------------


def test_m3_8_defines_recommendations_trigger_function_name() -> None:
    module = _load_revision_module()
    assert module._REC_TRIGGER_FUNCTION_NAME == REC_TRIGGER_FN


def test_m3_8_defines_recommendations_trigger_name() -> None:
    module = _load_revision_module()
    assert module._REC_TRIGGER_NAME == REC_TRIGGER


def test_m3_8_creates_before_update_or_delete_trigger_on_recommendations() -> None:
    body = _executable_section()
    # The migration uses an f-string that interpolates the trigger
    # name constant, so the DDL appears as
    # `CREATE TRIGGER {_REC_TRIGGER_NAME} BEFORE UPDATE OR DELETE
    # ON recommendations`. Check the table-anchored half of that
    # DDL plus presence of CREATE TRIGGER above it.
    assert "CREATE TRIGGER" in body
    pattern = re.compile(
        r"BEFORE UPDATE OR DELETE\s+ON recommendations",
        re.IGNORECASE,
    )
    assert pattern.search(body), (
        "expected `BEFORE UPDATE OR DELETE ON recommendations` "
        "trigger DDL"
    )


def test_m3_8_recommendations_update_message_is_explicit() -> None:
    body = _executable_section()
    assert (
        "recommendations is append-only; UPDATE is not allowed"
        in body
    )


def test_m3_8_recommendations_delete_message_is_explicit() -> None:
    body = _executable_section()
    assert (
        "recommendations is append-only; DELETE is not allowed"
        in body
    )


def test_m3_8_recommendations_trigger_uses_p0001_sqlstate() -> None:
    body = _executable_section()
    # Both trigger functions raise with SQLSTATE P0001 (raise_exception),
    # matching the M2.10 pattern. The `USING ERRCODE = 'P0001'` clause
    # appears at least twice in the migration body — once per function.
    assert body.count("USING ERRCODE = 'P0001'") >= 2


# --- C. Policy decisions trigger (static) ---------------------------------


def test_m3_8_defines_policy_decisions_trigger_function_name() -> None:
    module = _load_revision_module()
    assert module._POL_TRIGGER_FUNCTION_NAME == POL_TRIGGER_FN


def test_m3_8_defines_policy_decisions_trigger_name() -> None:
    module = _load_revision_module()
    assert module._POL_TRIGGER_NAME == POL_TRIGGER


def test_m3_8_creates_before_update_or_delete_trigger_on_policy_decisions() -> None:
    body = _executable_section()
    assert "CREATE TRIGGER" in body
    pattern = re.compile(
        r"BEFORE UPDATE OR DELETE\s+ON policy_decisions",
        re.IGNORECASE,
    )
    assert pattern.search(body), (
        "expected `BEFORE UPDATE OR DELETE ON policy_decisions` "
        "trigger DDL"
    )


def test_m3_8_policy_decisions_update_message_is_explicit() -> None:
    body = _executable_section()
    assert (
        "policy_decisions is append-only; UPDATE is not allowed"
        in body
    )


def test_m3_8_policy_decisions_delete_message_is_explicit() -> None:
    body = _executable_section()
    assert (
        "policy_decisions is append-only; DELETE is not allowed"
        in body
    )


# --- D. Downgrade ---------------------------------------------------------


def test_m3_8_downgrade_drops_policy_decisions_trigger_and_function() -> None:
    body = _executable_section()
    # The migration uses f-strings, so the literal table-anchored
    # DROP statements appear with `{...}` placeholders. Anchor on
    # the table name + the DROP keywords.
    assert "DROP TRIGGER IF EXISTS" in body
    assert "ON policy_decisions" in body
    assert "DROP FUNCTION IF EXISTS" in body
    # And the matching constants are defined to the canonical names
    # (locked separately by the trigger-name tests above).
    module = _load_revision_module()
    assert module._POL_TRIGGER_NAME == POL_TRIGGER
    assert module._POL_TRIGGER_FUNCTION_NAME == POL_TRIGGER_FN


def test_m3_8_downgrade_drops_recommendations_trigger_and_function() -> None:
    body = _executable_section()
    assert "DROP TRIGGER IF EXISTS" in body
    assert "ON recommendations" in body
    assert "DROP FUNCTION IF EXISTS" in body
    module = _load_revision_module()
    assert module._REC_TRIGGER_NAME == REC_TRIGGER
    assert module._REC_TRIGGER_FUNCTION_NAME == REC_TRIGGER_FN


def test_m3_8_downgrade_does_not_drop_recommendations_or_policy_decisions_table() -> None:
    body = _executable_section()
    # The migration must not destroy the underlying tables on downgrade.
    assert 'drop_table("recommendations")' not in body
    assert 'drop_table("policy_decisions")' not in body
    assert "DROP TABLE recommendations" not in body.upper()
    assert "DROP TABLE POLICY_DECISIONS" not in body.upper()


# --- E. No future leakage -------------------------------------------------


@pytest.mark.parametrize(
    "forbidden",
    [
        "prompt_versions",
        "llm_call_logs",
        "action_attempts",
        "observed_outcomes",
        "evidence_exports",
        "bundles",
        "data/cases",
        "evaluation.py",
        "action_code_mapper",
        "src/event_loop_c",
        "src/session",
    ],
)
def test_m3_8_does_not_mention_forbidden_future_tokens(forbidden: str) -> None:
    body = _executable_section()
    assert forbidden not in body, (
        f"0006_recommendation_guards.py references forbidden token "
        f"{forbidden!r}; that belongs to a later milestone."
    )


def test_m3_8_does_not_create_or_alter_tables() -> None:
    body = _executable_section()
    for token in (
        "create_table",
        "drop_table",
        "add_column",
        "drop_column",
        "alter_column",
    ):
        assert token not in body, (
            f"M3.8 must not modify table structure; references {token!r}"
        )


def test_m3_8_does_not_install_human_decisions_trigger() -> None:
    body = _executable_section()
    # M3.8 explicitly defers `human_decisions` hardening per §6.
    assert "human_decisions" not in body, (
        "M3.8 must not touch human_decisions; that is a later slice"
    )


def test_m3_8_does_not_drop_or_replace_audit_logs_trigger() -> None:
    """The M2.10 audit_logs trigger must remain intact. M3.8 must
    not reference, drop, or replace it.
    """
    body = _executable_section()
    forbidden = (
        "audit_logs",
        "audit_logs_append_only_trigger",
        "prevent_audit_logs_update_delete",
    )
    for token in forbidden:
        assert token not in body, (
            f"M3.8 must not touch {token!r}; M2.10 still owns it."
        )


def test_m3_8_does_not_import_forbidden_top_levels() -> None:
    forbidden_tops = {
        "data",
        "evaluation",
        "src",
        "scripts",
        "tools",
        "backend",
        "action_code_mapper",
    }
    tree = ast.parse(M3_8_FILE.read_text(encoding="utf-8"))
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


# --- Service / repository immutability invariants -------------------------


def _public_function_names(module_name: str) -> set[str]:
    mod = importlib.import_module(module_name)
    src = open(mod.__file__, encoding="utf-8").read()
    tree = ast.parse(src)
    names: set[str] = set()
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if not node.name.startswith("_"):
                names.add(node.name)
    return names


_M3_REPO_MODULES = (
    "backend_ops.app.repositories.recommendations",
    "backend_ops.app.repositories.policy_decisions",
)
_FORBIDDEN_VERBS = (
    "update",
    "delete",
    "remove",
    "drop",
    "patch",
    "set",
    "mutate",
)


@pytest.mark.parametrize("module_name", _M3_REPO_MODULES)
def test_m3_repos_have_no_update_or_delete_methods(module_name: str) -> None:
    names = _public_function_names(module_name)
    leaked = sorted(
        n for n in names
        if any(
            n.lower().startswith(v) or n.lower() == v
            for v in _FORBIDDEN_VERBS
        )
    )
    assert not leaked, (
        f"{module_name} must remain insert/read-only; saw mutator "
        f"names: {leaked}"
    )


def test_recommendation_service_does_not_assign_to_existing_recommendation() -> None:
    """AST scan: `run_stockout_recommendation` must never assign to
    any attribute of an already-existing `Recommendation` /
    `PolicyDecision` row. The service constructs *fresh* rows and
    `add()`s them; an in-place assignment would silently bypass the
    M3.8 immutability contract before the trigger has a chance to
    fire.
    """
    svc_path = (
        BACKEND_OPS_ROOT / "app" / "services" / "recommendations.py"
    )
    tree = ast.parse(svc_path.read_text(encoding="utf-8"))
    fn = next(
        (
            node
            for node in ast.walk(tree)
            if isinstance(node, ast.FunctionDef)
            and node.name == "run_stockout_recommendation"
        ),
        None,
    )
    assert fn is not None, "run_stockout_recommendation not found"

    forbidden_target_names = {
        "recommendation",
        "policy_decision",
        "prior_recommendation",
        "prior_policy_decision",
    }
    for node in ast.walk(fn):
        targets: list[ast.AST] = []
        if isinstance(node, ast.Assign):
            targets = list(node.targets)
        elif isinstance(node, ast.AugAssign):
            targets = [node.target]
        for target in targets:
            # Disallow `recommendation.<attr> = ...` etc. The service
            # constructs new objects and assigns *whole rows* to local
            # names — those use ast.Name targets, not ast.Attribute.
            if (
                isinstance(target, ast.Attribute)
                and isinstance(target.value, ast.Name)
                and target.value.id in forbidden_target_names
            ):
                raise AssertionError(
                    "run_stockout_recommendation assigns to "
                    f"{target.value.id}.{target.attr} at "
                    f"line {target.lineno}; the service must not "
                    "mutate prior recommendations / policy decisions."
                )


def test_audit_logs_trigger_invariant_still_in_place() -> None:
    """M3.8 must not weaken the M2.10 audit_logs trigger guard. The
    static check from `test_product_invariants_m2.py` is re-imported
    here just to make this slice self-contained.
    """
    m2_10_file = VERSIONS_DIR / "0004_audit_logs_append_only.py"
    body = m2_10_file.read_text(encoding="utf-8")
    for marker in (
        "audit_logs",
        "BEFORE UPDATE OR DELETE",
        "RAISE EXCEPTION",
        "CREATE TRIGGER",
        "DROP TRIGGER",
    ):
        assert marker in body, (
            f"M2.10 audit_logs trigger missing {marker!r} — M3.8 "
            "must not weaken it."
        )
