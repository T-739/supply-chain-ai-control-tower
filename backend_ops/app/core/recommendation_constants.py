"""Closed vocabulary constants for the M3 recommendation slice.

Plain-Python constants, no Pydantic dependency. They are imported by
the M3 schema module (`backend_ops.app.schemas.recommendations`) and
will be imported later by the M3 service / repository layers
(M3.3 onward) without pulling Pydantic into modules that do not need
it.

Per `M3_TRUTH_RECOMMENDATION_CONTRACT.md` §6 the audit vocabulary for
M3 grows by exactly one name (`recommendation.run`); `policy.decided`
is not introduced in M3.1b. Per §4 the M3 EffectiveDecision shape
must not pretend that an action was executed — a sentinel
`NOT_EXECUTED_IN_M3` distinguishes "action execution belongs to M5"
from a real M5 execution status that will be added later.
"""

from __future__ import annotations

from typing import Final

# --- Policy route ----------------------------------------------------------

POLICY_ROUTE_AUTO_EXECUTE: Final = "AUTO_EXECUTE"
POLICY_ROUTE_HUMAN_REQUIRED: Final = "HUMAN_REQUIRED"

POLICY_ROUTES: Final[tuple[str, ...]] = (
    POLICY_ROUTE_AUTO_EXECUTE,
    POLICY_ROUTE_HUMAN_REQUIRED,
)

# --- Risk level ------------------------------------------------------------

RISK_LEVEL_LOW: Final = "LOW"
RISK_LEVEL_MEDIUM: Final = "MEDIUM"
RISK_LEVEL_HIGH: Final = "HIGH"

RISK_LEVELS: Final[tuple[str, ...]] = (
    RISK_LEVEL_LOW,
    RISK_LEVEL_MEDIUM,
    RISK_LEVEL_HIGH,
)

# --- Recommendation status -------------------------------------------------
#
# M3 recommendations are written all-at-once and treated as immutable
# records (see `M3_TRUTH_RECOMMENDATION_CONTRACT.md` §4 row
# "GovernanceTruth"). Only one status value exists in M3; execution
# statuses (PENDING / EXECUTED / FAILED / CANCELLED on
# `action_attempts`) belong to M5 and must not appear here.

RECOMMENDATION_STATUS_PROPOSED: Final = "PROPOSED"

RECOMMENDATION_STATUSES: Final[tuple[str, ...]] = (
    RECOMMENDATION_STATUS_PROPOSED,
)

# --- Audit event vocabulary additions --------------------------------------
#
# The closed M2 audit vocabulary (M2 invariant 7) grows by exactly one
# entry in M3:

RECOMMENDATION_RUN_AUDIT_EVENT_NAME: Final = "recommendation.run"

# --- M5 / execution sentinels ----------------------------------------------
#
# Used by `EffectiveDecisionRef` so M3 callers cannot accidentally
# encode "the action ran" before M5 ships. The string is intentionally
# distinct from any future M5 status value (`PENDING` / `EXECUTED` /
# `FAILED` / `CANCELLED`).

EFFECTIVE_DECISION_NOT_EXECUTED_IN_M3: Final = "NOT_EXECUTED_IN_M3"

# --- OracleTruth marker ----------------------------------------------------
#
# Per `PRODUCTIZATION_BOUNDARY.md` §2.4 OracleTruth lives only in
# `data/cases/` (the L1 benchmark). The M3 truth-types module exposes
# a typing-only `OracleTruthRef` schema whose `source` field is locked
# to this single value, so any attempt to "promote" something to
# OracleTruth via the product schema is impossible at the type layer.

ORACLE_TRUTH_SOURCE_L1_BENCHMARK_ONLY: Final = "L1_BENCHMARK_ONLY"
