/**
 * Pure helpers for the M7.7a Operator Console export panel.
 *
 * Mirrors the backend M7.3b export endpoint contract in
 * `backend_ops/app/api/incidents.py` /
 * `backend_ops/app/services/evidence_export_service.py`:
 *
 *   - The endpoint at
 *     `POST /ops/incidents/{incident_id}/export-bundle`
 *     wraps the M7.2a snapshot → M7.2b writer pipeline + the
 *     M7.3a `evidence_exports` row + an `evidence.exported`
 *     audit row, all atomically.
 *   - The non-exportable incident statuses (`OPEN`,
 *     `WAITING_HUMAN`, `ACTION_SUBMITTED`) are rejected by the
 *     M7.2a collector with a 409 reason code; we mirror the
 *     UX-side guard here so the operator sees a coherent
 *     explanation before the request is even attempted. The
 *     backend remains authoritative.
 *   - The B5 link is intentionally a base/catalog link only —
 *     the B5 frontend does not (yet) expose a deterministic
 *     deep-link route for product evidence bundles, and this
 *     slice is forbidden from modifying B5. The operator gets
 *     a clearly-labelled link plus a copyable `bundle_id`.
 */

import type { IncidentStatus } from './opsSchemas';

/**
 * Audit event name written by the M7.3b export endpoint into
 * `audit_logs.event_name` for the row it appends inside the
 * same transaction. The backend response carries it verbatim,
 * but we surface this constant explicitly so the panel can
 * cross-reference the audit timeline entry without re-parsing
 * the response shape.
 */
export const EXPORT_BUNDLE_AUDIT_EVENT_NAME = 'evidence.exported';

/**
 * Statuses for which the M7.2a collector accepts an export
 * request. Mirrors `EXPORTABLE_INCIDENT_STATUSES` on the
 * backend.
 *
 * Client-side disabling for non-exportable statuses is a UX
 * shortcut, not a security boundary — the backend would still
 * reject with 409 carrying the closed reason code
 * `INCIDENT_STATUS_NOT_EXPORTABLE`.
 */
export const EXPORTABLE_INCIDENT_STATUSES: ReadonlySet<IncidentStatus> =
  new Set<IncidentStatus>(['RESOLVED', 'CLOSED']);

export function isExportableStatus(status: IncidentStatus): boolean {
  return EXPORTABLE_INCIDENT_STATUSES.has(status);
}

export const NON_EXPORTABLE_REASON: Record<IncidentStatus, string> = {
  OPEN: 'Evidence export is available after the incident is RESOLVED or CLOSED — the supervised pipeline must complete first.',
  WAITING_HUMAN:
    'Evidence export is available after the incident is RESOLVED or CLOSED. Sign the human decision and finish the lifecycle first.',
  ACTION_SUBMITTED:
    'Evidence export is available after the incident is RESOLVED or CLOSED. Record the observed outcome and resolve the incident first.',
  RESOLVED: '',
  CLOSED: '',
};

/**
 * Default base URL of the B5 Evidence Console as exposed by
 * the local Compose stack (`docker-compose.yml`'s `frontend`
 * service is published on `:3000`). Operators running outside
 * Compose can override at build time via
 * `NEXT_PUBLIC_B5_BASE_URL`.
 *
 * The exported bundle id is intentionally NOT appended to the
 * URL: the B5 frontend does not currently expose a public deep-
 * link route for product evidence bundles, and this slice is
 * forbidden from modifying B5. The link drops the operator on
 * the catalog / index page; the panel surfaces the
 * `bundle_id` separately so the operator knows which bundle to
 * pick.
 */
export const DEFAULT_B5_CONSOLE_BASE_URL = 'http://localhost:3000';

/**
 * Resolve the B5 Evidence Console base URL.
 *
 * Reads `NEXT_PUBLIC_B5_BASE_URL` at call time (not at module
 * load) so tests can drive different environments without
 * needing to reload the module. Trims the trailing slash so
 * callers can append paths uniformly.
 */
export function getB5ConsoleBaseUrl(): string {
  const fromEnv = process.env.NEXT_PUBLIC_B5_BASE_URL;
  const candidate =
    fromEnv && fromEnv.length > 0 ? fromEnv : DEFAULT_B5_CONSOLE_BASE_URL;
  return candidate.replace(/\/+$/, '');
}
