"""Tests for the M3.1b recommendation / truth schemas.

This module is **schema-only**. The schemas live in
`backend_ops/app/schemas/recommendations.py` and the closed-vocabulary
constants live in `backend_ops/app/core/recommendation_constants.py`.
M3.1b does not add a DB table, migration, repository, service, or
HTTP route — those slices come later (M3.2 → M3.6).

Tests cover:

- valid construction of every truth / decision reference and read
  schema;
- closed-vocabulary rejection (`risk_level`, `route`, recommendation
  status, M3 execution sentinel, OracleTruth source);
- `extra="forbid"` on truth / read schemas;
- default factories for list / dict fields are not shared between
  instances;
- `EffectiveDecisionRef` cannot pretend that an action was executed
  (the M3 execution-status sentinel is locked);
- `ObservedOutcomeRef` shape does not imply OracleTruth or M3 DB
  persistence;
- the `RunRecommendationResponse.audit_event_name` is exactly
  `"recommendation.run"`;
- the new schema module does not import Path B / Path C runtime,
  L1 research-core, the B5 BFF, or other forbidden tops.
"""

from __future__ import annotations

import ast
from datetime import datetime, timezone
from pathlib import Path
from typing import get_args

import pytest
from pydantic import ValidationError

from backend_ops.app.core.recommendation_constants import (
    EFFECTIVE_DECISION_NOT_EXECUTED_IN_M3,
    ORACLE_TRUTH_SOURCE_L1_BENCHMARK_ONLY,
    POLICY_ROUTE_AUTO_EXECUTE,
    POLICY_ROUTE_HUMAN_REQUIRED,
    POLICY_ROUTES,
    RECOMMENDATION_RUN_AUDIT_EVENT_NAME,
    RECOMMENDATION_STATUS_PROPOSED,
    RECOMMENDATION_STATUSES,
    RISK_LEVELS,
    RISK_LEVEL_HIGH,
    RISK_LEVEL_LOW,
    RISK_LEVEL_MEDIUM,
)
from backend_ops.app.schemas.recommendations import (
    EffectiveDecisionRef,
    GovernanceTruth,
    ObservedOutcomeRef,
    OracleTruthRef,
    PolicyDecisionRead,
    PolicyDecisionRef,
    PolicyRoute,
    RecommendationRead,
    RecommendationRunAuditEventName,
    RiskLevel,
    RunRecommendationResponse,
)


# --- Helpers --------------------------------------------------------------


def _governance_truth(**overrides: object) -> GovernanceTruth:
    base: dict[str, object] = {
        "risk_level": "MEDIUM",
        "recommended_action": "TRANSFER",
        "recommended_candidate_type": "WAREHOUSE",
        "governance_version": "gov-1",
        "evidence_refs": ["ref-a", "ref-b"],
    }
    base.update(overrides)
    return GovernanceTruth(**base)  # type: ignore[arg-type]


def _utc_now() -> datetime:
    return datetime.now(tz=timezone.utc)


def _recommendation_read(**overrides: object) -> RecommendationRead:
    base: dict[str, object] = {
        "id": "rec_abc",
        "incident_id": "inc_123",
        "governance_truth": _governance_truth(),
        "operations_output_json": {"selected_action": "TRANSFER"},
        "cost_output_json": {"expected_delta": 10.0},
        "retrieval_evidence_json": {"context": "stockout"},
        "model_version": "rules-stockout-1",
        "policy_version": "policy-1",
        "created_at": _utc_now(),
    }
    base.update(overrides)
    return RecommendationRead(**base)  # type: ignore[arg-type]


def _policy_decision_read(**overrides: object) -> PolicyDecisionRead:
    base: dict[str, object] = {
        "id": "pol_abc",
        "incident_id": "inc_123",
        "recommendation_id": "rec_abc",
        "route": "HUMAN_REQUIRED",
        "risk_level": "HIGH",
        "reason_code": "SLA_RISK",
        "policy_version": "policy-1",
        "created_at": _utc_now(),
    }
    base.update(overrides)
    return PolicyDecisionRead(**base)  # type: ignore[arg-type]


