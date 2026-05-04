"""M1.5 / M1.6 Pydantic schema tests.

Verifies the read-schema modules import cleanly, expose the expected
fields, and stay independent of the SQLAlchemy model layer (ADR-003).
"""

from __future__ import annotations

import ast
from datetime import datetime, timezone
from pathlib import Path

import pytest

from backend_ops.app.schemas import identity as identity_schemas
from backend_ops.app.schemas import operations as operations_schemas

SCHEMAS_DIR = Path(identity_schemas.__file__).resolve().parent

NOW = datetime(2026, 5, 1, 12, 0, 0, tzinfo=timezone.utc)


# ---------------------------------------------------------------------------
# Field shape
# ---------------------------------------------------------------------------


def test_identity_read_schemas_have_expected_fields() -> None:
    assert set(identity_schemas.OrganizationRead.model_fields) == {
        "id", "name", "created_at",
    }
    assert set(identity_schemas.RoleRead.model_fields) == {
        "id", "name", "description", "created_at",
    }
    assert set(identity_schemas.UserRead.model_fields) == {
        "id", "organization_id", "role_id", "email", "display_name",
        "is_active", "created_at",
    }


def test_operations_read_schemas_have_expected_fields() -> None:
    assert set(operations_schemas.IncidentRead.model_fields) == {
        "id", "organization_id", "network_id", "title", "incident_type",
        "severity", "status", "created_at", "updated_at", "sla_deadline_at",
    }
    assert set(operations_schemas.EventRead.model_fields) == {
        "id", "incident_id", "event_type", "source_type", "payload_json",
        "received_at",
    }
    assert set(operations_schemas.AuditLogRead.model_fields) == {
        # M6.2.0 generalised the audit table — `entity_type` /
        # `entity_id` joined the read shape and `incident_id`
        # became optional.
        "id", "incident_id", "entity_type", "entity_id",
        "actor_type", "actor_id", "event_name",
        "before_json", "after_json", "created_at",
    }
    assert set(operations_schemas.HumanDecisionRead.model_fields) == {
        "id", "incident_id", "user_id", "role", "decision_type",
        "selected_action_type", "rationale", "signed_at",
    }


def test_incident_read_accepts_valid_status_and_rejects_others() -> None:
    operations_schemas.IncidentRead(
        id="i1", organization_id="o1", network_id=None, title="t",
        incident_type="stockout", severity="HIGH", status="OPEN",
        created_at=NOW, updated_at=NOW, sla_deadline_at=None,
    )
    with pytest.raises(Exception):
        operations_schemas.IncidentRead(
            id="i1", organization_id="o1", network_id=None, title="t",
            incident_type="stockout", severity="HIGH",
            status="NOT_A_REAL_STATUS",
            created_at=NOW, updated_at=NOW, sla_deadline_at=None,
        )


def test_human_decision_read_accepts_null_action_type() -> None:
    operations_schemas.HumanDecisionRead(
        id="hd1", incident_id="i1", user_id="u1", role="OPS_MANAGER",
        decision_type="REQUEST_MORE_INFO",
        selected_action_type=None, rationale=None, signed_at=NOW,
    )


# ---------------------------------------------------------------------------
# ADR-003 independence: schemas must not import models
# ---------------------------------------------------------------------------

_FORBIDDEN_IMPORT_PREFIXES = (
    "backend_ops.app.models",
    "backend_ops.app.db",
    "sqlalchemy",
)


def _imported_modules(file_path: Path) -> set[str]:
    tree = ast.parse(file_path.read_text(encoding="utf-8"))
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                names.add(alias.name)
        elif isinstance(node, ast.ImportFrom):
            if node.module:
                names.add(node.module)
    return names


@pytest.mark.parametrize(
    "schema_file",
    sorted(p.name for p in SCHEMAS_DIR.glob("*.py") if p.name != "__init__.py"),
)
def test_schema_modules_do_not_import_models_or_sqlalchemy(
    schema_file: str,
) -> None:
    imports = _imported_modules(SCHEMAS_DIR / schema_file)
    offending = {
        m for m in imports
        if any(m == p or m.startswith(p + ".") for p in _FORBIDDEN_IMPORT_PREFIXES)
    }
    assert not offending, (
        f"{schema_file} must stay independent of the DB layer; offending "
        f"imports: {offending}"
    )
