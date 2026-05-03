"""M3.2 Alembic migration tests for `0005_recommendations`.

Static checks against the migration source. No live DB. The
chain-level checks (head pointer, down_revision wiring) live in
`test_alembic_revisions.py`; this file focuses on the *contents* of
the M3.2 revision specifically.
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
M3_2_FILE = VERSIONS_DIR / "0005_recommendations.py"

ALEMBIC_VERSION_NUM_MAX_LENGTH = 32

REV_M3_2 = "0005_recommendations"
DOWN_REV_M3_2 = "0004_audit_logs_append_only"

M3_2_TABLES = {"recommendations", "policy_decisions"}

M3_2_FORBIDDEN_TABLES = {
    # M3.9 / M3.10
    "prompt_versions",
    "llm_call_logs",
    # M5
    "action_attempts",
    "observed_outcomes",
    # M6 / M7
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


def _load_revision_module() -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        f"backend_ops_alembic_{M3_2_FILE.stem}", M3_2_FILE
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _executable_section() -> str:
    """Return the migration source minus comments and module
    docstring, so structural checks do not match explanatory prose."""
    source = M3_2_FILE.read_text(encoding="utf-8")
    no_comments = "\n".join(
        line for line in source.splitlines() if not line.lstrip().startswith("#")
    )
    return re.sub(r'^\s*""".*?"""', "", no_comments, count=1, flags=re.DOTALL)


# --- File presence + module metadata ---------------------------------------


def test_m3_2_file_exists() -> None:
    assert M3_2_FILE.is_file(), f"missing M3.2 migration at {M3_2_FILE}"


def test_m3_2_module_loads_with_correct_pointers() -> None:
    module = _load_revision_module()
    assert module.revision == REV_M3_2
    assert module.down_revision == DOWN_REV_M3_2
    assert callable(module.upgrade) and callable(module.downgrade)


def test_m3_2_revision_id_fits_alembic_version_num() -> None:
    assert len(REV_M3_2) <= ALEMBIC_VERSION_NUM_MAX_LENGTH, (
        f"revision id {REV_M3_2!r} is {len(REV_M3_2)} chars; the "
        "Postgres alembic_version.version_num column is VARCHAR(32). "
        "Pick a shorter slug."
    )


# --- Table content ---------------------------------------------------------


def test_m3_2_creates_exactly_the_two_m3_tables() -> None:
    body = _executable_section()
    created = set(re.findall(r'create_table\(\s*"([^"]+)"', body))
    assert created == M3_2_TABLES, (
        f"M3.2 must create only {M3_2_TABLES}; created {created}"
    )


@pytest.mark.parametrize("forbidden", sorted(M3_2_FORBIDDEN_TABLES))
def test_m3_2_does_not_mention_future_tables(forbidden: str) -> None:
    body = _executable_section()
    assert forbidden not in body, (
        f"0005_recommendations.py references future table {forbidden!r}; "
        "that table belongs in a later milestone."
    )


def test_m3_2_creates_no_unexpected_indexes() -> None:
    """Indexes are documented in the contract: incident_id and
    created_at on recommendations; incident_id and route on
    policy_decisions. The unique constraint on
    `policy_decisions.recommendation_id` already produces a Postgres
    index implicitly, so no separate `create_index` for it should
    appear.
    """
    body = _executable_section()
    indexes = set(re.findall(r'create_index\(\s*"([^"]+)"', body))
    expected = {
        "ix_recommendations_incident_id",
        "ix_recommendations_created_at",
        "ix_policy_decisions_incident_id",
        "ix_policy_decisions_route",
    }
    assert indexes == expected, (
        f"M3.2 indexes mismatch. Got {indexes}; expected {expected}."
    )


# --- FK / CHECK / UNIQUE invariants ---------------------------------------


def test_m3_2_does_not_use_cascade_delete() -> None:
    body = _executable_section()
    assert (
        'ondelete="CASCADE"' not in body
        and "ondelete='CASCADE'" not in body
    ), (
        "M3.2 must not use ON DELETE CASCADE; recommendations and "
        "policy_decisions are operational evidence and must not be "
        "silently deleted by an incident drop."
    )


@pytest.mark.parametrize(
    "fk_constraint_name",
    [
        "fk_recommendations_incident_id",
        "fk_policy_decisions_incident_id",
        "fk_policy_decisions_recommendation_id",
    ],
)
def test_m3_2_named_fks_use_restrict(fk_constraint_name: str) -> None:
    body = _executable_section()
    pattern = re.compile(
        r"ForeignKeyConstraint\([^)]*name=\""
        + re.escape(fk_constraint_name)
        + r"\"[^)]*\)",
        re.DOTALL,
    )
    matches = pattern.findall(body)
    assert matches, (
        f"could not locate ForeignKeyConstraint named "
        f"{fk_constraint_name!r} in 0005_recommendations.py"
    )
    for block in matches:
        assert (
            'ondelete="RESTRICT"' in block
            or "ondelete='RESTRICT'" in block
        ), (
            f"{fk_constraint_name} must use ondelete=RESTRICT; "
            f"saw block:\n{block}"
        )


def test_m3_2_unique_constraint_on_recommendation_id() -> None:
    body = _executable_section()
    # The migration must register a UniqueConstraint whose only
    # column is `recommendation_id`. The named form below is what
    # the M3.2 model emits.
    assert "uq_policy_decisions_recommendation_id" in body, (
        "M3.2 must declare uq_policy_decisions_recommendation_id "
        "(one policy decision per recommendation)."
    )
    pattern = re.compile(
        r"UniqueConstraint\(\s*\"recommendation_id\"\s*,\s*"
        r"name=\"uq_policy_decisions_recommendation_id\"",
    )
    assert pattern.search(body), (
        "expected UniqueConstraint(\"recommendation_id\", "
        "name=\"uq_policy_decisions_recommendation_id\") in M3.2; saw "
        "the name but not the constraint shape — check the migration."
    )


def test_m3_2_route_check_uses_closed_two_value_vocabulary() -> None:
    """The migration builds the route CHECK from a module-level
    `_POLICY_ROUTES` tuple. Assert (a) that tuple is exactly the M3.1a
    pair and (b) the named CheckConstraint exists in the upgrade body.
    Combined, these prevent both vocabulary drift and a missing
    constraint.
    """
    module = _load_revision_module()
    assert tuple(module._POLICY_ROUTES) == ("AUTO_EXECUTE", "HUMAN_REQUIRED"), (
        f"_POLICY_ROUTES drift: {module._POLICY_ROUTES!r}"
    )
    body = _executable_section()
    assert 'name="ck_policy_decisions_route"' in body, (
        "ck_policy_decisions_route CHECK constraint missing from M3.2"
    )


def test_m3_2_risk_check_uses_closed_three_value_vocabulary() -> None:
    module = _load_revision_module()
    assert tuple(module._RISK_LEVELS) == ("LOW", "MEDIUM", "HIGH"), (
        f"_RISK_LEVELS drift: {module._RISK_LEVELS!r}"
    )
    body = _executable_section()
    assert 'name="ck_policy_decisions_risk_level"' in body, (
        "ck_policy_decisions_risk_level CHECK constraint missing from M3.2"
    )


def test_m3_2_does_not_constrain_reason_code() -> None:
    body = _executable_section()
    # Closed reason-code vocabulary is owned by M3.5; the M3.2
    # migration must not smuggle it in.
    assert "ck_policy_decisions_reason_code" not in body, (
        "M3.2 must not add a CHECK on reason_code; that vocabulary "
        "is owned by M3.5 (policy gate)."
    )


# --- Downgrade ordering ----------------------------------------------------


def test_m3_2_downgrade_drops_policy_decisions_before_recommendations() -> None:
    body = _executable_section()
    pol_idx = body.find('drop_table("policy_decisions")')
    rec_idx = body.find('drop_table("recommendations")')
    assert pol_idx != -1, "M3.2 downgrade must drop policy_decisions"
    assert rec_idx != -1, "M3.2 downgrade must drop recommendations"
    assert pol_idx < rec_idx, (
        "policy_decisions FKs into recommendations — drop "
        "policy_decisions first to avoid FK violation."
    )


def test_m3_2_downgrade_drops_all_indexes_it_creates() -> None:
    body = _executable_section()
    created = set(re.findall(r'create_index\(\s*"([^"]+)"', body))
    dropped = set(re.findall(r'drop_index\(\s*"([^"]+)"', body))
    missing = created - dropped
    assert not missing, (
        f"M3.2 downgrade missing drop_index for: {missing}"
    )


# --- Migration boundary check ----------------------------------------------


def _module_top_level(name: str) -> str:
    return name.split(".", 1)[0]


def test_m3_2_does_not_import_forbidden_top_levels() -> None:
    forbidden_tops = {
        "data",
        "evaluation",
        "src",
        "scripts",
        "tools",
        "backend",  # B5 BFF
        "action_code_mapper",
    }
    forbidden_full = {
        "data.cases",
        "src.evaluation",
        "src.action_code_mapper",
        "src.event_loop_c",
        "src.session",
    }
    tree = ast.parse(M3_2_FILE.read_text(encoding="utf-8"))
    offenders: list[tuple[int, str]] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                top = _module_top_level(alias.name)
                if top in forbidden_tops or alias.name in forbidden_full:
                    offenders.append((node.lineno, alias.name))
        elif isinstance(node, ast.ImportFrom):
            if node.level and node.level > 0:
                continue
            if node.module is None:
                continue
            top = _module_top_level(node.module)
            if top in forbidden_tops or node.module in forbidden_full:
                offenders.append((node.lineno, node.module))
    assert not offenders, (
        f"0005_recommendations.py imports forbidden modules: {offenders}"
    )


def test_m3_2_does_not_reference_l1_paths() -> None:
    body = _executable_section()
    for fragment in ("data/cases", "evaluation.py", "action_code_mapper"):
        assert fragment not in body, (
            f"M3.2 migration references L1 path {fragment!r}; "
            "Path P runtime must not touch L1."
        )


# --- Stays out of M2.10 territory ------------------------------------------


def test_m3_2_does_not_create_or_drop_triggers() -> None:
    """DB-level immutability for `recommendations` /
    `policy_decisions` is deferred to a later M3 hardening slice. M3.2
    must not silently install a trigger.
    """
    body = _executable_section()
    for token in ("CREATE TRIGGER", "DROP TRIGGER", "CREATE OR REPLACE FUNCTION"):
        assert token not in body, (
            f"M3.2 must not install a trigger; found {token!r}"
        )
