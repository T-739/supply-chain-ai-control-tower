'use client';

/**
 * IncidentDetail — M4.5.
 *
 * Read-only detail view for one incident. Fetches
 * `GET /ops/incidents/{id}` via the existing `fetchIncidentDetail`
 * helper (same `/ops/:path*` rewrite as the queue), renders one of
 * loading / not-found / error / loaded states, and lays out the
 * Decision Workspace shell below the event history.
 *
 * No mock data on any path. No write controls. No call to the
 * recommendation route — the latest recommendation read contract
 * is a future backend decision and the shell makes that explicit.
 */

import Link from 'next/link';
import { useEffect, useState } from 'react';

import { ActionExecutionPanel } from '@/components/ActionExecutionPanel';
import { AuditTimeline } from '@/components/AuditTimeline';
import { CloseIncidentPanel } from '@/components/CloseIncidentPanel';
import { ExportBundlePanel } from '@/components/ExportBundlePanel';
import { HumanDecisionPanel } from '@/components/HumanDecisionPanel';
import { RecordOutcomePanel } from '@/components/RecordOutcomePanel';
import { RunRecommendationPanel } from '@/components/RunRecommendationPanel';
import { formatTimestamp, isSlaOverdue } from '@/lib/incidentQueue';
import { formatEventPayload } from '@/lib/incidentDetail';
import { OpsApiError, fetchIncidentDetail } from '@/lib/opsApi';
import type {
  EventRead,
  IncidentDetailResponse,
  IncidentRead,
  IncidentStatus,
} from '@/lib/opsSchemas';

type DetailState =
  | { kind: 'loading' }
  | { kind: 'error'; error: OpsApiError | Error }
  | { kind: 'loaded'; data: IncidentDetailResponse };

