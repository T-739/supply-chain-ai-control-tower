'use client';

/**
 * RunRecommendationPanel — M4.8.
 *
 * Triggers `POST /ops/incidents/{id}/run-recommendation` and shows
 * the returned `(recommendation, policy_decision, audit_event_name)`
 * triple. No request body; demo identity is attached to the header
 * by `postRunRecommendation`.
 *
 * Hard scope reminders:
 *   - This is the rules-first kernel run. v0.1 does NOT call any
 *     LLM provider. The response carries no `llm_call_log_id`.
 *   - Running does NOT execute any action, record an observed
 *     outcome, mutate OracleTruth or prior GovernanceTruth, or
 *     change incident status. It only appends one
 *     `recommendations` row, one `policy_decisions` row, and one
 *     `audit_logs` row (`event_name="recommendation.run"`).
 *   - There is no backend "latest recommendation" read route; this
 *     panel only displays the most recent run made within the
 *     current page session. Refreshing the page clears the panel
 *     state — the audit timeline below remains the persistent
 *     record.
 */

import { useMemo, useState } from 'react';

import { policyRouteDescription } from '@/lib/recommendationRun';
import { OpsApiError, postRunRecommendation } from '@/lib/opsApi';
import type { RunRecommendationResponse } from '@/lib/opsSchemas';

type RunState =
  | { kind: 'idle' }
  | { kind: 'submitting' }
  | { kind: 'success'; result: RunRecommendationResponse }
  | { kind: 'error'; error: OpsApiError | Error };

export function RunRecommendationPanel({
  incidentId,
  onRecommendationRun,
}: {
  incidentId: string;
  /** Called after a successful POST so the parent can refetch. */
  onRecommendationRun?: () => void;
}) {
  const [state, setState] = useState<RunState>({ kind: 'idle' });
  const submitting = state.kind === 'submitting';
  const lastErrorMessage = useMemo(() => describeError(state), [state]);

  async function onClick() {
    setState({ kind: 'submitting' });
    try {
      const result = await postRunRecommendation(incidentId);
      setState({ kind: 'success', result });
      if (onRecommendationRun) {
        onRecommendationRun();
      }
    } catch (err) {
      setState({
        kind: 'error',
        error: err instanceof Error ? err : new Error(String(err)),
      });
    }
  }

  return (
    <section className="run-recommendation" aria-label="Run recommendation">
      <header className="run-recommendation__header">
        <h2>Run recommendation</h2>
        <p className="run-recommendation__lede">
          Run the rules-first governed recommendation kernel for this
          incident. The Operations API appends one
          <code> recommendations</code> row, one
          <code> policy_decisions</code> row, and one
          <code> audit_logs </code>row attributed to the demo user.
        </p>
        <ul className="run-recommendation__honesty">
          <li>v0.1 is rules-first. <strong>No live LLM call</strong> is made.</li>
          <li>Running does <strong>not</strong> execute any action.</li>
          <li>Running does <strong>not</strong> record an observed outcome.</li>
          <li>
            Running does <strong>not</strong> mutate OracleTruth or any prior{' '}
            <code>GovernanceTruth</code> — each run creates a new
            recommendation row.
          </li>
        </ul>
      </header>

      <div className="run-recommendation__actions">
        <button
          type="button"
          className="run-recommendation__submit"
          disabled={submitting}
          onClick={onClick}
        >
          {submitting ? 'Running…' : 'Run recommendation'}
        </button>
        {state.kind === 'success' && (
          <span className="run-recommendation__hint">
            Audit timeline below has been refreshed.
          </span>
        )}
      </div>

      {state.kind === 'success' && (
        <RunResult result={state.result} />
      )}
      {state.kind === 'error' && lastErrorMessage && (
        <p className="run-recommendation__error" role="alert">
          {lastErrorMessage}
        </p>
      )}

      {state.kind === 'idle' && (
        <p className="run-recommendation__idle-hint">
          No run has been triggered yet during this page session. Backend
          does not expose a "latest recommendation" read route in v0.1, so
          this panel does not auto-load prior runs — see the audit
          timeline below for the persistent record.
        </p>
      )}
    </section>
  );
}

/* ------------------------------------------------------------- *
 * Result view                                                   *
 * ------------------------------------------------------------- */

