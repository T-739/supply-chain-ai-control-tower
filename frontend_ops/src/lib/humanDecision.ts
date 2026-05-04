/**
 * Pure helpers for the Human Decision form (M4.7).
 *
 * Mirrors the backend service-layer rules in
 * `backend_ops/app/services/human_decisions.py`:
 *
 *   - REJECT and OVERRIDE require a non-empty rationale; whitespace
 *     is stripped before the check.
 *   - APPROVE may omit rationale.
 *   - REQUEST_MORE_INFO may omit rationale (backend allows it; we
 *     still recommend one in the UI but do not block submit).
 *
 * Client-side validation is a UX shortcut, not a security boundary
 * — the backend enforces these rules independently and returns 409
 * for missing rationale on REJECT / OVERRIDE.
 */

import type {
  HumanDecisionCreateRequest,
  HumanDecisionType,
  SelectedActionType,
} from './opsSchemas';

export const DECISION_TYPES: readonly HumanDecisionType[] = [
  'APPROVE',
  'REJECT',
  'OVERRIDE',
  'REQUEST_MORE_INFO',
] as const;

export const SELECTED_ACTION_TYPES: readonly SelectedActionType[] = [
  'EXPEDITE',
  'TRANSFER',
  'COMPENSATE',
  'NO_ACTION',
] as const;

const DECISION_TYPES_REQUIRING_RATIONALE: ReadonlySet<HumanDecisionType> =
  new Set<HumanDecisionType>(['REJECT', 'OVERRIDE']);

export function decisionRequiresRationale(
  decisionType: HumanDecisionType,
): boolean {
  return DECISION_TYPES_REQUIRING_RATIONALE.has(decisionType);
}

export type HumanDecisionFormState = {
  decisionType: HumanDecisionType;
  /** Empty string means "no selection"; converted to undefined on submit. */
  selectedActionType: SelectedActionType | '';
  rationale: string;
};

export const DEFAULT_FORM_STATE: HumanDecisionFormState = {
  decisionType: 'APPROVE',
  selectedActionType: '',
  rationale: '',
};

export type HumanDecisionFormValidation =
  | { ok: true; payload: HumanDecisionCreateRequest }
  | { ok: false; field: 'rationale'; message: string };

/**
 * Validate the form against the backend's known rules and produce
 * the request payload. Empty optional fields are dropped so the
 * backend's `extra="forbid"` schema does not see explicit nulls
 * where it expects absent keys.
 */
export function validateForm(
  state: HumanDecisionFormState,
): HumanDecisionFormValidation {
  const trimmedRationale = state.rationale.trim();
  if (decisionRequiresRationale(state.decisionType) && trimmedRationale.length === 0) {
    return {
      ok: false,
      field: 'rationale',
      message: `${state.decisionType} decisions require a non-empty rationale.`,
    };
  }

  const payload: HumanDecisionCreateRequest = {
    decision_type: state.decisionType,
  };
  if (state.selectedActionType !== '') {
    payload.selected_action_type = state.selectedActionType;
  }
  if (trimmedRationale.length > 0) {
    payload.rationale = trimmedRationale;
  }
  return { ok: true, payload };
}
