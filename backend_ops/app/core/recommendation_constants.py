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

# --- Stockout kernel action vocabulary (M3.4) ------------------------------
#
# The four bounded actions for stockout incidents per ADR-006
# ("Allowed first-version actions"). The same string set already
# exists in `backend_ops.app.models.operations.SELECTED_ACTION_TYPES`
# (M1.6, used by the `human_decisions.selected_action_type` CHECK
# constraint); the M3.4 kernel re-declares them here so the kernel
# does not depend on the M2 model module — kernels stay pure (no DB
# imports). Drift between the two declarations is locked by a kernel
# test that asserts `STOCKOUT_ACTIONS == SELECTED_ACTION_TYPES`.

STOCKOUT_ACTION_EXPEDITE: Final = "EXPEDITE"
STOCKOUT_ACTION_TRANSFER: Final = "TRANSFER"
STOCKOUT_ACTION_COMPENSATE: Final = "COMPENSATE"
STOCKOUT_ACTION_NO_ACTION: Final = "NO_ACTION"

STOCKOUT_ACTIONS: Final[tuple[str, ...]] = (
    STOCKOUT_ACTION_EXPEDITE,
    STOCKOUT_ACTION_TRANSFER,
    STOCKOUT_ACTION_COMPENSATE,
    STOCKOUT_ACTION_NO_ACTION,
)

# --- Stockout kernel metadata ---------------------------------------------
#
# Identifier written into `recommendations.model_version` (and into the
# matching `GovernanceTruth.governance_version` field) for any
# recommendation produced by the M3.4 stockout rules kernel. The
# string also lives in the kernel draft's `retrieval_evidence_json`
# so a downstream reader can identify the kernel that produced the
# row without joining against `recommendations`.

STOCKOUT_RULES_MODEL_VERSION: Final = "stockout_rules_v1"

# Stable identifier for the GovernanceTruth `recommended_candidate_type`
# field. The naming follows the M3 contract: it tells a reviewer that
# this candidate came from the rules kernel (vs. an LLM proposal that
# M3.7+ may add later).

STOCKOUT_RECOMMENDED_CANDIDATE_TYPE: Final = "RULE_BASED_STOCKOUT_ACTION"

# Deterministic default cost values used by the action selector when
# the input does not carry a cost estimate. Picked so that, in the
# tie-break case where both TRANSFER and EXPEDITE are feasible and
# neither cost is supplied, TRANSFER is chosen by default (typical
# real-world ordering: transferring stock is cheaper than expediting
# new shipment).

STOCKOUT_DEFAULT_TRANSFER_COST: Final = 100.0
STOCKOUT_DEFAULT_EXPEDITE_COST: Final = 250.0
STOCKOUT_DEFAULT_COMPENSATE_COST: Final = 75.0
STOCKOUT_DEFAULT_NO_ACTION_COST: Final = 0.0

# Kernel reason codes recorded into `operations_output_json.rationale_code`.
# These describe *why the kernel picked the action*, not why the
# policy gate routed (the policy reason-code vocabulary is owned by
# M3.5).

STOCKOUT_RATIONALE_NO_STOCKOUT: Final = "no_stockout"
STOCKOUT_RATIONALE_TRANSFER_FEASIBLE: Final = "transfer_feasible"
STOCKOUT_RATIONALE_EXPEDITE_FEASIBLE: Final = "expedite_feasible"
STOCKOUT_RATIONALE_LOWER_COST_TRANSFER: Final = "both_feasible_transfer_cheaper"
STOCKOUT_RATIONALE_LOWER_COST_EXPEDITE: Final = "both_feasible_expedite_cheaper"
STOCKOUT_RATIONALE_COMPENSATE_FALLBACK: Final = "no_feasible_action_compensate"
STOCKOUT_RATIONALE_NO_ACTION_FALLBACK: Final = "no_feasible_action_no_impact"

# Stable rule-evidence ref strings emitted into the GovernanceTruth
# evidence_refs and the `retrieval_evidence_json.evidence_refs` list.
# Plain identifiers (no natural-language explanations) so they are
# safe to render in logs, audit JSON, and the future Operator
# Console without escaping.

