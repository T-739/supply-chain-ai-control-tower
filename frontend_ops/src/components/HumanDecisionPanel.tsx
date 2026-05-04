'use client';

/**
 * HumanDecisionPanel — M4.7.
 *
 * First write surface in `frontend_ops/`. Sends one
 * `POST /ops/incidents/{id}/human-decision` per submit, attaching
 * `X-Demo-User-Email` (read at request time from `localStorage`,
 * not from React state — see `getCurrentDemoUserEmail()` and
 * `postHumanDecision`).
 *
 * Hard scope reminders:
 *   - This signs a human decision. It does NOT execute any action,
 *     record an observed outcome, change OracleTruth /
 *     GovernanceTruth, mutate audit rows, or run a recommendation.
 *   - Backend signing does not change incident status. M4.7 does
 *     not surface a status-transition control either.
 *   - The form has no "latest recommendation" context. The backend
 *     does not yet expose a recommendation read route; the panel
 *     states this honestly rather than inventing a context.
 */

import { useMemo, useState } from 'react';

import {
  DECISION_TYPES,
  DEFAULT_FORM_STATE,
  SELECTED_ACTION_TYPES,
  decisionRequiresRationale,
  validateForm,
  type HumanDecisionFormState,
} from '@/lib/humanDecision';
import { OpsApiError, postHumanDecision } from '@/lib/opsApi';
import type {
  HumanDecisionCreateResponse,
  HumanDecisionType,
  SelectedActionType,
} from '@/lib/opsSchemas';

type SubmitState =
  | { kind: 'idle' }
  | { kind: 'submitting' }
  | { kind: 'success'; result: HumanDecisionCreateResponse }
  | { kind: 'error'; error: OpsApiError | Error; clientMessage?: string };

export function HumanDecisionPanel({
  incidentId,
  onDecisionSigned,
}: {
  incidentId: string;
  /** Called after a successful POST so the parent can refetch. */
  onDecisionSigned?: () => void;
}) {
  const [form, setForm] = useState<HumanDecisionFormState>(DEFAULT_FORM_STATE);
  const [submit, setSubmit] = useState<SubmitState>({ kind: 'idle' });

  const rationaleRequired = decisionRequiresRationale(form.decisionType);
  const submitting = submit.kind === 'submitting';
  const lastErrorMessage = useMemo(() => describeError(submit), [submit]);

  function patch<K extends keyof HumanDecisionFormState>(
    key: K,
    value: HumanDecisionFormState[K],
  ) {
    setForm((prev) => ({ ...prev, [key]: value }));
    if (submit.kind === 'success' || submit.kind === 'error') {
      // Editing the form clears the previous result so the operator
      // does not think the next submit reuses the last response.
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
      const result = await postHumanDecision(incidentId, validation.payload);
      setSubmit({ kind: 'success', result });
      setForm(DEFAULT_FORM_STATE);
      if (onDecisionSigned) {
        onDecisionSigned();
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
      className="human-decision"
      aria-label="Sign human decision"
    >
      <header className="human-decision__header">
        <h2>Human decision</h2>
        <p className="human-decision__lede">
          Sign one decision against this incident. The Operations API
          appends one <code>human_decisions</code> row plus one
          <code> audit_logs</code> row, attributed to the demo user
          selected in the header. <strong>Signing does not execute any
          action</strong>, record an observed outcome, or change
          incident status.
        </p>
        <p className="human-decision__no-recommendation">
          Latest recommendation read route is not implemented yet; this
          decision is signed against the current incident context.
        </p>
      </header>

      <form className="human-decision__form" onSubmit={onSubmit} noValidate>
        <fieldset
          className="human-decision__field human-decision__field--decision"
          disabled={submitting}
        >
          <legend>Decision type</legend>
          <div className="human-decision__radios">
            {DECISION_TYPES.map((dt) => (
              <label className="human-decision__radio" key={dt}>
                <input
                  type="radio"
                  name="decisionType"
                  value={dt}
                  checked={form.decisionType === dt}
                  onChange={() =>
                    patch('decisionType', dt as HumanDecisionType)
                  }
                />
                <span>{dt}</span>
              </label>
            ))}
          </div>
        </fieldset>

        <label className="human-decision__field">
          <span>Selected action (optional)</span>
          <select
            value={form.selectedActionType}
            disabled={submitting}
            onChange={(e) =>
              patch(
                'selectedActionType',
                e.target.value as SelectedActionType | '',
              )
            }
          >
            <option value="">—</option>
            {SELECTED_ACTION_TYPES.map((a) => (
              <option key={a} value={a}>
                {a}
              </option>
            ))}
          </select>
        </label>

        <label className="human-decision__field">
          <span>
            Rationale{' '}
            {rationaleRequired ? (
              <em className="human-decision__required">
                (required for {form.decisionType})
              </em>
            ) : (
              <em className="human-decision__optional">(optional)</em>
            )}
          </span>
          <textarea
            value={form.rationale}
            disabled={submitting}
            onChange={(e) => patch('rationale', e.target.value)}
            rows={3}
            placeholder={
              rationaleRequired
                ? 'Explain why this decision was made.'
                : 'Optional context for the audit log.'
            }
          />
        </label>

        <div className="human-decision__actions">
          <button
            type="submit"
            className="human-decision__submit"
            disabled={submitting}
          >
            {submitting ? 'Signing…' : 'Sign decision'}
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

function SuccessNotice({ result }: { result: HumanDecisionCreateResponse }) {
  const hd = result.human_decision;
  return (
    <div className="human-decision__success" role="status">
      <p>
        Signed <strong>{hd.decision_type}</strong>
        {hd.selected_action_type ? ` · ${hd.selected_action_type}` : ''} as{' '}
        <code>{hd.user_id}</code> ({hd.role}).
      </p>
      <dl>
        <div>
          <dt>Decision id</dt>
          <dd>
            <code>{hd.id}</code>
          </dd>
        </div>
        <div>
          <dt>Audit row</dt>
          <dd>
            <code>{result.audit_log_id}</code>
          </dd>
        </div>
        <div>
          <dt>Signed at</dt>
          <dd>{hd.signed_at}</dd>
        </div>
      </dl>
      <p className="human-decision__success-hint">
        Audit timeline below has been refreshed.
      </p>
    </div>
  );
}

function ErrorNotice({ message }: { message: string }) {
  return (
    <p className="human-decision__error" role="alert">
      {message}
    </p>
  );
}

/**
 * Render a single human-readable error string from a `SubmitState`
 * in the `error` shape, branching on HTTP status when available.
 */
function describeError(submit: SubmitState): string | null {
  if (submit.kind !== 'error') return null;
  if (submit.clientMessage) return submit.clientMessage;
  const err = submit.error;
  if (!(err instanceof OpsApiError)) {
    return err.message || 'Unknown error signing decision.';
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
        case 409:
          return `Decision rejected by service rules (409): ${err.detail ?? 'see backend message above.'}`;
        case 422:
          return 'Request rejected by the API schema (422). The form sent an invalid value or extra field.';
        default:
          return err.detail ?? `Request failed with status ${err.status ?? 'unknown'}.`;
      }
    default:
      return 'Unknown error signing decision.';
  }
}
