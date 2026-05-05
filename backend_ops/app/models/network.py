"""M6.1 configurable-twin network tables.

Schema foundation only — see
`docs/product/M6_1_NETWORK_TABLES_FIELD_MAPPING.md` for the per-column
mapping and rationale.

What this module adds:
- `supply_networks`, `suppliers`, `warehouses`, `carriers`,
  `customer_zones`, `inventory`, `cost_policies`, `sla_policies`.

What this module does NOT add (deferred to later M6 slices):
- repositories, services, or HTTP routes (M6.2 and later);
- CSV / JSON import (M6.3 / M6.4);
- mock webhook (M6.5);
- twin-driven incident generation (M6.6);
- twin-context recommendation kernel update (M6.7);
- frontend UI (M6.8);
- seeded network data (M6.9);
- carrier-delay incident type (deferred per ADR-007 until the
  stockout configurable-twin foundation is stable);
- DB-level append-only / immutability triggers — the M2.10 / M3.8 /
  pre-M4 hardening pattern only protects audit / governance tables;
  network tables are configurable twin state and are intentionally
  mutable. Hardening triggers are deferred to a later slice if the
  product confirms an immutability requirement.

All FKs use `ON DELETE RESTRICT` so a configurable-twin row cannot
silently delete operational evidence that references it. None of
these models opt into ORM-level delete or delete-orphan cascade.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Index,
    String,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from backend_ops.app.db.base import Base

COST_POLICY_ACTION_TYPES = (
    "EXPEDITE",
    "TRANSFER",
    "COMPENSATE",
    "NO_ACTION",
)


def _in_clause(column: str, values: tuple[str, ...]) -> str:
    quoted = ", ".join(f"'{v}'" for v in values)
    return f"{column} IN ({quoted})"


class SupplyNetwork(Base):
    __tablename__ = "supply_networks"
    __table_args__ = (
        UniqueConstraint(
            "organization_id",
            "name",
            name="uq_supply_networks_organization_id_name",
        ),
        Index("ix_supply_networks_organization_id", "organization_id"),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    organization_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("organizations.id", ondelete="RESTRICT"),
        nullable=False,
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str | None] = mapped_column(String(500), nullable=True)
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
        server_default=text("true"),
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.current_timestamp(),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.current_timestamp(),
    )


class Supplier(Base):
    __tablename__ = "suppliers"
    __table_args__ = (
        CheckConstraint(
            "lead_time_days IS NULL OR lead_time_days >= 0",
            name="ck_suppliers_lead_time_days_non_negative",
        ),
        CheckConstraint(
            "reliability_score IS NULL OR ("
            "reliability_score >= 0 AND reliability_score <= 1)",
            name="ck_suppliers_reliability_score_unit_interval",
        ),
        UniqueConstraint(
            "network_id",
            "supplier_code",
            name="uq_suppliers_network_id_supplier_code",
        ),
        Index("ix_suppliers_network_id", "network_id"),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    network_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("supply_networks.id", ondelete="RESTRICT"),
        nullable=False,
    )
    supplier_code: Mapped[str] = mapped_column(String(64), nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    region: Mapped[str | None] = mapped_column(String(128), nullable=True)
    lead_time_days: Mapped[float | None] = mapped_column(Float, nullable=True)
    reliability_score: Mapped[float | None] = mapped_column(
        Float, nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.current_timestamp(),
    )


class Warehouse(Base):
    __tablename__ = "warehouses"
    __table_args__ = (
        CheckConstraint(
            "capacity_units IS NULL OR capacity_units >= 0",
            name="ck_warehouses_capacity_units_non_negative",
        ),
        UniqueConstraint(
            "network_id",
            "warehouse_code",
            name="uq_warehouses_network_id_warehouse_code",
        ),
        Index("ix_warehouses_network_id", "network_id"),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    network_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("supply_networks.id", ondelete="RESTRICT"),
        nullable=False,
    )
    warehouse_code: Mapped[str] = mapped_column(String(64), nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    region: Mapped[str | None] = mapped_column(String(128), nullable=True)
    capacity_units: Mapped[float | None] = mapped_column(Float, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.current_timestamp(),
    )


class Carrier(Base):
    __tablename__ = "carriers"
    __table_args__ = (
        CheckConstraint(
            "reliability_score IS NULL OR ("
            "reliability_score >= 0 AND reliability_score <= 1)",
            name="ck_carriers_reliability_score_unit_interval",
        ),
        CheckConstraint(
            "avg_delay_hours IS NULL OR avg_delay_hours >= 0",
            name="ck_carriers_avg_delay_hours_non_negative",
        ),
        UniqueConstraint(
            "network_id",
            "carrier_code",
            name="uq_carriers_network_id_carrier_code",
        ),
        Index("ix_carriers_network_id", "network_id"),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    network_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("supply_networks.id", ondelete="RESTRICT"),
        nullable=False,
    )
    carrier_code: Mapped[str] = mapped_column(String(64), nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    service_level: Mapped[str | None] = mapped_column(String(64), nullable=True)
    reliability_score: Mapped[float | None] = mapped_column(
        Float, nullable=True
    )
    avg_delay_hours: Mapped[float | None] = mapped_column(Float, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.current_timestamp(),
    )


class CustomerZone(Base):
    __tablename__ = "customer_zones"
    __table_args__ = (
        UniqueConstraint(
            "network_id",
            "zone_code",
            name="uq_customer_zones_network_id_zone_code",
        ),
        Index("ix_customer_zones_network_id", "network_id"),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    network_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("supply_networks.id", ondelete="RESTRICT"),
        nullable=False,
    )
    zone_code: Mapped[str] = mapped_column(String(64), nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    region: Mapped[str | None] = mapped_column(String(128), nullable=True)
    priority_segment: Mapped[str | None] = mapped_column(
        String(64), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.current_timestamp(),
    )


class Inventory(Base):
    __tablename__ = "inventory"
    __table_args__ = (
        CheckConstraint(
            "quantity_on_hand >= 0",
            name="ck_inventory_quantity_on_hand_non_negative",
        ),
        CheckConstraint(
            "reorder_point IS NULL OR reorder_point >= 0",
            name="ck_inventory_reorder_point_non_negative",
        ),
        CheckConstraint(
            "safety_stock IS NULL OR safety_stock >= 0",
            name="ck_inventory_safety_stock_non_negative",
        ),
        UniqueConstraint(
            "warehouse_id",
            "sku",
            name="uq_inventory_warehouse_id_sku",
        ),
        Index("ix_inventory_network_id", "network_id"),
        Index("ix_inventory_warehouse_id", "warehouse_id"),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    network_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("supply_networks.id", ondelete="RESTRICT"),
        nullable=False,
    )
    warehouse_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("warehouses.id", ondelete="RESTRICT"),
        nullable=False,
    )
    sku: Mapped[str] = mapped_column(String(64), nullable=False)
    quantity_on_hand: Mapped[float] = mapped_column(Float, nullable=False)
    reorder_point: Mapped[float | None] = mapped_column(Float, nullable=True)
    safety_stock: Mapped[float | None] = mapped_column(Float, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.current_timestamp(),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.current_timestamp(),
    )


class CostPolicy(Base):
    __tablename__ = "cost_policies"
    __table_args__ = (
        CheckConstraint(
            _in_clause("action_type", COST_POLICY_ACTION_TYPES),
            name="ck_cost_policies_action_type",
        ),
        UniqueConstraint(
            "network_id",
            "policy_name",
            "action_type",
            name="uq_cost_policies_network_id_policy_name_action_type",
        ),
        Index("ix_cost_policies_network_id", "network_id"),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    network_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("supply_networks.id", ondelete="RESTRICT"),
        nullable=False,
    )
    policy_name: Mapped[str] = mapped_column(String(255), nullable=False)
    action_type: Mapped[str] = mapped_column(String(32), nullable=False)
    cost_parameters_json: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.current_timestamp(),
    )


class SlaPolicy(Base):
    __tablename__ = "sla_policies"
    __table_args__ = (
        CheckConstraint(
            "target_hours >= 0",
            name="ck_sla_policies_target_hours_non_negative",
        ),
        UniqueConstraint(
            "network_id",
            "policy_name",
            name="uq_sla_policies_network_id_policy_name",
        ),
        Index("ix_sla_policies_network_id", "network_id"),
        Index("ix_sla_policies_customer_zone_id", "customer_zone_id"),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    network_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("supply_networks.id", ondelete="RESTRICT"),
        nullable=False,
    )
    policy_name: Mapped[str] = mapped_column(String(255), nullable=False)
    customer_zone_id: Mapped[str | None] = mapped_column(
        String(64),
        ForeignKey("customer_zones.id", ondelete="RESTRICT"),
        nullable=True,
    )
    priority_segment: Mapped[str | None] = mapped_column(
        String(64), nullable=True
    )
    target_hours: Mapped[float] = mapped_column(Float, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.current_timestamp(),
    )
