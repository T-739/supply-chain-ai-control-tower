"""Supply-network repository — insert / read only.

Per `PRODUCTIZATION_BOUNDARY.md` and the M6.1 / M6.2 / M6.3 / M6.4
closeouts, the configurable-twin surface grows deliberately narrow:

- M6.2 added insert + read helpers for top-level `supply_networks`.
- M6.3 seeded child rows for the configurable-twin tables
  (`suppliers`, `warehouses`, `carriers`, `customer_zones`,
  `inventory`, `cost_policies`, `sla_policies`) without exposing
  any read API.
- M6.4 adds **read-only** child list helpers for the five tables
  the operator / a future stockout-generation slice / a future
  twin-context recommendation slice needs to inspect (everything
  except `cost_policies` and `sla_policies`, which are deferred
  per the M6.4 contract until their JSON / targeting semantics are
  pinned).

Repositories never commit or roll back; the request-time DB
dependency owns transaction boundaries. No update / patch / delete
helper exists in this module.
"""

from __future__ import annotations

from collections.abc import Sequence

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend_ops.app.models.network import (
    Carrier,
    CustomerZone,
    Inventory,
    Supplier,
    SupplyNetwork,
    Warehouse,
)


def add_supply_network(
    session: Session, network: SupplyNetwork
) -> SupplyNetwork:
    """Stage a `SupplyNetwork` row for insertion. The surrounding
    FastAPI dependency owns commit / rollback."""
    session.add(network)
    return network


def get_supply_network_by_id(
    session: Session, network_id: str
) -> SupplyNetwork | None:
    return session.get(SupplyNetwork, network_id)


def get_supply_network_by_org_and_name(
    session: Session, organization_id: str, name: str
) -> SupplyNetwork | None:
    """Lookup by the `(organization_id, name)` UNIQUE pair.

    The matching DB-level unique constraint is
    `uq_supply_networks_organization_id_name` (M6.1). This helper
    lets the service layer surface a closed-vocabulary 409 conflict
    (`NETWORK_NAME_ALREADY_EXISTS`) before the DB raises an
    `IntegrityError`.
    """
    stmt = select(SupplyNetwork).where(
        SupplyNetwork.organization_id == organization_id,
        SupplyNetwork.name == name,
    )
    return session.execute(stmt).scalar_one_or_none()


def list_supply_networks(
    session: Session,
    *,
    organization_id: str | None = None,
    include_inactive: bool = True,
) -> Sequence[SupplyNetwork]:
    """List supply networks with simple equality filters.

    Ordering is deterministic: most-recent first
    (`created_at DESC`), then `id ASC` as a tiebreaker. Pagination,
    text search, and joins are deferred to later slices; M6.2 only
    needs the queue read.
    """
    stmt = select(SupplyNetwork)
    if organization_id is not None:
        stmt = stmt.where(SupplyNetwork.organization_id == organization_id)
    if not include_inactive:
        stmt = stmt.where(SupplyNetwork.is_active.is_(True))
    stmt = stmt.order_by(
        SupplyNetwork.created_at.desc(), SupplyNetwork.id.asc()
    )
    return session.execute(stmt).scalars().all()


# ---------------------------------------------------------------------------
# M6.4 — read-only child list helpers.
#
# Every helper:
# - takes a `network_id` and returns the matching rows; the service
#   layer is responsible for verifying the parent network exists
#   before calling these (so an unknown id surfaces as 404, not as
#   an empty list);
# - orders rows deterministically by a stable code / composite tuple
#   so successive HTTP calls return the same shape;
# - never adds, mutates, or deletes a row;
# - never commits or rolls back.
# ---------------------------------------------------------------------------


def list_warehouses_for_network(
    session: Session, network_id: str
) -> Sequence[Warehouse]:
    stmt = (
        select(Warehouse)
        .where(Warehouse.network_id == network_id)
        .order_by(Warehouse.warehouse_code.asc(), Warehouse.id.asc())
    )
    return session.execute(stmt).scalars().all()


def list_inventory_for_network(
    session: Session, network_id: str
) -> Sequence[Inventory]:
    stmt = (
        select(Inventory)
        .where(Inventory.network_id == network_id)
        .order_by(
            Inventory.warehouse_id.asc(),
            Inventory.sku.asc(),
            Inventory.id.asc(),
        )
    )
    return session.execute(stmt).scalars().all()


def list_suppliers_for_network(
    session: Session, network_id: str
) -> Sequence[Supplier]:
    stmt = (
        select(Supplier)
        .where(Supplier.network_id == network_id)
        .order_by(Supplier.supplier_code.asc(), Supplier.id.asc())
    )
    return session.execute(stmt).scalars().all()


def list_carriers_for_network(
    session: Session, network_id: str
) -> Sequence[Carrier]:
    stmt = (
        select(Carrier)
        .where(Carrier.network_id == network_id)
        .order_by(Carrier.carrier_code.asc(), Carrier.id.asc())
    )
    return session.execute(stmt).scalars().all()


def list_customer_zones_for_network(
    session: Session, network_id: str
) -> Sequence[CustomerZone]:
    stmt = (
        select(CustomerZone)
        .where(CustomerZone.network_id == network_id)
        .order_by(CustomerZone.zone_code.asc(), CustomerZone.id.asc())
    )
    return session.execute(stmt).scalars().all()
