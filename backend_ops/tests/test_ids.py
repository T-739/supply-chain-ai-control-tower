"""Tests for the ID generator helper.

Confirms:
- `generate_id` rejects empty prefixes.
- The convenience helpers produce strings with the documented
  prefixes and a hex tail (so logs / audit rows are scannable).
- Two consecutive calls produce different IDs (collisions are
  practically impossible for UUID4).
"""

from __future__ import annotations

import re

import pytest

from backend_ops.app.core import ids


def test_generate_id_rejects_empty_prefix() -> None:
    with pytest.raises(ValueError, match="prefix"):
        ids.generate_id("")


def test_generate_incident_id_shape() -> None:
    value = ids.generate_incident_id()
    assert re.fullmatch(r"inc_[0-9a-f]{32}", value), value


def test_generate_event_id_shape() -> None:
    value = ids.generate_event_id()
    assert re.fullmatch(r"evt_[0-9a-f]{32}", value), value


def test_generate_audit_log_id_shape() -> None:
    value = ids.generate_audit_log_id()
    assert re.fullmatch(r"aud_[0-9a-f]{32}", value), value


def test_generate_recommendation_id_shape() -> None:
    value = ids.generate_recommendation_id()
    assert re.fullmatch(r"rec_[0-9a-f]{32}", value), value


def test_generate_policy_decision_id_shape() -> None:
    value = ids.generate_policy_decision_id()
    assert re.fullmatch(r"pdec_[0-9a-f]{32}", value), value


def test_consecutive_ids_differ() -> None:
    assert ids.generate_incident_id() != ids.generate_incident_id()
    assert ids.generate_event_id() != ids.generate_event_id()
    assert ids.generate_audit_log_id() != ids.generate_audit_log_id()
    assert (
        ids.generate_recommendation_id() != ids.generate_recommendation_id()
    )
    assert (
        ids.generate_policy_decision_id()
        != ids.generate_policy_decision_id()
    )
