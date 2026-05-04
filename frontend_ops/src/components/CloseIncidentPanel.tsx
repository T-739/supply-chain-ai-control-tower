'use client';

/**
 * CloseIncidentPanel — M5.7.4.
 *
 * Operator-triggered terminal close. Wraps the existing
 * `POST /ops/incidents/{id}/status-transition` route with the
 * M5.6 lifecycle guard's reason codes surfaced in the error UI.
 *
 * Hard scope reminders:
 *   - Only `RESOLVED` is reachable from this panel. The arbitrary
 *     status picker stays unimplemented; `RESOLVED → CLOSED` is
 *     archival and not exposed in v0.1.
 *   - The backend writes one in-place mutation of
 *     `incidents.status` + `updated_at` plus one `audit_logs` row
 *     (`event_name="incident.status.transitioned"`). It does NOT
 *     execute an action, record an observed outcome, call an LLM,
 *     or write to `data/cases/`, `evaluation.py`, or
 *     `action_code_mapper.py`. `ObservedOutcome` is **never**
 *     `OracleTruth`.
 *   - The M5.6 lifecycle guard returns 409 with
 *     `CLOSE_INCIDENT_REQUIRES_ACTION_ATTEMPT` /
 *     `CLOSE_INCIDENT_REQUIRES_OBSERVED_OUTCOME` if the supervised
 *     evidence is missing. The panel surfaces those codes
 *     verbatim plus a short label.
 *   - This component does NOT mutate the parent incident state
 *     optimistically. `IncidentDetail` does not refetch the
 *     incident header after a status transition (only the audit
 *     timeline is refreshed); the success notice surfaces the
 *     post-transition status from the response and tells the
 *     operator to reload for the header to update.
 */

import { useMemo, useState } from 'react';

import {
  CLOSE_TARGET_STATUS,
  STATUS_TRANSITIONED_AUDIT_EVENT_NAME,
  isAlreadyTerminal,
  reasonCodeLabel,
} from '@/lib/closeIncident';
import { OpsApiError, transitionIncidentStatus } from '@/lib/opsApi';
import type {
  IncidentStatus,
  IncidentStatusTransitionRequest,
  IncidentStatusTransitionResponse,
} from '@/lib/opsSchemas';

type SubmitState =
  | { kind: 'idle' }
  | { kind: 'submitting' }
  | { kind: 'success'; result: IncidentStatusTransitionResponse }
  | { kind: 'error'; error: OpsApiError | Error; clientMessage?: string };

