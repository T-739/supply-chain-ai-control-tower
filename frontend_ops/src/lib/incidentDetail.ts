/**
 * Pure helpers for the Incident Detail page (M4.5).
 *
 * Keeps formatting / payload-rendering logic out of the React
 * component so it stays unit-testable in M4.9.
 */

import type { EventRead } from './opsSchemas';

/**
 * Stringify an event payload for read-only display. We keep this
 * trivial — pretty-printed JSON, two-space indent. The detail page
 * does not interpret payload shape; events are operator context,
 * not a typed contract on the operations surface.
 */
export function formatEventPayload(
  payload: EventRead['payload_json'],
): string | null {
  if (payload === null || payload === undefined) {
    return null;
  }
  try {
    return JSON.stringify(payload, null, 2);
  } catch {
    // Defensive: payload comes from JSON already, but guard so a
    // pathological circular reference (impossible from JSON) does
    // not crash the page.
    return String(payload);
  }
}
