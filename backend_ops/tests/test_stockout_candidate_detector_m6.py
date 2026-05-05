"""M6.5 Stockout Candidate Detector tests.

Pure-Python — no live Postgres. The detector reads inventory rows
through the existing M6.4 repo helper plus the M6.2 parent lookup,
both monkeypatched in these tests so the service exercises its
real logic without a DB.

Coverage areas (mirroring the M6.5 prompt):

A. Detector over M6.3 seeded fixture
B. Empty candidate behaviour
C. Missing reorder_point
D. Parent not found
E. Determinism
F. Sorting
G. No side effects
H. Boundary
I. Schema tests
"""

from __future__ import annotations

import ast
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError
from starlette.routing import Route

from backend_ops.app.core.exceptions import NotFoundError
from backend_ops.app.main import app
from backend_ops.app.models.network import Inventory, SupplyNetwork
from backend_ops.app.models.operations import AuditLog, Event, Incident
from backend_ops.app.schemas.stockout_candidates import (
    ListStockoutCandidatesResponse,
    StockoutCandidateRead,
)
from backend_ops.app.services import stockout_candidates as detector_service
from backend_ops.app.services.stockout_candidates import (
    REASON_INVENTORY_BELOW_REORDER_POINT,
    SEVERITY_HINT_HIGH,
    SEVERITY_HINT_MEDIUM,
    STOCKOUT_CANDIDATE_ID_PREFIX,
    STOCKOUT_CANDIDATE_REASON_CODES,
    STOCKOUT_CANDIDATE_SEVERITY_HINTS,
    StockoutCandidate,
    detect_stockout_candidates,
)


T0 = datetime(2026, 5, 4, 12, 0, 0, tzinfo=timezone.utc)
NETWORK_ID = "net_demo_stockout"
ORG_ID = "org_demo_control_tower"

DETECTOR_MODULE_PATH = (
    Path(__file__).resolve().parent.parent
    / "app"
    / "services"
    / "stockout_candidates.py"
)
SCHEMA_MODULE_PATH = (
    Path(__file__).resolve().parent.parent
    / "app"
    / "schemas"
    / "stockout_candidates.py"
)


# ---------------------------------------------------------------------------
# Fake session — pure detector tests use a session double the
# `detect_stockout_candidates` service never actually consults
# (every interaction is monkeypatched). It still implements
# `add` / `commit` / `rollback` / `flush` / `close` so a side-effect
# test can assert nothing was called.
# ---------------------------------------------------------------------------


class FakeSession:
    def __init__(self) -> None:
        self.added: list[Any] = []
        self.flush_count = 0
        self.commit_count = 0
        self.rollback_count = 0
        self.closed = False

    def add(self, obj: Any) -> None:
        self.added.append(obj)

    def flush(self) -> None:
        self.flush_count += 1

    def commit(self) -> None:
        self.commit_count += 1

    def rollback(self) -> None:
        self.rollback_count += 1

    def close(self) -> None:
        self.closed = True


# ---------------------------------------------------------------------------
# Row factories — match M6.3 deterministic fixture values
# ---------------------------------------------------------------------------


def _make_network(*, network_id: str = NETWORK_ID) -> SupplyNetwork:
    network = SupplyNetwork(
        id=network_id,
        organization_id=ORG_ID,
        name="Demo Stockout Network",
        description="seeded for M6.5 tests",
        is_active=True,
    )
    network.created_at = T0
    network.updated_at = T0
    return network


def _make_inventory(
    *,
    inv_id: str,
    warehouse_id: str,
    sku: str,
    quantity_on_hand: float,
    reorder_point: float | None,
    safety_stock: float | None,
    network_id: str = NETWORK_ID,
) -> Inventory:
    row = Inventory(
        id=inv_id,
        network_id=network_id,
        warehouse_id=warehouse_id,
        sku=sku,
        quantity_on_hand=quantity_on_hand,
        reorder_point=reorder_point,
        safety_stock=safety_stock,
    )
    row.created_at = T0
    row.updated_at = T0
    return row


