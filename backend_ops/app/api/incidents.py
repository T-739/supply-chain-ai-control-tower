"""Operations API incident routes.

Surface as of M2.8:
- `POST /ops/incidents`                                    — create incident (+ optional
                                                              initial event, + audit
                                                              row(s)). M2.2.
- `GET  /ops/incidents`                                    — queue list with filters. M2.3.
- `GET  /ops/incidents/{incident_id}`                      — incident detail + events. M2.4.
- `POST /ops/incidents/{incident_id}/events`               — append one event + audit
                                                              row. M2.5.
- `POST /ops/incidents/{incident_id}/status-transition`    — transition status; bumps
                                                              `updated_at` and appends
                                                              one audit row. M2.6.
- `POST /ops/incidents/{incident_id}/human-decision`       — append one human-signed
                                                              decision + audit row.
                                                              Requires `X-Demo-User-Email`
                                                              header. M2.7.
- `GET  /ops/incidents/{incident_id}/audit`                — read append-only audit
                                                              timeline for the incident,
                                                              ordered chronologically. M2.8.

Routes stay thin — they generate IDs, call services, and translate
ORM rows into Pydantic response schemas. All business logic lives
in the service layer; the FastAPI dependency
(`backend_ops.app.db.dependencies.get_db_session`) owns transaction
boundaries (commit on success, rollback on exception, close).

Per ADR-005, demo identity (`X-Demo-User-Email` → seeded user)
is resolved for the human-decision signing path. Earlier write paths
that do not yet require an operator identity still record
`actor_type="SYSTEM"`, `actor_id=None` until they are explicitly
wired to demo identity in a later slice.
"""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend_ops.app.api.dependencies import (
    get_evidence_export_root,
    resolve_demo_user,
)
from backend_ops.app.core import ids
from backend_ops.app.core.exceptions import ConflictError
from backend_ops.app.db.dependencies import get_db_session
from backend_ops.app.exporters.evidence_bundle import (
    EvidenceBundleAlreadyExistsError,
    EvidenceBundleInvalidIdError,
    EvidenceBundleInvalidTimestampError,
)
from backend_ops.app.models.identity import User
from backend_ops.app.schemas.action_outcomes import (
    ActionAttemptRead,
    ExecuteActionResponse,
    ObservedOutcomeRead,
    PreconditionRead,
    RecordOutcomeRequest,
    RecordOutcomeResponse,
    SimulationRead,
)
from backend_ops.app.schemas.evidence_exports import (
    EvidenceExportRead,
    ExportBundleResponse,
)
from backend_ops.app.schemas.operations import (
    AuditLogRead,
    AuditTimelineResponse,
    EventAppendRequest,
    EventAppendResponse,
    EventRead,
    HumanDecisionCreateRequest,
    HumanDecisionCreateResponse,
    HumanDecisionRead,
    IncidentCreateRequest,
    IncidentCreateResponse,
    IncidentDetailResponse,
    IncidentListResponse,
    IncidentRead,
    IncidentStatus,
    IncidentStatusTransitionRequest,
    IncidentStatusTransitionResponse,
)
from backend_ops.app.schemas.recommendations import (
    GovernanceTruth,
    PolicyDecisionRead,
    RecommendationRead,
    RunRecommendationResponse,
)
from backend_ops.app.services import action_execution as action_execution_service
from backend_ops.app.services import events as events_service
from backend_ops.app.services import human_decisions as human_decisions_service
from backend_ops.app.services import incidents as incidents_service
from backend_ops.app.services import outcome_recording as outcome_recording_service
from backend_ops.app.services import recommendations as recommendations_service
from backend_ops.app.services import (
    evidence_export_service as evidence_export_service,
)
from backend_ops.app.services.action_execution import (
    ACTION_EXECUTION_ATTEMPTED_AUDIT_NAME,
)
from backend_ops.app.services.evidence_export_service import (
    EVIDENCE_EXPORTED_AUDIT_NAME,
)
from backend_ops.app.services.evidence_snapshot import (
    EvidenceSnapshotForbiddenContentError,
    EvidenceSnapshotNotExportableError,
)
from backend_ops.app.services.outcome_recording import (
    OUTCOME_OBSERVED_RECORDED_AUDIT_NAME,
)

router = APIRouter(prefix="/ops/incidents", tags=["incidents"])


