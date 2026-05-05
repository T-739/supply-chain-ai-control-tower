'use client';

/**
 * ExportBundlePanel — M7.7a.
 *
 * Operator-triggered evidence export. Wraps the existing
 * M7.3b backend route
 * `POST /ops/incidents/{id}/export-bundle` via the typed
 * `exportEvidenceBundle` client helper, surfaces the
 * persisted `evidence_exports` row + the
 * `evidence.exported` audit row to the operator, and shows a
 * read-only callout linking to the B5 Evidence Console.
 *
 * Hard scope reminders (mirrors `PRODUCTIZATION_BOUNDARY.md`
 * §2.5 / §2.6 and the M7.5 compatibility decision):
 *   - The backend writes one new `evidence_exports` row + one
 *     `audit_logs` row (`event_name="evidence.exported"`) and
 *     materialises the bundle directory under the configured
 *     export root. It does NOT mutate `incidents.status`,
 *     does NOT execute an action, does NOT record an outcome,
 *     does NOT call an LLM, and never writes to
 *     `data/cases/`, `evaluation.py`, or
 *     `action_code_mapper.py`. `ObservedOutcome` is operational
 *     evidence — never `OracleTruth`.
 *   - The M7.2a collector accepts only `RESOLVED` / `CLOSED`
 *     incidents; UI disables the submit for non-exportable
 *     statuses but the backend remains authoritative (409 with
 *     `INCIDENT_STATUS_NOT_EXPORTABLE` if a UI guard is
 *     bypassed).
 *   - This panel never opens or renders bundle file contents,
 *     never calls B5 endpoints, and never auto-opens B5. The
 *     operator clicks the link explicitly.
 */

import { useMemo, useState } from 'react';

import {
  EXPORTABLE_INCIDENT_STATUSES,
  EXPORT_BUNDLE_AUDIT_EVENT_NAME,
  NON_EXPORTABLE_REASON,
  getB5ConsoleBaseUrl,
  isExportableStatus,
} from '@/lib/exportBundle';
import { OpsApiError, exportEvidenceBundle } from '@/lib/opsApi';
import type {
  ExportBundleResponse,
  IncidentStatus,
} from '@/lib/opsSchemas';

type SubmitState =
  | { kind: 'idle' }
  | { kind: 'submitting' }
  | { kind: 'success'; result: ExportBundleResponse }
  | { kind: 'error'; error: OpsApiError | Error };

export function ExportBundlePanel({
  incidentId,
  currentStatus,
  onBundleExported,
}: {
  incidentId: string;
  currentStatus: IncidentStatus;
  /** Called after a successful export so the parent can refetch audit. */
  onBundleExported?: () => void;
}) {
  const [submit, setSubmit] = useState<SubmitState>({ kind: 'idle' });

  const submitting = submit.kind === 'submitting';
  const exportable = isExportableStatus(currentStatus);
  const lastErrorMessage = useMemo(() => describeError(submit), [submit]);

  async function onSubmit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (!exportable || submitting) {
      // Defensive: the submit button is also disabled in these
      // states; this guard handles a manual form submission.
      return;
    }
    setSubmit({ kind: 'submitting' });
    try {
      const result = await exportEvidenceBundle(incidentId);
      setSubmit({ kind: 'success', result });
      if (onBundleExported) {
        onBundleExported();
      }
    } catch (err) {
      setSubmit({
        kind: 'error',
        error: err instanceof Error ? err : new Error(String(err)),
      });
    }
  }

  return (
    <section
      className="export-bundle"
      aria-label="Evidence export"
    >
      <header className="export-bundle__header">
        <h2>Evidence export</h2>
        <p className="export-bundle__lede">
          Export this incident's evidence bundle via the existing{' '}
          <code>/ops/incidents/{'{id}'}/export-bundle</code> route.
          The Operations API writes one <code>evidence_exports</code>{' '}
          row + one <code>audit_logs</code> row{' '}
          (<code>{EXPORT_BUNDLE_AUDIT_EVENT_NAME}</code>) inside a
          single transaction and materialises the deterministic
          product bundle directory on disk.
        </p>
        <ul className="export-bundle__honesty">
          <li>
            Available only for{' '}
            <code>{Array.from(EXPORTABLE_INCIDENT_STATUSES).join(' / ')}</code>{' '}
            incidents — the M7.2a collector rejects others with{' '}
            <code>INCIDENT_STATUS_NOT_EXPORTABLE</code>.
          </li>
          <li>
            Exporting does <strong>not</strong> change incident
            status and does <strong>not</strong> alter any earlier
            recommendation, decision, action, or outcome.
          </li>
          <li>v0.1 is rules-first. <strong>No live LLM call</strong> is made.</li>
          <li>
            The backend never writes to <code>data/cases/</code>,{' '}
            <code>evaluation.py</code>, or{' '}
            <code>action_code_mapper.py</code>. The export
            response schema is <code>extra="forbid"</code>, so
            any L1 / OracleTruth / LLM / secret field would be
            rejected at the API boundary instead of passed
            through to the operator.{' '}
            <code>ObservedOutcome</code> is operational evidence —{' '}
            <strong>not OracleTruth</strong>.
          </li>
        </ul>
      </header>

      <p className="export-bundle__current-status">
        Current status:{' '}
        <span
          className={`export-bundle__status export-bundle__status--${currentStatus.toLowerCase()}`}
        >
          {currentStatus}
        </span>
      </p>

      {!exportable ? (
        <NotExportableNotice currentStatus={currentStatus} />
      ) : (
        <form className="export-bundle__form" onSubmit={onSubmit} noValidate>
          <div className="export-bundle__actions">
            <button
              type="submit"
              className="export-bundle__submit"
              disabled={submitting}
            >
              {submitting ? 'Exporting evidence…' : 'Export evidence bundle'}
            </button>
          </div>

          {submit.kind === 'success' && (
            <SuccessNotice result={submit.result} />
          )}
          {submit.kind === 'error' && lastErrorMessage && (
            <ErrorNotice message={lastErrorMessage} />
          )}
        </form>
      )}
    </section>
  );
}

