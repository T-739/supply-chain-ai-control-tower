"""M6.1 Alembic migration tests for `0011_network_tables`.

Static checks against the migration source — no live DB. The matching
SQLAlchemy model registry is exercised by
`test_network_models_m6.py`; chain-level checks (head pointer, full
chain order, down_revision wiring) live in `test_alembic_revisions.py`.
"""

from __future__ import annotations

import importlib.util
import re
from pathlib import Path
from types import ModuleType

import pytest

BACKEND_OPS_ROOT = Path(__file__).resolve().parent.parent
VERSIONS_DIR = BACKEND_OPS_ROOT / "alembic" / "versions"
M6_1_FILE = VERSIONS_DIR / "0011_network_tables.py"

ALEMBIC_VERSION_NUM_MAX_LENGTH = 32

REV_M6_1 = "0011_network_tables"
DOWN_REV_M6_1 = "0010_action_outcomes"

M6_1_TABLES = {
    "supply_networks",
    "suppliers",
    "warehouses",
    "carriers",
    "customer_zones",
    "inventory",
    "cost_policies",
    "sla_policies",
}

# Tables that still belong to later milestones — must NOT be touched
# by this revision.
M6_1_FORBIDDEN_TABLES = {
    "evidence_exports",
}

# Path fragments / module strings that have no business appearing in a
# schema-foundation Alembic migration.
M6_1_FORBIDDEN_TOKENS = (
    "/ops/networks",
    "/ops/incidents",
    "data/cases",
    "evaluation.py",
    "action_code_mapper",
    "openai",
    "anthropic",
    "cohere",
    "mistralai",
    "tools/bundler",
    "bundles/",
    "ondelete=\"CASCADE\"",
    "ondelete='CASCADE'",
)


def _load_revision_module() -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        f"backend_ops_alembic_{M6_1_FILE.stem}", M6_1_FILE
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _executable_section() -> str:
    """Return the migration source minus comments and module
    docstring, so structural checks do not match explanatory prose."""
    source = M6_1_FILE.read_text(encoding="utf-8")
    no_comments = "\n".join(
        line
        for line in source.splitlines()
        if not line.lstrip().startswith("#")
    )
    return re.sub(r'^\s*""".*?"""', "", no_comments, count=1, flags=re.DOTALL)


# --- File presence + module metadata ---------------------------------------


def test_m6_1_file_exists() -> None:
    assert M6_1_FILE.is_file(), f"missing M6.1 migration at {M6_1_FILE}"


def test_m6_1_module_metadata() -> None:
    module = _load_revision_module()
    assert module.revision == REV_M6_1
    assert module.down_revision == DOWN_REV_M6_1
    assert callable(module.upgrade)
    assert callable(module.downgrade)


def test_m6_1_revision_id_fits_alembic_version_num() -> None:
    assert len(REV_M6_1) <= ALEMBIC_VERSION_NUM_MAX_LENGTH


# --- Table content ---------------------------------------------------------


def test_m6_1_creates_exactly_the_eight_network_tables() -> None:
    body = _executable_section()
    created = set(re.findall(r'create_table\(\s*"([^"]+)"', body))
    assert created == M6_1_TABLES, (
        f"0011 must create exactly {M6_1_TABLES}; created {created}"
    )


@pytest.mark.parametrize("forbidden", sorted(M6_1_FORBIDDEN_TABLES))
def test_m6_1_does_not_mention_forbidden_future_tables(
    forbidden: str,
) -> None:
    body = _executable_section()
    assert forbidden not in body, (
        f"0011 references future-milestone table {forbidden!r}; that "
        "table belongs in a later slice."
    )


# --- Token-level boundary scan ---------------------------------------------


@pytest.mark.parametrize("token", M6_1_FORBIDDEN_TOKENS)
def test_m6_1_does_not_contain_forbidden_tokens(token: str) -> None:
    body = _executable_section()
    assert token not in body, (
        f"0011 must not contain token {token!r}; configurable-twin "
        "schema migration must stay free of routes, L1 references, "
        "LLM SDKs, bundles, and CASCADE deletes."
    )


# --- FK / CHECK / UNIQUE / INDEX naming ------------------------------------


_EXPECTED_FK_NAMES = {
    "fk_supply_networks_organization_id",
    "fk_suppliers_network_id",
    "fk_warehouses_network_id",
    "fk_carriers_network_id",
    "fk_customer_zones_network_id",
    "fk_inventory_network_id",
    "fk_inventory_warehouse_id",
    "fk_cost_policies_network_id",
    "fk_sla_policies_network_id",
    "fk_sla_policies_customer_zone_id",
}

_EXPECTED_CHECK_NAMES = {
    "ck_suppliers_lead_time_days_non_negative",
    "ck_suppliers_reliability_score_unit_interval",
    "ck_warehouses_capacity_units_non_negative",
    "ck_carriers_reliability_score_unit_interval",
    "ck_carriers_avg_delay_hours_non_negative",
    "ck_inventory_quantity_on_hand_non_negative",
    "ck_inventory_reorder_point_non_negative",
    "ck_inventory_safety_stock_non_negative",
    "ck_cost_policies_action_type",
    "ck_sla_policies_target_hours_non_negative",
}