@router.post(
    "",
    response_model=IncidentCreateResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_incident(
    request: IncidentCreateRequest,
    user: User = Depends(resolve_demo_user),
    session: Session = Depends(get_db_session),
) -> IncidentCreateResponse:
    """Per the M3 closeout audit risk M-1, this operator-triggered
    write requires demo identity (`X-Demo-User-Email`) and records
    `actor_type="USER"` / `actor_id=user.id` on every audit row it
    appends (incident.created and, when an initial event is
    supplied, incident.event.appended). Missing / unknown / inactive
    users get 401 from `resolve_demo_user`. The service default may
    remain SYSTEM for future non-HTTP callers (e.g. a cron tick),
    but this HTTP route always passes USER.
    """
    incident_id = request.id or ids.generate_incident_id()
    incident_audit_log_id = ids.generate_audit_log_id()

    initial_event_payload: dict | None = None
    initial_event_id: str | None = None
    initial_event_audit_log_id: str | None = None
    if request.initial_event is not None:
        initial_event_id = (
            request.initial_event.id or ids.generate_event_id()
        )
        initial_event_audit_log_id = ids.generate_audit_log_id()
        initial_event_payload = {
            "event_type": request.initial_event.event_type,
            "source_type": request.initial_event.source_type,
            "payload_json": request.initial_event.payload_json,
        }

    created = incidents_service.create_incident(
        session,
        incident_id=incident_id,
        organization_id=request.organization_id,
        title=request.title,
        incident_type=request.incident_type,
        severity=request.severity,
        status=request.status,
        network_id=request.network_id,
        sla_deadline_at=request.sla_deadline_at,
        initial_event=initial_event_payload,
        initial_event_id=initial_event_id,
        incident_audit_log_id=incident_audit_log_id,
        initial_event_audit_log_id=initial_event_audit_log_id,
        actor_type="USER",
        actor_id=user.id,
    )

    return IncidentCreateResponse(
        incident=IncidentRead.model_validate(created.incident),
        initial_event_id=(
            created.initial_event.id
            if created.initial_event is not None
            else None
        ),
        audit_log_ids=[row.id for row in created.audit_logs],
    )


@router.get("", response_model=IncidentListResponse)
def list_incidents(
    organization_id: str | None = Query(default=None),
    status: IncidentStatus | None = Query(default=None),
    severity: str | None = Query(default=None),
    incident_type: str | None = Query(default=None),
    session: Session = Depends(get_db_session),
) -> IncidentListResponse:
    """Return the incident queue with simple equality filters.

    Filters are AND-combined; a `None` filter is ignored. Ordering is
    `created_at DESC, id ASC` (handled by the repo). Invalid `status`
    values are rejected as 422 by FastAPI's `Literal` validation
    before the request reaches the DB.
    """
    rows = incidents_service.list_incidents(
        session,
        organization_id=organization_id,
        status=status,
        severity=severity,
        incident_type=incident_type,
    )
    items = [IncidentRead.model_validate(row) for row in rows]
    return IncidentListResponse(items=items, count=len(items))


@router.post(
    "/{incident_id}/events",
    response_model=EventAppendResponse,
    status_code=status.HTTP_201_CREATED,
)
def append_event(
    incident_id: str,
    request: EventAppendRequest,
    user: User = Depends(resolve_demo_user),
    session: Session = Depends(get_db_session),
) -> EventAppendResponse:
    """Append one event to an existing incident.

    Per ADR-004, this is the dedicated long-term ingestion path
    (mock webhooks, CSV / JSON importers, manual operator entries).
    Each successful append writes one `events` row plus one
    `audit_logs` row (`event_name="incident.event.appended"`),
    both inside the request transaction. Existing events are
    never modified or deleted.

    Per the M3 closeout audit risk M-1, this operator-triggered
    write requires demo identity (`X-Demo-User-Email`) and records
    `actor_type="USER"` / `actor_id=user.id` on the audit row.
    Missing / unknown / inactive users get 401 from
    `resolve_demo_user`.

    Raises `NotFoundError` (mapped to 404 by the app-level handler)
    when the incident does not exist.
    """
    event_id = request.id or ids.generate_event_id()
    audit_log_id = ids.generate_audit_log_id()

    appended = events_service.append_event(
        session,
        incident_id=incident_id,
        event_id=event_id,
        audit_log_id=audit_log_id,
        event_type=request.event_type,
        source_type=request.source_type,
        payload_json=request.payload_json,
        actor_type="USER",
        actor_id=user.id,
    )
    return EventAppendResponse(
        event=EventRead.model_validate(appended.event),
        audit_log_id=appended.audit_log.id,
    )


@router.post(
    "/{incident_id}/human-decision",
    response_model=HumanDecisionCreateResponse,
    status_code=status.HTTP_201_CREATED,
)
def sign_human_decision(
    incident_id: str,
    request: HumanDecisionCreateRequest,
    user: User = Depends(resolve_demo_user),
    session: Session = Depends(get_db_session),
) -> HumanDecisionCreateResponse:
    """Append one human-signed decision and the audit row that records it.

    Demo identity is resolved from the `X-Demo-User-Email` header
    (ADR-005); missing / unknown / inactive users get 401. The
    service enforces RFC §6.4: REJECT and OVERRIDE require
    non-empty `rationale`, otherwise the request fails with 409
    via the `ConflictError` handler. Invalid `decision_type` /
    `selected_action_type` values fail at the schema layer with 422.
    Missing incident -> 404. Prior decisions on the same incident
    are immutable; a new sign appends a new row.
    """
    human_decision_id = request.id or ids.generate_human_decision_id()
    audit_log_id = ids.generate_audit_log_id()

    signed = human_decisions_service.sign_decision(
        session,
        incident_id=incident_id,
        user=user,
        decision_type=request.decision_type,
        selected_action_type=request.selected_action_type,
        rationale=request.rationale,
        human_decision_id=human_decision_id,
        audit_log_id=audit_log_id,
    )
    return HumanDecisionCreateResponse(
        human_decision=HumanDecisionRead.model_validate(signed.human_decision),
        audit_log_id=signed.audit_log.id,
    )


@router.post(
    "/{incident_id}/run-recommendation",
    response_model=RunRecommendationResponse,
    status_code=status.HTTP_201_CREATED,
)
def run_recommendation(
    incident_id: str,
    user: User = Depends(resolve_demo_user),
    session: Session = Depends(get_db_session),
) -> RunRecommendationResponse:
    """Run the M3 stockout recommendation pipeline for one incident.

    Composes the M3.4 stockout rules kernel and the M3.5 policy gate
    via `services.recommendations.run_stockout_recommendation`, then
    persists exactly one `recommendations` row, one `policy_decisions`
    row, and one `audit_logs` row (`event_name="recommendation.run"`)
    in the request transaction. The `RunRecommendationResponse`
    returns the run-pair plus the audit event name.

    Demo identity is resolved from the `X-Demo-User-Email` header
    (ADR-005); missing / unknown / inactive users get 401. The audit
    row records `actor_type="USER"` and `actor_id=user.id`. The
    underlying service accepts `actor_type="SYSTEM"` for non-HTTP
    callers (e.g. a future cron tick), but this operator-triggered
    route always passes `USER`.

    Errors:
    - Missing incident → 404 (`NotFoundError` handler).
    - Non-stockout incident, invalid severity, invalid actor → 409
      (`ConflictError` handler).
    - DB-level uniqueness collision (the
      `uq_policy_decisions_recommendation_id` constraint from M3.2)
      → 409 via local `IntegrityError` translation. Practically
      unreachable because each call generates fresh IDs, but the
      translation keeps the error contract honest if a future caller
      somehow reuses an id.
    """
    try:
        result = recommendations_service.run_stockout_recommendation(
            session,
            incident_id,
            actor_type="USER",
            actor_id=user.id,
        )
    except IntegrityError as exc:  # pragma: no cover - defensive
        raise ConflictError(
            "recommendation/policy run-pair could not be persisted "
            "because a uniqueness constraint was violated"
        ) from exc

    recommendation = RecommendationRead(
        id=result.recommendation.id,
        incident_id=result.recommendation.incident_id,
        governance_truth=GovernanceTruth.model_validate(
            result.recommendation.governance_truth_json
        ),
        operations_output_json=result.recommendation.operations_output_json,
        cost_output_json=result.recommendation.cost_output_json,
        retrieval_evidence_json=result.recommendation.retrieval_evidence_json,
        model_version=result.recommendation.model_version,
        policy_version=result.recommendation.policy_version,
        created_at=result.recommendation.created_at,
        prompt_version_id=result.recommendation.prompt_version_id,
    )
    policy_decision = PolicyDecisionRead.model_validate(result.policy_decision)
    return RunRecommendationResponse(
        recommendation=recommendation,
        policy_decision=policy_decision,
    )


@router.post(
    "/{incident_id}/execute-action",
    response_model=ExecuteActionResponse,
    status_code=status.HTTP_201_CREATED,
)
def execute_action(
    incident_id: str,
    user: User = Depends(resolve_demo_user),
    session: Session = Depends(get_db_session),
) -> ExecuteActionResponse:
    """Execute the selected stockout action attempt for one incident
    (M5.4.2).

    Wraps the M5.4.1 `execute_action_for_incident` service. On
    success the route persists exactly one `action_attempts` row
    plus one `audit_logs` row
    (`event_name="action.execution.attempted"`) in the request
    transaction. The route does NOT mutate `incident.status` and
    does NOT write any `observed_outcomes` row — outcome recording
    is M5.5's concern.

    Demo identity is resolved from the `X-Demo-User-Email` header
    (ADR-005); missing / unknown / inactive users get 401. The
    audit row records `actor_type="USER"` and `actor_id=user.id`
    (the underlying service also accepts `actor_type="SYSTEM"` for
    non-HTTP callers, but this operator-triggered route always
    passes `USER`).

    Errors:
    - Missing incident → 404 (`NotFoundError` handler).
    - Preconditions block (no policy decision, REJECT,
      REQUEST_MORE_INFO, missing human decision, missing action
      type) → 409 (`ConflictError` handler) carrying the closed
      reason code.
    - Invalid actor combinations → 409.
    - DB-level uniqueness collision on action attempt id →
      defensive 409 via local `IntegrityError` translation
      (practically unreachable: each call mints a fresh UUID).

    A simulator-side FAILED is **not** an HTTP error: the route
    returns 201 with `action_attempt.status="FAILED"` plus the
    matching audit row. Recording the failed attempt is the whole
    point of supervised execution — the operator and audit
    reviewer can see "we tried action X, it failed because Y"
    instead of losing the trail.
    """
    try:
        result = action_execution_service.execute_action_for_incident(
            session,
            incident_id,
            actor_type="USER",
            actor_id=user.id,
        )
    except IntegrityError as exc:  # pragma: no cover - defensive
        raise ConflictError(
            "action attempt could not be persisted because a "
            "uniqueness constraint was violated"
        ) from exc

    return ExecuteActionResponse(
        action_attempt=ActionAttemptRead.model_validate(
            result.action_attempt
        ),
        audit_event_name=ACTION_EXECUTION_ATTEMPTED_AUDIT_NAME,
        audit_log_id=result.audit_log.id,
        precondition=PreconditionRead.model_validate(
            result.precondition_result
        ),
        simulation=SimulationRead.model_validate(
            result.simulation_result
        ),
    )


@router.post(
    "/{incident_id}/record-outcome",
    response_model=RecordOutcomeResponse,
    status_code=status.HTTP_201_CREATED,
)
def record_outcome(
    incident_id: str,
    request: RecordOutcomeRequest,
    user: User = Depends(resolve_demo_user),
    session: Session = Depends(get_db_session),
) -> RecordOutcomeResponse:
    """Record one observed outcome for a terminal action attempt
    (M5.5.2).

    Wraps the M5.5.1 `record_observed_outcome_for_action_attempt`
    service. On success the route persists exactly one
    `observed_outcomes` row plus one `audit_logs` row
    (`event_name="outcome.observed.recorded"`) in the request
    transaction. The route does NOT mutate `incident.status`, does
    NOT mutate the referenced `action_attempts` row, and does NOT
    write any L1 research-core artifact. `ObservedOutcome` is
    operational evidence — it is **not** `OracleTruth`
    (`PRODUCTIZATION_BOUNDARY.md` §2.4, RFC §15.3 #3).

    Demo identity is resolved from the `X-Demo-User-Email` header
    (ADR-005); missing / unknown / inactive users get 401. The
    audit row records `actor_type="USER"` and `actor_id=user.id`
    (the underlying service also accepts `actor_type="SYSTEM"` for
    non-HTTP callers, but this operator-triggered route always
    passes `USER`).

    Errors:
    - Missing incident or action_attempt → 404 (`NotFoundError`
      handler).
    - action_attempt belongs to a different incident → 409 with
      `OUTCOME_INCIDENT_MISMATCH`.
    - action_attempt status not in `{EXECUTED, FAILED}` → 409
      with `OUTCOME_ATTEMPT_NOT_TERMINAL`.
    - Duplicate outcome for the same action_attempt_id → 409 with
      `OUTCOME_ALREADY_RECORDED` (per the M5.5.1 service-layer
      "one outcome per attempt" rule).
    - Invalid request shape (`cost_actual < 0`, `delay_hours < 0`,
      empty / whitespace `outcome_status`, stray fields, wrong
      types) → 422 from Pydantic before the request reaches the
      service.
    - Invalid actor combinations → 409.
    - DB-level uniqueness collision on observed outcome id →
      defensive 409 via local `IntegrityError` translation
      (practically unreachable: each call mints a fresh UUID).
    """
    try:
        result = (
            outcome_recording_service
            .record_observed_outcome_for_action_attempt(
                session,
                incident_id=incident_id,
                action_attempt_id=request.action_attempt_id,
                cost_actual=request.cost_actual,
                sla_preserved=request.sla_preserved,
                delay_hours=request.delay_hours,
                outcome_status=request.outcome_status,
                customer_impact=request.customer_impact,
                actor_type="USER",
                actor_id=user.id,
            )
        )
    except IntegrityError as exc:  # pragma: no cover - defensive
        raise ConflictError(
            "observed outcome could not be persisted because a "
            "uniqueness constraint was violated"
        ) from exc

    return RecordOutcomeResponse(
        observed_outcome=ObservedOutcomeRead.model_validate(
            result.observed_outcome
        ),
        audit_event_name=OUTCOME_OBSERVED_RECORDED_AUDIT_NAME,
        audit_log_id=result.audit_log.id,
    )


@router.post(
    "/{incident_id}/export-bundle",
    response_model=ExportBundleResponse,
    status_code=status.HTTP_201_CREATED,
)
def export_incident_bundle(
    incident_id: str,
    user: User = Depends(resolve_demo_user),
    session: Session = Depends(get_db_session),
    export_root: Path = Depends(get_evidence_export_root),
) -> ExportBundleResponse:
    """Export one completed incident as a product evidence bundle
    (M7.3b).

    Composes the M7.2a snapshot collector, the M7.2b route-free
    bundle writer, and the M7.3a `evidence_exports` persistence
    table. On success the route persists exactly one
    `evidence_exports` row (`export_status="SUCCEEDED"`), one
    `audit_logs` row (`event_name="evidence.exported"`), and a
    new bundle directory at `<export_root>/<bundle_id>/`. The
    audit row is appended *before* the second snapshot is
    re-collected, so the exported bundle's `audit_log.json`
    reflects the export event.

    Demo identity is resolved from the `X-Demo-User-Email`
    header (ADR-005); missing / unknown / inactive users get
    401. The audit row records `actor_type="USER"` and
    `actor_id=user.id`. Per the M7.3b contract this first
    endpoint slice writes only `SUCCEEDED` rows; failure paths
    propagate without writing a `FAILED` row.

    Errors:
    - Missing incident → 404 (`NotFoundError` handler).
    - Non-exportable status (`OPEN` / `WAITING_HUMAN` /
      `ACTION_SUBMITTED`) → 409 via the local
      `EvidenceSnapshotNotExportableError` translation.
    - Forbidden content in the snapshot (chain-of-thought,
      L1 reference, secret) → 409 via the local
      `EvidenceSnapshotForbiddenContentError` translation.
    - Bundle id collision on disk
      (`<export_root>/<bundle_id>/` already exists) → 409 via
      the local `EvidenceBundleAlreadyExistsError` translation.
    - Invalid bundle id from the deterministic helper → 409.
    - Naive / non-UTC `exported_at` → 409 (defensive — the
      route always passes a timezone-aware UTC datetime, but
      this fence catches any future regression).
    - DB-level uniqueness collision on
      `evidence_exports.bundle_id` → defensive 409 via local
      `IntegrityError` translation. Practically unreachable
      because the bundle id is deterministic and the
      no-overwrite check above runs first.

    Per `PRODUCTIZATION_BOUNDARY.md` §2.1 / §2.5 / §2.7 / §2.8:
    B5 stays GET-only (this route only writes through
    `backend_ops/`); Postgres ≠ bundle (the bundle is a
    derived evidence package, not a replacement); ObservedOutcome
    is not auto-promoted into OracleTruth; `audit_logs`
    remains append-only.
    """
    evidence_export_id = ids.generate_evidence_export_id()
    audit_log_id = ids.generate_audit_log_id()
    exported_at = datetime.now(timezone.utc)

    try:
        result = evidence_export_service.export_single_incident_bundle(
            session,
            incident_id=incident_id,
            actor_user_id=user.id,
            export_root=export_root,
            exported_at=exported_at,
            evidence_export_id=evidence_export_id,
            audit_log_id=audit_log_id,
        )
    except EvidenceSnapshotNotExportableError as exc:
        raise ConflictError(str(exc)) from exc
    except EvidenceSnapshotForbiddenContentError as exc:
        raise ConflictError(
            f"evidence export rejected: {exc}"
        ) from exc
    except EvidenceBundleAlreadyExistsError as exc:
        raise ConflictError(
            f"evidence export rejected: {exc}"
        ) from exc
    except EvidenceBundleInvalidIdError as exc:  # pragma: no cover
        raise ConflictError(
            f"evidence export rejected: {exc}"
        ) from exc
    except EvidenceBundleInvalidTimestampError as exc:  # pragma: no cover
        raise ConflictError(
            f"evidence export rejected: {exc}"
        ) from exc
    except IntegrityError as exc:  # pragma: no cover - defensive
        raise ConflictError(
            "evidence_exports row could not be persisted because a "
            "uniqueness constraint was violated"
        ) from exc

    return ExportBundleResponse(
        evidence_export=EvidenceExportRead.model_validate(
            result.evidence_export
        ),
        audit_event_name=EVIDENCE_EXPORTED_AUDIT_NAME,
        audit_log_id=result.audit_log_id,
    )


@router.post(
    "/{incident_id}/status-transition",
    response_model=IncidentStatusTransitionResponse,
)
def transition_incident_status(
    incident_id: str,
    request: IncidentStatusTransitionRequest,
    user: User = Depends(resolve_demo_user),
    session: Session = Depends(get_db_session),
) -> IncidentStatusTransitionResponse:
    """Transition an incident to a new status.

    Legal v0.1 transitions are defined in
    `services.incidents.ALLOWED_INCIDENT_TRANSITIONS`. Same-status
    or otherwise-illegal transitions raise `ConflictError`, which
    the app-level handler maps to 409. Missing incident raises
    `NotFoundError` -> 404. Invalid `target_status` values fail at
    the schema layer with 422.

    Per the M3 closeout audit risk M-1, this operator-triggered
    write requires demo identity (`X-Demo-User-Email`) and records
    `actor_type="USER"` / `actor_id=user.id` on the audit row.
    """
    audit_log_id = ids.generate_audit_log_id()
    transitioned = incidents_service.transition_incident_status(
        session,
        incident_id=incident_id,
        target_status=request.target_status,
        reason=request.reason,
        audit_log_id=audit_log_id,
        actor_type="USER",
        actor_id=user.id,
    )
    return IncidentStatusTransitionResponse(
        incident=IncidentRead.model_validate(transitioned.incident),
        audit_log_id=transitioned.audit_log.id,
    )


@router.get(
    "/{incident_id}/audit", response_model=AuditTimelineResponse
)
def get_audit_timeline(
    incident_id: str,
    session: Session = Depends(get_db_session),
) -> AuditTimelineResponse:
    """Return the append-only audit timeline for one incident.

    Rows are ordered `created_at ASC, id ASC` so the M4.x audit
    timeline view can render them as a forward-chronological
    sequence. Per `PRODUCTIZATION_BOUNDARY.md` §2.8 the audit log
    is append-only; there is no PUT/PATCH/DELETE counterpart and
    M2.10 will add a DB trigger that rejects mutations.

    Raises `NotFoundError` (mapped to 404 by the app-level handler)
    when the incident does not exist.
    """
    rows = incidents_service.get_audit_timeline(session, incident_id)
    items = [AuditLogRead.model_validate(row) for row in rows]
    return AuditTimelineResponse(items=items, count=len(items))


@router.get("/{incident_id}", response_model=IncidentDetailResponse)
def get_incident(
    incident_id: str,
    session: Session = Depends(get_db_session),
) -> IncidentDetailResponse:
    """Return one incident plus its event history.

    Events are ordered ascending by `received_at` (then `id` as
    tiebreaker) so the M4.x detail page renders them as a forward
    timeline. Audit logs / human decisions / recommendations are
    NOT included — each gets its own dedicated read endpoint
    (M2.7 / M2.8 / M3).

    Raises `NotFoundError` (mapped to 404 by the app-level handler)
    when no incident with the given id exists.
    """
    detail = incidents_service.get_incident_detail(session, incident_id)
    return IncidentDetailResponse(
        incident=IncidentRead.model_validate(detail.incident),
        events=[EventRead.model_validate(e) for e in detail.events],
    )
