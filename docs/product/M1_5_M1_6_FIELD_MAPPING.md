# M1.5 / M1.6 — RFC §10.4 Field Mapping

**Slices:** M1.5 (identity tables) and M1.6 (initial operations tables).
**Required by:** `PRODUCT_ACCEPTANCE_MATRIX.md` §4 — every schema PR from
M1.6 onward must carry a field mapping against RFC §10.4 or document why a
deviation is deferred.
**Source of truth:** RFC `docs/Supply_Chain_AI_Control_Tower_Productization_RFC_v0_1.md`,
specifically §10.1 (identity tables) and §10.4 (operations field drafts).

This document maps every column added by:

- `backend_ops/alembic/versions/0002_identity_tables.py` (organizations, roles, users)
- `backend_ops/alembic/versions/0003_initial_ops_tables.py` (incidents, events, audit_logs, human_decisions)
- `backend_ops/app/models/identity.py`
- `backend_ops/app/models/operations.py`

Conventions:

- "RFC §10.4 field" lists the matching field from the minimal draft. If
  no matching field exists, the cell reads `N/A — added beyond §10.4`
  and the **Notes** column explains why the column is included anyway.
- All primary keys use `String(64)` (application-generated IDs, not
  DB-generated UUIDs) per the M1.5/M1.6 slice instructions; this lets
  M1.7 seed deterministic IDs.
- All timestamps use `DateTime(timezone=True)` with
  `server_default=CURRENT_TIMESTAMP` where the value is created at
  insert time.

---

## 1. Identity tables (RFC §10.1, not §10.4)

RFC §10.1 names `organizations`, `users`, and `roles` but does not pin
their per-column field set. The mapping below lists every column with a
short rationale; "RFC §10.4 field" is **N/A — identity tables are RFC
§10.1, not §10.4** for every row.

### 1.1 `organizations`

| Column | Type | Nullability | RFC §10.4 field | Notes |
|---|---|---|---|---|
| `id` | `String(64)` PK | NOT NULL | N/A — §10.1 | Application-generated demo ID. |
| `name` | `String(255)` UNIQUE | NOT NULL | N/A — §10.1 | Human-readable org name. Unique to keep seed data unambiguous. |
| `created_at` | `DateTime(tz=True)` | NOT NULL, default `CURRENT_TIMESTAMP` | N/A — §10.1 | Operational hygiene; not exposed by any v0.1 endpoint. |

### 1.2 `roles`

| Column | Type | Nullability | RFC §10.4 field | Notes |
|---|---|---|---|---|
| `id` | `String(64)` PK | NOT NULL | N/A — §10.1 | Application-generated demo ID. |
| `name` | `String(64)` UNIQUE | NOT NULL | N/A — §10.1 | Role label, e.g. `OPS_MANAGER`, `APPROVER`, `ADMIN` (ADR-005). |
| `description` | `String(255)` | NULL | N/A — §10.1 | Optional human-readable description for the demo runbook. |
| `created_at` | `DateTime(tz=True)` | NOT NULL, default `CURRENT_TIMESTAMP` | N/A — §10.1 | Operational hygiene. |

### 1.3 `users`

| Column | Type | Nullability | RFC §10.4 field | Notes |
|---|---|---|---|---|
| `id` | `String(64)` PK | NOT NULL | N/A — §10.1 | Application-generated demo ID. |
| `organization_id` | `String(64)` FK → `organizations.id` (`ON DELETE RESTRICT`) | NOT NULL | N/A — §10.1 | Tenant scope; `RESTRICT` because users must not be silently orphaned. |
| `role_id` | `String(64)` FK → `roles.id` (`ON DELETE RESTRICT`) | NOT NULL | N/A — §10.1 | Role assignment. Snapshotted into `human_decisions.role` at signing time so role rotations do not rewrite past decisions. |
| `email` | `String(255)` UNIQUE | NOT NULL | N/A — §10.1 | Identity key for ADR-005 `X-Demo-User-Email` resolution. Plain `str` in the schema — `EmailStr` deferred to avoid the `email-validator` dependency. |
| `display_name` | `String(255)` | NOT NULL | N/A — §10.1 | UI label for the demo user switcher (M4.3). |
| `is_active` | `Boolean` | NOT NULL, Python default `True`, server default `TRUE` | N/A — §10.1 | Allows disabling a seeded user without deleting the row (preserves audit FK integrity). The Python `default=True` and the matching `server_default=text("true")` are both set so an INSERT that omits the column still marks the user active regardless of whether it goes through the ORM or raw SQL. |
| `created_at` | `DateTime(tz=True)` | NOT NULL, default `CURRENT_TIMESTAMP` | N/A — §10.1 | Operational hygiene. |

