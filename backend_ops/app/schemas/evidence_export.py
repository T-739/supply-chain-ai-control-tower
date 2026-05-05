"""M7.2a evidence-export read schemas — read-only snapshot shapes.

Pydantic v2 read schemas for the in-memory snapshot produced by
`backend_ops.app.services.evidence_snapshot.collect_single_incident_evidence_snapshot`.

This module is the typed wire shape between the M7.2a snapshot
collector and the future (M7.2b) route-free exporter package. It
deliberately does NOT:

- introduce any HTTP route, FastAPI dependency, or request handler;
- introduce any SQLAlchemy model or Alembic migration;
- describe an `evidence_exports` row (M7.3a);
- describe a bundle file layout (M7.2b);
- describe any review / audit report shape (M7.4);
- describe any B5 model change (M7.5).

Per ADR-003 and the M3 / M5 schema convention, schemas are
independent of SQLAlchemy models and MUST NOT import from
`backend_ops.app.models.*`. The snapshot is a *projection* of the
operations DB; its shape is pinned by
`docs/product/PRODUCT_EVIDENCE_EXPORT_CONTRACT.md` §7.

Truth-type separation (M7.1 contract §8) is enforced structurally:

- `OracleTruth` is absent — there is no `OracleTruthRef` field.
- `GovernanceTruth` is carried only inside
  `ExportedRecommendationRecord.governance_truth_json`.
- `PolicyDecision` is carried only inside
  `ExportedPolicyDecisionRecord`.
- `HumanSignedDecision` is carried only inside
  `ExportedHumanDecisionRecord`.
- `ObservedOutcome` is carried only inside
  `ExportedObservedOutcomeRecord` and is operational evidence,
  never `OracleTruth` (RFC §15.3 #3,
  `PRODUCTIZATION_BOUNDARY.md` §2.7).
- `AuditLog` is the timeline / pointer record, not a payload
  duplicate.

`extra="forbid"` on every snapshot record enforces the closed
top-level shape: a snapshot record cannot carry an unknown
top-level field (e.g. a stray `chain_of_thought`, `prompt`,
`llm_response`, or `oracle_truth_id` declared as a *direct*
attribute of one of these records would fail Pydantic
validation here). It does **not** inspect keys nested inside
the JSONB / `dict[str, Any]` payload columns —
`payload_json`, the four recommendation JSONB blocks,
`request_payload_json` / `response_payload_json`,
`before_json` / `after_json`. Forbidden keys nested inside
those payloads are enforced separately by
`validate_snapshot_has_no_forbidden_export_content` in
`backend_ops.app.services.evidence_snapshot`. The two layers
are complementary: schema-level `extra="forbid"` guards the
record shape, the service-level scan walks the payload
contents.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

# Closed status vocabularies mirror the model-level CHECK constraints
# in `backend_ops/app/models/operations.py` and
# `backend_ops/app/models/action_outcomes.py`. Duplication is
# intentional: the constraint guards the DB; the literal guards
# the snapshot shape.
ExportableIncidentStatus = Literal["RESOLVED", "CLOSED"]
EventSourceType = Literal["CSV", "WEBHOOK", "MANUAL", "MOCK_CONNECTOR"]
AuditActorType = Literal["SYSTEM", "USER", "CONNECTOR"]
# M6.2.0 — only INCIDENT-scoped audit rows appear in a per-incident
# snapshot. Network-scoped rows are excluded by the collector.
AuditEntityType = Literal["INCIDENT"]
HumanDecisionType = Literal[
    "APPROVE", "REJECT", "OVERRIDE", "REQUEST_MORE_INFO"
]
SelectedActionType = Literal[
    "EXPEDITE", "TRANSFER", "COMPENSATE", "NO_ACTION"
]
PolicyRoute = Literal["AUTO_EXECUTE", "HUMAN_REQUIRED"]
RiskLevel = Literal["LOW", "MEDIUM", "HIGH"]
ActionAttemptType = Literal[
    "EXPEDITE", "TRANSFER", "COMPENSATE", "NO_ACTION"
]
ActionAttemptStatus = Literal[
    "PENDING", "EXECUTED", "FAILED", "CANCELLED"
]


class _SnapshotModel(BaseModel):
    """Frozen + closed-shape base for every snapshot record.

    `from_attributes=True` — let Pydantic build records straight
    from SQLAlchemy ORM rows. `frozen=True` — the snapshot is
    read-only; no caller may mutate a record after construction.
    `extra="forbid"` — every snapshot record rejects unknown
    *top-level* keys. This guards the record shape only; it does
    not inspect the contents of nested JSONB / `dict[str, Any]`
    payload columns. The M7.1 forbidden-content list is enforced
    against those nested payloads by
    `validate_snapshot_has_no_forbidden_export_content` in the
    service layer, which is the complementary layer to this
    schema posture.
    """

    model_config = ConfigDict(
        from_attributes=True, frozen=True, extra="forbid"
    )


class ExportedIncidentRecord(_SnapshotModel):
    id: str
    organization_id: str
    network_id: str | None = None
    title: str
    incident_type: str
    severity: str
    status: ExportableIncidentStatus
    created_at: datetime
    updated_at: datetime
    sla_deadline_at: datetime | None = None


class ExportedEventRecord(_SnapshotModel):
    id: str
    incident_id: str
    event_type: str
    source_type: EventSourceType
    payload_json: dict[str, Any] | None = None
    received_at: datetime


class ExportedRecommendationRecord(_SnapshotModel):
    id: str
    incident_id: str
    governance_truth_json: dict[str, Any]
    operations_output_json: dict[str, Any]
    cost_output_json: dict[str, Any]
    retrieval_evidence_json: dict[str, Any]
    model_version: str
    policy_version: str
    created_at: datetime


class ExportedPolicyDecisionRecord(_SnapshotModel):
    id: str
    incident_id: str
    recommendation_id: str
    route: PolicyRoute
    risk_level: RiskLevel
    reason_code: str
    policy_version: str
    created_at: datetime


class ExportedHumanDecisionRecord(_SnapshotModel):
    id: str
    incident_id: str
    user_id: str
    role: str
    decision_type: HumanDecisionType
    selected_action_type: SelectedActionType | None = None
    rationale: str | None = None
    signed_at: datetime


class ExportedActionAttemptRecord(_SnapshotModel):
    id: str
    incident_id: str
    action_type: ActionAttemptType
    status: ActionAttemptStatus
    request_payload_json: dict[str, Any]
    response_payload_json: dict[str, Any] | None = None
    created_at: datetime
    completed_at: datetime | None = None


class ExportedObservedOutcomeRecord(_SnapshotModel):
    id: str
    incident_id: str
    action_attempt_id: str
    cost_actual: float = Field(ge=0)
    sla_preserved: bool
    delay_hours: float = Field(ge=0)
    customer_impact: str | None = None
    outcome_status: str = Field(min_length=1, max_length=64)
    recorded_at: datetime


class ExportedAuditLogRecord(_SnapshotModel):
    id: str
    incident_id: str
    entity_type: AuditEntityType
    entity_id: str | None = None
    actor_type: AuditActorType
    actor_id: str | None = None
    event_name: str
    before_json: dict[str, Any] | None = None
    after_json: dict[str, Any] | None = None
    created_at: datetime


class EvidenceSnapshotWarning(BaseModel):
    """A non-fatal note attached to the snapshot.

    Warnings exist for the future exporter (M7.2b) to surface
    deterministic-but-noteworthy observations (e.g. an exportable
    incident with zero observed outcomes). They are **not** a
    smuggling channel for forbidden content: every warning carries
    a closed `code` and a short, human-readable `message`. The
    M7.2a collector does not currently emit warnings; the field is
    reserved so M7.2b can add them without churning this schema.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    code: str = Field(min_length=1, max_length=64)
    message: str = Field(min_length=1, max_length=512)


