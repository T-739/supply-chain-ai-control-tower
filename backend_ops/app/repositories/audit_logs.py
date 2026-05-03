"""Audit-log repository — append-only.

`audit_logs` is the operational audit trail. Per
`PRODUCTIZATION_BOUNDARY.md` §2.8 it is append-only; M2.10 adds a DB
trigger that rejects UPDATE and DELETE. This module exposes insert
and read methods only — do not add an update or delete helper.
"""

from __future__ import annotations

from collections.abc import Sequence

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend_ops.app.models.operations import AuditLog


def add(session: Session, audit_log: AuditLog) -> AuditLog:
    session.add(audit_log)
    return audit_log


def get_by_id(session: Session, audit_log_id: str) -> AuditLog | None:
    return session.get(AuditLog, audit_log_id)


def list_for_incident(
    session: Session, incident_id: str
) -> Sequence[AuditLog]:
    stmt = (
        select(AuditLog)
        .where(AuditLog.incident_id == incident_id)
        .order_by(AuditLog.created_at.asc(), AuditLog.id.asc())
    )
    return session.execute(stmt).scalars().all()
