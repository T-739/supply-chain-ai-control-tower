"""M6.1 live route smoke test.

Drives one seeded stockout incident through the full M5 supervised
loop against a real Postgres database, via FastAPI's `TestClient`
(no external uvicorn process required). The Operations API surface
under test is the **same 11-route surface** that closed M5; M6.1
adds zero new product routes.

Gated identically to `test_live_db_infra.py`:

- skips the entire module unless `OPS_RUN_LIVE_DB_TESTS=1`
- skips the entire module unless `OPS_DATABASE_URL` is set

The host-side resume command::

    docker compose up -d postgres
    export OPS_DATABASE_URL='postgresql+psycopg://control_tower:control_tower@localhost:5432/control_tower'
    export OPS_RUN_LIVE_DB_TESTS=1
    python3 -m pytest backend_ops/tests/test_live_demo_flow_m6.py -v

The test rebuilds the schema and re-seeds (`alembic downgrade base`
+ `alembic upgrade head` + `python3 -m backend_ops.scripts.seed_demo`)
exactly the way the M1.9 infrastructure suite does, so its assertions
do not depend on whatever happened to be in the DB before the run.

Boundary reminders this test enforces:

- No PUT / PATCH / DELETE under `/ops` is invoked.
- No L1 research-core key (`oracle_truth_id`, `case_id`,
  `evaluation_id`, `llm_response`, `chain_of_thought`) leaks into
  any response body.
- The audit timeline produced by the supervised loop is the closed
  M5 vocabulary in the documented order.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path
from typing import Any, Iterator

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
ALEMBIC_INI = REPO_ROOT / "backend_ops" / "alembic.ini"

OPS_RUN_LIVE_DB_TESTS_ENV = "OPS_RUN_LIVE_DB_TESTS"
OPS_DATABASE_URL_ENV = "OPS_DATABASE_URL"


# ---------------------------------------------------------------------------
# Module-level skip when not opted in. We check both env vars rather
# than just one so a stale `OPS_DATABASE_URL` left over from another
# session does not silently turn the live route flow on.
# ---------------------------------------------------------------------------

if os.getenv(OPS_RUN_LIVE_DB_TESTS_ENV) != "1":
    pytest.skip(
        f"{OPS_RUN_LIVE_DB_TESTS_ENV} is not set to '1'; skipping M6.1 "
        "live route smoke. Start Postgres via "
        "`docker compose up -d postgres`, set OPS_DATABASE_URL, then "
        f"export {OPS_RUN_LIVE_DB_TESTS_ENV}=1 and rerun.",
        allow_module_level=True,
    )

if not os.getenv(OPS_DATABASE_URL_ENV):
    pytest.skip(
        f"{OPS_DATABASE_URL_ENV} is not set; cannot reach a live "
        "Postgres. Skipping M6.1 live route smoke.",
        allow_module_level=True,
    )


# Imports below this guard pull SQLAlchemy + the FastAPI app; safe to
# import even without a DB, but no point doing the work when skipped.
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import text  # noqa: E402

from backend_ops.app.api.dependencies import DEMO_USER_HEADER_NAME  # noqa: E402
from backend_ops.app.db import dependencies as db_dependencies  # noqa: E402
from backend_ops.app.db.session import session_scope  # noqa: E402
from backend_ops.app.main import app  # noqa: E402


# ---------------------------------------------------------------------------
# Demo identity headers (ADR-005). These must match the seeded users.
# ---------------------------------------------------------------------------

OPS_MANAGER_EMAIL = "ops_manager@example.com"
APPROVER_EMAIL = "approver@example.com"

# Closed M5 audit-event vocabulary the supervised loop is allowed to
# emit. The smoke test asserts the timeline is exactly an ordered
# subsequence of these names (HUMAN_REQUIRED) or missing the
# human-decision row (AUTO_EXECUTE).
RECOMMENDATION_RUN = "recommendation.run"
HUMAN_DECISION_SIGNED = "incident.human_decision.signed"
ACTION_EXECUTION_ATTEMPTED = "action.execution.attempted"
OUTCOME_OBSERVED_RECORDED = "outcome.observed.recorded"
INCIDENT_STATUS_TRANSITIONED = "incident.status.transitioned"

# Keys that must not leak into any response body during the supervised
# loop. `OracleTruth` lives only in the L1 benchmark; an
# `ObservedOutcome` is operational evidence and never `OracleTruth`
# (RFC §15.3 #3).
FORBIDDEN_RESPONSE_KEYS = (
    "oracle_truth_id",
    "case_id",
    "evaluation_id",
    "llm_response",
    "chain_of_thought",
)


# ---------------------------------------------------------------------------
# Subprocess helpers (mirror the M1.9 live-DB infrastructure suite)
# ---------------------------------------------------------------------------


def _run(cmd: list[str], *, check: bool = True) -> subprocess.CompletedProcess:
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
# Session-scoped fixture: rebuild + seed once, then expose a TestClient
# that routes through the **real** request-time DB session dependency
# (no monkeypatching) against the configured live Postgres.
# ---------------------------------------------------------------------------


@pytest.fixture(scope="module")
def live_seeded_client() -> Iterator[TestClient]:
    # Idempotent reset to a known schema state plus seed.
    _alembic("downgrade", "base")
    _alembic("upgrade", "head")
    _seed_cli()

    # Drop any cached engine so the FastAPI dependency picks up the
    # current `OPS_DATABASE_URL`. The module-scoped cache in
    # `db.dependencies` would otherwise reuse a connection from a
    # previous test session.
    db_dependencies.reset_engine()

    with TestClient(app, raise_server_exceptions=False) as client:
        yield client

    db_dependencies.reset_engine()


# ---------------------------------------------------------------------------
# DB helpers (only used to pick the seeded incident; the supervised
# flow itself goes through HTTP).
# ---------------------------------------------------------------------------


def _select_seeded_stockout_incident_id() -> str:
    """Prefer the M1.7 walkthrough incident; otherwise pick the first
    stockout incident deterministically by id."""
    url = os.environ[OPS_DATABASE_URL_ENV]
    walkthrough_id = None
    fallback_id = None
    with session_scope(url) as session:
        rows = session.execute(
            text(
                "SELECT id FROM incidents "
                "WHERE incident_type = 'stockout' "
                "ORDER BY id ASC"
            )
        ).all()
    assert rows, (
        "expected at least one seeded stockout incident; check "
        "`backend_ops/scripts/seed_demo`."
    )
    for (incident_id,) in rows:
        if "walkthrough" in incident_id.lower() and walkthrough_id is None:
            walkthrough_id = incident_id
        if fallback_id is None:
            fallback_id = incident_id
    return walkthrough_id or fallback_id  # type: ignore[return-value]


# ---------------------------------------------------------------------------
# Forbidden-key scan over arbitrary nested JSON.
# ---------------------------------------------------------------------------


def _walk_for_forbidden_keys(node: Any, *, where: str) -> None:
    if isinstance(node, dict):
        for key, value in node.items():
            assert key not in FORBIDDEN_RESPONSE_KEYS, (
                f"forbidden key {key!r} surfaced in {where} response"
            )
            _walk_for_forbidden_keys(value, where=where)
    elif isinstance(node, list):
        for item in node:
            _walk_for_forbidden_keys(item, where=where)


# ---------------------------------------------------------------------------
# The smoke test.
# ---------------------------------------------------------------------------


def test_live_m6_supervised_stockout_loop(
    live_seeded_client: TestClient,
) -> None:
    """Drive one seeded stockout incident through the full M5 chain.

    Asserts the documented audit subsequence and the closed-shape
    response bodies for every M5 write. No L1 research-core key may
    appear anywhere in the captured responses.
    """
    client = live_seeded_client
    incident_id = _select_seeded_stockout_incident_id()
    incident_path = f"/ops/incidents/{incident_id}"

    captured_response_bodies: list[tuple[str, Any]] = []

    # --- a. run recommendation -------------------------------------------
    run_resp = client.post(
        f"{incident_path}/run-recommendation",
        headers={DEMO_USER_HEADER_NAME: OPS_MANAGER_EMAIL},
    )
    assert run_resp.status_code == 201, (
        f"run-recommendation failed: {run_resp.status_code} "
        f"{run_resp.text}"
    )
    run_body = run_resp.json()
    captured_response_bodies.append(("run-recommendation", run_body))

    assert "recommendation" in run_body, run_body
    assert "policy_decision" in run_body, run_body
    assert run_body["audit_event_name"] == RECOMMENDATION_RUN, run_body

    recommended_action = (
        run_body["recommendation"]["governance_truth"]["recommended_action"]
    )
    policy_route = run_body["policy_decision"]["route"]
    assert policy_route in {"AUTO_EXECUTE", "HUMAN_REQUIRED"}, run_body

    # --- b. human decision (only on the HUMAN_REQUIRED path) -------------
    if policy_route == "HUMAN_REQUIRED":
        decision_payload = {
            "decision_type": "APPROVE",
            "selected_action_type": recommended_action,
        }
        decision_resp = client.post(
            f"{incident_path}/human-decision",
            headers={DEMO_USER_HEADER_NAME: APPROVER_EMAIL},
            json=decision_payload,
        )
        assert decision_resp.status_code == 201, (
            f"human-decision failed: {decision_resp.status_code} "
            f"{decision_resp.text}"
        )
        decision_body = decision_resp.json()
        captured_response_bodies.append(("human-decision", decision_body))
        # The M2.7 endpoint returns the persisted human_decision plus
        # the audit log id. The audit row's event_name is asserted via
        # the timeline below; we don't ask the response to repeat it.
        assert "human_decision" in decision_body, decision_body
        assert "audit_log_id" in decision_body, decision_body

    # --- c. execute action ------------------------------------------------
    execute_resp = client.post(
        f"{incident_path}/execute-action",
        headers={DEMO_USER_HEADER_NAME: OPS_MANAGER_EMAIL},
    )
    assert execute_resp.status_code == 201, (
        f"execute-action failed: {execute_resp.status_code} "
        f"{execute_resp.text}"
    )
    execute_body = execute_resp.json()
    captured_response_bodies.append(("execute-action", execute_body))

    assert "action_attempt" in execute_body, execute_body
    assert (
        execute_body["audit_event_name"] == ACTION_EXECUTION_ATTEMPTED
    ), execute_body
    action_attempt = execute_body["action_attempt"]
    assert action_attempt.get("id"), execute_body
    # Simulator FAILED is operational evidence (M5.4.1 / M5.4.2). It
    # is **not** an HTTP error and not a network failure — the row
    # records the failed attempt and the audit timeline preserves it.
    assert action_attempt["status"] in {"EXECUTED", "FAILED"}, execute_body

    action_attempt_id = action_attempt["id"]

    # --- d. record outcome ------------------------------------------------
    outcome_payload = {
        "action_attempt_id": action_attempt_id,
        "cost_actual": 100.0,
        "sla_preserved": True,
        "delay_hours": 4.0,
        "outcome_status": "RESOLVED",
        "customer_impact": "transferred_fulfilment",
    }
    outcome_resp = client.post(
        f"{incident_path}/record-outcome",
        headers={DEMO_USER_HEADER_NAME: OPS_MANAGER_EMAIL},
        json=outcome_payload,
    )
    assert outcome_resp.status_code == 201, (
        f"record-outcome failed: {outcome_resp.status_code} "
        f"{outcome_resp.text}"
    )
    outcome_body = outcome_resp.json()
    captured_response_bodies.append(("record-outcome", outcome_body))

    assert "observed_outcome" in outcome_body, outcome_body
    assert (
        outcome_body["audit_event_name"] == OUTCOME_OBSERVED_RECORDED
    ), outcome_body

    # --- e. resolve incident ----------------------------------------------
    transition_resp = client.post(
        f"{incident_path}/status-transition",
        headers={DEMO_USER_HEADER_NAME: OPS_MANAGER_EMAIL},
        json={"target_status": "RESOLVED"},
    )
    # The M2.6 status-transition route's success status is 200 (no
    # status_code override on the @router.post decorator). M5.6 added
    # a service-level guard; on success it still returns 200.
    assert transition_resp.status_code in {200, 201}, (
        f"status-transition failed: {transition_resp.status_code} "
        f"{transition_resp.text}"
    )
    transition_body = transition_resp.json()
    captured_response_bodies.append(("status-transition", transition_body))

    assert "incident" in transition_body, transition_body
    assert (
        transition_body["incident"]["status"] == "RESOLVED"
    ), transition_body

    # --- f. audit timeline subsequence ------------------------------------
    audit_resp = client.get(f"{incident_path}/audit")
    assert audit_resp.status_code == 200, (
        f"audit fetch failed: {audit_resp.status_code} "
        f"{audit_resp.text}"
    )
    audit_body = audit_resp.json()
    captured_response_bodies.append(("audit", audit_body))

    audit_event_names = [item["event_name"] for item in audit_body["items"]]

    expected_subsequence = [RECOMMENDATION_RUN]
    if policy_route == "HUMAN_REQUIRED":
        expected_subsequence.append(HUMAN_DECISION_SIGNED)
    expected_subsequence.extend(
        [
            ACTION_EXECUTION_ATTEMPTED,
            OUTCOME_OBSERVED_RECORDED,
            INCIDENT_STATUS_TRANSITIONED,
        ]
    )

    cursor = 0
    for needle in expected_subsequence:
        # Find the next occurrence of `needle` at or after `cursor`.
        try:
            cursor = audit_event_names.index(needle, cursor) + 1
        except ValueError as exc:  # pragma: no cover - assertion path
            raise AssertionError(
                f"expected M5 audit subsequence "
                f"{expected_subsequence!r} but {needle!r} was missing "
                f"or out of order in {audit_event_names!r}"
            ) from exc

    # --- g. forbidden-key scan -------------------------------------------
    for label, body in captured_response_bodies:
        _walk_for_forbidden_keys(body, where=label)
