"""M6.2.0 audit-log scope generalization tests.

Pure-Python checks against:
- the SQLAlchemy `AuditLog` model (column nullability, CHECK
  constraints, indexes);
- the Alembic migration source (`0012_audit_log_scope_generalization.py`);
- the generalized `services.audit.append_audit_log` helper.

No live DB. The matching live-Postgres exercise lives in
`backend_ops/tests/test_live_db_infra.py` (gated).
"""

from __future__ import annotations

import importlib
import re
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest
from sqlalchemy import CheckConstraint, Index, Table

from backend_ops.app import models  # noqa: F401 — registers metadata
from backend_ops.app.db.base import Base
from backend_ops.app.models.operations import (
    AUDIT_ENTITY_INCIDENT,
    AUDIT_ENTITY_SUPPLY_NETWORK,
    AUDIT_ENTITY_TYPES,
    AuditLog,
)
from backend_ops.app.services import audit as audit_service

BACKEND_OPS_ROOT = Path(__file__).resolve().parent.parent
VERSIONS_DIR = BACKEND_OPS_ROOT / "alembic" / "versions"
M6_2_0_FILE = VERSIONS_DIR / "0012_audit_log_scope_generalization.py"

REV_M6_2_0 = "0012_audit_log_scope_gen"
DOWN_REV_M6_2_0 = "0011_network_tables"


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _table(name: str) -> Table:
    table = Base.metadata.tables.get(name)
    assert table is not None, f"expected table {name!r} on Base.metadata"
    return table


def _check_constraints(name: str) -> dict[str, CheckConstraint]:
    return {
        c.name: c
        for c in _table(name).constraints
        if isinstance(c, CheckConstraint) and c.name is not None
    }


def _indexed_columns(name: str) -> set[tuple[str, ...]]:
    return {
        tuple(col.name for col in idx.columns)
        for idx in _table(name).indexes
        if isinstance(idx, Index)
    }


def _load_revision_module() -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        f"backend_ops_alembic_{M6_2_0_FILE.stem}", M6_2_0_FILE
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _executable_section() -> str:
    source = M6_2_0_FILE.read_text(encoding="utf-8")
    no_comments = "\n".join(
        line
        for line in source.splitlines()
        if not line.lstrip().startswith("#")
    )
    return re.sub(r'^\s*""".*?"""', "", no_comments, count=1, flags=re.DOTALL)


# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------


def test_audit_entity_constants_are_closed() -> None:
    assert AUDIT_ENTITY_INCIDENT == "INCIDENT"
    assert AUDIT_ENTITY_SUPPLY_NETWORK == "SUPPLY_NETWORK"
    assert AUDIT_ENTITY_TYPES == ("INCIDENT", "SUPPLY_NETWORK")


# ---------------------------------------------------------------------------
# Model shape
# ---------------------------------------------------------------------------


def test_audit_logs_incident_id_is_now_nullable() -> None:
    table = _table("audit_logs")
    assert table.c.incident_id.nullable is True, (
        "M6.2.0 generalisation requires audit_logs.incident_id to be "
        "nullable so non-incident product writes can audit in the "
        "same table."
    )


def test_audit_logs_has_entity_type_and_entity_id_columns() -> None:
    table = _table("audit_logs")
    assert "entity_type" in table.c, "missing entity_type column"
    assert "entity_id" in table.c, "missing entity_id column"
    # entity_type is the always-set scope marker.
    assert table.c.entity_type.nullable is False
    # entity_id is allowed to be NULL for legacy incident audit rows.
    assert table.c.entity_id.nullable is True


def test_audit_logs_entity_type_has_server_default_incident() -> None:
    column = _table("audit_logs").c.entity_type
    assert column.server_default is not None, (
        "entity_type must carry a server_default so the migration's "
        "ADD COLUMN does not require a row rewrite."
    )
    rendered = str(column.server_default.arg).strip().lower()
    assert "incident" in rendered, (
        f"entity_type server_default should render as INCIDENT; got "
        f"{rendered!r}."
    )


def test_audit_logs_named_check_constraints_present() -> None:
    checks = _check_constraints("audit_logs")
    assert "ck_audit_logs_actor_type" in checks  # legacy
    assert "ck_audit_logs_entity_type" in checks
    assert "ck_audit_logs_scope_consistency" in checks


def test_audit_logs_composite_entity_index_present() -> None:
    indexed = _indexed_columns("audit_logs")
    assert ("entity_type", "entity_id") in indexed, (
        f"missing composite index (entity_type, entity_id); saw {indexed}"
    )
    # Existing indexes must remain.
    assert ("incident_id",) in indexed
    assert ("created_at",) in indexed


