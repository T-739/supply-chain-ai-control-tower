"""M6.1 Pydantic v2 read-schema tests for `backend_ops/app/schemas/network.py`.

Pure-Python validation tests — no live DB. Verifies that every read
schema validates a representative dict, that the closed-shape rules
(`extra="forbid"`, `from_attributes=True`, `frozen=True`) hold, that
the action_type Literal rejects non-v0.1 values, and that the
non-negative / unit-interval field validators behave.

Also asserts the schema module imports nothing from
`backend_ops.app.models.*` per ADR-003.
"""

from __future__ import annotations

import ast
from datetime import datetime, timezone
from pathlib import Path

import pytest
from pydantic import ValidationError

from backend_ops.app.schemas.network import (
    CarrierRead,
    CostPolicyRead,
    CustomerZoneRead,
    InventoryRead,
    SlaPolicyRead,
    SupplierRead,
    SupplyNetworkRead,
    WarehouseRead,
)

T0 = datetime(2026, 5, 4, 12, 0, 0, tzinfo=timezone.utc)

NETWORK_SCHEMA_PATH = (
    Path(__file__).resolve().parent.parent
    / "app"
    / "schemas"
    / "network.py"
)

ALL_READ_SCHEMAS = (
    SupplyNetworkRead,
    SupplierRead,
    WarehouseRead,
    CarrierRead,
    CustomerZoneRead,
    InventoryRead,
    CostPolicyRead,
    SlaPolicyRead,
)


# ---------------------------------------------------------------------------
# Closed-shape config
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("schema_cls", ALL_READ_SCHEMAS)
def test_read_schema_has_closed_config(schema_cls) -> None:
    cfg = schema_cls.model_config
    assert cfg.get("from_attributes") is True
    assert cfg.get("frozen") is True
    assert cfg.get("extra") == "forbid"


# ---------------------------------------------------------------------------
# Representative-row validation
# ---------------------------------------------------------------------------


def test_supply_network_read_validates() -> None:
    payload = {
        "id": "net_a",
        "organization_id": "org_a",
        "name": "Demo Network",
        "description": None,
        "is_active": True,
        "created_at": T0,
        "updated_at": T0,
    }
    obj = SupplyNetworkRead.model_validate(payload)
    assert obj.organization_id == "org_a"
    assert obj.is_active is True


def test_supplier_read_validates_with_optional_metrics() -> None:
    obj = SupplierRead.model_validate(
        {
            "id": "sup_a",
            "network_id": "net_a",
            "supplier_code": "SUP-1",
            "name": "Supplier 1",
            "region": "NA",
            "lead_time_days": 3.5,
            "reliability_score": 0.95,
            "created_at": T0,
        }
    )
    assert obj.lead_time_days == 3.5
    assert obj.reliability_score == 0.95


def test_warehouse_read_validates() -> None:
    obj = WarehouseRead.model_validate(
        {
            "id": "wh_a",
            "network_id": "net_a",
            "warehouse_code": "WH-1",
            "name": "Warehouse 1",
            "region": "NA",
            "capacity_units": 1000.0,
            "created_at": T0,
        }
    )
    assert obj.capacity_units == 1000.0


def test_carrier_read_validates() -> None:
    obj = CarrierRead.model_validate(
        {
            "id": "car_a",
            "network_id": "net_a",
            "carrier_code": "CAR-1",
            "name": "Carrier 1",
            "service_level": "STANDARD",
            "reliability_score": 0.8,
            "avg_delay_hours": 2.0,
            "created_at": T0,
        }
    )
    assert obj.service_level == "STANDARD"


def test_customer_zone_read_validates() -> None:
    obj = CustomerZoneRead.model_validate(
        {
            "id": "zone_a",
            "network_id": "net_a",
            "zone_code": "ZONE-1",
            "name": "Zone 1",
            "region": "NA",
            "priority_segment": "GOLD",
            "created_at": T0,
        }
    )
    assert obj.priority_segment == "GOLD"


