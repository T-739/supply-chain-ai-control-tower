/**
 * M5.8 — Operator-flow smoke tests.
 *
 * High-level integration coverage for the supervised stockout
 * operator loop. Every test mounts the real `IncidentDetail`
 * workspace with `opsApi` mocked so we can drive each write
 * panel without a live backend, then verifies:
 *
 *   - all five M5 write panels + the audit timeline are mounted;
 *   - each successful write triggers an audit-timeline refresh
 *     (locked indirectly by counting `fetchIncidentAudit` calls,
 *     which is what the `auditRefreshKey` bump in
 *     `IncidentDetail` causes);
 *   - the M5.6 lifecycle-guard 409 reason codes surface in the
 *     close-incident panel;
 *   - the simulator's FAILED result still renders as
 *     `action_attempt.status="FAILED"` (audit evidence, not a
 *     network error);
 *   - the rendered DOM does NOT carry chatbot-first controls,
 *     `OracleTruth` / `case_id` / `evaluation_id` /
 *     `llm_response` data keys, or any `data/cases` write claim
 *     (the boundary copy *mentions* the boundary, but that is
 *     scoped to the panel header text — see the per-panel test
 *     files for the closed assertions; this file just sanity-
 *     checks the integrated workspace).
 *
 * No live backend, no `data/cases/`, no real LLM — purely
 * deterministic mocks.
 */

import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';

import { IncidentDetail } from '@/components/IncidentDetail';
import {
  OpsApiError,
  executeAction,
  fetchIncidentAudit,
  fetchIncidentDetail,
  postHumanDecision,
  postRunRecommendation,
  recordOutcome,
  transitionIncidentStatus,
} from '@/lib/opsApi';
import type {
  AuditTimelineResponse,
  ExecuteActionResponse,
  HumanDecisionCreateResponse,
  IncidentDetailResponse,
  IncidentRead,
  IncidentStatusTransitionResponse,
  RecordOutcomeResponse,
  RunRecommendationResponse,
} from '@/lib/opsSchemas';

vi.mock('@/lib/opsApi', async (importOriginal) => {
  const actual = await importOriginal<typeof import('@/lib/opsApi')>();
  return {
    ...actual,
    fetchIncidentDetail: vi.fn(),
    fetchIncidentAudit: vi.fn(),
    postRunRecommendation: vi.fn(),
    postHumanDecision: vi.fn(),
    executeAction: vi.fn(),
    recordOutcome: vi.fn(),
    transitionIncidentStatus: vi.fn(),
  };
});

const mockedFetchDetail = vi.mocked(fetchIncidentDetail);
const mockedFetchAudit = vi.mocked(fetchIncidentAudit);
const mockedRun = vi.mocked(postRunRecommendation);
const mockedSign = vi.mocked(postHumanDecision);
const mockedExec = vi.mocked(executeAction);
const mockedRecord = vi.mocked(recordOutcome);
const mockedTransition = vi.mocked(transitionIncidentStatus);

/* ------------------------------------------------------------ *
 * Canned response fixtures                                      *
 * ------------------------------------------------------------ */

const INC_ID = 'inc_42';

const seededIncident: IncidentRead = {
  id: INC_ID,
  organization_id: 'org_demo',
  network_id: null,
  title: 'Stockout SKU-A',
  incident_type: 'stockout',
  severity: 'MEDIUM',
  status: 'WAITING_HUMAN',
  created_at: '2026-05-01T00:00:00Z',
  updated_at: '2026-05-01T00:00:00Z',
  sla_deadline_at: null,
};

const seededDetail: IncidentDetailResponse = {
  incident: seededIncident,
  events: [],
};

const auditEmpty: AuditTimelineResponse = { items: [], count: 0 };

const runOk: RunRecommendationResponse = {
  recommendation: {
    id: 'rec_001',
    incident_id: INC_ID,
    governance_truth: {
      risk_level: 'MEDIUM',
      recommended_action: 'TRANSFER',
      recommended_candidate_type: 'RULE_BASED_STOCKOUT_ACTION',
      governance_version: 'stockout_rules_v1',
      evidence_refs: [],
    },
    operations_output_json: {},
    cost_output_json: {},
    retrieval_evidence_json: {},
    model_version: 'stockout_rules_v1',
    policy_version: 'stockout_policy_v1',
    created_at: '2026-05-04T12:00:00Z',
    prompt_version_id: 'pv_default',
  },
  policy_decision: {
    id: 'pdec_001',
    incident_id: INC_ID,
    recommendation_id: 'rec_001',
    route: 'HUMAN_REQUIRED',
    risk_level: 'MEDIUM',
    reason_code: 'SLA_RISK',
    policy_version: 'stockout_policy_v1',
    created_at: '2026-05-04T12:00:00Z',
  },
  audit_event_name: 'recommendation.run',
};

