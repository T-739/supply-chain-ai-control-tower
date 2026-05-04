import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';

import { CloseIncidentPanel } from '@/components/CloseIncidentPanel';
import { OpsApiError, transitionIncidentStatus } from '@/lib/opsApi';
import type {
  IncidentRead,
  IncidentStatusTransitionResponse,
} from '@/lib/opsSchemas';

vi.mock('@/lib/opsApi', async (importOriginal) => {
  const actual = await importOriginal<typeof import('@/lib/opsApi')>();
  return {
    ...actual,
    transitionIncidentStatus: vi.fn(),
  };
});

const mockedTransition = vi.mocked(transitionIncidentStatus);

beforeEach(() => {
  mockedTransition.mockReset();
});

afterEach(() => {
  vi.restoreAllMocks();
});

const incidentResolved: IncidentRead = {
  id: 'inc_x',
  organization_id: 'org_demo',
  network_id: null,
  title: 'Stockout SKU-A',
  incident_type: 'stockout',
  severity: 'MEDIUM',
  status: 'RESOLVED',
  created_at: '2026-05-01T00:00:00Z',
  updated_at: '2026-05-04T12:00:00Z',
  sla_deadline_at: null,
};

const successPayload: IncidentStatusTransitionResponse = {
  incident: incidentResolved,
  audit_log_id: 'aud_close_001',
};

/* ------------------------------------------------------------ *
 * 1-2. Rendering + current status                              *
 * ------------------------------------------------------------ */

describe('CloseIncidentPanel — rendering', () => {
  it('renders the M5.6 lifecycle-guard / not-OracleTruth / no-LLM honesty copy', () => {
    const { container } = render(
      <CloseIncidentPanel
        incidentId="inc_x"
        currentStatus="ACTION_SUBMITTED"
      />,
    );
    const text = container.textContent ?? '';
    expect(text).toMatch(/M5\.6 lifecycle guard/i);
    expect(text).toMatch(/action attempt \+ observed outcome/i);
    expect(text).toMatch(/incident\.status\.transitioned/);
    expect(text).toMatch(/No live LLM call/);
    expect(text).toMatch(/data\/cases/);
    expect(text).toMatch(/not OracleTruth/i);
  });

  it('shows the current status badge', () => {
    render(
      <CloseIncidentPanel
        incidentId="inc_x"
        currentStatus="ACTION_SUBMITTED"
      />,
    );
    expect(screen.getByText('ACTION_SUBMITTED')).toBeInTheDocument();
    expect(
      screen.getByText(/Current status:/i),
    ).toBeInTheDocument();
  });

  it('renders an enabled "Resolve incident" button for non-terminal statuses', () => {
    render(
      <CloseIncidentPanel
        incidentId="inc_x"
        currentStatus="ACTION_SUBMITTED"
      />,
    );
    const button = screen.getByRole('button', { name: /resolve incident/i });
    expect(button).toBeInTheDocument();
    expect(button).toBeEnabled();
  });

  it('does not render record-outcome form fields', () => {
    render(
      <CloseIncidentPanel
        incidentId="inc_x"
        currentStatus="ACTION_SUBMITTED"
      />,
    );
    expect(screen.queryByLabelText(/cost_actual/i)).toBeNull();
    expect(screen.queryByLabelText(/sla_preserved/i)).toBeNull();
    expect(screen.queryByLabelText(/delay_hours/i)).toBeNull();
    expect(screen.queryByLabelText(/outcome_status/i)).toBeNull();
  });

  it('does not render execute-action controls', () => {
    render(
      <CloseIncidentPanel
        incidentId="inc_x"
        currentStatus="ACTION_SUBMITTED"
      />,
    );
    expect(
      screen.queryByRole('button', { name: /execute action/i }),
    ).toBeNull();
  });
});

/* ------------------------------------------------------------ *
 * 3-5. Submit serialisation                                    *
 * ------------------------------------------------------------ */

