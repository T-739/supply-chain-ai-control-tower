"""audit_logs append-only DB hardening v1.

Revision ID: 0004_audit_logs_append_only
Revises: 0003_initial_ops_tables
Create Date: 2026-05-03 00:00:00

The revision identifier is intentionally short — Alembic stores it
in `alembic_version.version_num` which is `VARCHAR(32)` on
PostgreSQL, so any revision id longer than 32 characters fails
`alembic upgrade head` with
`value too long for type character varying(32)`. The trigger
function and trigger names are unaffected by this length limit and
keep their original descriptive forms.

Per `PRODUCTIZATION_BOUNDARY.md` §2.8 the audit log is append-only.
Up to and including M2.9 that contract was enforced only at the
service / repository layer (no `update`/`delete` helpers exist on
`audit_logs_repo`, no service path mutates an existing row). M2.10
adds the third leg: a PostgreSQL trigger that aborts any UPDATE or
DELETE against `audit_logs`, so even raw SQL or a future
direct-DB tool cannot rewrite operational evidence.

Scope of this revision:
- Create the trigger function `prevent_audit_logs_update_delete()`.
- Attach a `BEFORE UPDATE OR DELETE` trigger
  `audit_logs_append_only_trigger` to `audit_logs`.

Out of scope (deferred):
- Append-only trigger for `human_decisions` (RFC §6.4 immutability).
  The M2.7 service layer already enforces this; a follow-up slice
  may add the matching DB-level trigger.
- DB role / grant hardening (later milestone).
- Triggers for `recommendations` / `policy_decisions` /
  `action_attempts` / `observed_outcomes` — those tables do not
  exist yet in M2.

Postgres-specific. The Operations API ships against PostgreSQL only
(see ADR-003); no portability shim is needed.
"""

from __future__ import annotations

from typing import Sequence, Union

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0004_audit_logs_append_only"
down_revision: Union[str, None] = "0003_initial_ops_tables"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


_TRIGGER_FUNCTION_NAME = "prevent_audit_logs_update_delete"
_TRIGGER_NAME = "audit_logs_append_only_trigger"


def upgrade() -> None:
    # The function raises with SQLSTATE 'P0001' (raise_exception); the
    # message matches what the Python layer surfaces if anyone tries
    # to bypass `audit_service.append_audit_log`.
    op.execute(
        f"""
        CREATE OR REPLACE FUNCTION {_TRIGGER_FUNCTION_NAME}()
        RETURNS trigger
        LANGUAGE plpgsql
        AS $$
        BEGIN
            IF TG_OP = 'UPDATE' THEN
                RAISE EXCEPTION
                    'audit_logs is append-only; UPDATE is not allowed'
                    USING ERRCODE = 'P0001';
            ELSIF TG_OP = 'DELETE' THEN
                RAISE EXCEPTION
                    'audit_logs is append-only; DELETE is not allowed'
                    USING ERRCODE = 'P0001';
            END IF;
            RETURN NULL;
        END;
        $$;
        """
    )

    op.execute(
        f"""
        CREATE TRIGGER {_TRIGGER_NAME}
        BEFORE UPDATE OR DELETE ON audit_logs
        FOR EACH ROW
        EXECUTE FUNCTION {_TRIGGER_FUNCTION_NAME}();
        """
    )


def downgrade() -> None:
    op.execute(f"DROP TRIGGER IF EXISTS {_TRIGGER_NAME} ON audit_logs;")
    op.execute(f"DROP FUNCTION IF EXISTS {_TRIGGER_FUNCTION_NAME}();")
