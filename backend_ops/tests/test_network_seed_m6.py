"""M6.3 Network Seed Data + Readiness Fixtures tests.

Pure-Python — no live Postgres. Verifies that
`build_seed_objects()` yields the deterministic configurable-twin
fixture rows, that every FK is locally satisfied, that the
existing M1-M5 seeded incidents are NOT linked to the network
yet, and that re-running the seed against a stub session is
idempotent.
"""

from __future__ import annotations

import ast
import json
from pathlib import Path
from typing import Any

import pytest

from backend_ops.app.models import (
    Carrier,
    CostPolicy,
    CustomerZone,
    Inventory,
    SlaPolicy,
    Supplier,
    SupplyNetwork,
    Warehouse,
)
from backend_ops.app.seed.demo_seed import (
    DEMO_CARRIERS,
    DEMO_COST_POLICIES,
    DEMO_CUSTOMER_ZONES,
    DEMO_INVENTORY,
    DEMO_SLA_POLICIES,
    DEMO_SUPPLIERS,
    DEMO_SUPPLY_NETWORK,
    DEMO_WAREHOUSES,
    build_seed_objects,
    seed_database,
)

DEMO_SEED_PATH = (
    Path(__file__).resolve().parent.parent
    / "app"
    / "seed"
    / "demo_seed.py"
)


# ---------------------------------------------------------------------------
# Determinism / counts
# ---------------------------------------------------------------------------


def test_supply_network_constant_is_a_single_row() -> None:
    assert isinstance(DEMO_SUPPLY_NETWORK, dict)
    assert DEMO_SUPPLY_NETWORK["id"] == "net_demo_stockout"
    assert DEMO_SUPPLY_NETWORK["organization_id"] == "org_demo_control_tower"
    assert DEMO_SUPPLY_NETWORK["is_active"] is True


def test_build_seed_objects_includes_exactly_one_supply_network() -> None:
    objects = build_seed_objects()
    assert len(objects.supply_networks) == 1
    network = objects.supply_networks[0]
    assert isinstance(network, SupplyNetwork)
    assert network.id == "net_demo_stockout"
    assert network.organization_id == "org_demo_control_tower"
    assert network.name == "Demo Stockout Network"
    assert network.is_active is True


def test_build_seed_objects_returns_expected_child_counts() -> None:
    objects = build_seed_objects()
    assert len(objects.suppliers) == 2
    assert len(objects.warehouses) == 2
    assert len(objects.carriers) == 2
    assert len(objects.customer_zones) == 2
    assert len(objects.inventory) == 2
    assert len(objects.cost_policies) == 4
    assert len(objects.sla_policies) == 2


def test_all_network_fixture_ids_are_deterministic() -> None:
    a = build_seed_objects()
    b = build_seed_objects()

    def _ids(rows: list[Any]) -> list[str]:
        return [row.id for row in rows]

    assert _ids(a.supply_networks) == _ids(b.supply_networks)
    assert _ids(a.suppliers) == _ids(b.suppliers)
    assert _ids(a.warehouses) == _ids(b.warehouses)
    assert _ids(a.carriers) == _ids(b.carriers)
    assert _ids(a.customer_zones) == _ids(b.customer_zones)
    assert _ids(a.inventory) == _ids(b.inventory)
    assert _ids(a.cost_policies) == _ids(b.cost_policies)
    assert _ids(a.sla_policies) == _ids(b.sla_policies)


def test_deterministic_network_ids_are_unique_across_seed_set() -> None:
    objects = build_seed_objects()
    every_id = (
        [objects.organization.id]
        + [r.id for r in objects.roles]
        + [u.id for u in objects.users]
        + [i.id for i in objects.incidents]
        + [e.id for e in objects.events]
        + [a.id for a in objects.audit_logs]
        + [pv.id for pv in objects.prompt_versions]
        + [sn.id for sn in objects.supply_networks]
        + [s.id for s in objects.suppliers]
        + [w.id for w in objects.warehouses]
        + [c.id for c in objects.carriers]
        + [cz.id for cz in objects.customer_zones]
        + [iv.id for iv in objects.inventory]
        + [cp.id for cp in objects.cost_policies]
        + [sp.id for sp in objects.sla_policies]
    )
    assert len(every_id) == len(set(every_id)), (
        "deterministic IDs must be globally unique across the seed set"
    )


# ---------------------------------------------------------------------------
# FK integrity (every child references the seeded parent)
# ---------------------------------------------------------------------------


