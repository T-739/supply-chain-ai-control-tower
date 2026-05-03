"""Pre-M4 hardening: human_decisions / prompt_versions / llm_call_logs
append-only DB triggers + policy_decisions.reason_code CHECK.

Revision ID: 0009_pre_m4_guards
Revises: 0008_llm_call_logs
Create Date: 2026-05-03 00:00:00

Closes the M3 closeout audit's medium-severity follow-ups M-2 and
M-3 plus the low-severity follow-up L-1 in a single hardening
migration before M4 (`frontend_ops/`) starts. Mirrors the M2.10
(`audit_logs`) and M3.8 (`recommendations`, `policy_decisions`)
trigger pattern onto the three remaining service-layer-immutable
governance tables, and locks the M3.5 closed `POLICY_REASON_CODES`
vocabulary at the DB layer.

Scope of this revision:
- Create `prevent_human_decisions_update_delete()` and attach a
  `BEFORE UPDATE OR DELETE` trigger
  `human_decisions_append_only_trigger` to `human_decisions`.
- Create `prevent_prompt_versions_update_delete()` and attach a
  `BEFORE UPDATE OR DELETE` trigger
  `prompt_versions_append_only_trigger` to `prompt_versions`.
- Create `prevent_llm_call_logs_update_delete()` and attach a
  `BEFORE UPDATE OR DELETE` trigger
  `llm_call_logs_append_only_trigger` to `llm_call_logs`.
- Add `ck_policy_decisions_reason_code` CHECK on
  `policy_decisions.reason_code` with the closed five-value M3.5
  vocabulary.

Out of scope (deferred):
- M4 frontend_ops, M5 action / outcome, M7 evidence export.
- Any LLM provider wiring (M3.10b shipped a no-op seam; this slice
  does not touch it).
- New tables, new columns, new routes, new services, new repos.

The M2.10 / M3.8 triggers are unaffected. The
`policy_decisions_append_only_trigger` from M3.8 stays in place;
the new CHECK constraint is added to the same table without
touching the trigger.

Postgres-specific. The Operations API ships against PostgreSQL
only (see ADR-003); no portability shim is needed.
"""

from __future__ import annotations

from typing import Sequence, Union

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0009_pre_m4_guards"
down_revision: Union[str, None] = "0008_llm_call_logs"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


_HD_TRIGGER_FUNCTION_NAME = "prevent_human_decisions_update_delete"
_HD_TRIGGER_NAME = "human_decisions_append_only_trigger"

_PV_TRIGGER_FUNCTION_NAME = "prevent_prompt_versions_update_delete"
_PV_TRIGGER_NAME = "prompt_versions_append_only_trigger"

_LL_TRIGGER_FUNCTION_NAME = "prevent_llm_call_logs_update_delete"
_LL_TRIGGER_NAME = "llm_call_logs_append_only_trigger"

_REASON_CODE_CHECK_NAME = "ck_policy_decisions_reason_code"
_POLICY_REASON_CODES = (
    "HIGH_SEVERITY",
    "SLA_RISK",
    "COST_RISK",
    "NO_FEASIBLE_ACTION",
    "WITHIN_AUTO_THRESHOLD",
)


def _in_clause(column: str, values: tuple[str, ...]) -> str:
    quoted = ", ".join(f"'{v}'" for v in values)
    return f"{column} IN ({quoted})"


def _make_append_only_trigger_sql(
    *, table: str, function_name: str, trigger_name: str
) -> tuple[str, str]:
    """Build the (function-DDL, trigger-DDL) pair for one table.

    Mirrors the M2.10 / M3.8 pattern: PL/pgSQL function raises with
    SQLSTATE `P0001` (raise_exception) and an explicit message
    naming the table; trigger fires `BEFORE UPDATE OR DELETE` for
    each row. INSERT is untouched.
    """
    function_ddl = f"""
        CREATE OR REPLACE FUNCTION {function_name}()
        RETURNS trigger
        LANGUAGE plpgsql
        AS $$
        BEGIN
            IF TG_OP = 'UPDATE' THEN
                RAISE EXCEPTION
                    '{table} is append-only; UPDATE is not allowed'
                    USING ERRCODE = 'P0001';
            ELSIF TG_OP = 'DELETE' THEN
                RAISE EXCEPTION
                    '{table} is append-only; DELETE is not allowed'
                    USING ERRCODE = 'P0001';
            END IF;
            RETURN NULL;
        END;
        $$;
        """
    trigger_ddl = f"""
        CREATE TRIGGER {trigger_name}
        BEFORE UPDATE OR DELETE ON {table}
        FOR EACH ROW
        EXECUTE FUNCTION {function_name}();
        """
    return function_ddl, trigger_ddl


def upgrade() -> None:
    # human_decisions trigger (closes M2 closeout audit risk M-2).
    hd_fn_ddl, hd_trigger_ddl = _make_append_only_trigger_sql(
        table="human_decisions",
        function_name=_HD_TRIGGER_FUNCTION_NAME,
        trigger_name=_HD_TRIGGER_NAME,
    )
    op.execute(hd_fn_ddl)
    op.execute(hd_trigger_ddl)

    # prompt_versions trigger (closes M3 closeout audit risk M-3a).
    pv_fn_ddl, pv_trigger_ddl = _make_append_only_trigger_sql(
        table="prompt_versions",
        function_name=_PV_TRIGGER_FUNCTION_NAME,
        trigger_name=_PV_TRIGGER_NAME,
    )
    op.execute(pv_fn_ddl)
    op.execute(pv_trigger_ddl)

    # llm_call_logs trigger (closes M3 closeout audit risk M-3b).
    ll_fn_ddl, ll_trigger_ddl = _make_append_only_trigger_sql(
        table="llm_call_logs",
        function_name=_LL_TRIGGER_FUNCTION_NAME,
        trigger_name=_LL_TRIGGER_NAME,
    )
    op.execute(ll_fn_ddl)
    op.execute(ll_trigger_ddl)

    # policy_decisions.reason_code CHECK (closes audit risk L-1).
    op.create_check_constraint(
        _REASON_CODE_CHECK_NAME,
        "policy_decisions",
        _in_clause("reason_code", _POLICY_REASON_CODES),
    )


def downgrade() -> None:
    op.drop_constraint(
        _REASON_CODE_CHECK_NAME,
        "policy_decisions",
        type_="check",
    )

    op.execute(
        f"DROP TRIGGER IF EXISTS {_LL_TRIGGER_NAME} ON llm_call_logs;"
    )
    op.execute(f"DROP FUNCTION IF EXISTS {_LL_TRIGGER_FUNCTION_NAME}();")

    op.execute(
        f"DROP TRIGGER IF EXISTS {_PV_TRIGGER_NAME} ON prompt_versions;"
    )
    op.execute(f"DROP FUNCTION IF EXISTS {_PV_TRIGGER_FUNCTION_NAME}();")

    op.execute(
        f"DROP TRIGGER IF EXISTS {_HD_TRIGGER_NAME} ON human_decisions;"
    )
    op.execute(f"DROP FUNCTION IF EXISTS {_HD_TRIGGER_FUNCTION_NAME}();")
