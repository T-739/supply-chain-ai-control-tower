"""configurable-twin network tables (M6.1).

Revision ID: 0011_network_tables
Revises: 0010_action_outcomes
Create Date: 2026-05-04 00:00:00

Per RFC §10.2 (configurable twin tables) and §12 (user-configurable
twin objects). See `docs/product/M6_1_NETWORK_TABLES_FIELD_MAPPING.md`
for the per-column mapping and the rationale for any nullability /
non-negativity choices.

Scope of this revision:
- Create `supply_networks`.
- Create `suppliers`.
- Create `warehouses`.
- Create `carriers`.
- Create `customer_zones`.
- Create `inventory`.
- Create `cost_policies`.
- Create `sla_policies`.
- All FKs use `ON DELETE RESTRICT` so configurable-twin rows cannot
  silently delete operational evidence that references them.
- Named CHECK constraints for non-negative numerics (`lead_time_days`,
  `capacity_units`, `avg_delay_hours`, `quantity_on_hand`,
  `reorder_point`, `safety_stock`, `target_hours`), unit-interval
  `reliability_score` on `suppliers` / `carriers`, and the closed
  `cost_policies.action_type` vocabulary
  (`EXPEDITE`, `TRANSFER`, `COMPENSATE`, `NO_ACTION`).
- Named UNIQUE constraints for `(organization_id, name)` on
  `supply_networks` and the per-network code uniqueness on
  `suppliers`, `warehouses`, `carriers`, `customer_zones`,
  `cost_policies`, `sla_policies`, plus `(warehouse_id, sku)` on
  `inventory`.
- Indexes on `organization_id` (supply_networks), `network_id`
  (every network-scoped child table), `warehouse_id` (inventory),
  `customer_zone_id` (sla_policies).

Out of scope (deferred):
- No CRUD endpoints (M6.2+).
- No CSV / JSON import (M6.3 / M6.4).
- No mock webhook (M6.5).
- No twin-driven incident generation (M6.6).
- No twin-context recommendation kernel update (M6.7).
- No frontend UI (M6.8).
- No seeded network data (M6.9).
- No carrier-delay incident type (deferred per ADR-007).
- No DB-level append-only / immutability triggers — the M2.10 /
  M3.8 / pre-M4 hardening pattern protects audit / governance
  tables; configurable-twin state is intentionally mutable, and
  triggers on these tables would block operator edits.
- No FK from `incidents.network_id` to `supply_networks.id`. The
  M1.6 column was created without a FK; backfilling that FK would
  require validating existing seeded incidents, which is out of
  scope for a schema-only foundation slice. Documented in the
  field-mapping doc as a deferred follow-up.
- No L1 research-core read or write.

The revision id is intentionally short (20 chars) so it fits in
Postgres' default `alembic_version.version_num` VARCHAR(32) column,
per `backend_ops/tests/test_alembic_revisions.py::test_every_revision_id_fits_alembic_version_num`.

Postgres-specific. The Operations API ships against PostgreSQL only
(see ADR-003); JSONB is used for `cost_policies.cost_parameters_json`.
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

# revision identifiers, used by Alembic.
revision: str = "0011_network_tables"
down_revision: Union[str, None] = "0010_action_outcomes"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


_COST_POLICY_ACTION_TYPES = (
    "EXPEDITE",
    "TRANSFER",
    "COMPENSATE",
    "NO_ACTION",
)


def _in_clause(column: str, values: tuple[str, ...]) -> str:
    quoted = ", ".join(f"'{v}'" for v in values)
    return f"{column} IN ({quoted})"


def upgrade() -> None:
    op.create_table(
        "supply_networks",
        sa.Column("id", sa.String(length=64), primary_key=True),
        sa.Column("organization_id", sa.String(length=64), nullable=False),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("description", sa.String(length=500), nullable=True),
        sa.Column(
            "is_active",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("true"),
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("CURRENT_TIMESTAMP"),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("CURRENT_TIMESTAMP"),
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name="fk_supply_networks_organization_id",
            ondelete="RESTRICT",
        ),
        sa.UniqueConstraint(
            "organization_id",
            "name",
            name="uq_supply_networks_organization_id_name",
        ),
    )
    op.create_index(
        "ix_supply_networks_organization_id",
        "supply_networks",
        ["organization_id"],
    )

    op.create_table(
        "suppliers",
        sa.Column("id", sa.String(length=64), primary_key=True),
        sa.Column("network_id", sa.String(length=64), nullable=False),
        sa.Column("supplier_code", sa.String(length=64), nullable=False),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("region", sa.String(length=128), nullable=True),
        sa.Column("lead_time_days", sa.Float(), nullable=True),
        sa.Column("reliability_score", sa.Float(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("CURRENT_TIMESTAMP"),
        ),
        sa.ForeignKeyConstraint(
            ["network_id"],
            ["supply_networks.id"],
            name="fk_suppliers_network_id",
            ondelete="RESTRICT",
        ),
        sa.CheckConstraint(
            "lead_time_days IS NULL OR lead_time_days >= 0",
            name="ck_suppliers_lead_time_days_non_negative",
        ),
        sa.CheckConstraint(
            "reliability_score IS NULL OR ("
            "reliability_score >= 0 AND reliability_score <= 1)",
            name="ck_suppliers_reliability_score_unit_interval",
        ),
        sa.UniqueConstraint(
            "network_id",
            "supplier_code",
            name="uq_suppliers_network_id_supplier_code",
        ),
    )
    op.create_index(
        "ix_suppliers_network_id", "suppliers", ["network_id"]
    )

    op.create_table(
        "warehouses",
        sa.Column("id", sa.String(length=64), primary_key=True),
        sa.Column("network_id", sa.String(length=64), nullable=False),
        sa.Column("warehouse_code", sa.String(length=64), nullable=False),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("region", sa.String(length=128), nullable=True),
        sa.Column("capacity_units", sa.Float(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("CURRENT_TIMESTAMP"),
        ),
        sa.ForeignKeyConstraint(
            ["network_id"],
            ["supply_networks.id"],
            name="fk_warehouses_network_id",
            ondelete="RESTRICT",
        ),
        sa.CheckConstraint(
            "capacity_units IS NULL OR capacity_units >= 0",
            name="ck_warehouses_capacity_units_non_negative",
        ),
        sa.UniqueConstraint(
            "network_id",
            "warehouse_code",
            name="uq_warehouses_network_id_warehouse_code",
        ),
    )
    op.create_index(
        "ix_warehouses_network_id", "warehouses", ["network_id"]
    )

    op.create_table(
        "carriers",
        sa.Column("id", sa.String(length=64), primary_key=True),
        sa.Column("network_id", sa.String(length=64), nullable=False),
        sa.Column("carrier_code", sa.String(length=64), nullable=False),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("service_level", sa.String(length=64), nullable=True),
        sa.Column("reliability_score", sa.Float(), nullable=True),
        sa.Column("avg_delay_hours", sa.Float(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("CURRENT_TIMESTAMP"),
        ),
        sa.ForeignKeyConstraint(
            ["network_id"],
            ["supply_networks.id"],
            name="fk_carriers_network_id",
            ondelete="RESTRICT",
        ),
        sa.CheckConstraint(
            "reliability_score IS NULL OR ("
            "reliability_score >= 0 AND reliability_score <= 1)",
            name="ck_carriers_reliability_score_unit_interval",
        ),
        sa.CheckConstraint(
            "avg_delay_hours IS NULL OR avg_delay_hours >= 0",
            name="ck_carriers_avg_delay_hours_non_negative",
        ),
        sa.UniqueConstraint(
            "network_id",
            "carrier_code",
            name="uq_carriers_network_id_carrier_code",
        ),
    )
    op.create_index(
        "ix_carriers_network_id", "carriers", ["network_id"]
    )

    op.create_table(
        "customer_zones",
        sa.Column("id", sa.String(length=64), primary_key=True),
        sa.Column("network_id", sa.String(length=64), nullable=False),
        sa.Column("zone_code", sa.String(length=64), nullable=False),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("region", sa.String(length=128), nullable=True),
        sa.Column("priority_segment", sa.String(length=64), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("CURRENT_TIMESTAMP"),
        ),
        sa.ForeignKeyConstraint(
            ["network_id"],
            ["supply_networks.id"],
            name="fk_customer_zones_network_id",
            ondelete="RESTRICT",
        ),
        sa.UniqueConstraint(
            "network_id",
            "zone_code",
            name="uq_customer_zones_network_id_zone_code",
        ),
    )
    op.create_index(
        "ix_customer_zones_network_id",
        "customer_zones",
        ["network_id"],
    )

    op.create_table(
        "inventory",
        sa.Column("id", sa.String(length=64), primary_key=True),
        sa.Column("network_id", sa.String(length=64), nullable=False),
        sa.Column("warehouse_id", sa.String(length=64), nullable=False),
        sa.Column("sku", sa.String(length=64), nullable=False),
        sa.Column("quantity_on_hand", sa.Float(), nullable=False),
        sa.Column("reorder_point", sa.Float(), nullable=True),
        sa.Column("safety_stock", sa.Float(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("CURRENT_TIMESTAMP"),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("CURRENT_TIMESTAMP"),
        ),
        sa.ForeignKeyConstraint(
            ["network_id"],
            ["supply_networks.id"],
            name="fk_inventory_network_id",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["warehouse_id"],
            ["warehouses.id"],
            name="fk_inventory_warehouse_id",
            ondelete="RESTRICT",
        ),
        sa.CheckConstraint(
            "quantity_on_hand >= 0",
            name="ck_inventory_quantity_on_hand_non_negative",
        ),
        sa.CheckConstraint(
            "reorder_point IS NULL OR reorder_point >= 0",
            name="ck_inventory_reorder_point_non_negative",
        ),
        sa.CheckConstraint(
            "safety_stock IS NULL OR safety_stock >= 0",
            name="ck_inventory_safety_stock_non_negative",
        ),
        sa.UniqueConstraint(
            "warehouse_id",
            "sku",
            name="uq_inventory_warehouse_id_sku",
        ),
    )
    op.create_index(
        "ix_inventory_network_id", "inventory", ["network_id"]
    )
    op.create_index(
        "ix_inventory_warehouse_id", "inventory", ["warehouse_id"]
    )

    op.create_table(
        "cost_policies",
        sa.Column("id", sa.String(length=64), primary_key=True),
        sa.Column("network_id", sa.String(length=64), nullable=False),
        sa.Column("policy_name", sa.String(length=255), nullable=False),
        sa.Column("action_type", sa.String(length=32), nullable=False),
        sa.Column("cost_parameters_json", JSONB(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("CURRENT_TIMESTAMP"),
        ),
        sa.ForeignKeyConstraint(
            ["network_id"],
            ["supply_networks.id"],
            name="fk_cost_policies_network_id",
            ondelete="RESTRICT",
        ),
        sa.CheckConstraint(
            _in_clause("action_type", _COST_POLICY_ACTION_TYPES),
            name="ck_cost_policies_action_type",
        ),
        sa.UniqueConstraint(
            "network_id",
            "policy_name",
            "action_type",
            name="uq_cost_policies_network_id_policy_name_action_type",
        ),
    )
    op.create_index(
        "ix_cost_policies_network_id",
        "cost_policies",
        ["network_id"],
    )

    op.create_table(
        "sla_policies",
        sa.Column("id", sa.String(length=64), primary_key=True),
        sa.Column("network_id", sa.String(length=64), nullable=False),
        sa.Column("policy_name", sa.String(length=255), nullable=False),
        sa.Column(
            "customer_zone_id", sa.String(length=64), nullable=True
        ),
        sa.Column("priority_segment", sa.String(length=64), nullable=True),
        sa.Column("target_hours", sa.Float(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("CURRENT_TIMESTAMP"),
        ),
        sa.ForeignKeyConstraint(
            ["network_id"],
            ["supply_networks.id"],
            name="fk_sla_policies_network_id",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["customer_zone_id"],
            ["customer_zones.id"],
            name="fk_sla_policies_customer_zone_id",
            ondelete="RESTRICT",
        ),
        sa.CheckConstraint(
            "target_hours >= 0",
            name="ck_sla_policies_target_hours_non_negative",
        ),
        sa.UniqueConstraint(
            "network_id",
            "policy_name",
            name="uq_sla_policies_network_id_policy_name",
        ),
    )
    op.create_index(
        "ix_sla_policies_network_id",
        "sla_policies",
        ["network_id"],
    )
    op.create_index(
        "ix_sla_policies_customer_zone_id",
        "sla_policies",
        ["customer_zone_id"],
    )


def downgrade() -> None:
    # FK-safe reverse order: drop tables that reference others first.
    # `sla_policies` -> customer_zones, supply_networks
    # `cost_policies` -> supply_networks
    # `inventory` -> warehouses, supply_networks
    # `customer_zones` -> supply_networks
    # `carriers` -> supply_networks
    # `warehouses` -> supply_networks
    # `suppliers` -> supply_networks
    # `supply_networks` -> organizations
    op.drop_index(
        "ix_sla_policies_customer_zone_id", table_name="sla_policies"
    )
    op.drop_index(
        "ix_sla_policies_network_id", table_name="sla_policies"
    )
    op.drop_table("sla_policies")

    op.drop_index(
        "ix_cost_policies_network_id", table_name="cost_policies"
    )
    op.drop_table("cost_policies")

    op.drop_index(
        "ix_inventory_warehouse_id", table_name="inventory"
    )
    op.drop_index(
        "ix_inventory_network_id", table_name="inventory"
    )
    op.drop_table("inventory")

    op.drop_index(
        "ix_customer_zones_network_id", table_name="customer_zones"
    )
    op.drop_table("customer_zones")

    op.drop_index(
        "ix_carriers_network_id", table_name="carriers"
    )
    op.drop_table("carriers")

    op.drop_index(
        "ix_warehouses_network_id", table_name="warehouses"
    )
    op.drop_table("warehouses")

    op.drop_index(
        "ix_suppliers_network_id", table_name="suppliers"
    )
    op.drop_table("suppliers")

    op.drop_index(
        "ix_supply_networks_organization_id",
        table_name="supply_networks",
    )
    op.drop_table("supply_networks")