class SingleIncidentEvidenceSnapshot(BaseModel):
    """In-memory snapshot of one closed incident's evidence.

    Produced by the M7.2a collector and consumed by the future
    M7.2b exporter package. Contains exactly one incident plus
    every related operational record in the M7.1-contract order.

    Per `PRODUCTIZATION_BOUNDARY.md` §2.5 (Postgres ≠ bundle), the
    snapshot is a read-time projection: it does not replace the
    Operations DB and it is not, on its own, a bundle. The bundle
    write surface lives in M7.2b; the persistence row in M7.3a.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    incident: ExportedIncidentRecord
    events: tuple[ExportedEventRecord, ...] = Field(default_factory=tuple)
    recommendations: tuple[ExportedRecommendationRecord, ...] = Field(
        default_factory=tuple
    )
    policy_decisions: tuple[ExportedPolicyDecisionRecord, ...] = Field(
        default_factory=tuple
    )
    human_decisions: tuple[ExportedHumanDecisionRecord, ...] = Field(
        default_factory=tuple
    )
    action_attempts: tuple[ExportedActionAttemptRecord, ...] = Field(
        default_factory=tuple
    )
    observed_outcomes: tuple[ExportedObservedOutcomeRecord, ...] = Field(
        default_factory=tuple
    )
    audit_logs: tuple[ExportedAuditLogRecord, ...] = Field(
        default_factory=tuple
    )
    warnings: tuple[EvidenceSnapshotWarning, ...] = Field(
        default_factory=tuple
    )