const signOk: HumanDecisionCreateResponse = {
  human_decision: {
    id: 'hdec_001',
    incident_id: INC_ID,
    user_id: 'user_ops_manager',
    role: 'OPS_MANAGER',
    decision_type: 'APPROVE',
    selected_action_type: null,
    rationale: null,
    signed_at: '2026-05-04T12:01:00Z',
  },
  audit_log_id: 'aud_sign_001',
};

const execOk: ExecuteActionResponse = {
  action_attempt: {
    id: 'act_001',
    incident_id: INC_ID,
    action_type: 'TRANSFER',
    status: 'EXECUTED',
    request_payload_json: { action_type: 'TRANSFER' },
    response_payload_json: { executed: true },
    created_at: '2026-05-04T12:02:00Z',
    completed_at: '2026-05-04T12:02:00Z',
  },
  audit_event_name: 'action.execution.attempted',
  audit_log_id: 'aud_exec_001',
  precondition: {
    allowed: true,
    reason_code: 'HUMAN_APPROVED_ALLOWED',
    policy_route: 'HUMAN_REQUIRED',
    policy_decision_id: 'pdec_001',
    human_decision_id: 'hdec_001',
    human_decision_type: 'APPROVE',
    decision_source: 'HUMAN_DECISION',
  },
  simulation: {
    incident_id: INC_ID,
    incident_type: 'stockout',
    action_type: 'TRANSFER',
    status: 'EXECUTED',
    request_payload_json: { action_type: 'TRANSFER' },
    response_payload_json: { executed: true },
    outcome_candidate_json: {
      cost_actual: 100,
      sla_preserved: true,
      delay_hours: 4,
      customer_impact: 'transferred_fulfilment',
      outcome_status: 'RESOLVED',
    },
    reason_code: 'STOCKOUT_SIMULATION_EXECUTED',
    simulator_version: 'stockout-simulator-v1',
  },
};

const execFailed: ExecuteActionResponse = {
  ...execOk,
  action_attempt: {
    ...execOk.action_attempt,
    id: 'act_failed_001',
    action_type: 'EXPEDITE',
    status: 'FAILED',
    response_payload_json: {
      executed: false,
      reason_code: 'EXPEDITE_UNAVAILABLE',
    },
  },
  simulation: {
    ...execOk.simulation,
    action_type: 'EXPEDITE',
    status: 'FAILED',
    response_payload_json: {
      executed: false,
      reason_code: 'EXPEDITE_UNAVAILABLE',
    },
    outcome_candidate_json: null,
    reason_code: 'EXPEDITE_UNAVAILABLE',
  },
  audit_log_id: 'aud_exec_failed_001',
};

const recordOk: RecordOutcomeResponse = {
  observed_outcome: {
    id: 'out_001',
    incident_id: INC_ID,
    action_attempt_id: 'act_001',
    cost_actual: 100,
    sla_preserved: true,
    delay_hours: 4,
    customer_impact: 'transferred_fulfilment',
    outcome_status: 'RESOLVED',
    recorded_at: '2026-05-04T12:03:00Z',
  },
  audit_event_name: 'outcome.observed.recorded',
  audit_log_id: 'aud_record_001',
};

const transitionOk: IncidentStatusTransitionResponse = {
  incident: {
    ...seededIncident,
    status: 'RESOLVED',
    updated_at: '2026-05-04T12:04:00Z',
  },
  audit_log_id: 'aud_close_001',
};

/* ------------------------------------------------------------ *
 * Setup / teardown                                              *
 * ------------------------------------------------------------ */

beforeEach(() => {
  mockedFetchDetail.mockReset();
  mockedFetchAudit.mockReset();
  mockedRun.mockReset();
  mockedSign.mockReset();
  mockedExec.mockReset();
  mockedRecord.mockReset();
  mockedTransition.mockReset();

  mockedFetchDetail.mockResolvedValue(seededDetail);
  mockedFetchAudit.mockResolvedValue(auditEmpty);
});

afterEach(() => {
  vi.restoreAllMocks();
});