_EXPECTED_UNIQUE_NAMES = {
    "uq_supply_networks_organization_id_name",
    "uq_suppliers_network_id_supplier_code",
    "uq_warehouses_network_id_warehouse_code",
    "uq_carriers_network_id_carrier_code",
    "uq_customer_zones_network_id_zone_code",
    "uq_inventory_warehouse_id_sku",
    "uq_cost_policies_network_id_policy_name_action_type",
    "uq_sla_policies_network_id_policy_name",
}

_EXPECTED_INDEX_NAMES = {
    "ix_supply_networks_organization_id",
    "ix_suppliers_network_id",
    "ix_warehouses_network_id",
    "ix_carriers_network_id",
    "ix_customer_zones_network_id",
    "ix_inventory_network_id",
    "ix_inventory_warehouse_id",
    "ix_cost_policies_network_id",
    "ix_sla_policies_network_id",
    "ix_sla_policies_customer_zone_id",
}


@pytest.mark.parametrize("name", sorted(_EXPECTED_FK_NAMES))
def test_m6_1_named_fk_present(name: str) -> None:
    body = _executable_section()
    assert f'name="{name}"' in body, (
        f"0011 must declare a named ForeignKeyConstraint {name!r}"
    )


@pytest.mark.parametrize("name", sorted(_EXPECTED_CHECK_NAMES))
def test_m6_1_named_check_constraint_present(name: str) -> None:
    body = _executable_section()
    assert f'name="{name}"' in body, (
        f"0011 must declare a named CheckConstraint {name!r}"
    )


@pytest.mark.parametrize("name", sorted(_EXPECTED_UNIQUE_NAMES))
def test_m6_1_named_unique_constraint_present(name: str) -> None:
    body = _executable_section()
    assert f'name="{name}"' in body, (
        f"0011 must declare a named UniqueConstraint {name!r}"
    )


@pytest.mark.parametrize("name", sorted(_EXPECTED_INDEX_NAMES))
def test_m6_1_named_index_present(name: str) -> None:
    body = _executable_section()
    assert f'"{name}"' in body, (
        f"0011 must create a named index {name!r}"
    )


# --- Every FK uses ON DELETE RESTRICT --------------------------------------


def test_m6_1_every_fk_uses_restrict() -> None:
    body = _executable_section()
    fk_blocks = re.findall(
        r"ForeignKeyConstraint\([^)]*\)", body, flags=re.DOTALL
    )
    assert fk_blocks, "0011 must declare ForeignKeyConstraint blocks"
    for block in fk_blocks:
        assert (
            'ondelete="RESTRICT"' in block
            or "ondelete='RESTRICT'" in block
        ), (
            f"0011 FK block missing ondelete=RESTRICT:\n{block}"
        )


# --- Downgrade drops in FK-safe reverse order ------------------------------


def test_m6_1_downgrade_drops_all_eight_tables() -> None:
    body = _executable_section()
    dropped = re.findall(r'drop_table\(\s*"([^"]+)"', body)
    assert set(dropped) == M6_1_TABLES, (
        f"0011 downgrade must drop all eight tables; dropped {dropped}"
    )


def test_m6_1_downgrade_drops_dependents_before_parents() -> None:
    """Drop order must be FK-safe.

    `sla_policies` references `customer_zones` (and `supply_networks`);
    `inventory` references `warehouses` (and `supply_networks`);
    every other M6.1 table references `supply_networks`.
    `supply_networks` therefore must be the LAST drop_table call;
    `customer_zones` must come before `supply_networks` (and is in
    practice between dependents and the root); `warehouses` must come
    after every dependent that points at it (only `inventory`); and
    every dependent of `supply_networks` must come before
    `supply_networks` itself.
    """
    body = _executable_section()
    drop_order = re.findall(r'drop_table\(\s*"([^"]+)"', body)
    pos = {name: idx for idx, name in enumerate(drop_order)}

    # supply_networks last.
    assert pos["supply_networks"] == max(pos.values()), (
        f"supply_networks must be the last drop; saw {drop_order}"
    )
    # Every other M6.1 table dropped before supply_networks.
    for table in M6_1_TABLES - {"supply_networks"}:
        assert pos[table] < pos["supply_networks"], (
            f"{table} must drop before supply_networks; saw {drop_order}"
        )
    # warehouses must drop after inventory.
    assert pos["inventory"] < pos["warehouses"], (
        f"inventory must drop before warehouses; saw {drop_order}"
    )
    # customer_zones must drop after sla_policies.
    assert pos["sla_policies"] < pos["customer_zones"], (
        f"sla_policies must drop before customer_zones; saw {drop_order}"
    )
