/**
 * Zod schemas + inferred TypeScript types for the Operations API
 * read responses currently used by `frontend_ops/`.
 *
 * Source of truth for the field shapes:
 *   - `backend_ops/app/schemas/operations.py` (Pydantic v2 read models)
 *   - `backend_ops/app/api/incidents.py` (route -> response_model mapping)
 *   - `backend_ops/app/api/health.py` + `backend_ops/app/core/config.py`
 *     (HealthInfo response model)
 *   - `backend_ops/tests/test_incidents_api.py` (response.json() shapes)
 *   - `backend_ops/tests/test_health.py` (HealthInfo payload)
 *
 * M4.2 covers READ routes only:
 *   - GET /ops/health
 *   - GET /ops/incidents
 *   - GET /ops/incidents/{incident_id}
 *   - GET /ops/incidents/{incident_id}/audit
 *
 * Write request/response schemas (POST routes) are deliberately NOT
 * defined here — those land in M4.4–M4.8 alongside the UI that
 * actually calls them.
 *
 * Enums mirror the `Literal[...]` types on the Pydantic side. Kept as
 * `z.enum([...])` so an unknown value fails parsing loudly instead
 * of silently widening to `string`.
 */

import { z } from 'zod';

/* --------------------------------------------------------------- *
 * Enums (Literal mirrors of backend_ops/app/schemas/operations.py) *
 * --------------------------------------------------------------- */

export const IncidentStatusSchema = z.enum([
  'OPEN',
  'WAITING_HUMAN',
  'ACTION_SUBMITTED',
  'RESOLVED',
  'CLOSED',
]);
export type IncidentStatus = z.infer<typeof IncidentStatusSchema>;

export const EventSourceTypeSchema = z.enum([
  'CSV',
  'WEBHOOK',
  'MANUAL',
  'MOCK_CONNECTOR',
]);
export type EventSourceType = z.infer<typeof EventSourceTypeSchema>;

export const AuditActorTypeSchema = z.enum(['SYSTEM', 'USER', 'CONNECTOR']);
export type AuditActorType = z.infer<typeof AuditActorTypeSchema>;

/**
 * Decision / action enums — defined here for forward use by M4.7
 * (Human Decision action UI) but not consumed by any read schema
 * in M4.2.
 */
export const HumanDecisionTypeSchema = z.enum([
  'APPROVE',
  'REJECT',
  'OVERRIDE',
  'REQUEST_MORE_INFO',
]);
export type HumanDecisionType = z.infer<typeof HumanDecisionTypeSchema>;

export const SelectedActionTypeSchema = z.enum([
  'EXPEDITE',
  'TRANSFER',
  'COMPENSATE',
  'NO_ACTION',
]);
export type SelectedActionType = z.infer<typeof SelectedActionTypeSchema>;

/* ------------------------------------ *
 * JSON value (for opaque payload_json) *
 * ------------------------------------ */

/**
 * Backend `JSONB` columns (`payload_json`, `before_json`, `after_json`)
 * surface as arbitrary JSON objects. Operator UI does not interpret
 * their internal shape in M4.2 — kept as `Record<string, unknown>`
 * (a JSON object), with `null` allowed because the Pydantic side
 * declares them `dict | None`.
 */
const JsonObjectSchema = z.record(z.unknown());

/* -------------------------- *
 * Health: GET /ops/health    *
 * -------------------------- */

/**
 * Mirrors `backend_ops.app.core.config.HealthInfo`. All four fields
 * are always present — the Pydantic model has defaults but no
 * `Optional` shape.
 *
 * `database` is `"configured" | "not_configured"` in current backend
 * code, but kept as a free string here because it is a runtime
 * status string and the backend may add new states without it being
 * a frontend break.
 */
export const HealthInfoSchema = z.object({
  service: z.string(),
  status: z.string(),
  database: z.string(),
  version: z.string(),
});
export type HealthInfo = z.infer<typeof HealthInfoSchema>;

/* ------------------------------- *
 * Incidents read schemas (M2)     *
 * ------------------------------- */

/**
 * Mirrors `IncidentRead` in `backend_ops/app/schemas/operations.py`.
 * Datetimes are ISO 8601 strings in JSON (Pydantic v2 default for
 * `datetime`); we keep them as strings here and let UI code parse
 * with `new Date(...)` when needed.
 *
 * `severity` and `incident_type` are intentionally `string` (not
 * enums) — the backend schema declares them as free strings with a
 * length cap and does not constrain them with `Literal[...]`.
 */
export const IncidentReadSchema = z.object({
  id: z.string(),
  organization_id: z.string(),
  network_id: z.string().nullable().optional(),
  title: z.string(),
  incident_type: z.string(),
  severity: z.string(),
  status: IncidentStatusSchema,
  created_at: z.string(),
  updated_at: z.string(),
  sla_deadline_at: z.string().nullable().optional(),
});
export type IncidentRead = z.infer<typeof IncidentReadSchema>;

/** Mirrors `EventRead`. */
export const EventReadSchema = z.object({
  id: z.string(),
  incident_id: z.string(),
  event_type: z.string(),
  source_type: EventSourceTypeSchema,
  payload_json: JsonObjectSchema.nullable().optional(),
  received_at: z.string(),
});
export type EventRead = z.infer<typeof EventReadSchema>;

