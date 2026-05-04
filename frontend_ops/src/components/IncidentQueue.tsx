'use client';

/**
 * IncidentQueue — M4.4.
 *
 * Read-only Operator Console queue. Fetches `GET /ops/incidents`
 * once on mount via the existing `fetchIncidents` helper (which
 * goes through the `/ops/:path*` rewrite proxy in `next.config.js`)
 * and renders one of four states: loading, error, empty, loaded.
 *
 * Filtering is purely client-side over the loaded snapshot — the
 * v0.1 backend serves the full demo set on a single page (≤ 10s of
 * incidents) and does not paginate. Filter dropdowns are built from
 * the values actually present in the response so they cannot drift
 * from the backend's free-string vocabulary for `severity` and
 * `incident_type`.
 *
 * No mock data: if the backend is unreachable, the user sees the
 * error state rather than fake incidents.
 *
 * The "Open detail" affordance is intentionally disabled — the
 * detail route lands in M4.5.
 */

import { useEffect, useMemo, useState } from 'react';

import { OpsApiError, fetchIncidents } from '@/lib/opsApi';
import {
  DEFAULT_FILTERS,
  type IncidentQueueFilters,
  distinctValues,
  filterIncidents,
  formatTimestamp,
  isSlaOverdue,
  summarizeIncidents,
} from '@/lib/incidentQueue';
import type { IncidentRead, IncidentStatus } from '@/lib/opsSchemas';

const STATUS_OPTIONS: readonly (IncidentStatus | 'ALL')[] = [
  'ALL',
  'OPEN',
  'WAITING_HUMAN',
  'ACTION_SUBMITTED',
  'RESOLVED',
  'CLOSED',
];

type QueueState =
  | { kind: 'loading' }
  | { kind: 'error'; error: OpsApiError | Error }
  | { kind: 'loaded'; items: IncidentRead[] };

export function IncidentQueue() {
  const [state, setState] = useState<QueueState>({ kind: 'loading' });
  const [filters, setFilters] = useState<IncidentQueueFilters>(DEFAULT_FILTERS);

  useEffect(() => {
    let cancelled = false;
    setState({ kind: 'loading' });
    fetchIncidents()
      .then((res) => {
        if (cancelled) return;
        setState({ kind: 'loaded', items: res.items });
      })
      .catch((err) => {
        if (cancelled) return;
        setState({
          kind: 'error',
          error: err instanceof Error ? err : new Error(String(err)),
        });
      });
    return () => {
      cancelled = true;
    };
  }, []);

  const items = state.kind === 'loaded' ? state.items : [];
  const summary = useMemo(() => summarizeIncidents(items), [items]);
  const visible = useMemo(
    () => filterIncidents(items, filters),
    [items, filters],
  );
  const severityOptions = useMemo(
    () => distinctValues(items, 'severity'),
    [items],
  );
  const incidentTypeOptions = useMemo(
    () => distinctValues(items, 'incident_type'),
    [items],
  );

  return (
    <section className="incident-queue" aria-label="Incident queue">
      <header className="incident-queue__header">
        <h1>Incident Queue</h1>
        <p className="incident-queue__lede">
          Live supply-chain exceptions awaiting operator triage and signed
          decisions. This is the product entry point — open an incident,
          review the governed recommendation, and sign approve / reject /
          override. Not a chatbot.
        </p>
      </header>

      <IncidentQueueSummary
        summary={summary}
        loading={state.kind === 'loading'}
      />

      <IncidentQueueFilters
        filters={filters}
        onChange={setFilters}
        severityOptions={severityOptions}
        incidentTypeOptions={incidentTypeOptions}
        disabled={state.kind !== 'loaded'}
      />

      {state.kind === 'loading' && (
        <p className="incident-queue__status incident-queue__status--loading">
          Loading incidents from the Operations API…
        </p>
      )}

      {state.kind === 'error' && <IncidentQueueError error={state.error} />}

      {state.kind === 'loaded' && state.items.length === 0 && (
        <div className="incident-queue__empty">
          <p>No incidents in the Operations DB yet.</p>
          <p className="incident-queue__empty-hint">
            Seed the demo dataset with{' '}
            <code>python3 -m backend_ops.scripts.seed_demo</code> against a
            running Postgres, then refresh.
          </p>
        </div>
      )}

      {state.kind === 'loaded' && state.items.length > 0 && (
        <IncidentQueueTable
          items={visible}
          totalLoaded={state.items.length}
          filtersActive={
            filters.status !== 'ALL' ||
            filters.severity !== 'ALL' ||
            filters.incidentType !== 'ALL' ||
            filters.search.trim().length > 0
          }
        />
      )}
    </section>
  );
}

