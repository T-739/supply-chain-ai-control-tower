"""M1.7 seed-data shape and idempotency tests.

Pure-Python — no live Postgres. Uses a fake `Session` to verify that
`seed_database(...)` upserts via `session.merge()` and returns the
expected count summary.
"""

from __future__ import annotations

import json
from typing import Any

import pytest

from backend_ops.app.models import (
    AuditLog,
    Event,
    Incident,
    Organization,
    Role,
    User,
)
from backend_ops.app.seed.demo_seed import (
    DEMO_ORGANIZATION,
    DEMO_ROLES,
    DEMO_STOCKOUT_INCIDENTS,
    DEMO_USERS,
    SeedObjects,
    build_seed_objects,
    seed_database,
)

# ADR-005 fixed identity set.
ADR_005_EMAILS = {
    "ops_manager@example.com",
    "approver@example.com",
    "admin@example.com",
}
ADR_005_ROLE_NAMES = {"OPS_MANAGER", "APPROVER", "ADMIN"}


# ---------------------------------------------------------------------------
# Identity shape
# ---------------------------------------------------------------------------


def test_exactly_one_demo_organization() -> None:
    assert isinstance(DEMO_ORGANIZATION, dict)
    assert DEMO_ORGANIZATION["id"] == "org_demo_control_tower"


def test_demo_roles_match_adr_005() -> None:
    assert {r["name"] for r in DEMO_ROLES} == ADR_005_ROLE_NAMES
    role_ids = [r["id"] for r in DEMO_ROLES]
    assert len(role_ids) == 3
    assert len(set(role_ids)) == 3


def test_demo_users_match_adr_005_emails_and_roles() -> None:
    by_email = {u["email"]: u for u in DEMO_USERS}
    assert set(by_email) == ADR_005_EMAILS
    assert by_email["ops_manager@example.com"]["role_id"] == "role_ops_manager"
    assert by_email["approver@example.com"]["role_id"] == "role_approver"
    assert by_email["admin@example.com"]["role_id"] == "role_admin"
    for user in DEMO_USERS:
        assert user["organization_id"] == DEMO_ORGANIZATION["id"]


# ---------------------------------------------------------------------------
# Stockout incidents (ADR-007)
# ---------------------------------------------------------------------------


def test_stockout_incident_count_in_5_to_10() -> None:
    assert 5 <= len(DEMO_STOCKOUT_INCIDENTS) <= 10


def test_all_seeded_incidents_are_stockouts_with_initial_event() -> None:
    for inc in DEMO_STOCKOUT_INCIDENTS:
        assert "initial_event" in inc, (
            f"incident {inc['id']} missing initial_event"
        )
        assert inc["initial_event"]["event_type"] == "stockout.detected"


def test_severities_cover_low_medium_high() -> None:
    sev = {inc["severity"] for inc in DEMO_STOCKOUT_INCIDENTS}
    assert {"LOW", "MEDIUM", "HIGH"} <= sev


def test_at_least_one_high_severity_with_sla_deadline() -> None:
    high_with_sla = [
        inc for inc in DEMO_STOCKOUT_INCIDENTS
        if inc["severity"] == "HIGH" and inc["sla_deadline_at"] is not None
    ]
    assert high_with_sla, (
        "ADR-007 demo expects at least one HIGH-severity stockout with "
        "a non-null SLA deadline"
    )


def test_exactly_one_full_walkthrough_incident() -> None:
    walkthroughs = [
        inc for inc in DEMO_STOCKOUT_INCIDENTS
        if inc.get("is_full_walkthrough")
    ]
    assert len(walkthroughs) == 1
    assert "walkthrough" in walkthroughs[0]["id"].lower()


def test_event_source_types_are_within_rfc_enum() -> None:
    allowed = {"CSV", "WEBHOOK", "MANUAL", "MOCK_CONNECTOR"}
    for inc in DEMO_STOCKOUT_INCIDENTS:
        assert inc["initial_event"]["source_type"] in allowed


