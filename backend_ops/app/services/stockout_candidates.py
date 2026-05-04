"""M6.5 stockout candidate detector — pure, route-free, write-free.

Identifies low-stock inventory rows for a configurable-twin supply
network and produces deterministic candidate objects that a future
M6.6 incident-generation slice can lift into `incidents` rows.

Detector rule:

    An inventory row is a stockout candidate when
    `quantity_on_hand <= reorder_point`. Rows whose `reorder_point`
    is NULL are NOT eligible — there is no operator-configured
    threshold to compare against.

Severity hint:

    HIGH    if `safety_stock` is set and
            `quantity_on_hand <= safety_stock`
    MEDIUM  otherwise (including the case where `safety_stock` is
            NULL).

Per the M6.5 contract this module is **pure**:

- no DB write, no commit, no rollback, no flush;
- no audit row, no incident write, no event append;
- no HTTP route registration;
- no LLM provider, no API key, no model call;
- no `random`, no `uuid.uuid4`, no wall-clock time;
- no L1 research-core read (`data/cases/`, `evaluation.py`,
  `src/evaluation.py`, `action_code_mapper.py`,
  `src/action_code_mapper.py`).

It uses one DB read seam (the existing M6.4 inventory list helper
plus the existing `get_supply_network_or_raise`) and otherwise
operates on plain Python data.

Per ADR-003 this service does not commit / rollback; the FastAPI
request-time DB dependency owns transaction boundaries when the
detector runs inside a request. The detector is also safe to call
from a script or unit test session without a transaction.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final

from sqlalchemy.orm import Session

from backend_ops.app.models.network import Inventory
from backend_ops.app.repositories import networks as networks_repo
from backend_ops.app.services.networks import get_supply_network_or_raise

# --- Closed vocabulary ---------------------------------------------------

#: The only reason code the detector emits in v0.1.
REASON_INVENTORY_BELOW_REORDER_POINT: Final = (
    "INVENTORY_BELOW_REORDER_POINT"
)

SEVERITY_HINT_HIGH: Final = "HIGH"
SEVERITY_HINT_MEDIUM: Final = "MEDIUM"

STOCKOUT_CANDIDATE_SEVERITY_HINTS: Final[tuple[str, ...]] = (
    SEVERITY_HINT_HIGH,
    SEVERITY_HINT_MEDIUM,
)

STOCKOUT_CANDIDATE_REASON_CODES: Final[tuple[str, ...]] = (
    REASON_INVENTORY_BELOW_REORDER_POINT,
)

#: Stable prefix for `candidate_id`. Matches the project's
#: prefix-then-payload id style (`inc_...`, `evt_...`, `aud_...`,
#: `net_...`).
STOCKOUT_CANDIDATE_ID_PREFIX: Final = "stockout_candidate"


# --- Candidate dataclass --------------------------------------------------


@dataclass(frozen=True)
class StockoutCandidate:
    """Closed-shape candidate produced by the M6.5 detector.

    `frozen=True` so a downstream caller cannot accidentally mutate
    a returned candidate — the detector promises identical output
    for identical input. The matching Pydantic shape lives at
    `backend_ops.app.schemas.stockout_candidates.StockoutCandidateRead`
    and is `from_attributes=True`-validated, so a route that
    eventually exposes these will round-trip through
    `StockoutCandidateRead.model_validate(candidate)`.
    """

    candidate_id: str
    network_id: str
    warehouse_id: str
    sku: str
    quantity_on_hand: float
    reorder_point: float
    safety_stock: float | None
    shortage_units: float
    severity_hint: str
    reason_code: str


# --- Internal helpers -----------------------------------------------------


def _make_candidate_id(
    *, network_id: str, warehouse_id: str, sku: str
) -> str:
    """Build a deterministic candidate id from the row coordinates.

    The format is intentionally legible (no hashing) so a reviewer
    can grep for `stockout_candidate_<network>_<warehouse>_<sku>`
    in the DB or audit timeline once a future M6.6 slice persists
    candidates as incidents. Matches the project's
    `<prefix>_<deterministic-payload>` id style.
    """
    return (
        f"{STOCKOUT_CANDIDATE_ID_PREFIX}_"
        f"{network_id}_{warehouse_id}_{sku}"
    )


def _classify_severity(
    *, quantity_on_hand: float, safety_stock: float | None
) -> str:
    """Return `HIGH` when stock has dropped at or below the
    operator-configured safety floor; `MEDIUM` otherwise."""
    if safety_stock is not None and quantity_on_hand <= safety_stock:
        return SEVERITY_HINT_HIGH
    return SEVERITY_HINT_MEDIUM


def _compute_shortage_units(
    *, quantity_on_hand: float, reorder_point: float
) -> float:
    """Non-negative gap between the current on-hand stock and the
    reorder point. Always `>= 0` for candidate rows because the
    detector is only invoked when
    `quantity_on_hand <= reorder_point`.
    """
    return max(reorder_point - quantity_on_hand, 0.0)


def _build_candidate_from_inventory(row: Inventory) -> StockoutCandidate:
    assert row.reorder_point is not None, (
        "_build_candidate_from_inventory requires a non-null "
        "reorder_point; the caller must filter NULL rows out."
    )
    return StockoutCandidate(
        candidate_id=_make_candidate_id(
            network_id=row.network_id,
            warehouse_id=row.warehouse_id,
            sku=row.sku,
        ),
        network_id=row.network_id,
        warehouse_id=row.warehouse_id,
        sku=row.sku,
        quantity_on_hand=float(row.quantity_on_hand),
        reorder_point=float(row.reorder_point),
        safety_stock=(
            float(row.safety_stock) if row.safety_stock is not None else None
        ),
        shortage_units=_compute_shortage_units(
            quantity_on_hand=float(row.quantity_on_hand),
            reorder_point=float(row.reorder_point),
        ),
        severity_hint=_classify_severity(
            quantity_on_hand=float(row.quantity_on_hand),
            safety_stock=(
                float(row.safety_stock)
                if row.safety_stock is not None
                else None
            ),
        ),
        reason_code=REASON_INVENTORY_BELOW_REORDER_POINT,
    )


# --- Public service ------------------------------------------------------


def detect_stockout_candidates(
    session: Session, network_id: str
) -> list[StockoutCandidate]:
    """Return the deterministic stockout-candidate list for a network.

    Behaviour:

    - Verify the parent supply network exists. Unknown `network_id`
      raises the existing `NotFoundError` (mapped to 404 by the
      app-level handler when called from a route).
    - Read the network's inventory rows via the existing M6.4
      repository helper.
    - Drop rows whose `reorder_point IS NULL` — without an
      operator-configured threshold, no candidate is produced.
    - Drop rows whose `quantity_on_hand > reorder_point` — those
      are not low-stock.
    - Build a `StockoutCandidate` for each remaining row.
    - Sort by `(warehouse_id, sku)` so successive calls return the
      same list shape.

    Pure read. No write, no audit, no incident, no commit /
    rollback. An empty list is the valid "everything is fine"
    answer.
    """
    get_supply_network_or_raise(session, network_id)
    inventory_rows = networks_repo.list_inventory_for_network(
        session, network_id
    )

    candidates: list[StockoutCandidate] = []
    for row in inventory_rows:
        if row.reorder_point is None:
            continue
        if row.quantity_on_hand > row.reorder_point:
            continue
        candidates.append(_build_candidate_from_inventory(row))

    candidates.sort(key=lambda c: (c.warehouse_id, c.sku))
    return candidates
