/**
 * Pure helpers for the Record Outcome form (M5.7.3).
 *
 * Mirrors the backend service-layer rules in
 * `backend_ops/app/services/outcome_recording.py` and the M5.5.2
 * request schema (`RecordOutcomeRequestSchema`):
 *
 *   - `cost_actual >= 0`
 *   - `delay_hours >= 0`
 *   - `outcome_status` must be non-blank after `.trim()`
 *   - `action_attempt_id` must be non-blank
 *   - `sla_preserved` is a boolean
 *
 * Client-side validation is a UX shortcut, not a security boundary
 * — the backend enforces these rules independently and returns 422
 * (schema layer) or 409 (service layer, e.g.
 * `OUTCOME_ALREADY_RECORDED`).
 */

import { RecordOutcomeRequestSchema } from './opsSchemas';
import type { RecordOutcomeRequest } from './opsSchemas';

/**
 * Closed `outcome_status` vocabulary suggested for v0.1. The
 * backend deliberately does NOT pin a Literal here yet — see
 * `docs/product/M5_5_OUTCOME_RECORDING_SERVICE_CONTRACT.md` §5.
 * The select also allows a free-text fallback when the operator
 * needs a value not in the suggested list.
 */
export const SUGGESTED_OUTCOME_STATUS_VALUES: readonly string[] = [
  'RESOLVED',
  'MITIGATED',
  'DEGRADED',
  'NOT_EXECUTED',
] as const;

export type RecordOutcomeFormState = {
  actionAttemptId: string;
  /** Stored as a string so the input field is controlled cleanly. */
  costActual: string;
  /** "true" | "false" — converted to bool on submit. */
  slaPreserved: 'true' | 'false';
  /** Stored as a string for the same reason as costActual. */
  delayHours: string;
  customerImpact: string;
  outcomeStatus: string;
};

export const DEFAULT_FORM_STATE: RecordOutcomeFormState = {
  actionAttemptId: '',
  costActual: '',
  slaPreserved: 'true',
  delayHours: '',
  customerImpact: '',
  outcomeStatus: '',
};

export type RecordOutcomeFormValidation =
  | { ok: true; payload: RecordOutcomeRequest }
  | {
      ok: false;
      field:
        | 'actionAttemptId'
        | 'costActual'
        | 'delayHours'
        | 'outcomeStatus';
      message: string;
    };

/**
 * Validate the form against the backend rules and produce the
 * request payload. Empty `customerImpact` is dropped so the
 * backend's `extra="forbid"` schema is satisfied with absent keys
 * rather than explicit empty strings.
 *
 * Numeric fields are parsed with `Number(...)` (not `parseFloat`),
 * which rejects accidental trailing characters and the empty
 * string by yielding `NaN`. We surface that as a typed validation
 * error.
 */
export function validateForm(
  state: RecordOutcomeFormState,
): RecordOutcomeFormValidation {
  const actionAttemptId = state.actionAttemptId.trim();
  if (actionAttemptId.length === 0) {
    return {
      ok: false,
      field: 'actionAttemptId',
      message: 'action_attempt_id is required.',
    };
  }

  if (state.costActual.trim().length === 0) {
    return {
      ok: false,
      field: 'costActual',
      message: 'cost_actual is required.',
    };
  }
  const costActual = Number(state.costActual);
  if (!Number.isFinite(costActual)) {
    return {
      ok: false,
      field: 'costActual',
      message: 'cost_actual must be a number.',
    };
  }
  if (costActual < 0) {
    return {
      ok: false,
      field: 'costActual',
      message: 'cost_actual must be greater than or equal to 0.',
    };
  }

  if (state.delayHours.trim().length === 0) {
    return {
      ok: false,
      field: 'delayHours',
      message: 'delay_hours is required.',
    };
  }
  const delayHours = Number(state.delayHours);
  if (!Number.isFinite(delayHours)) {
    return {
      ok: false,
      field: 'delayHours',
      message: 'delay_hours must be a number.',
    };
  }
  if (delayHours < 0) {
    return {
      ok: false,
      field: 'delayHours',
      message: 'delay_hours must be greater than or equal to 0.',
    };
  }

  const outcomeStatus = state.outcomeStatus.trim();
  if (outcomeStatus.length === 0) {
    return {
      ok: false,
      field: 'outcomeStatus',
      message: 'outcome_status must not be blank.',
    };
  }

  const customerImpactTrimmed = state.customerImpact.trim();
  const payload: RecordOutcomeRequest = {
    action_attempt_id: actionAttemptId,
    cost_actual: costActual,
    sla_preserved: state.slaPreserved === 'true',
    delay_hours: delayHours,
    outcome_status: outcomeStatus,
  };
  if (customerImpactTrimmed.length > 0) {
    payload.customer_impact = customerImpactTrimmed;
  }

  // Defence-in-depth: re-run the Zod schema. Should never fail
  // after the manual checks above, but if it does — say, a future
  // schema tightening — surface the message rather than ship the
  // bad request to the backend.
  const parsed = RecordOutcomeRequestSchema.safeParse(payload);
  if (!parsed.success) {
    const issue = parsed.error.issues[0];
    return {
      ok: false,
      field: 'outcomeStatus',
      message: issue?.message ?? 'invalid record-outcome payload',
    };
  }
  return { ok: true, payload: parsed.data };
}

/**
 * Closed reason-code vocabulary the M5.5.2 backend route can
 * return on 409. The mapping is informational; unknown codes fall
 * through to the raw string. The set covers the M5.5.1 service
 * contract (§5):
 *
 *   - OUTCOME_INCIDENT_MISMATCH
 *   - OUTCOME_ATTEMPT_NOT_TERMINAL
 *   - OUTCOME_ALREADY_RECORDED
 *   - OUTCOME_INVALID_COST
 *   - OUTCOME_INVALID_DELAY
 *   - OUTCOME_INVALID_STATUS
 */
const REASON_CODE_LABELS: Record<string, string> = {
  OUTCOME_INCIDENT_MISMATCH:
    'The action attempt belongs to a different incident.',
  OUTCOME_ATTEMPT_NOT_TERMINAL:
    'The action attempt is not in a terminal status (EXECUTED / FAILED).',
  OUTCOME_ALREADY_RECORDED:
    'An observed outcome was already recorded for this action attempt (v0.1: one outcome per attempt).',
  OUTCOME_INVALID_COST:
    'cost_actual must be greater than or equal to 0.',
  OUTCOME_INVALID_DELAY:
    'delay_hours must be greater than or equal to 0.',
  OUTCOME_INVALID_STATUS:
    'outcome_status must be a non-blank string.',
};

export function reasonCodeLabel(code: string): string {
  return REASON_CODE_LABELS[code] ?? code;
}

/**
 * The closed M5.5.2 audit event name written by the backend on a
 * successful record-outcome call. Exported so the panel can
 * cross-check the response and the test can assert exact wording.
 */
export const OUTCOME_OBSERVED_RECORDED_AUDIT_EVENT_NAME =
  'outcome.observed.recorded';