STOCKOUT_EVIDENCE_REF_STOCKOUT_UNITS: Final = "stockout_units"
STOCKOUT_EVIDENCE_REF_AFFECTED_ORDERS: Final = "affected_order_count"
STOCKOUT_EVIDENCE_REF_SLA_HOURS_REMAINING: Final = "sla_hours_remaining"
STOCKOUT_EVIDENCE_REF_ALTERNATE_WAREHOUSE: Final = "alternate_warehouse"
STOCKOUT_EVIDENCE_REF_EXPEDITE_AVAILABLE: Final = "expedite_available"
STOCKOUT_EVIDENCE_REF_REVENUE_AT_RISK: Final = "revenue_at_risk"
STOCKOUT_EVIDENCE_REF_COST_ESTIMATE: Final = "cost_estimate"

# Marker recorded into `retrieval_evidence_json.mode` so a reader can
# distinguish rules-only kernel output from any future
# retrieval-augmented kernel.

STOCKOUT_RETRIEVAL_MODE_RULES_ONLY: Final = "rules_only_no_retrieval"

# --- Policy gate (M3.5) ---------------------------------------------------
#
# `STOCKOUT_POLICY_VERSION` is written into both
# `recommendations.policy_version` and `policy_decisions.policy_version`
# (per the M3.1a contract §5, "mirrors `policy_decisions.policy_version`
# for the same run-pair"). The kernel and the policy gate may evolve
# independently — `STOCKOUT_RULES_MODEL_VERSION` tracks the kernel,
# `STOCKOUT_POLICY_VERSION` tracks the gate.

STOCKOUT_POLICY_VERSION: Final = "stockout_policy_v1"

# Closed M3 reason-code vocabulary written into
# `policy_decisions.reason_code`. Five values, ordered by the routing
# rule that produced them (see `kernels/policy_gate.py` for the
# matching priority chain). A DB CHECK constraint on `reason_code` is
# **not** added in M3.5 (per M3.2 deferral); the closed vocabulary is
# enforced at the schema layer (`Literal[...]`) for now and will be
# locked at the DB layer in a later hardening slice if desired.

POLICY_REASON_HIGH_SEVERITY: Final = "HIGH_SEVERITY"
POLICY_REASON_SLA_RISK: Final = "SLA_RISK"
POLICY_REASON_COST_RISK: Final = "COST_RISK"
POLICY_REASON_NO_FEASIBLE_ACTION: Final = "NO_FEASIBLE_ACTION"
POLICY_REASON_WITHIN_AUTO_THRESHOLD: Final = "WITHIN_AUTO_THRESHOLD"

POLICY_REASON_CODES: Final[tuple[str, ...]] = (
    POLICY_REASON_HIGH_SEVERITY,
    POLICY_REASON_SLA_RISK,
    POLICY_REASON_COST_RISK,
    POLICY_REASON_NO_FEASIBLE_ACTION,
    POLICY_REASON_WITHIN_AUTO_THRESHOLD,
)

# SLA threshold (hours remaining) at or below which the policy gate
# routes to HUMAN_REQUIRED for SLA risk. Matches the M3.4 kernel's
# HIGH-risk SLA threshold so a stockout that's HIGH risk because of
# SLA pressure also fires the SLA_RISK rule (HIGH_SEVERITY wins by
# priority — see `kernels/policy_gate.py`).

STOCKOUT_POLICY_SLA_RISK_HOURS: Final = 6.0

# Cost threshold (selected estimated cost) at or above which the
# policy gate routes to HUMAN_REQUIRED for cost risk. Picked per the
# M3.5 prompt: 500.0 is well above the kernel's default candidate
# costs (transfer 100, expedite 250, compensate 75) so the rule does
# not fire on default-cost runs but does fire on real cost
# estimates that exceed half a thousand.

STOCKOUT_COST_RISK_THRESHOLD: Final = 500.0
