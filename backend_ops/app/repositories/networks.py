"""Supply-network repository — insert / read only.

Per `PRODUCTIZATION_BOUNDARY.md` and the M6.1 closeout audit, the
configurable-twin write surface starts deliberately narrow: this
repository exposes insert and read helpers for top-level
`supply_networks` only. Suppliers, warehouses, carriers,
customer_zones, inventory, cost_policies, and sla_policies remain
schema-only — they have no repository or service in M6.2.

Repositories never commit or roll back; the request-time DB
dependency owns transaction boundaries. No update / patch / delete
helper exists in this module — the M6.2 slice is create + list +
detail only.
"""

from __future__ import annotations

from collections.abc import Sequence

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend_ops.app.models.network import SupplyNetwork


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
