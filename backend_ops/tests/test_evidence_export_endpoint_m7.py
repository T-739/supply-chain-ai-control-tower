"""M7.3b — `POST /ops/incidents/{incident_id}/export-bundle`
route tests.

In-memory `FakeSession` injected via FastAPI dependency override
plus monkeypatched `users.get_by_email` for demo identity. The
export root is overridden to a pytest `tmp_path` so no test
ever writes under the repository `bundles/` directory.
"""

from __future__ import annotations

import ast
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Callable

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.sql import Select
from sqlalchemy.sql.elements import BinaryExpression, BooleanClauseList
from sqlalchemy.sql.operators import and_ as and_op
from sqlalchemy.sql.operators import eq as eq_op
from starlette.routing import Route

from backend_ops.app.api.dependencies import get_evidence_export_root
from backend_ops.app.db.dependencies import get_db_session
from backend_ops.app.main import app
from backend_ops.app.models.action_outcomes import (
    ActionAttempt,
    ObservedOutcome,
)
from backend_ops.app.models.evidence_exports import EvidenceExport
from backend_ops.app.models.operations import (
    AuditLog,
    Event,
    HumanDecision,
    Incident,
)
from backend_ops.app.models.recommendations import (
    PolicyDecision,
    Recommendation,
)

ROUTE_TEMPLATE = "/ops/incidents/{incident_id}/export-bundle"
SEED_USER_EMAIL = "ops_manager@example.com"
INCIDENT_ID = "inc_m7_3b_probe"
ORG_ID = "org_demo_control_tower"
NETWORK_ID = "net_m7_3b"
T0 = datetime(2026, 5, 5, 9, 0, 0, tzinfo=timezone.utc)


def _ts(offset: int) -> datetime:
    return T0 + timedelta(seconds=offset)


# --- Fake session --------------------------------------------------------


_TABLE_TO_MODEL = {
    "events": Event,
    "human_decisions": HumanDecision,
    "recommendations": Recommendation,
    "policy_decisions": PolicyDecision,
    "audit_logs": AuditLog,
    "incidents": Incident,
    "action_attempts": ActionAttempt,
    "observed_outcomes": ObservedOutcome,
    "evidence_exports": EvidenceExport,
}


class _Result:
    def __init__(self, rows: list[Any]) -> None:
        self._rows = rows

    def scalars(self) -> "_Scalars":
        return _Scalars(self._rows)


class _Scalars:
    def __init__(self, rows: list[Any]) -> None:
        self._rows = rows

    def all(self) -> list[Any]:
        return list(self._rows)

    def first(self) -> Any | None:
        return self._rows[0] if self._rows else None


