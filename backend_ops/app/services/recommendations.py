"""Recommendation run service (M3.6a).

Composes the M3.4 stockout rules kernel and the M3.5 policy gate
into a single transactional write that produces:

- one `Recommendation` row,
- one `PolicyDecision` row (paired 1:1 via
  `uq_policy_decisions_recommendation_id` from M3.2),
- one `audit_logs` row with `event_name = "recommendation.run"`.

Per `PRODUCTIZATION_BOUNDARY.md` §2.8 every product write also
appends an audit row in the same transaction; the run service
honors that here.

This module deliberately does NOT:

- commit / rollback (the request-time DB dependency owns transaction
  boundaries; the future M3.6b route will be the caller);
- mutate `incident.status` (M2.6 lifecycle is unchanged by a kernel
  rerun);
- mutate prior recommendations' `governance_truth_json` (immutability
  per the M3.1a contract §4 row "GovernanceTruth");
- execute any action (M5);
- record an outcome (M5);
- call an LLM, read prompt files, or read the L1 research core;
- access wall-clock time, env vars, or the network — the kernels are
  pure and so is this composition.

The route (M3.6b) will resolve the demo user via the existing
`api/dependencies.resolve_demo_user` and pass `actor_type="USER"` /
`actor_id=user.id`. M3.6a accepts any of the audit-vocabulary actor
types (`SYSTEM` / `USER` / `CONNECTOR`) so the same service can be
used for system-triggered runs (e.g. cron tick) and operator-triggered
runs.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from sqlalchemy.orm import Session

from backend_ops.app.core.exceptions import ConflictError
from backend_ops.app.core.ids import (
    generate_audit_log_id,
    generate_policy_decision_id,
    generate_recommendation_id,
)
from backend_ops.app.core.prompt_version_constants import (
    STOCKOUT_RECOMMENDER_TARGET_AGENT,
)
from backend_ops.app.core.recommendation_constants import (
    RECOMMENDATION_RUN_AUDIT_EVENT_NAME,
)
from backend_ops.app.kernels.policy_gate import (
    build_stockout_policy_input_from_draft,
    route_stockout_policy,
)
from backend_ops.app.kernels.stockout_rules import recommend_for_stockout
from backend_ops.app.models.operations import AuditLog, Event, Incident
from backend_ops.app.models.recommendations import (
    PolicyDecision,
    Recommendation,
)
from backend_ops.app.repositories import events as events_repo
from backend_ops.app.repositories import (
    policy_decisions as policy_decisions_repo,
)
from backend_ops.app.repositories import (
    prompt_versions as prompt_versions_repo,
)
from backend_ops.app.repositories import recommendations as recommendations_repo
from backend_ops.app.schemas.recommendation_kernel import (
    StockoutRecommendationInput,
)
from backend_ops.app.services import audit as audit_service
from backend_ops.app.services import incidents as incidents_service

# Audit event name written by `run_stockout_recommendation`. Declared
# as a literal here (mirroring `STATUS_TRANSITIONED_AUDIT_NAME` in
# `services/incidents.py`) so the closed-vocabulary invariant in
# `test_product_invariants_m2.py::test_invariant_7_audit_event_vocabulary_is_closed`
# — which scans services/ for string literals — sees this name. The
# matching constant in `core/recommendation_constants.py`
# (`RECOMMENDATION_RUN_AUDIT_EVENT_NAME`) is the single source of
# truth shared with non-services code; the assert below catches any
# drift between the two declarations.
RECOMMENDATION_RUN_AUDIT_NAME = "recommendation.run"
assert RECOMMENDATION_RUN_AUDIT_NAME == RECOMMENDATION_RUN_AUDIT_EVENT_NAME

# Mirror the audit service's actor-type closed set. Kept here so the
# run service rejects bad actor types up-front (clearer error message)
# rather than waiting for the audit service's `ValueError`.
_ALLOWED_ACTOR_TYPES = ("SYSTEM", "USER", "CONNECTOR")
_VALID_INCIDENT_SEVERITIES = ("LOW", "MEDIUM", "HIGH")
_STOCKOUT_INCIDENT_TYPE = "stockout"


@dataclass(frozen=True)
class RunRecommendationResult:
    """Bundle returned by `run_stockout_recommendation`.

    Carries the three ORM rows the call wrote, in insert order. The
    future M3.6b route will translate this into a
    `RunRecommendationResponse` (M3.1b) using the matching M3.1b read
    schemas.
    """

    recommendation: Recommendation
    policy_decision: PolicyDecision
    audit_log: AuditLog


def _validate_actor(actor_type: str, actor_id: str | None) -> None:
    if actor_type not in _ALLOWED_ACTOR_TYPES:
        raise ConflictError(
            f"actor_type must be one of {_ALLOWED_ACTOR_TYPES!r}; "
            f"got {actor_type!r}"
        )
    if actor_type == "USER" and not actor_id:
        raise ConflictError(
            "actor_type='USER' requires a non-empty actor_id"
        )


def _validate_incident_for_stockout_run(incident: Incident) -> None:
    if incident.incident_type != _STOCKOUT_INCIDENT_TYPE:
        raise ConflictError(
            f"incident {incident.id!r} has incident_type "
            f"{incident.incident_type!r}; only "
            f"{_STOCKOUT_INCIDENT_TYPE!r} incidents are supported by "
            "the M3 stockout recommendation kernel"
        )
    if incident.severity not in _VALID_INCIDENT_SEVERITIES:
        raise ConflictError(
            f"incident {incident.id!r} has severity "
            f"{incident.severity!r}; the stockout kernel requires one "
            f"of {_VALID_INCIDENT_SEVERITIES!r}"
        )


def _latest_event(events: Sequence[Event]) -> Event | None:
    """Pick the latest event by `received_at ASC, id ASC`.

    The events repository (`events_repo.list_for_incident`) already
    returns rows in `received_at ASC, id ASC` order, but we re-sort
    defensively so callers passing a different sequence still get a
    deterministic latest-event pick.
    """

    if not events:
        return None
    sortable = [e for e in events if e.received_at is not None]
    unsorted = [e for e in events if e.received_at is None]
    sortable.sort(key=lambda e: (e.received_at, e.id))
    if sortable:
        return sortable[-1]
    # Fall back to id-only ordering for events whose received_at has
    # not been set yet (test fixtures, mostly).
    if unsorted:
        unsorted.sort(key=lambda e: e.id)
        return unsorted[-1]
    return None


_PAYLOAD_KEYS_INT = ("stockout_units", "affected_order_count")
_PAYLOAD_KEYS_FLOAT = (
    "sla_hours_remaining",
    "transfer_eta_hours",
    "expedite_eta_hours",
    "estimated_transfer_cost",
    "estimated_expedite_cost",
    "estimated_compensation_cost",
    "revenue_at_risk",
)
_PAYLOAD_KEYS_BOOL = ("has_alternate_warehouse", "expedite_available")


def _read_int(payload: dict[str, Any], key: str) -> int | None:
    value = payload.get(key)
    if value is None:
        return None
    return int(value)


def _read_float(payload: dict[str, Any], key: str) -> float | None:
    value = payload.get(key)
    if value is None:
        return None
    return float(value)


def _read_bool(
    payload: dict[str, Any], key: str, default: bool
) -> bool:
    value = payload.get(key, default)
    return bool(value)


def build_stockout_input_from_incident_and_events(
    incident: Incident,
    events: Sequence[Event],
) -> StockoutRecommendationInput:
    """Assemble a `StockoutRecommendationInput` from incident + events.

    Pure: no DB IO, no clock, no random. Reads only the latest event's
    `payload_json` (deterministic order — see `_latest_event`).
    Missing payload fields fall through to the M3.4 schema defaults
    (`affected_order_count=0`, `has_alternate_warehouse=False`,
    `expedite_available=True`, etc.). SLA hours remaining is **never**
    computed from wall-clock time here; it must come from the payload
    or stay `None`.
    """

    latest = _latest_event(events)
    payload: dict[str, Any] = {}
    if latest is not None and isinstance(latest.payload_json, dict):
        payload = latest.payload_json

    evidence_refs: list[str] = [f"incident:{incident.id}"]
    if latest is not None:
        evidence_refs.append(f"event:{latest.id}")

    fields: dict[str, Any] = {
        "incident_id": incident.id,
        "severity": incident.severity,
        "stockout_units": _read_int(payload, "stockout_units") or 0,
        "evidence_refs": evidence_refs,
    }

    affected = _read_int(payload, "affected_order_count")
    if affected is not None:
        fields["affected_order_count"] = affected

    for key in _PAYLOAD_KEYS_FLOAT:
        value = _read_float(payload, key)
        if value is not None:
            fields[key] = value

    for key in _PAYLOAD_KEYS_BOOL:
        if key in payload:
            fields[key] = _read_bool(payload, key, default=False)

    return StockoutRecommendationInput(**fields)


def run_stockout_recommendation(
    session: Session,
    incident_id: str,
    *,
    actor_type: str = "SYSTEM",
    actor_id: str | None = None,
    recommendation_id: str | None = None,
    policy_decision_id: str | None = None,
    audit_log_id: str | None = None,
) -> RunRecommendationResult:
    """Run the M3 stockout recommendation pipeline for one incident.

    Writes one `Recommendation`, one `PolicyDecision`, and one
    `audit_logs` row (`event_name = "recommendation.run"`) in the
    current session. Does NOT commit or roll back — the FastAPI
    dependency (or the test fixture) owns transaction boundaries.

    Raises:
    - `NotFoundError` if the incident does not exist (-> 404 via the
      existing M2.4 handler).
    - `ConflictError` for unsupported incident types, invalid
      severities, or invalid actor combinations (-> 409).
    """

    _validate_actor(actor_type, actor_id)

    incident = incidents_service.get_incident_or_raise(session, incident_id)
    _validate_incident_for_stockout_run(incident)

    prompt_version = prompt_versions_repo.get_latest_passing_for_target_agent(
        session, STOCKOUT_RECOMMENDER_TARGET_AGENT
    )
    if prompt_version is None:
        raise ConflictError(
            "no PASSING prompt version is registered for target agent "
            f"{STOCKOUT_RECOMMENDER_TARGET_AGENT!r}; seed the prompt "
            "version registry before running a recommendation."
        )

    events = list(events_repo.list_for_incident(session, incident_id))

    kernel_input = build_stockout_input_from_incident_and_events(
        incident, events
    )
    draft = recommend_for_stockout(kernel_input)

    policy_input = build_stockout_policy_input_from_draft(
        draft,
        incident_id=incident_id,
        sla_hours_remaining=kernel_input.sla_hours_remaining,
    )
    decision = route_stockout_policy(policy_input)

    new_recommendation_id = recommendation_id or generate_recommendation_id()
    new_policy_decision_id = policy_decision_id or generate_policy_decision_id()
    new_audit_log_id = audit_log_id or generate_audit_log_id()

    recommendation = Recommendation(
        id=new_recommendation_id,
        incident_id=incident_id,
        governance_truth_json=draft.governance_truth.model_dump(),
        operations_output_json=dict(draft.operations_output_json),
        cost_output_json=dict(draft.cost_output_json),
        retrieval_evidence_json=dict(draft.retrieval_evidence_json),
        model_version=draft.model_version,
        policy_version=decision.policy_version,
        prompt_version_id=prompt_version.id,
    )
    recommendations_repo.add(session, recommendation)

    policy_decision = PolicyDecision(
        id=new_policy_decision_id,
        incident_id=incident_id,
        recommendation_id=new_recommendation_id,
        route=decision.route,
        risk_level=decision.risk_level,
        reason_code=decision.reason_code,
        policy_version=decision.policy_version,
    )
    policy_decisions_repo.add(session, policy_decision)

    audit_log = audit_service.append_audit_log(
        session,
        audit_log_id=new_audit_log_id,
        incident_id=incident_id,
        actor_type=actor_type,
        actor_id=actor_id,
        event_name=RECOMMENDATION_RUN_AUDIT_NAME,
        before_json=None,
        after_json={
            "incident_id": incident_id,
            "recommendation_id": new_recommendation_id,
            "policy_decision_id": new_policy_decision_id,
            "policy_route": decision.route,
            "risk_level": decision.risk_level,
            "reason_code": decision.reason_code,
            "policy_version": decision.policy_version,
            "model_version": draft.model_version,
        },
    )

    session.flush()
    return RunRecommendationResult(
        recommendation=recommendation,
        policy_decision=policy_decision,
        audit_log=audit_log,
    )
