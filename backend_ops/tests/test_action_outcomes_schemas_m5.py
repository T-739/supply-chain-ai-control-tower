"""M5.1a Pydantic v2 schema tests for `ActionAttemptRead` /
`ObservedOutcomeRead`.

The schemas are read-only; create/update request schemas belong to
M5.3 / M5.5. These tests lock the field shape, the Literal-bound
`action_type` / `status` vocabularies, the non-negative numeric
constraints, and the deliberate absence of an `outcome_status`
Literal (deferred to M5.5).
"""

from __future__ import annotations

from datetime import datetime, timezone

import pytest
from pydantic import ValidationError

from backend_ops.app.schemas.action_outcomes import (
    ActionAttemptRead,
    ActionAttemptStatus,
    ActionAttemptType,
    ObservedOutcomeRead,
)


# --- ActionAttemptRead -----------------------------------------------------


def _valid_action_attempt_kwargs(**overrides):
    base = {
        "id": "act_001",
        "incident_id": "inc_001",
        "action_type": "TRANSFER",
        "status": "PENDING",
        "request_payload_json": {"sku": "SKU-1"},
        "response_payload_json": None,
        "created_at": datetime(2026, 5, 4, tzinfo=timezone.utc),
        "completed_at": None,
    }
    base.update(overrides)
    return base


def test_action_attempt_read_round_trips_minimal_pending_attempt() -> None:
    obj = ActionAttemptRead(**_valid_action_attempt_kwargs())
    assert obj.action_type == "TRANSFER"
    assert obj.status == "PENDING"
    assert obj.response_payload_json is None
    assert obj.completed_at is None


def test_action_attempt_read_round_trips_completed_attempt() -> None:
    obj = ActionAttemptRead(
        **_valid_action_attempt_kwargs(
            status="EXECUTED",
            response_payload_json={"result": "ok"},
            completed_at=datetime(2026, 5, 4, 1, tzinfo=timezone.utc),
        )
    )
    assert obj.status == "EXECUTED"
    assert obj.response_payload_json == {"result": "ok"}
    assert obj.completed_at is not None


@pytest.mark.parametrize(
    "field,bad_value",
    [
        ("action_type", "BOGUS"),
        ("action_type", "APPROVE"),  # human_decisions vocab leak
        ("status", "BOGUS"),
        ("status", "OPEN"),  # incidents vocab leak
        ("status", "APPROVE"),
    ],
)
def test_action_attempt_read_rejects_invalid_literal(
    field: str, bad_value: str
) -> None:
    with pytest.raises(ValidationError):
        ActionAttemptRead(
            **_valid_action_attempt_kwargs(**{field: bad_value})
        )


def test_action_attempt_type_literal_lists_exact_vocabulary() -> None:
    # `Literal[...]` exposes its allowed values via __args__.
    assert set(ActionAttemptType.__args__) == {  # type: ignore[attr-defined]
        "EXPEDITE",
        "TRANSFER",
        "COMPENSATE",
        "NO_ACTION",
    }


def test_action_attempt_status_literal_lists_exact_vocabulary() -> None:
    assert set(ActionAttemptStatus.__args__) == {  # type: ignore[attr-defined]
        "PENDING",
        "EXECUTED",
        "FAILED",
        "CANCELLED",
    }


def test_action_attempt_read_is_frozen() -> None:
    obj = ActionAttemptRead(**_valid_action_attempt_kwargs())
    with pytest.raises(ValidationError):
        obj.status = "EXECUTED"  # type: ignore[misc]


# --- ObservedOutcomeRead ---------------------------------------------------


def _valid_observed_outcome_kwargs(**overrides):
    base = {
        "id": "out_001",
        "incident_id": "inc_001",
        "action_attempt_id": "act_001",
        "cost_actual": 12.5,
        "sla_preserved": True,
        "delay_hours": 0.0,
        "customer_impact": None,
        "outcome_status": "RESOLVED",
        "recorded_at": datetime(2026, 5, 4, 2, tzinfo=timezone.utc),
    }
    base.update(overrides)
    return base


def test_observed_outcome_read_round_trips() -> None:
    obj = ObservedOutcomeRead(**_valid_observed_outcome_kwargs())
    assert obj.cost_actual == 12.5
    assert obj.sla_preserved is True
    assert obj.delay_hours == 0.0
    # Free-form string in M5.1a — any non-empty value is allowed.
    assert obj.outcome_status == "RESOLVED"


@pytest.mark.parametrize("field", ["cost_actual", "delay_hours"])
def test_observed_outcome_read_rejects_negative_numerics(field: str) -> None:
    with pytest.raises(ValidationError):
        ObservedOutcomeRead(
            **_valid_observed_outcome_kwargs(**{field: -1.0})
        )


def test_observed_outcome_read_rejects_empty_outcome_status() -> None:
    with pytest.raises(ValidationError):
        ObservedOutcomeRead(
            **_valid_observed_outcome_kwargs(outcome_status="")
        )


def test_observed_outcome_read_outcome_status_is_not_a_literal() -> None:
    """The closed `outcome_status` vocabulary is deferred to M5.5
    endpoint validation. The schema therefore accepts any non-empty
    string in M5.1a; locking a Literal here would force a churn when
    M5.5 chooses the vocabulary.
    """
    field = ObservedOutcomeRead.model_fields["outcome_status"]
    # Pydantic v2: Literal annotations resolve to a typing._LiteralGenericAlias
    # whose origin is `typing.Literal`. A free-form `str` annotation
    # has no `__args__` of string Literal members.
    annotation = field.annotation
    assert annotation is str, (
        "outcome_status must remain a free-form `str` in M5.1a; the "
        "closed vocabulary belongs to M5.5."
    )


def test_observed_outcome_read_is_frozen() -> None:
    obj = ObservedOutcomeRead(**_valid_observed_outcome_kwargs())
    with pytest.raises(ValidationError):
        obj.cost_actual = -5.0  # type: ignore[misc]
