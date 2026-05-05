'use client';

/**
 * StockoutCandidatePanel — M6.10.
 *
 * Operator Console entry point for the configurable-twin → incident
 * flow. Lists stockout candidates for the seeded demo network via
 * `GET /ops/networks/{network_id}/stockout-candidates` (M6.9), then
 * lets the operator generate one incident per candidate via
 * `POST /ops/networks/{network_id}/stockout-incidents` (M6.7).
 *
 * Hard scope reminders for v0.1:
 *   - Read does NOT attach `X-Demo-User-Email` (per the M2 / M3 /
 *     M5 / M6.2 / M6.4 read-route convention).
 *   - Write attaches `X-Demo-User-Email` via the existing demo-user
 *     helper (ADR-005). Missing / unknown / inactive users get 401
 *     from the backend.
 *   - Generating one incident does NOT auto-run recommendation,
 *     does NOT execute any action, does NOT record an outcome,
 *     does NOT resolve the incident, and does NOT insert any fake
 *     audit row locally. The supervised lifecycle continues in the
 *     existing Incident Detail workspace once the operator opens
 *     the generated incident.
 *   - The 409 `STOCKOUT_CANDIDATE_ALREADY_HAS_ACTIVE_INCIDENT`
 *     reason is rendered as an operator-readable duplicate
 *     message, not a parse / network failure.
 *   - This is not a chatbot UI: there is no free-form prompt
 *     textarea, no "Ask AI" primary action, no LLM-shaped fields,
 *     and no oracle-truth fields anywhere in the rendered DOM.
 */

import Link from 'next/link';
import { useCallback, useEffect, useMemo, useState } from 'react';

import {
  OpsApiError,
  fetchStockoutCandidates,
  generateStockoutIncident,
} from '@/lib/opsApi';
import type {
  GenerateStockoutIncidentResponse,
  ListStockoutCandidatesResponse,
  StockoutCandidate,
} from '@/lib/opsSchemas';

/** The seeded demo network id used by the M6.3 fixtures + M6.7 /
 * M6.9 route tests. Hardcoded for this slice; a future slice can
 * surface a network picker. */
export const M6_10_DEMO_NETWORK_ID = 'net_demo_stockout';

const REASON_DUPLICATE_ACTIVE = 'STOCKOUT_CANDIDATE_ALREADY_HAS_ACTIVE_INCIDENT';
const REASON_CANDIDATE_NOT_FOUND = 'STOCKOUT_CANDIDATE_NOT_FOUND';

type ListState =
  | { kind: 'loading' }
  | { kind: 'error'; error: OpsApiError | Error }
  | { kind: 'loaded'; response: ListStockoutCandidatesResponse };

type GenerationState =
  | { kind: 'idle' }
  | { kind: 'submitting'; candidateId: string }
  | {
      kind: 'success';
      candidateId: string;
      result: GenerateStockoutIncidentResponse;
    }
  | {
      kind: 'duplicate';
      candidateId: string;
    }
  | {
      kind: 'error';
      candidateId: string;
      error: OpsApiError | Error;
    };

export function StockoutCandidatePanel({
  networkId = M6_10_DEMO_NETWORK_ID,
}: {
  networkId?: string;
} = {}) {
  const [listState, setListState] = useState<ListState>({ kind: 'loading' });
  const [genState, setGenState] = useState<GenerationState>({ kind: 'idle' });

  const refresh = useCallback(() => {
    let cancelled = false;
    setListState({ kind: 'loading' });
    fetchStockoutCandidates(networkId)
      .then((response) => {
        if (cancelled) return;
        setListState({ kind: 'loaded', response });
      })
      .catch((err) => {
        if (cancelled) return;
        setListState({
          kind: 'error',
          error: err instanceof Error ? err : new Error(String(err)),
        });
      });
    return () => {
      cancelled = true;
    };
  }, [networkId]);

  useEffect(() => {
    const cancel = refresh();
    return cancel;
  }, [refresh]);

  const onGenerate = useCallback(
    async (candidate: StockoutCandidate) => {
      setGenState({ kind: 'submitting', candidateId: candidate.candidate_id });
      try {
        const result = await generateStockoutIncident(
          networkId,
          candidate.candidate_id,
        );
        setGenState({
          kind: 'success',
          candidateId: candidate.candidate_id,
          result,
        });
      } catch (err) {
        if (
          err instanceof OpsApiError &&
          err.status === 409 &&
          err.detail === REASON_DUPLICATE_ACTIVE
        ) {
          setGenState({
            kind: 'duplicate',
            candidateId: candidate.candidate_id,
          });
          return;
        }
        setGenState({
          kind: 'error',
          candidateId: candidate.candidate_id,
          error: err instanceof Error ? err : new Error(String(err)),
        });
      }
    },
    [networkId],
  );

  return (
    <section
      className="stockout-candidate-panel"
      aria-label="Stockout Candidate Generation"
    >
      <header className="stockout-candidate-panel__header">
        <h2>Stockout Candidate Generation</h2>
        <p className="stockout-candidate-panel__lede">
          Configurable-twin candidates detected for the seeded demo
          network <code>{networkId}</code>. Generating an incident
          writes one <code>incidents</code> row, one{' '}
          <code>events</code> row, and one{' '}
          <code>audit_logs</code> row attributed to the demo user.
          The supervised lifecycle (recommendation, human decision,
          action execution, outcome recording, resolve) continues in
          the existing Incident Detail workspace after you open the
          generated incident.
        </p>
        <ul className="stockout-candidate-panel__honesty">
          <li>
            v0.1 is rules-first. <strong>No live LLM call</strong> is
            made to detect candidates or generate incidents.
          </li>
          <li>
            Generating an incident does <strong>not</strong> auto-run
            recommendation, execute an action, record an outcome, or
            resolve the incident.
          </li>
          <li>
            Read requests for this list do <strong>not</strong>{' '}
            require a demo identity header; only the generation
            write does.
          </li>
        </ul>
        <div className="stockout-candidate-panel__actions">
          <button
            type="button"
            className="stockout-candidate-panel__refresh"
            onClick={refresh}
            disabled={listState.kind === 'loading'}
          >
            {listState.kind === 'loading' ? 'Loading…' : 'Refresh candidates'}
          </button>
        </div>
      </header>

      <CandidateList
        state={listState}
        genState={genState}
        onGenerate={onGenerate}
      />
    </section>
  );
}

