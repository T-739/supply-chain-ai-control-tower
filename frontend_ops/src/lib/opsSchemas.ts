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
 * Recommendation / policy schemas *
 * ------------------------------- */

/**
 * Mirrors the closed Literals in
 * `backend_ops/app/schemas/recommendations.py`. The same vocabulary
 * is also defined as plain string constants in
 * `backend_ops/app/core/recommendation_constants.py`.
 */
export const PolicyRouteSchema = z.enum(['AUTO_EXECUTE', 'HUMAN_REQUIRED']);
export type PolicyRoute = z.infer<typeof PolicyRouteSchema>;

export const RiskLevelSchema = z.enum(['LOW', 'MEDIUM', 'HIGH']);
export type RiskLevel = z.infer<typeof RiskLevelSchema>;

/**
 * Backend audit event name written by the run-recommendation route.
 * Pinned to the literal so a future drift fails the response parse.
 */
export const RecommendationRunAuditEventNameSchema = z.literal(
  'recommendation.run',
);

/** Mirrors `GovernanceTruth`. Closed shape (`extra="forbid"` on the backend). */
export const GovernanceTruthSchema = z.object({
  risk_level: RiskLevelSchema,
  recommended_action: z.string(),
  recommended_candidate_type: z.string(),
  governance_version: z.string(),
  evidence_refs: z.array(z.string()),
});
export type GovernanceTruth = z.infer<typeof GovernanceTruthSchema>;

/** Mirrors `RecommendationRead`. */
export const RecommendationReadSchema = z.object({
  id: z.string(),
  incident_id: z.string(),
  governance_truth: GovernanceTruthSchema,
  operations_output_json: JsonObjectSchema,
  cost_output_json: JsonObjectSchema,
  retrieval_evidence_json: JsonObjectSchema,
  model_version: z.string(),
  policy_version: z.string(),
  created_at: z.string(),
  prompt_version_id: z.string().nullable().optional(),
});
export type RecommendationRead = z.infer<typeof RecommendationReadSchema>;

/** Mirrors `PolicyDecisionRead`. */
export const PolicyDecisionReadSchema = z.object({
  id: z.string(),
  incident_id: z.string(),
  recommendation_id: z.string(),
  route: PolicyRouteSchema,
  risk_level: RiskLevelSchema,
  reason_code: z.string(),
  policy_version: z.string(),
  created_at: z.string(),
});
export type PolicyDecisionRead = z.infer<typeof PolicyDecisionReadSchema>;

/**
 * Response body for `POST /ops/incidents/{id}/run-recommendation`
 * (HTTP 201). Mirrors `RunRecommendationResponse`.
 *
 * Notes:
 * - The response carries no `llm_call_log_id`. The DB column exists
 *   on `recommendations` but the backend's `RecommendationRead`
 *   schema (`extra="forbid"`) deliberately does not surface it; v0.1
 *   is rules-first with no live LLM call. The panel must not invent
 *   one.
 * - The response carries no action / outcome / execution fields —
 *   action execution is M5.
 */
export const RunRecommendationResponseSchema = z.object({
  recommendation: RecommendationReadSchema,
  policy_decision: PolicyDecisionReadSchema,
  audit_event_name: RecommendationRunAuditEventNameSchema,
});
export type RunRecommendationResponse = z.infer<
  typeof RunRecommendationResponseSchema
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

/* ----------------------------------------------------------------- *
 * M5 action / outcome schemas                                       *
 *                                                                   *
 * Source of truth:                                                  *
 *   - `backend_ops/app/schemas/action_outcomes.py` (Pydantic v2     *
 *     read + write models, all `extra="forbid"`).                    *
 *   - `backend_ops/app/api/incidents.py` (route handlers).           *
 *   - `docs/product/M5_4_EXECUTE_ACTION_ROUTE_CONTRACT.md`.          *
 *   - `docs/product/M5_5_OUTCOME_RECORDING_ROUTE_CONTRACT.md`.       *
 *                                                                   *
 * Strictness: every M5 response shape on the backend is             *
 * `extra="forbid"`. We mirror that here with `.strict()` so an      *
 * accidental `oracle_truth_id` / `case_id` / `evaluation_id` /      *
 * `llm_call_log_id` / `chain_of_thought` / `prompt` /               *
 * `llm_response` key fails parsing loudly instead of silently       *
 * widening the type. `ObservedOutcome ≠ OracleTruth` is enforced     *
 * at this seam.                                                     *
 * ----------------------------------------------------------------- */