# ---------------------------------------------------------------------------
# Migration source
# ---------------------------------------------------------------------------


def test_m6_2_0_migration_file_exists() -> None:
    assert M6_2_0_FILE.is_file(), f"missing M6.2.0 migration at {M6_2_0_FILE}"


def test_m6_2_0_migration_module_metadata() -> None:
    module = _load_revision_module()
    assert module.revision == REV_M6_2_0, (
        f"revision id is {module.revision!r}; expected {REV_M6_2_0!r}"
    )
    assert module.down_revision == DOWN_REV_M6_2_0
    assert callable(module.upgrade)
    assert callable(module.downgrade)


def test_m6_2_0_revision_id_fits_alembic_version_num() -> None:
    # Postgres' default `alembic_version.version_num` column is
    # VARCHAR(32). Any longer revision id fails `alembic upgrade head`.
    assert len(REV_M6_2_0) <= 32, (
        f"revision id {REV_M6_2_0!r} is {len(REV_M6_2_0)} chars; "
        "must fit Postgres' VARCHAR(32) limit."
    )


def test_m6_2_0_migration_does_not_create_or_drop_tables() -> None:
    body = _executable_section()
    assert "create_table(" not in body, (
        "0012 must not create any new table; it only alters audit_logs."
    )
    assert "drop_table(" not in body, (
        "0012 must not drop any table."
    )


def test_m6_2_0_migration_only_alters_audit_logs() -> None:
    body = _executable_section()
    # Every alter_column / add_column / drop_column / create_check_constraint
    # / drop_constraint / create_index / drop_index call must target
    # `audit_logs`.
    operation_calls = re.findall(
        r"op\.(alter_column|add_column|drop_column|"
        r"create_check_constraint|drop_constraint|"
        r"create_index|drop_index)\([^)]*\)",
        body,
        flags=re.DOTALL,
    )
    assert operation_calls, "expected ALTER / ADD / CREATE INDEX calls"
    for raw in re.findall(
        r"op\.(?:alter_column|add_column|drop_column|"
        r"create_check_constraint|drop_constraint|"
        r"create_index|drop_index)\([^)]*\)",
        body,
        flags=re.DOTALL,
    ):
        assert "audit_logs" in raw, (
            f"0012 must only alter `audit_logs`; saw call:\n{raw}"
        )


def test_m6_2_0_migration_adds_entity_columns_and_check_constraints() -> None:
    body = _executable_section()
    assert '"entity_type"' in body
    assert '"entity_id"' in body
    assert "ck_audit_logs_entity_type" in body
    assert "ck_audit_logs_scope_consistency" in body
    assert "ix_audit_logs_entity" in body


def test_m6_2_0_migration_alters_incident_id_nullable() -> None:
    body = _executable_section()
    # Find the alter_column call targeting audit_logs.incident_id and
    # confirm it asks for `nullable=True`. We split on
    # `op.alter_column(` and walk each fragment so nested parens
    # (`sa.String(length=64)`) inside the call don't break the match.
    fragments = body.split("op.alter_column(")
    assert len(fragments) > 1, (
        "0012 must call op.alter_column on audit_logs.incident_id"
    )
    matched = False
    for frag in fragments[1:]:
        # Walk forward through the nested parens until we reach
        # the matching close paren of this alter_column call.
        depth = 1
        end = 0
        for idx, ch in enumerate(frag):
            if ch == "(":
                depth += 1
            elif ch == ")":
                depth -= 1
                if depth == 0:
                    end = idx
                    break
        call = frag[:end]
        if (
            '"audit_logs"' in call
            and '"incident_id"' in call
            and "nullable=True" in call
        ):
            matched = True
            break
    assert matched, (
        "0012 must alter audit_logs.incident_id to nullable=True"
    )


def test_m6_2_0_migration_does_not_reference_forbidden_tokens() -> None:
    """Pure schema migration must stay free of routes, L1, LLM SDKs,
    and bundles."""
    body = _executable_section()
    forbidden_tokens = (
        "/ops/networks",
        "/ops/incidents",
        "data/cases",
        "evaluation.py",
        "action_code_mapper",
        "openai",
        "anthropic",
        "cohere",
        "mistralai",
        "tools/bundler",
        "bundles/",
        'ondelete="CASCADE"',
        "ondelete='CASCADE'",
    )
    for token in forbidden_tokens:
        assert token not in body, (
            f"0012 must not contain token {token!r}; configurable-twin "
            "audit generalization stays free of routes, L1 references, "
            "LLM SDKs, bundles, and CASCADE."
        )


# ---------------------------------------------------------------------------
# Service behaviour — backwards-compatible incident path
# ---------------------------------------------------------------------------