def _network_id(objects) -> str:
    return objects.supply_networks[0].id


@pytest.mark.parametrize(
    "attr,model_cls",
    [
        ("suppliers", Supplier),
        ("warehouses", Warehouse),
        ("carriers", Carrier),
        ("customer_zones", CustomerZone),
        ("inventory", Inventory),
        ("cost_policies", CostPolicy),
        ("sla_policies", SlaPolicy),
    ],
)
def test_every_child_references_seeded_supply_network(
    attr: str, model_cls: type
) -> None:
    objects = build_seed_objects()
    network_id = _network_id(objects)
    rows = getattr(objects, attr)
    assert rows, f"expected at least one seeded {attr} row"
    for row in rows:
        assert isinstance(row, model_cls)
        assert row.network_id == network_id, (
            f"{attr} row {row.id!r} references network {row.network_id!r}; "
            f"expected {network_id!r}"
        )


def test_inventory_warehouse_fks_resolve_to_seeded_warehouses() -> None:
    objects = build_seed_objects()
    warehouse_ids = {w.id for w in objects.warehouses}
    for row in objects.inventory:
        assert row.warehouse_id in warehouse_ids


def test_zone_scoped_sla_references_seeded_customer_zone() -> None:
    objects = build_seed_objects()
    zone_ids = {z.id for z in objects.customer_zones}
    zoned = [s for s in objects.sla_policies if s.customer_zone_id is not None]
    assert zoned, (
        "expected at least one SLA policy targeting a customer zone"
    )
    for sla in zoned:
        assert sla.customer_zone_id in zone_ids


def test_at_least_one_global_sla_policy_has_no_customer_zone() -> None:
    objects = build_seed_objects()
    global_rows = [
        s for s in objects.sla_policies if s.customer_zone_id is None
    ]
    assert global_rows, (
        "expected at least one global (NULL customer_zone_id) SLA policy"
    )


# ---------------------------------------------------------------------------
# SKU / action_type vocabulary coverage
# ---------------------------------------------------------------------------


def test_inventory_includes_low_and_healthy_skus() -> None:
    skus = {row.sku for row in build_seed_objects().inventory}
    assert "SKU_DEMO_LOW" in skus
    assert "SKU_DEMO_HEALTHY" in skus


def test_low_stock_sku_is_below_reorder_point() -> None:
    """`SKU_DEMO_LOW` exists so a future M6.6 stockout-generation
    slice has a deterministic candidate. Lock the inequality so a
    later seed edit cannot quietly invert the relationship.
    """
    rows = build_seed_objects().inventory
    by_sku = {row.sku: row for row in rows}
    low = by_sku["SKU_DEMO_LOW"]
    assert low.reorder_point is not None
    assert low.quantity_on_hand < low.reorder_point


def test_cost_policies_cover_all_four_action_types() -> None:
    rows = build_seed_objects().cost_policies
    action_types = {r.action_type for r in rows}
    assert action_types == {
        "EXPEDITE", "TRANSFER", "COMPENSATE", "NO_ACTION",
    }


def test_cost_policy_parameters_are_dicts_of_simple_values() -> None:
    """`cost_parameters_json` is permissive in M6.3 (M6.7 will lock
    the contract). The seed must still ship deterministic, simple
    numeric values so live tests can assert idempotency."""
    rows = build_seed_objects().cost_policies
    for row in rows:
        assert isinstance(row.cost_parameters_json, dict)
        for value in row.cost_parameters_json.values():
            assert isinstance(value, (int, float)), (
                f"cost policy {row.id!r} has non-numeric parameter "
                f"value {value!r}"
            )


# ---------------------------------------------------------------------------
# Numeric / unit-interval validity (mirrors M6.1 CHECK constraints)
# ---------------------------------------------------------------------------


def test_supplier_metrics_within_unit_interval_and_non_negative() -> None:
    for row in build_seed_objects().suppliers:
        if row.lead_time_days is not None:
            assert row.lead_time_days >= 0
        if row.reliability_score is not None:
            assert 0.0 <= row.reliability_score <= 1.0


def test_carrier_metrics_within_unit_interval_and_non_negative() -> None:
    for row in build_seed_objects().carriers:
        if row.reliability_score is not None:
            assert 0.0 <= row.reliability_score <= 1.0
        if row.avg_delay_hours is not None:
            assert row.avg_delay_hours >= 0


def test_warehouse_capacity_is_non_negative_when_present() -> None:
    for row in build_seed_objects().warehouses:
        if row.capacity_units is not None:
            assert row.capacity_units >= 0


