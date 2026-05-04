import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';

import { RecordOutcomePanel } from '@/components/RecordOutcomePanel';
import { OpsApiError, recordOutcome } from '@/lib/opsApi';
import type { RecordOutcomeResponse } from '@/lib/opsSchemas';

vi.mock('@/lib/opsApi', async (importOriginal) => {
  const actual = await importOriginal<typeof import('@/lib/opsApi')>();
  return {
    ...actual,
    recordOutcome: vi.fn(),
  };
});

const mockedRecord = vi.mocked(recordOutcome);

beforeEach(() => {
  mockedRecord.mockReset();
});

afterEach(() => {
  vi.restoreAllMocks();
});

const successPayload: RecordOutcomeResponse = {
  observed_outcome: {
    id: 'out_demo_001',
    incident_id: 'inc_x',
    action_attempt_id: 'act_demo_001',
    cost_actual: 100,
    sla_preserved: true,
    delay_hours: 4,
    customer_impact: 'transferred_fulfilment',
    outcome_status: 'RESOLVED',
    recorded_at: '2026-05-04T12:00:00Z',
  },
  audit_event_name: 'outcome.observed.recorded',
  audit_log_id: 'aud_demo_001',
};

/**
 * Helper: fill the form with a valid payload. Returns the
 * `userEvent` helper so the caller can chain a click.
 */
async function fillValidForm(opts?: {
  actionAttemptId?: string;
  costActual?: string;
  slaPreserved?: 'true' | 'false';
  delayHours?: string;
  customerImpact?: string;
  outcomeStatus?: string;
}) {
  const user = userEvent.setup();
  await user.type(
    screen.getByRole('textbox', { name: /action_attempt_id/i }),
    opts?.actionAttemptId ?? 'act_demo_001',
  );
  await user.type(
    screen.getByRole('spinbutton', { name: /cost_actual/i }),
    opts?.costActual ?? '100',
  );
  if (opts?.slaPreserved === 'false') {
    await user.selectOptions(
      screen.getByRole('combobox', { name: /sla_preserved/i }),
      'false',
    );
  }
  await user.type(
    screen.getByRole('spinbutton', { name: /delay_hours/i }),
    opts?.delayHours ?? '4',
  );
  await user.type(
    screen.getByRole('combobox', { name: /outcome_status/i }),
    opts?.outcomeStatus ?? 'RESOLVED',
  );
  if (opts?.customerImpact !== undefined) {
    await user.type(
      screen.getByRole('textbox', { name: /customer_impact/i }),
      opts.customerImpact,
    );
  }
  return user;
}

/* ------------------------------------------------------------ *
 * 1. Panel renders explanatory text and form fields            *
 * ------------------------------------------------------------ */