export const ActionAttemptTypeSchema = z.enum([
  'EXPEDITE',
  'TRANSFER',
  'COMPENSATE',
  'NO_ACTION',
]);
export type ActionAttemptType = z.infer<typeof ActionAttemptTypeSchema>;

export const ActionAttemptStatusSchema = z.enum([
  'PENDING',
  'EXECUTED',
  'FAILED',
  'CANCELLED',
]);
export type ActionAttemptStatus = z.infer<typeof ActionAttemptStatusSchema>;

/**
 * Mirror of the M5.3 simulator status subset surfaced by
 * `SimulationRead`. The simulator never emits PENDING / CANCELLED.
 */
export const SimulationStatusSchema = z.enum(['EXECUTED', 'FAILED']);
export type SimulationStatus = z.infer<typeof SimulationStatusSchema>;

/**
 * Mirror of `ExecutionDecisionSource` from
 * `backend_ops/app/services/execution_preconditions.py`.
 */
export const ExecutionDecisionSourceSchema = z.enum([
  'NONE',
  'POLICY_ROUTE',
  'HUMAN_DECISION',
]);
export type ExecutionDecisionSource = z.infer<
  typeof ExecutionDecisionSourceSchema
>;

/**
 * Mirror of `ActionAttemptRead` (M5.1a). `response_payload_json`
 * and `completed_at` are nullable per the backend schema; we keep
 * them `.nullable().optional()` so a `null` from JSON or a missing
 * key both round-trip cleanly.
 *
 * `extra="forbid"` on the backend → `.strict()` here.
 */
export const ActionAttemptReadSchema = z
  .object({
    id: z.string(),
    incident_id: z.string(),
    action_type: ActionAttemptTypeSchema,
    status: ActionAttemptStatusSchema,
    request_payload_json: JsonObjectSchema,
    response_payload_json: JsonObjectSchema.nullable().optional(),
    created_at: z.string(),
    completed_at: z.string().nullable().optional(),
  })
  .strict();
export type ActionAttemptRead = z.infer<typeof ActionAttemptReadSchema>;

/**
 * Mirror of `ObservedOutcomeRead` (M5.1a). Numeric non-negativity
 * is locked at the backend DB CHECK + Pydantic level; we re-enforce
 * `>= 0` here so the UI never receives a negative `cost_actual` /
 * `delay_hours` from a stale or buggy response.
 *
 * `outcome_status` is a free-form string in v0.1 (the closed
 * vocabulary is deferred — see
 * `docs/product/M5_5_OUTCOME_RECORDING_SERVICE_CONTRACT.md`); we
 * lock the 1..64 length.
 */
export const ObservedOutcomeReadSchema = z
  .object({
    id: z.string(),
    incident_id: z.string(),
    action_attempt_id: z.string(),
    cost_actual: z.number().nonnegative(),
    sla_preserved: z.boolean(),
    delay_hours: z.number().nonnegative(),
    customer_impact: z.string().nullable().optional(),
    outcome_status: z.string().min(1).max(64),
    recorded_at: z.string(),
  })
  .strict();
export type ObservedOutcomeRead = z.infer<typeof ObservedOutcomeReadSchema>;

/**
 * Mirror of `PreconditionRead` from M5.4.2. The backend uses
 * `extra="forbid"`; we mirror with `.strict()`.
 */
export const PreconditionReadSchema = z
  .object({
    allowed: z.boolean(),
    reason_code: z.string().min(1).max(64),
    policy_route: PolicyRouteSchema.nullable().optional(),
    policy_decision_id: z.string().nullable().optional(),
    human_decision_id: z.string().nullable().optional(),
    human_decision_type: HumanDecisionTypeSchema.nullable().optional(),
    decision_source: ExecutionDecisionSourceSchema,
  })
  .strict();
export type PreconditionRead = z.infer<typeof PreconditionReadSchema>;

/**
 * Mirror of `SimulationRead` from M5.4.2. Carries the simulator's
 * candidate `outcome_candidate_json`; this is *not* an
 * `ObservedOutcome` and is *not* persisted by the execute-action
 * route — it is shown as a preview only.
 */
export const SimulationReadSchema = z
  .object({
    incident_id: z.string(),
    incident_type: z.string().min(1).max(64),
    action_type: z.string().min(1).max(64),
    status: SimulationStatusSchema,
    request_payload_json: JsonObjectSchema,
    response_payload_json: JsonObjectSchema,
    outcome_candidate_json: JsonObjectSchema.nullable().optional(),
    reason_code: z.string().min(1).max(64),
    simulator_version: z.string().min(1).max(64),
  })
  .strict();
export type SimulationRead = z.infer<typeof SimulationReadSchema>;