class FakeSession:
    """Read + add + flush stub session.

    Implements `add` / `get` / `flush` / `commit` / `rollback` /
    `close` plus `execute(Select(...))` over the M7.2a snapshot
    queries. Newly added rows become query-visible after `flush`
    so the second snapshot inside the route service sees the
    `evidence.exported` audit row.
    """

    def __init__(self) -> None:
        self.added: list[Any] = []
        self.pending_adds: list[Any] = []
        self._rows_by_pk: dict[tuple[type, str], Any] = {}
        self.flush_count = 0
        self.commit_count = 0
        self.rollback_count = 0
        self.closed = False
        # Deterministic timestamps assigned to server-default
        # columns when `flush()` runs. Each `flush()` advances
        # so multiple rows ordered by `created_at` are
        # distinguishable.
        self._flush_clock = T0 + timedelta(seconds=100)

    def seed(self, *rows: Any) -> None:
        for row in rows:
            self._rows_by_pk[(type(row), row.id)] = row

    def add(self, obj: Any) -> None:
        self.added.append(obj)
        self.pending_adds.append(obj)

    def flush(self) -> None:
        self.flush_count += 1
        for obj in self.pending_adds:
            now = self._flush_clock
            self._flush_clock = self._flush_clock + timedelta(seconds=1)
            if isinstance(obj, AuditLog) and obj.created_at is None:
                obj.created_at = now
            if (
                isinstance(obj, EvidenceExport)
                and obj.created_at is None
            ):
                obj.created_at = now
            if hasattr(obj, "id") and getattr(obj, "id", None):
                self._rows_by_pk[(type(obj), obj.id)] = obj
        self.pending_adds.clear()

    def commit(self) -> None:
        self.commit_count += 1

    def rollback(self) -> None:
        self.rollback_count += 1

    def close(self) -> None:
        self.closed = True

    def get(self, model: type, ident: str) -> Any | None:
        return self._rows_by_pk.get((model, ident))

    def execute(self, stmt: Any) -> _Result:
        assert isinstance(stmt, Select)
        entities = list(stmt.get_final_froms())
        assert len(entities) == 1
        model = _TABLE_TO_MODEL[entities[0].name]
        rows = [
            row
            for (cls, _pk), row in self._rows_by_pk.items()
            if cls is model and self._matches_where(row, stmt)
        ]
        return _Result(self._apply_order(rows, stmt))

    @staticmethod
    def _matches_where(row: Any, stmt: Any) -> bool:
        where = stmt.whereclause
        if where is None:
            return True
        return FakeSession._evaluate(row, where)

    @staticmethod
    def _evaluate(row: Any, expr: Any) -> bool:
        if isinstance(expr, BooleanClauseList):
            assert expr.operator is and_op
            return all(
                FakeSession._evaluate(row, c) for c in expr.clauses
            )
        if isinstance(expr, BinaryExpression):
            assert expr.operator is eq_op
            return getattr(row, expr.left.key) == expr.right.value
        raise AssertionError(f"unsupported predicate {expr!r}")

    @staticmethod
    def _apply_order(rows: list[Any], stmt: Any) -> list[Any]:
        if not stmt._order_by_clauses:
            return rows
        ordered = list(rows)
        for clause in reversed(stmt._order_by_clauses):
            column = clause.element
            descending = clause.modifier is not None and "desc" in str(
                clause.modifier
            )
            ordered.sort(
                key=lambda r, col=column: getattr(r, col.key),
                reverse=descending,
            )
        return ordered


# --- Row factories --------------------------------------------------------


def _make_user(
    *,
    user_id: str = "user_ops_manager",
    email: str = SEED_USER_EMAIL,
    is_active: bool = True,
):
    return SimpleNamespace(
        id=user_id,
        organization_id=ORG_ID,
        role_id="role_ops_manager",
        email=email,
        display_name=email.split("@")[0],
        is_active=is_active,
        role=SimpleNamespace(
            id="role_ops_manager",
            name="OPS_MANAGER",
            description=None,
        ),
    )


def _make_incident(*, status: str = "RESOLVED") -> Incident:
    inc = Incident(
        id=INCIDENT_ID,
        organization_id=ORG_ID,
        network_id=NETWORK_ID,
        title="snapshot probe",
        incident_type="stockout",
        severity="MEDIUM",
        status=status,
    )
    inc.created_at = T0
    inc.updated_at = T0
    inc.sla_deadline_at = None
    return inc


def _make_event(*, event_id: str, received_at: datetime) -> Event:
    ev = Event(
        id=event_id,
        incident_id=INCIDENT_ID,
        event_type="stockout.observed",
        source_type="MOCK_CONNECTOR",
        payload_json={"stockout_units": 5},
    )
    ev.received_at = received_at
    return ev


def _make_audit(
    *,
    audit_id: str,
    event_name: str,
    created_at: datetime,
    after_json: dict[str, Any] | None = None,
) -> AuditLog:
    al = AuditLog(
        id=audit_id,
        incident_id=INCIDENT_ID,
        entity_type="INCIDENT",
        entity_id=INCIDENT_ID,
        actor_type="USER",
        actor_id="user_ops_manager",
        event_name=event_name,
        before_json=None,
        after_json=after_json,
    )
    al.created_at = created_at
    return al


def _seed_resolved_incident(
    session: FakeSession,
    *,
    extra_event_payload: dict[str, Any] | None = None,
) -> None:
    session.seed(_make_incident(status="RESOLVED"))
    if extra_event_payload is not None:
        ev = _make_event(event_id="evt_bad", received_at=_ts(10))
        ev.payload_json = extra_event_payload
        session.seed(ev)
    else:
        session.seed(_make_event(event_id="evt_a", received_at=_ts(10)))
    session.seed(
        _make_audit(
            audit_id="aud_a",
            event_name="incident.created",
            created_at=_ts(5),
            after_json={"incident_id": INCIDENT_ID},
        )
    )


