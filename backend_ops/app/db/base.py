"""SQLAlchemy 2.0 typed declarative Base for the Operations API.

Per ADR-003: SQLAlchemy 2.0 + Alembic + separate Pydantic schemas.
DB models live under `backend_ops/app/models/`; Pydantic schemas live
under `backend_ops/app/schemas/`. This module owns only the Base.

Importing `backend_ops.app.models` registers all model classes on
`Base.metadata`, which is what `backend_ops/alembic/env.py` consumes.
"""

from __future__ import annotations

from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    """Project-wide declarative base. All Operations API models inherit."""
