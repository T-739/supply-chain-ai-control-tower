"""Operations API supply-network routes (M6.2).

Surface added by this slice (deliberately narrow):

- `POST /ops/networks` — create one supply network. Requires
  `X-Demo-User-Email`; writes one `supply_networks` row plus
  exactly one generalized audit row
  (`event_name="network.created"`,
  `entity_type="SUPPLY_NETWORK"`, `entity_id=<network_id>`,
  `incident_id=NULL`).
- `GET /ops/networks` — list networks with optional
  `organization_id` / `include_inactive` filters.
- `GET /ops/networks/{network_id}` — read one network by id.

Out of scope:

- No PUT / PATCH / DELETE.
- No supplier / warehouse / carrier / customer-zone / inventory /
  cost-policy / SLA-policy routes.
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
    CreateSupplyNetworkRequest,
    CreateSupplyNetworkResponse,
    GetSupplyNetworkResponse,
    ListSupplyNetworksResponse,
    SupplyNetworkRead,
)
from backend_ops.app.services import networks as networks_service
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
    (suppliers, warehouses, …) are intentionally not included —
    their dedicated CRUD slices ship later.
    """
    network = networks_service.get_supply_network_or_raise(session, network_id)
    return GetSupplyNetworkResponse(
        network=SupplyNetworkRead.model_validate(network)
    )
