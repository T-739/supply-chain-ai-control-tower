'use client';

/**
 * AuditTimeline — M4.6.
 *
 * Read-only render of the append-only audit ledger for one
 * incident. Fetches `GET /ops/incidents/{id}/audit` via the
 * existing `fetchIncidentAudit` helper, validates the response
 * with the existing Zod schema, and renders one of loading /
 * error / empty / loaded states.
 *
 * Audit rows are evidence, not state:
 *   - The backend orders them `created_at ASC, id ASC`; the UI
 *     renders that order verbatim. No client sort, no filter.
 *   - There are no controls that mutate, hide, or annotate rows.
 *     `audit_logs` is enforced append-only at the DB layer
 *     (see PRODUCTIZATION_BOUNDARY.md §2.8).
 *   - No mock data on any path; if the backend is unreachable, the
 *     operator sees the error state, not invented rows.
 */

import { useEffect, useState } from 'react';

import {
  actorDisplay,
  eventLabel,
  formatAuditJson,
} from '@/lib/auditTimeline';
import { formatTimestamp } from '@/lib/incidentQueue';
import { OpsApiError, fetchIncidentAudit } from '@/lib/opsApi';
import type { AuditLogRead } from '@/lib/opsSchemas';

type TimelineState =
  | { kind: 'loading' }
  | { kind: 'error'; error: OpsApiError | Error }
  | { kind: 'loaded'; items: AuditLogRead[]; count: number };

export function AuditTimeline({
  incidentId,
  refreshKey = 0,
}: {
  incidentId: string;
  /**
   * Bump to force a refetch — used by the parent to refresh the
   * timeline after a successful write (e.g. a signed human
   * decision in M4.7). Defaults to 0 when the parent does not
   * need a refresh hook.
   */
  refreshKey?: number;
}) {
  const [state, setState] = useState<TimelineState>({ kind: 'loading' });

  useEffect(() => {
    let cancelled = false;
    setState({ kind: 'loading' });
    fetchIncidentAudit(incidentId)
      .then((res) => {
        if (cancelled) return;
        setState({ kind: 'loaded', items: res.items, count: res.count });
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
  }, [incidentId, refreshKey]);

  return (
    <section className="audit-timeline" aria-label="Audit timeline">
      <header className="audit-timeline__header">
        <h2>Audit timeline</h2>
        <p className="audit-timeline__lede">
          Append-only evidence: every event, status transition, recommendation
          run, and signed decision recorded by <code>backend_ops</code> for
          this incident, in chronological order. The Operator Console only
          reads this log — it cannot edit, delete, or reorder rows.
        </p>
      </header>

      {state.kind === 'loading' && (
        <p className="audit-timeline__status">
          Loading audit timeline…
        </p>
      )}

      {state.kind === 'error' && <AuditTimelineError error={state.error} />}

      {state.kind === 'loaded' && state.items.length === 0 && (
        <p className="audit-timeline__empty">
          No audit rows recorded for this incident yet.
        </p>
      )}

      {state.kind === 'loaded' && state.items.length > 0 && (
        <>
          <p className="audit-timeline__count">
            {state.count} audit row{state.count === 1 ? '' : 's'} (chronological).
          </p>
          <ol className="audit-timeline__list">
            {state.items.map((row) => (
              <AuditRow key={row.id} row={row} />
            ))}
          </ol>
        </>
      )}
    </section>
  );
}

/* ------------------------------------------------------------- *
 * Row                                                           *
 * ------------------------------------------------------------- */

function AuditRow({ row }: { row: AuditLogRead }) {
  const before = formatAuditJson(row.before_json);
  const after = formatAuditJson(row.after_json);
  return (
    <li className="audit-timeline__item">
      <div className="audit-timeline__item-head">
        <span className="audit-timeline__event">{eventLabel(row.event_name)}</span>
        <span className="audit-timeline__event-raw">
          <code>{row.event_name}</code>
        </span>
        <span className="audit-timeline__time">
          {formatTimestamp(row.created_at)}
        </span>
      </div>
      <dl className="audit-timeline__meta">
        <div>
          <dt>Actor</dt>
          <dd>{actorDisplay(row.actor_type, row.actor_id)}</dd>
        </div>
        <div>
          <dt>Audit id</dt>
          <dd>
            <code>{row.id}</code>
          </dd>
        </div>
      </dl>
      <div className="audit-timeline__sides">
        <AuditSide label="Before" json={before} />
        <AuditSide label="After" json={after} />
      </div>
    </li>
  );
}

function AuditSide({
  label,
  json,
}: {
  label: string;
  json: string | null;
}) {
  if (json === null) {
    return (
      <div className="audit-timeline__side audit-timeline__side--empty">
        <span className="audit-timeline__side-label">{label}</span>
        <span className="audit-timeline__side-absent">—</span>
      </div>
    );
  }
  return (
    <details className="audit-timeline__side">
      <summary>
        <span className="audit-timeline__side-label">{label}</span>
        <span className="audit-timeline__side-hint">expand</span>
      </summary>
      <pre>{json}</pre>
    </details>
  );
}

/* ------------------------------------------------------------- *
 * Error                                                         *
 * ------------------------------------------------------------- */

function AuditTimelineError({ error }: { error: Error }) {
  const isOps = error instanceof OpsApiError;
  const kind = isOps ? error.kind : 'unknown';
  const status = isOps ? error.status : undefined;
  const detail = isOps ? error.detail : undefined;

  return (
    <div className="incident-queue__error" role="alert">
      <p className="incident-queue__error-headline">
        Could not load the audit timeline from the Operations API.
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
        <code>http://localhost:8002</code>).
      </p>
    </div>
  );
}