/**
 * Closed audit-event-name literal for the execute-action route.
 * Drift on the backend would fail the parse instead of producing
 * a "looks fine" response to the UI.
 */
export const ActionExecutionAttemptedAuditEventNameSchema = z.literal(
  'action.execution.attempted',
);

/**
 * Response body for `POST /ops/incidents/{id}/execute-action`
 * (HTTP 201). Mirrors `ExecuteActionResponse`.
 *
 * Deliberately omits `observed_outcome_id`, `llm_call_log_id`,
 * `chain_of_thought`, `reasoning`, `prompt`, `llm_response`. The
 * `.strict()` modifier rejects them at the schema layer so a
 * future drift fails parse loudly.
 */
export const ExecuteActionResponseSchema = z
  .object({
    action_attempt: ActionAttemptReadSchema,
    audit_event_name: ActionExecutionAttemptedAuditEventNameSchema,
    audit_log_id: z.string(),
    precondition: PreconditionReadSchema,
    simulation: SimulationReadSchema,
  })
  .strict();
export type ExecuteActionResponse = z.infer<
  typeof ExecuteActionResponseSchema
>;

/**
 * Request body for `POST /ops/incidents/{id}/record-outcome`.
 * Mirrors `RecordOutcomeRequest` (M5.5.2, `extra="forbid"`).
 *
 * Backend rules locked here at the schema layer:
 *
 *   - `cost_actual >= 0`
 *   - `delay_hours >= 0`
 *   - `outcome_status` non-empty after stripping (a `.refine`
 *     enforces this in addition to the length cap; an all-whitespace
 *     value fails before the request is fired).
 *
 * The schema is `.strict()` so an accidental `oracle_truth_id` /
 * `case_id` / `evaluation_id` / `chain_of_thought` / `prompt` /
 * `llm_response` field fails locally before the backend's 422.
 */
export const RecordOutcomeRequestSchema = z
  .object({
    action_attempt_id: z.string().min(1).max(64),
    cost_actual: z.number().nonnegative(),
    sla_preserved: z.boolean(),
    delay_hours: z.number().nonnegative(),
    customer_impact: z.string().max(255).nullable().optional(),
    outcome_status: z
      .string()
      .min(1)
      .max(64)
      .refine((s) => s.trim().length > 0, {
        message: 'outcome_status must not be blank',
      }),
  })
  .strict();
export type RecordOutcomeRequest = z.infer<typeof RecordOutcomeRequestSchema>;

/**
 * Closed audit-event-name literal for the record-outcome route.
 */
export const OutcomeObservedRecordedAuditEventNameSchema = z.literal(
  'outcome.observed.recorded',
);

/**
 * Response body for `POST /ops/incidents/{id}/record-outcome`
 * (HTTP 201). Mirrors `RecordOutcomeResponse` (`extra="forbid"`).
 *
 * Deliberately omits `oracle_truth_id`, `case_id`,
 * `evaluation_id`, `llm_call_log_id`, `chain_of_thought`,
 * `reasoning`, `prompt`, `llm_response`. `ObservedOutcome` is
 * **never** an `OracleTruth` and `data/cases/` is never written
 * by this path (RFC §15.3 #3,
 * `PRODUCTIZATION_BOUNDARY.md` §2.4).
 */
export const RecordOutcomeResponseSchema = z
  .object({
    observed_outcome: ObservedOutcomeReadSchema,
    audit_event_name: OutcomeObservedRecordedAuditEventNameSchema,
    audit_log_id: z.string(),
  })
  .strict();
export type RecordOutcomeResponse = z.infer<typeof RecordOutcomeResponseSchema>;

/* ------------------------------------------------------------- *
 * Status transition request / response (M2.6 + M5.6 guard)      *
 *                                                               *
 * Mirrors `IncidentStatusTransitionRequest` /                   *
 * `IncidentStatusTransitionResponse` in                          *
 * `backend_ops/app/schemas/operations.py`. Used by the M5.6     *
 * close path: an operator transitions an incident to            *
 * `RESOLVED` after recording an outcome, and the M5.6 lifecycle *
 * guard verifies an action_attempt + observed_outcome already   *
 * exist for the incident before allowing the write.             *
 * ------------------------------------------------------------- */

/**
 * Request body for `POST /ops/incidents/{id}/status-transition`.
 * `reason` is optional on the backend and lands in the audit
 * row's `after_json.reason` when present.
 */
export const IncidentStatusTransitionRequestSchema = z
  .object({
    target_status: IncidentStatusSchema,
    reason: z.string().nullable().optional(),
  })
  .strict();
