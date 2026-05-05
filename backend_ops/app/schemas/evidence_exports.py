"""M7.3a Pydantic v2 read schema for the `evidence_exports` table.

Per ADR-003, schemas are independent of SQLAlchemy models. This
module MUST NOT import from `backend_ops.app.models.*` or any
SQLAlchemy class. The string `Literal[...]` enum mirrors the
model-level CHECK constraint; the duplication is intentional —
the constraint guards the DB, the literal guards the API.

Read-only schema in this slice. M7.3a deliberately does NOT
add:

- request schemas for `POST /ops/incidents/{id}/export-bundle`
  (M7.3b owns that route shape);
- a write schema with mutator-style validators;
- any schema describing the on-disk bundle layout (M7.2b
  already pinned that on `backend_ops/app/schemas/evidence_export.py`).
"""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

# Closed `export_status` vocabulary, mirrors
# `backend_ops.app.models.evidence_exports.EVIDENCE_EXPORT_STATUSES`.
EvidenceExportStatus = Literal["SUCCEEDED", "FAILED"]


class EvidenceExportRead(BaseModel):
    """Read-shape for a persisted `evidence_exports` row.

    Field-for-field with RFC §10.4 `evidence_exports`:
    `id`, `incident_id`, `bundle_id`, `export_status`,
    `bundle_path`, `created_at`. `extra="forbid"` keeps the
    closed shape honest — a stray `oracle_truth_id`,
    `chain_of_thought`, `prompt`, `llm_response`, etc. fails
    Pydantic validation here at the API boundary.
    """

    model_config = ConfigDict(
        from_attributes=True, frozen=True, extra="forbid"
    )

    id: str = Field(min_length=1, max_length=64)
    incident_id: str = Field(min_length=1, max_length=64)
    bundle_id: str = Field(min_length=1, max_length=255)
    export_status: EvidenceExportStatus
    bundle_path: str = Field(min_length=1, max_length=1024)
    created_at: datetime


class ExportBundleResponse(BaseModel):
    """Response body for
    `POST /ops/incidents/{incident_id}/export-bundle` (M7.3b).

    Shape:

    - `evidence_export` — the persisted `evidence_exports`
      row.
    - `audit_event_name` — closed literal `"evidence.exported"`.
    - `audit_log_id` — id of the matching `audit_logs` row.

    Deliberately omits any bundle file contents, any
    `oracle_truth_id`, `case_id`, `evaluation_id`,
    `chain_of_thought`, `prompt`, or `llm_response` field.
    `extra="forbid"` rejects stray keys at the schema layer.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    evidence_export: EvidenceExportRead
    audit_event_name: Literal["evidence.exported"]
    audit_log_id: str = Field(min_length=1, max_length=64)