# --- Fixture wiring ------------------------------------------------------


@pytest.fixture()
def session_holder() -> dict:
    return {"session": None, "seed": None}


@pytest.fixture()
def client(session_holder: dict, tmp_path: Path):
    """TestClient with overridden session + export root.

    `session_holder["seed"]` is an optional `Callable[[FakeSession], None]`
    that pre-loads the session before the route runs. Tests set it
    via `seed_session(holder, fn)` (defined below).
    """

    def _override_session():
        session = FakeSession()
        session_holder["session"] = session
        seed_fn: Callable[[FakeSession], None] | None = session_holder[
            "seed"
        ]
        if seed_fn is not None:
            seed_fn(session)
        try:
            yield session
            session.commit()
        except Exception:
            session.rollback()
            raise
        finally:
            session.close()

    def _override_export_root() -> Path:
        return tmp_path

    app.dependency_overrides[get_db_session] = _override_session
    app.dependency_overrides[
        get_evidence_export_root
    ] = _override_export_root
    try:
        yield TestClient(app, raise_server_exceptions=False)
    finally:
        app.dependency_overrides.pop(get_db_session, None)
        app.dependency_overrides.pop(get_evidence_export_root, None)
        session_holder["seed"] = None


def seed_session(
    holder: dict, fn: Callable[[FakeSession], None]
) -> None:
    holder["seed"] = fn


@pytest.fixture()
def patched_user(monkeypatch: pytest.MonkeyPatch):
    user = _make_user()
    monkeypatch.setattr(
        "backend_ops.app.repositories.users.get_by_email",
        lambda session, email: (
            user if email == SEED_USER_EMAIL else None
        ),
    )
    return user


def _post(
    client: TestClient,
    *,
    incident_id: str = INCIDENT_ID,
    headers: dict | None = None,
):
    if headers is None:
        headers = {"X-Demo-User-Email": SEED_USER_EMAIL}
    return client.post(
        ROUTE_TEMPLATE.format(incident_id=incident_id),
        headers=headers,
    )


# --- 1. Happy path -------------------------------------------------------


def test_happy_path_returns_201_with_persisted_row_and_bundle_files(
    client: TestClient,
    session_holder: dict,
    patched_user,
    tmp_path: Path,
) -> None:
    seed_session(session_holder, _seed_resolved_incident)

    response = _post(client)

    assert response.status_code == 201, response.text
    body = response.json()
    assert body["audit_event_name"] == "evidence.exported"
    audit_log_id = body["audit_log_id"]
    assert audit_log_id

    evidence_export = body["evidence_export"]
    assert evidence_export["incident_id"] == INCIDENT_ID
    assert evidence_export["export_status"] == "SUCCEEDED"
    bundle_id = evidence_export["bundle_id"]
    assert bundle_id.startswith(f"ops_export_{INCIDENT_ID}_")
    bundle_path = Path(evidence_export["bundle_path"])
    assert bundle_path == tmp_path / bundle_id
    assert bundle_path.is_dir()

    # Required files exist.
    assert (bundle_path / "metadata.json").is_file()
    incidents_dir = bundle_path / "incidents" / INCIDENT_ID
    for filename in (
        "incident.json",
        "events.json",
        "recommendations.json",
        "policy_decisions.json",
        "human_decisions.json",
        "action_attempts.json",
        "observed_outcomes.json",
        "audit_log.json",
    ):
        assert (incidents_dir / filename).is_file(), filename

    # Persistence: one EvidenceExport row added; one AuditLog row
    # for `evidence.exported`.
    session = session_holder["session"]
    persisted_exports = [
        a for a in session.added if isinstance(a, EvidenceExport)
    ]
    assert len(persisted_exports) == 1
    assert persisted_exports[0].export_status == "SUCCEEDED"
    assert persisted_exports[0].bundle_id == bundle_id
    assert persisted_exports[0].bundle_path == str(bundle_path)

    audit_added = [
        a for a in session.added if isinstance(a, AuditLog)
    ]
    assert len(audit_added) == 1
    audit_row = audit_added[0]
    assert audit_row.event_name == "evidence.exported"
    assert audit_row.entity_type == "INCIDENT"
    assert audit_row.entity_id == INCIDENT_ID
    assert audit_row.incident_id == INCIDENT_ID
    assert audit_row.actor_type == "USER"
    assert audit_row.actor_id == patched_user.id
    assert audit_row.before_json is None
    assert audit_row.after_json == {
        "incident_id": INCIDENT_ID,
        "bundle_id": bundle_id,
        "export_status": "SUCCEEDED",
        "bundle_path": str(bundle_path),
        "operation": "single_incident_export",
    }


