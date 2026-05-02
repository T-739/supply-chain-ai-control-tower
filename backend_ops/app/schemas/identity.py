"""Pydantic v2 read schemas for identity tables.

Per ADR-003, schemas are independent of SQLAlchemy models. This module
MUST NOT import from `backend_ops.app.models.*` or any SQLAlchemy
class. Routes (M2 onward) compose schemas from model attributes via
`model_validate(orm_obj)`, enabled by `from_attributes=True`.
"""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict


class _ReadModel(BaseModel):
    model_config = ConfigDict(from_attributes=True, frozen=True)


class OrganizationRead(_ReadModel):
    id: str
    name: str
    created_at: datetime


class RoleRead(_ReadModel):
    id: str
    name: str
    description: str | None = None
    created_at: datetime


class UserRead(_ReadModel):
    id: str
    organization_id: str
    role_id: str
    # Plain `str` rather than EmailStr: avoids pulling in
    # `email-validator` for v0.1. Email format checks belong in the
    # service layer (M2.7) once seeded users are real.
    email: str
    display_name: str
    is_active: bool
    created_at: datetime
