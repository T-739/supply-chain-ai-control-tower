"""M6.6 route-free stockout-incident generation service.

Turns one M6.5 stockout candidate into one new operational
incident plus its initial event and incident-scoped audit row.
Exactly one row per table, in one transaction, no commits, no
rollbacks — the FastAPI request-time DB dependency (or a script
caller's `session_scope`) owns transaction boundaries.

This slice is **route-free**. A future slice may wrap this
service in an HTTP route; the M6.6 contract pins the result
shape today so that wrapper is a small change.

Behaviour summary (full contract:
`docs/product/M6_6_STOCKOUT_INCIDENT_GENERATION_SERVICE_CONTRACT.md`):

1. Verify the parent `supply_networks` row exists. Unknown
   network → `NotFoundError` → 404 if a future route ever
   exposes this.
2. Run the existing M6.5 detector and find the candidate whose
   `candidate_id` matches the requested one. Unknown candidate
   id raises `ConflictError("STOCKOUT_CANDIDATE_NOT_FOUND")`.
3. Refuse to generate if the same `(network_id, candidate_id)`
   already has an *active* incident
   (`OPEN | WAITING_HUMAN | ACTION_SUBMITTED`); raise
   `ConflictError("STOCKOUT_CANDIDATE_ALREADY_HAS_ACTIVE_INCIDENT")`.
   `RESOLVED` and `CLOSED` incidents do not block; an operator
   can re-generate after the previous incident has been resolved.
4. Insert exactly one `incidents` row with:
     - `incident_type = "stockout"`
     - `status       = "OPEN"`
     - `severity     = candidate.severity_hint`
     - `organization_id = actor_user.organization_id`
     - `network_id   = candidate.network_id`
     - deterministic title `"Stockout risk for {sku} at {warehouse_id}"`.
5. Insert exactly one `events` row scoped to the new incident:
     - `event_type   = "stockout_candidate.detected"`
     - `source_type  = "MOCK_CONNECTOR"`
     - `payload_json` carries the closed candidate fields plus
       `detector_version="m6.5"`. No oracle / case / evaluation
       / LLM / prompt / chain-of-thought keys.
6. Insert exactly one incident-scoped `audit_logs` row:
     - `event_name   = "incident.generated_from_stockout_candidate"`
     - `actor_type   = "USER"`, `actor_id = actor_user.id`
     - `after_json` carries `{incident_id, network_id,
       candidate_id, event_id, incident_type, status, severity}`.

The service writes nothing else — no `action_attempts`, no
`observed_outcomes`, no `recommendations`, no `policy_decisions`,
no network child rows, no second audit row.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Final

from sqlalchemy.orm import Session

from backend_ops.app.core import ids
from backend_ops.app.core.exceptions import ConflictError
from backend_ops.app.models.identity import User
from backend_ops.app.models.operations import AuditLog, Event, Incident
from backend_ops.app.repositories import events as events_repo
from backend_ops.app.repositories import incidents as incidents_repo
from backend_ops.app.services import audit as audit_service
from backend_ops.app.services.networks import get_supply_network_or_raise
from backend_ops.app.services.stockout_candidates import (
    StockoutCandidate,
    detect_stockout_candidates,
)


# --- Closed vocabulary ----------------------------------------------------

#: Audit event name for the M6.6 generation write.
GENERATED_FROM_STOCKOUT_CANDIDATE_AUDIT_NAME: Final = (
    "incident.generated_from_stockout_candidate"
)

#: Event type stamped on the initial event of a generated incident.
STOCKOUT_CANDIDATE_DETECTED_EVENT_TYPE: Final = (
    "stockout_candidate.detected"
)

#: ADR-004 source type for synthetic / generator-driven events.
GENERATED_EVENT_SOURCE_TYPE: Final = "MOCK_CONNECTOR"

#: Detector version stamped onto the generated event payload so a
#: future audit reader can tell which detector produced the row.
GENERATION_DETECTOR_VERSION: Final = "m6.5"

#: Active incident statuses that block a duplicate generation.
ACTIVE_INCIDENT_STATUSES: Final[tuple[str, ...]] = (
    "OPEN",
    "WAITING_HUMAN",
    "ACTION_SUBMITTED",
)

#: Closed reason codes.
REASON_STOCKOUT_CANDIDATE_NOT_FOUND: Final = (
    "STOCKOUT_CANDIDATE_NOT_FOUND"
)
REASON_STOCKOUT_CANDIDATE_ALREADY_HAS_ACTIVE_INCIDENT: Final = (
    "STOCKOUT_CANDIDATE_ALREADY_HAS_ACTIVE_INCIDENT"
)


# --- Result dataclass -----------------------------------------------------


@dataclass(frozen=True)
class GenerateStockoutIncidentResult:
    """Bundle returned by `generate_stockout_incident_from_candidate`.

    Carries the persisted ORM rows post-flush so callers can
    serialise via `GeneratedStockoutIncidentRead.model_validate(...)`
    or read deterministic ids directly.
    """

    incident: Incident
    event: Event
    audit_log: AuditLog
    candidate: StockoutCandidate


# --- Internal helpers -----------------------------------------------------


def _build_incident_title(*, sku: str, warehouse_id: str) -> str:
    """Operator-readable, deterministic incident title."""
    return f"Stockout risk for {sku} at {warehouse_id}"


def _build_event_payload(candidate: StockoutCandidate) -> dict[str, Any]:
    """Payload for the `stockout_candidate.detected` initial event.

    Mirrors the M6.5 candidate fields plus a `detector_version`
    stamp. No L1 / LLM keys may appear here; the M6.6 contract
    forbids `oracle_truth_id`, `case_id`, `evaluation_id`,
    `llm_response`, `chain_of_thought`, and `prompt`.
    """
    return {
        "candidate_id": candidate.candidate_id,
        "network_id": candidate.network_id,
        "warehouse_id": candidate.warehouse_id,
        "sku": candidate.sku,
        "quantity_on_hand": candidate.quantity_on_hand,
        "reorder_point": candidate.reorder_point,
        "safety_stock": candidate.safety_stock,
        "shortage_units": candidate.shortage_units,
        "severity_hint": candidate.severity_hint,
        "reason_code": candidate.reason_code,
        "detector_version": GENERATION_DETECTOR_VERSION,
    }


def _select_candidate(
    candidates: list[StockoutCandidate], candidate_id: str
) -> StockoutCandidate:
    for candidate in candidates:
        if candidate.candidate_id == candidate_id:
            return candidate
    raise ConflictError(REASON_STOCKOUT_CANDIDATE_NOT_FOUND)


def _existing_active_incident_for_candidate(
    session: Session, *, network_id: str, candidate_id: str
) -> Incident | None:
    """Scan active incidents on the network for one whose initial
    event payload references `candidate_id`.

    Active = `OPEN | WAITING_HUMAN | ACTION_SUBMITTED`. `RESOLVED`
    and `CLOSED` incidents do not block — an operator can
    re-generate from the same candidate after a prior incident has
    been resolved.

    Implementation: list active incidents on the network, then
    iterate their events and check `payload_json["candidate_id"]`.
    The seeded M1-M5 incidents all carry `network_id IS NULL`, so
    the network filter naturally restricts the scan to
    M6.6-generated incidents only.
    """
    active = incidents_repo.list_for_network_and_statuses(
        session,
        network_id=network_id,
        statuses=ACTIVE_INCIDENT_STATUSES,
    )
    for incident in active:
        for event in events_repo.list_for_incident(session, incident.id):
            payload = event.payload_json
            if isinstance(payload, dict) and (
                payload.get("candidate_id") == candidate_id
            ):
                return incident
    return None


# --- Public service -------------------------------------------------------


def generate_stockout_incident_from_candidate(
    session: Session,
    *,
    network_id: str,
    candidate_id: str,
    actor_user: User,
    incident_id: str | None = None,
    event_id: str | None = None,
    audit_log_id: str | None = None,
) -> GenerateStockoutIncidentResult:
    """Generate one stockout incident from one M6.5 candidate.

    Parameters
    ----------
    session
        Open SQLAlchemy session. The service does not commit /
        rollback / close it; that is the caller's job (the FastAPI
        DB dependency for a route, or the operator's
        `session_scope` for a script).
    network_id
        Parent supply network id. Unknown network → `NotFoundError`.
    candidate_id
        M6.5 candidate id (`stockout_candidate_<network>_<wh>_<sku>`)
        produced by `detect_stockout_candidates`. Unknown candidate
        → `ConflictError("STOCKOUT_CANDIDATE_NOT_FOUND")`.
    actor_user
        Resolved demo user (ADR-005). Drives `organization_id` on
        the new incident and `actor_id` on the audit row.
    incident_id, event_id, audit_log_id
        Optional explicit ids — useful for deterministic tests.
        Default to fresh UUIDs via the project id helpers.

    Returns
    -------
    GenerateStockoutIncidentResult
        Bundle of the persisted ORM rows (post-flush) plus the
        candidate that produced them.

    Raises
    ------
    NotFoundError
        Parent supply network does not exist.
    ConflictError
        - `STOCKOUT_CANDIDATE_NOT_FOUND` — no detector candidate
          matches `candidate_id`.
        - `STOCKOUT_CANDIDATE_ALREADY_HAS_ACTIVE_INCIDENT` — an
          incident in `OPEN | WAITING_HUMAN | ACTION_SUBMITTED`
          already references this candidate.
    """
    # 1. Parent existence (raises NotFoundError on miss).
    get_supply_network_or_raise(session, network_id)

    # 2. Resolve candidate (raises ConflictError on miss).
    candidates = detect_stockout_candidates(session, network_id)
    candidate = _select_candidate(candidates, candidate_id)

    # 3. Duplicate guard.
    existing = _existing_active_incident_for_candidate(
        session,
        network_id=network_id,
        candidate_id=candidate_id,
    )
    if existing is not None:
        raise ConflictError(
            REASON_STOCKOUT_CANDIDATE_ALREADY_HAS_ACTIVE_INCIDENT
        )

    # 4. Mint deterministic ids if the caller did not supply any.
    new_incident_id = incident_id or ids.generate_incident_id()
    new_event_id = event_id or ids.generate_event_id()
    new_audit_log_id = audit_log_id or ids.generate_audit_log_id()

    # 5. Insert incident.
    incident = Incident(
        id=new_incident_id,
        organization_id=actor_user.organization_id,
        network_id=candidate.network_id,
        title=_build_incident_title(
            sku=candidate.sku, warehouse_id=candidate.warehouse_id
        ),
        incident_type="stockout",
        severity=candidate.severity_hint,
        status="OPEN",
    )
    incidents_repo.add(session, incident)

    # 6. Insert initial event.
    event_payload = _build_event_payload(candidate)
    event = Event(
        id=new_event_id,
        incident_id=new_incident_id,
        event_type=STOCKOUT_CANDIDATE_DETECTED_EVENT_TYPE,
        source_type=GENERATED_EVENT_SOURCE_TYPE,
        payload_json=event_payload,
    )
    events_repo.add(session, event)

    # 7. Insert one incident-scoped audit row. We deliberately use
    # the existing incident-scope path (entity_type='INCIDENT')
    # rather than the M6.2.0 SUPPLY_NETWORK scope — the audit row
    # belongs to the new incident's timeline so it joins
    # `GET /ops/incidents/{id}/audit` cleanly.
    audit_log = audit_service.append_audit_log(
        session,
        audit_log_id=new_audit_log_id,
        incident_id=new_incident_id,
        actor_type="USER",
        actor_id=actor_user.id,
        event_name=GENERATED_FROM_STOCKOUT_CANDIDATE_AUDIT_NAME,
        before_json=None,
        after_json={
            "incident_id": new_incident_id,
            "network_id": candidate.network_id,
            "candidate_id": candidate.candidate_id,
            "event_id": new_event_id,
            "incident_type": "stockout",
            "status": "OPEN",
            "severity": candidate.severity_hint,
        },
    )

    # Flush so server-default timestamps populate on the ORM rows
    # before the caller serialises them. Flush is not commit; the
    # FastAPI dependency still owns transaction boundaries.
    session.flush()

    return GenerateStockoutIncidentResult(
        incident=incident,
        event=event,
        audit_log=audit_log,
        candidate=candidate,
    )