def test_incident_statuses_are_within_rfc_enum() -> None:
    allowed = {"OPEN", "WAITING_HUMAN", "ACTION_SUBMITTED", "RESOLVED", "CLOSED"}
    for inc in DEMO_STOCKOUT_INCIDENTS:
        assert inc["status"] in allowed


def test_payload_is_synthetic_and_does_not_reference_l1() -> None:
    forbidden_fragments = (
        "data/cases",
        "evaluation.py",
        "action_code_mapper",
        "M01.json",
        "M02.json",
    )
    for inc in DEMO_STOCKOUT_INCIDENTS:
        payload_text = json.dumps(inc["initial_event"]["payload_json"])
        for fragment in forbidden_fragments:
            assert fragment not in payload_text, (
                f"incident {inc['id']} payload references L1 artefact "
                f"{fragment!r}"
            )


def test_payload_includes_minimum_synthetic_stockout_fields() -> None:
    required = {
        "sku",
        "requested_quantity",
        "available_quantity",
        "warehouse_id",
        "customer_zone",
        "order_id",
        "sla_hours_remaining",
    }
    for inc in DEMO_STOCKOUT_INCIDENTS:
        keys = set(inc["initial_event"]["payload_json"].keys())
        assert required <= keys, (
            f"incident {inc['id']} payload missing fields: {required - keys}"
        )


# ---------------------------------------------------------------------------
# build_seed_objects: SQLAlchemy instances + audit / event coverage
# ---------------------------------------------------------------------------


def test_build_seed_objects_returns_sqlalchemy_instances() -> None:
    objects = build_seed_objects()
    assert isinstance(objects, SeedObjects)
    assert isinstance(objects.organization, Organization)
    assert all(isinstance(r, Role) for r in objects.roles)
    assert all(isinstance(u, User) for u in objects.users)
    assert all(isinstance(i, Incident) for i in objects.incidents)
    assert all(isinstance(e, Event) for e in objects.events)
    assert all(isinstance(a, AuditLog) for a in objects.audit_logs)


def test_each_incident_has_at_least_one_event_and_one_audit_row() -> None:
    objects = build_seed_objects()
    incident_ids = {i.id for i in objects.incidents}

    events_by_incident: dict[str, list[Event]] = {iid: [] for iid in incident_ids}
    for ev in objects.events:
        events_by_incident.setdefault(ev.incident_id, []).append(ev)

    audits_by_incident: dict[str, list[AuditLog]] = {iid: [] for iid in incident_ids}
    for au in objects.audit_logs:
        audits_by_incident.setdefault(au.incident_id, []).append(au)

    for iid in incident_ids:
        assert events_by_incident[iid], f"incident {iid} has no event"
        assert audits_by_incident[iid], f"incident {iid} has no audit row"


def test_seed_audit_rows_are_system_seed_demo() -> None:
    objects = build_seed_objects()
    for au in objects.audit_logs:
        assert au.actor_type == "SYSTEM"
        assert au.actor_id == "seed_demo"
        assert au.event_name == "incident.seeded"
        assert au.before_json is None
        assert isinstance(au.after_json, dict)


# ---------------------------------------------------------------------------
# Determinism
# ---------------------------------------------------------------------------


def _ids(objects: SeedObjects) -> dict[str, list[str]]:
    return {
        "organization": [objects.organization.id],
        "roles": [r.id for r in objects.roles],
        "users": [u.id for u in objects.users],
        "incidents": [i.id for i in objects.incidents],
        "events": [e.id for e in objects.events],
        "audit_logs": [a.id for a in objects.audit_logs],
    }


def test_deterministic_ids_are_unique_across_groups() -> None:
    objects = build_seed_objects()
    every = (
        _ids(objects)["organization"]
        + _ids(objects)["roles"]
        + _ids(objects)["users"]
        + _ids(objects)["incidents"]
        + _ids(objects)["events"]
        + _ids(objects)["audit_logs"]
    )
    assert len(every) == len(set(every)), (
        "deterministic IDs must be globally unique across the seed set"
    )