def _seeded_inventory_set() -> list[Inventory]:
    """The exact M6.3 seeded inventory rows."""
    return [
        _make_inventory(
            inv_id="inv_demo_east_low",
            warehouse_id="wh_demo_east",
            sku="SKU_DEMO_LOW",
            quantity_on_hand=5.0,
            reorder_point=20.0,
            safety_stock=10.0,
        ),
        _make_inventory(
            inv_id="inv_demo_west_healthy",
            warehouse_id="wh_demo_west",
            sku="SKU_DEMO_HEALTHY",
            quantity_on_hand=200.0,
            reorder_point=50.0,
            safety_stock=25.0,
        ),
    ]


# ---------------------------------------------------------------------------
# Monkeypatch helpers
# ---------------------------------------------------------------------------


def _patch_network(
    monkeypatch: pytest.MonkeyPatch, network: SupplyNetwork | None
) -> None:
    monkeypatch.setattr(
        "backend_ops.app.repositories.networks.get_supply_network_by_id",
        lambda session, network_id: (
            network if network is not None and network.id == network_id else None
        ),
    )


def _patch_inventory(
    monkeypatch: pytest.MonkeyPatch, rows: list[Inventory]
) -> None:
    monkeypatch.setattr(
        "backend_ops.app.repositories.networks.list_inventory_for_network",
        lambda session, network_id: list(rows),
    )


# ---------------------------------------------------------------------------
# A. Detector over M6.3 seeded fixture
# ---------------------------------------------------------------------------