export type IncidentStatusTransitionRequest = z.infer<
  typeof IncidentStatusTransitionRequestSchema
>;

/**
 * Response body for `POST /ops/incidents/{id}/status-transition`.
 * Carries the post-transition `IncidentRead` plus the id of the
 * `incident.status.transitioned` audit row that was appended in
 * the same transaction.
 */
export const IncidentStatusTransitionResponseSchema = z.object({
  incident: IncidentReadSchema,
  audit_log_id: z.string(),
});
export type IncidentStatusTransitionResponse = z.infer<
  typeof IncidentStatusTransitionResponseSchema
>;

/* ------------------------------------------------------------- *
 * M6.5 / M6.7 / M6.9 — stockout candidate + generation schemas   *
 *                                                               *
 * Source of truth:                                              *
 *   - `backend_ops/app/schemas/stockout_candidates.py`          *
 *     (`StockoutCandidateRead`, `ListStockoutCandidatesResponse`,*
 *      `GenerateStockoutIncidentRequest`,                       *
 *      `GenerateStockoutIncidentResponse`).                     *
 *   - `docs/product/M6_5_STOCKOUT_CANDIDATE_DETECTOR_CONTRACT.md`*
 *   - `docs/product/M6_7_STOCKOUT_INCIDENT_GENERATION_ROUTE_CONTRACT.md` *
 *   - `docs/product/M6_9_STOCKOUT_CANDIDATE_READ_ROUTE_CONTRACT.md`*
 *                                                               *
 * Strictness: every M6 stockout-candidate response on the       *
 * backend is `extra="forbid"`; the request shape is            *
 * `extra="forbid"` too. We mirror that here with `.strict()` so *
 * an accidental `oracle_truth_id` / `case_id` / `evaluation_id` *
 * / `llm_response` / `chain_of_thought` / `prompt` key fails    *
 * parsing loudly.                                               *
 * ------------------------------------------------------------- */

/**
 * Closed Literal mirrors of the backend M6.5 detector vocabulary
 * (`backend_ops/app/services/stockout_candidates.py` +
 * `backend_ops/app/schemas/stockout_candidates.py`). A backend
 * drift would fail the response parse instead of widening to
 * `string`.
 */
export const StockoutCandidateSeverityHintSchema = z.enum(['HIGH', 'MEDIUM']);
export type StockoutCandidateSeverityHint = z.infer<
  typeof StockoutCandidateSeverityHintSchema
>;

export const StockoutCandidateReasonCodeSchema = z.literal(
  'INVENTORY_BELOW_REORDER_POINT',
);
export type StockoutCandidateReasonCode = z.infer<
  typeof StockoutCandidateReasonCodeSchema
>;

/**
 * Mirror of `StockoutCandidateRead`. Numeric non-negativity is
 * locked at the DB CHECK + Pydantic level on the backend; we
 * re-enforce `>= 0` so the UI never receives a negative value
 * from a stale or buggy response.
 */
export const StockoutCandidateSchema = z
  .object({
    candidate_id: z.string().min(1).max(255),
    network_id: z.string().min(1).max(64),
    warehouse_id: z.string().min(1).max(64),
    sku: z.string().min(1).max(64),
    quantity_on_hand: z.number().nonnegative(),
    reorder_point: z.number().nonnegative(),
    safety_stock: z.number().nonnegative().nullable().optional(),
    shortage_units: z.number().nonnegative(),
    severity_hint: StockoutCandidateSeverityHintSchema,
    reason_code: StockoutCandidateReasonCodeSchema,
  })
  .strict();
export type StockoutCandidate = z.infer<typeof StockoutCandidateSchema>;

/** Mirror of `ListStockoutCandidatesResponse` (M6.9). */
export const ListStockoutCandidatesResponseSchema = z
  .object({
    network_id: z.string().min(1).max(64),
    candidates: z.array(StockoutCandidateSchema),
    count: z.number().int().nonnegative(),
  })
  .strict();
export type ListStockoutCandidatesResponse = z.infer<
  typeof ListStockoutCandidatesResponseSchema
>;

/**
 * Closed audit-event-name literal for the M6.7 generation route.
 * Drift on the backend would fail the parse instead of producing
 * a "looks fine" response to the UI.
 */
export const GeneratedStockoutIncidentAuditEventNameSchema = z.literal(
  'incident.generated_from_stockout_candidate',
);

/**
 * Request body for `POST /ops/networks/{network_id}/stockout-incidents`
 * (M6.7). Backend is `extra="forbid"`; the only accepted field is
 * `candidate_id`. The path's `network_id` is the source of truth and
 * cannot be supplied in the body.
 */