# --- Closed-vocabulary constants --------------------------------------------


def test_policy_routes_constant_matches_literal_args() -> None:
    assert tuple(get_args(PolicyRoute)) == (
        POLICY_ROUTE_AUTO_EXECUTE,
        POLICY_ROUTE_HUMAN_REQUIRED,
    )
    assert POLICY_ROUTES == (
        POLICY_ROUTE_AUTO_EXECUTE,
        POLICY_ROUTE_HUMAN_REQUIRED,
    )


def test_risk_levels_constant_matches_literal_args() -> None:
    assert tuple(get_args(RiskLevel)) == (
        RISK_LEVEL_LOW,
        RISK_LEVEL_MEDIUM,
        RISK_LEVEL_HIGH,
    )
    assert RISK_LEVELS == (
        RISK_LEVEL_LOW,
        RISK_LEVEL_MEDIUM,
        RISK_LEVEL_HIGH,
    )


def test_recommendation_status_proposed_is_only_value_in_m3() -> None:
    assert RECOMMENDATION_STATUS_PROPOSED == "PROPOSED"
    assert RECOMMENDATION_STATUSES == ("PROPOSED",)


def test_recommendation_run_audit_event_name_is_canonical() -> None:
    # M3.1a contract §6 — the only new audit event name in M3.
    assert RECOMMENDATION_RUN_AUDIT_EVENT_NAME == "recommendation.run"
    assert tuple(get_args(RecommendationRunAuditEventName)) == (
        "recommendation.run",
    )


def test_effective_decision_not_executed_sentinel_is_canonical() -> None:
    assert EFFECTIVE_DECISION_NOT_EXECUTED_IN_M3 == "NOT_EXECUTED_IN_M3"


def test_oracle_truth_source_constant_is_canonical() -> None:
    assert ORACLE_TRUTH_SOURCE_L1_BENCHMARK_ONLY == "L1_BENCHMARK_ONLY"


# --- GovernanceTruth -------------------------------------------------------


def test_governance_truth_can_be_constructed_with_required_fields() -> None:
    truth = _governance_truth()
    assert truth.risk_level == "MEDIUM"
    assert truth.recommended_action == "TRANSFER"
    assert truth.recommended_candidate_type == "WAREHOUSE"
    assert truth.governance_version == "gov-1"
    assert truth.evidence_refs == ["ref-a", "ref-b"]


def test_governance_truth_evidence_refs_default_factory_is_unshared() -> None:
    a = _governance_truth(evidence_refs=[])
    b = _governance_truth(evidence_refs=[])
    # frozen=True forbids mutation, so check the lists are independent
    # objects (different ids) and unshared.
    assert a.evidence_refs is not b.evidence_refs


def test_governance_truth_default_evidence_refs_is_empty_when_omitted() -> None:
    truth = GovernanceTruth(
        risk_level="LOW",
        recommended_action="NO_ACTION",
        recommended_candidate_type="NONE",
        governance_version="gov-1",
    )
    assert truth.evidence_refs == []
    # second instance built without evidence_refs gets its own list
    other = GovernanceTruth(
        risk_level="LOW",
        recommended_action="NO_ACTION",
        recommended_candidate_type="NONE",
        governance_version="gov-1",
    )
    assert truth.evidence_refs is not other.evidence_refs


@pytest.mark.parametrize("bad_risk", ["low", "Critical", "", "HIGHER", "URGENT"])
def test_governance_truth_rejects_invalid_risk_level(bad_risk: str) -> None:
    with pytest.raises(ValidationError):
        _governance_truth(risk_level=bad_risk)


def test_governance_truth_forbids_extra_fields() -> None:
    with pytest.raises(ValidationError):
        GovernanceTruth(
            risk_level="MEDIUM",
            recommended_action="TRANSFER",
            recommended_candidate_type="WAREHOUSE",
            governance_version="gov-1",
            evidence_refs=[],
            unexpected_field="should_be_rejected",  # type: ignore[call-arg]
        )


