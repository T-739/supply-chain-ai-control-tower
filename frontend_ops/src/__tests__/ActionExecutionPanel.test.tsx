import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';

import { ActionExecutionPanel } from '@/components/ActionExecutionPanel';
import { executeAction, OpsApiError } from '@/lib/opsApi';
import type { ExecuteActionResponse } from '@/lib/opsSchemas';

vi.mock('@/lib/opsApi', async (importOriginal) => {
  const actual = await importOriginal<typeof import('@/lib/opsApi')>();
  return {
    ...actual,
    executeAction: vi.fn(),
  };
});

const mockedExecute = vi.mocked(executeAction);

beforeEach(() => {
  mockedExecute.mockReset();
});

afterEach(() => {
  vi.restoreAllMocks();
});

const successPayload: ExecuteActionResponse = {
  action_attempt: {
    id: 'act_demo_001',
    incident_id: 'inc_x',
    action_type: 'TRANSFER',
    status: 'EXECUTED',
    request_payload_json: { action_type: 'TRANSFER' },
    response_payload_json: { executed: true },
    created_at: '2026-05-04T12:00:00Z',
    completed_at: '2026-05-04T12:00:00Z',
  },
  audit_event_name: 'action.execution.attempted',
  audit_log_id: 'aud_demo_001',
  precondition: {
    allowed: true,
    reason_code: 'HUMAN_APPROVED_ALLOWED',
    policy_route: 'HUMAN_REQUIRED',
    policy_decision_id: 'pdec_demo_001',
    human_decision_id: 'hdec_demo_001',
    human_decision_type: 'APPROVE',
    decision_source: 'HUMAN_DECISION',
  },
  simulation: {
    incident_id: 'inc_x',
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

const failedPayload: ExecuteActionResponse = {
  action_attempt: {
    id: 'act_failed_001',
    incident_id: 'inc_x',
    action_type: 'EXPEDITE',
    status: 'FAILED',
    request_payload_json: { action_type: 'EXPEDITE' },
    response_payload_json: {
      executed: false,
      reason_code: 'EXPEDITE_UNAVAILABLE',
    },
    created_at: '2026-05-04T12:00:00Z',
    completed_at: '2026-05-04T12:00:00Z',
  },
  audit_event_name: 'action.execution.attempted',
  audit_log_id: 'aud_failed_001',
  precondition: {
    allowed: true,
    reason_code: 'POLICY_AUTO_EXECUTE_ALLOWED',
    policy_route: 'AUTO_EXECUTE',
    policy_decision_id: 'pdec_failed_001',
    human_decision_id: null,
    human_decision_type: null,
    decision_source: 'POLICY_ROUTE',
  },
  simulation: {
    incident_id: 'inc_x',
    incident_type: 'stockout',
    action_type: 'EXPEDITE',
    status: 'FAILED',
    request_payload_json: { action_type: 'EXPEDITE' },
    response_payload_json: {
      executed: false,
      reason_code: 'EXPEDITE_UNAVAILABLE',
    },
    outcome_candidate_json: null,
    reason_code: 'EXPEDITE_UNAVAILABLE',
    simulator_version: 'stockout-simulator-v1',
  },
};

/* ------------------------------------------------------------ *
 * 1. Panel renders explanatory text and button                 *
 * ------------------------------------------------------------ */

describe('ActionExecutionPanel — rendering', () => {
  it('renders the supervised / no-LLM / no-outcome / no-close honesty copy', () => {
    const { container } = render(
      <ActionExecutionPanel incidentId="inc_x" />,
    );
    const text = container.textContent ?? '';
    expect(text).toMatch(/rules-first/i);
    expect(text).toMatch(/No live LLM call/);
    expect(text).toMatch(/observed outcome/i);
    expect(text).toMatch(/M5\.5/);
    expect(text).toMatch(/does\s+not\s+close/i);
    expect(text).toMatch(/M5\.6/);
    expect(
      screen.getByRole('button', { name: /execute action/i }),
    ).toBeInTheDocument();
  });

  it('does not render record-outcome controls', () => {
    render(<ActionExecutionPanel incidentId="inc_x" />);
    // Buttons that would belong to a future record-outcome panel.
    expect(
      screen.queryByRole('button', { name: /record outcome/i }),
    ).toBeNull();
    expect(screen.queryByLabelText(/cost_actual/i)).toBeNull();
    expect(screen.queryByLabelText(/sla_preserved/i)).toBeNull();
    expect(screen.queryByLabelText(/delay_hours/i)).toBeNull();
  });

  it('does not render close / resolve controls', () => {
    render(<ActionExecutionPanel incidentId="inc_x" />);
    expect(
      screen.queryByRole('button', { name: /close incident/i }),
    ).toBeNull();
    expect(
      screen.queryByRole('button', { name: /resolve incident/i }),
    ).toBeNull();
    expect(
      screen.queryByRole('button', { name: /transition status/i }),
    ).toBeNull();
  });
});

/* ------------------------------------------------------------ *
 * 2-3. Click + loading state                                   *
 * ------------------------------------------------------------ */

describe('ActionExecutionPanel — submit', () => {
  it('clicking the button calls executeAction(incidentId)', async () => {
    const user = userEvent.setup();
    mockedExecute.mockResolvedValueOnce(successPayload);
    render(<ActionExecutionPanel incidentId="inc_x" />);

    await user.click(
      screen.getByRole('button', { name: /execute action/i }),
    );

    await waitFor(() =>
      expect(mockedExecute).toHaveBeenCalledWith('inc_x'),
    );
    expect(mockedExecute).toHaveBeenCalledTimes(1);
  });

  it('disables the button while executing', async () => {
    let resolveFn: (value: ExecuteActionResponse) => void = () => {};
    mockedExecute.mockImplementationOnce(
      () =>
        new Promise<ExecuteActionResponse>((resolve) => {
          resolveFn = resolve;
        }),
    );
    render(<ActionExecutionPanel incidentId="inc_x" />);
    const button = screen.getByRole('button', { name: /execute action/i });
    fireEvent.click(button);
    await waitFor(() => {
      expect(
        screen.getByRole('button', { name: /executing action/i }),
      ).toBeDisabled();
    });
    resolveFn(successPayload);
    await waitFor(() => {
      expect(
        screen.getByRole('button', { name: /execute action/i }),
      ).toBeEnabled();
    });
  });
});

/* ------------------------------------------------------------ *
 * 4. Successful EXECUTED renders the full shape                *
 * ------------------------------------------------------------ */

describe('ActionExecutionPanel — EXECUTED success', () => {
  it('renders action attempt id, type, status, reason codes, simulator version, audit fields', async () => {
    const user = userEvent.setup();
    mockedExecute.mockResolvedValueOnce(successPayload);
    render(<ActionExecutionPanel incidentId="inc_x" />);
    await user.click(
      screen.getByRole('button', { name: /execute action/i }),
    );

    expect(await screen.findByText('act_demo_001')).toBeInTheDocument();
    // action type appears at least once (attempt + simulation)
    const transferHits = await screen.findAllByText('TRANSFER');
    expect(transferHits.length).toBeGreaterThanOrEqual(2);
    // EXECUTED status surfaces
    const executedHits = await screen.findAllByText('EXECUTED');
    expect(executedHits.length).toBeGreaterThanOrEqual(1);
    // Precondition reason code surfaces
    expect(screen.getByText('HUMAN_APPROVED_ALLOWED')).toBeInTheDocument();
    // Simulation reason code surfaces
    expect(screen.getByText('STOCKOUT_SIMULATION_EXECUTED')).toBeInTheDocument();
    // Simulator version surfaces
    expect(screen.getByText('stockout-simulator-v1')).toBeInTheDocument();
    // Audit event name surfaces
    expect(screen.getByText('action.execution.attempted')).toBeInTheDocument();
    // Audit log id surfaces
    expect(screen.getByText('aud_demo_001')).toBeInTheDocument();
    // Human decision id surfaces (precondition.human_decision_id present)
    expect(screen.getByText('hdec_demo_001')).toBeInTheDocument();
    // Policy route surfaces
    expect(screen.getByText('HUMAN_REQUIRED')).toBeInTheDocument();
  });

  it('triggers onActionExecuted exactly once', async () => {
    const user = userEvent.setup();
    mockedExecute.mockResolvedValueOnce(successPayload);
    const onExec = vi.fn();
    render(
      <ActionExecutionPanel
        incidentId="inc_x"
        onActionExecuted={onExec}
      />,
    );
    await user.click(
      screen.getByRole('button', { name: /execute action/i }),
    );
    await waitFor(() => expect(onExec).toHaveBeenCalledTimes(1));
  });

  it('labels the outcome candidate as a candidate / preview, not persisted', async () => {
    const user = userEvent.setup();
    mockedExecute.mockResolvedValueOnce(successPayload);
    render(<ActionExecutionPanel incidentId="inc_x" />);
    await user.click(
      screen.getByRole('button', { name: /execute action/i }),
    );

    const candidateHeading = await screen.findByText(
      /Outcome candidate.*preview/i,
    );
    expect(candidateHeading).toBeInTheDocument();
    const text = candidateHeading.parentElement?.textContent ?? '';
    expect(text).toMatch(/not an observed outcome/i);
    expect(text).toMatch(/Nothing here is\s*persisted/i);
  });
});

/* ------------------------------------------------------------ *
 * 5. Successful FAILED simulator                              *
 * ------------------------------------------------------------ */

describe('ActionExecutionPanel — FAILED simulator', () => {
  it('renders the FAILED attempt and does not surface a network error banner', async () => {
    const user = userEvent.setup();
    mockedExecute.mockResolvedValueOnce(failedPayload);
    render(<ActionExecutionPanel incidentId="inc_x" />);
    await user.click(
      screen.getByRole('button', { name: /execute action/i }),
    );

    expect(await screen.findByText('act_failed_001')).toBeInTheDocument();
    // FAILED status surfaces multiple times (attempt + simulation).
    const failedHits = await screen.findAllByText('FAILED');
    expect(failedHits.length).toBeGreaterThanOrEqual(2);
    // Simulator reason code surfaces.
    expect(screen.getByText('EXPEDITE_UNAVAILABLE')).toBeInTheDocument();
    // FAILED note explains the attempt is recorded as audit evidence
    // (the panel header copy also mentions "audit evidence", so >= 1).
    const auditEvidenceHits = screen.getAllByText(/audit evidence/i);
    expect(auditEvidenceHits.length).toBeGreaterThanOrEqual(1);
    // No `role="alert"` banner — FAILED is not a network error.
    expect(screen.queryByRole('alert')).toBeNull();
    // No outcome candidate JSON for FAILED simulations.
    expect(
      screen.getByText(/No outcome candidate/i),
    ).toBeInTheDocument();
  });

  it('still triggers onActionExecuted (FAILED is operational evidence)', async () => {
    const user = userEvent.setup();
    mockedExecute.mockResolvedValueOnce(failedPayload);
    const onExec = vi.fn();
    render(
      <ActionExecutionPanel
        incidentId="inc_x"
        onActionExecuted={onExec}
      />,
    );
    await user.click(
      screen.getByRole('button', { name: /execute action/i }),
    );
    await waitFor(() => expect(onExec).toHaveBeenCalledTimes(1));
  });
});

/* ------------------------------------------------------------ *
 * 6. 409 error surfaces the backend reason code                *
 * ------------------------------------------------------------ */

describe('ActionExecutionPanel — error states', () => {
  it('surfaces a 409 backend reason code in the error banner', async () => {
    const user = userEvent.setup();
    mockedExecute.mockRejectedValueOnce(
      new OpsApiError(
        'http',
        '/ops/incidents/inc_x/execute-action',
        'POLICY_DECISION_REQUIRED',
        { status: 409, detail: 'POLICY_DECISION_REQUIRED' },
      ),
    );
    render(<ActionExecutionPanel incidentId="inc_x" />);
    await user.click(
      screen.getByRole('button', { name: /execute action/i }),
    );

    const alert = await screen.findByRole('alert');
    expect(alert).toHaveTextContent(/409/);
    expect(alert).toHaveTextContent('POLICY_DECISION_REQUIRED');
  });

  it('surfaces 401 with the demo-identity hint', async () => {
    const user = userEvent.setup();
    mockedExecute.mockRejectedValueOnce(
      new OpsApiError(
        'http',
        '/ops/incidents/inc_x/execute-action',
        'X-Demo-User-Email header is required',
        {
          status: 401,
          detail: 'X-Demo-User-Email header is required',
        },
      ),
    );
    render(<ActionExecutionPanel incidentId="inc_x" />);
    await user.click(
      screen.getByRole('button', { name: /execute action/i }),
    );
    expect(await screen.findByRole('alert')).toHaveTextContent(/401/);
  });

  it('does not call onActionExecuted on error', async () => {
    const user = userEvent.setup();
    mockedExecute.mockRejectedValueOnce(
      new OpsApiError(
        'http',
        '/ops/incidents/inc_x/execute-action',
        'incident not found',
        { status: 404, detail: 'incident not found' },
      ),
    );
    const onExec = vi.fn();
    render(
      <ActionExecutionPanel
        incidentId="inc_x"
        onActionExecuted={onExec}
      />,
    );
    await user.click(
      screen.getByRole('button', { name: /execute action/i }),
    );
    expect(await screen.findByRole('alert')).toBeInTheDocument();
    expect(onExec).not.toHaveBeenCalled();
  });
});

/* ------------------------------------------------------------ *
 * 7. No request body invented                                  *
 * ------------------------------------------------------------ */

describe('ActionExecutionPanel — call shape', () => {
  it('passes only the incidentId (no request body invented)', async () => {
    const user = userEvent.setup();
    mockedExecute.mockResolvedValueOnce(successPayload);
    render(<ActionExecutionPanel incidentId="inc_specific" />);
    await user.click(
      screen.getByRole('button', { name: /execute action/i }),
    );
    await waitFor(() =>
      expect(mockedExecute).toHaveBeenCalledTimes(1),
    );
    // `executeAction(incidentId)` — exactly one positional arg.
    expect(mockedExecute.mock.calls[0]).toEqual(['inc_specific']);
  });
});

/* ------------------------------------------------------------ *
 * 8. Idle hint + post-error idempotency                        *
 * ------------------------------------------------------------ */

describe('ActionExecutionPanel — idle / state transitions', () => {
  it('shows an idle hint before any attempt', () => {
    render(<ActionExecutionPanel incidentId="inc_x" />);
    expect(
      screen.getByText(/No action has been executed yet/i),
    ).toBeInTheDocument();
  });
});