/* ------------------------------------------------------------- *
 * Not-exportable notice                                         *
 * ------------------------------------------------------------- */

function NotExportableNotice({
  currentStatus,
}: {
  currentStatus: IncidentStatus;
}) {
  const text =
    NON_EXPORTABLE_REASON[currentStatus] ||
    'Evidence export is available after the incident is RESOLVED or CLOSED.';
  return (
    <p className="export-bundle__not-exportable" role="status">
      {text}
    </p>
  );
}

/* ------------------------------------------------------------- *
 * Success / error sub-views                                     *
 * ------------------------------------------------------------- */

function SuccessNotice({ result }: { result: ExportBundleResponse }) {
  const ee = result.evidence_export;
  const b5BaseUrl = getB5ConsoleBaseUrl();
  return (
    <div className="export-bundle__success" role="status">
      <h3>Evidence bundle exported</h3>
      <dl>
        <div>
          <dt>Export status</dt>
          <dd>
            <code>{ee.export_status}</code>
          </dd>
        </div>
        <div>
          <dt>Evidence export id</dt>
          <dd>
            <code>{ee.id}</code>
          </dd>
        </div>
        <div>
          <dt>Bundle id</dt>
          <dd>
            <code className="export-bundle__bundle-id">{ee.bundle_id}</code>
          </dd>
        </div>
        <div>
          <dt>Created at</dt>
          <dd>{ee.created_at}</dd>
        </div>
        <div>
          <dt>Audit row</dt>
          <dd>
            <code>{result.audit_log_id}</code>
          </dd>
        </div>
        <div>
          <dt>Audit event</dt>
          <dd>
            <code>{result.audit_event_name}</code>
          </dd>
        </div>
      </dl>
      <p className="export-bundle__b5-callout">
        The exported bundle is available read-only via the{' '}
        <a
          className="export-bundle__b5-link"
          href={b5BaseUrl}
          target="_blank"
          rel="noreferrer noopener"
        >
          B5 Evidence Console
        </a>
        . Pick the bundle whose id matches{' '}
        <code className="export-bundle__bundle-id">{ee.bundle_id}</code>{' '}
        in the catalog. (B5 does not yet expose a deterministic
        deep-link route for product bundles.)
      </p>
    </div>
  );
}

function ErrorNotice({ message }: { message: string }) {
  return (
    <p className="export-bundle__error" role="alert">
      {message}
    </p>
  );
}

/**
 * Render a single human-readable error string from a
 * `SubmitState` in the `error` shape, branching on HTTP status
 * when available.
 */
function describeError(submit: SubmitState): string | null {
  if (submit.kind !== 'error') return null;
  const err = submit.error;
  if (!(err instanceof OpsApiError)) {
    return err.message || 'Unknown error exporting evidence bundle.';
  }
  switch (err.kind) {
    case 'network':
      return 'Network failure while contacting the Operations API. Check that backend_ops is reachable.';
    case 'decode':
      return 'Operations API returned a non-JSON response.';
    case 'parse':
      return 'Operations API returned an unexpected response shape — frontend / backend schemas may be out of sync.';
    case 'http':
      switch (err.status) {
        case 401:
          return `Demo identity rejected (401): ${err.detail ?? 'pick a different demo user from the header.'}`;
        case 404:
          return `Incident not found (404): ${err.detail ?? 'this incident no longer exists.'}`;
        case 409: {
          const code = err.detail ?? '';
          if (code === 'INCIDENT_STATUS_NOT_EXPORTABLE') {
            return `Export rejected (409): INCIDENT_STATUS_NOT_EXPORTABLE — resolve or close the incident first.`;
          }
          return `Export rejected (409): ${code || 'see backend message above.'}`;
        }
        case 422:
          return 'Request rejected by the API schema (422). The frontend / backend response shape may be out of sync.';
        default:
          return err.detail ?? `Request failed with status ${err.status ?? 'unknown'}.`;
      }
    default:
      return 'Unknown error exporting evidence bundle.';
  }
}
