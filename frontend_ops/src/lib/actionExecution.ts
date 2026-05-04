/**
 * Pure helpers for the Action Execution panel (M5.7.2).
 *
 * Kept separate from the React component so the small label /
 * formatting helpers stay unit-testable in isolation, mirroring
 * the M4.8 / M4.9 split between `RunRecommendationPanel` and
 * `recommendationRun.ts`.
 */

/**
 * Closed reason-code vocabulary that the M5 backend can return on
 * the `/execute-action` route. The mapping is informational —
 * unknown codes fall through to the raw string. The set covers:
 *
 *   - M5.2 precondition contract: POLICY_DECISION_REQUIRED,
 *     POLICY_AUTO_EXECUTE_ALLOWED, HUMAN_DECISION_REQUIRED,
 *     HUMAN_APPROVED_ALLOWED, HUMAN_OVERRIDE_ALLOWED,
 *     HUMAN_REJECTED_BLOCKED, HUMAN_MORE_INFO_BLOCKED,
 *     UNSUPPORTED_POLICY_ROUTE_BLOCKED,
 *     UNSUPPORTED_HUMAN_DECISION_BLOCKED.
 *   - M5.4.1 service: ACTION_TYPE_REQUIRED.
 *   - M5.3 simulator: STOCKOUT_SIMULATION_EXECUTED,
 *     EXPEDITE_UNAVAILABLE, TRANSFER_UNAVAILABLE,
 *     UNSUPPORTED_INCIDENT_TYPE, UNSUPPORTED_ACTION_TYPE,
 *     INVALID_STOCKOUT_PAYLOAD.
 */
const REASON_CODE_LABELS: Record<string, string> = {
  // Precondition (M5.2).
  POLICY_DECISION_REQUIRED:
    'No policy decision exists yet. Run the recommendation first.',
  POLICY_AUTO_EXECUTE_ALLOWED:
    'Authorised by AUTO_EXECUTE policy route.',
  HUMAN_DECISION_REQUIRED:
    'HUMAN_REQUIRED route — sign an APPROVE or OVERRIDE first.',
  HUMAN_APPROVED_ALLOWED:
    'Authorised by latest human APPROVE.',
  HUMAN_OVERRIDE_ALLOWED:
    'Authorised by latest human OVERRIDE.',
  HUMAN_REJECTED_BLOCKED:
    'Latest human decision is REJECT — execution blocked.',
  HUMAN_MORE_INFO_BLOCKED:
    'Latest human decision is REQUEST_MORE_INFO — execution blocked.',
  UNSUPPORTED_POLICY_ROUTE_BLOCKED:
    'Defensive: unsupported policy_decision.route.',
  UNSUPPORTED_HUMAN_DECISION_BLOCKED:
    'Defensive: unsupported human_decisions.decision_type.',
  // Action source (M5.4.1).
  ACTION_TYPE_REQUIRED:
    'No action type to execute (missing recommendation or human selection).',
  // Simulator (M5.3).
  STOCKOUT_SIMULATION_EXECUTED:
    'Simulator executed the action deterministically.',
  EXPEDITE_UNAVAILABLE:
    'Simulator failed: EXPEDITE is not available for this incident.',
  TRANSFER_UNAVAILABLE:
    'Simulator failed: no alternate warehouse to TRANSFER from.',
  UNSUPPORTED_INCIDENT_TYPE:
    'Simulator failed: only stockout incidents are supported in v0.1.',
  UNSUPPORTED_ACTION_TYPE:
    'Simulator failed: action_type is not in the closed M3.4 vocabulary.',
  INVALID_STOCKOUT_PAYLOAD:
    'Simulator failed: a numeric payload field is negative.',
};

/**
 * Human-readable short label for a backend reason code. Unknown
 * codes return the raw code so the operator never sees a silently
 * dropped value.
 */
export function reasonCodeLabel(code: string): string {
  return REASON_CODE_LABELS[code] ?? code;
}

/**
 * The closed M5.4.2 audit event name written by the backend on a
 * successful execute-action call. Exported so the panel can
 * cross-check the response and the test can assert exact wording.
 */
export const ACTION_EXECUTION_ATTEMPTED_AUDIT_EVENT_NAME =
  'action.execution.attempted';

/**
 * Formats an arbitrary JSON-serialisable value for read-only
 * display inside the panel. Returns `null` when the value is
 * `null` / `undefined` so the caller can branch on "no payload".
 *
 * The simulator's `outcome_candidate_json`, the action attempt's
 * `request_payload_json` / `response_payload_json` are all
 * `Record<string, unknown>` on the wire; we just pretty-print
 * them. The function does NOT mutate the input.
 */
export function formatPayloadJson(
  value: Record<string, unknown> | null | undefined,
): string | null {
  if (value === null || value === undefined) {
    return null;
  }
  try {
    return JSON.stringify(value, null, 2);
  } catch {
    // Best-effort — if a non-serialisable value sneaks in, surface
    // the failure as a stub instead of throwing in the render path.
    return '[unserialisable payload]';
  }
}
