"""Audit service — append-only helper for future write paths.

Every product write (create incident, append event, sign human
decision, …) MUST also append an `audit_logs` row in the same
transaction. This module centralizes that helper so M2.2+ services
do not each re-implement the field set.

Per `PRODUCTIZATION_BOUNDARY.md` §2.8 the audit log is append-only;
no helper here exposes update or delete. M2.10 adds a DB-level
trigger that rejects UPDATE / DELETE on `audit_logs`.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from backend_ops.app.models.operations import AuditLog
from backend_ops.app.repositories import audit_logs as audit_logs_repo

AUDIT_ACTOR_TYPES = ("SYSTEM", "USER", "CONNECTOR")


def append_audit_log(
    session: Session,
    *,
    audit_log_id: str,
    incident_id: str,
    actor_type: str,
    event_name: str,
    actor_id: str | None = None,
    before_json: dict[str, Any] | None = None,
    after_json: dict[str, Any] | None = None,
) -> AuditLog:
    """Append a single `audit_logs` row.

    The caller is responsible for the surrounding transaction (the
    request-time DB dependency commits / rolls back). The caller is
    also responsible for supplying a deterministic `audit_log_id`
    (services prefer explicit IDs over UUIDs in v0.1 to keep the
    seed and tests reproducible — see `services/incidents.py` for
    rationale).
    """
    if actor_type not in AUDIT_ACTOR_TYPES:
        raise ValueError(
            f"actor_type must be one of {AUDIT_ACTOR_TYPES!r}; got {actor_type!r}"
        )
    if not event_name:
        raise ValueError("event_name must be a non-empty string")

    audit_log = AuditLog(
        id=audit_log_id,
        incident_id=incident_id,
        actor_type=actor_type,
        actor_id=actor_id,
        event_name=event_name,
        before_json=before_json,
        after_json=after_json,
    )
    audit_logs_repo.add(session, audit_log)
    return audit_log