def test_inventory_quantities_are_non_negative() -> None:
    for row in build_seed_objects().inventory:
        assert row.quantity_on_hand >= 0
        if row.reorder_point is not None:
            assert row.reorder_point >= 0
        if row.safety_stock is not None:
            assert row.safety_stock >= 0


def test_sla_policy_target_hours_are_non_negative() -> None:
    for row in build_seed_objects().sla_policies:
        assert row.target_hours >= 0


# ---------------------------------------------------------------------------
# Inventory uniqueness on (warehouse_id, sku)
# ---------------------------------------------------------------------------


def test_inventory_warehouse_sku_pairs_are_unique() -> None:
    pairs = [(row.warehouse_id, row.sku) for row in build_seed_objects().inventory]
    assert len(pairs) == len(set(pairs)), (
        f"M6.1 UNIQUE on (warehouse_id, sku) is violated by seed: {pairs}"
    )


# ---------------------------------------------------------------------------
# M6.3 invariant: seeded incidents are NOT linked to the network
# ---------------------------------------------------------------------------


def test_seeded_incidents_are_not_linked_to_network() -> None:
    objects = build_seed_objects()
    for incident in objects.incidents:
        assert incident.network_id is None, (
            f"M6.3 must not link seeded incidents to the network; "
            f"saw incident {incident.id!r} network_id={incident.network_id!r}"
        )


# ---------------------------------------------------------------------------
# Boundary scan — seed module text contains no L1 / LLM / bundle refs
# ---------------------------------------------------------------------------


_FORBIDDEN_TOKENS = (
    "data/cases",
    "evaluation.py",
    "action_code_mapper",
    "openai",
    "anthropic",
    "cohere",
    "mistralai",
    "tools/bundler",
    "bundles/",
)