function RunResult({ result }: { result: RunRecommendationResponse }) {
  const { recommendation, policy_decision: policy } = result;
  const gt = recommendation.governance_truth;
  return (
    <div className="run-recommendation__result" role="status">
      <h3>Latest run (this session)</h3>

      <section className="run-recommendation__subsection">
        <h4>Recommendation</h4>
        <dl>
          <div>
            <dt>Recommendation id</dt>
            <dd>
              <code>{recommendation.id}</code>
            </dd>
          </div>
          <div>
            <dt>Risk level (governance)</dt>
            <dd>
              <span
                className={`run-recommendation__risk run-recommendation__risk--${gt.risk_level.toLowerCase()}`}
              >
                {gt.risk_level}
              </span>
            </dd>
          </div>
          <div>
            <dt>Recommended action</dt>
            <dd>{gt.recommended_action}</dd>
          </div>
          <div>
            <dt>Candidate type</dt>
            <dd>{gt.recommended_candidate_type}</dd>
          </div>
          <div>
            <dt>Governance version</dt>
            <dd>{gt.governance_version}</dd>
          </div>
          <div>
            <dt>Model version</dt>
            <dd>{recommendation.model_version}</dd>
          </div>
          <div>
            <dt>Policy version</dt>
            <dd>{recommendation.policy_version}</dd>
          </div>
          <div>
            <dt>Prompt version id</dt>
            <dd>
              {recommendation.prompt_version_id ? (
                <code>{recommendation.prompt_version_id}</code>
              ) : (
                <span className="run-recommendation__none">
                  None / rules-first no LLM call
                </span>
              )}
            </dd>
          </div>
          <div>
            <dt>Created at</dt>
            <dd>{recommendation.created_at}</dd>
          </div>
        </dl>
        {gt.evidence_refs.length > 0 && (
          <div className="run-recommendation__evidence">
            <h5>Evidence refs</h5>
            <ul>
              {gt.evidence_refs.map((ref) => (
                <li key={ref}>
                  <code>{ref}</code>
                </li>
              ))}
            </ul>
          </div>
        )}
      </section>

      <section className="run-recommendation__subsection">
        <h4>Policy decision</h4>
        <dl>
          <div>
            <dt>Policy decision id</dt>
            <dd>
              <code>{policy.id}</code>
            </dd>
          </div>
          <div>
            <dt>Route</dt>
            <dd>
              <span
                className={`run-recommendation__route run-recommendation__route--${policy.route.toLowerCase()}`}
              >
                {policy.route}
              </span>
            </dd>
          </div>
          <div>
            <dt>Effective risk</dt>
            <dd>
              <span
                className={`run-recommendation__risk run-recommendation__risk--${policy.risk_level.toLowerCase()}`}
              >
                {policy.risk_level}
              </span>
            </dd>
          </div>
          <div>
            <dt>Reason code</dt>
            <dd>
              <code>{policy.reason_code}</code>
            </dd>
          </div>
          <div>
            <dt>Policy version</dt>
            <dd>{policy.policy_version}</dd>
          </div>
          <div>
            <dt>Linked recommendation</dt>
            <dd>
              <code>{policy.recommendation_id}</code>
            </dd>
          </div>
          <div>
            <dt>Created at</dt>
            <dd>{policy.created_at}</dd>
          </div>
        </dl>
        <p className="run-recommendation__route-desc">
          {policyRouteDescription(policy.route)}
        </p>
      </section>

      <p className="run-recommendation__audit-note">
        Audit event: <code>{result.audit_event_name}</code>
      </p>
    </div>
  );
}

/* ------------------------------------------------------------- *
 * Error                                                         *
 * ------------------------------------------------------------- */

function describeError(state: RunState): string | null {
  if (state.kind !== 'error') return null;
  const err = state.error;
  if (!(err instanceof OpsApiError)) {
    return err.message || 'Unknown error running recommendation.';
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
          return `Recommendation rejected by service rules (409): ${err.detail ?? 'see backend message above.'}`;
        case 422:
          return 'Request rejected by the API schema (422).';
        default:
          return err.detail ?? `Request failed with status ${err.status ?? 'unknown'}.`;
      }
    default:
      return 'Unknown error running recommendation.';
  }
}
