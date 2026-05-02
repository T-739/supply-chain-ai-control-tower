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

    # After upgrade head, the alembic_version row exists and reports the
    # M1.6 head revision. This catches accidental head drift.
    url = os.environ[OPS_DATABASE_URL_ENV]
    with session_scope(url) as session:
        version = session.execute(
            text("SELECT version_num FROM alembic_version")
        ).scalar_one()
    assert version == "0003_initial_ops_tables", (
        f"expected head 0003_initial_ops_tables; saw {version!r}"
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