/**
 * Mirrors `HumanDecisionRead` in
 * `backend_ops/app/schemas/operations.py`. Returned by
 * `POST /ops/incidents/{id}/human-decision`. `signed_at` is an
 * ISO-8601 string (Pydantic v2 default for `datetime`).
 */
export const HumanDecisionReadSchema = z.object({
  id: z.string(),
  incident_id: z.string(),
  user_id: z.string(),
  role: z.string(),
  decision_type: HumanDecisionTypeSchema,
  selected_action_type: SelectedActionTypeSchema.nullable().optional(),
  rationale: z.string().nullable().optional(),
  signed_at: z.string(),
});
export type HumanDecisionRead = z.infer<typeof HumanDecisionReadSchema>;

/** Mirrors `AuditLogRead`. */
export const AuditLogReadSchema = z.object({
  id: z.string(),
  incident_id: z.string(),
  actor_type: AuditActorTypeSchema,
  actor_id: z.string().nullable().optional(),
  event_name: z.string(),
  before_json: JsonObjectSchema.nullable().optional(),
  after_json: JsonObjectSchema.nullable().optional(),
  created_at: z.string(),
});
export type AuditLogRead = z.infer<typeof AuditLogReadSchema>;

/* ------------------------------- *
 * Incidents response envelopes    *
 * ------------------------------- */

/** GET /ops/incidents -> `IncidentListResponse`. */
export const IncidentListResponseSchema = z.object({
  items: z.array(IncidentReadSchema),
  count: z.number().int().nonnegative(),
});
export type IncidentListResponse = z.infer<typeof IncidentListResponseSchema>;

/** GET /ops/incidents/{id} -> `IncidentDetailResponse`. */
export const IncidentDetailResponseSchema = z.object({
  incident: IncidentReadSchema,
  events: z.array(EventReadSchema),
});
export type IncidentDetailResponse = z.infer<
  typeof IncidentDetailResponseSchema
>;

/** GET /ops/incidents/{id}/audit -> `AuditTimelineResponse`. */
export const AuditTimelineResponseSchema = z.object({
  items: z.array(AuditLogReadSchema),
  count: z.number().int().nonnegative(),
});
export type AuditTimelineResponse = z.infer<
  typeof AuditTimelineResponseSchema
>;

/* ------------------------------- *
 * Write request/response schemas  *
 * ------------------------------- */

/**
 * Request body for `POST /ops/incidents/{id}/human-decision`.
 * Mirrors `HumanDecisionCreateRequest` in
 * `backend_ops/app/schemas/operations.py`.
 *
 * Backend rules (verified against
 * `backend_ops/app/services/human_decisions.py` and
 * `backend_ops/tests/test_human_decisions_api.py`):
 *
 *   - `id` is optional; backend generates one if omitted.
 *   - `decision_type` is required; one of the four enum values.
 *   - `selected_action_type` is optional; when present, must be one
 *     of the four enum values. Backend does NOT require it for any
 *     specific decision_type — including OVERRIDE.
 *   - `rationale` is optional at the schema layer, but the service
 *     enforces "REJECT and OVERRIDE require non-empty (whitespace-
 *     stripped) rationale" and returns 409 otherwise.
 *   - `extra="forbid"` on the backend: any other field returns 422.
 */
export const HumanDecisionCreateRequestSchema = z
  .object({
    id: z.string().optional(),
    decision_type: HumanDecisionTypeSchema,
    selected_action_type: SelectedActionTypeSchema.optional(),
    rationale: z.string().optional(),
  })
  .strict();
export type HumanDecisionCreateRequest = z.infer<
  typeof HumanDecisionCreateRequestSchema
>;

/**
 * Response body for `POST /ops/incidents/{id}/human-decision`
 * (HTTP 201). Mirrors `HumanDecisionCreateResponse`.
 */
export const HumanDecisionCreateResponseSchema = z.object({
  human_decision: HumanDecisionReadSchema,
  audit_log_id: z.string(),
});
export type HumanDecisionCreateResponse = z.infer<
  typeof HumanDecisionCreateResponseSchema
>;

/* ------------------------------- *
 * Error envelope (FastAPI default) *
 * ------------------------------- */

/**
 * FastAPI's default error envelope. Both the app-level handlers
 * (NotFoundError -> 404, ConflictError -> 409) and the demo-user
 * dependency (401) raise `HTTPException(detail=...)`, which becomes
 * `{"detail": "..."}`. 422 validation errors are richer (a list of
 * field issues) and are NOT modeled here — UI code should treat 422
 * as "schema mismatch / programming error" rather than rendering
 * each issue.
 */
export const ApiErrorBodySchema = z.object({
  detail: z.string(),
});
export type ApiErrorBody = z.infer<typeof ApiErrorBodySchema>;

/* ------------------------------- *
 * Filter literals for queue list  *
 * ------------------------------- */

/**
 * Query parameter shape for `GET /ops/incidents`. Only `status` is
 * server-validated as a `Literal`; the others are free-text equality
 * filters on the backend.
 */
export type IncidentListQuery = {
  organization_id?: string;
  status?: IncidentStatus;
  severity?: string;
  incident_type?: string;
};