def test_inventory_read_validates() -> None:
    obj = InventoryRead.model_validate(
        {
            "id": "inv_a",
            "network_id": "net_a",
            "warehouse_id": "wh_a",
            "sku": "SKU-1",
            "quantity_on_hand": 50.0,
            "reorder_point": 20.0,
            "safety_stock": 10.0,
            "created_at": T0,
            "updated_at": T0,
        }
    )
    assert obj.quantity_on_hand == 50.0


def test_cost_policy_read_validates() -> None:
    obj = CostPolicyRead.model_validate(
        {
            "id": "cp_a",
            "network_id": "net_a",
            "policy_name": "Default Transfer",
            "action_type": "TRANSFER",
            "cost_parameters_json": {"per_unit": 5.0},
            "created_at": T0,
        }
    )
    assert obj.action_type == "TRANSFER"
    assert obj.cost_parameters_json == {"per_unit": 5.0}


def test_sla_policy_read_validates_global_and_zoned() -> None:
    global_obj = SlaPolicyRead.model_validate(
        {
            "id": "sla_a",
            "network_id": "net_a",
            "policy_name": "Default SLA",
            "customer_zone_id": None,
            "priority_segment": None,
            "target_hours": 24.0,
            "created_at": T0,
        }
    )
    assert global_obj.customer_zone_id is None

    zoned_obj = SlaPolicyRead.model_validate(
        {
            "id": "sla_b",
            "network_id": "net_a",
            "policy_name": "Gold SLA",
            "customer_zone_id": "zone_a",
            "priority_segment": "GOLD",
            "target_hours": 4.0,
            "created_at": T0,
        }
    )
    assert zoned_obj.customer_zone_id == "zone_a"


# ---------------------------------------------------------------------------
# extra="forbid" rejects stray keys
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("schema_cls", ALL_READ_SCHEMAS)
def test_read_schema_rejects_stray_field(schema_cls) -> None:
    base_payload = {
        "id": "x",
        "organization_id": "org_a",
        "network_id": "net_a",
        "warehouse_id": "wh_a",
        "name": "x",
        "supplier_code": "x",
        "warehouse_code": "x",
        "carrier_code": "x",
        "zone_code": "x",
        "policy_name": "x",
        "action_type": "TRANSFER",
        "cost_parameters_json": {},
        "sku": "x",
        "quantity_on_hand": 0.0,
        "target_hours": 0.0,
        "is_active": True,
        "created_at": T0,
        "updated_at": T0,
        # The stray key the schema must reject.
        "oracle_truth_id": "leak",
    }
    with pytest.raises(ValidationError) as exc_info:
        schema_cls.model_validate(base_payload)
    assert "oracle_truth_id" in str(exc_info.value)


# ---------------------------------------------------------------------------
# Field validators
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "field_name,bad_value",
    [
        ("lead_time_days", -1.0),
        ("reliability_score", -0.01),
    ],
)
def test_supplier_rejects_invalid_numeric(
    field_name: str, bad_value: float
) -> None:
    payload = {
        "id": "sup_a",
        "network_id": "net_a",
        "supplier_code": "SUP-1",
        "name": "Supplier 1",
        "region": None,
        "lead_time_days": 1.0,
        "reliability_score": 0.5,
        "created_at": T0,
    }
    payload[field_name] = bad_value
    with pytest.raises(ValidationError):
        SupplierRead.model_validate(payload)


def test_supplier_rejects_reliability_score_above_one() -> None:
    with pytest.raises(ValidationError):
        SupplierRead.model_validate(
            {
                "id": "sup_a",
                "network_id": "net_a",
                "supplier_code": "SUP-1",
                "name": "Supplier 1",
                "region": None,
                "lead_time_days": 1.0,
                "reliability_score": 1.01,
                "created_at": T0,
            }
        )