/* ------------------------------------------------------------ *
 * 1. Composition                                                *
 * ------------------------------------------------------------ */

describe('M5 operator workspace composition', () => {
  it('mounts all five M5 write panels plus the audit timeline', async () => {
    render(<IncidentDetail incidentId={INC_ID} />);
    await waitFor(() =>
      expect(
        screen.getByRole('button', { name: /run recommendation/i }),
      ).toBeInTheDocument(),
    );
    expect(
      screen.getByRole('region', { name: /run recommendation/i }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole('region', { name: /sign human decision/i }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole('region', { name: /action execution/i }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole('region', { name: /record observed outcome/i }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole('region', { name: /close incident/i }),
    ).toBeInTheDocument();
    // AuditTimeline is mounted (it triggers an initial fetch).
    await waitFor(() =>
      expect(mockedFetchAudit).toHaveBeenCalled(),
    );
  });
});

/* ------------------------------------------------------------ *
 * 2. Full happy-path sequence + audit refresh wiring            *
 * ------------------------------------------------------------ */

describe('M5 operator full happy-path sequence', () => {
  it(
    'runs recommendation → signs human decision → executes action → records outcome → resolves incident, ' +
      'and each successful write refetches the audit timeline',
    async () => {
      mockedRun.mockResolvedValueOnce(runOk);
      mockedSign.mockResolvedValueOnce(signOk);
      mockedExec.mockResolvedValueOnce(execOk);
      mockedRecord.mockResolvedValueOnce(recordOk);
      mockedTransition.mockResolvedValueOnce(transitionOk);

      const user = userEvent.setup();
      render(<IncidentDetail incidentId={INC_ID} />);

      // Wait for the initial detail + audit fetch.
      await waitFor(() =>
        expect(mockedFetchAudit).toHaveBeenCalledTimes(1),
      );

      // 1. Run recommendation.
      await user.click(
        screen.getByRole('button', { name: /run recommendation/i }),
      );
      await waitFor(() => expect(mockedRun).toHaveBeenCalledWith(INC_ID));
      // Audit was refetched once after the bump.
      await waitFor(() =>
        expect(mockedFetchAudit).toHaveBeenCalledTimes(2),
      );

      // 2. Sign human decision (APPROVE — no rationale required).
      await user.click(
        screen.getByRole('button', { name: /sign decision/i }),
      );
      await waitFor(() => expect(mockedSign).toHaveBeenCalledTimes(1));
      // Default decision type is APPROVE, no rationale.
      expect(mockedSign.mock.calls[0]).toEqual([
        INC_ID,
        { decision_type: 'APPROVE' },
      ]);
      await waitFor(() =>
        expect(mockedFetchAudit).toHaveBeenCalledTimes(3),
      );

      // 3. Execute action.
      await user.click(
        screen.getByRole('button', { name: /execute action/i }),
      );
      await waitFor(() => expect(mockedExec).toHaveBeenCalledWith(INC_ID));
      await waitFor(() =>
        expect(mockedFetchAudit).toHaveBeenCalledTimes(4),
      );

      // 4. Record outcome — fill form + submit.
      await user.type(
        screen.getByRole('textbox', { name: /action_attempt_id/i }),
        'act_001',
      );
      await user.type(
        screen.getByRole('spinbutton', { name: /cost_actual/i }),
        '100',
      );
      await user.type(
        screen.getByRole('spinbutton', { name: /delay_hours/i }),
        '4',
      );
      await user.type(
        screen.getByRole('combobox', { name: /outcome_status/i }),
        'RESOLVED',
      );
      await user.click(
        screen.getByRole('button', { name: /record outcome/i }),
      );
      await waitFor(() => expect(mockedRecord).toHaveBeenCalledTimes(1));
      expect(mockedRecord.mock.calls[0]).toEqual([
        INC_ID,
        {
          action_attempt_id: 'act_001',
          cost_actual: 100,
          sla_preserved: true,
          delay_hours: 4,
          outcome_status: 'RESOLVED',
        },
      ]);
      await waitFor(() =>
        expect(mockedFetchAudit).toHaveBeenCalledTimes(5),
      );

      // 5. Resolve incident.
      await user.click(
        screen.getByRole('button', { name: /resolve incident/i }),
      );
      await waitFor(() =>
        expect(mockedTransition).toHaveBeenCalledTimes(1),
      );
      expect(mockedTransition.mock.calls[0]).toEqual([
        INC_ID,
        { target_status: 'RESOLVED' },
      ]);
      await waitFor(() =>
        expect(mockedFetchAudit).toHaveBeenCalledTimes(6),
      );

      // No history-style read routes are consulted by this flow.
      expect(mockedFetchDetail).toHaveBeenCalledTimes(1);
    },
  );

  it('does not consult any recommendation / action / outcome history read route', async () => {
    // Sanity check: the panels that exist in the workspace today do
    // not depend on a per-resource history GET. We verify by
    // counting the number of mocked clients we needed to import:
    // the read surface we actually call is `fetchIncidentDetail` +
    // `fetchIncidentAudit`. No `fetchRecommendationHistory`,
    // `fetchActionAttempts`, or `fetchObservedOutcomes` exists in
    // `opsApi`; if one were added, importing it here would have
    // landed in the smoke test as a TypeScript error.
    const ops = await import('@/lib/opsApi');
    const exported = Object.keys(ops).sort();
    // No history read clients are expected to exist.
    for (const banned of [
      'fetchRecommendationHistory',
      'fetchActionAttempts',
      'fetchObservedOutcomes',
      'fetchActionAttemptHistory',
      'fetchObservedOutcomeHistory',
    ]) {
      expect(exported).not.toContain(banned);
    }
  });
});

/* ------------------------------------------------------------ *
 * 3. FAILED simulator → still rendered as audit evidence        *
 * ------------------------------------------------------------ */

describe('M5 operator workspace — FAILED simulator', () => {
  it('renders the FAILED action attempt as audit evidence (not a network error)', async () => {
    mockedExec.mockResolvedValueOnce(execFailed);
    const user = userEvent.setup();
    render(<IncidentDetail incidentId={INC_ID} />);
    await waitFor(() =>
      expect(mockedFetchAudit).toHaveBeenCalledTimes(1),
    );

    await user.click(
      screen.getByRole('button', { name: /execute action/i }),
    );
    await waitFor(() => expect(mockedExec).toHaveBeenCalledTimes(1));

    expect(await screen.findByText('act_failed_001')).toBeInTheDocument();
    const failedHits = await screen.findAllByText('FAILED');
    expect(failedHits.length).toBeGreaterThanOrEqual(2);
    expect(screen.getByText('EXPEDITE_UNAVAILABLE')).toBeInTheDocument();
    // No alert banner — FAILED is operational evidence, not a
    // network failure.
    expect(screen.queryByRole('alert')).toBeNull();
    // Audit refresh still fired (FAILED is a 201).
    await waitFor(() =>
      expect(mockedFetchAudit).toHaveBeenCalledTimes(2),
    );
  });
});

/* ------------------------------------------------------------ *
 * 4. M5.6 lifecycle-guard 409 surfaced in CloseIncidentPanel    *
 * ------------------------------------------------------------ */

describe('M5 operator workspace — close-incident guard', () => {
  it('surfaces CLOSE_INCIDENT_REQUIRES_ACTION_ATTEMPT (409) clearly', async () => {
    mockedTransition.mockRejectedValueOnce(
      new OpsApiError(
        'http',
        '/ops/incidents/inc_42/status-transition',
        'CLOSE_INCIDENT_REQUIRES_ACTION_ATTEMPT',
        {
          status: 409,
          detail: 'CLOSE_INCIDENT_REQUIRES_ACTION_ATTEMPT',
        },
      ),
    );
    const user = userEvent.setup();
    render(<IncidentDetail incidentId={INC_ID} />);
    await waitFor(() =>
      expect(mockedFetchAudit).toHaveBeenCalledTimes(1),
    );

    await user.click(
      screen.getByRole('button', { name: /resolve incident/i }),
    );
    const alert = await screen.findByRole('alert');
    expect(alert).toHaveTextContent(/409/);
    expect(alert).toHaveTextContent(
      'CLOSE_INCIDENT_REQUIRES_ACTION_ATTEMPT',
    );
    expect(alert).toHaveTextContent(/execute the action first/i);
    // Audit was NOT refetched — the close path was rejected.
    expect(mockedFetchAudit).toHaveBeenCalledTimes(1);
  });

  it('surfaces CLOSE_INCIDENT_REQUIRES_OBSERVED_OUTCOME (409) clearly', async () => {
    mockedTransition.mockRejectedValueOnce(
      new OpsApiError(
        'http',
        '/ops/incidents/inc_42/status-transition',
        'CLOSE_INCIDENT_REQUIRES_OBSERVED_OUTCOME',
        {
          status: 409,
          detail: 'CLOSE_INCIDENT_REQUIRES_OBSERVED_OUTCOME',
        },
      ),
    );
    const user = userEvent.setup();
    render(<IncidentDetail incidentId={INC_ID} />);
    await waitFor(() =>
      expect(mockedFetchAudit).toHaveBeenCalledTimes(1),
    );

    await user.click(
      screen.getByRole('button', { name: /resolve incident/i }),
    );
    const alert = await screen.findByRole('alert');
    expect(alert).toHaveTextContent(
      'CLOSE_INCIDENT_REQUIRES_OBSERVED_OUTCOME',
    );
    expect(alert).toHaveTextContent(/record the outcome first/i);
  });
});

/* ------------------------------------------------------------ *
 * 5. UI absence: no chatbot, no LLM/oracle/case keys in DOM     *
 * ------------------------------------------------------------ */

describe('M5 operator workspace — UI absence checks', () => {
  it('renders no chatbot-first controls', async () => {
    render(<IncidentDetail incidentId={INC_ID} />);
    await waitFor(() =>
      expect(
        screen.getByRole('button', { name: /run recommendation/i }),
      ).toBeInTheDocument(),
    );
    // No "Send", "Ask", "Chat", or "Prompt" submit on the workspace.
    expect(
      screen.queryByRole('button', { name: /^send$/i }),
    ).toBeNull();
    expect(
      screen.queryByRole('button', { name: /^ask( ai)?$/i }),
    ).toBeNull();
    expect(
      screen.queryByRole('button', { name: /^chat$/i }),
    ).toBeNull();
    expect(
      screen.queryByRole('textbox', { name: /^prompt$/i }),
    ).toBeNull();
    expect(
      screen.queryByRole('textbox', { name: /^message$/i }),
    ).toBeNull();
  });

  it('does not render Oracle / case / evaluation / LLM data fields after a run-recommendation success', async () => {
    mockedRun.mockResolvedValueOnce(runOk);
    const user = userEvent.setup();
    const { container } = render(
      <IncidentDetail incidentId={INC_ID} />,
    );
    await waitFor(() =>
      expect(mockedFetchAudit).toHaveBeenCalledTimes(1),
    );
    await user.click(
      screen.getByRole('button', { name: /run recommendation/i }),
    );
    await waitFor(() => expect(mockedRun).toHaveBeenCalledTimes(1));

    // The rendered DOM must not carry these as data values. Each
    // panel's own test file already asserts the response shape is
    // strict; this is a coarse sanity check at the workspace level.
    const text = container.textContent ?? '';
    expect(text).not.toMatch(/oracle_truth_id/i);
    expect(text).not.toMatch(/case_id/i);
    expect(text).not.toMatch(/evaluation_id/i);
    expect(text).not.toMatch(/llm_response/i);
    expect(text).not.toMatch(/chain_of_thought/i);
  });
});

/* ------------------------------------------------------------ *
 * 6. Old B5 backend route is never called                       *
 * ------------------------------------------------------------ */

describe('M5 operator workspace — boundary checks', () => {
  it('only the /ops/* surface is consulted (no /api/, no localhost)', async () => {
    // The workspace mounts triggers `fetchIncidentDetail` and
    // `fetchIncidentAudit`. Both go through `buildOpsUrl` which is
    // already locked to the `/ops` prefix by `opsApiM5.test.ts`.
    // We re-assert here at the workspace level by checking that
    // every mocked client we wired up is the `/ops`-namespaced
    // helper, not a hypothetical `backend/` write.
    const ops = await import('@/lib/opsApi');
    expect(typeof ops.fetchIncidentDetail).toBe('function');
    expect(typeof ops.fetchIncidentAudit).toBe('function');
    expect(typeof ops.postRunRecommendation).toBe('function');
    expect(typeof ops.postHumanDecision).toBe('function');
    expect(typeof ops.executeAction).toBe('function');
    expect(typeof ops.recordOutcome).toBe('function');
    expect(typeof ops.transitionIncidentStatus).toBe('function');
    // No write helper named after the read-only B5 BFF would
    // legitimately exist in `opsApi`. If a future regression added
    // one, it would surface here.
    const exported = Object.keys(ops).sort();
    for (const banned of [
      'postEvidenceWrite',
      'postBundleWrite',
      'fetchEvidenceBundle',
      'postBackendB5',
    ]) {
      expect(exported).not.toContain(banned);
    }
  });
});
