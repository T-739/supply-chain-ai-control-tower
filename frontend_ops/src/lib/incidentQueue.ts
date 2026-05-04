/**
 * Pure helpers for the Incident Queue (M4.4).
 *
 * Kept separate from the React component so the filter / summary
 * logic is easy to unit-test in M4.9 and so the component file
 * stays focused on rendering + state.
 *
 * No React, no fetch, no `localStorage`, no date library — just
 * functions on `IncidentRead` data shapes.
 */

import type {
  IncidentRead,
  IncidentStatus,
} from './opsSchemas';

/* ------------------------------------------------------------- *
 * Filtering                                                     *
 * ------------------------------------------------------------- */

export type IncidentQueueFilters = {
  status: IncidentStatus | 'ALL';
  severity: string | 'ALL';
  incidentType: string | 'ALL';
  /** Free-text matched against `title` and `id` (case-insensitive). */
  search: string;
};

export const DEFAULT_FILTERS: IncidentQueueFilters = {
  status: 'ALL',
  severity: 'ALL',
  incidentType: 'ALL',
  search: '',
};

export function filterIncidents(
  items: readonly IncidentRead[],
  filters: IncidentQueueFilters,
): IncidentRead[] {
  const search = filters.search.trim().toLowerCase();
  return items.filter((row) => {
    if (filters.status !== 'ALL' && row.status !== filters.status) {
      return false;
    }
    if (filters.severity !== 'ALL' && row.severity !== filters.severity) {
      return false;
    }
    if (
      filters.incidentType !== 'ALL' &&
      row.incident_type !== filters.incidentType
    ) {
      return false;
    }
    if (search.length > 0) {
      const hay = `${row.title} ${row.id}`.toLowerCase();
      if (!hay.includes(search)) {
        return false;
      }
    }
    return true;
  });
}

/**
 * Distinct values present in the loaded set, sorted ascending.
 * Used to build the filter dropdowns from real data rather than a
 * hard-coded list.
 */
export function distinctValues<K extends keyof IncidentRead>(
  items: readonly IncidentRead[],
  key: K,
): string[] {
  const seen = new Set<string>();
  for (const row of items) {
    const v = row[key];
    if (typeof v === 'string' && v.length > 0) {
      seen.add(v);
    }
  }
  return Array.from(seen).sort();
}

/* ------------------------------------------------------------- *
 * Summary metrics                                               *
 * ------------------------------------------------------------- */

export type IncidentQueueSummary = {
  total: number;
  /** `OPEN` incidents — initial triage backlog. */
  open: number;
  /** `WAITING_HUMAN` — needs an operator decision. */
  waitingHuman: number;
  /** Severity equal to `HIGH` (case-insensitive). */
  highSeverity: number;
  /**
   * Incidents whose `sla_deadline_at` has already passed at `now`.
   * Computed only when `sla_deadline_at` is present and parseable;
   * incidents without a deadline are never counted as overdue.
   */
  overdueSla: number;
};

export function summarizeIncidents(
  items: readonly IncidentRead[],
  now: Date = new Date(),
): IncidentQueueSummary {
  const summary: IncidentQueueSummary = {
    total: items.length,
    open: 0,
    waitingHuman: 0,
    highSeverity: 0,
    overdueSla: 0,
  };
  const nowMs = now.getTime();
  for (const row of items) {
    if (row.status === 'OPEN') summary.open += 1;
    if (row.status === 'WAITING_HUMAN') summary.waitingHuman += 1;
    if (row.severity.toUpperCase() === 'HIGH') summary.highSeverity += 1;
    if (row.sla_deadline_at) {
      const deadline = Date.parse(row.sla_deadline_at);
      if (Number.isFinite(deadline) && deadline < nowMs) {
        summary.overdueSla += 1;
      }
    }
  }
  return summary;
}

/* ------------------------------------------------------------- *
 * Formatting                                                    *
 * ------------------------------------------------------------- */

/** Stable, locale-neutral display for backend ISO timestamps. */
export function formatTimestamp(value: string | null | undefined): string {
  if (!value) return '—';
  const ms = Date.parse(value);
  if (!Number.isFinite(ms)) return value;
  const d = new Date(ms);
  // YYYY-MM-DD HH:MM (UTC) — auditable and unambiguous; the demo
  // is not localised in v0.1.
  const pad = (n: number) => String(n).padStart(2, '0');
  return (
    `${d.getUTCFullYear()}-${pad(d.getUTCMonth() + 1)}-${pad(d.getUTCDate())}` +
    ` ${pad(d.getUTCHours())}:${pad(d.getUTCMinutes())} UTC`
  );
}

/**
 * SLA cell label: `—` when absent, the formatted timestamp otherwise.
 * The "overdue" badge is rendered separately by the component using
 * `isSlaOverdue`.
 */
export function isSlaOverdue(
  value: string | null | undefined,
  now: Date = new Date(),
): boolean {
  if (!value) return false;
  const ms = Date.parse(value);
  return Number.isFinite(ms) && ms < now.getTime();
}