/* ------------------------------------------------------------- *
 * Candidate list view                                            *
 * ------------------------------------------------------------- */

function CandidateList({
  state,
  genState,
  onGenerate,
}: {
  state: ListState;
  genState: GenerationState;
  onGenerate: (c: StockoutCandidate) => void;
}) {
  if (state.kind === 'loading') {
    return (
      <p className="stockout-candidate-panel__loading" role="status">
        Loading stockout candidates…
      </p>
    );
  }
  if (state.kind === 'error') {
    return (
      <p className="stockout-candidate-panel__error" role="alert">
        {describeListError(state.error)}
      </p>
    );
  }
  const { response } = state;
  if (response.count === 0 || response.candidates.length === 0) {
    return (
      <p className="stockout-candidate-panel__empty">
        No stockout candidates for <code>{response.network_id}</code>{' '}
        — every inventory row is at or above its reorder point.
      </p>
    );
  }
  return (
    <table className="stockout-candidate-panel__table">
      <caption className="stockout-candidate-panel__caption">
        {response.count} candidate{response.count === 1 ? '' : 's'} for{' '}
        <code>{response.network_id}</code>
      </caption>
      <thead>
        <tr>
          <th scope="col">SKU</th>
          <th scope="col">Warehouse</th>
          <th scope="col">On hand</th>
          <th scope="col">Reorder</th>
          <th scope="col">Safety</th>
          <th scope="col">Shortage</th>
          <th scope="col">Severity</th>
          <th scope="col">Reason</th>
          <th scope="col">Action</th>
        </tr>
      </thead>
      <tbody>
        {response.candidates.map((c) => (
          <CandidateRow
            key={c.candidate_id}
            candidate={c}
            genState={genState}
            onGenerate={onGenerate}
          />
        ))}
      </tbody>
    </table>
  );
}

function CandidateRow({
  candidate,
  genState,
  onGenerate,
}: {
  candidate: StockoutCandidate;
  genState: GenerationState;
  onGenerate: (c: StockoutCandidate) => void;
}) {
  const isThisCandidate =
    genState.kind !== 'idle' && genState.candidateId === candidate.candidate_id;
  const submitting =
    genState.kind === 'submitting' &&
    genState.candidateId === candidate.candidate_id;

  return (
    <>
      <tr>
        <td>
          <code>{candidate.sku}</code>
        </td>
        <td>
          <code>{candidate.warehouse_id}</code>
        </td>
        <td>{candidate.quantity_on_hand}</td>
        <td>{candidate.reorder_point}</td>
        <td>
          {candidate.safety_stock === null ||
          candidate.safety_stock === undefined ? (
            <span className="stockout-candidate-panel__none">none</span>
          ) : (
            candidate.safety_stock
          )}
        </td>
        <td>{candidate.shortage_units}</td>
        <td>
          <span
            className={
              `stockout-candidate-panel__severity ` +
              `stockout-candidate-panel__severity--${candidate.severity_hint.toLowerCase()}`
            }
          >
            {candidate.severity_hint}
          </span>
        </td>
        <td>
          <code>{candidate.reason_code}</code>
        </td>
        <td>
          <button
            type="button"
            className="stockout-candidate-panel__generate"
            onClick={() => onGenerate(candidate)}
            disabled={submitting}
            aria-label={`Generate incident for ${candidate.sku} at ${candidate.warehouse_id}`}
          >
            {submitting ? 'Generating…' : 'Generate Incident'}
          </button>
        </td>
      </tr>
      {isThisCandidate && (
        <tr className="stockout-candidate-panel__feedback-row">
          <td colSpan={9}>
            <CandidateGenerationFeedback genState={genState} />
          </td>
        </tr>
      )}
    </>
  );
}

