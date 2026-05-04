'use client';

/**
 * ActionExecutionPanel — M5.7.2.
 *
 * Triggers `POST /ops/incidents/{id}/execute-action` and shows
 * the returned `(action_attempt, precondition, simulation,
 * audit_event_name, audit_log_id)` shape. No request body; demo
 * identity is attached to the header by `executeAction`.
 *
 * Hard scope reminders:
 *   - This is the M5.4.2 supervised execute-action route. v0.1 is
 *     rules-first; the response carries no `llm_call_log_id` and
 *     the simulator runs deterministically. The panel makes that
 *     explicit instead of pretending an LLM ran.
 *   - The route writes one `action_attempts` row plus one
 *     `audit_logs` row (`event_name="action.execution.attempted"`).
 *     It does NOT record an observed outcome (M5.5 owns that), it
 *     does NOT mutate the incident's status (M5.6 owns the close
 *     path), and it does NOT promote any candidate to OracleTruth.
 *   - A simulator-side FAILED is operational evidence, not a
 *     network error: the panel renders the FAILED attempt so the
 *     operator + audit reviewer see "we tried action X, it
 *     failed because Y".
 *   - The simulator's `outcome_candidate_json` is a *preview*. It
 *     is NOT persisted to `observed_outcomes` by this panel; M5.5
 *     record-outcome owns that write and is intentionally not
 *     wired here.
 */

import { useMemo, useState } from 'react';

import {
  ACTION_EXECUTION_ATTEMPTED_AUDIT_EVENT_NAME,
  formatPayloadJson,
  reasonCodeLabel,
} from '@/lib/actionExecution';
import { OpsApiError, executeAction } from '@/lib/opsApi';
import type {
  ActionAttemptRead,
  ExecuteActionResponse,
  PreconditionRead,
  SimulationRead,
} from '@/lib/opsSchemas';

type ExecuteState =
  | { kind: 'idle' }
  | { kind: 'submitting' }
  | { kind: 'success'; result: ExecuteActionResponse }
  | { kind: 'error'; error: OpsApiError | Error };

export function ActionExecutionPanel({
  incidentId,
  onActionExecuted,
}: {
  incidentId: string;
  /** Called after a successful POST so the parent can refetch. */
  onActionExecuted?: () => void;
}) {
  const [state, setState] = useState<ExecuteState>({ kind: 'idle' });
  const submitting = state.kind === 'submitting';
  const lastErrorMessage = useMemo(() => describeError(state), [state]);

  async function onClick() {
    setState({ kind: 'submitting' });
    try {
      const result = await executeAction(incidentId);
      setState({ kind: 'success', result });
      if (onActionExecuted) {
        onActionExecuted();
      }
    } catch (err) {
      setState({
        kind: 'error',
        error: err instanceof Error ? err : new Error(String(err)),
      });
    }
  }

  return (
    <section className="action-execution" aria-label="Action execution">
      <header className="action-execution__header">
        <h2>Execute approved action</h2>
        <p className="action-execution__lede">
          Run the supervised execute-action backend path. The Operations
          API appends one <code>action_attempts</code> row and one{' '}
          <code>audit_logs</code> row attributed to the demo user.
        </p>
        <ul className="action-execution__honesty">
          <li>v0.1 is rules-first. <strong>No live LLM call</strong> is made.</li>
          <li>
            Records an action <strong>attempt</strong>, not an observed
            outcome. M5.5 owns observed-outcome recording.
          </li>
          <li>
            Does <strong>not</strong> close the incident. M5.6 / the
            status-transition route own the close path.
          </li>
          <li>
            A FAILED simulator result is recorded as an attempt with
            <code> status="FAILED"</code> — it is audit evidence, not a
            network failure.
          </li>
        </ul>
      </header>

      <div className="action-execution__actions">
        <button
          type="button"
          className="action-execution__submit"
          disabled={submitting}
          onClick={onClick}
        >
          {submitting ? 'Executing action…' : 'Execute action'}
        </button>
        {state.kind === 'success' && (
          <span className="action-execution__hint">
            Audit timeline below has been refreshed.
          </span>
        )}
      </div>

      {state.kind === 'success' && <ExecuteResult result={state.result} />}
      {state.kind === 'error' && lastErrorMessage && (
        <p className="action-execution__error" role="alert">
          {lastErrorMessage}
        </p>
      )}

      {state.kind === 'idle' && (
        <p className="action-execution__idle-hint">
          No action has been executed yet during this page session.
          Backend does not expose a "latest action attempt" read route in
          v0.1, so this panel does not auto-load prior attempts — see
          the audit timeline below for the persistent record.
        </p>
      )}
    </section>
  );
}

/* ------------------------------------------------------------- *
 * Result view                                                   *
 * ------------------------------------------------------------- */

function ExecuteResult({ result }: { result: ExecuteActionResponse }) {
  const { action_attempt: attempt, precondition, simulation } = result;
  const isFailed = attempt.status === 'FAILED';
  return (
    <div className="action-execution__result" role="status">
      <h3>
        Latest attempt (this session){' '}
        <span
          className={`action-execution__status action-execution__status--${attempt.status.toLowerCase()}`}
        >
          {attempt.status}
        </span>
      </h3>

      {isFailed && (
        <p className="action-execution__failed-note">
          The simulator returned <code>FAILED</code>. The attempt is
          still recorded as audit evidence — review the reason code
          below and adjust the supervised inputs before retrying.
        </p>
      )}

      <ActionAttemptSection attempt={attempt} />
      <PreconditionSection precondition={precondition} />
      <SimulationSection simulation={simulation} />

      <p className="action-execution__audit-note">
        Audit event: <code>{result.audit_event_name}</code> · Audit log
        id: <code>{result.audit_log_id}</code>
        {result.audit_event_name !==
          ACTION_EXECUTION_ATTEMPTED_AUDIT_EVENT_NAME && (
          <span className="action-execution__drift" role="alert">
            {' '}— unexpected audit event name
          </span>
        )}
      </p>
    </div>
  );
}

