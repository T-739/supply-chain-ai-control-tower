"""Pydantic v2 read schemas for the M6.1 configurable-twin tables.

Per ADR-003, schemas are independent of SQLAlchemy models. This
module MUST NOT import from `backend_ops.app.models.*` or any
SQLAlchemy class. Field constraints and the `action_type` Literal
mirror the model-level CHECK constraints; the duplication is
intentional — the constraint guards the DB, the schema guards the
API.

Read-only in M6.1: only `*Read` shapes for the eight new tables.
Write/create schemas are deferred to M6.2 (network CRUD) and the
import slices that follow. See
`docs/product/M6_1_NETWORK_TABLES_FIELD_MAPPING.md` §6 for the
deferral rationale.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

CostPolicyActionType = Literal[
    "EXPEDITE", "TRANSFER", "COMPENSATE", "NO_ACTION"
]


class _ReadModel(BaseModel):
    model_config = ConfigDict(
        from_attributes=True, frozen=True, extra="forbid"
    )


class SupplyNetworkRead(_ReadModel):
    """Read-shape for one `supply_networks` row.

    Field-for-field with RFC §10.2 + the M6.1 field-mapping doc.
    `description` may be `None` (the column is nullable).
    """

    id: str
    organization_id: str
    name: str = Field(min_length=1, max_length=255)
    description: str | None = Field(default=None, max_length=500)
    is_active: bool
    created_at: datetime
    updated_at: datetime


class SupplierRead(_ReadModel):
    """Read-shape for one `suppliers` row."""

    id: str
    network_id: str
    supplier_code: str = Field(min_length=1, max_length=64)
    name: str = Field(min_length=1, max_length=255)
    region: str | None = Field(default=None, max_length=128)
    lead_time_days: float | None = Field(default=None, ge=0)
    reliability_score: float | None = Field(default=None, ge=0, le=1)
    created_at: datetime


class WarehouseRead(_ReadModel):
    """Read-shape for one `warehouses` row."""

    id: str
    network_id: str
    warehouse_code: str = Field(min_length=1, max_length=64)
    name: str = Field(min_length=1, max_length=255)
    region: str | None = Field(default=None, max_length=128)
    capacity_units: float | None = Field(default=None, ge=0)
    created_at: datetime


class CarrierRead(_ReadModel):
    """Read-shape for one `carriers` row."""

    id: str
    network_id: str
    carrier_code: str = Field(min_length=1, max_length=64)
    name: str = Field(min_length=1, max_length=255)
    service_level: str | None = Field(default=None, max_length=64)
    reliability_score: float | None = Field(default=None, ge=0, le=1)
    avg_delay_hours: float | None = Field(default=None, ge=0)
    created_at: datetime


class CustomerZoneRead(_ReadModel):
    """Read-shape for one `customer_zones` row."""

    id: str
    network_id: str
    zone_code: str = Field(min_length=1, max_length=64)
    name: str = Field(min_length=1, max_length=255)
    region: str | None = Field(default=None, max_length=128)
    priority_segment: str | None = Field(default=None, max_length=64)
    created_at: datetime


class InventoryRead(_ReadModel):
    """Read-shape for one `inventory` row."""

    id: str
    network_id: str
    warehouse_id: str
    sku: str = Field(min_length=1, max_length=64)
    quantity_on_hand: float = Field(ge=0)
    reorder_point: float | None = Field(default=None, ge=0)
    safety_stock: float | None = Field(default=None, ge=0)
    created_at: datetime
    updated_at: datetime


class CostPolicyRead(_ReadModel):
    """Read-shape for one `cost_policies` row.

    The `action_type` field is the closed v0.1 vocabulary
    (`EXPEDITE`, `TRANSFER`, `COMPENSATE`, `NO_ACTION`). The matching
    DB CHECK constraint is `ck_cost_policies_action_type`.
    """

    id: str
    network_id: str
    policy_name: str = Field(min_length=1, max_length=255)
    action_type: CostPolicyActionType
    cost_parameters_json: dict[str, Any]
    created_at: datetime


class SlaPolicyRead(_ReadModel):
    """Read-shape for one `sla_policies` row.

    `customer_zone_id` is nullable — a global SLA policy that does
    not target a specific zone can omit it. `target_hours` must be
    non-negative both at the schema layer (`Field(ge=0)`) and at
    the DB layer (`ck_sla_policies_target_hours_non_negative`).
    """

    id: str
    network_id: str
    policy_name: str = Field(min_length=1, max_length=255)
    customer_zone_id: str | None = None
    priority_segment: str | None = Field(default=None, max_length=64)
    target_hours: float = Field(ge=0)
    created_at: datetime


# --- M6.2 — top-level supply_networks API shapes -----------------------------
#
# Per ADR-003 these write/response shapes are independent of the
# SQLAlchemy model. Per the M6.2 contract:
#
# - `organization_id` is **not** accepted from the client; the
#   service derives it from the resolved demo user's
#   `organization_id` (ADR-005). The closed write schema rejects a
#   stray `organization_id` field with 422.
# - `id`, `created_at`, `updated_at`, child resources (suppliers,
#   warehouses, carriers, customer_zones, inventory, cost_policies,
#   sla_policies), oracle-truth fields, and LLM fields are also
#   rejected with 422 via `extra="forbid"`.


class _WriteModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class CreateSupplyNetworkRequest(_WriteModel):
    """Body for `POST /ops/networks`.

    Closed-input rules:
    - `name` non-empty, max 255.
    - `description` optional, max 500.
    - `is_active` optional bool, default `True`.
    - No other field is accepted.
    """

    name: str = Field(min_length=1, max_length=255)
    description: str | None = Field(default=None, max_length=500)
    is_active: bool = True


class CreateSupplyNetworkResponse(BaseModel):
    """Response body for `POST /ops/networks`.

    Returns the persisted `SupplyNetworkRead` plus the audit-log id
    so a caller can correlate the create with its
    `network.created` audit row.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    network: SupplyNetworkRead
    audit_log_id: str


