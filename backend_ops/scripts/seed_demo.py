"""CLI: seed deterministic demo data into the Operations API DB.

Usage:

    OPS_DATABASE_URL='postgresql+psycopg://control_tower:control_tower@localhost:5432/control_tower' \\
    python3 -m backend_ops.scripts.seed_demo

Exit codes:
    0 — seed completed successfully (rows upserted via session.merge).
    2 — OPS_DATABASE_URL is missing; nothing was attempted.

The script is offline tooling, not part of the FastAPI request path.
It does not import or read the L1 research core
(`data/cases/`, `evaluation.py`, `action_code_mapper.py`).
"""

from __future__ import annotations

import sys

from backend_ops.app.core.settings import OPS_DATABASE_URL_ENV, get_settings
from backend_ops.app.db.session import session_scope
from backend_ops.app.seed.demo_seed import seed_database


def main() -> int:
    settings = get_settings()
    if not settings.database_url:
        print(
            f"{OPS_DATABASE_URL_ENV} is not set. The seed CLI requires "
            "an explicit Postgres URL, e.g.:\n"
            "  export OPS_DATABASE_URL="
            "'postgresql+psycopg://control_tower:control_tower@"
            "localhost:5432/control_tower'\n"
            "See backend_ops/.env.example.",
            file=sys.stderr,
        )
        return 2

    with session_scope(settings.database_url) as session:
        summary = seed_database(session)

    print("Seeded demo data:")
    for key in (
        "organizations",
        "roles",
        "users",
        "incidents",
        "events",
        "audit_logs",
        # M3.9b prompt-version registry.
        "prompt_versions",
        # M6.3 configurable-twin readiness fixtures.
        "supply_networks",
        "suppliers",
        "warehouses",
        "carriers",
        "customer_zones",
        "inventory",
        "cost_policies",
        "sla_policies",
    ):
        # Defensive .get() — older summaries may omit later keys when
        # the seed module is re-imported in a long-lived shell.
        if key in summary:
            print(f"  {key} upserted: {summary[key]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