---

## 2. Operations tables (RFC §10.4)

### 2.1 `incidents`

RFC §10.4 minimal draft:

```text
id, organization_id, network_id, title, incident_type, severity,
status: OPEN | WAITING_HUMAN | ACTION_SUBMITTED | RESOLVED | CLOSED,
created_at, updated_at, sla_deadline_at
```

| Column | Type | Nullability | RFC §10.4 field | Notes |
|---|---|---|---|---|
| `id` | `String(64)` PK | NOT NULL | `id` | Application-generated. |
| `organization_id` | `String(64)` FK → `organizations.id` | NOT NULL | `organization_id` | Tenant scope. Indexed. |
| `network_id` | `String(64)` | NULL | `network_id` | Forward reference to M6 `supply_networks`. No FK in this slice — the target table does not exist yet; the FK lands when `supply_networks` is added in M6.1. |
| `title` | `String(255)` | NOT NULL | `title` | Operator-visible title. |
| `incident_type` | `String(64)` | NOT NULL | `incident_type` | Free string in v0.1; v0.1 demo uses `"stockout"` (ADR-007). Indexed. |
| `severity` | `String(32)` | NOT NULL | `severity` | Free string in v0.1; the policy gate (M3.4) consumes it. Not enum-constrained at the DB layer because the severity vocabulary is still in flux. |
| `status` | `String(32)`, `CHECK (status IN (...))` | NOT NULL | `status` | Constrained to the five RFC values. Indexed. |
| `created_at` | `DateTime(tz=True)` | NOT NULL, default `CURRENT_TIMESTAMP` | `created_at` | |
| `updated_at` | `DateTime(tz=True)` | NOT NULL, default `CURRENT_TIMESTAMP` | `updated_at` | Updated by the service layer in M2 on status transitions; no DB trigger in this slice. |
| `sla_deadline_at` | `DateTime(tz=True)` | NULL | `sla_deadline_at` | Optional — not every incident has an SLA window. |

### 2.2 `events`

RFC §10.4 minimal draft:

```text
id, incident_id, event_type,
source_type: CSV | WEBHOOK | MANUAL | MOCK_CONNECTOR,
payload_json, received_at
```

| Column | Type | Nullability | RFC §10.4 field | Notes |
|---|---|---|---|---|
| `id` | `String(64)` PK | NOT NULL | `id` | |
| `incident_id` | `String(64)` FK → `incidents.id` (`ON DELETE RESTRICT`) | NOT NULL | `incident_id` | Indexed. `RESTRICT` (not `CASCADE`) so an incident cannot be deleted while events are attached — events are operational evidence. |
| `event_type` | `String(64)` | NOT NULL | `event_type` | Free string in v0.1. Indexed. |
| `source_type` | `String(32)`, `CHECK (source_type IN (...))` | NOT NULL | `source_type` | Constrained to the four RFC values. |
| `payload_json` | `JSONB` | NULL | `payload_json` | PostgreSQL `JSONB`; nullable because some events are status-only. |
| `received_at` | `DateTime(tz=True)` | NOT NULL, default `CURRENT_TIMESTAMP` | `received_at` | |

ADR-004 enforces append-only at the **service** layer. DB-level
append-only on `events` is not in this slice; if needed it can land
alongside the M2.10 `audit_logs` trigger.

### 2.3 `audit_logs`

RFC §10.4 minimal draft:

```text
id, incident_id, actor_type: SYSTEM | USER | CONNECTOR,
actor_id, event_name, before_json, after_json, created_at
```

| Column | Type | Nullability | RFC §10.4 field | Notes |
|---|---|---|---|---|
| `id` | `String(64)` PK | NOT NULL | `id` | |
| `incident_id` | `String(64)` FK → `incidents.id` (`ON DELETE RESTRICT`) | NOT NULL | `incident_id` | Indexed. `RESTRICT` (not `CASCADE`) so an incident cannot be deleted while audit rows exist — audit is the system-of-record for what happened. |
| `actor_type` | `String(32)`, `CHECK (actor_type IN (...))` | NOT NULL | `actor_type` | Constrained to the three RFC values. |
| `actor_id` | `String(128)` | NULL | `actor_id` | No FK — actor may be a `users.id` (when `actor_type='USER'`), a system component name, or an external connector ID. Width is wider than `users.id` so connector IDs fit. |
| `event_name` | `String(128)` | NOT NULL | `event_name` | Audit verb, e.g. `incident.created`, `incident.human_decision.signed`. |
| `before_json` | `JSONB` | NULL | `before_json` | |
| `after_json` | `JSONB` | NULL | `after_json` | |
| `created_at` | `DateTime(tz=True)` | NOT NULL, default `CURRENT_TIMESTAMP` | `created_at` | Indexed for timeline queries. |

