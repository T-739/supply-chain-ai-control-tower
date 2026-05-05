"""M7.3a `evidence_exports` model + read-schema tests.

Pure-Python checks — no DB connection. Verifies that
`Base.metadata` carries the new `evidence_exports` table with
the expected columns, FK with `ON DELETE RESTRICT`, named
CHECK, named UNIQUE, and required indexes; and that the
Pydantic read schema accepts a valid ORM-shaped row and rejects
extra fields / out-of-vocabulary statuses.
"""

from __future__ import annotations

from datetime import datetime, timezone

import pytest
from pydantic import ValidationError
from sqlalchemy import (
    CheckConstraint,
    ForeignKeyConstraint,
    Index,
    Table,
    UniqueConstraint,
)
from starlette.routing import Route

from backend_ops.app import models  # noqa: F401  registers metadata
from backend_ops.app.db.base import Base
from backend_ops.app.main import app
from backend_ops.app.models.evidence_exports import (
    EVIDENCE_EXPORT_STATUSES,
    EXPORT_STATUS_FAILED,
    EXPORT_STATUS_SUCCEEDED,
    EvidenceExport,
)
from backend_ops.app.schemas.evidence_exports import (
    EvidenceExportRead,
)


# --- Helpers --------------------------------------------------------------


def _table(name: str) -> Table:
    table = Base.metadata.tables.get(name)
    assert table is not None, f"expected table {name!r} on Base.metadata"
    return table


def _column_names(name: str) -> set[str]:
    return {col.name for col in _table(name).columns}


def _named_check_constraints(name: str) -> dict[str, CheckConstraint]:
    return {
        c.name: c
        for c in _table(name).constraints
        if isinstance(c, CheckConstraint) and c.name is not None
    }


def _named_unique_constraints(name: str) -> dict[str, UniqueConstraint]:
    return {
        c.name: c
        for c in _table(name).constraints
        if isinstance(c, UniqueConstraint) and c.name is not None
    }


def _foreign_keys(name: str) -> list[ForeignKeyConstraint]:
    return [
        c
        for c in _table(name).constraints
        if isinstance(c, ForeignKeyConstraint)
    ]


def _index_names(name: str) -> dict[str, Index]:
    return {
        idx.name: idx
        for idx in _table(name).indexes
        if isinstance(idx, Index) and idx.name is not None
    }


# --- 1. Registry shape ---------------------------------------------------


def test_evidence_exports_is_registered_on_metadata() -> None:
    assert "evidence_exports" in Base.metadata.tables


def test_evidence_exports_has_expected_columns() -> None:
    assert _column_names("evidence_exports") == {
        "id",
        "incident_id",
        "bundle_id",
        "export_status",
        "bundle_path",
        "created_at",
    }


def test_evidence_exports_columns_are_non_null() -> None:
    cols = {col.name: col for col in _table("evidence_exports").columns}
    for column_name in (
        "id",
        "incident_id",
        "bundle_id",
        "export_status",
        "bundle_path",
        "created_at",
    ):
        assert cols[column_name].nullable is False, column_name


def test_evidence_exports_id_is_primary_key() -> None:
    pk_cols = [
        col.name
        for col in _table("evidence_exports").primary_key.columns
    ]
    assert pk_cols == ["id"]


def test_evidence_exports_status_constants_match_closed_set() -> None:
    assert EVIDENCE_EXPORT_STATUSES == ("SUCCEEDED", "FAILED")
    assert EXPORT_STATUS_SUCCEEDED == "SUCCEEDED"
    assert EXPORT_STATUS_FAILED == "FAILED"


# --- 2. Foreign key ------------------------------------------------------


def test_incident_id_fk_targets_incidents_with_restrict() -> None:
    fks = _foreign_keys("evidence_exports")
    assert len(fks) == 1, fks
    fk = fks[0]
    assert fk.name == "fk_evidence_exports_incident_id"
    assert fk.ondelete == "RESTRICT"
    referred_columns = sorted(elem.target_fullname for elem in fk.elements)
    assert referred_columns == ["incidents.id"]
    local_columns = sorted(col.name for col in fk.columns)
    assert local_columns == ["incident_id"]


# --- 3. Named CHECK + UNIQUE ---------------------------------------------


def test_named_check_constraint_locks_export_status_vocabulary() -> None:
    checks = _named_check_constraints("evidence_exports")
    check = checks.get("ck_evidence_exports_export_status")
    assert check is not None, sorted(checks)
    rendered = str(check.sqltext)
    assert "export_status" in rendered
    assert "SUCCEEDED" in rendered
    assert "FAILED" in rendered


def test_named_unique_constraint_on_bundle_id() -> None:
    uniques = _named_unique_constraints("evidence_exports")
    uq = uniques.get("uq_evidence_exports_bundle_id")
    assert uq is not None, sorted(uniques)
    columns = sorted(col.name for col in uq.columns)
    assert columns == ["bundle_id"]


# --- 4. Indexes ----------------------------------------------------------


def test_evidence_exports_has_named_incident_index() -> None:
    idxs = _index_names("evidence_exports")
    assert "ix_evidence_exports_incident_id" in idxs, sorted(idxs)
    columns = [col.name for col in idxs["ix_evidence_exports_incident_id"].columns]
    assert columns == ["incident_id"]


def test_evidence_exports_has_composite_incident_created_at_index() -> None:
    idxs = _index_names("evidence_exports")
    assert "ix_evidence_exports_incident_created_at" in idxs, sorted(idxs)
    columns = [
        col.name
        for col in idxs[
            "ix_evidence_exports_incident_created_at"
        ].columns
    ]
    assert columns == ["incident_id", "created_at"]


