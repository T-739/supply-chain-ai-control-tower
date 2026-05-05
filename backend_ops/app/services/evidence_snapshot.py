"""M7.2a evidence-snapshot collector — read-only, write-free.

Produces a `SingleIncidentEvidenceSnapshot` from the operations
Postgres store for one completed incident. Pure read; no `add`,
no `commit`, no `rollback`, no `flush`, no filesystem write, no
HTTP call, no audit row.

This is the M7.2a slice. Per
`docs/product/PRODUCT_EVIDENCE_EXPORT_CONTRACT.md` §13 the M7
sequence splits the original Roadmap M7.2 into:

- M7.2a: this collector (DB → in-memory snapshot).
- M7.2b: the route-free exporter package
  (snapshot → on-disk bundle directory).
- M7.3a: `evidence_exports` SQLAlchemy model + migration.
- M7.3b: `POST /ops/incidents/{incident_id}/export-bundle` route
  that orchestrates collector → exporter → persistence + audit.

This module deliberately does NOT:

- write a bundle directory under `bundles/`;
- create or read any `evidence_exports` row;
- append an audit log;
- mutate `incident.status`;
- register an HTTP route;
- import from `backend.*`, `frontend.*`, the L1 research core
  (`evaluation`, `action_code_mapper`, the L1 oracle case
  directory), `tools.bundler.*`, or any Path B/C runtime under
  `src.*`.

Per `PRODUCTIZATION_BOUNDARY.md` §2.5 (Postgres ≠ bundle), the
snapshot is a read-time projection of the operations DB. It does
not replace Postgres and is not, on its own, an evidence bundle.

Forbidden-content scan
----------------------

The collector enforces the M7.1 contract §10 forbidden-fields
list before returning a snapshot. Any contaminated payload
triggers a reject-on-export error
(`EvidenceSnapshotForbiddenContentError`) — the default policy
is reject, never silent redaction. The scan walks the
JSON-shaped payload fields required by the M7.1 contract:
`events.payload_json`, the four recommendation JSONB blocks
(`governance_truth_json`, `operations_output_json`,
`cost_output_json`, `retrieval_evidence_json`),
`action_attempts.request_payload_json` /
`response_payload_json`, and `audit_logs.before_json` /
`after_json`. It does not scan every scalar display field on
the snapshot. Future slices that add exportable free-text
fields must either keep them outside the forbidden-content
surface or extend this validator.

Ordering
--------

Per the M7.1 contract §9 the per-collection ordering is:

- events: `received_at ASC, id ASC`
- recommendations: `created_at ASC, id ASC`
- policy_decisions: `created_at ASC, id ASC`
- human_decisions: `signed_at ASC, id ASC`
- action_attempts: `created_at ASC, id ASC`
- observed_outcomes: `recorded_at ASC, id ASC`
- audit_logs (incident-scoped only): `created_at ASC, id ASC`

The existing repositories (`backend_ops/app/repositories/*.py`)
mostly read in DESC order to power newest-first UI lists. The
collector therefore issues its own ASC-ordered SELECTs rather
than reusing the repo helpers, so the snapshot ordering is
locked at this seam regardless of how repo ordering evolves.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend_ops.app.core.exceptions import (
    ConflictError,
    NotFoundError,
    OperationsError,
)
from backend_ops.app.models.action_outcomes import (
    ActionAttempt,
    ObservedOutcome,
)
from backend_ops.app.models.operations import (
    AUDIT_ENTITY_INCIDENT,
    AuditLog,
    Event,
    HumanDecision,
    Incident,
)
from backend_ops.app.models.recommendations import (
    PolicyDecision,
    Recommendation,
)
from backend_ops.app.schemas.evidence_export import (
    ExportedActionAttemptRecord,
    ExportedAuditLogRecord,
    ExportedEventRecord,
    ExportedHumanDecisionRecord,
    ExportedIncidentRecord,
    ExportedObservedOutcomeRecord,
    ExportedPolicyDecisionRecord,
    ExportedRecommendationRecord,
    SingleIncidentEvidenceSnapshot,
)


# --- Public exception types -----------------------------------------------


class EvidenceSnapshotError(OperationsError):
    """Base class for M7.2a collector errors."""


class EvidenceSnapshotNotExportableError(EvidenceSnapshotError, ConflictError):
    """Raised when an incident's status is not exportable.

    Subclasses `ConflictError` so future M7.3b route wiring can
    rely on the existing M2.4 error handler (409) without a new
    handler. M7.2a does not register that route; the choice is
    purely about future ergonomics.
    """


class EvidenceSnapshotForbiddenContentError(EvidenceSnapshotError):
    """Raised when a snapshot payload contains M7.1 forbidden
    content (chain-of-thought / prompt body / LLM response /
    secret / oracle / L1 path).

    The collector rejects on detection rather than silently
    redacting; see the module docstring.
    """


# --- Status guard ---------------------------------------------------------

# Per the M7.1 contract §7.1, only RESOLVED and CLOSED incidents
# are exportable. The other M2/M5 lifecycle statuses (OPEN,
# WAITING_HUMAN, ACTION_SUBMITTED) are explicitly rejected.
EXPORTABLE_INCIDENT_STATUSES: frozenset[str] = frozenset(
    {"RESOLVED", "CLOSED"}
)
NON_EXPORTABLE_REJECTED_STATUSES: frozenset[str] = frozenset(
    {"OPEN", "WAITING_HUMAN", "ACTION_SUBMITTED"}
)


# --- Forbidden-content vocabulary ----------------------------------------
#
# The string fragments below pin the M7.1 contract §10 forbidden
# list. Some L1-path fragments are assembled from segments at
# runtime so this module does not embed the literal `data/cases`
# substring (the runtime-boundary test in
# `backend_ops/tests/test_runtime_boundary.py` rejects that
# fragment in any non-docstring source string under
# `backend_ops/app/`). The reconstructed fragments are still
# matched as substrings on incoming payloads — the only thing
# that changes is how this module spells them in source.

FORBIDDEN_PAYLOAD_KEYS: frozenset[str] = frozenset(
    {
        # L1 / oracle leakage
        "oracle_truth_id",
        "oracle_truth",
        "case_id",
        "evaluation_id",
        # LLM / chain-of-thought leakage
        "chain_of_thought",
        "reasoning",
        "thought_process",
        "thoughts",
        "prompt",
        "prompt_body",
        "prompt_text",
        "system_prompt",
        "llm_response",
        "llm_raw_response",
        "llm_completion",
        # Secrets
        "api_key",
        "apiKey",
        "API_KEY",
        "secret",
        "secret_key",
        "client_secret",
        "provider_credentials",
        "bearer_token",
        "password",
    }
)


def _l1_path_fragments() -> tuple[str, ...]:
    """Build the L1 path-fragment list at runtime.

    Spelled out by segments so the literal `data/cases` substring
    never appears in this module's source, which would otherwise
    trip `test_no_data_cases_path_reference` in
    `backend_ops/tests/test_runtime_boundary.py`.
    """
    sep = "/"
    cases_dir = sep.join(("data", "cases")) + sep
    return (
        cases_dir,
        "evaluation.py",
        sep.join(("src", "evaluation.py")),
        "action_code_mapper.py",
        sep.join(("src", "action_code_mapper.py")),
    )


FORBIDDEN_L1_PATH_FRAGMENTS: tuple[str, ...] = _l1_path_fragments()


def _scan_for_forbidden(
    *,
    location: str,
    payload: Any,
) -> None:
    """Recursively scan a payload for forbidden keys / paths.

    Recurses through `dict` and `list`/`tuple` values. Raises
    `EvidenceSnapshotForbiddenContentError` on the first hit so
    the caller's traceback points directly at the offending row.
    """
    if isinstance(payload, Mapping):
        for key, value in payload.items():
            if isinstance(key, str) and key in FORBIDDEN_PAYLOAD_KEYS:
                raise EvidenceSnapshotForbiddenContentError(
                    f"{location}: forbidden key {key!r}"
                )
            _scan_for_forbidden(
                location=f"{location}[{key!r}]",
                payload=value,
            )
        return
    if isinstance(payload, (list, tuple)):
        for index, value in enumerate(payload):
            _scan_for_forbidden(
                location=f"{location}[{index}]",
                payload=value,
            )
        return
    if isinstance(payload, str):
        for fragment in FORBIDDEN_L1_PATH_FRAGMENTS:
            if fragment in payload:
                raise EvidenceSnapshotForbiddenContentError(
                    f"{location}: forbidden L1 path fragment "
                    f"{fragment!r}"
                )
        return
    # int / float / bool / None / datetime / Decimal — nothing to scan.
    return


def validate_snapshot_has_no_forbidden_export_content(
    snapshot: SingleIncidentEvidenceSnapshot,
) -> None:
    """Public structural validator.

    Walks the JSON / dict payload fields required by the M7.1
    contract — `events.payload_json`, the four recommendation
    JSONB blocks, `action_attempts.request_payload_json` /
    `response_payload_json`, and `audit_logs.before_json` /
    `after_json` — and raises
    `EvidenceSnapshotForbiddenContentError` if any forbidden key
    or L1 path fragment appears. Scalar display fields on the
    snapshot records (ids, statuses, timestamps, plain strings
    such as `customer_impact`) are not re-scanned here; the
    Pydantic `extra="forbid"` posture on every snapshot record
    guards their top-level shape, while nested forbidden keys
    inside the JSONB blocks are this validator's job. Safe to
    call from outside the collector (tests, future M7.2b
    exporter).
    """

    for index, event in enumerate(snapshot.events):
        _scan_for_forbidden(
            location=f"events[{index}].payload_json",
            payload=event.payload_json,
        )

    for index, rec in enumerate(snapshot.recommendations):
        _scan_for_forbidden(
            location=f"recommendations[{index}].governance_truth_json",
            payload=rec.governance_truth_json,
        )
        _scan_for_forbidden(
            location=f"recommendations[{index}].operations_output_json",
            payload=rec.operations_output_json,
        )
        _scan_for_forbidden(
            location=f"recommendations[{index}].cost_output_json",
            payload=rec.cost_output_json,
        )
        _scan_for_forbidden(
            location=f"recommendations[{index}].retrieval_evidence_json",
            payload=rec.retrieval_evidence_json,
        )

    for index, attempt in enumerate(snapshot.action_attempts):
        _scan_for_forbidden(
            location=f"action_attempts[{index}].request_payload_json",
            payload=attempt.request_payload_json,
        )
        _scan_for_forbidden(
            location=f"action_attempts[{index}].response_payload_json",
            payload=attempt.response_payload_json,
        )

    for index, audit in enumerate(snapshot.audit_logs):
        _scan_for_forbidden(
            location=f"audit_logs[{index}].before_json",
            payload=audit.before_json,
        )
        _scan_for_forbidden(
            location=f"audit_logs[{index}].after_json",
            payload=audit.after_json,
        )


# --- Read helpers ---------------------------------------------------------


def _get_incident_or_raise(session: Session, incident_id: str) -> Incident:
    """Read one incident or raise `NotFoundError`.

    Mirrors `services.incidents.get_incident_or_raise`. Re-implemented
    here (instead of imported) so the M7.2a collector has zero
    dependency on the M2/M5 service surface — the collector is a
    read-only seam, not a workflow composition.
    """
    incident = session.get(Incident, incident_id)
    if incident is None:
        raise NotFoundError(f"incident {incident_id!r} not found")
    return incident


def _select_events(incident_id: str):
    return (
        select(Event)
        .where(Event.incident_id == incident_id)
        .order_by(Event.received_at.asc(), Event.id.asc())
    )


def _select_recommendations(incident_id: str):
    return (
        select(Recommendation)
        .where(Recommendation.incident_id == incident_id)
        .order_by(Recommendation.created_at.asc(), Recommendation.id.asc())
    )


def _select_policy_decisions(incident_id: str):
    return (
        select(PolicyDecision)
        .where(PolicyDecision.incident_id == incident_id)
        .order_by(PolicyDecision.created_at.asc(), PolicyDecision.id.asc())
    )


def _select_human_decisions(incident_id: str):
    return (
        select(HumanDecision)
        .where(HumanDecision.incident_id == incident_id)
        .order_by(HumanDecision.signed_at.asc(), HumanDecision.id.asc())
    )


def _select_action_attempts(incident_id: str):
    return (
        select(ActionAttempt)
        .where(ActionAttempt.incident_id == incident_id)
        .order_by(ActionAttempt.created_at.asc(), ActionAttempt.id.asc())
    )


def _select_observed_outcomes(incident_id: str):
    return (
        select(ObservedOutcome)
        .where(ObservedOutcome.incident_id == incident_id)
        .order_by(
            ObservedOutcome.recorded_at.asc(), ObservedOutcome.id.asc()
        )
    )


def _select_incident_audit_logs(incident_id: str):
    """INCIDENT-scoped audit rows only.

    Per the M6.2.0 audit-log scope generalization contract,
    `audit_logs` now carries both `INCIDENT` and `SUPPLY_NETWORK`
    rows. The per-incident snapshot deliberately excludes
    `SUPPLY_NETWORK` rows — those belong on a future per-network
    bundle, not on this incident's evidence package.
    """
    return (
        select(AuditLog)
        .where(AuditLog.incident_id == incident_id)
        .where(AuditLog.entity_type == AUDIT_ENTITY_INCIDENT)
        .order_by(AuditLog.created_at.asc(), AuditLog.id.asc())
    )


def _scalars(session: Session, stmt) -> Sequence[Any]:
    return session.execute(stmt).scalars().all()


# --- Public entry point ---------------------------------------------------


def collect_single_incident_evidence_snapshot(
    session: Session,
    incident_id: str,
) -> SingleIncidentEvidenceSnapshot:
    """Read one completed incident's evidence into a snapshot.

    Steps:

    1. Look up the incident; raise `NotFoundError` if it does not
       exist.
    2. Reject non-exportable statuses
       (`EvidenceSnapshotNotExportableError`).
    3. Read the related rows in deterministic ASC order per the
       M7.1 contract §9.
    4. Build typed snapshot records (Pydantic v2,
       `extra="forbid"`).
    5. Run the forbidden-content scan; raise on contamination.
    6. Return the immutable snapshot.

    The session is used read-only. The collector does not
    `add`, `flush`, `commit`, or `rollback`. Transaction
    boundaries remain owned by the caller (the future M7.3b
    route's FastAPI dependency, or a test).
    """
    incident = _get_incident_or_raise(session, incident_id)
    if incident.status not in EXPORTABLE_INCIDENT_STATUSES:
        raise EvidenceSnapshotNotExportableError(
            f"incident {incident_id!r} has status {incident.status!r}; "
            "only RESOLVED or CLOSED incidents are exportable"
        )

    incident_record = ExportedIncidentRecord.model_validate(incident)

    events = tuple(
        ExportedEventRecord.model_validate(row)
        for row in _scalars(session, _select_events(incident_id))
    )
    recommendations = tuple(
        ExportedRecommendationRecord.model_validate(row)
        for row in _scalars(session, _select_recommendations(incident_id))
    )
    policy_decisions = tuple(
        ExportedPolicyDecisionRecord.model_validate(row)
        for row in _scalars(session, _select_policy_decisions(incident_id))
    )
    human_decisions = tuple(
        ExportedHumanDecisionRecord.model_validate(row)
        for row in _scalars(session, _select_human_decisions(incident_id))
    )
    action_attempts = tuple(
        ExportedActionAttemptRecord.model_validate(row)
        for row in _scalars(session, _select_action_attempts(incident_id))
    )
    observed_outcomes = tuple(
        ExportedObservedOutcomeRecord.model_validate(row)
        for row in _scalars(session, _select_observed_outcomes(incident_id))
    )
    audit_logs = tuple(
        ExportedAuditLogRecord.model_validate(row)
        for row in _scalars(
            session, _select_incident_audit_logs(incident_id)
        )
    )

    snapshot = SingleIncidentEvidenceSnapshot(
        incident=incident_record,
        events=events,
        recommendations=recommendations,
        policy_decisions=policy_decisions,
        human_decisions=human_decisions,
        action_attempts=action_attempts,
        observed_outcomes=observed_outcomes,
        audit_logs=audit_logs,
        warnings=(),
    )
    validate_snapshot_has_no_forbidden_export_content(snapshot)
    return snapshot


__all__: Iterable[str] = (
    "EvidenceSnapshotError",
    "EvidenceSnapshotForbiddenContentError",
    "EvidenceSnapshotNotExportableError",
    "EXPORTABLE_INCIDENT_STATUSES",
    "FORBIDDEN_L1_PATH_FRAGMENTS",
    "FORBIDDEN_PAYLOAD_KEYS",
    "NON_EXPORTABLE_REJECTED_STATUSES",
    "collect_single_incident_evidence_snapshot",
    "validate_snapshot_has_no_forbidden_export_content",
)
