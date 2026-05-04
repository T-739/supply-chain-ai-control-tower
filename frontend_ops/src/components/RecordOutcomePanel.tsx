'use client';

/**
 * RecordOutcomePanel — M5.7.3.
 *
 * Submits one `POST /ops/incidents/{id}/record-outcome` per
 * submit, attaching `X-Demo-User-Email` (read at request time
 * from `localStorage`, not from React state — see
 * `getCurrentDemoUserEmail()` and `recordOutcome`).
 *
 * Hard scope reminders:
 *   - This records observed outcome evidence. The backend writes
 *     one `observed_outcomes` row plus one `audit_logs` row
 *     (`event_name="outcome.observed.recorded"`). It does NOT
 *     execute any action (M5.4 owns that), does NOT close the
 *     incident (M5.6 / status-transition own that), does NOT
 *     mutate the referenced `action_attempts` row, and does NOT
 *     call any LLM provider.
 *   - `ObservedOutcome` is **operational evidence**, not
 *     `OracleTruth`. The backend never writes to `data/cases/`,
 *     `evaluation.py`, or `action_code_mapper.py` along this path
 *     (RFC §15.3 #3, `PRODUCTIZATION_BOUNDARY.md` §2.4).
 *   - v0.1 service-layer rule: **one outcome per action_attempt**.
 *     A second submit for the same `action_attempt_id` returns 409
 *     with `OUTCOME_ALREADY_RECORDED`.
 *   - The form does NOT auto-fill from
 *     `ActionExecutionPanel`'s `outcome_candidate_json`. That
 *     candidate is a preview, not a committed observation; the
 *     operator has to decide what was actually observed.
 */

import { useMemo, useState } from 'react';

import {
  DEFAULT_FORM_STATE,
  OUTCOME_OBSERVED_RECORDED_AUDIT_EVENT_NAME,
  SUGGESTED_OUTCOME_STATUS_VALUES,
  reasonCodeLabel,
  validateForm,
  type RecordOutcomeFormState,
} from '@/lib/recordOutcome';
import { OpsApiError, recordOutcome } from '@/lib/opsApi';
import type { RecordOutcomeResponse } from '@/lib/opsSchemas';

type SubmitState =
  | { kind: 'idle' }
  | { kind: 'submitting' }
  | { kind: 'success'; result: RecordOutcomeResponse }
  | { kind: 'error'; error: OpsApiError | Error; clientMessage?: string };