# --- 5. Pydantic read schema ---------------------------------------------


def _orm_shaped_row() -> EvidenceExport:
    row = EvidenceExport(
        id="exp_m7_3a_001",
        incident_id="inc_m7_3a_probe",
        bundle_id="ops_export_inc_m7_3a_probe_aabbccddeeff",
        export_status="SUCCEEDED",
        bundle_path="/tmp/bundles/ops_export_inc_m7_3a_probe_aabbccddeeff",
    )
    row.created_at = datetime(2026, 5, 5, 12, 0, 0, tzinfo=timezone.utc)
    return row


def test_read_schema_validates_from_orm_row() -> None:
    row = _orm_shaped_row()
    read = EvidenceExportRead.model_validate(row)
    assert read.id == row.id
    assert read.incident_id == row.incident_id
    assert read.bundle_id == row.bundle_id
    assert read.export_status == "SUCCEEDED"
    assert read.bundle_path == row.bundle_path
    assert read.created_at == row.created_at


def test_read_schema_accepts_failed_status() -> None:
    row = _orm_shaped_row()
    row.export_status = "FAILED"
    read = EvidenceExportRead.model_validate(row)
    assert read.export_status == "FAILED"


def test_read_schema_rejects_unknown_status() -> None:
    row = _orm_shaped_row()
    row.export_status = "PENDING"  # not in the closed Literal
    with pytest.raises(ValidationError):
        EvidenceExportRead.model_validate(row)


def test_read_schema_rejects_extra_fields() -> None:
    row = _orm_shaped_row()
    payload = {
        "id": row.id,
        "incident_id": row.incident_id,
        "bundle_id": row.bundle_id,
        "export_status": row.export_status,
        "bundle_path": row.bundle_path,
        "created_at": row.created_at,
        # Forbidden by `extra="forbid"`.
        "oracle_truth_id": "ot_42",
    }
    with pytest.raises(ValidationError):
        EvidenceExportRead.model_validate(payload)


def test_read_schema_is_frozen() -> None:
    row = _orm_shaped_row()
    read = EvidenceExportRead.model_validate(row)
    with pytest.raises(ValidationError):
        read.export_status = "FAILED"  # type: ignore[misc]


# --- 6. Route surface unchanged ------------------------------------------


def test_export_bundle_route_added_by_m7_3b() -> None:
    """M7.3a is persistence-only — the route was added by M7.3b
    on top of this slice's `evidence_exports` model. After M7.3b
    the per-incident `POST /export-bundle` route exists; the
    aggregate `/ops/evidence-exports` collection route is still
    out of scope."""
    paths = {r.path for r in app.routes if isinstance(r, Route)}
    assert "/ops/incidents/{incident_id}/export-bundle" in paths
    assert "/ops/evidence-exports" not in paths


def test_evidence_exports_model_module_does_not_register_route() -> None:
    """M7.3a's model module is persistence-only. The route lives
    in the incidents API router (M7.3b); the model file must
    not itself register a FastAPI route."""
    import ast
    from pathlib import Path

    model_path = (
        Path(__file__).resolve().parent.parent
        / "app"
        / "models"
        / "evidence_exports.py"
    )
    tree = ast.parse(model_path.read_text(encoding="utf-8"))
    bad: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module:
            if node.module.startswith("fastapi"):
                bad.append(node.module)
            if node.module.startswith("backend_ops.app.api"):
                bad.append(node.module)
    assert not bad, f"model file must not import API layer: {bad}"


def test_no_put_patch_delete_under_ops_after_m7_3a() -> None:
    forbidden = {"PUT", "PATCH", "DELETE"}
    illegal: list[tuple[str, str]] = []
    for route in app.routes:
        if not isinstance(route, Route):
            continue
        if not route.path.startswith("/ops"):
            continue
        for method in route.methods or set():
            if method in forbidden:
                illegal.append((route.path, method))
    assert not illegal


# --- 7. Boundary: no orchestration imports in the new model -------------


def test_evidence_exports_model_does_not_import_collector_or_writer() -> None:
    """The model file is persistence-only — it must not import
    the M7.2a collector or the M7.2b writer (orchestration
    belongs to M7.3b)."""
    import ast
    from pathlib import Path

    model_path = (
        Path(__file__).resolve().parent.parent
        / "app"
        / "models"
        / "evidence_exports.py"
    )
    tree = ast.parse(model_path.read_text(encoding="utf-8"))
    bad: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module:
            if node.module.startswith(
                "backend_ops.app.services.evidence_snapshot"
            ) or node.module.startswith(
                "backend_ops.app.exporters"
            ):
                bad.append(node.module)
        elif isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name.startswith(
                    "backend_ops.app.services.evidence_snapshot"
                ) or alias.name.startswith(
                    "backend_ops.app.exporters"
                ):
                    bad.append(alias.name)
    assert not bad, (
        f"evidence_exports model must not import collector/writer: {bad}"
    )


def test_evidence_exports_schema_does_not_import_sqlalchemy() -> None:
    """Per ADR-003 the schema layer is independent of the SQL
    layer."""
    import ast
    from pathlib import Path

    schema_path = (
        Path(__file__).resolve().parent.parent
        / "app"
        / "schemas"
        / "evidence_exports.py"
    )
    tree = ast.parse(schema_path.read_text(encoding="utf-8"))
    bad: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module:
            if node.module.startswith("sqlalchemy"):
                bad.append(node.module)
            if node.module.startswith("backend_ops.app.models"):
                bad.append(node.module)
        elif isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name.startswith("sqlalchemy"):
                    bad.append(alias.name)
    assert not bad, f"schema must not import SQL layer: {bad}"