def test_repeated_build_seed_objects_returns_same_ids() -> None:
    first = _ids(build_seed_objects())
    second = _ids(build_seed_objects())
    assert first == second


def test_repeated_build_seed_objects_returns_same_field_values() -> None:
    a = build_seed_objects()
    b = build_seed_objects()

    def _user_tuple(u: User) -> tuple[Any, ...]:
        return (u.id, u.email, u.role_id, u.organization_id, u.created_at)

    def _incident_tuple(i: Incident) -> tuple[Any, ...]:
        return (
            i.id, i.title, i.severity, i.status, i.organization_id,
            i.incident_type, i.created_at, i.updated_at, i.sla_deadline_at,
        )

    assert [_user_tuple(u) for u in a.users] == [_user_tuple(u) for u in b.users]
    assert [_incident_tuple(i) for i in a.incidents] == [
        _incident_tuple(i) for i in b.incidents
    ]


# ---------------------------------------------------------------------------
# seed_database: fake-session merge contract
# ---------------------------------------------------------------------------


class _FakeSession:
    def __init__(self) -> None:
        self.merged: list[Any] = []
        self.flush_calls: int = 0

    def merge(self, obj: Any) -> Any:
        self.merged.append(obj)
        return obj

    def flush(self) -> None:
        self.flush_calls += 1


def test_seed_database_returns_expected_summary() -> None:
    session = _FakeSession()
    summary = seed_database(session)
    assert summary == {
        "organizations": 1,
        "roles": len(DEMO_ROLES),
        "users": len(DEMO_USERS),
        "incidents": len(DEMO_STOCKOUT_INCIDENTS),
        "events": len(DEMO_STOCKOUT_INCIDENTS),
        "audit_logs": len(DEMO_STOCKOUT_INCIDENTS),
    }


def test_seed_database_uses_merge_for_every_object() -> None:
    session = _FakeSession()
    seed_database(session)
    expected = (
        1
        + len(DEMO_ROLES)
        + len(DEMO_USERS)
        + len(DEMO_STOCKOUT_INCIDENTS) * 3  # incident + event + audit
    )
    assert len(session.merged) == expected
    assert session.flush_calls >= 1


@pytest.mark.parametrize(
    "model_cls,name",
    [
        (Organization, "organizations"),
        (Role, "roles"),
        (User, "users"),
        (Incident, "incidents"),
        (Event, "events"),
        (AuditLog, "audit_logs"),
    ],
)
def test_seed_database_merges_each_model_class(
    model_cls: type, name: str
) -> None:
    session = _FakeSession()
    seed_database(session)
    by_class = [obj for obj in session.merged if isinstance(obj, model_cls)]
    assert by_class, f"seed_database did not merge any {name}"


def test_seed_database_writes_parents_before_children() -> None:
    session = _FakeSession()
    seed_database(session)
    first_event_idx = next(
        i for i, obj in enumerate(session.merged) if isinstance(obj, Event)
    )
    first_audit_idx = next(
        i for i, obj in enumerate(session.merged) if isinstance(obj, AuditLog)
    )
    last_incident_idx = max(
        i for i, obj in enumerate(session.merged) if isinstance(obj, Incident)
    )
    last_user_idx = max(
        i for i, obj in enumerate(session.merged) if isinstance(obj, User)
    )
    last_org_idx = max(
        i for i, obj in enumerate(session.merged)
        if isinstance(obj, Organization)
    )
    last_role_idx = max(
        i for i, obj in enumerate(session.merged) if isinstance(obj, Role)
    )

    # Org first, then roles, then users, then incidents, then events/audit.
    assert last_org_idx < last_role_idx < last_user_idx < last_incident_idx
    assert last_incident_idx < first_event_idx
    assert last_incident_idx < first_audit_idx