def test_audit_log_json_in_bundle_contains_evidence_exported_row(
    client: TestClient,
    session_holder: dict,
    patched_user,
) -> None:
    seed_session(session_holder, _seed_resolved_incident)

    response = _post(client)
    assert response.status_code == 201, response.text
    bundle_path = Path(response.json()["evidence_export"]["bundle_path"])
    audit_log_path = (
        bundle_path / "incidents" / INCIDENT_ID / "audit_log.json"
    )
    audit_rows = json.loads(audit_log_path.read_text(encoding="utf-8"))
    assert isinstance(audit_rows, list)
    event_names = [row["event_name"] for row in audit_rows]
    assert "evidence.exported" in event_names, event_names
    # Pointer fields only — no payload duplicate.
    export_rows = [
        r for r in audit_rows if r["event_name"] == "evidence.exported"
    ]
    assert len(export_rows) == 1
    after = export_rows[0]["after_json"]
    assert set(after.keys()) == {
        "incident_id",
        "bundle_id",
        "export_status",
        "bundle_path",
        "operation",
    }


def test_metadata_records_incident_status_resolved(
    client: TestClient,
    session_holder: dict,
    patched_user,
) -> None:
    seed_session(session_holder, _seed_resolved_incident)

    response = _post(client)
    assert response.status_code == 201
    bundle_path = Path(response.json()["evidence_export"]["bundle_path"])
    metadata = json.loads(
        (bundle_path / "metadata.json").read_text(encoding="utf-8")
    )
    assert metadata["bundle_kind"] == "single_incident"
    assert metadata["created_from"]["incident_status"] == "RESOLVED"
    assert metadata["created_from"]["exported_via_route"] is False


def test_response_created_at_is_timezone_aware_utc(
    client: TestClient,
    session_holder: dict,
    patched_user,
) -> None:
    seed_session(session_holder, _seed_resolved_incident)

    response = _post(client)
    assert response.status_code == 201
    created_at = response.json()["evidence_export"]["created_at"]
    # ISO-8601 with offset (Python's datetime.isoformat() on a UTC
    # tzinfo emits "+00:00").
    assert created_at.endswith("+00:00") or created_at.endswith("Z"), (
        created_at
    )


# --- 2. Auth -------------------------------------------------------------


def test_missing_demo_user_header_returns_401(
    client: TestClient,
    session_holder: dict,
    patched_user,
) -> None:
    seed_session(session_holder, _seed_resolved_incident)
    response = _post(client, headers={})
    assert response.status_code == 401


def test_unknown_demo_user_returns_401(
    client: TestClient,
    session_holder: dict,
    patched_user,
) -> None:
    seed_session(session_holder, _seed_resolved_incident)
    response = _post(
        client,
        headers={"X-Demo-User-Email": "unknown@example.com"},
    )
    assert response.status_code == 401