/* ------------------------------------------------------------- *
 * Summary                                                       *
 * ------------------------------------------------------------- */

function IncidentQueueSummary({
  summary,
  loading,
}: {
  summary: ReturnType<typeof summarizeIncidents>;
  loading: boolean;
}) {
  const cell = (n: number) => (loading ? '…' : String(n));
  return (
    <dl className="incident-queue__summary" aria-label="Queue summary">
      <div className="incident-queue__summary-cell">
        <dt>Total</dt>
        <dd>{cell(summary.total)}</dd>
      </div>
      <div className="incident-queue__summary-cell">
        <dt>Open</dt>
        <dd>{cell(summary.open)}</dd>
      </div>
      <div className="incident-queue__summary-cell">
        <dt>Waiting human</dt>
        <dd>{cell(summary.waitingHuman)}</dd>
      </div>
      <div className="incident-queue__summary-cell">
        <dt>High severity</dt>
        <dd>{cell(summary.highSeverity)}</dd>
      </div>
      <div className="incident-queue__summary-cell">
        <dt>Overdue SLA</dt>
        <dd>{cell(summary.overdueSla)}</dd>
      </div>
    </dl>
  );
}

/* ------------------------------------------------------------- *
 * Filters                                                       *
 * ------------------------------------------------------------- */

function IncidentQueueFilters({
  filters,
  onChange,
  severityOptions,
  incidentTypeOptions,
  disabled,
}: {
  filters: IncidentQueueFilters;
  onChange: (next: IncidentQueueFilters) => void;
  severityOptions: string[];
  incidentTypeOptions: string[];
  disabled: boolean;
}) {
  return (
    <div className="incident-queue__filters" role="group" aria-label="Filters">
      <label className="incident-queue__filter">
        <span>Status</span>
        <select
          value={filters.status}
          disabled={disabled}
          onChange={(e) =>
            onChange({
              ...filters,
              status: e.target.value as IncidentQueueFilters['status'],
            })
          }
        >
          {STATUS_OPTIONS.map((s) => (
            <option key={s} value={s}>
              {s}
            </option>
          ))}
        </select>
      </label>

      <label className="incident-queue__filter">
        <span>Severity</span>
        <select
          value={filters.severity}
          disabled={disabled || severityOptions.length === 0}
          onChange={(e) =>
            onChange({ ...filters, severity: e.target.value })
          }
        >
          <option value="ALL">ALL</option>
          {severityOptions.map((s) => (
            <option key={s} value={s}>
              {s}
            </option>
          ))}
        </select>
      </label>

      <label className="incident-queue__filter">
        <span>Type</span>
        <select
          value={filters.incidentType}
          disabled={disabled || incidentTypeOptions.length === 0}
          onChange={(e) =>
            onChange({ ...filters, incidentType: e.target.value })
          }
        >
          <option value="ALL">ALL</option>
          {incidentTypeOptions.map((t) => (
            <option key={t} value={t}>
              {t}
            </option>
          ))}
        </select>
      </label>

      <label className="incident-queue__filter incident-queue__filter--search">
        <span>Search</span>
        <input
          type="search"
          placeholder="title or id"
          value={filters.search}
          disabled={disabled}
          onChange={(e) => onChange({ ...filters, search: e.target.value })}
        />
      </label>
    </div>
  );
}

/* ------------------------------------------------------------- *
 * Table                                                         *
 * ------------------------------------------------------------- */