DB-level append-only enforcement (rejecting `UPDATE` / `DELETE` on
`audit_logs`) is **deferred to M2.10** per the slice instructions and
the Roadmap. The application-level append-only invariant lands in M2.

### 2.4 `human_decisions`

RFC §10.4 minimal draft:

```text
id, incident_id, user_id,
decision_type: APPROVE | REJECT | OVERRIDE | REQUEST_MORE_INFO,
selected_action_type, rationale, signed_at
```

| Column | Type | Nullability | RFC §10.4 field | Notes |
|---|---|---|---|---|
| `id` | `String(64)` PK | NOT NULL | `id` | |
| `incident_id` | `String(64)` FK → `incidents.id` (`ON DELETE RESTRICT`) | NOT NULL | `incident_id` | Indexed. `RESTRICT` (not `CASCADE`) so a signed human decision cannot be silently dropped along with its incident. |
| `user_id` | `String(64)` FK → `users.id` (`ON DELETE RESTRICT`) | NOT NULL | `user_id` | `RESTRICT` so a signed decision cannot be silently orphaned. Indexed. |
| `role` | `String(64)` | NOT NULL | **N/A — added beyond §10.4** | RFC §6.4 `HumanSignedDecision` includes `role`. The §10.4 minimal draft omits it; we include it here as a snapshot of the user's role at signing time so a later role change does not rewrite past decisions. |
| `decision_type` | `String(32)`, `CHECK (decision_type IN (...))` | NOT NULL | `decision_type` | Constrained to the four RFC values. |
| `selected_action_type` | `String(32)`, `CHECK (... IS NULL OR ... IN (...))` | NULL | `selected_action_type` | When present, constrained to `EXPEDITE | TRANSFER | COMPENSATE | NO_ACTION` per RFC §10.4 `action_attempts.action_type`. NULL is allowed for `REQUEST_MORE_INFO`. |
| `rationale` | `Text` | NULL | `rationale` | DB-level NULL is allowed; the M2.7 service layer rejects empty rationale on `REJECT` / `OVERRIDE`. The split is deliberate — DB-level NOT NULL would force an empty string, which is worse for audit clarity than letting the service layer reject. |
| `signed_at` | `DateTime(tz=True)` | NOT NULL, default `CURRENT_TIMESTAMP` | `signed_at` | |

---

## 3. Deferred to later slices

These items are **not** in this slice and are tracked here so M1.7+ does
not have to rediscover them:

| Item | Slice | Reason |
|---|---|---|
| `audit_logs` `UPDATE`/`DELETE` rejected at DB | M2.10 | Application-level append-only is enough for M1; the trigger is its own slice with its own test. |
| Service-layer immutability of prior `human_decisions` | M2.7 | Enforced by the human-decision service; no DB constraint. |
| `REJECT` / `OVERRIDE` rationale required | M2.7 | Service-layer validation; intentionally not a DB constraint (see §2.4 note). |
| `network_id` FK → `supply_networks.id` | M6.1 | The target table is created when the configurable twin lands. |
| `incident_type` enum constraint | TBD | Vocabulary is still in flux; v0.1 uses `"stockout"` per ADR-007. |
| Identity-table seed data (`ops_manager@example.com`, `approver@example.com`, `admin@example.com`) | M1.7 | This slice ships only the schema, not the seed. |

---

## 4. Forbidden in this slice

The following tables are listed by `PRODUCT_ACCEPTANCE_MATRIX.md` /
the slice prompt as out-of-scope and MUST NOT appear in `Base.metadata`
or in any migration created here:

`recommendations`, `policy_decisions`, `action_attempts`,
`observed_outcomes`, `evidence_exports`, `prompt_versions`,
`llm_call_logs`, `supply_networks`, `suppliers`, `warehouses`,
`carriers`, `customer_zones`, `inventory`, `cost_policies`,
`sla_policies`.

`backend_ops/tests/test_models.py` and
`backend_ops/tests/test_alembic_revisions.py` enforce this
structurally.