function ActionAttemptSection({ attempt }: { attempt: ActionAttemptRead }) {
  const requestPretty = formatPayloadJson(attempt.request_payload_json);
  const responsePretty = formatPayloadJson(
    attempt.response_payload_json ?? null,
  );
  return (
    <section className="action-execution__subsection">
      <h4>Action attempt</h4>
      <dl>
        <div>
          <dt>Action attempt id</dt>
          <dd>
            <code>{attempt.id}</code>
          </dd>
        </div>
        <div>
          <dt>Action type</dt>
          <dd>{attempt.action_type}</dd>
        </div>
        <div>
          <dt>Status</dt>
          <dd>
            <code>{attempt.status}</code>
          </dd>
        </div>
        <div>
          <dt>Created at</dt>
          <dd>{attempt.created_at}</dd>
        </div>
        <div>
          <dt>Completed at</dt>
          <dd>
            {attempt.completed_at ? (
              attempt.completed_at
            ) : (
              <span className="action-execution__none">Not completed</span>
            )}
          </dd>
        </div>
      </dl>
      {requestPretty && (
        <details className="action-execution__payload">
          <summary>Request payload</summary>
          <pre>{requestPretty}</pre>
        </details>
      )}
      {responsePretty ? (
        <details className="action-execution__payload">
          <summary>Response payload</summary>
          <pre>{responsePretty}</pre>
        </details>
      ) : (
        <p className="action-execution__no-response">
          No response payload (PENDING attempts do not produce one).
        </p>
      )}
    </section>
  );
}

function PreconditionSection({
  precondition,
}: {
  precondition: PreconditionRead;
}) {
  return (
    <section className="action-execution__subsection">
      <h4>Precondition</h4>
      <dl>
        <div>
          <dt>Allowed</dt>
          <dd>{precondition.allowed ? 'true' : 'false'}</dd>
        </div>
        <div>
          <dt>Reason code</dt>
          <dd>
            <code>{precondition.reason_code}</code>
            <span className="action-execution__reason-label">
              {' '}— {reasonCodeLabel(precondition.reason_code)}
            </span>
          </dd>
        </div>
        <div>
          <dt>Decision source</dt>
          <dd>
            <code>{precondition.decision_source}</code>
          </dd>
        </div>
        <div>
          <dt>Policy route</dt>
          <dd>
            {precondition.policy_route ? (
              <code>{precondition.policy_route}</code>
            ) : (
              <span className="action-execution__none">None</span>
            )}
          </dd>
        </div>
        <div>
          <dt>Policy decision id</dt>
          <dd>
            {precondition.policy_decision_id ? (
              <code>{precondition.policy_decision_id}</code>
            ) : (
              <span className="action-execution__none">None</span>
            )}
          </dd>
        </div>
        {precondition.human_decision_id && (
          <div>
            <dt>Human decision id</dt>
            <dd>
              <code>{precondition.human_decision_id}</code>
              {precondition.human_decision_type && (
                <>
                  {' '}
                  <code>({precondition.human_decision_type})</code>
                </>
              )}
            </dd>
          </div>
        )}
      </dl>
    </section>
  );
}

function SimulationSection({
  simulation,
}: {
  simulation: SimulationRead;
}) {
  const candidatePretty = formatPayloadJson(
    simulation.outcome_candidate_json ?? null,
  );
  return (
    <section className="action-execution__subsection">
      <h4>Simulation</h4>
      <dl>
        <div>
          <dt>Status</dt>
          <dd>
            <code>{simulation.status}</code>
          </dd>
        </div>
        <div>
          <dt>Reason code</dt>
          <dd>
            <code>{simulation.reason_code}</code>
            <span className="action-execution__reason-label">
              {' '}— {reasonCodeLabel(simulation.reason_code)}
            </span>
          </dd>
        </div>
        <div>
          <dt>Simulator version</dt>
          <dd>
            <code>{simulation.simulator_version}</code>
          </dd>
        </div>
        <div>
          <dt>Incident type</dt>
          <dd>{simulation.incident_type}</dd>
        </div>
        <div>
          <dt>Action type</dt>
          <dd>{simulation.action_type}</dd>
        </div>
      </dl>
      {candidatePretty ? (
        <div className="action-execution__candidate">
          <h5>Outcome candidate / preview</h5>
          <p className="action-execution__candidate-note">
            <strong>This is not an observed outcome.</strong> The
            simulator's candidate shape is shown so the operator can
            preview cost / SLA / delay before recording an outcome
            via the future M5.5 record-outcome path. Nothing here is
            persisted by this panel.
          </p>
          <pre>{candidatePretty}</pre>
        </div>
      ) : (
        <p className="action-execution__no-candidate">
          No outcome candidate (FAILED simulations do not produce
          one).
        </p>
      )}
    </section>
  );
}

/* ------------------------------------------------------------- *
 * Error                                                         *
 * ------------------------------------------------------------- */

function describeError(state: ExecuteState): string | null {
  if (state.kind !== 'error') return null;
  const err = state.error;
  if (!(err instanceof OpsApiError)) {
    return err.message || 'Unknown error executing action.';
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
          return `Action execution rejected (409): ${code || 'see backend message above.'}${label && label !== code ? ` — ${label}` : ''}`;
        }
        case 422:
          return 'Request rejected by the API schema (422).';
        default:
          return err.detail ?? `Request failed with status ${err.status ?? 'unknown'}.`;
      }
    default:
      return 'Unknown error executing action.';
  }
}
