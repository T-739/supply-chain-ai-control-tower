"""Deterministic demo seed for the Operations API.

Pure data + a thin `seed_database(session)` wrapper. Per ADR-005 the
identity set is fixed; per ADR-007 the demo incident type is
`stockout`. All payloads are synthetic — this module MUST NOT read or
import the L1 research core (`data/cases/`, `evaluation.py`,
`action_code_mapper.py`).

Idempotency: every row carries a stable, application-generated primary
key, and `seed_database` writes via `session.merge()`. Re-running the
seed does not delete or truncate; it upserts the same rows back to the
canonical seed values (including timestamps).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

from sqlalchemy.orm import Session

from backend_ops.app.core.prompt_version_constants import (
    PROMPT_REGRESSION_PASSING,
    STOCKOUT_RECOMMENDER_CHANGE_NOTE,
    STOCKOUT_RECOMMENDER_PROMPT_ID,
    STOCKOUT_RECOMMENDER_PROMPT_VERSION,
    STOCKOUT_RECOMMENDER_PROMPT_VERSION_ID,
    STOCKOUT_RECOMMENDER_TARGET_AGENT,
)
from backend_ops.app.models import (
    AuditLog,
    Carrier,
    CostPolicy,
    CustomerZone,
    Event,
    HumanDecision,  # noqa: F401  (registered metadata even though unused here)
    Incident,
    Inventory,
    Organization,
    PromptVersion,
    Role,
    SlaPolicy,
    Supplier,
    SupplyNetwork,
    User,
    Warehouse,
)

# ---------------------------------------------------------------------------
# Fixed seed timestamps. Using constants (not datetime.now()) keeps
# `created_at` / `updated_at` deterministic across re-runs.
# ---------------------------------------------------------------------------

SEED_TIMESTAMP = datetime(2026, 5, 1, 12, 0, 0, tzinfo=timezone.utc)
SLA_DEADLINE = datetime(2026, 5, 2, 12, 0, 0, tzinfo=timezone.utc)

# ---------------------------------------------------------------------------
# Identity (ADR-005)
# ---------------------------------------------------------------------------

DEMO_ORGANIZATION: dict[str, Any] = {
    "id": "org_demo_control_tower",
    "name": "Demo Control Tower Org",
}

DEMO_ROLES: list[dict[str, Any]] = [
    {
        "id": "role_ops_manager",
        "name": "OPS_MANAGER",
        "description": "Operations manager — opens and triages incidents.",
    },
    {
        "id": "role_approver",
        "name": "APPROVER",
        "description": "Approver — signs APPROVE / REJECT / OVERRIDE.",
    },
    {
        "id": "role_admin",
        "name": "ADMIN",
        "description": "Admin — manages demo users and configuration.",
    },
]

DEMO_USERS: list[dict[str, Any]] = [
    {
        "id": "user_ops_manager",
        "email": "ops_manager@example.com",
        "display_name": "Ops Manager (Demo)",
        "role_id": "role_ops_manager",
        "organization_id": DEMO_ORGANIZATION["id"],
    },
    {
        "id": "user_approver",
        "email": "approver@example.com",
        "display_name": "Approver (Demo)",
        "role_id": "role_approver",
        "organization_id": DEMO_ORGANIZATION["id"],
    },
    {
        "id": "user_admin",
        "email": "admin@example.com",
        "display_name": "Admin (Demo)",
        "role_id": "role_admin",
        "organization_id": DEMO_ORGANIZATION["id"],
    },
]

# ---------------------------------------------------------------------------
# Stockout incidents (ADR-007). Six incidents — within the 5-10 range —
# including one full-walkthrough incident parked in WAITING_HUMAN so a
# later M3/M4/M5 demo can pick it up without first running the
# recommendation kernel.
# ---------------------------------------------------------------------------


def _stockout_payload(
    *,
    sku: str,
    requested_quantity: int,
    available_quantity: int,
    warehouse_id: str,
    customer_zone: str,
    order_id: str,
    sla_hours_remaining: int | None,
) -> dict[str, Any]:
    return {
        "sku": sku,
        "requested_quantity": requested_quantity,
        "available_quantity": available_quantity,
        "warehouse_id": warehouse_id,
        "customer_zone": customer_zone,
        "order_id": order_id,
        "sla_hours_remaining": sla_hours_remaining,
    }


DEMO_STOCKOUT_INCIDENTS: list[dict[str, Any]] = [
    {
        "id": "inc_stockout_001",
        "title": "Stockout: SKU-100 at WH-NORTH",
        "severity": "LOW",
        "status": "OPEN",
        "sla_deadline_at": None,
        "is_full_walkthrough": False,
        "initial_event": {
            "id": "evt_stockout_001_initial",
            "event_type": "stockout.detected",
            "source_type": "MANUAL",
            "payload_json": _stockout_payload(
                sku="SKU-100",
                requested_quantity=12,
                available_quantity=4,
                warehouse_id="WH-NORTH",
                customer_zone="ZONE-NE",
                order_id="ORD-1001",
                sla_hours_remaining=72,
            ),
        },
    },
    {
        "id": "inc_stockout_002",
        "title": "Stockout: SKU-200 at WH-EAST",
        "severity": "MEDIUM",
        "status": "OPEN",
        "sla_deadline_at": None,
        "is_full_walkthrough": False,
        "initial_event": {
            "id": "evt_stockout_002_initial",
            "event_type": "stockout.detected",
            "source_type": "MOCK_CONNECTOR",
            "payload_json": _stockout_payload(
                sku="SKU-200",
                requested_quantity=30,
                available_quantity=10,
                warehouse_id="WH-EAST",
                customer_zone="ZONE-MA",
                order_id="ORD-1002",
                sla_hours_remaining=36,
            ),
        },
    },
    {
        "id": "inc_stockout_003",
        "title": "Stockout: SKU-300 at WH-WEST (HIGH)",
        "severity": "HIGH",
        "status": "OPEN",
        "sla_deadline_at": SLA_DEADLINE,
        "is_full_walkthrough": False,
        "initial_event": {
            "id": "evt_stockout_003_initial",
            "event_type": "stockout.detected",
            "source_type": "MOCK_CONNECTOR",
            "payload_json": _stockout_payload(
                sku="SKU-300",
                requested_quantity=50,
                available_quantity=8,
                warehouse_id="WH-WEST",
                customer_zone="ZONE-CA",
                order_id="ORD-1003",
                sla_hours_remaining=12,
            ),
        },
    },
    {
        "id": "inc_stockout_004",
        "title": "Stockout: SKU-400 at WH-SOUTH",
        "severity": "MEDIUM",
        "status": "OPEN",
        "sla_deadline_at": None,
        "is_full_walkthrough": False,
        "initial_event": {
            "id": "evt_stockout_004_initial",
            "event_type": "stockout.detected",
            "source_type": "MANUAL",
            "payload_json": _stockout_payload(
                sku="SKU-400",
                requested_quantity=18,
                available_quantity=6,
                warehouse_id="WH-SOUTH",
                customer_zone="ZONE-TX",
                order_id="ORD-1004",
                sla_hours_remaining=48,
            ),
        },
    },
    {
        "id": "inc_stockout_005",
        "title": "Stockout: SKU-500 at WH-CENTRAL (HIGH)",
        "severity": "HIGH",
        "status": "OPEN",
        "sla_deadline_at": SLA_DEADLINE,
        "is_full_walkthrough": False,
        "initial_event": {
            "id": "evt_stockout_005_initial",
            "event_type": "stockout.detected",
            "source_type": "MOCK_CONNECTOR",
            "payload_json": _stockout_payload(
                sku="SKU-500",
                requested_quantity=80,
                available_quantity=15,
                warehouse_id="WH-CENTRAL",
                customer_zone="ZONE-IL",
                order_id="ORD-1005",
                sla_hours_remaining=8,
            ),
        },
    },
    {
        "id": "inc_stockout_walkthrough_001",
        "title": "Walkthrough: Stockout SKU-WALK at WH-DEMO (HIGH)",
        "severity": "HIGH",
        "status": "WAITING_HUMAN",
        "sla_deadline_at": SLA_DEADLINE,
        "is_full_walkthrough": True,
        "initial_event": {
            "id": "evt_stockout_walkthrough_001_initial",
            "event_type": "stockout.detected",
            "source_type": "MANUAL",
            "payload_json": _stockout_payload(
                sku="SKU-WALK",
                requested_quantity=100,
                available_quantity=20,
                warehouse_id="WH-DEMO",
                customer_zone="ZONE-DEMO",
                order_id="ORD-WALK-0001",
                sla_hours_remaining=6,
            ),
        },
    },
]

# ---------------------------------------------------------------------------
# M6.3 — configurable-twin readiness fixtures.
#
# Deterministic seed for the new M6.1 network tables. Every row is
# scoped to the existing demo organization and the new demo network.
# Per the M6.3 prompt:
# - existing M1-M5 seeded incidents are NOT linked to this network
#   (their `network_id` stays NULL);
# - no API for child resources is added in this slice;
# - no new audit row is written by the seed for these fixtures
#   (the `incident.seeded` audit is incident-scoped only and does
#   not apply to non-incident configurable-twin state).
# ---------------------------------------------------------------------------

DEMO_SUPPLY_NETWORK: dict[str, Any] = {
    "id": "net_demo_stockout",
    "organization_id": DEMO_ORGANIZATION["id"],
    "name": "Demo Stockout Network",
    "description": (
        "Deterministic configurable-twin fixture for the stockout demo."
    ),
    "is_active": True,
}

DEMO_WAREHOUSES: list[dict[str, Any]] = [
    {
        "id": "wh_demo_east",
        "warehouse_code": "WH_EAST",
        "name": "Demo East Warehouse",
        "region": "East",
        "capacity_units": 5000.0,
    },
    {
        "id": "wh_demo_west",
        "warehouse_code": "WH_WEST",
        "name": "Demo West Warehouse",
        "region": "West",
        "capacity_units": 4000.0,
    },
]

DEMO_SUPPLIERS: list[dict[str, Any]] = [
    {
        "id": "sup_demo_primary",
        "supplier_code": "SUP_PRIMARY",
        "name": "Demo Primary Supplier",
        "region": "East",
        "lead_time_days": 3.0,
        "reliability_score": 0.9,
    },
    {
        "id": "sup_demo_backup",
        "supplier_code": "SUP_BACKUP",
        "name": "Demo Backup Supplier",
        "region": "West",
        "lead_time_days": 5.0,
        "reliability_score": 0.7,
    },
]

DEMO_CARRIERS: list[dict[str, Any]] = [
    {
        "id": "car_demo_standard",
        "carrier_code": "CAR_STANDARD",
        "name": "Demo Standard Carrier",
        "service_level": "STANDARD",
        "reliability_score": 0.85,
        "avg_delay_hours": 2.0,
    },
    {
        "id": "car_demo_expedite",
        "carrier_code": "CAR_EXPEDITE",
        "name": "Demo Expedite Carrier",
        "service_level": "EXPEDITE",
        "reliability_score": 0.95,
        "avg_delay_hours": 0.5,
    },
]

DEMO_CUSTOMER_ZONES: list[dict[str, Any]] = [
    {
        "id": "zone_demo_urban",
        "zone_code": "ZONE_URBAN",
        "name": "Demo Urban Zone",
        "region": "East",
        # `priority_segment` has no closed DB vocabulary in M6.1; the
        # values below are operator-friendly free-form labels.
        "priority_segment": "STANDARD",
    },
    {
        "id": "zone_demo_priority",
        "zone_code": "ZONE_PRIORITY",
        "name": "Demo Priority Zone",
        "region": "West",
        "priority_segment": "PRIORITY",
    },
]

# Deterministic inventory rows. Two distinct SKUs across the two
# warehouses give us:
#   - one low-stock SKU (`SKU_DEMO_LOW`) at the East warehouse so a
#     future stockout-generation slice can reason about it;
#   - one healthy-stock SKU (`SKU_DEMO_HEALTHY`) at the West warehouse
#     for the contrasting case.
# `(warehouse_id, sku)` is unique per the M6.1 UNIQUE constraint.
DEMO_INVENTORY: list[dict[str, Any]] = [
    {
        "id": "inv_demo_east_low",
        "warehouse_id": "wh_demo_east",
        "sku": "SKU_DEMO_LOW",
        "quantity_on_hand": 5.0,
        "reorder_point": 20.0,
        "safety_stock": 10.0,
    },
    {
        "id": "inv_demo_west_healthy",
        "warehouse_id": "wh_demo_west",
        "sku": "SKU_DEMO_HEALTHY",
        "quantity_on_hand": 200.0,
        "reorder_point": 50.0,
        "safety_stock": 25.0,
    },
]

# One cost-policy row per closed v0.1 action_type. The JSON shape is
# deliberately permissive in M6.3 — M6.7 will lock the contract once
# twin-context recommendation actually consumes these values.
DEMO_COST_POLICIES: list[dict[str, Any]] = [
    {
        "id": "cp_demo_expedite",
        "policy_name": "Demo Expedite Cost",
        "action_type": "EXPEDITE",
        "cost_parameters_json": {"per_unit": 5.0, "flat_fee": 50.0},
    },
    {
        "id": "cp_demo_transfer",
        "policy_name": "Demo Transfer Cost",
        "action_type": "TRANSFER",
        "cost_parameters_json": {"per_unit": 2.5, "flat_fee": 20.0},
    },
    {
        "id": "cp_demo_compensate",
        "policy_name": "Demo Compensate Cost",
        "action_type": "COMPENSATE",
        "cost_parameters_json": {"per_order": 25.0},
    },
    {
        "id": "cp_demo_no_action",
        "policy_name": "Demo No-Action Cost",
        "action_type": "NO_ACTION",
        "cost_parameters_json": {"per_order": 0.0},
    },
]

# One zone-scoped SLA policy and one global priority-segment SLA
# policy. `(network_id, policy_name)` is unique per the M6.1
# UNIQUE constraint; `customer_zone_id` is nullable.
DEMO_SLA_POLICIES: list[dict[str, Any]] = [
    {
        "id": "sla_demo_priority_zone",
        "policy_name": "Demo Priority-Zone SLA",
        "customer_zone_id": "zone_demo_priority",
        "priority_segment": "PRIORITY",
        "target_hours": 4.0,
    },
    {
        "id": "sla_demo_global_standard",
        "policy_name": "Demo Global Standard SLA",
        "customer_zone_id": None,
        "priority_segment": "STANDARD",
        "target_hours": 24.0,
    },
]


# ---------------------------------------------------------------------------
# Build SQLAlchemy objects + run the seed
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class SeedObjects:
    organization: Organization
    roles: list[Role] = field(default_factory=list)
    users: list[User] = field(default_factory=list)
    incidents: list[Incident] = field(default_factory=list)
    events: list[Event] = field(default_factory=list)
    audit_logs: list[AuditLog] = field(default_factory=list)
    prompt_versions: list[PromptVersion] = field(default_factory=list)
    # M6.3 — configurable-twin readiness fixtures.
    supply_networks: list[SupplyNetwork] = field(default_factory=list)
    suppliers: list[Supplier] = field(default_factory=list)
    warehouses: list[Warehouse] = field(default_factory=list)
    carriers: list[Carrier] = field(default_factory=list)
    customer_zones: list[CustomerZone] = field(default_factory=list)
    inventory: list[Inventory] = field(default_factory=list)
    cost_policies: list[CostPolicy] = field(default_factory=list)
    sla_policies: list[SlaPolicy] = field(default_factory=list)


def _audit_payload(incident: dict[str, Any]) -> dict[str, Any]:
    """Minimal incident snapshot recorded as `incident.seeded` audit."""
    return {
        "id": incident["id"],
        "title": incident["title"],
        "severity": incident["severity"],
        "status": incident["status"],
        "incident_type": "stockout",
    }


def build_seed_objects() -> SeedObjects:
    """Construct fresh SQLAlchemy instances from the deterministic seed
    constants. Calling this twice yields the same logical object set
    (same primary keys, same field values)."""
    org = Organization(
        id=DEMO_ORGANIZATION["id"],
        name=DEMO_ORGANIZATION["name"],
        created_at=SEED_TIMESTAMP,
    )

    roles = [
        Role(
            id=row["id"],
            name=row["name"],
            description=row["description"],
            created_at=SEED_TIMESTAMP,
        )
        for row in DEMO_ROLES
    ]

    users = [
        User(
            id=row["id"],
            organization_id=row["organization_id"],
            role_id=row["role_id"],
            email=row["email"],
            display_name=row["display_name"],
            is_active=True,
            created_at=SEED_TIMESTAMP,
        )
        for row in DEMO_USERS
    ]

    incidents: list[Incident] = []
    events: list[Event] = []
    audit_logs: list[AuditLog] = []

    for row in DEMO_STOCKOUT_INCIDENTS:
        incidents.append(
            Incident(
                id=row["id"],
                organization_id=DEMO_ORGANIZATION["id"],
                network_id=None,
                title=row["title"],
                incident_type="stockout",
                severity=row["severity"],
                status=row["status"],
                created_at=SEED_TIMESTAMP,
                updated_at=SEED_TIMESTAMP,
                sla_deadline_at=row["sla_deadline_at"],
            )
        )

        ev = row["initial_event"]
        events.append(
            Event(
                id=ev["id"],
                incident_id=row["id"],
                event_type=ev["event_type"],
                source_type=ev["source_type"],
                payload_json=ev["payload_json"],
                received_at=SEED_TIMESTAMP,
            )
        )

        audit_logs.append(
            AuditLog(
                id=f"aud_{row['id']}_seeded",
                incident_id=row["id"],
                actor_type="SYSTEM",
                actor_id="seed_demo",
                event_name="incident.seeded",
                before_json=None,
                after_json=_audit_payload(row),
                created_at=SEED_TIMESTAMP,
            )
        )

    prompt_versions = [
        PromptVersion(
            id=STOCKOUT_RECOMMENDER_PROMPT_VERSION_ID,
            prompt_id=STOCKOUT_RECOMMENDER_PROMPT_ID,
            prompt_version=STOCKOUT_RECOMMENDER_PROMPT_VERSION,
            target_agent=STOCKOUT_RECOMMENDER_TARGET_AGENT,
            change_note=STOCKOUT_RECOMMENDER_CHANGE_NOTE,
            regression_status=PROMPT_REGRESSION_PASSING,
            created_at=SEED_TIMESTAMP,
        )
    ]

    # --- M6.3 configurable-twin readiness fixtures ---------------------
    supply_networks = [
        SupplyNetwork(
            id=DEMO_SUPPLY_NETWORK["id"],
            organization_id=DEMO_SUPPLY_NETWORK["organization_id"],
            name=DEMO_SUPPLY_NETWORK["name"],
            description=DEMO_SUPPLY_NETWORK["description"],
            is_active=DEMO_SUPPLY_NETWORK["is_active"],
            created_at=SEED_TIMESTAMP,
            updated_at=SEED_TIMESTAMP,
        )
    ]

    suppliers = [
        Supplier(
            id=row["id"],
            network_id=DEMO_SUPPLY_NETWORK["id"],
            supplier_code=row["supplier_code"],
            name=row["name"],
            region=row["region"],
            lead_time_days=row["lead_time_days"],
            reliability_score=row["reliability_score"],
            created_at=SEED_TIMESTAMP,
        )
        for row in DEMO_SUPPLIERS
    ]

    warehouses = [
        Warehouse(
            id=row["id"],
            network_id=DEMO_SUPPLY_NETWORK["id"],
            warehouse_code=row["warehouse_code"],
            name=row["name"],
            region=row["region"],
            capacity_units=row["capacity_units"],
            created_at=SEED_TIMESTAMP,
        )
        for row in DEMO_WAREHOUSES
    ]

    carriers = [
        Carrier(
            id=row["id"],
            network_id=DEMO_SUPPLY_NETWORK["id"],
            carrier_code=row["carrier_code"],
            name=row["name"],
            service_level=row["service_level"],
            reliability_score=row["reliability_score"],
            avg_delay_hours=row["avg_delay_hours"],
            created_at=SEED_TIMESTAMP,
        )
        for row in DEMO_CARRIERS
    ]

    customer_zones = [
        CustomerZone(
            id=row["id"],
            network_id=DEMO_SUPPLY_NETWORK["id"],
            zone_code=row["zone_code"],
            name=row["name"],
            region=row["region"],
            priority_segment=row["priority_segment"],
            created_at=SEED_TIMESTAMP,
        )
        for row in DEMO_CUSTOMER_ZONES
    ]

    inventory = [
        Inventory(
            id=row["id"],
            network_id=DEMO_SUPPLY_NETWORK["id"],
            warehouse_id=row["warehouse_id"],
            sku=row["sku"],
            quantity_on_hand=row["quantity_on_hand"],
            reorder_point=row["reorder_point"],
            safety_stock=row["safety_stock"],
            created_at=SEED_TIMESTAMP,
            updated_at=SEED_TIMESTAMP,
        )
        for row in DEMO_INVENTORY
    ]

    cost_policies = [
        CostPolicy(
            id=row["id"],
            network_id=DEMO_SUPPLY_NETWORK["id"],
            policy_name=row["policy_name"],
            action_type=row["action_type"],
            cost_parameters_json=row["cost_parameters_json"],
            created_at=SEED_TIMESTAMP,
        )
        for row in DEMO_COST_POLICIES
    ]

    sla_policies = [
        SlaPolicy(
            id=row["id"],
            network_id=DEMO_SUPPLY_NETWORK["id"],
            policy_name=row["policy_name"],
            customer_zone_id=row["customer_zone_id"],
            priority_segment=row["priority_segment"],
            target_hours=row["target_hours"],
            created_at=SEED_TIMESTAMP,
        )
        for row in DEMO_SLA_POLICIES
    ]

    return SeedObjects(
        organization=org,
        roles=roles,
        users=users,
        incidents=incidents,
        events=events,
        audit_logs=audit_logs,
        prompt_versions=prompt_versions,
        supply_networks=supply_networks,
        suppliers=suppliers,
        warehouses=warehouses,
        carriers=carriers,
        customer_zones=customer_zones,
        inventory=inventory,
        cost_policies=cost_policies,
        sla_policies=sla_policies,
    )


def seed_database(session: Session) -> dict[str, int]:
    """Idempotent upsert of the deterministic demo dataset.

    Uses `session.merge(...)` so re-running the seed re-applies the
    canonical values without inserting duplicates and without deleting
    any rows the operator may have written between runs. The caller is
    responsible for `session.commit()` (the M1.7 CLI does this via
    `session_scope`).

    Prompt versions use insert-if-missing rather than `merge()`. Per
    the M3.9b prompt-version contract a registered prompt version is
    immutable — `merge()` would silently rewrite an existing
    registry row's `change_note` / `regression_status` if the seed
    constants ever drifted. Insert-if-missing keeps the registry
    honest while still being idempotent.

    Returns a count summary keyed by table name.
    """
    objects = build_seed_objects()

    # Order matters: parents before children (FKs are RESTRICT, not
    # CASCADE). Within each group merge() handles upsert by PK.
    session.merge(objects.organization)
    for role in objects.roles:
        session.merge(role)
    for user in objects.users:
        session.merge(user)
    for incident in objects.incidents:
        session.merge(incident)
    # Flush so child FK targets are guaranteed visible before child
    # inserts on backends that defer uniqueness checking.
    session.flush()
    for event in objects.events:
        session.merge(event)
    for audit in objects.audit_logs:
        session.merge(audit)

    for prompt_version in objects.prompt_versions:
        # Insert-if-missing only. Re-seeding must NOT mutate an
        # already-registered prompt version row.
        existing = session.get(PromptVersion, prompt_version.id)
        if existing is None:
            session.add(prompt_version)

    # --- M6.3 configurable-twin readiness fixtures ---------------------
    # Order matters: supply_networks before its children. Inventory's
    # composite FK to (warehouses) means warehouses must land before
    # inventory; sla_policies' optional FK to customer_zones means
    # customer_zones must land before sla_policies. We flush after the
    # parents to make the FK targets visible.
    for supply_network in objects.supply_networks:
        session.merge(supply_network)
    session.flush()
    for supplier in objects.suppliers:
        session.merge(supplier)
    for warehouse in objects.warehouses:
        session.merge(warehouse)
    for carrier in objects.carriers:
        session.merge(carrier)
    for customer_zone in objects.customer_zones:
        session.merge(customer_zone)
    session.flush()
    for inventory_row in objects.inventory:
        session.merge(inventory_row)
    for cost_policy in objects.cost_policies:
        session.merge(cost_policy)
    for sla_policy in objects.sla_policies:
        session.merge(sla_policy)

    session.flush()

    return {
        "organizations": 1,
        "roles": len(objects.roles),
        "users": len(objects.users),
        "incidents": len(objects.incidents),
        "events": len(objects.events),
        "audit_logs": len(objects.audit_logs),
        "prompt_versions": len(objects.prompt_versions),
        # M6.3 — configurable-twin readiness fixtures.
        "supply_networks": len(objects.supply_networks),
        "suppliers": len(objects.suppliers),
        "warehouses": len(objects.warehouses),
        "carriers": len(objects.carriers),
        "customer_zones": len(objects.customer_zones),
        "inventory": len(objects.inventory),
        "cost_policies": len(objects.cost_policies),
        "sla_policies": len(objects.sla_policies),
    }
