"""Operations API supply-network routes.

Surface as of M6.4:

M6.2 — top-level supply-network surface:
- `POST /ops/networks` — create one supply network. Requires
  `X-Demo-User-Email`; writes one `supply_networks` row plus
  exactly one generalized audit row
  (`event_name="network.created"`,
  `entity_type="SUPPLY_NETWORK"`, `entity_id=<network_id>`,
  `incident_id=NULL`).
- `GET /ops/networks` — list networks with optional
  `organization_id` / `include_inactive` filters.
- `GET /ops/networks/{network_id}` — read one network by id.

M6.4 — read-only child-resource lists, scoped under a network:
- `GET /ops/networks/{network_id}/warehouses`
- `GET /ops/networks/{network_id}/inventory`
- `GET /ops/networks/{network_id}/suppliers`
- `GET /ops/networks/{network_id}/carriers`
- `GET /ops/networks/{network_id}/customer-zones`

M6.7 — operator-triggered stockout-incident generation, scoped
under a network:
- `POST /ops/networks/{network_id}/stockout-incidents` — generate
  one stockout incident from one M6.5 candidate. Requires
  `X-Demo-User-Email`; writes one `incidents` row + one `events`
  row + one incident-scoped `audit_logs` row. Wraps the M6.6
  service.

Out of scope:

- No PUT / PATCH / DELETE.
- No child create / update / delete.
- No cost-policy / SLA-policy routes (their JSON / targeting
  semantics need a dedicated contract before exposing them).
- No CSV / JSON import, no mock webhook, no twin-driven incident
  generation, no twin-context recommendation update.
- No `incidents.network_id` FK.
- No frontend, no real LLM, no production auth, no carrier-delay
  support, no evidence export.

Per the existing M2/M3/M5 convention, read routes do not require
`X-Demo-User-Email`; only writes require demo identity. Per
ADR-003 routes generate IDs and call services; services own the
business logic; the request-time DB dependency owns transaction
boundaries.

Route ordering: FastAPI matches the more specific path templates
(`/ops/networks/{network_id}/warehouses`, etc.) before the
catch-all `/ops/networks/{network_id}` automatically because each
template is a distinct path string in the routing trie. The route
ordering test (`test_network_detail_still_returns_network_not_child`
in `test_network_child_read_api_m6.py`) re-asserts this so a
future move of decorator order cannot accidentally swallow the
child routes into the parent detail handler.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend_ops.app.api.dependencies import resolve_demo_user
from backend_ops.app.core.exceptions import ConflictError
from backend_ops.app.db.dependencies import get_db_session
from backend_ops.app.models.identity import User
from backend_ops.app.schemas.network import (
    CarrierRead,
    CreateSupplyNetworkRequest,
    CreateSupplyNetworkResponse,
    CustomerZoneRead,
    GetSupplyNetworkResponse,
    InventoryRead,
    ListCarriersResponse,
    ListCustomerZonesResponse,
    ListInventoryResponse,
    ListSuppliersResponse,
    ListSupplyNetworksResponse,
    ListWarehousesResponse,
    SupplierRead,
    SupplyNetworkRead,
    WarehouseRead,
)
from backend_ops.app.schemas.operations import IncidentRead
from backend_ops.app.schemas.stockout_candidates import (
    GenerateStockoutIncidentRequest,
    GenerateStockoutIncidentResponse,
    ListStockoutCandidatesResponse,
    StockoutCandidateRead,
)
from backend_ops.app.services import networks as networks_service
from backend_ops.app.services import (
    stockout_candidates as stockout_candidates_service,
)
from backend_ops.app.services import (
    stockout_generation as stockout_generation_service,
)
from backend_ops.app.services.networks import (
    REASON_NETWORK_NAME_ALREADY_EXISTS,
)

router = APIRouter(prefix="/ops/networks", tags=["networks"])


@router.post(
    "",
    response_model=CreateSupplyNetworkResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_supply_network(
    request: CreateSupplyNetworkRequest,
    user: User = Depends(resolve_demo_user),
    session: Session = Depends(get_db_session),
) -> CreateSupplyNetworkResponse:
    """Create one supply network for the actor user's organization.

    Demo identity is resolved from the `X-Demo-User-Email` header
    (ADR-005); missing / unknown / inactive users get 401 from the
    dependency. The created row's `organization_id` is the actor
    user's `organization_id` — clients are not allowed to override
    it (the request schema rejects an `organization_id` field with
    422).

    Errors:
    - Missing / unknown / inactive demo user → 401 from
      `resolve_demo_user`.
    - Duplicate `(organization_id, name)` → 409 with closed reason
      `NETWORK_NAME_ALREADY_EXISTS`.
    - Schema-level validation (blank name, too-long fields, stray
      keys) → 422 from Pydantic before the request reaches the
      service.
    - DB-level uniqueness collision → defensive 409 via local
      `IntegrityError` translation (practically unreachable: the
      service performs an explicit lookup first).
    """
    try:
        result = networks_service.create_supply_network(
            session,
            name=request.name,
            description=request.description,
            is_active=request.is_active,
            actor_user=user,
        )
    except IntegrityError as exc:  # pragma: no cover - defensive
        raise ConflictError(
            REASON_NETWORK_NAME_ALREADY_EXISTS
        ) from exc

    return CreateSupplyNetworkResponse(
        network=SupplyNetworkRead.model_validate(result.network),
        audit_log_id=result.audit_log.id,
    )


@router.get("", response_model=ListSupplyNetworksResponse)
def list_supply_networks(
    organization_id: str | None = Query(default=None),
    include_inactive: bool = Query(default=True),
    session: Session = Depends(get_db_session),
) -> ListSupplyNetworksResponse:
    """List supply networks with simple equality filters.

    Read route: no `X-Demo-User-Email` required (matches the M2
    queue / detail / audit-timeline read convention). Filters are
    AND-combined; a `None` `organization_id` is ignored.
    `include_inactive` defaults to `True` so the demo seed (when
    M6.9 lands) does not have to opt rows back in.
    """
    rows = networks_service.list_supply_networks(
        session,
        organization_id=organization_id,
        include_inactive=include_inactive,
    )
    items = [SupplyNetworkRead.model_validate(row) for row in rows]
    return ListSupplyNetworksResponse(items=items, count=len(items))


@router.get(
    "/{network_id}", response_model=GetSupplyNetworkResponse
)
def get_supply_network(
    network_id: str,
    session: Session = Depends(get_db_session),
) -> GetSupplyNetworkResponse:
    """Return one supply network by id.

    Raises `NotFoundError` (mapped to 404 by the app-level handler)
    when no network with the given id exists. Child resources
    (suppliers, warehouses, …) are exposed via their dedicated
    `GET /ops/networks/{network_id}/<child>` routes (M6.4) and
    are intentionally NOT bundled into this detail response.
    """
    network = networks_service.get_supply_network_or_raise(session, network_id)
    return GetSupplyNetworkResponse(
        network=SupplyNetworkRead.model_validate(network)
    )


# ---------------------------------------------------------------------------
# M6.4 — read-only child-resource list routes.
#
# Each route:
# - is GET-only;
# - does not require `X-Demo-User-Email` (matches the existing M2
#   read-route convention);
# - delegates parent-existence verification + ordering + repo
#   access to the matching service function;
# - returns a `Listed<Child>Response` with the closed M6.1
#   `<Child>Read` shape;
# - returns 404 (`NotFoundError` -> app-level handler) when the
#   parent network does not exist;
# - writes no audit row, mutates no row.
# ---------------------------------------------------------------------------


@router.get(
    "/{network_id}/warehouses",
    response_model=ListWarehousesResponse,
)
def list_network_warehouses(
    network_id: str,
    session: Session = Depends(get_db_session),
) -> ListWarehousesResponse:
    rows = networks_service.list_warehouses_for_network(session, network_id)
    items = [WarehouseRead.model_validate(row) for row in rows]
    return ListWarehousesResponse(
        network_id=network_id, warehouses=items, count=len(items)
    )


@router.get(
    "/{network_id}/inventory",
    response_model=ListInventoryResponse,
)
def list_network_inventory(
    network_id: str,
    session: Session = Depends(get_db_session),
) -> ListInventoryResponse:
    rows = networks_service.list_inventory_for_network(session, network_id)
    items = [InventoryRead.model_validate(row) for row in rows]
    return ListInventoryResponse(
        network_id=network_id, inventory=items, count=len(items)
    )


@router.get(
    "/{network_id}/suppliers",
    response_model=ListSuppliersResponse,
)
def list_network_suppliers(
    network_id: str,
    session: Session = Depends(get_db_session),
) -> ListSuppliersResponse:
    rows = networks_service.list_suppliers_for_network(session, network_id)
    items = [SupplierRead.model_validate(row) for row in rows]
    return ListSuppliersResponse(
        network_id=network_id, suppliers=items, count=len(items)
    )


@router.get(
    "/{network_id}/carriers",
    response_model=ListCarriersResponse,
)
def list_network_carriers(
    network_id: str,
    session: Session = Depends(get_db_session),
) -> ListCarriersResponse:
    rows = networks_service.list_carriers_for_network(session, network_id)
    items = [CarrierRead.model_validate(row) for row in rows]
    return ListCarriersResponse(
        network_id=network_id, carriers=items, count=len(items)
    )


@router.get(
    "/{network_id}/customer-zones",
    response_model=ListCustomerZonesResponse,
)
def list_network_customer_zones(
    network_id: str,
    session: Session = Depends(get_db_session),
) -> ListCustomerZonesResponse:
    rows = networks_service.list_customer_zones_for_network(
        session, network_id
    )
    items = [CustomerZoneRead.model_validate(row) for row in rows]
    return ListCustomerZonesResponse(
        network_id=network_id, customer_zones=items, count=len(items)
    )


# ---------------------------------------------------------------------------
# M6.9 — read-only stockout candidate list route.
#
# Wraps the M6.5 route-free detector. The route is the thinnest
# possible adapter: it delegates parent-existence and detection to
# `detect_stockout_candidates` and translates the dataclass result
# into the existing `ListStockoutCandidatesResponse` schema. Per the
# M2/M3/M5/M6.2/M6.4 read-route convention, no demo identity header
# is required and no audit row is written.
#
# Errors:
# - Unknown `network_id` → 404 (`NotFoundError` -> app handler).
# - Empty list (no low-stock inventory) is a valid 200 response.
# ---------------------------------------------------------------------------


@router.get(
    "/{network_id}/stockout-candidates",
    response_model=ListStockoutCandidatesResponse,
)
def list_network_stockout_candidates(
    network_id: str,
    session: Session = Depends(get_db_session),
) -> ListStockoutCandidatesResponse:
    candidates = stockout_candidates_service.detect_stockout_candidates(
        session, network_id
    )
    items = [StockoutCandidateRead.model_validate(c) for c in candidates]
    return ListStockoutCandidatesResponse(
        network_id=network_id, candidates=items, count=len(items)
    )


# ---------------------------------------------------------------------------
# M6.7 — operator-triggered stockout-incident generation route.
#
# Wraps the existing M6.6 route-free service. The route is the
# thinnest possible adapter:
# - resolves the demo user via the existing dependency (ADR-005);
# - delegates parent-existence / candidate-validation / duplicate
#   guard / write to `generate_stockout_incident_from_candidate`;
# - never calls `commit` / `rollback` (the FastAPI DB dependency
#   owns the transaction);
# - returns 201 with `GenerateStockoutIncidentResponse` on success.
#
# Errors:
# - Missing / unknown / inactive demo user → 401 from
#   `resolve_demo_user`.
# - Unknown `network_id` → 404 (`NotFoundError` -> app handler).
# - Unknown `candidate_id` → 409 with closed reason
#   `STOCKOUT_CANDIDATE_NOT_FOUND` (the M6.6 service raises
#   `ConflictError` and the app handler maps it to 409).
# - Duplicate active candidate → 409 with closed reason
#   `STOCKOUT_CANDIDATE_ALREADY_HAS_ACTIVE_INCIDENT`.
# - Schema validation (blank / too-long / stray-key request body)
#   → 422 from Pydantic before the request reaches the service.
# ---------------------------------------------------------------------------


@router.post(
    "/{network_id}/stockout-incidents",
    response_model=GenerateStockoutIncidentResponse,
    status_code=status.HTTP_201_CREATED,
)
def generate_stockout_incident(
    network_id: str,
    request: GenerateStockoutIncidentRequest,
    user: User = Depends(resolve_demo_user),
    session: Session = Depends(get_db_session),
) -> GenerateStockoutIncidentResponse:
    """Generate one stockout incident from one M6.5 candidate.

    Per the M6.7 contract (`docs/product/M6_7_STOCKOUT_INCIDENT_GENERATION_ROUTE_CONTRACT.md`)
    this is the thinnest possible HTTP wrapper around the M6.6
    route-free `generate_stockout_incident_from_candidate` service.
    Demo identity (`X-Demo-User-Email`) attributes the audit row;
    the path's `network_id` is the source of truth — clients
    cannot supply a `network_id` field in the request body.
    """
    result = stockout_generation_service.generate_stockout_incident_from_candidate(
        session,
        network_id=network_id,
        candidate_id=request.candidate_id,
        actor_user=user,
    )
    return GenerateStockoutIncidentResponse(
        network_id=network_id,
        incident=IncidentRead.model_validate(result.incident),
        event_id=result.event.id,
        candidate_id=result.candidate.candidate_id,
        audit_log_id=result.audit_log.id,
    )