describe('CloseIncidentPanel — submit', () => {
  it('calls transitionIncidentStatus(incidentId, { target_status: "RESOLVED" }) without a reason when blank', async () => {
    mockedTransition.mockResolvedValueOnce(successPayload);
    const user = userEvent.setup();
    render(
      <CloseIncidentPanel
        incidentId="inc_x"
        currentStatus="ACTION_SUBMITTED"
      />,
    );
    await user.click(
      screen.getByRole('button', { name: /resolve incident/i }),
    );
    await waitFor(() =>
      expect(mockedTransition).toHaveBeenCalledTimes(1),
    );
    // Empty reason is OMITTED — matches the existing
    // `human-decision` "drop empty optional" pattern.
    expect(mockedTransition.mock.calls[0]).toEqual([
      'inc_x',
      { target_status: 'RESOLVED' },
    ]);
  });

  it('includes reason in the request body when entered', async () => {
    mockedTransition.mockResolvedValueOnce(successPayload);
    const user = userEvent.setup();
    render(
      <CloseIncidentPanel
        incidentId="inc_x"
        currentStatus="ACTION_SUBMITTED"
      />,
    );
    const textarea = screen.getByRole('textbox', { name: /reason/i });
    await user.type(textarea, 'all evidence captured');
    await user.click(
      screen.getByRole('button', { name: /resolve incident/i }),
    );
    await waitFor(() =>
      expect(mockedTransition).toHaveBeenCalledTimes(1),
    );
    expect(mockedTransition.mock.calls[0]).toEqual([
      'inc_x',
      {
        target_status: 'RESOLVED',
        reason: 'all evidence captured',
      },
    ]);
  });

  it('omits reason when only whitespace was typed', async () => {
    mockedTransition.mockResolvedValueOnce(successPayload);
    const user = userEvent.setup();
    render(
      <CloseIncidentPanel
        incidentId="inc_x"
        currentStatus="ACTION_SUBMITTED"
      />,
    );
    const textarea = screen.getByRole('textbox', { name: /reason/i });
    await user.type(textarea, '   ');
    await user.click(
      screen.getByRole('button', { name: /resolve incident/i }),
    );
    await waitFor(() =>
      expect(mockedTransition).toHaveBeenCalledTimes(1),
    );
    expect(mockedTransition.mock.calls[0]).toEqual([
      'inc_x',
      { target_status: 'RESOLVED' },
    ]);
  });

  it('passes the incidentId path arg, not the response incident id', async () => {
    mockedTransition.mockResolvedValueOnce(successPayload);
    const user = userEvent.setup();
    render(
      <CloseIncidentPanel
        incidentId="inc_specific_42"
        currentStatus="ACTION_SUBMITTED"
      />,
    );
    await user.click(
      screen.getByRole('button', { name: /resolve incident/i }),
    );
    await waitFor(() =>
      expect(mockedTransition).toHaveBeenCalledTimes(1),
    );
    expect(mockedTransition.mock.calls[0][0]).toBe('inc_specific_42');
  });
});

/* ------------------------------------------------------------ *
 * 6. Loading state                                             *
 * ------------------------------------------------------------ */

describe('CloseIncidentPanel — loading state', () => {
  it('disables the submit button while the request is in flight', async () => {
    let resolveFn: (v: IncidentStatusTransitionResponse) => void = () => {};
    mockedTransition.mockImplementationOnce(
      () =>
        new Promise<IncidentStatusTransitionResponse>((resolve) => {
          resolveFn = resolve;
        }),
    );
    render(
      <CloseIncidentPanel
        incidentId="inc_x"
        currentStatus="ACTION_SUBMITTED"
      />,
    );
    fireEvent.click(
      screen.getByRole('button', { name: /resolve incident/i }),
    );
    await waitFor(() => {
      expect(
        screen.getByRole('button', { name: /resolving incident/i }),
      ).toBeDisabled();
    });
    resolveFn(successPayload);
    await waitFor(() => {
      // The form is gone (replaced by the success notice) once
      // the response lands; assert by querying for the success
      // notice instead of the button label.
      expect(screen.getByText(/Incident transitioned/i)).toBeInTheDocument();
    });
  });
});

/* ------------------------------------------------------------ *
 * 7-8. Successful response renders + audit-refresh callback    *
 * ------------------------------------------------------------ */

describe('CloseIncidentPanel — success', () => {
  it('renders incident id, post-transition status, updated_at, audit_log_id, and the audit event constant', async () => {
    mockedTransition.mockResolvedValueOnce(successPayload);
    const user = userEvent.setup();
    render(
      <CloseIncidentPanel
        incidentId="inc_x"
        currentStatus="ACTION_SUBMITTED"
      />,
    );
    await user.click(
      screen.getByRole('button', { name: /resolve incident/i }),
    );

    expect(await screen.findByText('inc_x')).toBeInTheDocument();
    // Post-transition status from the response (RESOLVED).
    const resolvedHits = await screen.findAllByText('RESOLVED');
    expect(resolvedHits.length).toBeGreaterThanOrEqual(1);
    expect(screen.getByText('2026-05-04T12:00:00Z')).toBeInTheDocument();
    expect(screen.getByText('aud_close_001')).toBeInTheDocument();
    // The audit event name constant is surfaced for cross-check
    // (the panel header copy also mentions it, so >= 1).
    expect(
      screen.getAllByText('incident.status.transitioned').length,
    ).toBeGreaterThanOrEqual(1);
    // Honesty copy: header is not refetched by IncidentDetail.
    expect(
      screen.getByText(/reload the page to see the new status/i),
    ).toBeInTheDocument();
  });

  it('triggers onIncidentResolved exactly once on success', async () => {
    mockedTransition.mockResolvedValueOnce(successPayload);
    const onResolved = vi.fn();
    const user = userEvent.setup();
    render(
      <CloseIncidentPanel
        incidentId="inc_x"
        currentStatus="ACTION_SUBMITTED"
        onIncidentResolved={onResolved}
      />,
    );
    await user.click(
      screen.getByRole('button', { name: /resolve incident/i }),
    );
    await waitFor(() => expect(onResolved).toHaveBeenCalledTimes(1));
  });
});

