/**
 * Pure helpers for the Close Incident form (M5.7.4).
 *
 * Mirrors the backend M5.6 lifecycle guard in
 * `backend_ops/app/services/incidents.py`:
 *
 *   - The supervised close path transitions an incident to
 *     `RESOLVED` via the existing
 *     `POST /ops/incidents/{id}/status-transition` route.
 *   - The guard rejects the transition with HTTP 409 unless the
 *     incident already has at least one `action_attempts` row and
 *     one `observed_outcomes` row. Reason codes:
 *       - `CLOSE_INCIDENT_REQUIRES_ACTION_ATTEMPT`
 *       - `CLOSE_INCIDENT_REQUIRES_OBSERVED_OUTCOME`
 *   - The `RESOLVED → CLOSED` archival edge is intentionally
 *     **not** exposed by this slice; closing-as-resolved is the
 *     operator's terminal action in v0.1.
 *
 * Client-side disabling for already-terminal statuses is a UX
 * shortcut, not a security boundary — the backend would still
 * reject a same-status transition with 409 ("same-status
 * transitions are not allowed").
 */

import type { IncidentStatus } from './opsSchemas';

/**
 * Target status the panel transitions an incident into. The
 * panel deliberately does NOT expose an arbitrary picker — only
 * RESOLVED is reachable from this UI.
 */
export const CLOSE_TARGET_STATUS: IncidentStatus = 'RESOLVED';

/**
 * Closed audit event name written by the M2.6 status-transition
 * service. The backend `IncidentStatusTransitionResponse` does
 * NOT carry the audit event name verbatim — only the audit log
 * id — so the panel surfaces this constant explicitly so the
 * operator can match the audit-timeline entry.
 */
export const STATUS_TRANSITIONED_AUDIT_EVENT_NAME =
  'incident.status.transitioned';

/**
 * Statuses that the M5.7.4 panel treats as terminal — i.e. the
 * "Resolve incident" submit is disabled and an explanatory note
 * is shown instead.
 *
 * Both `RESOLVED` and `CLOSED` are terminal for this slice's
 * purposes:
 *   - `RESOLVED` would be a same-status no-op (backend 409).
 *   - `CLOSED` is the archival follow-up; transitioning out of
 *     it is forbidden by the M2.6 graph (`CLOSED` → ∅).
 */
export const ALREADY_TERMINAL_STATUSES: ReadonlySet<IncidentStatus> =
  new Set<IncidentStatus>(['RESOLVED', 'CLOSED']);

export function isAlreadyTerminal(status: IncidentStatus): boolean {
  return ALREADY_TERMINAL_STATUSES.has(status);
}

/**
 * Closed reason-code vocabulary the M5.6 lifecycle guard can
 * return on 409. Other 409 codes (e.g. M2.6 graph violations
 * like "transition X -> Y is not allowed") fall through to the
 * raw backend detail string — those are not part of the M5.6
 * closed set.
 */
const CLOSE_GUARD_REASON_LABELS: Record<string, string> = {
  CLOSE_INCIDENT_REQUIRES_ACTION_ATTEMPT:
    'No action attempt recorded yet for this incident — execute the action first.',
  CLOSE_INCIDENT_REQUIRES_OBSERVED_OUTCOME:
    'No observed outcome recorded yet for this incident — record the outcome first.',
};

/**
 * Human-readable short label for an M5.6 guard reason code.
 * Unknown codes return the raw code so the operator never sees
 * a silently dropped value.
 */
export function reasonCodeLabel(code: string): string {
  return CLOSE_GUARD_REASON_LABELS[code] ?? code;
}