class _FakeSession:
    """Tiny in-memory session double for service-layer tests."""

    def __init__(self) -> None:
        self.added: list[Any] = []
        self.commits = 0
        self.rollbacks = 0

    def add(self, obj: Any) -> None:
        self.added.append(obj)

    def commit(self) -> None:  # pragma: no cover - service must not call
        self.commits += 1

    def rollback(self) -> None:  # pragma: no cover - service must not call
        self.rollbacks += 1


def test_legacy_incident_only_call_writes_incident_scoped_row() -> None:
    """An existing M2/M3/M5 caller passes only `incident_id` and
    expects an INCIDENT-scoped row. The helper must populate
    `entity_type='INCIDENT'` and `entity_id=incident_id`
    automatically.
    """
    session = _FakeSession()
    audit_log = audit_service.append_audit_log(
        session,
        audit_log_id="aud_legacy",
        actor_type="USER",
        actor_id="user_a",
        event_name="incident.created",
        incident_id="inc_a",
        after_json={"incident_id": "inc_a"},
    )
    assert isinstance(audit_log, AuditLog)
    assert audit_log.incident_id == "inc_a"
    assert audit_log.entity_type == "INCIDENT"
    assert audit_log.entity_id == "inc_a"
    assert session.commits == 0 and session.rollbacks == 0
    assert session.added == [audit_log]


def test_supply_network_call_writes_non_incident_scoped_row() -> None:
    session = _FakeSession()
    audit_log = audit_service.append_audit_log(
        session,
        audit_log_id="aud_net",
        actor_type="USER",
        actor_id="user_a",
        event_name="network.created",
        entity_type="SUPPLY_NETWORK",
        entity_id="net_a",
        after_json={"network_id": "net_a"},
    )
    assert audit_log.incident_id is None
    assert audit_log.entity_type == "SUPPLY_NETWORK"
    assert audit_log.entity_id == "net_a"


def test_unknown_entity_type_is_rejected() -> None:
    session = _FakeSession()
    with pytest.raises(ValueError):
        audit_service.append_audit_log(
            session,
            audit_log_id="aud_x",
            actor_type="USER",
            event_name="bogus.event",
            entity_type="WAREHOUSE",
            entity_id="wh_a",
        )


def test_supply_network_with_incident_id_is_rejected() -> None:
    session = _FakeSession()
    with pytest.raises(ValueError):
        audit_service.append_audit_log(
            session,
            audit_log_id="aud_x",
            actor_type="USER",
            event_name="network.created",
            entity_type="SUPPLY_NETWORK",
            entity_id="net_a",
            incident_id="inc_a",
        )


def test_supply_network_without_entity_id_is_rejected() -> None:
    session = _FakeSession()
    with pytest.raises(ValueError):
        audit_service.append_audit_log(
            session,
            audit_log_id="aud_x",
            actor_type="USER",
            event_name="network.created",
            entity_type="SUPPLY_NETWORK",
            entity_id=None,
        )


def test_incident_entity_type_without_incident_id_is_rejected() -> None:
    session = _FakeSession()
    with pytest.raises(ValueError):
        audit_service.append_audit_log(
            session,
            audit_log_id="aud_x",
            actor_type="USER",
            event_name="incident.created",
            entity_type="INCIDENT",
            incident_id=None,
        )


def test_call_without_any_scope_is_rejected() -> None:
    session = _FakeSession()
    with pytest.raises(ValueError):
        audit_service.append_audit_log(
            session,
            audit_log_id="aud_x",
            actor_type="USER",
            event_name="bogus.event",
        )


def test_invalid_actor_type_is_rejected() -> None:
    session = _FakeSession()
    with pytest.raises(ValueError):
        audit_service.append_audit_log(
            session,
            audit_log_id="aud_x",
            actor_type="ROBOT",  # not in closed vocab
            event_name="incident.created",
            incident_id="inc_a",
        )


def test_blank_event_name_is_rejected() -> None:
    session = _FakeSession()
    with pytest.raises(ValueError):
        audit_service.append_audit_log(
            session,
            audit_log_id="aud_x",
            actor_type="USER",
            event_name="",
            incident_id="inc_a",
        )


def test_audit_service_does_not_call_commit_or_rollback() -> None:
    """Transaction boundary belongs to the FastAPI DB dependency."""
    source = (
        Path(__file__).resolve().parent.parent
        / "app"
        / "services"
        / "audit.py"
    ).read_text(encoding="utf-8")
    code = "\n".join(
        line for line in source.splitlines()
        if not line.lstrip().startswith("#")
    )
    assert "session.commit(" not in code
    assert "session.rollback(" not in code