export function RecordOutcomePanel({
  incidentId,
  onOutcomeRecorded,
}: {
  incidentId: string;
  /** Called after a successful POST so the parent can refetch. */
  onOutcomeRecorded?: () => void;
}) {
  const [form, setForm] = useState<RecordOutcomeFormState>(
    DEFAULT_FORM_STATE,
  );
  const [submit, setSubmit] = useState<SubmitState>({ kind: 'idle' });

  const submitting = submit.kind === 'submitting';
  const lastErrorMessage = useMemo(() => describeError(submit), [submit]);

  function patch<K extends keyof RecordOutcomeFormState>(
    key: K,
    value: RecordOutcomeFormState[K],
  ) {
    setForm((prev) => ({ ...prev, [key]: value }));
    if (submit.kind === 'success' || submit.kind === 'error') {
      // Editing the form clears the previous result so the
      // operator does not think the next submit reuses the last
      // response.
      setSubmit({ kind: 'idle' });
    }
  }

  async function onSubmit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const validation = validateForm(form);
    if (!validation.ok) {
      setSubmit({
        kind: 'error',
        error: new Error(validation.message),
        clientMessage: validation.message,
      });
      return;
    }
    setSubmit({ kind: 'submitting' });
    try {
      const result = await recordOutcome(incidentId, validation.payload);
      setSubmit({ kind: 'success', result });
      setForm(DEFAULT_FORM_STATE);
      if (onOutcomeRecorded) {
        onOutcomeRecorded();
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
      className="record-outcome"
      aria-label="Record observed outcome"
    >
      <header className="record-outcome__header">
        <h2>Record observed outcome</h2>
        <p className="record-outcome__lede">
          Record what was actually observed after an action attempt.
          The Operations API appends one <code>observed_outcomes</code>{' '}
          row plus one <code>audit_logs</code> row attributed to the
          demo user.
        </p>
        <ul className="record-outcome__honesty">
          <li>
            <code>ObservedOutcome</code> is <strong>operational
            evidence</strong>, not <code>OracleTruth</code>. Recording
            does <strong>not</strong> write to <code>data/cases/</code>{' '}
            and does <strong>not</strong> modify{' '}
            <code>evaluation.py</code> or{' '}
            <code>action_code_mapper.py</code>.
          </li>
          <li>
            Recording does <strong>not</strong> close the incident.
            M5.6 / the <code>status-transition</code> route own the
            close path.
          </li>
          <li>v0.1 is rules-first. <strong>No live LLM call</strong> is made.</li>
          <li>
            v0.1 backend policy: <strong>one outcome per action
            attempt</strong>. A second submit with the same{' '}
            <code>action_attempt_id</code> returns{' '}
            <code>OUTCOME_ALREADY_RECORDED</code> (409).
          </li>
        </ul>
      </header>

      <form
        className="record-outcome__form"
        onSubmit={onSubmit}
        noValidate
      >
        <label className="record-outcome__field">
          <span>
            action_attempt_id{' '}
            <em className="record-outcome__required">(required)</em>
          </span>
          <input
            type="text"
            name="action_attempt_id"
            value={form.actionAttemptId}
            disabled={submitting}
            onChange={(e) => patch('actionAttemptId', e.target.value)}
            placeholder="act_…"
          />
        </label>

        <label className="record-outcome__field">
          <span>
            cost_actual{' '}
            <em className="record-outcome__required">(required, ≥ 0)</em>
          </span>
          <input
            type="number"
            name="cost_actual"
            min={0}
            step="any"
            value={form.costActual}
            disabled={submitting}
            onChange={(e) => patch('costActual', e.target.value)}
            placeholder="0"
          />
        </label>

        <label className="record-outcome__field">
          <span>
            sla_preserved{' '}
            <em className="record-outcome__required">(required)</em>
          </span>
          <select
            name="sla_preserved"
            value={form.slaPreserved}
            disabled={submitting}
            onChange={(e) =>
              patch(
                'slaPreserved',
                e.target.value as RecordOutcomeFormState['slaPreserved'],
              )
            }
          >
            <option value="true">true</option>
            <option value="false">false</option>
          </select>
        </label>

        <label className="record-outcome__field">
          <span>
            delay_hours{' '}
            <em className="record-outcome__required">(required, ≥ 0)</em>
          </span>
          <input
            type="number"
            name="delay_hours"
            min={0}
            step="any"
            value={form.delayHours}
            disabled={submitting}
            onChange={(e) => patch('delayHours', e.target.value)}
            placeholder="0"
          />
        </label>

        <label className="record-outcome__field">
          <span>
            outcome_status{' '}
            <em className="record-outcome__required">(required)</em>
          </span>
          <input
            type="text"
            name="outcome_status"
            list="record-outcome__status-suggestions"
            value={form.outcomeStatus}
            disabled={submitting}
            onChange={(e) => patch('outcomeStatus', e.target.value)}
            placeholder="RESOLVED"
          />
          <datalist id="record-outcome__status-suggestions">
            {SUGGESTED_OUTCOME_STATUS_VALUES.map((s) => (
              <option key={s} value={s} />
            ))}
          </datalist>
        </label>

        <label className="record-outcome__field">
          <span>
            customer_impact{' '}
            <em className="record-outcome__optional">(optional)</em>
          </span>
          <input
            type="text"
            name="customer_impact"
            value={form.customerImpact}
            disabled={submitting}
            onChange={(e) => patch('customerImpact', e.target.value)}
            placeholder="transferred_fulfilment"
          />
        </label>

        <div className="record-outcome__actions">
          <button
            type="submit"
            className="record-outcome__submit"
            disabled={submitting}
          >
            {submitting ? 'Recording outcome…' : 'Record outcome'}
          </button>
        </div>

        {submit.kind === 'success' && (
          <SuccessNotice result={submit.result} />
        )}
        {submit.kind === 'error' && lastErrorMessage && (
          <ErrorNotice message={lastErrorMessage} />
        )}
      </form>
    </section>
  );
}

/* ------------------------------------------------------------- *
 * Success / error sub-views                                     *
 * ------------------------------------------------------------- */

function SuccessNotice({ result }: { result: RecordOutcomeResponse }) {
  const oo = result.observed_outcome;
  return (
    <div className="record-outcome__success" role="status">
      <h3>Observed outcome recorded</h3>
      <dl>
        <div>
          <dt>Observed outcome id</dt>
          <dd>
            <code>{oo.id}</code>
          </dd>
        </div>
        <div>
          <dt>Action attempt id</dt>
          <dd>
            <code>{oo.action_attempt_id}</code>
          </dd>
        </div>
        <div>
          <dt>cost_actual</dt>
          <dd>{oo.cost_actual}</dd>
        </div>
        <div>
          <dt>sla_preserved</dt>
          <dd>{oo.sla_preserved ? 'true' : 'false'}</dd>
        </div>
        <div>
          <dt>delay_hours</dt>
          <dd>{oo.delay_hours}</dd>
        </div>
        <div>
          <dt>customer_impact</dt>
          <dd>
            {oo.customer_impact ? (
              oo.customer_impact
            ) : (
              <span className="record-outcome__none">—</span>
            )}
          </dd>
        </div>
        <div>
          <dt>outcome_status</dt>
          <dd>
            <code>{oo.outcome_status}</code>
          </dd>
        </div>
        <div>
          <dt>recorded_at</dt>
          <dd>{oo.recorded_at}</dd>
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
            {result.audit_event_name !==
              OUTCOME_OBSERVED_RECORDED_AUDIT_EVENT_NAME && (
              <span className="record-outcome__drift" role="alert">
                {' '}— unexpected audit event name
              </span>
            )}
          </dd>
        </div>
      </dl>
      <p className="record-outcome__success-hint">
        Audit timeline below has been refreshed. This row is
        operational evidence; the incident remains in its current
        status until an operator transitions it via the existing
        status-transition path.
      </p>
    </div>
  );
}

function ErrorNotice({ message }: { message: string }) {
  return (
    <p className="record-outcome__error" role="alert">
      {message}
    </p>
  );
}

/**
 * Render a single human-readable error string from a `SubmitState`
 * in the `error` shape, branching on HTTP status when available.
 * Closed M5.5.1 / M5.5.2 reason codes are mapped through
 * `reasonCodeLabel`.
 */
function describeError(submit: SubmitState): string | null {
  if (submit.kind !== 'error') return null;
  if (submit.clientMessage) return submit.clientMessage;
  const err = submit.error;
  if (!(err instanceof OpsApiError)) {
    return err.message || 'Unknown error recording outcome.';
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
          return `Incident or action attempt not found (404): ${err.detail ?? 'see backend message above.'}`;
        case 409: {
          const code = err.detail ?? '';
          const label = code ? reasonCodeLabel(code) : '';
          return `Outcome rejected (409): ${code || 'see backend message above.'}${label && label !== code ? ` — ${label}` : ''}`;
        }
        case 422:
          return 'Request rejected by the API schema (422). The form sent an invalid value or extra field.';
        default:
          return err.detail ?? `Request failed with status ${err.status ?? 'unknown'}.`;
      }
    default:
      return 'Unknown error recording outcome.';
  }
}