/* ------------------------------------------------------------ *
 * 9-10. Lifecycle-guard 409 reason codes                       *
 * ------------------------------------------------------------ */

describe('CloseIncidentPanel — error states', () => {
  it('surfaces 409 CLOSE_INCIDENT_REQUIRES_ACTION_ATTEMPT clearly', async () => {
    mockedTransition.mockRejectedValueOnce(
      new OpsApiError(
        'http',
        '/ops/incidents/inc_x/status-transition',
        'CLOSE_INCIDENT_REQUIRES_ACTION_ATTEMPT',
        {
          status: 409,
          detail: 'CLOSE_INCIDENT_REQUIRES_ACTION_ATTEMPT',
        },
      ),
    );
    const user = userEvent.setup();
    render(
      <CloseIncidentPanel
        incidentId="inc_x"
        currentStatus="ACTION_SUBMITTED"
      />,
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
  });

  it('surfaces 409 CLOSE_INCIDENT_REQUIRES_OBSERVED_OUTCOME clearly', async () => {
    mockedTransition.mockRejectedValueOnce(
      new OpsApiError(
        'http',
        '/ops/incidents/inc_x/status-transition',
        'CLOSE_INCIDENT_REQUIRES_OBSERVED_OUTCOME',
        {
          status: 409,
          detail: 'CLOSE_INCIDENT_REQUIRES_OBSERVED_OUTCOME',
        },
      ),
    );
    const user = userEvent.setup();
    render(
      <CloseIncidentPanel
        incidentId="inc_x"
        currentStatus="ACTION_SUBMITTED"
      />,
    );
    await user.click(
      screen.getByRole('button', { name: /resolve incident/i }),
    );
    const alert = await screen.findByRole('alert');
    expect(alert).toHaveTextContent(/409/);
    expect(alert).toHaveTextContent(
      'CLOSE_INCIDENT_REQUIRES_OBSERVED_OUTCOME',
    );
    expect(alert).toHaveTextContent(/record the outcome first/i);
  });

  it('surfaces other 409 graph errors with the raw backend detail', async () => {
    mockedTransition.mockRejectedValueOnce(
      new OpsApiError(
        'http',
        '/ops/incidents/inc_x/status-transition',
        "transition 'OPEN' -> 'RESOLVED' is not allowed",
        {
          status: 409,
          detail: "transition 'OPEN' -> 'RESOLVED' is not allowed",
        },
      ),
    );
    const user = userEvent.setup();
    render(
      <CloseIncidentPanel
        incidentId="inc_x"
        currentStatus="OPEN"
      />,
    );
    await user.click(
      screen.getByRole('button', { name: /resolve incident/i }),
    );
    expect(await screen.findByRole('alert')).toHaveTextContent(
      /not allowed/i,
    );
  });

  it('does not call onIncidentResolved on error', async () => {
    mockedTransition.mockRejectedValueOnce(
      new OpsApiError(
        'http',
        '/ops/incidents/inc_x/status-transition',
        'incident not found',
        { status: 404, detail: 'incident not found' },
      ),
    );
    const onResolved = vi.fn();
    const user = userEvent.setup();
    render(
      <CloseIncidentPanel
        incidentId="inc_x"
        currentStatus="ACTION_SUBMITTED"
        onIncidentResolved={onResolved}
      />,
    );
    await user.click(
      screen.getByRole('button', { name: /resolve incident/i }),
    );
    expect(await screen.findByRole('alert')).toBeInTheDocument();
    expect(onResolved).not.toHaveBeenCalled();
  });
});

/* ------------------------------------------------------------ *
 * 11-12. Already-terminal disables submit                      *
 * ------------------------------------------------------------ */

describe('CloseIncidentPanel — already-terminal statuses', () => {
  it('hides the submit form and explains when status is RESOLVED', () => {
    render(
      <CloseIncidentPanel
        incidentId="inc_x"
        currentStatus="RESOLVED"
      />,
    );
    expect(
      screen.queryByRole('button', { name: /resolve incident/i }),
    ).toBeNull();
    expect(
      screen.getByText(/already RESOLVED/i),
    ).toBeInTheDocument();
    expect(
      screen.getByText(/same-status no-op/i),
    ).toBeInTheDocument();
  });

  it('hides the submit form and explains when status is CLOSED', () => {
    render(
      <CloseIncidentPanel
        incidentId="inc_x"
        currentStatus="CLOSED"
      />,
    );
    expect(
      screen.queryByRole('button', { name: /resolve incident/i }),
    ).toBeNull();
    expect(
      screen.getByText(/already CLOSED/i),
    ).toBeInTheDocument();
    expect(
      screen.getByText(/no further status transition/i),
    ).toBeInTheDocument();
  });

  it('does not call transitionIncidentStatus when already terminal', () => {
    render(
      <CloseIncidentPanel
        incidentId="inc_x"
        currentStatus="RESOLVED"
      />,
    );
    expect(mockedTransition).not.toHaveBeenCalled();
  });
});
