"""Pydantic v2 schemas for the M3 recommendation slice (M3.1b).

This module is **schema-only**. Per the M3.1a contract
(`docs/product/M3_TRUTH_RECOMMENDATION_CONTRACT.md`) M3.1b must not:

- create any SQLAlchemy model;
- create any Alembic migration;
- add any HTTP route, repository, or service;
- import Path B / Path C runtime (`src/event_loop_c.py`,
  `src/session/*`, `src/agent_memory/*`, `src/adaptive/*`,
  `src/correlator/*`, `src/replan/*`);
- read or import any L1 research-core artifact (`data/cases/`,
  `evaluation.py`, `src/evaluation.py`, `action_code_mapper.py`,
  `src/action_code_mapper.py`).

Two layers of types live here:

1. **Truth / decision reference schemas** — `OracleTruthRef`,
   `GovernanceTruth`, `PolicyDecisionRef`, `EffectiveDecisionRef`,
   `ObservedOutcomeRef`. These pin the field shapes from RFC §6.1–§6.5.
   `OracleTruthRef` and `ObservedOutcomeRef` are typing-only boundary
   schemas: they exist so that callers can talk about these truth
   types in code, but they do **not** authorize M3 persistence.
2. **Read / response schemas** — `RecommendationRead`,
   `PolicyDecisionRead`, `RunRecommendationResponse`. These mirror the
   planned M3 `recommendations` and `policy_decisions` table fields
   from RFC §10.4 (see `docs/product/M3_1B_SCHEMA_MAPPING.md`) plus
   the one beyond-RFC field documented there.

Closed-vocabulary string values come from
`backend_ops.app.core.recommendation_constants` so the same constants
are reusable by M3 service / repository code without a Pydantic
dependency.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from backend_ops.app.core.recommendation_constants import (
    RECOMMENDATION_RUN_AUDIT_EVENT_NAME,
)

# --- Closed Literals -------------------------------------------------------
#
# Mirror the plain-string constants in
# `backend_ops.app.core.recommendation_constants`. The duplication is
# intentional: the `Literal` form is what Pydantic uses for runtime
# rejection of bad values, the constants module is what non-Pydantic
# code (services, repositories, tests) imports.

PolicyRoute = Literal["AUTO_EXECUTE", "HUMAN_REQUIRED"]
RiskLevel = Literal["LOW", "MEDIUM", "HIGH"]
RecommendationStatus = Literal["PROPOSED"]
EffectiveDecisionM3ExecutionStatus = Literal["NOT_EXECUTED_IN_M3"]
OracleTruthSource = Literal["L1_BENCHMARK_ONLY"]
RecommendationRunAuditEventName = Literal["recommendation.run"]


# --- Truth / decision reference schemas ------------------------------------
#
# Truth schemas are `frozen=True` because RFC §6.2 and the M3.1a
# contract require GovernanceTruth (and the surrounding truth refs) to
# be immutable per recommendation row. `extra="forbid"` keeps the
# closed shape honest: a typo or rogue caller cannot smuggle extra
# keys into the JSONB snapshot stored in
# `recommendations.governance_truth_json`.


class _TruthModel(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class OracleTruthRef(_TruthModel):
    """Typing-only reference to an L1 OracleTruth case.

    OracleTruth lives **only** in `data/cases/` (the L1 benchmark).
    Per `PRODUCTIZATION_BOUNDARY.md` §2.4 and the M3.1a contract §4,
    no `backend_ops/` runtime module reads or imports the L1 research
    core, and no `oracle_truths` table is created in `backend_ops`.

    This schema exists so that documentation, tests, and future
    research-side tooling can talk about an OracleTruth reference in
    a typed way. It must not be persisted via any M3 write path.
    """

    source: OracleTruthSource = "L1_BENCHMARK_ONLY"
    notes: str | None = None


class GovernanceTruth(_TruthModel):
    """The recommendation kernel's governance snapshot.

    Maps to the JSONB stored in `recommendations.governance_truth_json`
    (RFC §10.4 + M3.1a contract §5.1). Field names mirror RFC §6.2.
    Immutable per recommendation row: a rerun creates a new
    `recommendations` row; the old row's `governance_truth_json` is
    never edited (M3 invariant locked in M3.8).
    """

    risk_level: RiskLevel
    recommended_action: str = Field(min_length=1, max_length=64)
    recommended_candidate_type: str = Field(min_length=1, max_length=64)
    governance_version: str = Field(min_length=1, max_length=64)
    evidence_refs: list[str] = Field(default_factory=list)


class PolicyDecisionRef(_TruthModel):
    """Closed-shape policy gate output.

    Mirrors the planned `policy_decisions` columns from RFC §10.4.
    Carries no DB id / timestamps — those are added by
    `PolicyDecisionRead` (the persisted-row shape).
    """

    route: PolicyRoute
    risk_level: RiskLevel
    reason_code: str = Field(min_length=1, max_length=64)
    policy_version: str = Field(min_length=1, max_length=64)


class EffectiveDecisionRef(_TruthModel):
    """The system's actually-routed decision in M3.

    RFC §6.3's `EffectiveDecisionRef` includes an `execution_status`
    field. In M3 the execution side does not exist yet (M5 owns
    `action_attempts`), so `execution_status` is locked to
    `NOT_EXECUTED_IN_M3` at the type level. The M5 schema PR will
    introduce a separate post-execution shape. Until then,
    `action_taken` may be `None` (no action has run) and
    `execution_status` may not be anything other than the M3 sentinel.
    """

    final_route: PolicyRoute
    effective_risk: RiskLevel
    policy_source: str = Field(min_length=1, max_length=64)
    action_taken: str | None = None
    execution_status: EffectiveDecisionM3ExecutionStatus = "NOT_EXECUTED_IN_M3"


class ObservedOutcomeRef(_TruthModel):
    """Typing-only reference to an M5 ObservedOutcome.

    ObservedOutcome is owned by M5 (`observed_outcomes` table,
    `POST /ops/incidents/{id}/record-outcome`). Per RFC §6.5 and
    `PRODUCTIZATION_BOUNDARY.md` §2.7, an ObservedOutcome must
    **never** automatically become OracleTruth.

    This schema exists so that M3 code can refer to an ObservedOutcome
    boundary without pre-implementing M5. It does not authorize M3
    persistence; no `observed_outcomes` table or route is created in
    M3 (M3.1a contract §3).
    """

    outcome_id: str | None = None
    incident_id: str | None = None
    notes: str | None = None


# --- Read / response schemas -----------------------------------------------
#
# These mirror the planned M3 `recommendations` and `policy_decisions`
# table shapes (see `docs/product/M3_1B_SCHEMA_MAPPING.md`). They are
# `from_attributes=True` so that, once the M3.2 SQLAlchemy models
# land, repositories can return the ORM rows directly via
# `RecommendationRead.model_validate(row)`. They are `frozen=True` to
# make accidental mutation a type error.


class _ReadModel(BaseModel):
    model_config = ConfigDict(from_attributes=True, frozen=True, extra="forbid")


class RecommendationRead(_ReadModel):
    """Read-shape for a planned `recommendations` row.

    Field-for-field with RFC §10.4 `recommendations`. The
    `governance_truth` field is the typed `GovernanceTruth` schema,
    not an untyped dict, so callers that accept a `RecommendationRead`
    cannot accidentally read a stale or partially-validated snapshot.

    The `*_json` payloads (`operations_output_json`,
    `cost_output_json`, `retrieval_evidence_json`) remain typed as
    `dict[str, Any]` because their shapes are pinned by separate
    slices: M3.3 (operations_output, cost_output) and M3.7
    (retrieval_evidence). Once those shapes are stable they may be
    promoted to dedicated Pydantic models.
    """

    id: str
    incident_id: str
    governance_truth: GovernanceTruth
    operations_output_json: dict[str, Any] = Field(default_factory=dict)
    cost_output_json: dict[str, Any] = Field(default_factory=dict)
    retrieval_evidence_json: dict[str, Any] = Field(default_factory=dict)
    model_version: str = Field(min_length=1, max_length=64)
    policy_version: str = Field(min_length=1, max_length=64)
    created_at: datetime
    # Beyond RFC §10.4 — added in M3.9a as a nullable FK to
    # `prompt_versions.id`. M3.9b binds every new recommendation to
    # the seeded default prompt version row, so freshly-created rows
    # have a non-null id; pre-M3.9b rows (none in v0.1) would carry
    # `None`.
    prompt_version_id: str | None = None


class PolicyDecisionRead(_ReadModel):
    """Read-shape for a planned `policy_decisions` row.

    Field-for-field with RFC §10.4 `policy_decisions`, plus one
    explicit beyond-RFC field: `recommendation_id`. See
    `docs/product/M3_1B_SCHEMA_MAPPING.md` for the justification —
    the run endpoint emits the recommendation and the policy decision
    as one atomic pair, and the explicit FK-style id makes that
    pairing recoverable from the `policy_decisions` row alone.
    """

    id: str
    incident_id: str
    # Beyond-RFC §10.4 — see docs/product/M3_1B_SCHEMA_MAPPING.md.
    recommendation_id: str
    route: PolicyRoute
    risk_level: RiskLevel
    reason_code: str = Field(min_length=1, max_length=64)
    policy_version: str = Field(min_length=1, max_length=64)
    created_at: datetime


class RunRecommendationResponse(BaseModel):
    """Planned response body for the future M3.6 endpoint
    `POST /ops/incidents/{incident_id}/run-recommendation`.

    Returns the run-pair (recommendation + policy decision) plus the
    closed audit event name written to `audit_logs` for this call
    (M3.1a contract §6, §7). The audit event name is encoded as a
    `Literal` so any future caller that tries to substitute a
    different audit name fails at the schema layer.

    No HTTP route is implemented in M3.1b; this schema simply pins
    the response shape.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    recommendation: RecommendationRead
    policy_decision: PolicyDecisionRead
    audit_event_name: RecommendationRunAuditEventName = (
        RECOMMENDATION_RUN_AUDIT_EVENT_NAME  # type: ignore[assignment]
    )