describe('RecordOutcomePanel — rendering', () => {
  it('renders the operational-evidence / not-OracleTruth / no-LLM honesty copy', () => {
    const { container } = render(
      <RecordOutcomePanel incidentId="inc_x" />,
    );
    const text = container.textContent ?? '';
    expect(text).toMatch(/operational evidence/i);
    expect(text).toMatch(/OracleTruth/);
    expect(text).toMatch(/data\/cases/);
    expect(text).toMatch(/No live LLM call/);
    expect(text).toMatch(/does\s+not\s+close/i);
    expect(text).toMatch(/M5\.6/);
    expect(text).toMatch(/one outcome per action attempt/i);
  });

  it('renders all required form fields', () => {
    render(<RecordOutcomePanel incidentId="inc_x" />);
    expect(
      screen.getByRole('textbox', { name: /action_attempt_id/i }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole('spinbutton', { name: /cost_actual/i }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole('combobox', { name: /sla_preserved/i }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole('spinbutton', { name: /delay_hours/i }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole('combobox', { name: /outcome_status/i }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole('textbox', { name: /customer_impact/i }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole('button', { name: /record outcome/i }),
    ).toBeInTheDocument();
  });

  it('does not render close / resolve controls', () => {
    render(<RecordOutcomePanel incidentId="inc_x" />);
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

  it('does not render execute-action controls', () => {
    render(<RecordOutcomePanel incidentId="inc_x" />);
    expect(
      screen.queryByRole('button', { name: /execute action/i }),
    ).toBeNull();
  });
});

/* ------------------------------------------------------------ *
 * 2-4. Submit + serialisation                                  *
 * ------------------------------------------------------------ */

describe('RecordOutcomePanel — submit serialisation', () => {
  it('calls recordOutcome(incidentId, request) on a valid submit', async () => {
    mockedRecord.mockResolvedValueOnce(successPayload);
    render(<RecordOutcomePanel incidentId="inc_x" />);
    const user = await fillValidForm();
    await user.click(
      screen.getByRole('button', { name: /record outcome/i }),
    );

    await waitFor(() => expect(mockedRecord).toHaveBeenCalledTimes(1));
    expect(mockedRecord.mock.calls[0]).toEqual([
      'inc_x',
      {
        action_attempt_id: 'act_demo_001',
        cost_actual: 100,
        sla_preserved: true,
        delay_hours: 4,
        outcome_status: 'RESOLVED',
      },
    ]);
  });

  it('serialises cost_actual and delay_hours as numbers', async () => {
    mockedRecord.mockResolvedValueOnce(successPayload);
    render(<RecordOutcomePanel incidentId="inc_x" />);
    const user = await fillValidForm({
      costActual: '12.5',
      delayHours: '0.25',
    });
    await user.click(
      screen.getByRole('button', { name: /record outcome/i }),
    );
    await waitFor(() => expect(mockedRecord).toHaveBeenCalledTimes(1));
    const [, payload] = mockedRecord.mock.calls[0];
    expect(payload.cost_actual).toBe(12.5);
    expect(payload.delay_hours).toBe(0.25);
    expect(typeof payload.cost_actual).toBe('number');
    expect(typeof payload.delay_hours).toBe('number');
  });

  it('serialises sla_preserved=false correctly', async () => {
    mockedRecord.mockResolvedValueOnce(successPayload);
    render(<RecordOutcomePanel incidentId="inc_x" />);
    const user = await fillValidForm({ slaPreserved: 'false' });
    await user.click(
      screen.getByRole('button', { name: /record outcome/i }),
    );
    await waitFor(() => expect(mockedRecord).toHaveBeenCalledTimes(1));
    const [, payload] = mockedRecord.mock.calls[0];
    expect(payload.sla_preserved).toBe(false);
  });

  it('includes customer_impact when provided', async () => {
    mockedRecord.mockResolvedValueOnce(successPayload);
    render(<RecordOutcomePanel incidentId="inc_x" />);
    const user = await fillValidForm({
      customerImpact: 'transferred_fulfilment',
    });
    await user.click(
      screen.getByRole('button', { name: /record outcome/i }),
    );
    await waitFor(() => expect(mockedRecord).toHaveBeenCalledTimes(1));
    const [, payload] = mockedRecord.mock.calls[0];
    expect(payload.customer_impact).toBe('transferred_fulfilment');
  });

  it('omits customer_impact when blank', async () => {
    mockedRecord.mockResolvedValueOnce(successPayload);
    render(<RecordOutcomePanel incidentId="inc_x" />);
    const user = await fillValidForm();
    await user.click(
      screen.getByRole('button', { name: /record outcome/i }),
    );
    await waitFor(() => expect(mockedRecord).toHaveBeenCalledTimes(1));
    const [, payload] = mockedRecord.mock.calls[0];
    expect('customer_impact' in payload).toBe(false);
  });
});

/* ------------------------------------------------------------ *
 * 5. Loading state                                             *
 * ------------------------------------------------------------ */

describe('RecordOutcomePanel — loading state', () => {
  it('disables the submit button while in flight', async () => {
    let resolveFn: (value: RecordOutcomeResponse) => void = () => {};
    mockedRecord.mockImplementationOnce(
      () =>
        new Promise<RecordOutcomeResponse>((resolve) => {
          resolveFn = resolve;
        }),
    );
    render(<RecordOutcomePanel incidentId="inc_x" />);
    const user = await fillValidForm();
    fireEvent.click(
      screen.getByRole('button', { name: /record outcome/i }),
    );
    await waitFor(() => {
      expect(
        screen.getByRole('button', { name: /recording outcome/i }),
      ).toBeDisabled();
    });
    resolveFn(successPayload);
    await waitFor(() => {
      expect(
        screen.getByRole('button', { name: /record outcome/i }),
      ).toBeEnabled();
    });
    // Touch `user` so eslint does not flag the unused variable
    // when this branch never enters; we keep the helper here so
    // future edits can chain .keyboard() if needed.
    expect(user).toBeTruthy();
  });
});

/* ------------------------------------------------------------ *
 * 6-9. Client-side validation blocks bad payloads              *
 * ------------------------------------------------------------ */

describe('RecordOutcomePanel — client-side validation', () => {
  it('blocks negative cost_actual without calling the API', async () => {
    render(<RecordOutcomePanel incidentId="inc_x" />);
    const user = await fillValidForm({ costActual: '-1' });
    await user.click(
      screen.getByRole('button', { name: /record outcome/i }),
    );
    expect(mockedRecord).not.toHaveBeenCalled();
    expect(await screen.findByRole('alert')).toHaveTextContent(
      /cost_actual/i,
    );
  });

  it('blocks negative delay_hours without calling the API', async () => {
    render(<RecordOutcomePanel incidentId="inc_x" />);
    const user = await fillValidForm({ delayHours: '-0.5' });
    await user.click(
      screen.getByRole('button', { name: /record outcome/i }),
    );
    expect(mockedRecord).not.toHaveBeenCalled();
    expect(await screen.findByRole('alert')).toHaveTextContent(
      /delay_hours/i,
    );
  });

  it('blocks a blank action_attempt_id without calling the API', async () => {
    render(<RecordOutcomePanel incidentId="inc_x" />);
    const user = userEvent.setup();
    await user.type(
      screen.getByRole('spinbutton', { name: /cost_actual/i }),
      '0',
    );
    await user.type(
      screen.getByRole('spinbutton', { name: /delay_hours/i }),
      '0',
    );
    await user.type(
      screen.getByRole('combobox', { name: /outcome_status/i }),
      'RESOLVED',
    );
    await user.click(
      screen.getByRole('button', { name: /record outcome/i }),
    );
    expect(mockedRecord).not.toHaveBeenCalled();
    expect(await screen.findByRole('alert')).toHaveTextContent(
      /action_attempt_id/i,
    );
  });

  it('blocks a blank outcome_status without calling the API', async () => {
    render(<RecordOutcomePanel incidentId="inc_x" />);
    const user = userEvent.setup();
    await user.type(
      screen.getByRole('textbox', { name: /action_attempt_id/i }),
      'act_demo_001',
    );
    await user.type(
      screen.getByRole('spinbutton', { name: /cost_actual/i }),
      '0',
    );
    await user.type(
      screen.getByRole('spinbutton', { name: /delay_hours/i }),
      '0',
    );
    await user.click(
      screen.getByRole('button', { name: /record outcome/i }),
    );
    expect(mockedRecord).not.toHaveBeenCalled();
    expect(await screen.findByRole('alert')).toHaveTextContent(
      /outcome_status/i,
    );
  });
});

/* ------------------------------------------------------------ *
 * 10-11. Successful response renders the full shape            *
 * ------------------------------------------------------------ */

describe('RecordOutcomePanel — success', () => {
  it('renders observed outcome id, action_attempt_id, numeric fields, status, audit fields', async () => {
    mockedRecord.mockResolvedValueOnce(successPayload);
    render(<RecordOutcomePanel incidentId="inc_x" />);
    const user = await fillValidForm();
    await user.click(
      screen.getByRole('button', { name: /record outcome/i }),
    );

    expect(await screen.findByText('out_demo_001')).toBeInTheDocument();
    expect(screen.getByText('act_demo_001')).toBeInTheDocument();
    expect(screen.getByText('100')).toBeInTheDocument();
    expect(screen.getByText('4')).toBeInTheDocument();
    expect(screen.getByText('RESOLVED')).toBeInTheDocument();
    expect(screen.getByText('outcome.observed.recorded')).toBeInTheDocument();
    expect(screen.getByText('aud_demo_001')).toBeInTheDocument();
    // The success notice mentions "operational evidence" (the
    // panel header copy also mentions it, so >= 1).
    expect(
      screen.getAllByText(/operational evidence/i).length,
    ).toBeGreaterThanOrEqual(1);
  });

  it('triggers onOutcomeRecorded exactly once on success', async () => {
    mockedRecord.mockResolvedValueOnce(successPayload);
    const onRecorded = vi.fn();
    render(
      <RecordOutcomePanel
        incidentId="inc_x"
        onOutcomeRecorded={onRecorded}
      />,
    );
    const user = await fillValidForm();
    await user.click(
      screen.getByRole('button', { name: /record outcome/i }),
    );
    await waitFor(() => expect(onRecorded).toHaveBeenCalledTimes(1));
  });

  it('does not surface OracleTruth as a generated field', async () => {
    mockedRecord.mockResolvedValueOnce(successPayload);
    render(<RecordOutcomePanel incidentId="inc_x" />);
    const user = await fillValidForm();
    await user.click(
      screen.getByRole('button', { name: /record outcome/i }),
    );
    const heading = await screen.findByText(/Observed outcome recorded/i);
    expect(heading).toBeInTheDocument();
    // The success block must not render a generated `oracle_truth_id` /
    // `case_id` / `evaluation_id` field. The boundary copy in the
    // header is allowed to *mention* OracleTruth ("not an
    // OracleTruth"); the generated dl must not have a dt for any
    // of these.
    const successBlock = heading.closest('div');
    expect(successBlock).toBeTruthy();
    const text = successBlock?.textContent ?? '';
    expect(text).not.toMatch(/oracle_truth_id/i);
    expect(text).not.toMatch(/case_id/i);
    expect(text).not.toMatch(/evaluation_id/i);
    expect(text).not.toMatch(/llm_call_log_id/i);
  });
});

/* ------------------------------------------------------------ *
 * 12-13. Error states                                          *
 * ------------------------------------------------------------ */

describe('RecordOutcomePanel — error states', () => {
  it('surfaces 409 OUTCOME_ALREADY_RECORDED in the error banner', async () => {
    mockedRecord.mockRejectedValueOnce(
      new OpsApiError(
        'http',
        '/ops/incidents/inc_x/record-outcome',
        'OUTCOME_ALREADY_RECORDED',
        { status: 409, detail: 'OUTCOME_ALREADY_RECORDED' },
      ),
    );
    render(<RecordOutcomePanel incidentId="inc_x" />);
    const user = await fillValidForm();
    await user.click(
      screen.getByRole('button', { name: /record outcome/i }),
    );
    const alert = await screen.findByRole('alert');
    expect(alert).toHaveTextContent(/409/);
    expect(alert).toHaveTextContent('OUTCOME_ALREADY_RECORDED');
  });

  it('surfaces 409 OUTCOME_ATTEMPT_NOT_TERMINAL in the error banner', async () => {
    mockedRecord.mockRejectedValueOnce(
      new OpsApiError(
        'http',
        '/ops/incidents/inc_x/record-outcome',
        'OUTCOME_ATTEMPT_NOT_TERMINAL',
        { status: 409, detail: 'OUTCOME_ATTEMPT_NOT_TERMINAL' },
      ),
    );
    render(<RecordOutcomePanel incidentId="inc_x" />);
    const user = await fillValidForm();
    await user.click(
      screen.getByRole('button', { name: /record outcome/i }),
    );
    const alert = await screen.findByRole('alert');
    expect(alert).toHaveTextContent('OUTCOME_ATTEMPT_NOT_TERMINAL');
    expect(alert).toHaveTextContent(/terminal/i);
  });

  it('surfaces 422 with a friendly schema-mismatch message', async () => {
    mockedRecord.mockRejectedValueOnce(
      new OpsApiError(
        'http',
        '/ops/incidents/inc_x/record-outcome',
        'request rejected',
        { status: 422 },
      ),
    );
    render(<RecordOutcomePanel incidentId="inc_x" />);
    const user = await fillValidForm();
    await user.click(
      screen.getByRole('button', { name: /record outcome/i }),
    );
    expect(await screen.findByRole('alert')).toHaveTextContent(/422/);
  });

  it('does not call onOutcomeRecorded on error', async () => {
    mockedRecord.mockRejectedValueOnce(
      new OpsApiError(
        'http',
        '/ops/incidents/inc_x/record-outcome',
        'incident not found',
        { status: 404, detail: 'incident not found' },
      ),
    );
    const onRecorded = vi.fn();
    render(
      <RecordOutcomePanel
        incidentId="inc_x"
        onOutcomeRecorded={onRecorded}
      />,
    );
    const user = await fillValidForm();
    await user.click(
      screen.getByRole('button', { name: /record outcome/i }),
    );
    expect(await screen.findByRole('alert')).toBeInTheDocument();
    expect(onRecorded).not.toHaveBeenCalled();
  });
});
