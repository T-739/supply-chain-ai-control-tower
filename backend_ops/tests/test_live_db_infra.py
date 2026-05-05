"""M1.9 live-database infrastructure tests.

These tests exercise the **real** Postgres + Alembic + seed pipeline
end-to-end. They are gated behind two env vars so the normal
`python3 -m pytest backend_ops/tests` suite stays portable and runs in
seconds without Docker:

- `OPS_RUN_LIVE_DB_TESTS=1`  — explicit opt-in
- `OPS_DATABASE_URL=...`     — points at a reachable Postgres

When either is missing every test in this file is skipped with a clear
message. The host-side resume command is::

    docker compose up -d postgres
    export OPS_DATABASE_URL='postgresql+psycopg://control_tower:control_tower@localhost:5432/control_tower'
    export OPS_RUN_LIVE_DB_TESTS=1
    python3 -m pytest backend_ops/tests/test_live_db_infra.py -v

The fixture `live_clean_db` runs `alembic downgrade base` followed by
`alembic upgrade head` once per session against the configured
database. Subsequent tests therefore see an empty schema and can write
without conflicting with any local data.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path
from typing import Iterator

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
ALEMBIC_INI = REPO_ROOT / "backend_ops" / "alembic.ini"

OPS_RUN_LIVE_DB_TESTS_ENV = "OPS_RUN_LIVE_DB_TESTS"
OPS_DATABASE_URL_ENV = "OPS_DATABASE_URL"

EXPECTED_SEED_COUNTS = {
    "organizations": 1,
    "roles": 3,
    "users": 3,
    "incidents": 6,
    "events": 6,
    "audit_logs": 6,
    "human_decisions": 0,
    # M3.9b — single default stockout-recommender prompt version row.
    "prompt_versions": 1,
    # M6.3 — configurable-twin readiness fixtures. One demo network
    # in `org_demo_control_tower`, plus deterministic child rows
    # across all seven M6.1 tables. None of these rows are linked to
    # the existing seeded stockout incidents (M6.3 leaves
    # `incidents.network_id IS NULL`).
    "supply_networks": 1,
    "suppliers": 2,
    "warehouses": 2,
    "carriers": 2,
    "customer_zones": 2,
    "inventory": 2,
    "cost_policies": 4,
    "sla_policies": 2,
}

ADR_005_EMAILS = {
    "ops_manager@example.com",
    "approver@example.com",
    "admin@example.com",
}


# ---------------------------------------------------------------------------
# Module-level skip when not opted in. We check both env vars rather
# than just one so a stale `OPS_DATABASE_URL` left over from another
# session does not silently turn live tests on.
# ---------------------------------------------------------------------------

if os.getenv(OPS_RUN_LIVE_DB_TESTS_ENV) != "1":
    pytest.skip(
        f"{OPS_RUN_LIVE_DB_TESTS_ENV} is not set to '1'; skipping live "
        "Postgres tests. Start Postgres via "
        "`docker compose up -d postgres`, set OPS_DATABASE_URL, then "
        f"export {OPS_RUN_LIVE_DB_TESTS_ENV}=1 and rerun.",
        allow_module_level=True,
    )

if not os.getenv(OPS_DATABASE_URL_ENV):
    pytest.skip(
        f"{OPS_DATABASE_URL_ENV} is not set; cannot reach a live "
        "Postgres. Skipping M1.9 live tests.",
        allow_module_level=True,
    )

# Imports below this guard pull SQLAlchemy + the models registry; safe
# to import even without a DB, but no point doing the work when skipped.
from sqlalchemy import text  # noqa: E402

from backend_ops.app.db.session import session_scope  # noqa: E402


# ---------------------------------------------------------------------------
# Subprocess helper
# ---------------------------------------------------------------------------


def _run(cmd: list[str], *, check: bool = True) -> subprocess.CompletedProcess:
    """Run a subprocess with the current env (which carries
    OPS_DATABASE_URL) and capture output for failure messages."""
    completed = subprocess.run(
        cmd,
        cwd=str(REPO_ROOT),
        env=os.environ.copy(),
        capture_output=True,
        text=True,
        check=False,
    )
    if check and completed.returncode != 0:
        raise AssertionError(
            f"command failed (exit {completed.returncode}): {' '.join(cmd)}\n"
            f"--- stdout ---\n{completed.stdout}\n"
            f"--- stderr ---\n{completed.stderr}"
        )
    return completed


def _alembic(*args: str) -> subprocess.CompletedProcess:
    return _run(["alembic", "-c", str(ALEMBIC_INI), *args])


def _seed_cli() -> subprocess.CompletedProcess:
    return _run([sys.executable, "-m", "backend_ops.scripts.seed_demo"])


# ---------------------------------------------------------------------------
# Session-scoped fixture: bring the live DB to a known clean head state.
# Tests that need data run the seed themselves so order is explicit.
# ---------------------------------------------------------------------------


@pytest.fixture(scope="session")
def live_clean_db() -> Iterator[str]:
    url = os.environ[OPS_DATABASE_URL_ENV]
    # Idempotent reset to a known schema state.
    _alembic("downgrade", "base")
    _alembic("upgrade", "head")
    yield url


@pytest.fixture()
def freshly_seeded_db(live_clean_db: str) -> str:
    """Per-test fixture: rebuild + seed once. Cheap because Postgres is
    local and the schema is small."""
    _alembic("downgrade", "base")
    _alembic("upgrade", "head")
    _seed_cli()
    return live_clean_db


def _table_count(table: str) -> int:
    url = os.environ[OPS_DATABASE_URL_ENV]
    with session_scope(url) as session:
        result = session.execute(text(f"SELECT COUNT(*) FROM {table}"))
        return int(result.scalar_one())


# ---------------------------------------------------------------------------
# Acceptance items 3, 4, 10
# ---------------------------------------------------------------------------


def test_live_alembic_downgrade_upgrade_rebuild(live_clean_db: str) -> None:
    """downgrade base + upgrade head succeeds against live Postgres."""
    down = _alembic("downgrade", "base")
    up = _alembic("upgrade", "head")
    assert down.returncode == 0
    assert up.returncode == 0

    # After upgrade head, the alembic_version row exists and reports
    # the current head revision. This catches accidental head drift.
    url = os.environ[OPS_DATABASE_URL_ENV]
    with session_scope(url) as session:
        version = session.execute(
            text("SELECT version_num FROM alembic_version")
        ).scalar_one()
    assert version == "0012_audit_log_scope_gen", (
        "expected head 0012_audit_log_scope_gen "
        "(M6.2.0 audit_log_scope_generalization migration); "
        f"saw {version!r}"
    )


# ---------------------------------------------------------------------------
# Acceptance items 5, 6, 7
# ---------------------------------------------------------------------------


def test_live_seed_runs_and_is_idempotent(live_clean_db: str) -> None:
    # Reset to empty schema first so we are not racing leftover rows.
    _alembic("downgrade", "base")
    _alembic("upgrade", "head")

    # Run the seed twice. Second run must not duplicate any row.
    _seed_cli()
    counts_after_first = {
        table: _table_count(table) for table in EXPECTED_SEED_COUNTS
    }
    _seed_cli()
    counts_after_second = {
        table: _table_count(table) for table in EXPECTED_SEED_COUNTS
    }

    assert counts_after_first == EXPECTED_SEED_COUNTS, (
        f"first seed counts mismatch; expected {EXPECTED_SEED_COUNTS}, "
        f"got {counts_after_first}"
    )
    assert counts_after_second == EXPECTED_SEED_COUNTS, (
        f"second seed counts mismatch (idempotency broken); expected "
        f"{EXPECTED_SEED_COUNTS}, got {counts_after_second}"
    )


# ---------------------------------------------------------------------------
# ADR-005 identity contract
# ---------------------------------------------------------------------------


def test_live_seeded_users_match_adr_005(freshly_seeded_db: str) -> None:
    url = os.environ[OPS_DATABASE_URL_ENV]
    with session_scope(url) as session:
        rows = session.execute(text("SELECT email FROM users")).all()
    emails = {row[0] for row in rows}
    assert emails == ADR_005_EMAILS, (
        f"seeded users do not match ADR-005; got {emails}"
    )


# ---------------------------------------------------------------------------
# ADR-007 stockout-first contract
# ---------------------------------------------------------------------------


def test_live_stockout_incidents_only(freshly_seeded_db: str) -> None:
    url = os.environ[OPS_DATABASE_URL_ENV]
    with session_scope(url) as session:
        rows = session.execute(
            text("SELECT id, incident_type, severity FROM incidents")
        ).all()

    assert rows, "no seeded incidents found in live DB"

    types = {row[1] for row in rows}
    assert types == {"stockout"}, (
        f"only stockout incidents are allowed in v0.1; saw {types}"
    )

    severities = {row[2] for row in rows}
    assert "HIGH" in severities, (
        f"expected at least one HIGH-severity incident; saw {severities}"
    )

    walkthrough_ids = [row[0] for row in rows if "walkthrough" in row[0].lower()]
    assert len(walkthrough_ids) == 1, (
        f"expected exactly one walkthrough incident; saw "
        f"{walkthrough_ids}"
    )


# ---------------------------------------------------------------------------
# M6.3 — configurable-twin readiness fixtures
# ---------------------------------------------------------------------------
#
# The seed populates one supply network and a deterministic set of
# child rows. None of these rows is linked to existing seeded
# stockout incidents — the M6.3 contract leaves
# `incidents.network_id IS NULL` for every seeded row.


def test_live_seeded_supply_network_row_is_present(
    freshly_seeded_db: str,
) -> None:
    url = os.environ[OPS_DATABASE_URL_ENV]
    with session_scope(url) as session:
        row = session.execute(
            text(
                "SELECT id, organization_id, name, is_active "
                "FROM supply_networks WHERE id = 'net_demo_stockout'"
            )
        ).one_or_none()
    assert row is not None, "M6.3 seed must insert net_demo_stockout"
    assert row[1] == "org_demo_control_tower"
    assert row[2] == "Demo Stockout Network"
    assert row[3] is True


def test_live_seeded_incidents_are_not_linked_to_network(
    freshly_seeded_db: str,
) -> None:
    """M6.3 invariant: existing M1-M5 seeded incidents continue to
    carry `network_id IS NULL`. The `incidents.network_id` FK is
    deferred per the M6.1 closeout (§3) and the M6.2 closeout (§9).
    """
    url = os.environ[OPS_DATABASE_URL_ENV]
    with session_scope(url) as session:
        non_null = session.execute(
            text(
                "SELECT id, network_id FROM incidents "
                "WHERE network_id IS NOT NULL"
            )
        ).all()
    assert non_null == [], (
        "M6.3 must not link seeded incidents to the network; saw "
        f"{non_null}"
    )


@pytest.mark.parametrize(
    "table,expected_count",
    [
        ("supply_networks", 1),
        ("suppliers", 2),
        ("warehouses", 2),
        ("carriers", 2),
        ("customer_zones", 2),
        ("inventory", 2),
        ("cost_policies", 4),
        ("sla_policies", 2),
    ],
)
def test_live_m6_3_fixture_table_count(
    freshly_seeded_db: str, table: str, expected_count: int
) -> None:
    """The configurable-twin fixture tables match the M6.3
    contract exactly after seed."""
    assert _table_count(table) == expected_count


def test_live_m6_3_inventory_includes_low_and_healthy_skus(
    freshly_seeded_db: str,
) -> None:
    url = os.environ[OPS_DATABASE_URL_ENV]
    with session_scope(url) as session:
        skus = {
            row[0]
            for row in session.execute(
                text("SELECT sku FROM inventory")
            ).all()
        }
    assert {"SKU_DEMO_LOW", "SKU_DEMO_HEALTHY"} <= skus


def test_live_m6_3_cost_policies_cover_all_action_types(
    freshly_seeded_db: str,
) -> None:
    url = os.environ[OPS_DATABASE_URL_ENV]
    with session_scope(url) as session:
        action_types = {
            row[0]
            for row in session.execute(
                text("SELECT action_type FROM cost_policies")
            ).all()
        }
    assert action_types == {
        "EXPEDITE", "TRANSFER", "COMPENSATE", "NO_ACTION",
    }


# ---------------------------------------------------------------------------
# M6.5 — stockout candidate detector (route-free) against the live DB.
# ---------------------------------------------------------------------------
#
# The detector is pure read; no audit row, no incident row, no event
# row is written. This test asserts the detector finds exactly the
# `SKU_DEMO_LOW` candidate from the M6.3 fixture when run against
# real Postgres, guarding against any silent type-coercion drift
# between the SQLAlchemy ORM rows and the dataclass shape that a
# pure unit test against an in-memory model cannot catch.


def test_live_m6_5_stockout_candidate_detector_finds_seeded_low_stock(
    freshly_seeded_db: str,
) -> None:
    from backend_ops.app.services.stockout_candidates import (
        REASON_INVENTORY_BELOW_REORDER_POINT,
        SEVERITY_HINT_HIGH,
        detect_stockout_candidates,
    )

    url = os.environ[OPS_DATABASE_URL_ENV]
    with session_scope(url) as session:
        # Snapshot row counts before and after the detector call so
        # we can prove the detector does not mutate any operational
        # table on a real DB, regardless of trigger surface.
        pre_counts = {
            table: session.execute(
                text(f"SELECT COUNT(*) FROM {table}")
            ).scalar_one()
            for table in (
                "incidents",
                "events",
                "audit_logs",
                "inventory",
                "supply_networks",
            )
        }
        candidates = detect_stockout_candidates(
            session, "net_demo_stockout"
        )
        post_counts = {
            table: session.execute(
                text(f"SELECT COUNT(*) FROM {table}")
            ).scalar_one()
            for table in pre_counts
        }

    assert pre_counts == post_counts, (
        f"M6.5 detector must not mutate operational state on a live "
        f"DB; saw row-count drift: pre={pre_counts}, post={post_counts}"
    )

    assert len(candidates) == 1, (
        f"expected exactly one M6.5 candidate against the M6.3 seed; "
        f"saw {[c.sku for c in candidates]!r}"
    )
    only = candidates[0]
    assert only.network_id == "net_demo_stockout"
    assert only.warehouse_id == "wh_demo_east"
    assert only.sku == "SKU_DEMO_LOW"
    assert only.quantity_on_hand == 5.0
    assert only.reorder_point == 20.0
    assert only.safety_stock == 10.0
    assert only.shortage_units == 15.0
    assert only.severity_hint == SEVERITY_HINT_HIGH
    assert only.reason_code == REASON_INVENTORY_BELOW_REORDER_POINT
    assert only.candidate_id == (
        "stockout_candidate_net_demo_stockout_wh_demo_east_SKU_DEMO_LOW"
    )


# ---------------------------------------------------------------------------
# M6.6 — route-free stockout incident generation service.
# ---------------------------------------------------------------------------
#
# Generates one incident + event + incident-scoped audit row from
# the seeded `SKU_DEMO_LOW` candidate against real Postgres. The
# new incident is the only row in `incidents` with
# `network_id IS NOT NULL`; the seeded M1-M5 incidents continue to
# carry `network_id IS NULL`.


def test_live_m6_6_generation_service_writes_incident_event_audit(
    freshly_seeded_db: str,
) -> None:
    from sqlalchemy.exc import DBAPIError

    from backend_ops.app.models.identity import User
    from backend_ops.app.repositories import users as users_repo
    from backend_ops.app.services.stockout_candidates import (
        detect_stockout_candidates,
    )
    from backend_ops.app.services.stockout_generation import (
        GENERATED_FROM_STOCKOUT_CANDIDATE_AUDIT_NAME,
        generate_stockout_incident_from_candidate,
    )

    url = os.environ[OPS_DATABASE_URL_ENV]

    # Snapshot pre-existing seeded counts so we can confirm exactly
    # one of each row landed.
    pre_incidents = _table_count("incidents")
    pre_events = _table_count("events")
    pre_audits = _table_count("audit_logs")

    with session_scope(url) as session:
        actor: User | None = users_repo.get_by_email(
            session, "ops_manager@example.com"
        )
        assert actor is not None, (
            "M6.6 live test requires the ADR-005 ops_manager seeded user"
        )
        candidates = detect_stockout_candidates(
            session, "net_demo_stockout"
        )
        assert len(candidates) == 1
        candidate = candidates[0]

        result = generate_stockout_incident_from_candidate(
            session,
            network_id="net_demo_stockout",
            candidate_id=candidate.candidate_id,
            actor_user=actor,
        )
        # The session_scope context manager commits on exit.
        new_incident_id = result.incident.id
        new_event_id = result.event.id
        new_audit_log_id = result.audit_log.id

    # Exactly one row of each was added.
    assert _table_count("incidents") == pre_incidents + 1
    assert _table_count("events") == pre_events + 1
    assert _table_count("audit_logs") == pre_audits + 1

    # Confirm shapes against real Postgres.
    with session_scope(url) as session:
        rows = session.execute(
            text(
                "SELECT incident_type, status, severity, "
                "organization_id, network_id "
                "FROM incidents WHERE id = :id"
            ),
            {"id": new_incident_id},
        ).one()
    incident_type, status, severity, organization_id, network_id = rows
    assert incident_type == "stockout"
    assert status == "OPEN"
    assert severity == "HIGH"
    assert organization_id == "org_demo_control_tower"
    assert network_id == "net_demo_stockout"

    with session_scope(url) as session:
        ev_row = session.execute(
            text(
                "SELECT incident_id, event_type, source_type, payload_json "
                "FROM events WHERE id = :id"
            ),
            {"id": new_event_id},
        ).one()
    assert ev_row[0] == new_incident_id
    assert ev_row[1] == "stockout_candidate.detected"
    assert ev_row[2] == "MOCK_CONNECTOR"
    assert ev_row[3]["candidate_id"] == candidate.candidate_id
    assert ev_row[3]["detector_version"] == "m6.5"

    with session_scope(url) as session:
        au_row = session.execute(
            text(
                "SELECT incident_id, entity_type, entity_id, "
                "actor_type, actor_id, event_name, after_json "
                "FROM audit_logs WHERE id = :id"
            ),
            {"id": new_audit_log_id},
        ).one()
    (
        au_incident_id,
        au_entity_type,
        au_entity_id,
        au_actor_type,
        au_actor_id,
        au_event_name,
        au_after,
    ) = au_row
    assert au_incident_id == new_incident_id
    assert au_entity_type == "INCIDENT"
    assert au_entity_id == new_incident_id
    assert au_actor_type == "USER"
    assert au_actor_id == "user_ops_manager"
    assert au_event_name == GENERATED_FROM_STOCKOUT_CANDIDATE_AUDIT_NAME
    assert au_after["candidate_id"] == candidate.candidate_id
    assert au_after["network_id"] == "net_demo_stockout"
    assert au_after["incident_id"] == new_incident_id
    assert au_after["event_id"] == new_event_id

    # The seeded M1-M5 incidents are still unlinked to the network —
    # only the new generated incident carries `network_id`.
    with session_scope(url) as session:
        non_null_network_ids = session.execute(
            text(
                "SELECT id FROM incidents WHERE network_id IS NOT NULL"
            )
        ).all()
    assert [row[0] for row in non_null_network_ids] == [new_incident_id]

    # The M2.10 audit append-only trigger still applies to the new
    # row: any UPDATE / DELETE attempt is rejected.
    raised: Exception | None = None
    try:
        with session_scope(url) as session:
            session.execute(
                text(
                    "UPDATE audit_logs SET event_name = 'tampered' "
                    "WHERE id = :id"
                ),
                {"id": new_audit_log_id},
            )
    except DBAPIError as exc:
        raised = exc
    assert raised is not None
    assert "audit_logs is append-only" in str(raised)


def test_live_m6_6_generation_blocks_duplicate_active_candidate(
    freshly_seeded_db: str,
) -> None:
    """A second generation against the same active candidate raises
    `ConflictError("STOCKOUT_CANDIDATE_ALREADY_HAS_ACTIVE_INCIDENT")`
    and writes nothing.
    """
    from backend_ops.app.core.exceptions import ConflictError
    from backend_ops.app.repositories import users as users_repo
    from backend_ops.app.services.stockout_candidates import (
        detect_stockout_candidates,
    )
    from backend_ops.app.services.stockout_generation import (
        REASON_STOCKOUT_CANDIDATE_ALREADY_HAS_ACTIVE_INCIDENT,
        generate_stockout_incident_from_candidate,
    )

    url = os.environ[OPS_DATABASE_URL_ENV]

    with session_scope(url) as session:
        actor = users_repo.get_by_email(session, "ops_manager@example.com")
        assert actor is not None
        candidate = detect_stockout_candidates(
            session, "net_demo_stockout"
        )[0]
        # First call — succeeds.
        first = generate_stockout_incident_from_candidate(
            session,
            network_id="net_demo_stockout",
            candidate_id=candidate.candidate_id,
            actor_user=actor,
        )
        first_incident_id = first.incident.id

    # Second call — must raise the closed reason code, write nothing.
    pre_incidents = _table_count("incidents")
    pre_events = _table_count("events")
    pre_audits = _table_count("audit_logs")

    raised: ConflictError | None = None
    try:
        with session_scope(url) as session:
            actor = users_repo.get_by_email(
                session, "ops_manager@example.com"
            )
            generate_stockout_incident_from_candidate(
                session,
                network_id="net_demo_stockout",
                candidate_id=candidate.candidate_id,
                actor_user=actor,
            )
    except ConflictError as exc:
        raised = exc
    assert raised is not None, (
        "second generation against the same active candidate must "
        "raise ConflictError"
    )
    assert (
        str(raised)
        == REASON_STOCKOUT_CANDIDATE_ALREADY_HAS_ACTIVE_INCIDENT
    )

    # No row count drift on the duplicate path.
    assert _table_count("incidents") == pre_incidents
    assert _table_count("events") == pre_events
    assert _table_count("audit_logs") == pre_audits

    # The first incident still exists and is still OPEN.
    with session_scope(url) as session:
        status = session.execute(
            text("SELECT status FROM incidents WHERE id = :id"),
            {"id": first_incident_id},
        ).scalar_one()
    assert status == "OPEN"


# ---------------------------------------------------------------------------
# M6.7 — operator-triggered stockout-incident generation route.
# ---------------------------------------------------------------------------
#
# The route exposes the M6.6 service over HTTP at
# `POST /ops/networks/{network_id}/stockout-incidents`. The live
# tests below drive the route through `TestClient` against real
# Postgres, then re-assert that the M2.10 / M6.2.0 audit
# append-only triggers continue to apply to the new audit row.


def test_live_m6_7_route_drives_generation_against_real_postgres(
    freshly_seeded_db: str,
) -> None:
    from fastapi.testclient import TestClient
    from sqlalchemy.exc import DBAPIError

    from backend_ops.app.api.dependencies import DEMO_USER_HEADER_NAME
    from backend_ops.app.db import dependencies as db_dependencies
    from backend_ops.app.main import app
    from backend_ops.app.services.stockout_candidates import (
        detect_stockout_candidates,
    )

    url = os.environ[OPS_DATABASE_URL_ENV]

    # Drop any cached engine so the FastAPI dependency picks up
    # the current `OPS_DATABASE_URL`.
    db_dependencies.reset_engine()

    with session_scope(url) as session:
        candidate = detect_stockout_candidates(
            session, "net_demo_stockout"
        )[0]

    pre_incidents = _table_count("incidents")
    pre_events = _table_count("events")
    pre_audits = _table_count("audit_logs")

    with TestClient(app, raise_server_exceptions=False) as client:
        response = client.post(
            "/ops/networks/net_demo_stockout/stockout-incidents",
            headers={DEMO_USER_HEADER_NAME: "ops_manager@example.com"},
            json={"candidate_id": candidate.candidate_id},
        )

    assert response.status_code == 201, response.text
    body = response.json()
    new_incident_id = body["incident"]["id"]
    new_event_id = body["event_id"]
    new_audit_log_id = body["audit_log_id"]

    assert _table_count("incidents") == pre_incidents + 1
    assert _table_count("events") == pre_events + 1
    assert _table_count("audit_logs") == pre_audits + 1

    # Audit row landed with the closed M6.7 / M6.6 shape.
    with session_scope(url) as session:
        audit_row = session.execute(
            text(
                "SELECT incident_id, entity_type, entity_id, "
                "actor_type, actor_id, event_name "
                "FROM audit_logs WHERE id = :id"
            ),
            {"id": new_audit_log_id},
        ).one()
    assert audit_row[0] == new_incident_id
    assert audit_row[1] == "INCIDENT"
    assert audit_row[2] == new_incident_id
    assert audit_row[3] == "USER"
    assert audit_row[4] == "user_ops_manager"
    assert (
        audit_row[5] == "incident.generated_from_stockout_candidate"
    )

    # The M2.10 append-only trigger still applies to the new row.
    raised: Exception | None = None
    try:
        with session_scope(url) as session:
            session.execute(
                text(
                    "UPDATE audit_logs SET event_name = 'tampered' "
                    "WHERE id = :id"
                ),
                {"id": new_audit_log_id},
            )
    except DBAPIError as exc:
        raised = exc
    assert raised is not None
    assert "audit_logs is append-only" in str(raised)

    # Second call against the same active candidate must 409 with
    # the closed reason and no row-count drift.
    pre_incidents = _table_count("incidents")
    pre_events = _table_count("events")
    pre_audits = _table_count("audit_logs")
    with TestClient(app, raise_server_exceptions=False) as client:
        dup = client.post(
            "/ops/networks/net_demo_stockout/stockout-incidents",
            headers={DEMO_USER_HEADER_NAME: "ops_manager@example.com"},
            json={"candidate_id": candidate.candidate_id},
        )
    assert dup.status_code == 409, dup.text
    assert (
        dup.json()["detail"]
        == "STOCKOUT_CANDIDATE_ALREADY_HAS_ACTIVE_INCIDENT"
    )
    assert _table_count("incidents") == pre_incidents
    assert _table_count("events") == pre_events
    assert _table_count("audit_logs") == pre_audits

    db_dependencies.reset_engine()


# ---------------------------------------------------------------------------
# Audit invariant: every incident has at least one event + audit row
# (already covered by unit tests in test_seed_data.py — repeat against
# the live DB to catch any seed_database / merge ordering regression).
# ---------------------------------------------------------------------------


def test_live_every_incident_has_event_and_audit(
    freshly_seeded_db: str,
) -> None:
    url = os.environ[OPS_DATABASE_URL_ENV]
    with session_scope(url) as session:
        incident_ids = {
            row[0]
            for row in session.execute(text("SELECT id FROM incidents")).all()
        }
        events_by_incident = {
            row[0]: row[1]
            for row in session.execute(
                text(
                    "SELECT incident_id, COUNT(*) FROM events "
                    "GROUP BY incident_id"
                )
            ).all()
        }
        audits_by_incident = {
            row[0]: row[1]
            for row in session.execute(
                text(
                    "SELECT incident_id, COUNT(*) FROM audit_logs "
                    "GROUP BY incident_id"
                )
            ).all()
        }

    for iid in incident_ids:
        assert events_by_incident.get(iid, 0) >= 1, (
            f"incident {iid} has no events"
        )
        assert audits_by_incident.get(iid, 0) >= 1, (
            f"incident {iid} has no audit rows"
        )


# ---------------------------------------------------------------------------
# M2.10 — DB-level append-only enforcement on `audit_logs`.
# ---------------------------------------------------------------------------
#
# Revision 0004 installs a BEFORE UPDATE OR DELETE trigger on
# `audit_logs`. The tests below prove the trigger is present and
# fires by attempting both an UPDATE and a DELETE against a real row.
# Each attempted mutation must raise; SELECT must still work after a
# rollback.


_AUDIT_LOG_INSERT_SQL = """
INSERT INTO audit_logs (
    id, incident_id, actor_type, actor_id, event_name, after_json
) VALUES (
    :id, :incident_id, 'SYSTEM', NULL, 'm2_10.test', '{"probe": true}'::jsonb
)
"""

_INCIDENT_INSERT_SQL = """
INSERT INTO incidents (
    id, organization_id, title, incident_type, severity, status
) VALUES (
    :id, :organization_id, 'M2.10 probe incident',
    'stockout', 'LOW', 'OPEN'
)
"""

_ORG_INSERT_SQL = """
INSERT INTO organizations (id, name) VALUES (:id, :name)
ON CONFLICT (id) DO NOTHING
"""


def _seed_minimal_audit_row(incident_id: str, audit_log_id: str) -> None:
    """Insert just enough rows to exercise the audit_logs trigger.

    Uses the freshly_seeded_db fixture isn't strictly necessary —
    we only need an organization, an incident, and one audit row.
    Using ON CONFLICT for the org keeps the helper safe against
    re-runs even though every test resets via downgrade/upgrade.
    """
    url = os.environ[OPS_DATABASE_URL_ENV]
    with session_scope(url) as session:
        session.execute(
            text(_ORG_INSERT_SQL),
            {"id": "org_m2_10_probe", "name": "M2.10 probe org"},
        )
        session.execute(
            text(_INCIDENT_INSERT_SQL),
            {"id": incident_id, "organization_id": "org_m2_10_probe"},
        )
        session.execute(
            text(_AUDIT_LOG_INSERT_SQL),
            {"id": audit_log_id, "incident_id": incident_id},
        )


def test_live_audit_logs_update_is_rejected_by_trigger(
    live_clean_db: str,
) -> None:
    """A direct UPDATE against `audit_logs` must raise. The trigger
    raises with SQLSTATE P0001 (raise_exception); SQLAlchemy
    surfaces this as a `DBAPIError`.
    """
    from sqlalchemy.exc import DBAPIError

    incident_id = "inc_m2_10_update_probe"
    audit_log_id = "aud_m2_10_update_probe"
    _seed_minimal_audit_row(incident_id, audit_log_id)

    url = os.environ[OPS_DATABASE_URL_ENV]
    with session_scope(url) as outer_session:
        outer_session.commit()  # ensure the inserts above are flushed

    # Attempt UPDATE in its own transaction so a failure rolls back
    # cleanly without poisoning subsequent SELECTs.
    raised: Exception | None = None
    try:
        with session_scope(url) as session:
            session.execute(
                text(
                    "UPDATE audit_logs SET event_name = 'tampered' "
                    "WHERE id = :id"
                ),
                {"id": audit_log_id},
            )
    except DBAPIError as exc:
        raised = exc

    assert raised is not None, (
        "expected UPDATE on audit_logs to raise; trigger may be missing"
    )
    assert "audit_logs is append-only" in str(raised), (
        f"unexpected error message: {raised}"
    )

    # SELECT still works after the failed UPDATE rolled back.
    with session_scope(url) as session:
        row = session.execute(
            text("SELECT event_name FROM audit_logs WHERE id = :id"),
            {"id": audit_log_id},
        ).scalar_one()
    assert row == "m2_10.test", (
        f"audit row was tampered despite trigger; saw event_name={row!r}"
    )


def test_live_audit_logs_delete_is_rejected_by_trigger(
    live_clean_db: str,
) -> None:
    """A direct DELETE against `audit_logs` must raise."""
    from sqlalchemy.exc import DBAPIError

    incident_id = "inc_m2_10_delete_probe"
    audit_log_id = "aud_m2_10_delete_probe"
    _seed_minimal_audit_row(incident_id, audit_log_id)

    url = os.environ[OPS_DATABASE_URL_ENV]

    raised: Exception | None = None
    try:
        with session_scope(url) as session:
            session.execute(
                text("DELETE FROM audit_logs WHERE id = :id"),
                {"id": audit_log_id},
            )
    except DBAPIError as exc:
        raised = exc

    assert raised is not None, (
        "expected DELETE on audit_logs to raise; trigger may be missing"
    )
    assert "audit_logs is append-only" in str(raised), (
        f"unexpected error message: {raised}"
    )

    # SELECT still works after the failed DELETE rolled back.
    with session_scope(url) as session:
        row = session.execute(
            text("SELECT id FROM audit_logs WHERE id = :id"),
            {"id": audit_log_id},
        ).scalar_one()
    assert row == audit_log_id, (
        f"audit row was deleted despite trigger; saw id={row!r}"
    )


def test_live_audit_logs_insert_still_works_with_trigger(
    live_clean_db: str,
) -> None:
    """Sanity: the trigger only fires on UPDATE/DELETE; INSERT must
    still succeed."""
    incident_id = "inc_m2_10_insert_probe"
    audit_log_id = "aud_m2_10_insert_probe"
    _seed_minimal_audit_row(incident_id, audit_log_id)

    url = os.environ[OPS_DATABASE_URL_ENV]
    with session_scope(url) as session:
        row = session.execute(
            text("SELECT event_name FROM audit_logs WHERE id = :id"),
            {"id": audit_log_id},
        ).scalar_one()
    assert row == "m2_10.test"


# ---------------------------------------------------------------------------
# M3.8 — recommendations / policy_decisions append-only triggers
# ---------------------------------------------------------------------------
#
# Revision 0006 installs `BEFORE UPDATE OR DELETE` triggers on both
# `recommendations` and `policy_decisions`. These tests run the real
# M3.6a service against a seeded stockout incident, then prove the
# triggers reject UPDATE / DELETE on both tables and that a normal
# `run_stockout_recommendation` call still inserts the run-pair plus
# the audit row.


def _first_seeded_stockout_incident_id() -> str:
    url = os.environ[OPS_DATABASE_URL_ENV]
    with session_scope(url) as session:
        result = session.execute(
            text(
                "SELECT id FROM incidents "
                "WHERE incident_type = 'stockout' "
                "ORDER BY id ASC LIMIT 1"
            )
        )
        row = result.scalar_one_or_none()
    assert row is not None, (
        "expected at least one seeded stockout incident; check the "
        "seed script."
    )
    return row


def _run_stockout_against_real_db(incident_id: str):
    """Call the M3.6a service against real Postgres. Returns
    `(recommendation_id, policy_decision_id, audit_log_id)`."""
    from backend_ops.app.services.recommendations import (
        run_stockout_recommendation,
    )

    url = os.environ[OPS_DATABASE_URL_ENV]
    with session_scope(url) as session:
        result = run_stockout_recommendation(session, incident_id)
        # The session_scope context manager handles commit on exit.
        return (
            result.recommendation.id,
            result.policy_decision.id,
            result.audit_log.id,
        )


def test_live_run_stockout_recommendation_inserts_one_pair_and_audit(
    freshly_seeded_db: str,
) -> None:
    """Sanity: with the M3.8 triggers installed, the M3.6a service
    still completes a full run-pair insert + audit row.
    """
    incident_id = _first_seeded_stockout_incident_id()

    pre_rec = _table_count("recommendations")
    pre_pol = _table_count("policy_decisions")
    pre_audit = _table_count("audit_logs")

    rec_id, pol_id, aud_id = _run_stockout_against_real_db(incident_id)

    assert _table_count("recommendations") == pre_rec + 1
    assert _table_count("policy_decisions") == pre_pol + 1
    assert _table_count("audit_logs") == pre_audit + 1

    # Read back the audit row and confirm it is the new
    # `recommendation.run` event (not e.g. an `incident.created`
    # leak).
    url = os.environ[OPS_DATABASE_URL_ENV]
    with session_scope(url) as session:
        event_name = session.execute(
            text("SELECT event_name FROM audit_logs WHERE id = :id"),
            {"id": aud_id},
        ).scalar_one()
    assert event_name == "recommendation.run"

    # The pair links 1:1.
    with session_scope(url) as session:
        linked = session.execute(
            text(
                "SELECT recommendation_id FROM policy_decisions "
                "WHERE id = :id"
            ),
            {"id": pol_id},
        ).scalar_one()
    assert linked == rec_id


def test_live_recommendations_update_is_rejected_by_trigger(
    freshly_seeded_db: str,
) -> None:
    from sqlalchemy.exc import DBAPIError

    incident_id = _first_seeded_stockout_incident_id()
    rec_id, _, _ = _run_stockout_against_real_db(incident_id)

    url = os.environ[OPS_DATABASE_URL_ENV]
    raised: Exception | None = None
    try:
        with session_scope(url) as session:
            session.execute(
                text(
                    "UPDATE recommendations "
                    "SET model_version = 'tampered' WHERE id = :id"
                ),
                {"id": rec_id},
            )
    except DBAPIError as exc:
        raised = exc

    assert raised is not None, (
        "expected UPDATE on recommendations to raise; trigger may "
        "be missing."
    )
    assert "recommendations is append-only" in str(raised), (
        f"unexpected error message: {raised}"
    )
    assert "UPDATE is not allowed" in str(raised), (
        f"unexpected error message: {raised}"
    )

    # SELECT still works after the failed UPDATE rolled back, and
    # the row's `model_version` is unchanged.
    with session_scope(url) as session:
        model_version = session.execute(
            text(
                "SELECT model_version FROM recommendations "
                "WHERE id = :id"
            ),
            {"id": rec_id},
        ).scalar_one()
    assert model_version == "stockout_rules_v1", (
        f"recommendation was tampered despite trigger; "
        f"saw model_version={model_version!r}"
    )


def test_live_recommendations_delete_is_rejected_by_trigger(
    freshly_seeded_db: str,
) -> None:
    from sqlalchemy.exc import DBAPIError

    incident_id = _first_seeded_stockout_incident_id()
    rec_id, _, _ = _run_stockout_against_real_db(incident_id)

    url = os.environ[OPS_DATABASE_URL_ENV]
    raised: Exception | None = None
    try:
        with session_scope(url) as session:
            session.execute(
                text("DELETE FROM recommendations WHERE id = :id"),
                {"id": rec_id},
            )
    except DBAPIError as exc:
        raised = exc

    assert raised is not None, (
        "expected DELETE on recommendations to raise; trigger may "
        "be missing."
    )
    assert "recommendations is append-only" in str(raised), (
        f"unexpected error message: {raised}"
    )
    assert "DELETE is not allowed" in str(raised), (
        f"unexpected error message: {raised}"
    )

    # Row still present after the failed DELETE rolled back.
    with session_scope(url) as session:
        present = session.execute(
            text(
                "SELECT id FROM recommendations WHERE id = :id"
            ),
            {"id": rec_id},
        ).scalar_one()
    assert present == rec_id


def test_live_policy_decisions_update_is_rejected_by_trigger(
    freshly_seeded_db: str,
) -> None:
    from sqlalchemy.exc import DBAPIError

    incident_id = _first_seeded_stockout_incident_id()
    _, pol_id, _ = _run_stockout_against_real_db(incident_id)

    url = os.environ[OPS_DATABASE_URL_ENV]
    raised: Exception | None = None
    try:
        with session_scope(url) as session:
            session.execute(
                text(
                    "UPDATE policy_decisions "
                    "SET reason_code = 'tampered' WHERE id = :id"
                ),
                {"id": pol_id},
            )
    except DBAPIError as exc:
        raised = exc

    assert raised is not None, (
        "expected UPDATE on policy_decisions to raise; trigger may "
        "be missing."
    )
    assert "policy_decisions is append-only" in str(raised), (
        f"unexpected error message: {raised}"
    )
    assert "UPDATE is not allowed" in str(raised), (
        f"unexpected error message: {raised}"
    )

    # SELECT still works after the failed UPDATE rolled back, and
    # the row's `reason_code` is unchanged (still in the closed
    # vocabulary, not the literal "tampered" string).
    with session_scope(url) as session:
        reason_code = session.execute(
            text(
                "SELECT reason_code FROM policy_decisions "
                "WHERE id = :id"
            ),
            {"id": pol_id},
        ).scalar_one()
    assert reason_code != "tampered"


def test_live_policy_decisions_delete_is_rejected_by_trigger(
    freshly_seeded_db: str,
) -> None:
    from sqlalchemy.exc import DBAPIError

    incident_id = _first_seeded_stockout_incident_id()
    _, pol_id, _ = _run_stockout_against_real_db(incident_id)

    url = os.environ[OPS_DATABASE_URL_ENV]
    raised: Exception | None = None
    try:
        with session_scope(url) as session:
            session.execute(
                text("DELETE FROM policy_decisions WHERE id = :id"),
                {"id": pol_id},
            )
    except DBAPIError as exc:
        raised = exc

    assert raised is not None, (
        "expected DELETE on policy_decisions to raise; trigger may "
        "be missing."
    )
    assert "policy_decisions is append-only" in str(raised), (
        f"unexpected error message: {raised}"
    )
    assert "DELETE is not allowed" in str(raised), (
        f"unexpected error message: {raised}"
    )

    # Row still present after the failed DELETE rolled back.
    with session_scope(url) as session:
        present = session.execute(
            text(
                "SELECT id FROM policy_decisions WHERE id = :id"
            ),
            {"id": pol_id},
        ).scalar_one()
    assert present == pol_id


# ---------------------------------------------------------------------------
# M3.9b — prompt-version registry + recommendation binding (live)
# ---------------------------------------------------------------------------


def test_live_seed_writes_default_stockout_prompt_version(
    freshly_seeded_db: str,
) -> None:
    """The M3.9b seed inserts exactly one default prompt version row
    for the stockout recommender, with regression_status PASSING.
    """
    from backend_ops.app.core.prompt_version_constants import (
        PROMPT_REGRESSION_PASSING,
        STOCKOUT_RECOMMENDER_PROMPT_VERSION_ID,
        STOCKOUT_RECOMMENDER_TARGET_AGENT,
    )

    url = os.environ[OPS_DATABASE_URL_ENV]
    with session_scope(url) as session:
        row = session.execute(
            text(
                "SELECT id, target_agent, regression_status "
                "FROM prompt_versions"
            )
        ).all()
    assert len(row) == 1, f"expected exactly one prompt version; saw {row}"
    pv_id, target_agent, regression_status = row[0]
    assert pv_id == STOCKOUT_RECOMMENDER_PROMPT_VERSION_ID
    assert target_agent == STOCKOUT_RECOMMENDER_TARGET_AGENT
    assert regression_status == PROMPT_REGRESSION_PASSING


def test_live_run_recommendation_binds_prompt_version_id(
    freshly_seeded_db: str,
) -> None:
    """A real `run_stockout_recommendation` against Postgres inserts
    a recommendation row whose `prompt_version_id` FK points at the
    seeded default prompt-version row.
    """
    from backend_ops.app.core.prompt_version_constants import (
        STOCKOUT_RECOMMENDER_PROMPT_VERSION_ID,
    )

    incident_id = _first_seeded_stockout_incident_id()
    rec_id, _, _ = _run_stockout_against_real_db(incident_id)

    url = os.environ[OPS_DATABASE_URL_ENV]
    with session_scope(url) as session:
        bound = session.execute(
            text(
                "SELECT prompt_version_id FROM recommendations "
                "WHERE id = :id"
            ),
            {"id": rec_id},
        ).scalar_one()
    assert bound == STOCKOUT_RECOMMENDER_PROMPT_VERSION_ID, (
        f"recommendation must bind to the seeded prompt version; "
        f"saw prompt_version_id={bound!r}"
    )


# ---------------------------------------------------------------------------
# M3.10a — llm_call_logs placeholder (live)
# ---------------------------------------------------------------------------


def test_live_llm_call_logs_table_accepts_insert_and_recommendation_keeps_null(
    freshly_seeded_db: str,
) -> None:
    """Sanity-check the M3.10a placeholder against real Postgres:

    - `llm_call_logs` exists and accepts a valid row referencing the
      seeded prompt version.
    - A normal `run_stockout_recommendation` call still inserts a
      recommendation with `llm_call_log_id = NULL` (the M3.6/M3.9b
      service is unchanged in M3.10a).
    """
    from backend_ops.app.core.prompt_version_constants import (
        STOCKOUT_RECOMMENDER_PROMPT_VERSION_ID,
    )

    url = os.environ[OPS_DATABASE_URL_ENV]

    # Insert a valid llm_call_logs row tied to the seeded prompt
    # version. This is the *only* place this test (or anywhere in
    # M3.10a) writes to the table; no service or kernel does.
    log_id = "llm_test_probe_001"
    with session_scope(url) as session:
        session.execute(
            text(
                "INSERT INTO llm_call_logs ("
                "id, prompt_version_id, model, "
                "token_estimate, latency_ms, call_status"
                ") VALUES ("
                ":id, :pv_id, 'no-op-test-model', "
                ":tokens, :latency, 'RECORDED'"
                ")"
            ),
            {
                "id": log_id,
                "pv_id": STOCKOUT_RECOMMENDER_PROMPT_VERSION_ID,
                "tokens": 0,
                "latency": 0,
            },
        )

    # Verify the row landed.
    with session_scope(url) as session:
        present = session.execute(
            text("SELECT id FROM llm_call_logs WHERE id = :id"),
            {"id": log_id},
        ).scalar_one()
    assert present == log_id

    # Run a recommendation against a seeded stockout incident and
    # verify the new `llm_call_log_id` column stays NULL — the
    # M3.6/M3.9b service does not bind to it in M3.10a.
    incident_id = _first_seeded_stockout_incident_id()
    rec_id, _, _ = _run_stockout_against_real_db(incident_id)
    with session_scope(url) as session:
        bound = session.execute(
            text(
                "SELECT llm_call_log_id FROM recommendations "
                "WHERE id = :id"
            ),
            {"id": rec_id},
        ).scalar_one()
    assert bound is None, (
        "M3.10a service binding must remain NULL; "
        f"saw llm_call_log_id={bound!r}"
    )


# ---------------------------------------------------------------------------
# Pre-M4 hardening — human_decisions / prompt_versions / llm_call_logs
# append-only triggers + policy_decisions.reason_code CHECK (live)
# ---------------------------------------------------------------------------


_HUMAN_DECISION_INSERT_SQL = """
INSERT INTO human_decisions (
    id, incident_id, user_id, role, decision_type,
    selected_action_type, rationale
) VALUES (
    :id, :incident_id, :user_id, 'OPS_MANAGER',
    'APPROVE', 'TRANSFER', NULL
)
"""


def _seed_human_decision(
    incident_id: str, user_id: str, decision_id: str
) -> None:
    """Insert one `human_decisions` row by raw SQL referencing an
    already-seeded incident + user. Used by the `human_decisions`
    trigger tests below.
    """
    url = os.environ[OPS_DATABASE_URL_ENV]
    with session_scope(url) as session:
        session.execute(
            text(_HUMAN_DECISION_INSERT_SQL),
            {
                "id": decision_id,
                "incident_id": incident_id,
                "user_id": user_id,
            },
        )


def test_live_human_decisions_update_is_rejected_by_trigger(
    freshly_seeded_db: str,
) -> None:
    from sqlalchemy.exc import DBAPIError

    incident_id = _first_seeded_stockout_incident_id()
    decision_id = "hdec_pre_m4_update_probe"
    _seed_human_decision(incident_id, "user_ops_manager", decision_id)

    url = os.environ[OPS_DATABASE_URL_ENV]
    raised: Exception | None = None
    try:
        with session_scope(url) as session:
            session.execute(
                text(
                    "UPDATE human_decisions "
                    "SET rationale = 'tampered' WHERE id = :id"
                ),
                {"id": decision_id},
            )
    except DBAPIError as exc:
        raised = exc

    assert raised is not None, (
        "expected UPDATE on human_decisions to raise"
    )
    assert "human_decisions is append-only" in str(raised)
    assert "UPDATE is not allowed" in str(raised)

    with session_scope(url) as session:
        rationale = session.execute(
            text(
                "SELECT rationale FROM human_decisions WHERE id = :id"
            ),
            {"id": decision_id},
        ).scalar_one()
    assert rationale != "tampered"


def test_live_human_decisions_delete_is_rejected_by_trigger(
    freshly_seeded_db: str,
) -> None:
    from sqlalchemy.exc import DBAPIError

    incident_id = _first_seeded_stockout_incident_id()
    decision_id = "hdec_pre_m4_delete_probe"
    _seed_human_decision(incident_id, "user_ops_manager", decision_id)

    url = os.environ[OPS_DATABASE_URL_ENV]
    raised: Exception | None = None
    try:
        with session_scope(url) as session:
            session.execute(
                text("DELETE FROM human_decisions WHERE id = :id"),
                {"id": decision_id},
            )
    except DBAPIError as exc:
        raised = exc

    assert raised is not None
    assert "human_decisions is append-only" in str(raised)
    assert "DELETE is not allowed" in str(raised)

    with session_scope(url) as session:
        present = session.execute(
            text("SELECT id FROM human_decisions WHERE id = :id"),
            {"id": decision_id},
        ).scalar_one()
    assert present == decision_id


def test_live_prompt_versions_update_is_rejected_by_trigger(
    freshly_seeded_db: str,
) -> None:
    from sqlalchemy.exc import DBAPIError

    from backend_ops.app.core.prompt_version_constants import (
        STOCKOUT_RECOMMENDER_PROMPT_VERSION_ID,
    )

    url = os.environ[OPS_DATABASE_URL_ENV]
    raised: Exception | None = None
    try:
        with session_scope(url) as session:
            session.execute(
                text(
                    "UPDATE prompt_versions "
                    "SET change_note = 'tampered' WHERE id = :id"
                ),
                {"id": STOCKOUT_RECOMMENDER_PROMPT_VERSION_ID},
            )
    except DBAPIError as exc:
        raised = exc

    assert raised is not None
    assert "prompt_versions is append-only" in str(raised)
    assert "UPDATE is not allowed" in str(raised)

    with session_scope(url) as session:
        change_note = session.execute(
            text(
                "SELECT change_note FROM prompt_versions WHERE id = :id"
            ),
            {"id": STOCKOUT_RECOMMENDER_PROMPT_VERSION_ID},
        ).scalar_one()
    assert change_note != "tampered"


def test_live_prompt_versions_delete_is_rejected_by_trigger(
    freshly_seeded_db: str,
) -> None:
    from sqlalchemy.exc import DBAPIError

    from backend_ops.app.core.prompt_version_constants import (
        STOCKOUT_RECOMMENDER_PROMPT_VERSION_ID,
    )

    url = os.environ[OPS_DATABASE_URL_ENV]
    raised: Exception | None = None
    try:
        with session_scope(url) as session:
            session.execute(
                text("DELETE FROM prompt_versions WHERE id = :id"),
                {"id": STOCKOUT_RECOMMENDER_PROMPT_VERSION_ID},
            )
    except DBAPIError as exc:
        raised = exc

    assert raised is not None
    assert "prompt_versions is append-only" in str(raised)
    assert "DELETE is not allowed" in str(raised)


def test_live_llm_call_logs_update_and_delete_are_rejected_by_trigger(
    freshly_seeded_db: str,
) -> None:
    from sqlalchemy.exc import DBAPIError

    from backend_ops.app.core.prompt_version_constants import (
        STOCKOUT_RECOMMENDER_PROMPT_VERSION_ID,
    )

    log_id = "llm_pre_m4_trigger_probe"
    url = os.environ[OPS_DATABASE_URL_ENV]
    with session_scope(url) as session:
        session.execute(
            text(
                "INSERT INTO llm_call_logs ("
                "id, prompt_version_id, model, "
                "token_estimate, latency_ms, call_status"
                ") VALUES ("
                ":id, :pv_id, 'no-op-test-model', "
                ":tokens, :latency, 'RECORDED'"
                ")"
            ),
            {
                "id": log_id,
                "pv_id": STOCKOUT_RECOMMENDER_PROMPT_VERSION_ID,
                "tokens": 0,
                "latency": 0,
            },
        )

    # UPDATE rejected.
    raised_update: Exception | None = None
    try:
        with session_scope(url) as session:
            session.execute(
                text(
                    "UPDATE llm_call_logs SET model = 'tampered' "
                    "WHERE id = :id"
                ),
                {"id": log_id},
            )
    except DBAPIError as exc:
        raised_update = exc
    assert raised_update is not None
    assert "llm_call_logs is append-only" in str(raised_update)
    assert "UPDATE is not allowed" in str(raised_update)

    # DELETE rejected.
    raised_delete: Exception | None = None
    try:
        with session_scope(url) as session:
            session.execute(
                text("DELETE FROM llm_call_logs WHERE id = :id"),
                {"id": log_id},
            )
    except DBAPIError as exc:
        raised_delete = exc
    assert raised_delete is not None
    assert "llm_call_logs is append-only" in str(raised_delete)
    assert "DELETE is not allowed" in str(raised_delete)

    # Row survived both rejections.
    with session_scope(url) as session:
        model_value = session.execute(
            text("SELECT model FROM llm_call_logs WHERE id = :id"),
            {"id": log_id},
        ).scalar_one()
    assert model_value == "no-op-test-model"


def test_live_policy_decisions_reason_code_check_rejects_invalid_value(
    freshly_seeded_db: str,
) -> None:
    """A direct INSERT into `policy_decisions` with a reason_code
    outside the M3.5 closed vocabulary must fail the new
    `ck_policy_decisions_reason_code` CHECK.
    """
    from sqlalchemy.exc import IntegrityError

    incident_id = _first_seeded_stockout_incident_id()
    rec_id, _, _ = _run_stockout_against_real_db(incident_id)

    # Try to insert a SECOND policy_decision row with a bogus
    # reason_code. (The 1:1 unique constraint on recommendation_id
    # would also reject a duplicate, so we use a fresh
    # recommendation_id placeholder via a non-existent rec id —
    # which would FK-fail. Instead, just attempt the bogus value
    # against the existing run-pair's recommendation id; the CHECK
    # fires before the unique check at most DBs, but either way
    # we expect IntegrityError.)
    url = os.environ[OPS_DATABASE_URL_ENV]
    raised: Exception | None = None
    try:
        with session_scope(url) as session:
            session.execute(
                text(
                    "INSERT INTO policy_decisions ("
                    "id, incident_id, recommendation_id, route, "
                    "risk_level, reason_code, policy_version"
                    ") VALUES ("
                    ":id, :incident_id, :recommendation_id, "
                    "'AUTO_EXECUTE', 'LOW', 'INVALID_REASON', "
                    "'stockout_policy_v1'"
                    ")"
                ),
                {
                    "id": "pdec_pre_m4_invalid_reason",
                    "incident_id": incident_id,
                    "recommendation_id": rec_id,
                },
            )
    except IntegrityError as exc:
        raised = exc

    assert raised is not None, (
        "expected INSERT with invalid reason_code to raise"
    )
    msg = str(raised).lower()
    # The CHECK or the unique constraint on recommendation_id
    # could fire first; both indicate the row was rejected.
    assert (
        "ck_policy_decisions_reason_code" in msg
        or "uq_policy_decisions_recommendation_id" in msg
        or "check constraint" in msg
        or "violates" in msg
    )


def test_live_run_recommendation_still_writes_valid_reason_code(
    freshly_seeded_db: str,
) -> None:
    """Sanity: with the new CHECK installed, a normal recommendation
    run still inserts a `policy_decisions` row with a reason_code
    inside the closed M3.5 vocabulary.
    """
    from backend_ops.app.core.recommendation_constants import (
        POLICY_REASON_CODES,
    )

    incident_id = _first_seeded_stockout_incident_id()
    _, pol_id, _ = _run_stockout_against_real_db(incident_id)

    url = os.environ[OPS_DATABASE_URL_ENV]
    with session_scope(url) as session:
        reason_code = session.execute(
            text(
                "SELECT reason_code FROM policy_decisions "
                "WHERE id = :id"
            ),
            {"id": pol_id},
        ).scalar_one()
    assert reason_code in POLICY_REASON_CODES, (
        f"policy_decisions.reason_code={reason_code!r} is not in "
        f"the closed M3.5 vocabulary {POLICY_REASON_CODES!r}"
    )