def test_seeded_fixture_produces_exactly_one_candidate(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _patch_network(monkeypatch, _make_network())
    _patch_inventory(monkeypatch, _seeded_inventory_set())

    candidates = detect_stockout_candidates(FakeSession(), NETWORK_ID)

    assert len(candidates) == 1
    only = candidates[0]
    assert only.network_id == NETWORK_ID
    assert only.warehouse_id == "wh_demo_east"
    assert only.sku == "SKU_DEMO_LOW"
    assert only.quantity_on_hand == 5.0
    assert only.reorder_point == 20.0
    assert only.safety_stock == 10.0
    assert only.shortage_units == 15.0
    # 5 ≤ 10 ⇒ at or below the safety floor ⇒ HIGH.
    assert only.severity_hint == SEVERITY_HINT_HIGH
    assert only.reason_code == REASON_INVENTORY_BELOW_REORDER_POINT
    assert (
        only.candidate_id
        == f"{STOCKOUT_CANDIDATE_ID_PREFIX}_{NETWORK_ID}_wh_demo_east_SKU_DEMO_LOW"
    )


def test_seeded_healthy_sku_is_not_a_candidate(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _patch_network(monkeypatch, _make_network())
    _patch_inventory(monkeypatch, _seeded_inventory_set())

    candidates = detect_stockout_candidates(FakeSession(), NETWORK_ID)
    skus = {c.sku for c in candidates}
    assert "SKU_DEMO_HEALTHY" not in skus


# ---------------------------------------------------------------------------
# B. Empty candidate behaviour
# ---------------------------------------------------------------------------


def test_all_above_reorder_point_returns_empty_list(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _patch_network(monkeypatch, _make_network())
    _patch_inventory(
        monkeypatch,
        [
            _make_inventory(
                inv_id="inv_a",
                warehouse_id="wh_demo_east",
                sku="SKU_OK_1",
                quantity_on_hand=100.0,
                reorder_point=10.0,
                safety_stock=5.0,
            ),
            _make_inventory(
                inv_id="inv_b",
                warehouse_id="wh_demo_west",
                sku="SKU_OK_2",
                quantity_on_hand=80.0,
                reorder_point=20.0,
                safety_stock=10.0,
            ),
        ],
    )

    assert detect_stockout_candidates(FakeSession(), NETWORK_ID) == []


def test_quantity_strictly_above_reorder_is_not_candidate(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _patch_network(monkeypatch, _make_network())
    _patch_inventory(
        monkeypatch,
        [
            _make_inventory(
                inv_id="inv_just_above",
                warehouse_id="wh_demo_east",
                sku="SKU_JUST_ABOVE",
                quantity_on_hand=11.0,
                reorder_point=10.0,
                safety_stock=None,
            ),
        ],
    )
    assert detect_stockout_candidates(FakeSession(), NETWORK_ID) == []


def test_quantity_exactly_at_reorder_point_is_candidate(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _patch_network(monkeypatch, _make_network())
    _patch_inventory(
        monkeypatch,
        [
            _make_inventory(
                inv_id="inv_exact",
                warehouse_id="wh_demo_east",
                sku="SKU_EXACT",
                quantity_on_hand=10.0,
                reorder_point=10.0,
                safety_stock=None,
            ),
        ],
    )
    candidates = detect_stockout_candidates(FakeSession(), NETWORK_ID)
    assert len(candidates) == 1
    assert candidates[0].shortage_units == 0.0


# ---------------------------------------------------------------------------
# C. Missing reorder_point
# ---------------------------------------------------------------------------


def test_null_reorder_point_is_not_a_candidate(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An inventory row without an operator-configured reorder
    point cannot be evaluated and must NOT produce a candidate.
    """
    _patch_network(monkeypatch, _make_network())
    _patch_inventory(
        monkeypatch,
        [
            _make_inventory(
                inv_id="inv_no_reorder",
                warehouse_id="wh_demo_east",
                sku="SKU_NO_REORDER",
                quantity_on_hand=0.0,  # zero — but no threshold to compare
                reorder_point=None,
                safety_stock=None,
            ),
        ],
    )
    assert detect_stockout_candidates(FakeSession(), NETWORK_ID) == []


def test_null_safety_stock_classifies_as_medium(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """`safety_stock IS NULL` falls back to MEDIUM even when the
    quantity is zero — the HIGH branch requires a non-null safety
    stock to compare against.
    """
    _patch_network(monkeypatch, _make_network())
    _patch_inventory(
        monkeypatch,
        [
            _make_inventory(
                inv_id="inv_no_safety",
                warehouse_id="wh_demo_east",
                sku="SKU_NO_SAFETY",
                quantity_on_hand=0.0,
                reorder_point=10.0,
                safety_stock=None,
            ),
        ],
    )
    candidates = detect_stockout_candidates(FakeSession(), NETWORK_ID)
    assert len(candidates) == 1
    assert candidates[0].severity_hint == SEVERITY_HINT_MEDIUM
    assert candidates[0].safety_stock is None


def test_quantity_above_safety_stock_classifies_as_medium(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _patch_network(monkeypatch, _make_network())
    _patch_inventory(
        monkeypatch,
        [
            _make_inventory(
                inv_id="inv_medium",
                warehouse_id="wh_demo_east",
                sku="SKU_MED",
                quantity_on_hand=15.0,
                reorder_point=20.0,
                safety_stock=10.0,
            ),
        ],
    )
    candidates = detect_stockout_candidates(FakeSession(), NETWORK_ID)
    assert len(candidates) == 1
    assert candidates[0].severity_hint == SEVERITY_HINT_MEDIUM


# ---------------------------------------------------------------------------
# D. Parent not found
# ---------------------------------------------------------------------------


def test_unknown_network_id_raises_not_found(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _patch_network(monkeypatch, None)
    _patch_inventory(monkeypatch, [])
    with pytest.raises(NotFoundError):
        detect_stockout_candidates(FakeSession(), "net_missing")


# ---------------------------------------------------------------------------
# E. Determinism
# ---------------------------------------------------------------------------


def test_repeated_calls_return_equal_candidate_lists(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _patch_network(monkeypatch, _make_network())
    _patch_inventory(monkeypatch, _seeded_inventory_set())

    first = detect_stockout_candidates(FakeSession(), NETWORK_ID)
    second = detect_stockout_candidates(FakeSession(), NETWORK_ID)
    assert first == second
    assert [c.candidate_id for c in first] == [c.candidate_id for c in second]


def test_candidate_id_format_is_deterministic(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _patch_network(monkeypatch, _make_network())
    _patch_inventory(monkeypatch, _seeded_inventory_set())
    candidates = detect_stockout_candidates(FakeSession(), NETWORK_ID)
    for c in candidates:
        assert c.candidate_id.startswith(f"{STOCKOUT_CANDIDATE_ID_PREFIX}_")
        # No UUID hex (32 hex chars after a `_`) sneaks in.
        assert "0123456789abcdef" not in c.candidate_id


# ---------------------------------------------------------------------------
# F. Sorting
# ---------------------------------------------------------------------------


def test_multiple_low_stock_rows_are_sorted_by_warehouse_then_sku(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    rows = [
        _make_inventory(
            inv_id="inv_west_b",
            warehouse_id="wh_demo_west",
            sku="SKU_B",
            quantity_on_hand=1.0,
            reorder_point=10.0,
            safety_stock=5.0,
        ),
        _make_inventory(
            inv_id="inv_east_b",
            warehouse_id="wh_demo_east",
            sku="SKU_B",
            quantity_on_hand=2.0,
            reorder_point=10.0,
            safety_stock=None,
        ),
        _make_inventory(
            inv_id="inv_east_a",
            warehouse_id="wh_demo_east",
            sku="SKU_A",
            quantity_on_hand=0.0,
            reorder_point=5.0,
            safety_stock=2.0,
        ),
    ]
    _patch_network(monkeypatch, _make_network())
    _patch_inventory(monkeypatch, rows)

    candidates = detect_stockout_candidates(FakeSession(), NETWORK_ID)
    keys = [(c.warehouse_id, c.sku) for c in candidates]
    assert keys == [
        ("wh_demo_east", "SKU_A"),
        ("wh_demo_east", "SKU_B"),
        ("wh_demo_west", "SKU_B"),
    ]


# ---------------------------------------------------------------------------
# G. No side effects
# ---------------------------------------------------------------------------


def test_detector_does_not_stage_incidents_events_audits(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _patch_network(monkeypatch, _make_network())
    rows = _seeded_inventory_set()
    _patch_inventory(monkeypatch, rows)
    session = FakeSession()
    detect_stockout_candidates(session, NETWORK_ID)
    forbidden_types = (Incident, Event, AuditLog, Inventory, SupplyNetwork)
    leaks = [obj for obj in session.added if isinstance(obj, forbidden_types)]
    assert leaks == []
    # Detector touches nothing on the session.
    assert session.added == []
    assert session.commit_count == 0
    assert session.rollback_count == 0
    assert session.flush_count == 0


def test_detector_does_not_mutate_inventory_rows(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _patch_network(monkeypatch, _make_network())
    rows = _seeded_inventory_set()
    snapshot = [
        (
            row.id,
            row.warehouse_id,
            row.sku,
            row.quantity_on_hand,
            row.reorder_point,
            row.safety_stock,
        )
        for row in rows
    ]
    _patch_inventory(monkeypatch, rows)
    detect_stockout_candidates(FakeSession(), NETWORK_ID)
    after = [
        (
            row.id,
            row.warehouse_id,
            row.sku,
            row.quantity_on_hand,
            row.reorder_point,
            row.safety_stock,
        )
        for row in rows
    ]
    assert snapshot == after


def test_detector_module_does_not_call_session_commit_or_rollback() -> None:
    source = DETECTOR_MODULE_PATH.read_text(encoding="utf-8")
    code = "\n".join(
        line for line in source.splitlines()
        if not line.lstrip().startswith("#")
    )
    assert "session.commit(" not in code
    assert "session.rollback(" not in code


# ---------------------------------------------------------------------------
# H. Boundary
# ---------------------------------------------------------------------------


_FORBIDDEN_TOP_LEVELS = {
    "backend",
    "src",
    "scripts",
    "tools",
    "data",
    "evaluation",
    "action_code_mapper",
    "openai",
    "anthropic",
    "cohere",
    "mistralai",
}


def _module_top_level(name: str) -> str:
    return name.split(".", 1)[0]


@pytest.mark.parametrize(
    "path",
    [DETECTOR_MODULE_PATH, SCHEMA_MODULE_PATH],
    ids=lambda p: p.name,
)
def test_module_does_not_import_forbidden_top_levels(path: Path) -> None:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    offenders: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                top = _module_top_level(alias.name)
                if top in _FORBIDDEN_TOP_LEVELS:
                    offenders.append(alias.name)
        elif isinstance(node, ast.ImportFrom):
            if node.level and node.level > 0:
                continue
            if node.module is None:
                continue
            top = _module_top_level(node.module)
            if top in _FORBIDDEN_TOP_LEVELS:
                offenders.append(node.module)
    assert not offenders, (
        f"{path.name} imports forbidden top-level module(s): {offenders}"
    )


def test_detector_module_does_not_register_a_router() -> None:
    source = DETECTOR_MODULE_PATH.read_text(encoding="utf-8")
    forbidden = (
        "APIRouter",
        "@router.get",
        "@router.post",
        "@router.put",
        "@router.patch",
        "@router.delete",
        "FastAPI(",
        "include_router",
    )
    for token in forbidden:
        assert token not in source, (
            f"M6.5 detector module must not register routes; "
            f"saw {token!r}."
        )


def test_schema_module_does_not_import_models_or_sqlalchemy() -> None:
    source = SCHEMA_MODULE_PATH.read_text(encoding="utf-8")
    tree = ast.parse(source)
    offenders: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name.startswith("backend_ops.app.models"):
                    offenders.append(alias.name)
                if alias.name == "sqlalchemy" or alias.name.startswith(
                    "sqlalchemy."
                ):
                    offenders.append(alias.name)
        elif isinstance(node, ast.ImportFrom):
            if node.level and node.level > 0:
                continue
            if node.module is None:
                continue
            if node.module.startswith("backend_ops.app.models"):
                offenders.append(node.module)
            if node.module == "sqlalchemy" or node.module.startswith(
                "sqlalchemy."
            ):
                offenders.append(node.module)
    assert not offenders, (
        f"schemas/stockout_candidates.py must not import from "
        f"SQLAlchemy or backend_ops.app.models; offenders: {offenders}"
    )


_M6_4_ROUTE_SURFACE: set[tuple[str, str]] = {
    ("/ops/health", "GET"),
    ("/ops/incidents", "POST"),
    ("/ops/incidents", "GET"),
    ("/ops/incidents/{incident_id}", "GET"),
    ("/ops/incidents/{incident_id}/events", "POST"),
    ("/ops/incidents/{incident_id}/status-transition", "POST"),
    ("/ops/incidents/{incident_id}/human-decision", "POST"),
    ("/ops/incidents/{incident_id}/audit", "GET"),
    ("/ops/incidents/{incident_id}/run-recommendation", "POST"),
    ("/ops/incidents/{incident_id}/execute-action", "POST"),
    ("/ops/incidents/{incident_id}/record-outcome", "POST"),
    ("/ops/networks", "POST"),
    ("/ops/networks", "GET"),
    ("/ops/networks/{network_id}", "GET"),
    ("/ops/networks/{network_id}/warehouses", "GET"),
    ("/ops/networks/{network_id}/inventory", "GET"),
    ("/ops/networks/{network_id}/suppliers", "GET"),
    ("/ops/networks/{network_id}/carriers", "GET"),
    ("/ops/networks/{network_id}/customer-zones", "GET"),
    ("/ops/networks/{network_id}/stockout-incidents", "POST"),
        # M6.9 — read-only stockout candidate list route.
        ("/ops/networks/{network_id}/stockout-candidates", "GET"),
        ("/ops/incidents/{incident_id}/export-bundle", "POST"),
}


def _observed_business_routes() -> set[tuple[str, str]]:
    business_methods = {"GET", "POST", "PUT", "PATCH", "DELETE"}
    framework_paths = {
        "/docs", "/redoc", "/openapi.json", "/docs/oauth2-redirect",
    }
    observed: set[tuple[str, str]] = set()
    for route in app.routes:
        if not isinstance(route, Route):
            continue
        if route.path in framework_paths:
            continue
        for method in route.methods or set():
            if method in business_methods:
                observed.add((route.path, method))
    return observed


def test_m6_5_does_not_change_route_surface() -> None:
    observed = _observed_business_routes()
    assert observed == _M6_4_ROUTE_SURFACE, (
        "After M6.9 the /ops surface is 21; the M6.5 detector did "
        "not register a route in this slice. "
        f"diff={observed ^ _M6_4_ROUTE_SURFACE}"
    )
    assert len(observed) == 22


@pytest.mark.parametrize("forbidden_method", ["PUT", "PATCH", "DELETE"])
def test_no_put_patch_delete_under_ops_after_m6_5(
    forbidden_method: str,
) -> None:
    illegal: list[tuple[str, str]] = []
    for route in app.routes:
        if not isinstance(route, Route):
            continue
        if not route.path.startswith("/ops"):
            continue
        for method in route.methods or set():
            if method == forbidden_method:
                illegal.append((route.path, method))
    assert not illegal, illegal


# ---------------------------------------------------------------------------
# I. Schema tests
# ---------------------------------------------------------------------------


def _candidate_dict(**overrides: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "candidate_id": "stockout_candidate_net_demo_stockout_wh_demo_east_SKU_DEMO_LOW",
        "network_id": NETWORK_ID,
        "warehouse_id": "wh_demo_east",
        "sku": "SKU_DEMO_LOW",
        "quantity_on_hand": 5.0,
        "reorder_point": 20.0,
        "safety_stock": 10.0,
        "shortage_units": 15.0,
        "severity_hint": "HIGH",
        "reason_code": "INVENTORY_BELOW_REORDER_POINT",
    }
    base.update(overrides)
    return base


def test_stockout_candidate_read_validates_seeded_shape() -> None:
    obj = StockoutCandidateRead.model_validate(_candidate_dict())
    assert obj.severity_hint == "HIGH"
    assert obj.reason_code == "INVENTORY_BELOW_REORDER_POINT"


def test_stockout_candidate_read_validates_from_dataclass_instance(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The Pydantic shape is `from_attributes=True`, so the
    detector's `StockoutCandidate` dataclass round-trips cleanly."""
    _patch_network(monkeypatch, _make_network())
    _patch_inventory(monkeypatch, _seeded_inventory_set())
    candidates = detect_stockout_candidates(FakeSession(), NETWORK_ID)
    assert len(candidates) == 1
    obj = StockoutCandidateRead.model_validate(candidates[0])
    assert obj.candidate_id == candidates[0].candidate_id
    assert obj.severity_hint in {"HIGH", "MEDIUM"}


@pytest.mark.parametrize(
    "field",
    [
        "quantity_on_hand",
        "reorder_point",
        "safety_stock",
        "shortage_units",
    ],
)
def test_stockout_candidate_read_rejects_negative_numerics(
    field: str,
) -> None:
    payload = _candidate_dict(**{field: -1.0})
    with pytest.raises(ValidationError):
        StockoutCandidateRead.model_validate(payload)


@pytest.mark.parametrize(
    "bad_value", ["LOW", "CRITICAL", "high", "", None]
)
def test_stockout_candidate_read_rejects_invalid_severity_hint(
    bad_value: Any,
) -> None:
    with pytest.raises(ValidationError):
        StockoutCandidateRead.model_validate(
            _candidate_dict(severity_hint=bad_value)
        )


@pytest.mark.parametrize(
    "bad_value",
    [
        "INVENTORY_OK",
        "STOCKOUT_DETECTED",
        "inventory_below_reorder_point",
        "",
        None,
    ],
)
def test_stockout_candidate_read_rejects_invalid_reason_code(
    bad_value: Any,
) -> None:
    with pytest.raises(ValidationError):
        StockoutCandidateRead.model_validate(
            _candidate_dict(reason_code=bad_value)
        )


@pytest.mark.parametrize(
    "stray_field,stray_value",
    [
        ("oracle_truth_id", "ot_x"),
        ("case_id", "case_x"),
        ("evaluation_id", "ev_x"),
        ("llm_response", {"text": "leak"}),
        ("chain_of_thought", "leak"),
        ("incident_id", "inc_x"),
        ("audit_log_id", "aud_x"),
        ("created_at", "2026-05-04T12:00:00Z"),
    ],
)
def test_stockout_candidate_read_rejects_stray_fields(
    stray_field: str, stray_value: Any
) -> None:
    payload = _candidate_dict()
    payload[stray_field] = stray_value
    with pytest.raises(ValidationError):
        StockoutCandidateRead.model_validate(payload)


def test_stockout_candidate_read_safety_stock_optional() -> None:
    obj = StockoutCandidateRead.model_validate(
        _candidate_dict(safety_stock=None, severity_hint="MEDIUM")
    )
    assert obj.safety_stock is None


def test_list_response_carries_count_and_extra_forbid() -> None:
    candidate = StockoutCandidateRead.model_validate(_candidate_dict())
    response = ListStockoutCandidatesResponse(
        network_id=NETWORK_ID,
        candidates=[candidate],
        count=1,
    )
    assert response.count == 1
    with pytest.raises(ValidationError):
        ListStockoutCandidatesResponse.model_validate(
            {
                "network_id": NETWORK_ID,
                "candidates": [_candidate_dict()],
                "count": 1,
                "stray": "leak",
            }
        )


# ---------------------------------------------------------------------------
# Closed-vocabulary cross-checks
# ---------------------------------------------------------------------------


def test_closed_severity_vocabulary_matches_literal() -> None:
    from typing import get_args

    from backend_ops.app.schemas.stockout_candidates import (
        StockoutCandidateSeverityHint,
    )

    assert tuple(get_args(StockoutCandidateSeverityHint)) == (
        STOCKOUT_CANDIDATE_SEVERITY_HINTS
    )


def test_closed_reason_vocabulary_matches_literal() -> None:
    from typing import get_args

    from backend_ops.app.schemas.stockout_candidates import (
        StockoutCandidateReasonCode,
    )

    assert tuple(get_args(StockoutCandidateReasonCode)) == (
        STOCKOUT_CANDIDATE_REASON_CODES
    )


def test_stockout_candidate_dataclass_is_frozen() -> None:
    candidate = StockoutCandidate(
        candidate_id="stockout_candidate_x",
        network_id="net_x",
        warehouse_id="wh_x",
        sku="SKU_X",
        quantity_on_hand=0.0,
        reorder_point=1.0,
        safety_stock=None,
        shortage_units=1.0,
        severity_hint="MEDIUM",
        reason_code=REASON_INVENTORY_BELOW_REORDER_POINT,
    )
    import dataclasses

    with pytest.raises(dataclasses.FrozenInstanceError):
        candidate.severity_hint = "HIGH"  # type: ignore[misc]
