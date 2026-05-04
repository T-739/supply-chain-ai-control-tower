"""M5.1a Alembic migration tests for `0010_action_outcomes`.

Static checks against the migration source — no live DB. The matching
SQLAlchemy model registry is exercised by
`test_action_outcomes_models_m5.py`.
"""

from __future__ import annotations

import importlib
import re
from pathlib import Path
from types import ModuleType

import pytest

BACKEND_OPS_ROOT = Path(__file__).resolve().parent.parent
VERSIONS_DIR = BACKEND_OPS_ROOT / "alembic" / "versions"
M5_1A_FILE = VERSIONS_DIR / "0010_action_outcomes.py"

REV_M5_1A = "0010_action_outcomes"
DOWN_REV_M5_1A = "0009_pre_m4_guards"

M5_1A_TABLES = {"action_attempts", "observed_outcomes"}

# Tables that still belong to later milestones — must NOT be touched
# by this revision.
M5_1A_FORBIDDEN_TABLES = {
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
        f"backend_ops_alembic_{M5_1A_FILE.stem}", M5_1A_FILE
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _executable_section() -> str:
    """Return the migration source minus comments and module
    docstring, so structural checks do not match explanatory prose."""
    source = M5_1A_FILE.read_text(encoding="utf-8")
    no_comments = "\n".join(
        line for line in source.splitlines() if not line.lstrip().startswith("#")
    )
    return re.sub(r'^\s*""".*?"""', "", no_comments, count=1, flags=re.DOTALL)


# --- File presence + module metadata ---------------------------------------


def test_m5_1a_file_exists() -> None:
    assert M5_1A_FILE.is_file(), f"missing M5.1a migration at {M5_1A_FILE}"


def test_m5_1a_module_metadata() -> None:
    module = _load_revision_module()
    assert module.revision == REV_M5_1A
    assert module.down_revision == DOWN_REV_M5_1A
    assert callable(module.upgrade)
    assert callable(module.downgrade)


def test_m5_1a_revision_id_fits_alembic_version_num() -> None:
    # Postgres' default `alembic_version.version_num` column is
    # VARCHAR(32). Any longer revision id fails `alembic upgrade head`.
    assert len(REV_M5_1A) <= 32


# --- Table content ---------------------------------------------------------


def test_m5_1a_creates_exactly_action_attempts_and_observed_outcomes() -> None:
    body = _executable_section()
    created = set(re.findall(r'create_table\(\s*"([^"]+)"', body))
    assert created == M5_1A_TABLES, (
        f"0010 must create exactly {M5_1A_TABLES}; created {created}"
    )


@pytest.mark.parametrize("forbidden", sorted(M5_1A_FORBIDDEN_TABLES))
def test_m5_1a_does_not_mention_future_tables(forbidden: str) -> None:
    body = _executable_section()
    assert forbidden not in body, (
        f"0010 references future-milestone table {forbidden!r}; that "
        "table belongs in a later slice."
    )


# --- Append-only / no-cascade invariants -----------------------------------


def test_m5_1a_does_not_use_cascade_delete() -> None:
    body = _executable_section()
    assert (
        'ondelete="CASCADE"' not in body
        and "ondelete='CASCADE'" not in body
    ), (
        "0010 must not use ON DELETE CASCADE; action_attempts and "
        "observed_outcomes are operational evidence and must use "
        "ON DELETE RESTRICT."
    )


@pytest.mark.parametrize(
    "fk_constraint_name",
    [
        "fk_action_attempts_incident_id",
        "fk_observed_outcomes_incident_id",
        "fk_observed_outcomes_action_attempt_id",
    ],
)
def test_m5_1a_named_fks_use_restrict(fk_constraint_name: str) -> None:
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
        f"{fk_constraint_name!r} in {M5_1A_FILE.name}"
    )
    for block in matches:
        assert (
            'ondelete="RESTRICT"' in block
            or "ondelete='RESTRICT'" in block
        ), (
            f"{fk_constraint_name} must use ondelete=RESTRICT; saw block:\n"
            f"{block}"
        )


# --- CHECK constraints -----------------------------------------------------