def _executable_string_constants(path: Path) -> list[str]:
    """Return every string literal in the executable section of a
    Python file, skipping module / class / function docstrings."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    docstring_ids: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(
            node,
            (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef),
        ):
            body = getattr(node, "body", None) or []
            if (
                body
                and isinstance(body[0], ast.Expr)
                and isinstance(body[0].value, ast.Constant)
                and isinstance(body[0].value.value, str)
            ):
                docstring_ids.add(id(body[0].value))
    out: list[str] = []
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.Constant)
            and isinstance(node.value, str)
            and id(node) not in docstring_ids
        ):
            out.append(node.value)
    return out


def test_seed_module_text_does_not_reference_forbidden_tokens() -> None:
    """The seed module's executable text — string constants outside
    docstrings — must not reference any L1, real-LLM, or bundle
    path token. Docstrings deliberately mention the forbidden
    paths in the *negative* ("MUST NOT read"), so they are
    excluded from the scan via AST.
    """
    constants = _executable_string_constants(DEMO_SEED_PATH)
    for value in constants:
        for token in _FORBIDDEN_TOKENS:
            assert token not in value, (
                f"demo_seed.py executable string {value!r} references "
                f"forbidden token {token!r}"
            )


def test_seed_constants_text_is_synthetic() -> None:
    """Network fixture constants must be plain Python literals; no
    JSON value should sneak in an L1 path or a real LLM provider
    name."""
    every_constant = (
        DEMO_SUPPLY_NETWORK,
        DEMO_SUPPLIERS,
        DEMO_WAREHOUSES,
        DEMO_CARRIERS,
        DEMO_CUSTOMER_ZONES,
        DEMO_INVENTORY,
        DEMO_COST_POLICIES,
        DEMO_SLA_POLICIES,
    )
    text_blob = json.dumps(every_constant, default=str)
    for token in _FORBIDDEN_TOKENS:
        assert token not in text_blob, (
            f"network fixture constants reference forbidden token "
            f"{token!r}"
        )


# ---------------------------------------------------------------------------
# seed_database: fake-session merge contract for the new tables
# ---------------------------------------------------------------------------


class _FakeSession:
    def __init__(self) -> None:
        self.merged: list[Any] = []
        self.added: list[Any] = []
        self.flush_calls: int = 0

    def merge(self, obj: Any) -> Any:
        self.merged.append(obj)
        return obj

    def add(self, obj: Any) -> None:
        self.added.append(obj)

    def get(self, model: type, ident: str) -> Any | None:
        return None  # always insert prompt versions in tests

    def flush(self) -> None:
        self.flush_calls += 1


def test_seed_database_returns_summary_with_m6_3_keys() -> None:
    summary = seed_database(_FakeSession())
    expected_m6_3_counts = {
        "supply_networks": 1,
        "suppliers": 2,
        "warehouses": 2,
        "carriers": 2,
        "customer_zones": 2,
        "inventory": 2,
        "cost_policies": 4,
        "sla_policies": 2,
    }
    for key, value in expected_m6_3_counts.items():
        assert summary.get(key) == value, (
            f"summary['{key}'] expected {value}; got {summary.get(key)!r}"
        )


@pytest.mark.parametrize(
    "model_cls,name,expected",
    [
        (SupplyNetwork, "supply_networks", 1),
        (Supplier, "suppliers", 2),
        (Warehouse, "warehouses", 2),
        (Carrier, "carriers", 2),
        (CustomerZone, "customer_zones", 2),
        (Inventory, "inventory", 2),
        (CostPolicy, "cost_policies", 4),
        (SlaPolicy, "sla_policies", 2),
    ],
)
def test_seed_database_merges_each_m6_3_model_class(
    model_cls: type, name: str, expected: int
) -> None:
    session = _FakeSession()
    seed_database(session)
    by_class = [obj for obj in session.merged if isinstance(obj, model_cls)]
    assert len(by_class) == expected, (
        f"seed_database merged {len(by_class)} {name}; expected {expected}"
    )


def test_seed_database_writes_supply_network_before_its_children() -> None:
    """Network parent must land before any child fixture so the
    in-memory `merge()` sequence reflects the FK direction.
    """
    session = _FakeSession()
    seed_database(session)
    last_network_idx = max(
        i for i, obj in enumerate(session.merged)
        if isinstance(obj, SupplyNetwork)
    )
    child_classes = (
        Supplier, Warehouse, Carrier, CustomerZone, Inventory,
        CostPolicy, SlaPolicy,
    )
    for cls in child_classes:
        for i, obj in enumerate(session.merged):
            if isinstance(obj, cls):
                assert i > last_network_idx, (
                    f"{cls.__name__} merged before SupplyNetwork; "
                    f"saw at idx {i} but network last at {last_network_idx}"
                )
                break


def test_seed_database_writes_warehouses_before_inventory() -> None:
    session = _FakeSession()
    seed_database(session)
    last_warehouse_idx = max(
        i for i, obj in enumerate(session.merged)
        if isinstance(obj, Warehouse)
    )
    first_inventory_idx = next(
        i for i, obj in enumerate(session.merged)
        if isinstance(obj, Inventory)
    )
    assert last_warehouse_idx < first_inventory_idx


def test_seed_database_writes_customer_zones_before_sla_policies() -> None:
    session = _FakeSession()
    seed_database(session)
    last_zone_idx = max(
        i for i, obj in enumerate(session.merged)
        if isinstance(obj, CustomerZone)
    )
    first_sla_idx = next(
        i for i, obj in enumerate(session.merged)
        if isinstance(obj, SlaPolicy)
    )
    assert last_zone_idx < first_sla_idx


def test_seed_database_idempotent_repeat_against_stub_session() -> None:
    """Two consecutive seed_database() runs against the same stub
    must produce the same merge-call set (per row, by id)."""
    session = _FakeSession()
    seed_database(session)
    first_ids = sorted(
        getattr(obj, "id", repr(obj)) for obj in session.merged
    )
    seed_database(session)
    second_run = session.merged[len(session.merged) // 2 :]
    second_ids = sorted(
        getattr(obj, "id", repr(obj)) for obj in second_run
    )
    assert first_ids == second_ids, (
        "second seed_database() run produced a different merge set"
    )


def test_seed_does_not_write_audit_rows_for_network_fixtures() -> None:
    """M6.3 invariant: the seed must NOT emit `network.created`
    audit rows. That event name is reserved for the M6.2 HTTP
    create path. The only `audit_logs` rows the seed creates are
    the legacy incident-scoped `incident.seeded` rows.

    `entity_type` may be None on the in-memory ORM instance pre-flush
    (the M6.2.0 server_default `'INCIDENT'` populates the column at
    INSERT time); accept None or `"INCIDENT"`, but reject
    `"SUPPLY_NETWORK"` outright.
    """
    objects = build_seed_objects()
    for audit in objects.audit_logs:
        assert audit.event_name == "incident.seeded"
        assert audit.incident_id is not None
        assert audit.entity_type in (None, "INCIDENT"), (
            f"seed must not emit non-incident audit rows; saw "
            f"audit {audit.id!r} entity_type={audit.entity_type!r}"
        )
