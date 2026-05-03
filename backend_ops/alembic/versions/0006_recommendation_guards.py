"""recommendations / policy_decisions append-only DB hardening (M3.8).

Revision ID: 0006_recommendation_guards
Revises: 0005_recommendations
Create Date: 2026-05-03 00:00:00

Mirrors the M2.10 `audit_logs` append-only trigger pattern
(`0004_audit_logs_append_only.py`) onto the M3.2 recommendation /
policy_decision tables.

Per the M3.1a contract §4 row "GovernanceTruth":
`recommendations.governance_truth_json` is immutable per row — a
rerun creates a new row, never edits the prior one. Per RFC §6.3
the `policy_decisions` row is the system's effective decision
record at run time and must remain auditable. Up to and including
M3.7 those rules were enforced only at the service / repository
layer (the M3.3 repos expose insert/read helpers only and the M3.6a
service constructs fresh rows). M3.8 adds the third leg: PostgreSQL
triggers that abort any UPDATE or DELETE against either table, so
even raw SQL or a future direct-DB tool cannot rewrite a prior
recommendation or its paired policy decision.

The revision identifier is intentionally short (27 chars). Alembic
stores it in `alembic_version.version_num` which is `VARCHAR(32)`
on PostgreSQL; locking the limit is enforced by
`backend_ops/tests/test_alembic_revisions.py::test_every_revision_id_fits_alembic_version_num`.

Scope of this revision:
- Create `prevent_recommendations_update_delete()` and attach a
  `BEFORE UPDATE OR DELETE` trigger
  `recommendations_append_only_trigger` to `recommendations`.
- Create `prevent_policy_decisions_update_delete()` and attach a
  `BEFORE UPDATE OR DELETE` trigger
  `policy_decisions_append_only_trigger` to `policy_decisions`.

Out of scope (deferred):
- Append-only trigger for `human_decisions` (RFC §6.4 immutability).
  The M2.7 service layer already enforces this; a follow-up slice
  may add the matching DB-level trigger.
- DB CHECK on `policy_decisions.reason_code` — the closed
  vocabulary is enforced at the schema layer; locking it at the DB
  is a follow-up.
- DB role / grant hardening (later milestone).
- Triggers for `action_attempts` / `observed_outcomes` /
  `prompt_versions` / `llm_call_logs` — those tables do not exist
  yet.

Postgres-specific. The Operations API ships against PostgreSQL only
(see ADR-003); no portability shim is needed.
"""

from __future__ import annotations

from typing import Sequence, Union

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0006_recommendation_guards"
down_revision: Union[str, None] = "0005_recommendations"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


_REC_TRIGGER_FUNCTION_NAME = "prevent_recommendations_update_delete"
_REC_TRIGGER_NAME = "recommendations_append_only_trigger"

_POL_TRIGGER_FUNCTION_NAME = "prevent_policy_decisions_update_delete"
_POL_TRIGGER_NAME = "policy_decisions_append_only_trigger"


def upgrade() -> None:
    op.execute(
        f"""
        CREATE OR REPLACE FUNCTION {_REC_TRIGGER_FUNCTION_NAME}()
        RETURNS trigger
        LANGUAGE plpgsql
        AS $$
        BEGIN
            IF TG_OP = 'UPDATE' THEN
                RAISE EXCEPTION
                    'recommendations is append-only; UPDATE is not allowed'
                    USING ERRCODE = 'P0001';
            ELSIF TG_OP = 'DELETE' THEN
                RAISE EXCEPTION
                    'recommendations is append-only; DELETE is not allowed'
                    USING ERRCODE = 'P0001';
            END IF;
            RETURN NULL;
        END;
        $$;
        """
    )

    op.execute(
        f"""
        CREATE TRIGGER {_REC_TRIGGER_NAME}
        BEFORE UPDATE OR DELETE ON recommendations
        FOR EACH ROW
        EXECUTE FUNCTION {_REC_TRIGGER_FUNCTION_NAME}();
        """
    )

    op.execute(
        f"""
        CREATE OR REPLACE FUNCTION {_POL_TRIGGER_FUNCTION_NAME}()
        RETURNS trigger
        LANGUAGE plpgsql
        AS $$
        BEGIN
            IF TG_OP = 'UPDATE' THEN
                RAISE EXCEPTION
                    'policy_decisions is append-only; UPDATE is not allowed'
                    USING ERRCODE = 'P0001';
            ELSIF TG_OP = 'DELETE' THEN
                RAISE EXCEPTION
                    'policy_decisions is append-only; DELETE is not allowed'
                    USING ERRCODE = 'P0001';
            END IF;
            RETURN NULL;
        END;
        $$;
        """
    )

    op.execute(
        f"""
        CREATE TRIGGER {_POL_TRIGGER_NAME}
        BEFORE UPDATE OR DELETE ON policy_decisions
        FOR EACH ROW
        EXECUTE FUNCTION {_POL_TRIGGER_FUNCTION_NAME}();
        """
    )


def downgrade() -> None:
    # Drop the policy_decisions trigger / function first so the order
    # mirrors the upgrade-reverse pattern. Either order is fine —
    # neither trigger references the other — but matching the M2.10
    # convention keeps the file readable.
    op.execute(
        f"DROP TRIGGER IF EXISTS {_POL_TRIGGER_NAME} ON policy_decisions;"
    )
    op.execute(f"DROP FUNCTION IF EXISTS {_POL_TRIGGER_FUNCTION_NAME}();")

    op.execute(
        f"DROP TRIGGER IF EXISTS {_REC_TRIGGER_NAME} ON recommendations;"
    )
    op.execute(f"DROP FUNCTION IF EXISTS {_REC_TRIGGER_FUNCTION_NAME}();")