function CandidateGenerationFeedback({
  genState,
}: {
  genState: GenerationState;
}) {
  if (genState.kind === 'success') {
    const { result } = genState;
    return (
      <div
        className="stockout-candidate-panel__success"
        role="status"
        aria-live="polite"
      >
        <h3>Incident generated</h3>
        <dl>
          <div>
            <dt>Incident id</dt>
            <dd>
              <code>{result.incident.id}</code>
            </dd>
          </div>
          <div>
            <dt>Status</dt>
            <dd>
              <span
                className={
                  `stockout-candidate-panel__status ` +
                  `stockout-candidate-panel__status--${result.incident.status.toLowerCase()}`
                }
              >
                {result.incident.status}
              </span>
            </dd>
          </div>
          <div>
            <dt>Severity</dt>
            <dd>{result.incident.severity}</dd>
          </div>
          <div>
            <dt>Audit event</dt>
            <dd>
              <code>{result.audit_event_name}</code>
            </dd>
          </div>
        </dl>
        <p className="stockout-candidate-panel__next">
          Continue the supervised lifecycle in the incident workspace:{' '}
          <Link
            href={`/incidents/${encodeURIComponent(result.incident.id)}`}
            className="stockout-candidate-panel__incident-link"
          >
            Open incident {result.incident.id}
          </Link>
          .
        </p>
      </div>
    );
  }
  if (genState.kind === 'duplicate') {
    return (
      <p
        className="stockout-candidate-panel__duplicate"
        role="alert"
        aria-live="polite"
      >
        An active incident already exists for this candidate. Resolve
        or close the existing incident before generating a new one.
      </p>
    );
  }
  if (genState.kind === 'error') {
    return (
      <p
        className="stockout-candidate-panel__generation-error"
        role="alert"
      >
        {describeGenerationError(genState.error)}
      </p>
    );
  }
  return null;
}

/* ------------------------------------------------------------- *
 * Error formatting                                              *
 * ------------------------------------------------------------- */

function describeListError(error: OpsApiError | Error): string {
  if (!(error instanceof OpsApiError)) {
    return error.message || 'Unknown error loading stockout candidates.';
  }
  switch (error.kind) {
    case 'network':
      return 'Network failure while contacting the Operations API. Check that backend_ops is reachable.';
    case 'decode':
      return 'Operations API returned a non-JSON response.';
    case 'parse':
      return 'Operations API returned an unexpected response shape — frontend / backend schemas may be out of sync.';
    case 'http':
      switch (error.status) {
        case 404:
          return `Network not found (404): ${error.detail ?? 'this network does not exist.'}`;
        default:
          return error.detail ?? `Request failed with status ${error.status ?? 'unknown'}.`;
      }
    default:
      return 'Unknown error loading stockout candidates.';
  }
}

function describeGenerationError(error: OpsApiError | Error): string {
  if (!(error instanceof OpsApiError)) {
    return error.message || 'Unknown error generating incident.';
  }
  switch (error.kind) {
    case 'network':
      return 'Network failure while contacting the Operations API.';
    case 'decode':
      return 'Operations API returned a non-JSON response.';
    case 'parse':
      return 'Operations API returned an unexpected response shape — frontend / backend schemas may be out of sync.';
    case 'http':
      switch (error.status) {
        case 401:
          return `Demo identity rejected (401): ${error.detail ?? 'pick a different demo user from the header.'}`;
        case 404:
          return `Network not found (404): ${error.detail ?? 'this network does not exist.'}`;
        case 409:
          if (error.detail === REASON_CANDIDATE_NOT_FOUND) {
            return 'This candidate is no longer present (the underlying inventory row may have been replenished). Refresh the list.';
          }
          return `Generation rejected by service rules (409): ${error.detail ?? 'see backend message above.'}`;
        case 422:
          return 'Request rejected by the API schema (422).';
        default:
          return error.detail ?? `Request failed with status ${error.status ?? 'unknown'}.`;
      }
    default:
      return 'Unknown error generating incident.';
  }
}

/* Re-exported for tests so they don't have to hand-mirror the
 * constant.  Tests check that the panel renders the duplicate
 * message verbatim, not the closed reason code. */
export const STOCKOUT_DUPLICATE_OPERATOR_MESSAGE =
  'An active incident already exists for this candidate. Resolve or close the existing incident before generating a new one.';