export function CloseIncidentPanel({
  incidentId,
  currentStatus,
  onIncidentResolved,
}: {
  incidentId: string;
  /** Current incident status (from `IncidentDetail`'s loaded data). */
  currentStatus: IncidentStatus;
  /** Called after a successful POST so the parent can refetch audit. */
  onIncidentResolved?: () => void;
}) {
  const [reason, setReason] = useState('');
  const [submit, setSubmit] = useState<SubmitState>({ kind: 'idle' });

  const submitting = submit.kind === 'submitting';
  const alreadyTerminal = isAlreadyTerminal(currentStatus);
  const lastErrorMessage = useMemo(() => describeError(submit), [submit]);

  function patchReason(value: string) {
    setReason(value);
    if (submit.kind === 'success' || submit.kind === 'error') {
      // Editing the form clears the previous result so the
      // operator does not think the next submit reuses the last
      // response.
      setSubmit({ kind: 'idle' });
    }
  }

  async function onSubmit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (alreadyTerminal) {
      // Defensive: the submit button is also disabled in this
      // state; this guard handles a manual form submission.
      return;
    }
    const trimmedReason = reason.trim();
    const payload: IncidentStatusTransitionRequest = {
      target_status: CLOSE_TARGET_STATUS,
    };
    // Empty reason is OMITTED from the request body. The backend
    // declares `reason: str | None = None` and the audit row's
    // `after_json.reason` records `null` when absent — which
    // matches the existing `human-decision` "drop empty optional"
    // pattern. Sending an explicit empty string would land as a
    // literal "" in the audit row, which is misleading.
    if (trimmedReason.length > 0) {
      payload.reason = trimmedReason;
    }
    setSubmit({ kind: 'submitting' });
    try {
      const result = await transitionIncidentStatus(incidentId, payload);
      setSubmit({ kind: 'success', result });
      setReason('');
      if (onIncidentResolved) {
        onIncidentResolved();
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
      className="close-incident"
      aria-label="Close incident"
    >
      <header className="close-incident__header">
        <h2>Resolve incident</h2>
        <p className="close-incident__lede">
          Transition this incident to <code>{CLOSE_TARGET_STATUS}</code>{' '}
          via the existing{' '}
          <code>/ops/incidents/{'{id}'}/status-transition</code> route.
          The Operations API enforces the M5.6 lifecycle guard:{' '}
          <strong>action attempt + observed outcome must already
          exist</strong> for this incident before the transition is
          allowed.
        </p>
        <ul className="close-incident__honesty">
          <li>
            Backend writes one in-place status mutation plus one{' '}
            <code>audit_logs</code> row{' '}
            (<code>{STATUS_TRANSITIONED_AUDIT_EVENT_NAME}</code>).
          </li>
          <li>
            Resolving does <strong>not</strong> execute an action and
            does <strong>not</strong> record an observed outcome —
            those are separate panels above.
          </li>
          <li>v0.1 is rules-first. <strong>No live LLM call</strong> is made.</li>
          <li>
            The backend never writes to <code>data/cases/</code>,{' '}
            <code>evaluation.py</code>, or{' '}
            <code>action_code_mapper.py</code>.{' '}
            <code>ObservedOutcome</code> is operational evidence —
            <strong> not OracleTruth</strong>.
          </li>
        </ul>
      </header>

      <p className="close-incident__current-status">
        Current status:{' '}
        <span
          className={`close-incident__status close-incident__status--${currentStatus.toLowerCase()}`}
        >
          {currentStatus}
        </span>
      </p>

      {alreadyTerminal ? (
        <AlreadyTerminalNotice currentStatus={currentStatus} />
      ) : (
        <form className="close-incident__form" onSubmit={onSubmit} noValidate>
          <label className="close-incident__field">
            <span>
              Reason{' '}
              <em className="close-incident__optional">(optional)</em>
            </span>
            <textarea
              value={reason}
              disabled={submitting}
              onChange={(e) => patchReason(e.target.value)}
              rows={3}
              placeholder="Optional context for the audit log."
            />
          </label>

          <div className="close-incident__actions">
            <button
              type="submit"
              className="close-incident__submit"
              disabled={submitting}
            >
              {submitting ? 'Resolving incident…' : 'Resolve incident'}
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
 * Already-terminal notice                                       *
 * ------------------------------------------------------------- */

function AlreadyTerminalNotice({
  currentStatus,
}: {
  currentStatus: IncidentStatus;
}) {
  const text =
    currentStatus === 'RESOLVED'
      ? 'This incident is already RESOLVED. Resolving again is a same-status no-op (backend would return 409).'
      : 'This incident is already CLOSED. Closed is terminal in v0.1; no further status transition is exposed by this panel.';
  return (
    <p className="close-incident__terminal-note" role="status">
      {text}
    </p>
  );
}

/* ------------------------------------------------------------- *
 * Success / error sub-views                                     *
 * ------------------------------------------------------------- */

function SuccessNotice({
  result,
}: {
  result: IncidentStatusTransitionResponse;
}) {
  const inc = result.incident;
  return (
    <div className="close-incident__success" role="status">
      <h3>Incident transitioned</h3>
      <dl>
        <div>
          <dt>Incident id</dt>
          <dd>
            <code>{inc.id}</code>
          </dd>
        </div>
        <div>
          <dt>Status (post-transition)</dt>
          <dd>
            <code>{inc.status}</code>
          </dd>
        </div>
        <div>
          <dt>Updated at</dt>
          <dd>{inc.updated_at}</dd>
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
            <code>{STATUS_TRANSITIONED_AUDIT_EVENT_NAME}</code>
          </dd>
        </div>
      </dl>
      <p className="close-incident__success-hint">
        Audit timeline below has been refreshed. The incident header
        above is rendered from the initial detail fetch and is not
        re-fetched after a status transition; reload the page to see
        the new status in the header.
      </p>
    </div>
  );
}

function ErrorNotice({ message }: { message: string }) {
  return (
    <p className="close-incident__error" role="alert">
      {message}
    </p>
  );
}

/**
 * Render a single human-readable error string from a `SubmitState`
 * in the `error` shape, branching on HTTP status when available.
 * Closed M5.6 lifecycle guard reason codes are mapped through
 * `reasonCodeLabel`. Other 409 codes (e.g. the M2.6 graph
 * "transition X -> Y is not allowed" message) fall through to the
 * raw backend detail.
 */
function describeError(submit: SubmitState): string | null {
  if (submit.kind !== 'error') return null;
  if (submit.clientMessage) return submit.clientMessage;
  const err = submit.error;
  if (!(err instanceof OpsApiError)) {
    return err.message || 'Unknown error resolving incident.';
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
          const label = code ? reasonCodeLabel(code) : '';
          return `Resolve rejected (409): ${code || 'see backend message above.'}${label && label !== code ? ` — ${label}` : ''}`;
        }
        case 422:
          return 'Request rejected by the API schema (422). The form sent an invalid value or extra field.';
        default:
          return err.detail ?? `Request failed with status ${err.status ?? 'unknown'}.`;
      }
    default:
      return 'Unknown error resolving incident.';
  }
}
