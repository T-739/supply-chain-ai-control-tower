"""Events repository — append-only.

Per ADR-004 the event history is append-only: events are inserted,
never updated, never deleted. This module therefore exposes insert and
read methods only. Do not add `update` / `delete` here.
"""

from __future__ import annotations

from collections.abc import Sequence

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend_ops.app.models.operations import Event


def add(session: Session, event: Event) -> Event:
    session.add(event)
    return event


def get_by_id(session: Session, event_id: str) -> Event | None:
    return session.get(Event, event_id)


def list_for_incident(
    session: Session, incident_id: str
) -> Sequence[Event]:
    stmt = (
        select(Event)
        .where(Event.incident_id == incident_id)
        .order_by(Event.received_at.asc(), Event.id.asc())
    )
    return session.execute(stmt).scalars().all()
