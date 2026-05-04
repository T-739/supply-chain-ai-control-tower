"""M6.1 SQLAlchemy network-model tests.

Pure-Python checks against `Base.metadata` — no live DB. Verifies the
eight new configurable-twin tables are registered, that the column
sets / constraints / indexes match the field-mapping doc, and that
the model module respects the productization boundaries (no L1
research-core import, no Path B/C runtime, no LLM SDKs).

Also re-asserts the M5 invariants from the boundary perspective:
the `/ops` route surface stays at exactly 11 entries, no
PUT/PATCH/DELETE under `/ops`.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest
from sqlalchemy import (
    CheckConstraint,
    ForeignKeyConstraint,
    Index,
    Table,
    UniqueConstraint,
)
from starlette.routing import Route

from backend_ops.app import models  # noqa: F401 — registers metadata
from backend_ops.app.db.base import Base
from backend_ops.app.main import app
from backend_ops.app.models import (  # noqa: F401 — exported names
    Carrier,
    CostPolicy,
    CustomerZone,
    Inventory,
    SlaPolicy,
    Supplier,
    SupplyNetwork,
    Warehouse,
)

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

NETWORK_MODEL_PATH = (
    Path(__file__).resolve().parent.parent
    / "app"
    / "models"
    / "network.py"
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _table(name: str) -> Table:
    table = Base.metadata.tables.get(name)
    assert table is not None, f"expected table {name!r} on Base.metadata"
    return table


def _column_names(name: str) -> set[str]:
    return {col.name for col in _table(name).columns}


def _check_constraints(name: str) -> dict[str, CheckConstraint]:
    return {
        c.name: c
        for c in _table(name).constraints
        if isinstance(c, CheckConstraint) and c.name is not None
    }


def _unique_constraints(name: str) -> dict[str, UniqueConstraint]:
    return {
        c.name: c
        for c in _table(name).constraints
        if isinstance(c, UniqueConstraint) and c.name is not None
    }


def _foreign_keys(name: str) -> list[ForeignKeyConstraint]:
    return [
        c
        for c in _table(name).constraints
        if isinstance(c, ForeignKeyConstraint)
    ]


def _indexed_columns(name: str) -> set[frozenset[str]]:
    return {
        frozenset(col.name for col in idx.columns)
        for idx in _table(name).indexes
        if isinstance(idx, Index)
    }


def _fk_target_table(fkc: ForeignKeyConstraint) -> str:
    targets = {fk.column.table.name for fk in fkc.elements}
    assert len(targets) == 1, f"unexpected multi-table FK: {targets}"
    return next(iter(targets))


# ---------------------------------------------------------------------------
# Registry presence
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("table_name", sorted(NETWORK_TABLES))
def test_network_table_registered_on_metadata(table_name: str) -> None:
    assert table_name in Base.metadata.tables, (
        f"M6.1 table {table_name!r} must be registered on Base.metadata"
    )


# ---------------------------------------------------------------------------
# Column sets per the field-mapping doc
# ---------------------------------------------------------------------------


def test_supply_networks_columns_and_constraints() -> None:
    cols = _column_names("supply_networks")
    assert cols == {
        "id",
        "organization_id",
        "name",
        "description",
        "is_active",
        "created_at",
        "updated_at",
    }
    table = _table("supply_networks")
    assert table.c.id.primary_key
    assert table.c.organization_id.nullable is False
    assert table.c.name.nullable is False
    assert table.c.is_active.nullable is False
    assert frozenset({"organization_id"}) in _indexed_columns("supply_networks")
    uniques = _unique_constraints("supply_networks")
    assert "uq_supply_networks_organization_id_name" in uniques
    fks = _foreign_keys("supply_networks")
    assert len(fks) == 1
    assert _fk_target_table(fks[0]) == "organizations"
    assert fks[0].ondelete == "RESTRICT"


def test_suppliers_columns_and_constraints() -> None:
    cols = _column_names("suppliers")
    assert cols == {
        "id",
        "network_id",
        "supplier_code",
        "name",
        "region",
        "lead_time_days",
        "reliability_score",
        "created_at",
    }
    table = _table("suppliers")
    assert table.c.network_id.nullable is False
    assert table.c.lead_time_days.nullable is True
    assert table.c.reliability_score.nullable is True
    assert frozenset({"network_id"}) in _indexed_columns("suppliers")
    uniques = _unique_constraints("suppliers")
    assert "uq_suppliers_network_id_supplier_code" in uniques
    fks = _foreign_keys("suppliers")
    assert {_fk_target_table(fk) for fk in fks} == {"supply_networks"}
    for fk in fks:
        assert fk.ondelete == "RESTRICT"
    checks = _check_constraints("suppliers")
    assert "ck_suppliers_lead_time_days_non_negative" in checks
    assert "ck_suppliers_reliability_score_unit_interval" in checks


def test_warehouses_columns_and_constraints() -> None:
    cols = _column_names("warehouses")
    assert cols == {
        "id",
        "network_id",
        "warehouse_code",
        "name",
        "region",
        "capacity_units",
        "created_at",
    }
    assert frozenset({"network_id"}) in _indexed_columns("warehouses")
    uniques = _unique_constraints("warehouses")
    assert "uq_warehouses_network_id_warehouse_code" in uniques
    fks = _foreign_keys("warehouses")
    assert {_fk_target_table(fk) for fk in fks} == {"supply_networks"}
    for fk in fks:
        assert fk.ondelete == "RESTRICT"
    checks = _check_constraints("warehouses")
    assert "ck_warehouses_capacity_units_non_negative" in checks


def test_carriers_columns_and_constraints() -> None:
    cols = _column_names("carriers")
    assert cols == {
        "id",
        "network_id",
        "carrier_code",
        "name",
        "service_level",
        "reliability_score",
        "avg_delay_hours",
        "created_at",
    }
    assert frozenset({"network_id"}) in _indexed_columns("carriers")
    uniques = _unique_constraints("carriers")
    assert "uq_carriers_network_id_carrier_code" in uniques
    fks = _foreign_keys("carriers")
    assert {_fk_target_table(fk) for fk in fks} == {"supply_networks"}
    for fk in fks:
        assert fk.ondelete == "RESTRICT"
    checks = _check_constraints("carriers")
    assert "ck_carriers_reliability_score_unit_interval" in checks
    assert "ck_carriers_avg_delay_hours_non_negative" in checks


def test_customer_zones_columns_and_constraints() -> None:
    cols = _column_names("customer_zones")
    assert cols == {
        "id",
        "network_id",
        "zone_code",
        "name",
        "region",
        "priority_segment",
        "created_at",
    }
    assert frozenset({"network_id"}) in _indexed_columns("customer_zones")
    uniques = _unique_constraints("customer_zones")
    assert "uq_customer_zones_network_id_zone_code" in uniques
    fks = _foreign_keys("customer_zones")
    assert {_fk_target_table(fk) for fk in fks} == {"supply_networks"}
    for fk in fks:
        assert fk.ondelete == "RESTRICT"


def test_inventory_columns_and_constraints() -> None:
    cols = _column_names("inventory")
    assert cols == {
        "id",
        "network_id",
        "warehouse_id",
        "sku",
        "quantity_on_hand",
        "reorder_point",
        "safety_stock",
        "created_at",
        "updated_at",
    }
    table = _table("inventory")
    assert table.c.quantity_on_hand.nullable is False
    indexed = _indexed_columns("inventory")
    assert frozenset({"network_id"}) in indexed
    assert frozenset({"warehouse_id"}) in indexed
    uniques = _unique_constraints("inventory")
    assert "uq_inventory_warehouse_id_sku" in uniques
    fk_targets = {_fk_target_table(fk) for fk in _foreign_keys("inventory")}
    assert fk_targets == {"supply_networks", "warehouses"}
    for fk in _foreign_keys("inventory"):
        assert fk.ondelete == "RESTRICT"
    checks = _check_constraints("inventory")
    assert "ck_inventory_quantity_on_hand_non_negative" in checks
    assert "ck_inventory_reorder_point_non_negative" in checks
    assert "ck_inventory_safety_stock_non_negative" in checks


def test_cost_policies_columns_and_constraints() -> None:
    cols = _column_names("cost_policies")
    assert cols == {
        "id",
        "network_id",
        "policy_name",
        "action_type",
        "cost_parameters_json",
        "created_at",
    }
    assert frozenset({"network_id"}) in _indexed_columns("cost_policies")
    uniques = _unique_constraints("cost_policies")
    assert (
        "uq_cost_policies_network_id_policy_name_action_type" in uniques
    )
    fks = _foreign_keys("cost_policies")
    assert {_fk_target_table(fk) for fk in fks} == {"supply_networks"}
    for fk in fks:
        assert fk.ondelete == "RESTRICT"
    checks = _check_constraints("cost_policies")
    assert "ck_cost_policies_action_type" in checks


def test_sla_policies_columns_and_constraints() -> None:
    cols = _column_names("sla_policies")
    assert cols == {
        "id",
        "network_id",
        "policy_name",
        "customer_zone_id",
        "priority_segment",
        "target_hours",
        "created_at",
    }
    table = _table("sla_policies")
    assert table.c.target_hours.nullable is False
    assert table.c.customer_zone_id.nullable is True
    indexed = _indexed_columns("sla_policies")
    assert frozenset({"network_id"}) in indexed
    assert frozenset({"customer_zone_id"}) in indexed
    uniques = _unique_constraints("sla_policies")
    assert "uq_sla_policies_network_id_policy_name" in uniques
    fk_targets = {_fk_target_table(fk) for fk in _foreign_keys("sla_policies")}
    assert fk_targets == {"supply_networks", "customer_zones"}
    for fk in _foreign_keys("sla_policies"):
        assert fk.ondelete == "RESTRICT"
    checks = _check_constraints("sla_policies")
    assert "ck_sla_policies_target_hours_non_negative" in checks


# ---------------------------------------------------------------------------
# RESTRICT-only / no-CASCADE invariant on the new tables
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("table_name", sorted(NETWORK_TABLES))
def test_network_tables_have_no_cascade_fks(table_name: str) -> None:
    for fk in _foreign_keys(table_name):
        assert fk.ondelete == "RESTRICT", (
            f"{table_name} FK {fk.name!r} must use ON DELETE RESTRICT, "
            f"saw {fk.ondelete!r}. CASCADE on configurable-twin state "
            "would let an organization or network delete silently take "
            "downstream rows with it."
        )


# ---------------------------------------------------------------------------
# Module-level boundary scan
# ---------------------------------------------------------------------------


_FORBIDDEN_TOP_LEVELS = {
    "backend",
    "src",
    "scripts",
    "tools",
    "data",
    "evaluation",
    "action_code_mapper",
    "openai",
    "anthropic",
    "cohere",
    "mistralai",
}

_FORBIDDEN_PATH_FRAGMENTS = (
    "data/cases",
    "src/evaluation",
    "src/action_code_mapper",
)


def test_network_module_imports_no_forbidden_top_levels() -> None:
    tree = ast.parse(NETWORK_MODEL_PATH.read_text(encoding="utf-8"))
    offenders: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                top = alias.name.split(".", 1)[0]
                if top in _FORBIDDEN_TOP_LEVELS:
                    offenders.append(alias.name)
        elif isinstance(node, ast.ImportFrom):
            if node.module is None or (node.level and node.level > 0):
                continue
            top = node.module.split(".", 1)[0]
            if top in _FORBIDDEN_TOP_LEVELS:
                offenders.append(node.module)

    assert not offenders, (
        f"backend_ops/app/models/network.py imports forbidden top-level "
        f"module(s): {offenders}"
    )


def test_network_module_does_not_reference_l1_path_fragments() -> None:
    source = NETWORK_MODEL_PATH.read_text(encoding="utf-8")
    for fragment in _FORBIDDEN_PATH_FRAGMENTS:
        assert fragment not in source, (
            f"network.py references forbidden path fragment {fragment!r}"
        )


def test_network_module_does_not_define_route_handlers() -> None:
    """Schema-foundation models must not register HTTP routes."""
    source = NETWORK_MODEL_PATH.read_text(encoding="utf-8")
    forbidden = ("APIRouter", "@router.get", "@router.post", "FastAPI(")
    for token in forbidden:
        assert token not in source, (
            f"network.py is a model module and must not contain {token!r}"
        )


# ---------------------------------------------------------------------------
# Existing M5 invariants stay intact
# ---------------------------------------------------------------------------


_FRAMEWORK_PATHS = {
    "/docs",
    "/redoc",
    "/openapi.json",
    "/docs/oauth2-redirect",
}

_BUSINESS_METHODS = {"GET", "POST", "PUT", "PATCH", "DELETE"}


def _observed_business_routes() -> set[tuple[str, str]]:
    observed: set[tuple[str, str]] = set()
    for route in app.routes:
        if not isinstance(route, Route):
            continue
        if route.path in _FRAMEWORK_PATHS:
            continue
        for method in route.methods or set():
            if method in _BUSINESS_METHODS:
                observed.add((route.path, method))
    return observed


def test_m6_1_module_does_not_register_a_router() -> None:
    """M6.1 was schema-foundation-only: the network model module
    must not declare an `APIRouter` or any FastAPI decorator.

    Originally this slice asserted "the live `/ops` surface equals
    the M5 11 routes" because M6.1 added no routes. After M6.2
    Network CRUD landed, the live surface legitimately grew to 14;
    the M6.1 boundary that this test still locks is the negative
    one — the M6.1 schema module itself does not register a route.
    The full live-surface invariant is now owned by
    `test_product_invariants_m2.py::test_invariant_1_route_surface_matches_m2_contract`.
    """
    source = NETWORK_MODEL_PATH.read_text(encoding="utf-8")
    forbidden = (
        "APIRouter",
        "@router.get",
        "@router.post",
        "@router.put",
        "@router.patch",
        "@router.delete",
        "FastAPI(",
        "include_router",
    )
    for token in forbidden:
        assert token not in source, (
            f"M6.1 schema module must not register a route; "
            f"network.py contains {token!r}."
        )


def test_no_put_patch_delete_under_ops_after_m6_2() -> None:
    """The `/ops` surface remains free of PUT / PATCH / DELETE
    after M6.2 added the supply-network CRUD foundation.
    """
    forbidden = {"PUT", "PATCH", "DELETE"}
    illegal: set[tuple[str, str]] = set()
    for route in app.routes:
        if not isinstance(route, Route):
            continue
        for method in route.methods or set():
            if method in forbidden and route.path.startswith("/ops"):
                illegal.add((route.path, method))
    assert not illegal, (
        f"backend_ops must not register PUT/PATCH/DELETE under /ops; "
        f"saw: {sorted(illegal)}"
    )