export function IncidentDetail({ incidentId }: { incidentId: string }) {
  const [state, setState] = useState<DetailState>({ kind: 'loading' });

  useEffect(() => {
    let cancelled = false;
    setState({ kind: 'loading' });
    fetchIncidentDetail(incidentId)
      .then((data) => {
        if (cancelled) return;
        setState({ kind: 'loaded', data });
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
  }, [incidentId]);

  return (
    <section className="incident-detail" aria-label="Incident detail">
      <BackLink />

      {state.kind === 'loading' && (
        <p className="incident-detail__status">
          Loading incident <code>{incidentId}</code>…
        </p>
      )}

      {state.kind === 'error' && (
        <IncidentDetailError error={state.error} incidentId={incidentId} />
      )}

      {state.kind === 'loaded' && (
        <IncidentDetailLoaded data={state.data} />
      )}
    </section>
  );
}

function BackLink() {
  return (
    <p className="incident-detail__back">
      <Link href="/" className="incident-detail__back-link">
        ← Back to queue
      </Link>
    </p>
  );
}

function IncidentDetailLoaded({ data }: { data: IncidentDetailResponse }) {
  const { incident, events } = data;
  // Bumped after any successful write (run-recommendation / sign
  // human-decision / execute-action / record-outcome /
  // close-incident) to force `AuditTimeline` to refetch so the
  // newly-appended audit row is immediately visible. Detail /
  // events are not refetched here. M5.4.2 records an
  // `action_attempts` row + audit row, M5.5.2 records an
  // `observed_outcomes` row + audit row, and neither touches the
  // incident. M5.7.4's close-incident path *does* mutate
  // `incidents.status` + `updated_at` on the backend, but the
  // `CloseIncidentPanel` surfaces the post-transition status from
  // the response and tells the operator to reload for the page
  // header to refresh — we deliberately do not optimistically
  // mutate the parent incident here.
  const [auditRefreshKey, setAuditRefreshKey] = useState(0);
  const bumpAudit = () => setAuditRefreshKey((k) => k + 1);

  return (
    <>
      <IncidentHeader incident={incident} />
      <IncidentMeta incident={incident} />
      <EventHistory events={events} />
      <RunRecommendationPanel
        incidentId={incident.id}
        onRecommendationRun={bumpAudit}
      />
      <HumanDecisionPanel
        incidentId={incident.id}
        onDecisionSigned={bumpAudit}
      />
      <ActionExecutionPanel
        incidentId={incident.id}
        onActionExecuted={bumpAudit}
      />
      <RecordOutcomePanel
        incidentId={incident.id}
        onOutcomeRecorded={bumpAudit}
      />
      <CloseIncidentPanel
        incidentId={incident.id}
        currentStatus={incident.status}
        onIncidentResolved={bumpAudit}
      />
      <ExportBundlePanel
        incidentId={incident.id}
        currentStatus={incident.status}
        onBundleExported={bumpAudit}
      />
      <AuditTimeline incidentId={incident.id} refreshKey={auditRefreshKey} />
    </>
  );
}

/* ------------------------------------------------------------- *
 * Header / meta                                                 *
 * ------------------------------------------------------------- */

function IncidentHeader({ incident }: { incident: IncidentRead }) {
  return (
    <header className="incident-detail__header">
      <div className="incident-detail__title-row">
        <h1 className="incident-detail__title">{incident.title}</h1>
        <div className="incident-detail__title-badges">
          <SeverityBadge severity={incident.severity} />
          <StatusBadge status={incident.status} />
        </div>
      </div>
      <p className="incident-detail__id">
        <code>{incident.id}</code>
      </p>
    </header>
  );
}

function IncidentMeta({ incident }: { incident: IncidentRead }) {
  const overdue = isSlaOverdue(incident.sla_deadline_at);
  return (
    <dl className="incident-detail__meta" aria-label="Incident metadata">
      <div>
        <dt>Type</dt>
        <dd>{incident.incident_type}</dd>
      </div>
      <div>
        <dt>SLA deadline</dt>
        <dd>
          {formatTimestamp(incident.sla_deadline_at)}
          {overdue && (
            <span
              className="incident-queue__overdue"
              title="SLA deadline has passed"
            >
              {' '}
              OVERDUE
            </span>
          )}
        </dd>
      </div>
      <div>
        <dt>Created</dt>
        <dd>{formatTimestamp(incident.created_at)}</dd>
      </div>
      <div>
        <dt>Updated</dt>
        <dd>{formatTimestamp(incident.updated_at)}</dd>
      </div>
      <div>
        <dt>Network</dt>
        <dd>
          {incident.network_id ? <code>{incident.network_id}</code> : '—'}
        </dd>
      </div>
      <div>
        <dt>Organization</dt>
        <dd>
          <code>{incident.organization_id}</code>
        </dd>
      </div>
    </dl>
  );
}

/* ------------------------------------------------------------- *
 * Event history                                                 *
 * ------------------------------------------------------------- */

function EventHistory({ events }: { events: EventRead[] }) {
  return (
    <section className="event-history" aria-label="Event history">
      <header className="event-history__header">
        <h2>Event history</h2>
        <p className="event-history__lede">
          Forward-chronological event ledger for this incident, ordered by
          received time. Events are append-only on the backend.
        </p>
      </header>
      {events.length === 0 ? (
        <p className="event-history__empty">
          No events recorded for this incident yet.
        </p>
      ) : (
        <ol className="event-history__list">
          {events.map((e) => {
            const payload = formatEventPayload(e.payload_json);
            return (
              <li className="event-history__item" key={e.id}>
                <div className="event-history__item-head">
                  <span className="event-history__type">{e.event_type}</span>
                  <span className="event-history__source">{e.source_type}</span>
                  <span className="event-history__time">
                    {formatTimestamp(e.received_at)}
                  </span>
                </div>
                <p className="event-history__id">
                  <code>{e.id}</code>
                </p>
                {payload === null ? (
                  <p className="event-history__no-payload">No payload.</p>
                ) : (
                  <details className="event-history__payload">
                    <summary>Payload</summary>
                    <pre>{payload}</pre>
                  </details>
                )}
              </li>
            );
          })}
        </ol>
      )}
    </section>
  );
}

/* ------------------------------------------------------------- *
 * Error                                                         *
 * ------------------------------------------------------------- */

function IncidentDetailError({
  error,
  incidentId,
}: {
  error: Error;
  incidentId: string;
}) {
  const isOps = error instanceof OpsApiError;
  const status = isOps ? error.status : undefined;
  const detail = isOps ? error.detail : undefined;
  const kind = isOps ? error.kind : 'unknown';

  if (status === 404) {
    return (
      <div className="incident-detail__not-found" role="alert">
        <h1>Incident not found</h1>
        <p>
          No incident with id <code>{incidentId}</code> exists in the
          Operations DB.
        </p>
        {detail && (
          <p className="incident-detail__not-found-detail">
            <code>{detail}</code>
          </p>
        )}
      </div>
    );
  }

  return (
    <div className="incident-queue__error" role="alert">
      <p className="incident-queue__error-headline">
        Could not load incident <code>{incidentId}</code> from the
        Operations API.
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

/* ------------------------------------------------------------- *
 * Local badge components                                        *
 * (kept inline to avoid extracting shared UI primitives in M4.5) *
 * ------------------------------------------------------------- */

function StatusBadge({ status }: { status: IncidentStatus }) {
  const className = `incident-queue__badge incident-queue__badge--status incident-queue__badge--status-${status.toLowerCase()}`;
  return <span className={className}>{status}</span>;
}

function SeverityBadge({ severity }: { severity: string }) {
  const tone = severity.toLowerCase();
  const className = `incident-queue__badge incident-queue__badge--severity incident-queue__badge--severity-${tone}`;
  return <span className={className}>{severity}</span>;
}