def test_m5_1a_has_action_type_and_status_checks_with_full_vocabulary() -> None:
    """The migration builds the action-type and status CHECKs from
    module-level tuples. Assert (a) the tuples are exactly the
    RFC §10.4 vocabularies and (b) both named CheckConstraints
    appear in the upgrade body.
    """
    module = _load_revision_module()
    assert tuple(module._ACTION_ATTEMPT_TYPES) == (
        "EXPEDITE",
        "TRANSFER",
        "COMPENSATE",
        "NO_ACTION",
    ), f"_ACTION_ATTEMPT_TYPES drift: {module._ACTION_ATTEMPT_TYPES!r}"
    assert tuple(module._ACTION_ATTEMPT_STATUSES) == (
        "PENDING",
        "EXECUTED",
        "FAILED",
        "CANCELLED",
    ), f"_ACTION_ATTEMPT_STATUSES drift: {module._ACTION_ATTEMPT_STATUSES!r}"
    body = _executable_section()
    assert 'name="ck_action_attempts_action_type"' in body, (
        "ck_action_attempts_action_type CHECK constraint missing"
    )
    assert 'name="ck_action_attempts_status"' in body, (
        "ck_action_attempts_status CHECK constraint missing"
    )


def test_m5_1a_has_non_negative_checks_on_observed_outcomes() -> None:
    body = _executable_section()
    assert "ck_observed_outcomes_cost_actual_non_negative" in body
    assert "ck_observed_outcomes_delay_hours_non_negative" in body
    assert "cost_actual >= 0" in body
    assert "delay_hours >= 0" in body


def test_m5_1a_does_not_pin_outcome_status_vocabulary() -> None:
    """The closed `outcome_status` vocabulary is deferred to M5.5
    endpoint validation. The migration must not introduce a CHECK
    on `outcome_status` (and must not name a constraint with that
    column).
    """
    body = _executable_section()
    assert "ck_observed_outcomes_outcome_status" not in body, (
        "M5.1a must not pin the outcome_status vocabulary at the DB "
        "layer; that decision belongs to M5.5."
    )


# --- Indexes ---------------------------------------------------------------


def test_m5_1a_creates_required_indexes() -> None:
    body = _executable_section()
    expected_indexes = (
        "ix_action_attempts_incident_id",
        "ix_action_attempts_status",
        "ix_observed_outcomes_incident_id",
        "ix_observed_outcomes_action_attempt_id",
        "ix_observed_outcomes_recorded_at",
    )
    for name in expected_indexes:
        assert name in body, f"missing index {name!r}"


# --- Downgrade -------------------------------------------------------------


def test_m5_1a_downgrade_drops_both_tables() -> None:
    body = _executable_section()
    dropped = set(re.findall(r'drop_table\(\s*"([^"]+)"', body))
    assert M5_1A_TABLES <= dropped, (
        f"0010 downgrade must drop both M5.1a tables; dropped {dropped}"
    )


def test_m5_1a_downgrade_drops_observed_outcomes_before_action_attempts() -> None:
    """`observed_outcomes` references `action_attempts`, so the
    dependent table must be dropped first."""
    body = _executable_section()
    obs_idx = body.find('drop_table("observed_outcomes")')
    act_idx = body.find('drop_table("action_attempts")')
    assert obs_idx != -1 and act_idx != -1, (
        "downgrade must drop both tables"
    )
    assert obs_idx < act_idx, (
        "observed_outcomes must be dropped before action_attempts to "
        "respect the FK dependency."
    )


def test_m5_1a_every_create_index_has_matching_drop_index() -> None:
    body = _executable_section()
    created = set(
        re.findall(r'create_index\(\s*"([^"]+)"', body)
    )
    dropped = set(re.findall(r'drop_index\(\s*"([^"]+)"', body))
    assert created == dropped, (
        f"create_index / drop_index drift: created={created} "
        f"dropped={dropped}"
    )


# --- Boundary: no L1 / Path B/C / LLM imports in the migration ------------


def test_m5_1a_does_not_reference_l1_or_path_bc_or_llm_provider() -> None:
    # Use the executable section so explanatory prose in the
    # module docstring (which intentionally mentions deferred routes
    # like `/execute-action` and `/record-outcome`) is not flagged.
    body = _executable_section()
    for forbidden in (
        "data/cases",
        "evaluation.py",
        "action_code_mapper",
        "src/event_loop_c",
        "src/session",
        "src/agent_memory",
        "src/adaptive",
        "src/correlator",
        "src/replan",
        "openai",
        "anthropic",
        "bundles",
        "execute-action",
        "record-outcome",
    ):
        assert forbidden not in body, (
            f"0010_action_outcomes.py references forbidden token "
            f"{forbidden!r} in its executable section"
        )


def test_m5_1a_does_not_install_db_triggers() -> None:
    """M5.1a is schema foundation only. No append-only / immutability
    triggers are introduced; M2.10 / M3.8 / pre-M4 have already
    locked the governance / audit tables.
    """
    body = _executable_section()
    for token in (
        "CREATE OR REPLACE FUNCTION",
        "CREATE TRIGGER",
        "BEFORE UPDATE OR DELETE",
    ):
        assert token not in body, (
            f"M5.1a must not install DB triggers; saw {token!r}."
        )