def test_governance_truth_is_frozen() -> None:
    truth = _governance_truth()
    with pytest.raises(ValidationError):
        truth.risk_level = "LOW"  # type: ignore[misc]


# --- PolicyDecisionRef -----------------------------------------------------


@pytest.mark.parametrize("route", ["AUTO_EXECUTE", "HUMAN_REQUIRED"])
def test_policy_decision_ref_accepts_closed_routes(route: str) -> None:
    ref = PolicyDecisionRef(
        route=route,  # type: ignore[arg-type]
        risk_level="HIGH",
        reason_code="SLA_RISK",
        policy_version="policy-1",
    )
    assert ref.route == route


@pytest.mark.parametrize("bad_route", ["auto", "AUTO", "EXECUTE", "", "BYPASS"])
def test_policy_decision_ref_rejects_invalid_route(bad_route: str) -> None:
    with pytest.raises(ValidationError):
        PolicyDecisionRef(
            route=bad_route,  # type: ignore[arg-type]
            risk_level="HIGH",
            reason_code="SLA_RISK",
            policy_version="policy-1",
        )


def test_policy_decision_ref_forbids_extra_fields() -> None:
    with pytest.raises(ValidationError):
        PolicyDecisionRef(
            route="AUTO_EXECUTE",
            risk_level="LOW",
            reason_code="WITHIN_AUTO_THRESHOLD",
            policy_version="policy-1",
            execution_status="EXECUTED",  # type: ignore[call-arg]
        )


# --- EffectiveDecisionRef --------------------------------------------------


def test_effective_decision_ref_default_execution_status_is_m3_sentinel() -> None:
    ref = EffectiveDecisionRef(
        final_route="HUMAN_REQUIRED",
        effective_risk="HIGH",
        policy_source="policy-gate-v1",
    )
    assert ref.execution_status == "NOT_EXECUTED_IN_M3"
    assert ref.action_taken is None


def test_effective_decision_ref_rejects_real_execution_statuses() -> None:
    # Action execution is M5; M3 must not accept any real execution
    # status. The Literal locks this at the schema layer.
    for bad_status in ("PENDING", "EXECUTED", "FAILED", "CANCELLED", ""):
        with pytest.raises(ValidationError):
            EffectiveDecisionRef(
                final_route="AUTO_EXECUTE",
                effective_risk="LOW",
                policy_source="policy-gate-v1",
                execution_status=bad_status,  # type: ignore[arg-type]
            )


def test_effective_decision_ref_can_carry_action_taken_string() -> None:
    # An action *name* may be present (the kernel's selected action),
    # but execution status remains NOT_EXECUTED_IN_M3.
    ref = EffectiveDecisionRef(
        final_route="HUMAN_REQUIRED",
        effective_risk="HIGH",
        policy_source="policy-gate-v1",
        action_taken="TRANSFER",
    )
    assert ref.action_taken == "TRANSFER"
    assert ref.execution_status == "NOT_EXECUTED_IN_M3"


# --- OracleTruthRef --------------------------------------------------------


def test_oracle_truth_ref_default_source_is_l1_only() -> None:
    ref = OracleTruthRef()
    assert ref.source == "L1_BENCHMARK_ONLY"
    assert ref.notes is None


@pytest.mark.parametrize(
    "bad_source", ["L1", "BENCHMARK", "PRODUCTION", "", "ORACLE"]
)
def test_oracle_truth_ref_rejects_other_sources(bad_source: str) -> None:
    with pytest.raises(ValidationError):
        OracleTruthRef(source=bad_source)  # type: ignore[arg-type]


def test_oracle_truth_ref_forbids_persistence_implying_fields() -> None:
    # The schema deliberately has no `id`, `created_at`, or
    # `incident_id` — those would imply M3 DB persistence.
    fields = set(OracleTruthRef.model_fields.keys())
    assert fields == {"source", "notes"}


