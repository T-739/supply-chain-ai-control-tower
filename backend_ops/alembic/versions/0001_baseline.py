"""baseline (no-op).

Revision ID: 0001_baseline
Revises:
Create Date: 2026-05-01 00:00:00

M1.4 baseline migration. Establishes the `alembic_version` row in the
target database without creating any application table. Application
tables arrive from M1.5 (identity tables) and M1.6 (initial ops
tables).

This revision MUST stay empty. Do not append `op.create_table(...)`,
`op.add_column(...)`, `op.execute(...)`, or any other DDL here — new
schema goes in a new revision. Tests under
`backend_ops/tests/test_alembic_scaffold.py` enforce that.
"""

from __future__ import annotations

from typing import Sequence, Union

# revision identifiers, used by Alembic.
revision: str = "0001_baseline"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Intentionally empty. See module docstring.
    pass


def downgrade() -> None:
    # Intentionally empty.
    pass
