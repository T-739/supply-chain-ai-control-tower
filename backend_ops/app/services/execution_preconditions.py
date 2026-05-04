"""M5.2 execution-precondition pure service.

Decides — deterministically and side-effect-free — whether action
execution is currently *allowed* for an incident, given:

- the incident's latest `policy_decisions` row (if any), and
- the incident's `human_decisions` history (if any).

This module is **pure**: no `Session`, no DB read or write, no commit
/ rollback, no audit append, no `action_attempts` insert, no
`observed_outcomes` insert, no HTTP route, no LLM call. Callers
provide already-loaded ORM rows; the function returns a frozen
result. Later M5 endpoint slices will own the actual
side effects and the audit row.

Core rule (RFC §6.3 / §6.4 + `PRODUCTIZATION_BOUNDARY.md` §2.7):

- `policy_decisions.route == AUTO_EXECUTE` ⇒ precondition allows.
- `policy_decisions.route == HUMAN_REQUIRED` ⇒ precondition allows
  only if the **latest** human decision for the incident is
  `APPROVE` or `OVERRIDE`. `REJECT`, `REQUEST_MORE_INFO`, or no
  human decision blocks.
- No policy decision at all ⇒ precondition blocks.

"Latest" is canonical: ordered by `human_decisions.signed_at` (the
RFC §6.4 / M2.7 timestamp), tie-broken by `human_decisions.id`; the lexicographically-greater id wins so the result is fully deterministic when two decisions
share an identical signing instant.

Returning a frozen dataclass (not a Pydantic model) keeps this
module dependency-light and free of validation overhead — the
result is a closed enum + a handful of FK ids, not a request body.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from typing import Final

from backend_ops.app.models.operations import HumanDecision
from backend_ops.app.models.recommendations import PolicyDecision

# --- Reason-code closed vocabulary ----------------------------------------
#
# Plain-string `Final` constants. No DB CHECK is added in this slice
# (the service is route-free; the later M5 endpoint slices that consume
# this contract may decide whether to lock the vocabulary at the DB
# layer). Order matches the rule order in `evaluate_execution_preconditions`
# so a reader can scan top-to-bottom alongside the code.

REASON_POLICY_DECISION_REQUIRED: Final = "POLICY_DECISION_REQUIRED"
REASON_POLICY_AUTO_EXECUTE_ALLOWED: Final = "POLICY_AUTO_EXECUTE_ALLOWED"
REASON_HUMAN_DECISION_REQUIRED: Final = "HUMAN_DECISION_REQUIRED"
REASON_HUMAN_APPROVED_ALLOWED: Final = "HUMAN_APPROVED_ALLOWED"
REASON_HUMAN_OVERRIDE_ALLOWED: Final = "HUMAN_OVERRIDE_ALLOWED"
REASON_HUMAN_REJECTED_BLOCKED: Final = "HUMAN_REJECTED_BLOCKED"
REASON_HUMAN_MORE_INFO_BLOCKED: Final = "HUMAN_MORE_INFO_BLOCKED"
REASON_UNSUPPORTED_POLICY_ROUTE_BLOCKED: Final = (
    "UNSUPPORTED_POLICY_ROUTE_BLOCKED"
)
REASON_UNSUPPORTED_HUMAN_DECISION_BLOCKED: Final = (
    "UNSUPPORTED_HUMAN_DECISION_BLOCKED"
)

EXECUTION_PRECONDITION_REASON_CODES: Final[tuple[str, ...]] = (
    REASON_POLICY_DECISION_REQUIRED,
    REASON_POLICY_AUTO_EXECUTE_ALLOWED,
    REASON_HUMAN_DECISION_REQUIRED,
    REASON_HUMAN_APPROVED_ALLOWED,
    REASON_HUMAN_OVERRIDE_ALLOWED,
    REASON_HUMAN_REJECTED_BLOCKED,
    REASON_HUMAN_MORE_INFO_BLOCKED,
    REASON_UNSUPPORTED_POLICY_ROUTE_BLOCKED,
    REASON_UNSUPPORTED_HUMAN_DECISION_BLOCKED,
)


# --- Decision-source closed vocabulary ------------------------------------

DECISION_SOURCE_NONE: Final = "NONE"
DECISION_SOURCE_POLICY_ROUTE: Final = "POLICY_ROUTE"
DECISION_SOURCE_HUMAN_DECISION: Final = "HUMAN_DECISION"

EXECUTION_PRECONDITION_DECISION_SOURCES: Final[tuple[str, ...]] = (
    DECISION_SOURCE_NONE,
    DECISION_SOURCE_POLICY_ROUTE,
    DECISION_SOURCE_HUMAN_DECISION,
)


# --- Policy / human vocabulary mirrors ------------------------------------
#
# Re-declared locally so this service does not depend on the
# recommendation-constants module. Drift is locked by tests in
# `test_execution_preconditions_m5.py`.

_POLICY_ROUTE_AUTO_EXECUTE: Final = "AUTO_EXECUTE"
_POLICY_ROUTE_HUMAN_REQUIRED: Final = "HUMAN_REQUIRED"

_HUMAN_DECISION_APPROVE: Final = "APPROVE"
_HUMAN_DECISION_REJECT: Final = "REJECT"
_HUMAN_DECISION_OVERRIDE: Final = "OVERRIDE"
_HUMAN_DECISION_REQUEST_MORE_INFO: Final = "REQUEST_MORE_INFO"


@dataclass(frozen=True)
class ExecutionPreconditionResult:
    """Frozen result of `evaluate_execution_preconditions`.

    Fields:
    - `allowed`: whether action execution is currently permitted by
      the precondition contract.
    - `reason_code`: closed vocabulary, see
      `EXECUTION_PRECONDITION_REASON_CODES`.
    - `policy_route`: the `policy_decisions.route` value that drove
      the decision, or `None` if no policy decision was provided.
    - `policy_decision_id`: id of the inspected policy decision, or
      `None`.
    - `human_decision_id`: id of the latest human decision for the
      incident if `HUMAN_REQUIRED` triggered a human-side check, or
      `None` otherwise (including the AUTO_EXECUTE path).
    - `human_decision_type`: the latest human decision's
      `decision_type` if a human decision was inspected; `None`
      otherwise.
    - `decision_source`: closed vocabulary, see
      `EXECUTION_PRECONDITION_DECISION_SOURCES`. Tells the caller
      whether the verdict came from the policy route alone, from a
      human decision, or from the absence of inputs.

    Deliberately omits any natural-language `reason_text`,
    `explanation`, or `chain_of_thought` field — the precondition
    contract is closed and deterministic. Operator-facing UI may
    derive a short message from `reason_code` at render time.
    """

    allowed: bool
    reason_code: str
    policy_route: str | None
    policy_decision_id: str | None
    human_decision_id: str | None
    human_decision_type: str | None
    decision_source: str


def _latest_human_decision(
    human_decisions: Iterable[HumanDecision],
) -> HumanDecision | None:
    """Return the canonically-latest human decision in `human_decisions`.

    Ordering: pick `max(rows, key=(signed_at, id))`. When `signed_at`
    matches, the lexicographically-greater `id` wins — sequential
    ids assigned by the M2.7 service grow monotonically, so the
    larger id is the one inserted later within the same instant.
    The function is pure: it iterates the input once and never
    touches the DB.
    """
    rows = list(human_decisions)
    if not rows:
        return None
    return max(rows, key=lambda d: (d.signed_at, d.id))


def evaluate_execution_preconditions(
    *,
    policy_decision: PolicyDecision | None,
    human_decisions: Iterable[HumanDecision],
) -> ExecutionPreconditionResult:
    """Decide whether action execution is currently allowed.

    Pure: no DB IO, no commit / rollback, no audit append, no row
    insert. Callers (later M5 slices) are responsible for fetching
    the rows and, if `result.allowed`, kicking off execution; if
    `result.allowed` is False they must surface `result.reason_code`
    and refuse to execute.

    Args:
        policy_decision: the latest `policy_decisions` row for the
            incident, or `None` if none exists yet.
        human_decisions: the incident's `human_decisions` rows. The
            iterable is consumed once. Order is irrelevant — the
            function picks the canonical latest internally.

    Returns:
        `ExecutionPreconditionResult` (frozen).
    """
    # Rule 1 — no policy decision at all blocks execution.
    if policy_decision is None:
        return ExecutionPreconditionResult(
            allowed=False,
            reason_code=REASON_POLICY_DECISION_REQUIRED,
            policy_route=None,
            policy_decision_id=None,
            human_decision_id=None,
            human_decision_type=None,
            decision_source=DECISION_SOURCE_NONE,
        )

    # Rule 2 — AUTO_EXECUTE allows without consulting human decisions.
    if policy_decision.route == _POLICY_ROUTE_AUTO_EXECUTE:
        return ExecutionPreconditionResult(
            allowed=True,
            reason_code=REASON_POLICY_AUTO_EXECUTE_ALLOWED,
            policy_route=policy_decision.route,
            policy_decision_id=policy_decision.id,
            human_decision_id=None,
            human_decision_type=None,
            decision_source=DECISION_SOURCE_POLICY_ROUTE,
        )

    # Rule 3 — HUMAN_REQUIRED ⇒ inspect the latest human decision.
    if policy_decision.route == _POLICY_ROUTE_HUMAN_REQUIRED:
        latest = _latest_human_decision(human_decisions)

        if latest is None:
            return ExecutionPreconditionResult(
                allowed=False,
                reason_code=REASON_HUMAN_DECISION_REQUIRED,
                policy_route=policy_decision.route,
                policy_decision_id=policy_decision.id,
                human_decision_id=None,
                human_decision_type=None,
                decision_source=DECISION_SOURCE_HUMAN_DECISION,
            )

        if latest.decision_type == _HUMAN_DECISION_APPROVE:
            return ExecutionPreconditionResult(
                allowed=True,
                reason_code=REASON_HUMAN_APPROVED_ALLOWED,
                policy_route=policy_decision.route,
                policy_decision_id=policy_decision.id,
                human_decision_id=latest.id,
                human_decision_type=latest.decision_type,
                decision_source=DECISION_SOURCE_HUMAN_DECISION,
            )
        if latest.decision_type == _HUMAN_DECISION_OVERRIDE:
            return ExecutionPreconditionResult(
                allowed=True,
                reason_code=REASON_HUMAN_OVERRIDE_ALLOWED,
                policy_route=policy_decision.route,
                policy_decision_id=policy_decision.id,
                human_decision_id=latest.id,
                human_decision_type=latest.decision_type,
                decision_source=DECISION_SOURCE_HUMAN_DECISION,
            )
        if latest.decision_type == _HUMAN_DECISION_REJECT:
            return ExecutionPreconditionResult(
                allowed=False,
                reason_code=REASON_HUMAN_REJECTED_BLOCKED,
                policy_route=policy_decision.route,
                policy_decision_id=policy_decision.id,
                human_decision_id=latest.id,
                human_decision_type=latest.decision_type,
                decision_source=DECISION_SOURCE_HUMAN_DECISION,
            )
        if latest.decision_type == _HUMAN_DECISION_REQUEST_MORE_INFO:
            return ExecutionPreconditionResult(
                allowed=False,
                reason_code=REASON_HUMAN_MORE_INFO_BLOCKED,
                policy_route=policy_decision.route,
                policy_decision_id=policy_decision.id,
                human_decision_id=latest.id,
                human_decision_type=latest.decision_type,
                decision_source=DECISION_SOURCE_HUMAN_DECISION,
            )

        # Defensive — the DB CHECK on `human_decisions.decision_type`
        # already closes the vocabulary, but a future widening (or a
        # caller passing a hand-built object in tests) must not be
        # silently treated as "allowed".
        return ExecutionPreconditionResult(
            allowed=False,
            reason_code=REASON_UNSUPPORTED_HUMAN_DECISION_BLOCKED,
            policy_route=policy_decision.route,
            policy_decision_id=policy_decision.id,
            human_decision_id=latest.id,
            human_decision_type=latest.decision_type,
            decision_source=DECISION_SOURCE_HUMAN_DECISION,
        )

    # Defensive — same posture as the unsupported-decision branch
    # above. The DB CHECK on `policy_decisions.route` already closes
    # the vocabulary, but a future widening must not silently allow
    # execution by default.
    return ExecutionPreconditionResult(
        allowed=False,
        reason_code=REASON_UNSUPPORTED_POLICY_ROUTE_BLOCKED,
        policy_route=policy_decision.route,
        policy_decision_id=policy_decision.id,
        human_decision_id=None,
        human_decision_type=None,
        decision_source=DECISION_SOURCE_POLICY_ROUTE,
    )
