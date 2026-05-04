"""Audit service — append-only helper for product writes.

Every product write (create incident, append event, sign human
decision, …) MUST also append an `audit_logs` row in the same
transaction. This module centralizes that helper so M2.2+ services
do not each re-implement the field set.

M6.2.0 generalized the audit table from "incident-scoped only" to
"entity-scoped". Existing call sites continue to pass `incident_id`
and the helper transparently records `entity_type="INCIDENT"`
(plus `entity_id=incident_id` on new rows) so the legacy contract
is fully backward-compatible.

Per `PRODUCTIZATION_BOUNDARY.md` §2.8 the audit log is append-only;
no helper here exposes update or delete. M2.10 adds a DB-level
trigger that rejects UPDATE / DELETE on `audit_logs`.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from backend_ops.app.models.operations import (
    AUDIT_ACTOR_TYPES,
    AUDIT_ENTITY_INCIDENT,
    AUDIT_ENTITY_TYPES,
    AuditLog,
)
from backend_ops.app.repositories import audit_logs as audit_logs_repo


def append_audit_log(
    session: Session,
    *,
    audit_log_id: str,
    actor_type: str,
    event_name: str,
    incident_id: str | None = None,
    entity_type: str | None = None,
    entity_id: str | None = None,
    actor_id: str | None = None,
    before_json: dict[str, Any] | None = None,
    after_json: dict[str, Any] | None = None,
) -> AuditLog:
    """Append a single `audit_logs` row.

    Backward-compatible call shapes:

    1. Legacy / incident-scoped (M2 → M5): pass `incident_id` only.
       The helper sets `entity_type="INCIDENT"` and
       `entity_id=incident_id` so the row is consistently
       discoverable by either the legacy `incident_id` index or
       the new `(entity_type, entity_id)` composite index.

    2. New non-incident write (M6.2 onward): pass
       `entity_type` (e.g. `"SUPPLY_NETWORK"`) and `entity_id`.
       `incident_id` must be `None` for non-incident writes.

    The caller is responsible for the surrounding transaction (the
    request-time DB dependency commits / rolls back). The caller is
    also responsible for supplying a deterministic `audit_log_id`
    (services prefer explicit IDs over UUIDs in v0.1 to keep the
    seed and tests reproducible — see `services/incidents.py` for
    rationale).
    """
    if actor_type not in AUDIT_ACTOR_TYPES:
        raise ValueError(
            f"actor_type must be one of {AUDIT_ACTOR_TYPES!r}; "
            f"got {actor_type!r}"
        )
    if not event_name:
        raise ValueError("event_name must be a non-empty string")

    # --- Resolve the entity-scope tuple ------------------------------
    # Default: legacy callers pass only `incident_id` and expect
    # an INCIDENT-scoped audit row. We materialise both sides of
    # the entity tuple so the new (entity_type, entity_id) index
    # is always usable.
    if entity_type is None:
        if incident_id is None:
            raise ValueError(
                "audit row requires either `incident_id` (incident-"
                "scoped) or `entity_type` + `entity_id` "
                "(non-incident-scoped); both were missing"
            )
        resolved_entity_type = AUDIT_ENTITY_INCIDENT
        resolved_entity_id = entity_id if entity_id is not None else incident_id
    else:
        if entity_type not in AUDIT_ENTITY_TYPES:
            raise ValueError(
                f"entity_type must be one of {AUDIT_ENTITY_TYPES!r}; "
                f"got {entity_type!r}"
            )
        resolved_entity_type = entity_type
        resolved_entity_id = entity_id

    # --- Per-entity-type validation ---------------------------------
    if resolved_entity_type == AUDIT_ENTITY_INCIDENT:
        if incident_id is None:
            raise ValueError(
                "incident-scoped audit row requires a non-empty "
                "incident_id"
            )
    else:
        # Non-incident scope: the row must NOT carry an incident
        # FK, and must carry an entity_id so the scope-consistency
        # CHECK at the DB layer accepts it.
        if incident_id is not None:
            raise ValueError(
                f"audit row with entity_type={resolved_entity_type!r} "
                "must not set incident_id; non-incident audits "
                "are scoped by (entity_type, entity_id) only"
            )
        if not resolved_entity_id:
            raise ValueError(
                f"audit row with entity_type={resolved_entity_type!r} "
                "requires a non-empty entity_id"
            )

    audit_log = AuditLog(
        id=audit_log_id,
        incident_id=incident_id,
        entity_type=resolved_entity_type,
        entity_id=resolved_entity_id,
        actor_type=actor_type,
        actor_id=actor_id,
        event_name=event_name,
        before_json=before_json,
        after_json=after_json,
    )
    audit_logs_repo.add(session, audit_log)
    return audit_log
