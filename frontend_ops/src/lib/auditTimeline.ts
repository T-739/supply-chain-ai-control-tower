/**
 * Pure helpers for the Audit Timeline (M4.6).
 *
 * Audit rows arrive from `GET /ops/incidents/{id}/audit` already
 * ordered by the backend: `created_at ASC, id ASC` (see
 * `backend_ops/app/services/incidents.get_audit_timeline`). The UI
 * MUST NOT mutate or re-order this list — audit is append-only
 * evidence and the chronological order is part of the contract.
 *
 * No React, no fetch, no `localStorage` here.
 */

import type { AuditActorType, AuditLogRead } from './opsSchemas';

/**
 * Map the backend `event_name` (e.g. `incident.human_decision.signed`)
 * to a short, human-readable label for the timeline header. Falls
 * back to the raw event_name for unknown values so a future backend
 * event does not become a silent blank.
 */
const EVENT_LABELS: Record<string, string> = {
  'incident.created': 'Incident created',
  'incident.event.appended': 'Event appended',
  'incident.status.transitioned': 'Status transitioned',
  'incident.human_decision.signed': 'Human decision signed',
  'recommendation.run': 'Recommendation run',
};

export function eventLabel(eventName: string): string {
  return EVENT_LABELS[eventName] ?? eventName;
}

/**
 * One-line actor display: `USER user_ops_manager`, `SYSTEM`,
 * `CONNECTOR (anonymous)` etc. Mirrors the backend `actor_type`
 * Literal and treats a missing `actor_id` as "no specific actor".
 */
export function actorDisplay(
  actorType: AuditActorType,
  actorId: string | null | undefined,
): string {
  if (actorId && actorId.length > 0) {
    return `${actorType} · ${actorId}`;
  }
  return actorType;
}

/**
 * Pretty-printed JSON for the collapsible before/after panels.
 * Returns `null` when the side is absent so the component can show
 * an explicit "—" instead of an empty `{}`.
 */
export function formatAuditJson(
  side: AuditLogRead['before_json'] | AuditLogRead['after_json'],
): string | null {
  if (side === null || side === undefined) return null;
  try {
    return JSON.stringify(side, null, 2);
  } catch {
    // Defensive: payload originated as JSON, so this is unreachable
    // unless something pathological is passed.
    return String(side);
  }
}