@pytest.mark.parametrize("bad_value", [-0.01, 1.01])
def test_carrier_rejects_reliability_score_outside_unit_interval(
    bad_value: float,
) -> None:
    with pytest.raises(ValidationError):
        CarrierRead.model_validate(
            {
                "id": "car_a",
                "network_id": "net_a",
                "carrier_code": "CAR-1",
                "name": "Carrier 1",
                "service_level": None,
                "reliability_score": bad_value,
                "avg_delay_hours": 1.0,
                "created_at": T0,
            }
        )


def test_carrier_rejects_negative_avg_delay_hours() -> None:
    with pytest.raises(ValidationError):
        CarrierRead.model_validate(
            {
                "id": "car_a",
                "network_id": "net_a",
                "carrier_code": "CAR-1",
                "name": "Carrier 1",
                "service_level": None,
                "reliability_score": 0.5,
                "avg_delay_hours": -0.1,
                "created_at": T0,
            }
        )


def test_warehouse_rejects_negative_capacity_units() -> None:
    with pytest.raises(ValidationError):
        WarehouseRead.model_validate(
            {
                "id": "wh_a",
                "network_id": "net_a",
                "warehouse_code": "WH-1",
                "name": "Warehouse 1",
                "region": None,
                "capacity_units": -1.0,
                "created_at": T0,
            }
        )


@pytest.mark.parametrize(
    "field_name,bad_value",
    [
        ("quantity_on_hand", -1.0),
        ("reorder_point", -1.0),
        ("safety_stock", -1.0),
    ],
)
def test_inventory_rejects_negative_numerics(
    field_name: str, bad_value: float
) -> None:
    payload = {
        "id": "inv_a",
        "network_id": "net_a",
        "warehouse_id": "wh_a",
        "sku": "SKU-1",
        "quantity_on_hand": 1.0,
        "reorder_point": 0.0,
        "safety_stock": 0.0,
        "created_at": T0,
        "updated_at": T0,
    }
    payload[field_name] = bad_value
    with pytest.raises(ValidationError):
        InventoryRead.model_validate(payload)


def test_sla_policy_rejects_negative_target_hours() -> None:
    with pytest.raises(ValidationError):
        SlaPolicyRead.model_validate(
            {
                "id": "sla_a",
                "network_id": "net_a",
                "policy_name": "X",
                "customer_zone_id": None,
                "priority_segment": None,
                "target_hours": -0.1,
                "created_at": T0,
            }
        )


@pytest.mark.parametrize(
    "bad_action_type",
    ["RECALL", "EXPEDITE_PLUS", "transfer", "", "DELIVER"],
)
def test_cost_policy_rejects_non_v0_1_action_type(
    bad_action_type: str,
) -> None:
    with pytest.raises(ValidationError):
        CostPolicyRead.model_validate(
            {
                "id": "cp_a",
                "network_id": "net_a",
                "policy_name": "X",
                "action_type": bad_action_type,
                "cost_parameters_json": {},
                "created_at": T0,
            }
        )


# ---------------------------------------------------------------------------
# Schema module must not import from the SQLAlchemy model layer
# ---------------------------------------------------------------------------


def test_schema_module_does_not_import_models() -> None:
    tree = ast.parse(NETWORK_SCHEMA_PATH.read_text(encoding="utf-8"))
    offenders: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name.startswith("backend_ops.app.models"):
                    offenders.append(alias.name)
                if alias.name == "sqlalchemy" or alias.name.startswith(
                    "sqlalchemy."
                ):
                    offenders.append(alias.name)
        elif isinstance(node, ast.ImportFrom):
            if node.level and node.level > 0:
                continue
            if node.module is None:
                continue
            if node.module.startswith("backend_ops.app.models"):
                offenders.append(node.module)
            if node.module == "sqlalchemy" or node.module.startswith(
                "sqlalchemy."
            ):
                offenders.append(node.module)

    assert not offenders, (
        f"schemas/network.py must not import from SQLAlchemy or "
        f"backend_ops.app.models; offenders: {offenders}"
    )