# --- ObservedOutcomeRef ----------------------------------------------------


def test_observed_outcome_ref_does_not_imply_oracle_truth() -> None:
    # The schema must not carry any field that ties an outcome to
    # OracleTruth (per RFC §15.3 #3 and PRODUCTIZATION_BOUNDARY.md
    # §2.7).
    fields = set(ObservedOutcomeRef.model_fields.keys())
    assert "oracle_truth" not in fields
    assert "promote_to_oracle_truth" not in fields
    assert "is_oracle_truth" not in fields


def test_observed_outcome_ref_does_not_carry_m3_persistence_fields() -> None:
    # M3 does not create observed_outcomes (RFC §10.4 + M3.1a §3).
    # The Ref schema is typing-only and must not carry the M5 result
    # columns (`cost_actual`, `sla_preserved`, `delay_hours`,
    # `customer_impact`, `outcome_status`, `recorded_at`).
    fields = set(ObservedOutcomeRef.model_fields.keys())
    forbidden = {
        "cost_actual",
        "sla_preserved",
        "delay_hours",
        "customer_impact",
        "outcome_status",
        "recorded_at",
        "action_attempt_id",
    }
    assert not (fields & forbidden), (
        f"ObservedOutcomeRef must stay typing-only in M3 but exposes: "
        f"{fields & forbidden}"
    )


def test_observed_outcome_ref_can_be_constructed_empty() -> None:
    ref = ObservedOutcomeRef()
    assert ref.outcome_id is None
    assert ref.incident_id is None
    assert ref.notes is None


# --- RecommendationRead ----------------------------------------------------


def test_recommendation_read_can_be_constructed_with_typed_governance_truth() -> None:
    rec = _recommendation_read()
    assert isinstance(rec.governance_truth, GovernanceTruth)
    assert rec.model_version == "rules-stockout-1"
    assert rec.policy_version == "policy-1"


def test_recommendation_read_default_dicts_are_unshared() -> None:
    a = RecommendationRead(
        id="rec_a",
        incident_id="inc_1",
        governance_truth=_governance_truth(),
        model_version="rules-stockout-1",
        policy_version="policy-1",
        created_at=_utc_now(),
    )
    b = RecommendationRead(
        id="rec_b",
        incident_id="inc_1",
        governance_truth=_governance_truth(),
        model_version="rules-stockout-1",
        policy_version="policy-1",
        created_at=_utc_now(),
    )
    assert a.operations_output_json == {}
    assert b.operations_output_json == {}
    assert a.operations_output_json is not b.operations_output_json
    assert a.cost_output_json is not b.cost_output_json
    assert a.retrieval_evidence_json is not b.retrieval_evidence_json


def test_recommendation_read_forbids_extra_fields() -> None:
    # `prompt_version_id` is a real field on the schema (added in
    # M3.9b); use a name that is definitely not on the schema to
    # exercise `extra="forbid"`.
    with pytest.raises(ValidationError):
        RecommendationRead(
            id="rec_x",
            incident_id="inc_1",
            governance_truth=_governance_truth(),
            model_version="rules-stockout-1",
            policy_version="policy-1",
            created_at=_utc_now(),
            llm_call_log_id="llm_1",  # type: ignore[call-arg]
        )


def test_recommendation_read_field_set_matches_rfc_10_4_plus_typed_governance() -> None:
    fields = set(RecommendationRead.model_fields.keys())
    assert fields == {
        "id",
        "incident_id",
        "governance_truth",
        "operations_output_json",
        "cost_output_json",
        "retrieval_evidence_json",
        "model_version",
        "policy_version",
        "created_at",
        # M3.9b — beyond RFC §10.4. Defaults to `None` per the M3.1b
        # contract; M3.9b populates it on every fresh recommendation.
        "prompt_version_id",
    }


# --- PolicyDecisionRead ----------------------------------------------------


