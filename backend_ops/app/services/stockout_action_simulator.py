"""M5.3 stockout action simulator — pure deterministic.

Simulates what *would* happen if a selected stockout action were
executed, given a single event payload. The result is a candidate
shape that a later M5 endpoint slice (M5.4 execute-action) can lift
into an `action_attempts` row, plus an optional `outcome_candidate_json`
that an even later M5.5 record-outcome slice can lift into an
`observed_outcomes` row.

This module is **pure**:

- no DB session, no DB read, no DB write;
- no commit / rollback, no audit append;
- no `action_attempts` insert, no `observed_outcomes` insert;
- no incident-status mutation;
- no HTTP route;
- no LLM provider, no API key, no model call;
- no `random`, no `uuid.uuid4`, no `datetime.now` / `utcnow`,
  no `time.time`, no other wall-clock or RNG source.

The simulator's output is **not** an operational truth. It is a
candidate. Per `M5_1_ACTION_OUTCOME_FIELD_MAPPING.md` and
`PRODUCTIZATION_BOUNDARY.md` §2.7, an operational record only
exists once the M5.4 endpoint persists `action_attempts` and the
M5.5 endpoint persists `observed_outcomes`. `ObservedOutcome` is
**never** an `OracleTruth`.

Supported incident type: `stockout` only. Carrier-delay / other
incident types fall through to a deterministic FAILED result with
`UNSUPPORTED_INCIDENT_TYPE` — adding them is a separate later slice.

Action vocabulary mirrors the M3.4 closed set
(`EXPEDITE | TRANSFER | COMPENSATE | NO_ACTION`) so a recommended
→ human-approved → simulated action chain stays type-stable
end-to-end.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Final

# --- Simulator metadata ----------------------------------------------------

SIMULATOR_VERSION: Final = "stockout-simulator-v1"

INCIDENT_TYPE_STOCKOUT: Final = "stockout"

# --- Action vocabulary (closed) -------------------------------------------
#
# Re-declared locally (rather than imported from
# `recommendation_constants`) to keep this simulator dependency-light
# and to make drift detectable: a test in
# `test_stockout_action_simulator_m5.py` asserts equality with the
# canonical recommendation-constants tuple.

ACTION_TYPE_EXPEDITE: Final = "EXPEDITE"
ACTION_TYPE_TRANSFER: Final = "TRANSFER"
ACTION_TYPE_COMPENSATE: Final = "COMPENSATE"
ACTION_TYPE_NO_ACTION: Final = "NO_ACTION"

STOCKOUT_SIMULATOR_ACTIONS: Final[tuple[str, ...]] = (
    ACTION_TYPE_EXPEDITE,
    ACTION_TYPE_TRANSFER,
    ACTION_TYPE_COMPENSATE,
    ACTION_TYPE_NO_ACTION,
)

# --- Status vocabulary (closed) -------------------------------------------
#
# Subset of the M5.1a `action_attempts.status` vocabulary. The
# simulator only ever emits EXECUTED or FAILED. PENDING / CANCELLED
# describe lifecycle states owned by the M5.4 endpoint, not by the
# pure simulator.

STATUS_EXECUTED: Final = "EXECUTED"
STATUS_FAILED: Final = "FAILED"

STOCKOUT_SIMULATOR_STATUSES: Final[tuple[str, ...]] = (
    STATUS_EXECUTED,
    STATUS_FAILED,
)

# --- Reason-code vocabulary (closed) --------------------------------------

REASON_STOCKOUT_SIMULATION_EXECUTED: Final = "STOCKOUT_SIMULATION_EXECUTED"
REASON_EXPEDITE_UNAVAILABLE: Final = "EXPEDITE_UNAVAILABLE"
REASON_TRANSFER_UNAVAILABLE: Final = "TRANSFER_UNAVAILABLE"
REASON_UNSUPPORTED_INCIDENT_TYPE: Final = "UNSUPPORTED_INCIDENT_TYPE"
REASON_UNSUPPORTED_ACTION_TYPE: Final = "UNSUPPORTED_ACTION_TYPE"
REASON_INVALID_STOCKOUT_PAYLOAD: Final = "INVALID_STOCKOUT_PAYLOAD"

STOCKOUT_SIMULATOR_REASON_CODES: Final[tuple[str, ...]] = (
    REASON_STOCKOUT_SIMULATION_EXECUTED,
    REASON_EXPEDITE_UNAVAILABLE,
    REASON_TRANSFER_UNAVAILABLE,
    REASON_UNSUPPORTED_INCIDENT_TYPE,
    REASON_UNSUPPORTED_ACTION_TYPE,
    REASON_INVALID_STOCKOUT_PAYLOAD,
)

# --- Outcome-candidate strings --------------------------------------------
#
# Free-form short strings — the closed `outcome_status` vocabulary is
# deferred to M5.5 endpoint validation per
# `M5_1_ACTION_OUTCOME_FIELD_MAPPING.md` §2 / §6. The simulator picks
# from this small fixed set so the candidate is deterministic, but
# does not lock the DB layer.

OUTCOME_CANDIDATE_RESOLVED: Final = "RESOLVED"
OUTCOME_CANDIDATE_MITIGATED: Final = "MITIGATED"
OUTCOME_CANDIDATE_DEGRADED: Final = "DEGRADED"
OUTCOME_CANDIDATE_NOT_EXECUTED: Final = "NOT_EXECUTED"

# Customer-impact short strings (also free-form; M5.5 may close the
# vocabulary later).

CUSTOMER_IMPACT_NONE: Final = "no_impact"
CUSTOMER_IMPACT_EXPEDITED_DELIVERY: Final = "expedited_delivery"
CUSTOMER_IMPACT_TRANSFERRED_FULFILMENT: Final = "transferred_fulfilment"
CUSTOMER_IMPACT_COMPENSATION_OFFERED: Final = "compensation_offered"
CUSTOMER_IMPACT_STOCKOUT_PERSISTS: Final = "stockout_persists"

# --- Default deterministic numbers ----------------------------------------
#
# Local copies of the M3.4 cost defaults. Kept here so the simulator
# is self-contained; drift against
# `backend_ops.app.core.recommendation_constants` is locked by a test.

_DEFAULT_TRANSFER_COST: Final = 100.0
_DEFAULT_EXPEDITE_COST: Final = 250.0
_DEFAULT_COMPENSATE_COST: Final = 75.0
_DEFAULT_NO_ACTION_COST: Final = 0.0

# Default ETAs picked so EXPEDITE < TRANSFER < (no_action delay)
# without consulting the wall clock. Used only when the payload does
# not provide an explicit `*_eta_hours` field.

_DEFAULT_EXPEDITE_ETA_HOURS: Final = 4.0
_DEFAULT_TRANSFER_ETA_HOURS: Final = 8.0
# When SLA hours are unknown, NO_ACTION is conservatively treated as
# a long-tail delay; M5.5 may refine.
_DEFAULT_NO_ACTION_DELAY_HOURS: Final = 48.0
# COMPENSATE does not move stock, so the "delay" is the SLA-overrun;
# when SLA is unknown the simulator picks a deterministic baseline.
_DEFAULT_COMPENSATE_DELAY_HOURS: Final = 24.0

# Compensation-cost rule: 75 baseline + 10 per affected order +
# 2 per stockout unit. Picked so compensation grows with
# customer impact while staying bounded. Used only when the payload
# does not provide `estimated_compensation_cost`.

_COMPENSATE_COST_PER_AFFECTED_ORDER: Final = 10.0
_COMPENSATE_COST_PER_STOCKOUT_UNIT: Final = 2.0


@dataclass(frozen=True)
class StockoutSimulationResult:
    """Frozen result of `simulate_stockout_action`.

    The four-shape contract:

    - `request_payload_json`: what the simulator was asked to do —
      shape compatible with `action_attempts.request_payload_json`.
    - `response_payload_json`: what the simulator says happened —
      shape compatible with `action_attempts.response_payload_json`.
    - `outcome_candidate_json`: a candidate row for
      `observed_outcomes` (cost / SLA / delay / impact /
      outcome_status). `None` when the simulation FAILED, since a
      failed attempt has no outcome to record yet.
    - `reason_code`: closed vocabulary, see
      `STOCKOUT_SIMULATOR_REASON_CODES`.

    Deliberately omits any `chain_of_thought`, `reasoning`,
    `thought_process`, `prompt`, or `llm_response` field. The
    simulator is a deterministic rule, not a generative model.
    """

    incident_id: str
    incident_type: str
    action_type: str
    status: str
    request_payload_json: dict[str, Any]
    response_payload_json: dict[str, Any]
    outcome_candidate_json: dict[str, Any] | None
    reason_code: str
    simulator_version: str


# --- Payload helpers (pure) -----------------------------------------------


def _read_int(payload: Mapping[str, Any], key: str) -> int | None:
    value = payload.get(key)
    if value is None:
        return None
    if isinstance(value, bool):
        # Avoid silently coercing booleans into ints; the M3 service
        # uses the same posture.
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _read_float(payload: Mapping[str, Any], key: str) -> float | None:
    value = payload.get(key)
    if value is None:
        return None
    if isinstance(value, bool):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _read_bool(
    payload: Mapping[str, Any], key: str, default: bool
) -> bool:
    value = payload.get(key, default)
    return bool(value)


def _build_request_payload(
    *,
    action_type: str,
    payload: Mapping[str, Any],
    stockout_units: int,
    affected_order_count: int,
    sla_hours_remaining: float | None,
    has_alternate_warehouse: bool,
    expedite_available: bool,
    revenue_at_risk: float | None,
) -> dict[str, Any]:
    """Snapshot the inputs that drove this simulation.

    Mirrors the M3.6 evidence pattern: the request payload records
    the closed set of normalised fields the simulator inspected, not
    the entire raw event payload. This keeps the future
    `action_attempts.request_payload_json` shape predictable for
    downstream readers (M4 / M5 UI, audit reviewers).
    """
    return {
        "action_type": action_type,
        "incident_type": INCIDENT_TYPE_STOCKOUT,
        "simulator_version": SIMULATOR_VERSION,
        "inputs": {
            "stockout_units": stockout_units,
            "affected_order_count": affected_order_count,
            "sla_hours_remaining": sla_hours_remaining,
            "has_alternate_warehouse": has_alternate_warehouse,
            "expedite_available": expedite_available,
            "revenue_at_risk": revenue_at_risk,
        },
    }


# --- Validation ------------------------------------------------------------


def _validate_stockout_payload(
    payload: Mapping[str, Any],
) -> str | None:
    """Return a reason-code string if the payload is invalid; else None.

    Closed checks: numeric fields the simulator reads must be
    non-negative when present. The kernel-side schema already
    enforces this for the M3 path (`Field(ge=0)`); the simulator
    re-checks defensively because callers may build a
    `latest_event_payload` dict by hand.
    """
    for key in (
        "stockout_units",
        "affected_order_count",
    ):
        value = _read_int(payload, key)
        if value is not None and value < 0:
            return REASON_INVALID_STOCKOUT_PAYLOAD
    for key in (
        "sla_hours_remaining",
        "transfer_eta_hours",
        "expedite_eta_hours",
        "estimated_transfer_cost",
        "estimated_expedite_cost",
        "estimated_compensation_cost",
        "revenue_at_risk",
    ):
        value = _read_float(payload, key)
        if value is not None and value < 0:
            return REASON_INVALID_STOCKOUT_PAYLOAD
    return None


# --- Per-action handlers (pure) -------------------------------------------


def _simulate_expedite(
    *,
    payload: Mapping[str, Any],
    sla_hours_remaining: float | None,
    expedite_available: bool,
    request_payload: dict[str, Any],
) -> tuple[str, dict[str, Any], dict[str, Any] | None, str]:
    if not expedite_available:
        response = {
            "action_type": ACTION_TYPE_EXPEDITE,
            "executed": False,
            "reason_code": REASON_EXPEDITE_UNAVAILABLE,
        }
        return STATUS_FAILED, response, None, REASON_EXPEDITE_UNAVAILABLE

    eta_hours = _read_float(payload, "expedite_eta_hours")
    if eta_hours is None:
        eta_hours = _DEFAULT_EXPEDITE_ETA_HOURS

    cost = _read_float(payload, "estimated_expedite_cost")
    if cost is None:
        cost = _DEFAULT_EXPEDITE_COST

    sla_preserved = (
        sla_hours_remaining is None or eta_hours <= sla_hours_remaining
    )

    response = {
        "action_type": ACTION_TYPE_EXPEDITE,
        "executed": True,
        "expedite_eta_hours": eta_hours,
        "estimated_expedite_cost": cost,
    }
    outcome = {
        "cost_actual": cost,
        "sla_preserved": sla_preserved,
        "delay_hours": eta_hours,
        "customer_impact": CUSTOMER_IMPACT_EXPEDITED_DELIVERY,
        "outcome_status": OUTCOME_CANDIDATE_RESOLVED,
    }
    return (
        STATUS_EXECUTED,
        response,
        outcome,
        REASON_STOCKOUT_SIMULATION_EXECUTED,
    )


def _simulate_transfer(
    *,
    payload: Mapping[str, Any],
    sla_hours_remaining: float | None,
    has_alternate_warehouse: bool,
    request_payload: dict[str, Any],
) -> tuple[str, dict[str, Any], dict[str, Any] | None, str]:
    if not has_alternate_warehouse:
        response = {
            "action_type": ACTION_TYPE_TRANSFER,
            "executed": False,
            "reason_code": REASON_TRANSFER_UNAVAILABLE,
        }
        return STATUS_FAILED, response, None, REASON_TRANSFER_UNAVAILABLE

    eta_hours = _read_float(payload, "transfer_eta_hours")
    if eta_hours is None:
        eta_hours = _DEFAULT_TRANSFER_ETA_HOURS

    cost = _read_float(payload, "estimated_transfer_cost")
    if cost is None:
        cost = _DEFAULT_TRANSFER_COST

    sla_preserved = (
        sla_hours_remaining is None or eta_hours <= sla_hours_remaining
    )

    response = {
        "action_type": ACTION_TYPE_TRANSFER,
        "executed": True,
        "transfer_eta_hours": eta_hours,
        "estimated_transfer_cost": cost,
    }
    outcome = {
        "cost_actual": cost,
        "sla_preserved": sla_preserved,
        "delay_hours": eta_hours,
        "customer_impact": CUSTOMER_IMPACT_TRANSFERRED_FULFILMENT,
        "outcome_status": OUTCOME_CANDIDATE_RESOLVED,
    }
    return (
        STATUS_EXECUTED,
        response,
        outcome,
        REASON_STOCKOUT_SIMULATION_EXECUTED,
    )


def _simulate_compensate(
    *,
    payload: Mapping[str, Any],
    stockout_units: int,
    affected_order_count: int,
    sla_hours_remaining: float | None,
    request_payload: dict[str, Any],
) -> tuple[str, dict[str, Any], dict[str, Any] | None, str]:
    cost = _read_float(payload, "estimated_compensation_cost")
    if cost is None:
        cost = (
            _DEFAULT_COMPENSATE_COST
            + _COMPENSATE_COST_PER_AFFECTED_ORDER * affected_order_count
            + _COMPENSATE_COST_PER_STOCKOUT_UNIT * stockout_units
        )
    # Compensation does not move stock; the SLA overrun is the
    # post-SLA delay. When SLA is unknown, fall back to a fixed
    # deterministic baseline.
    delay_hours = _DEFAULT_COMPENSATE_DELAY_HOURS

    response = {
        "action_type": ACTION_TYPE_COMPENSATE,
        "executed": True,
        "estimated_compensation_cost": cost,
    }
    outcome = {
        "cost_actual": cost,
        "sla_preserved": False,
        "delay_hours": delay_hours,
        "customer_impact": CUSTOMER_IMPACT_COMPENSATION_OFFERED,
        "outcome_status": OUTCOME_CANDIDATE_MITIGATED,
    }
    return (
        STATUS_EXECUTED,
        response,
        outcome,
        REASON_STOCKOUT_SIMULATION_EXECUTED,
    )


def _simulate_no_action(
    *,
    stockout_units: int,
    sla_hours_remaining: float | None,
    request_payload: dict[str, Any],
) -> tuple[str, dict[str, Any], dict[str, Any] | None, str]:
    has_stockout = stockout_units > 0
    sla_preserved = not has_stockout
    delay_hours = 0.0 if not has_stockout else _DEFAULT_NO_ACTION_DELAY_HOURS

    response = {
        "action_type": ACTION_TYPE_NO_ACTION,
        "executed": True,
    }
    outcome = {
        "cost_actual": _DEFAULT_NO_ACTION_COST,
        "sla_preserved": sla_preserved,
        "delay_hours": delay_hours,
        "customer_impact": (
            CUSTOMER_IMPACT_STOCKOUT_PERSISTS
            if has_stockout
            else CUSTOMER_IMPACT_NONE
        ),
        "outcome_status": (
            OUTCOME_CANDIDATE_DEGRADED
            if has_stockout
            else OUTCOME_CANDIDATE_RESOLVED
        ),
    }
    return (
        STATUS_EXECUTED,
        response,
        outcome,
        REASON_STOCKOUT_SIMULATION_EXECUTED,
    )


# --- Public API ------------------------------------------------------------


def simulate_stockout_action(
    *,
    incident_id: str,
    incident_type: str,
    action_type: str,
    latest_event_payload: Mapping[str, Any] | None,
) -> StockoutSimulationResult:
    """Deterministically simulate a stockout action.

    Pure: no IO, no clock, no random, no UUID, no LLM. Same inputs
    produce the same `StockoutSimulationResult` every time.

    Args:
        incident_id: the incident this simulation is "for". Carried
            through to the result so the M5.4 endpoint can attach
            it to a future `action_attempts.incident_id` write.
        incident_type: must be `"stockout"` in M5.3; carrier-delay
            and other incident types fall through to a deterministic
            FAILED result.
        action_type: one of `EXPEDITE`, `TRANSFER`, `COMPENSATE`,
            `NO_ACTION`.
        latest_event_payload: the most recent event's `payload_json`
            dict, or `None`. Field keys read by the simulator match
            the canonical M3.4 kernel keys
            (`stockout_units`, `affected_order_count`,
            `sla_hours_remaining`, `has_alternate_warehouse`,
            `expedite_available`, etc.).

    Returns:
        `StockoutSimulationResult` (frozen).
    """
    payload: Mapping[str, Any] = (
        latest_event_payload if latest_event_payload is not None else {}
    )

    # Read every input once; build the request snapshot from the
    # normalised view rather than the raw payload so downstream
    # readers see a stable shape.
    stockout_units = _read_int(payload, "stockout_units") or 0
    affected_order_count = _read_int(payload, "affected_order_count") or 0
    sla_hours_remaining = _read_float(payload, "sla_hours_remaining")
    has_alternate_warehouse = _read_bool(
        payload, "has_alternate_warehouse", default=False
    )
    expedite_available = _read_bool(
        payload, "expedite_available", default=True
    )
    revenue_at_risk = _read_float(payload, "revenue_at_risk")

    request_payload = _build_request_payload(
        action_type=action_type,
        payload=payload,
        stockout_units=stockout_units,
        affected_order_count=affected_order_count,
        sla_hours_remaining=sla_hours_remaining,
        has_alternate_warehouse=has_alternate_warehouse,
        expedite_available=expedite_available,
        revenue_at_risk=revenue_at_risk,
    )

    # Unsupported incident type — deterministic FAILED result.
    if incident_type != INCIDENT_TYPE_STOCKOUT:
        return StockoutSimulationResult(
            incident_id=incident_id,
            incident_type=incident_type,
            action_type=action_type,
            status=STATUS_FAILED,
            request_payload_json=request_payload,
            response_payload_json={
                "executed": False,
                "reason_code": REASON_UNSUPPORTED_INCIDENT_TYPE,
            },
            outcome_candidate_json=None,
            reason_code=REASON_UNSUPPORTED_INCIDENT_TYPE,
            simulator_version=SIMULATOR_VERSION,
        )

    # Unsupported action type — deterministic FAILED result.
    if action_type not in STOCKOUT_SIMULATOR_ACTIONS:
        return StockoutSimulationResult(
            incident_id=incident_id,
            incident_type=incident_type,
            action_type=action_type,
            status=STATUS_FAILED,
            request_payload_json=request_payload,
            response_payload_json={
                "executed": False,
                "reason_code": REASON_UNSUPPORTED_ACTION_TYPE,
            },
            outcome_candidate_json=None,
            reason_code=REASON_UNSUPPORTED_ACTION_TYPE,
            simulator_version=SIMULATOR_VERSION,
        )

    # Invalid payload — deterministic FAILED result. Checked after
    # the action vocabulary so an unsupported action with a bad
    # payload still surfaces as UNSUPPORTED_ACTION_TYPE (the action
    # error wins).
    invalid_reason = _validate_stockout_payload(payload)
    if invalid_reason is not None:
        return StockoutSimulationResult(
            incident_id=incident_id,
            incident_type=incident_type,
            action_type=action_type,
            status=STATUS_FAILED,
            request_payload_json=request_payload,
            response_payload_json={
                "executed": False,
                "reason_code": invalid_reason,
            },
            outcome_candidate_json=None,
            reason_code=invalid_reason,
            simulator_version=SIMULATOR_VERSION,
        )

    # Dispatch.
    if action_type == ACTION_TYPE_EXPEDITE:
        status, response, outcome, reason = _simulate_expedite(
            payload=payload,
            sla_hours_remaining=sla_hours_remaining,
            expedite_available=expedite_available,
            request_payload=request_payload,
        )
    elif action_type == ACTION_TYPE_TRANSFER:
        status, response, outcome, reason = _simulate_transfer(
            payload=payload,
            sla_hours_remaining=sla_hours_remaining,
            has_alternate_warehouse=has_alternate_warehouse,
            request_payload=request_payload,
        )
    elif action_type == ACTION_TYPE_COMPENSATE:
        status, response, outcome, reason = _simulate_compensate(
            payload=payload,
            stockout_units=stockout_units,
            affected_order_count=affected_order_count,
            sla_hours_remaining=sla_hours_remaining,
            request_payload=request_payload,
        )
    else:  # ACTION_TYPE_NO_ACTION (the only remaining vocabulary value)
        status, response, outcome, reason = _simulate_no_action(
            stockout_units=stockout_units,
            sla_hours_remaining=sla_hours_remaining,
            request_payload=request_payload,
        )

    return StockoutSimulationResult(
        incident_id=incident_id,
        incident_type=incident_type,
        action_type=action_type,
        status=status,
        request_payload_json=request_payload,
        response_payload_json=response,
        outcome_candidate_json=outcome,
        reason_code=reason,
        simulator_version=SIMULATOR_VERSION,
    )