export const GenerateStockoutIncidentRequestSchema = z
  .object({
    candidate_id: z.string().min(1).max(255),
  })
  .strict();
export type GenerateStockoutIncidentRequest = z.infer<
  typeof GenerateStockoutIncidentRequestSchema
>;

/**
 * Response body for `POST /ops/networks/{network_id}/stockout-incidents`
 * (HTTP 201, M6.7). Mirrors `GenerateStockoutIncidentResponse`.
 *
 * Deliberately omits `oracle_truth_id`, `case_id`, `evaluation_id`,
 * `llm_call_log_id`, `chain_of_thought`, `prompt`, `llm_response`.
 * `.strict()` rejects them at the schema layer.
 */
export const GenerateStockoutIncidentResponseSchema = z
  .object({
    network_id: z.string().min(1).max(64),
    incident: IncidentReadSchema,
    event_id: z.string().min(1).max(64),
    candidate_id: z.string().min(1).max(255),
    audit_log_id: z.string().min(1).max(64),
    audit_event_name: GeneratedStockoutIncidentAuditEventNameSchema,
  })
  .strict();
export type GenerateStockoutIncidentResponse = z.infer<
  typeof GenerateStockoutIncidentResponseSchema
>;

/* ------------------------------------------------------------- *
 * M7.3b — single-incident evidence export schemas                *
 *                                                               *
 * Source of truth:                                              *
 *   - `backend_ops/app/schemas/evidence_exports.py`             *
 *     (`EvidenceExportRead`, `ExportBundleResponse`,            *
 *      `EvidenceExportStatus`).                                  *
 *   - `backend_ops/app/api/incidents.py`                        *
 *     (POST /ops/incidents/{id}/export-bundle).                  *
 *                                                               *
 * Strictness: every M7.3b response on the backend is            *
 * `extra="forbid"` — we mirror that here with `.strict()` so an *
 * accidental `oracle_truth_id` / `case_id` / `evaluation_id` /  *
 * `chain_of_thought` / `prompt` / `llm_response` /              *
 * `bundle_path` typo fails parsing loudly instead of producing  *
 * `undefined`s deep in the UI.                                  *
 * ------------------------------------------------------------- */

/**
 * Closed `export_status` literal mirroring
 * `EVIDENCE_EXPORT_STATUSES` on the backend. Only `SUCCEEDED`
 * is reachable through the M7.3b route today (transactional
 * happy path); `FAILED` is reserved for future async export
 * variants that may persist a `FAILED` row instead of raising.
 */
export const EvidenceExportStatusSchema = z.enum(['SUCCEEDED', 'FAILED']);
export type EvidenceExportStatus = z.infer<
  typeof EvidenceExportStatusSchema
>;

/**
 * Closed audit-event-name literal for the M7.3b export route.
 * Mirrors `Literal["evidence.exported"]` on
 * `ExportBundleResponse`. Drift would fail the parse instead
 * of silently widening to `string`.
 */
export const ExportBundleAuditEventNameSchema = z.literal(
  'evidence.exported',
);

/**
 * Mirror of `EvidenceExportRead`. Field-for-field with RFC §10.4
 * `evidence_exports`: `id`, `incident_id`, `bundle_id`,
 * `export_status`, `bundle_path`, `created_at`. The bundle
 * **contents** are deliberately not in this shape — the
 * frontend never inlines bundle JSON.
 */
export const EvidenceExportReadSchema = z
  .object({
    id: z.string().min(1).max(64),
    incident_id: z.string().min(1).max(64),
    bundle_id: z.string().min(1).max(255),
    export_status: EvidenceExportStatusSchema,
    bundle_path: z.string().min(1).max(1024),
    created_at: z.string(),
  })
  .strict();
export type EvidenceExportRead = z.infer<typeof EvidenceExportReadSchema>;

/**
 * Response body for `POST /ops/incidents/{id}/export-bundle`
 * (HTTP 201, M7.3b). Carries the persisted `evidence_exports`
 * row plus the closed `audit_event_name = "evidence.exported"`
 * and the id of the audit row appended in the same
 * transaction. Deliberately omits `oracle_truth_id`,
 * `case_id`, `evaluation_id`, `chain_of_thought`, `prompt`,
 * `llm_response`. `.strict()` rejects them at the schema layer.
 */
export const ExportBundleResponseSchema = z
  .object({
    evidence_export: EvidenceExportReadSchema,
    audit_event_name: ExportBundleAuditEventNameSchema,
    audit_log_id: z.string().min(1).max(64),
  })
  .strict();
export type ExportBundleResponse = z.infer<typeof ExportBundleResponseSchema>;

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