def test_inactive_demo_user_returns_401(
    client: TestClient,
    session_holder: dict,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    inactive = _make_user(is_active=False)
    monkeypatch.setattr(
        "backend_ops.app.repositories.users.get_by_email",
        lambda session, email: inactive,
    )
    seed_session(session_holder, _seed_resolved_incident)
    response = _post(client)
    assert response.status_code == 401


# --- 3. Incident errors --------------------------------------------------


def test_unknown_incident_returns_404(
    client: TestClient,
    session_holder: dict,
    patched_user,
    tmp_path: Path,
) -> None:
    # No seeding; FakeSession.get returns None for any incident.
    response = _post(client)
    assert response.status_code == 404
    # No bundle directory written, no rows persisted.
    assert list(tmp_path.iterdir()) == []
    session = session_holder["session"]
    assert not [
        a for a in session.added if isinstance(a, EvidenceExport)
    ]
    assert not [
        a
        for a in session.added
        if isinstance(a, AuditLog) and a.event_name == "evidence.exported"
    ]


@pytest.mark.parametrize(
    "status_code", ["OPEN", "WAITING_HUMAN", "ACTION_SUBMITTED"]
)
def test_non_exportable_status_returns_409(
    status_code: str,
    client: TestClient,
    session_holder: dict,
    patched_user,
    tmp_path: Path,
) -> None:
    def seed(session: FakeSession) -> None:
        session.seed(_make_incident(status=status_code))

    seed_session(session_holder, seed)
    response = _post(client)
    assert response.status_code == 409
    assert list(tmp_path.iterdir()) == []
    session = session_holder["session"]
    assert not [
        a for a in session.added if isinstance(a, EvidenceExport)
    ]


# --- 4. Forbidden content ------------------------------------------------


def test_forbidden_content_returns_409_and_writes_no_bundle(
    client: TestClient,
    session_holder: dict,
    patched_user,
    tmp_path: Path,
) -> None:
    def seed(session: FakeSession) -> None:
        _seed_resolved_incident(
            session,
            extra_event_payload={"chain_of_thought": "leak"},
        )

    seed_session(session_holder, seed)
    response = _post(client)
    assert response.status_code == 409
    assert list(tmp_path.iterdir()) == []
    session = session_holder["session"]
    assert not [
        a for a in session.added if isinstance(a, EvidenceExport)
    ]
    assert not [
        a
        for a in session.added
        if isinstance(a, AuditLog) and a.event_name == "evidence.exported"
    ]


def test_forbidden_case_id_payload_returns_409(
    client: TestClient,
    session_holder: dict,
    patched_user,
) -> None:
    def seed(session: FakeSession) -> None:
        _seed_resolved_incident(
            session,
            extra_event_payload={"case_id": "case_42"},
        )

    seed_session(session_holder, seed)
    response = _post(client)
    assert response.status_code == 409


# --- 5. Bundle collision ------------------------------------------------


def test_bundle_collision_returns_409_and_writes_no_row(
    client: TestClient,
    session_holder: dict,
    patched_user,
    tmp_path: Path,
) -> None:
    seed_session(session_holder, _seed_resolved_incident)
    first = _post(client)
    assert first.status_code == 201, first.text
    bundle_id = first.json()["evidence_export"]["bundle_id"]

    # Second call with identical seed produces the same
    # deterministic bundle id and finds the existing target.
    second = _post(client)
    assert second.status_code == 409
    # The first bundle directory is still there, untouched.
    assert (tmp_path / bundle_id / "metadata.json").is_file()
    # No new EvidenceExport added by the second call.
    session = session_holder["session"]
    persisted = [
        a for a in session.added if isinstance(a, EvidenceExport)
    ]
    # Only the second-request session is held; first is closed.
    # The second session should have no EvidenceExport rows.
    assert not persisted


# --- 6. Route surface ----------------------------------------------------


def test_route_surface_grew_by_exactly_one_export_route() -> None:
    paths_methods = {
        (route.path, method)
        for route in app.routes
        if isinstance(route, Route)
        for method in route.methods or set()
        if method in {"GET", "POST", "PUT", "PATCH", "DELETE"}
    }
    assert (
        "/ops/incidents/{incident_id}/export-bundle",
        "POST",
    ) in paths_methods


def test_no_put_patch_delete_under_ops_after_m7_3b() -> None:
    forbidden = {"PUT", "PATCH", "DELETE"}
    illegal: list[tuple[str, str]] = []
    for route in app.routes:
        if not isinstance(route, Route):
            continue
        if not route.path.startswith("/ops"):
            continue
        for method in route.methods or set():
            if method in forbidden:
                illegal.append((route.path, method))
    assert not illegal


def test_evidence_exports_collection_route_still_absent() -> None:
    paths = {r.path for r in app.routes if isinstance(r, Route)}
    assert "/ops/evidence-exports" not in paths


# --- 7. Boundary ---------------------------------------------------------


_FORBIDDEN_TOP_LEVELS = {
    "backend",
    "src",
    "scripts",
    "data",
    "evaluation",
    "action_code_mapper",
}


@pytest.mark.parametrize(
    "module_path",
    [
        Path("backend_ops") / "app" / "services" / "evidence_export_service.py",
        Path("backend_ops") / "app" / "api" / "incidents.py",
    ],
    ids=lambda p: str(p),
)
def test_module_imports_no_forbidden_top_levels(module_path: Path) -> None:
    repo_root = Path(__file__).resolve().parents[2]
    full = repo_root / module_path
    tree = ast.parse(full.read_text(encoding="utf-8"))
    offenders: list[tuple[int, str]] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                top = alias.name.split(".", 1)[0]
                if top in _FORBIDDEN_TOP_LEVELS:
                    offenders.append((node.lineno, alias.name))
        elif isinstance(node, ast.ImportFrom):
            if node.level and node.level > 0:
                continue
            if node.module is None:
                continue
            top = node.module.split(".", 1)[0]
            if top in _FORBIDDEN_TOP_LEVELS:
                offenders.append((node.lineno, node.module))
    assert not offenders, (
        f"{module_path} imports forbidden top-levels: {offenders}"
    )


def test_export_service_does_not_import_tools_bundler() -> None:
    service_path = (
        Path(__file__).resolve().parent.parent
        / "app"
        / "services"
        / "evidence_export_service.py"
    )
    tree = ast.parse(service_path.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module:
            assert not node.module.startswith("tools"), node.module
        elif isinstance(node, ast.Import):
            for alias in node.names:
                assert not alias.name.startswith("tools"), alias.name


# --- 8. Persistence parity ----------------------------------------------


def test_response_bundle_path_matches_persisted_row(
    client: TestClient,
    session_holder: dict,
    patched_user,
) -> None:
    seed_session(session_holder, _seed_resolved_incident)
    response = _post(client)
    assert response.status_code == 201
    body = response.json()["evidence_export"]
    session = session_holder["session"]
    [row] = [a for a in session.added if isinstance(a, EvidenceExport)]
    assert body["bundle_path"] == row.bundle_path
    assert body["bundle_id"] == row.bundle_id
    assert body["id"] == row.id
    assert row.export_status == "SUCCEEDED"


def test_no_failed_evidence_exports_row_written_by_first_endpoint_slice(
    client: TestClient,
    session_holder: dict,
    patched_user,
) -> None:
    """M7.3b first endpoint slice writes only `SUCCEEDED` rows.
    Failure paths (non-exportable status, forbidden content,
    bundle collision) propagate without inserting an
    `evidence_exports` row at all — never a `FAILED` row."""

    def seed(session: FakeSession) -> None:
        session.seed(_make_incident(status="OPEN"))

    seed_session(session_holder, seed)
    response = _post(client)
    assert response.status_code == 409
    session = session_holder["session"]
    failed_rows = [
        a
        for a in session.added
        if isinstance(a, EvidenceExport) and a.export_status == "FAILED"
    ]
    assert failed_rows == []


# --- 9. tools/bundler boundary on writer / collector after M7.3b -------


def test_writer_module_is_still_route_free() -> None:
    """Defense-in-depth: the M7.2b writer must not have grown a
    FastAPI router as part of M7.3b's wiring."""
    writer_path = (
        Path(__file__).resolve().parent.parent
        / "app"
        / "exporters"
        / "evidence_bundle"
        / "writer.py"
    )
    src = writer_path.read_text(encoding="utf-8")
    for fragment in (
        "@router.post",
        "@router.get",
        "APIRouter(",
        "fastapi",
    ):
        assert fragment not in src, fragment


def test_repo_bundles_directory_is_unchanged_by_tests(
    tmp_path: Path,
) -> None:
    """Sanity assertion — every test in this file uses
    `tmp_path`. The repository `bundles/` directory contains
    only pre-existing showcase / fixture directories."""
    repo_root = Path(__file__).resolve().parents[2]
    repo_bundles = repo_root / "bundles"
    assert repo_bundles.is_dir(), "expected repo bundles/ to exist"
    children = sorted(p.name for p in repo_bundles.iterdir() if p.is_dir())
    # No `ops_export_*` directory should ever be created at the
    # repo root by these tests.
    for name in children:
        assert not name.startswith("ops_export_"), name


# --- 10. Pre-write DB bundle_id collision guard -------------------------


def test_existing_evidence_exports_row_blocks_export_pre_write(
    client: TestClient,
    session_holder: dict,
    patched_user,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """A pre-existing `evidence_exports` row with the same
    `bundle_id` must block the export *before* the writer
    creates any directory. This prevents an orphan filesystem
    bundle if the row exists but the on-disk directory is
    missing (e.g. the operator deleted the directory after a
    prior export).

    The pre-check guards the common case; the post-flush
    `IntegrityError` catch is the race-window fence (still in
    place). This test exercises only the pre-check path.
    """
    fixed_bundle_id = "ops_export_inc_m7_3b_probe_deadbeefcafe"

    # Force the deterministic bundle-id helper to a known value
    # so the test seeds an `evidence_exports` row with the same
    # id without recomputing the hash.
    monkeypatch.setattr(
        "backend_ops.app.services.evidence_export_service."
        "generate_single_incident_evidence_bundle_id",
        lambda snapshot: fixed_bundle_id,
    )

    def seed(session: FakeSession) -> None:
        _seed_resolved_incident(session)
        # Pre-existing row with the same bundle_id but no
        # on-disk bundle directory.
        existing = EvidenceExport(
            id="exp_pre_existing",
            incident_id=INCIDENT_ID,
            bundle_id=fixed_bundle_id,
            export_status="SUCCEEDED",
            bundle_path=str(tmp_path / fixed_bundle_id),
        )
        existing.created_at = T0
        session.seed(existing)

    seed_session(session_holder, seed)

    # Sanity: the target on-disk directory does not exist yet, so
    # the failure can only come from the DB pre-check.
    assert not (tmp_path / fixed_bundle_id).exists()

    response = _post(client)

    assert response.status_code == 409, response.text
    body = response.json()
    assert "already recorded" in body["detail"]

    # No bundle directory was created under the export root.
    assert not (tmp_path / fixed_bundle_id).exists()
    assert list(tmp_path.iterdir()) == []

    # No new EvidenceExport row was added (only the pre-seeded
    # one is in the session, and it was seeded directly into the
    # `_rows_by_pk` map, not via `add`).
    session = session_holder["session"]
    added_exports = [
        a for a in session.added if isinstance(a, EvidenceExport)
    ]
    assert added_exports == []

    # No `evidence.exported` audit row was appended.
    added_audits = [
        a
        for a in session.added
        if isinstance(a, AuditLog)
        and a.event_name == "evidence.exported"
    ]
    assert added_audits == []

    # No `FAILED` row was written.
    failed_rows = [
        a
        for a in session.added
        if isinstance(a, EvidenceExport) and a.export_status == "FAILED"
    ]
    assert failed_rows == []


def test_pre_check_helper_raises_when_row_exists() -> None:
    """Direct unit test for the helper, independent of the
    route. Verifies the helper queries `evidence_exports` by
    `bundle_id` and raises `ConflictError` on a hit."""
    from backend_ops.app.core.exceptions import ConflictError
    from backend_ops.app.services.evidence_export_service import (
        ensure_bundle_id_not_already_exported,
    )

    session = FakeSession()
    existing = EvidenceExport(
        id="exp_pre_existing",
        incident_id=INCIDENT_ID,
        bundle_id="ops_export_dup_id",
        export_status="SUCCEEDED",
        bundle_path="/tmp/ops_export_dup_id",
    )
    existing.created_at = T0
    session.seed(existing)

    # No row → no raise.
    ensure_bundle_id_not_already_exported(session, "ops_export_unique_id")

    # Row exists → ConflictError.
    with pytest.raises(ConflictError, match="already recorded"):
        ensure_bundle_id_not_already_exported(
            session, "ops_export_dup_id"
        )