class ListSupplyNetworksResponse(BaseModel):
    """Response body for `GET /ops/networks`.

    Carries the result rows plus a count. Pagination is deferred —
    M6.2 only ships create / list / detail; pagination follows the
    incident queue's pattern, which also defers it.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    items: list[SupplyNetworkRead]
    count: int


class GetSupplyNetworkResponse(BaseModel):
    """Response body for `GET /ops/networks/{network_id}`.

    Carries the persisted `SupplyNetworkRead`. Child resources
    (suppliers, warehouses, carriers, customer_zones, inventory,
    cost_policies, sla_policies) are intentionally NOT included —
    their CRUD slices land in M6.2.x / M6.3+.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    network: SupplyNetworkRead


# --- M6.4 — child-resource list response shapes ------------------------------
#
# Read-only response shapes for the five new
# `GET /ops/networks/{network_id}/<child>` routes. Every shape:
#
# - is `extra="forbid"` so a stray field (oracle-truth, LLM, write
#   payload) cannot leak through serialisation;
# - carries the parent `network_id` for cross-checking and an
#   explicit `count` matching the M2.3 incident-list pattern;
# - lists only the matching M6.1 read schema (`WarehouseRead`,
#   `InventoryRead`, etc.), which itself rejects child write
#   fields and L1 / LLM keys;
# - does **not** include cost_policies or sla_policies — those
#   are deferred per the M6.4 contract until their JSON / targeting
#   semantics are pinned.


class ListWarehousesResponse(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    network_id: str
    warehouses: list[WarehouseRead]
    count: int


class ListInventoryResponse(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    network_id: str
    inventory: list[InventoryRead]
    count: int


class ListSuppliersResponse(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    network_id: str
    suppliers: list[SupplierRead]
    count: int


class ListCarriersResponse(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    network_id: str
    carriers: list[CarrierRead]
    count: int


class ListCustomerZonesResponse(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    network_id: str
    customer_zones: list[CustomerZoneRead]
    count: int