def test_policy_decision_read_includes_recommendation_id_beyond_rfc() -> None:
    pol = _policy_decision_read()
    assert pol.recommendation_id == "rec_abc"


def test_policy_decision_read_field_set_includes_recommendation_id() -> None:
    fields = set(PolicyDecisionRead.model_fields.keys())
    assert fields == {
        "id",
        "incident_id",
        "recommendation_id",
        "route",
        "risk_level",
        "reason_code",
        "policy_version",
        "created_at",
    }


@pytest.mark.parametrize("bad_route", ["auto", "AUTO", "BYPASS", ""])
def test_policy_decision_read_rejects_invalid_route(bad_route: str) -> None:
    with pytest.raises(ValidationError):
        _policy_decision_read(route=bad_route)


@pytest.mark.parametrize("bad_risk", ["low", "Critical", ""])
def test_policy_decision_read_rejects_invalid_risk_level(bad_risk: str) -> None:
    with pytest.raises(ValidationError):
        _policy_decision_read(risk_level=bad_risk)


def test_policy_decision_read_forbids_extra_fields() -> None:
    with pytest.raises(ValidationError):
        _policy_decision_read(execution_status="EXECUTED")


# --- RunRecommendationResponse ---------------------------------------------


def test_run_recommendation_response_nests_pair_correctly() -> None:
    rec = _recommendation_read()
    pol = _policy_decision_read()
    body = RunRecommendationResponse(recommendation=rec, policy_decision=pol)
    assert body.recommendation is rec
    assert body.policy_decision is pol
    assert body.audit_event_name == "recommendation.run"


def test_run_recommendation_response_audit_event_name_is_locked() -> None:
    rec = _recommendation_read()
    pol = _policy_decision_read()
    with pytest.raises(ValidationError):
        RunRecommendationResponse(
            recommendation=rec,
            policy_decision=pol,
            audit_event_name="policy.decided",  # type: ignore[arg-type]
        )


def test_run_recommendation_response_forbids_extra_fields() -> None:
    rec = _recommendation_read()
    pol = _policy_decision_read()
    with pytest.raises(ValidationError):
        RunRecommendationResponse(
            recommendation=rec,
            policy_decision=pol,
            extra_blob={"foo": "bar"},  # type: ignore[call-arg]
        )


# --- Module-level boundary check (small, local to this slice) --------------


_SCHEMA_MODULE_PATH = (
    Path(__file__).resolve().parent.parent
    / "app"
    / "schemas"
    / "recommendations.py"
)


def _module_top_level(name: str) -> str:
    return name.split(".", 1)[0]


def test_module_does_not_import_research_or_l1() -> None:
    """The new schema module must not import Path B/C runtime, the
    L1 research core, the B5 BFF, or any other forbidden top-level
    package. Locked here in addition to the broader runtime-boundary
    sweep in `test_runtime_boundary.py` so this slice owns its own
    invariant.
    """

    forbidden_tops = {
        "data",
        "evaluation",
        "src",
        "scripts",
        "tools",
        "backend",  # B5 BFF; matches exactly so backend_ops is allowed.
        "action_code_mapper",
    }
    forbidden_full = {
        "data.cases",
        "src.evaluation",
        "src.action_code_mapper",
        "src.event_loop_c",
        "src.session",
    }

    tree = ast.parse(_SCHEMA_MODULE_PATH.read_text(encoding="utf-8"))
    offenders: list[tuple[int, str]] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                top = _module_top_level(alias.name)
                if top in forbidden_tops or alias.name in forbidden_full:
                    offenders.append((node.lineno, alias.name))
        elif isinstance(node, ast.ImportFrom):
            if node.level and node.level > 0:
                continue
            if node.module is None:
                continue
            top = _module_top_level(node.module)
            if top in forbidden_tops or node.module in forbidden_full:
                offenders.append((node.lineno, node.module))

    assert not offenders, (
        f"backend_ops/app/schemas/recommendations.py imports forbidden "
        f"modules: {offenders}"
    )
