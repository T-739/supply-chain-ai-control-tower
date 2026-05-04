"""Supply-network service.

M6.2 surface:
- `create_supply_network` — persist one `SupplyNetwork` row plus
  exactly one generalized audit row
  (`event_name="network.created"`, `entity_type="SUPPLY_NETWORK"`,
  `entity_id=<network_id>`, `incident_id=NULL`).
- `list_supply_networks` — thin pass-through over the repository.
- `get_supply_network_or_raise` — lookup helper that raises
  `NotFoundError` (mapped to 404) when the row is missing.

Out of scope in M6.2:
- supplier / warehouse / carrier / customer-zone / inventory CRUD;
- cost-policy / SLA-policy create / update semantics;
- update / delete on `supply_networks`;
- CSV / JSON import, mock webhook, twin-driven incident
  generation, twin-context recommendation;
- `incidents.network_id` FK.

Per ADR-003 services do not commit / rollback; the FastAPI
request-time DB dependency owns transaction boundaries. Per
ADR-005 the operator identity is the seeded user resolved via
`X-Demo-User-Email`; the service accepts the resolved `User`
directly so it can record the actor on the audit row without
re-doing demo identity resolution.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from sqlalchemy.orm import Session

from backend_ops.app.core import ids
from backend_ops.app.core.exceptions import ConflictError, NotFoundError
from backend_ops.app.models.identity import User
from backend_ops.app.models.network import (
    Carrier,
    CustomerZone,
    Inventory,
    Supplier,
    SupplyNetwork,
    Warehouse,
)
from backend_ops.app.models.operations import (
    AUDIT_ENTITY_SUPPLY_NETWORK,
    AuditLog,
)
from backend_ops.app.repositories import networks as networks_repo
from backend_ops.app.services import audit as audit_service

# Closed audit-event vocabulary for supply-network writes. M6.2 only
# emits `network.created`; future supply-network mutations introduce
# their own closed event names.
NETWORK_CREATED_AUDIT_NAME = "network.created"

# Closed reason codes the service raises into the route layer.
REASON_NETWORK_NAME_ALREADY_EXISTS = "NETWORK_NAME_ALREADY_EXISTS"


@dataclass(frozen=True)
class CreatedSupplyNetwork:
    """Bundle returned by `create_supply_network`.

    Carries the persisted network ORM row (post-flush so server
    defaults are populated) plus the matching audit row. The route
    translates this into a `CreateSupplyNetworkResponse`.
    """

    network: SupplyNetwork
    audit_log: AuditLog


def get_supply_network_or_raise(
    session: Session, network_id: str
) -> SupplyNetwork:
    network = networks_repo.get_supply_network_by_id(session, network_id)
    if network is None:
        raise NotFoundError(
            f"supply network {network_id!r} not found"
        )
    return network


def list_supply_networks(
    session: Session,
    *,
    organization_id: str | None = None,
    include_inactive: bool = True,
) -> list[SupplyNetwork]:
    """Return supply networks ordered most-recent-first.

    Thin pass-through over `networks_repo.list_supply_networks` so
    the route layer keeps a service seam (matching the rest of the
    M2/M3/M5 design).
    """
    rows: Sequence[SupplyNetwork] = networks_repo.list_supply_networks(
        session,
        organization_id=organization_id,
        include_inactive=include_inactive,
    )
    return list(rows)


def create_supply_network(
    session: Session,
    *,
    name: str,
    description: str | None,
    is_active: bool,
    actor_user: User,
    network_id: str | None = None,
    audit_log_id: str | None = None,
) -> CreatedSupplyNetwork:
    """Persist one supply network row plus exactly one audit row.

    The `organization_id` for the new row is taken from the
    resolved demo user (`actor_user.organization_id`) per ADR-005:
    v0.1 has no production tenant boundary and the operator's
    organization_id is the only authoritative source. Clients are
    intentionally not allowed to override this — the create
    request schema rejects an `organization_id` field.

    Duplicate `(organization_id, name)` raises `ConflictError(
    "NETWORK_NAME_ALREADY_EXISTS")`. The matching DB-level UNIQUE
    constraint is `uq_supply_networks_organization_id_name`
    (M6.1); the service-side check fires first so the route can
    return a closed reason code without translating IntegrityError.

    The audit row uses the M6.2.0 generalized non-incident scope:
    - `incident_id = None`
    - `entity_type = "SUPPLY_NETWORK"`
    - `entity_id = <new network id>`
    - `actor_type = "USER"`, `actor_id = actor_user.id`

    Does not commit / rollback. The session is flushed once at the
    end so the route can serialize the row's server-default
    timestamps.
    """
    organization_id = actor_user.organization_id

    existing = networks_repo.get_supply_network_by_org_and_name(
        session, organization_id=organization_id, name=name
    )
    if existing is not None:
        raise ConflictError(REASON_NETWORK_NAME_ALREADY_EXISTS)

    new_network_id = network_id or ids.generate_supply_network_id()
    new_audit_log_id = audit_log_id or ids.generate_audit_log_id()

    network = SupplyNetwork(
        id=new_network_id,
        organization_id=organization_id,
        name=name,
        description=description,
        is_active=is_active,
    )
    networks_repo.add_supply_network(session, network)

    audit_log = audit_service.append_audit_log(
        session,
        audit_log_id=new_audit_log_id,
        actor_type="USER",
        actor_id=actor_user.id,
        event_name=NETWORK_CREATED_AUDIT_NAME,
        entity_type=AUDIT_ENTITY_SUPPLY_NETWORK,
        entity_id=new_network_id,
        before_json=None,
        after_json={
            "network_id": new_network_id,
            "organization_id": organization_id,
            "name": name,
            "description": description,
            "is_active": is_active,
        },
    )

    # Flush so server-default timestamps populate on the ORM rows
    # before the route serializes them. Flush is not commit; the
    # FastAPI dependency still owns transaction boundaries.
    session.flush()
    return CreatedSupplyNetwork(network=network, audit_log=audit_log)


# ---------------------------------------------------------------------------
# M6.4 — read-only child list services.
#
# Every helper:
# - verifies the parent supply network exists (raising
#   `NotFoundError` -> 404 when it does not);
# - calls the matching repository helper;
# - returns a `list[...]` (never `None`); an empty list is valid
#   when the parent network exists but has no children;
# - writes no audit row;
# - mutates no state;
# - does not require demo identity (the route layer does not call
#   `resolve_demo_user`, matching the existing read-route
#   convention).
# ---------------------------------------------------------------------------


def list_warehouses_for_network(
    session: Session, network_id: str
) -> list[Warehouse]:
    get_supply_network_or_raise(session, network_id)
    return list(networks_repo.list_warehouses_for_network(session, network_id))


def list_inventory_for_network(
    session: Session, network_id: str
) -> list[Inventory]:
    get_supply_network_or_raise(session, network_id)
    return list(networks_repo.list_inventory_for_network(session, network_id))


def list_suppliers_for_network(
    session: Session, network_id: str
) -> list[Supplier]:
    get_supply_network_or_raise(session, network_id)
    return list(networks_repo.list_suppliers_for_network(session, network_id))


def list_carriers_for_network(
    session: Session, network_id: str
) -> list[Carrier]:
    get_supply_network_or_raise(session, network_id)
    return list(networks_repo.list_carriers_for_network(session, network_id))


def list_customer_zones_for_network(
    session: Session, network_id: str
) -> list[CustomerZone]:
    get_supply_network_or_raise(session, network_id)
    return list(
        networks_repo.list_customer_zones_for_network(session, network_id)
    )