function IncidentQueueTable({
  items,
  totalLoaded,
  filtersActive,
}: {
  items: IncidentRead[];
  totalLoaded: number;
  filtersActive: boolean;
}) {
  return (
    <>
      <p className="incident-queue__count">
        Showing {items.length} of {totalLoaded} incident
        {totalLoaded === 1 ? '' : 's'}
        {filtersActive ? ' (filters applied)' : ''}.
      </p>

      {items.length === 0 ? (
        <p className="incident-queue__status incident-queue__status--empty">
          No incidents match the current filters.
        </p>
      ) : (
        <div className="incident-queue__table-wrap">
          <table className="incident-queue__table">
            <thead>
              <tr>
                <th scope="col">Title</th>
                <th scope="col">Type</th>
                <th scope="col">Severity</th>
                <th scope="col">Status</th>
                <th scope="col">SLA deadline</th>
                <th scope="col">Created</th>
                <th scope="col">Updated</th>
                <th scope="col" aria-label="Detail action" />
              </tr>
            </thead>
            <tbody>
              {items.map((row) => {
                const overdue = isSlaOverdue(row.sla_deadline_at);
                return (
                  <tr key={row.id}>
                    <td>
                      <div className="incident-queue__title">{row.title}</div>
                      <div className="incident-queue__id">
                        <code>{row.id}</code>
                      </div>
                    </td>
                    <td>{row.incident_type}</td>
                    <td>
                      <SeverityBadge severity={row.severity} />
                    </td>
                    <td>
                      <StatusBadge status={row.status} />
                    </td>
                    <td>
                      {formatTimestamp(row.sla_deadline_at)}
                      {overdue && (
                        <span
                          className="incident-queue__overdue"
                          title="SLA deadline has passed"
                        >
                          {' '}
                          OVERDUE
                        </span>
                      )}
                    </td>
                    <td>{formatTimestamp(row.created_at)}</td>
                    <td>{formatTimestamp(row.updated_at)}</td>
                    <td>
                      <button
                        type="button"
                        className="incident-queue__detail-btn"
                        disabled
                        title="Incident detail page lands in M4.5"
                      >
                        Open · M4.5
                      </button>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </>
  );
}

function StatusBadge({ status }: { status: IncidentStatus }) {
  const className = `incident-queue__badge incident-queue__badge--status incident-queue__badge--status-${status.toLowerCase()}`;
  return <span className={className}>{status}</span>;
}

function SeverityBadge({ severity }: { severity: string }) {
  const tone = severity.toUpperCase();
  const className = `incident-queue__badge incident-queue__badge--severity incident-queue__badge--severity-${tone.toLowerCase()}`;
  return <span className={className}>{severity}</span>;
}

/* ------------------------------------------------------------- *
 * Error                                                         *
 * ------------------------------------------------------------- */

function IncidentQueueError({ error }: { error: Error }) {
  const isOps = error instanceof OpsApiError;
  const kind = isOps ? error.kind : 'unknown';
  const status = isOps ? error.status : undefined;
  const detail = isOps ? error.detail : undefined;

  return (
    <div className="incident-queue__error" role="alert">
      <p className="incident-queue__error-headline">
        Could not load incidents from the Operations API.
      </p>
      <dl className="incident-queue__error-meta">
        <div>
          <dt>Kind</dt>
          <dd>
            <code>{kind}</code>
          </dd>
        </div>
        {status !== undefined && (
          <div>
            <dt>HTTP status</dt>
            <dd>
              <code>{status}</code>
            </dd>
          </div>
        )}
        {detail && (
          <div>
            <dt>Detail</dt>
            <dd>{detail}</dd>
          </div>
        )}
      </dl>
      <p className="incident-queue__error-hint">
        Check that <code>backend_ops</code> is running on the configured
        <code> OPERATIONS_API_BASE_URL</code> (default{' '}
        <code>http://localhost:8002</code>) and that the next.js dev server
        can reach it.
      </p>
    </div>
  );
}
