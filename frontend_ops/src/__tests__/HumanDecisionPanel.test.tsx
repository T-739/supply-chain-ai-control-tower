import { describe, expect, it, vi, beforeEach } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';

import { HumanDecisionPanel } from '@/components/HumanDecisionPanel';
import { postHumanDecision } from '@/lib/opsApi';
import type { HumanDecisionCreateResponse } from '@/lib/opsSchemas';

vi.mock('@/lib/opsApi', async (importOriginal) => {
  const actual = await importOriginal<typeof import('@/lib/opsApi')>();
  return {
    ...actual,
    postHumanDecision: vi.fn(),
  };
});

const mockedPost = vi.mocked(postHumanDecision);

const successPayload: HumanDecisionCreateResponse = {
  human_decision: {
    id: 'hdec_test_001',
    incident_id: 'inc_x',
    user_id: 'user_ops_manager',
    role: 'OPS_MANAGER',
    decision_type: 'APPROVE',
    selected_action_type: null,
    rationale: null,
    signed_at: '2026-05-03T07:30:00Z',
  },
  audit_log_id: 'aud_test_001',
};

beforeEach(() => {
  mockedPost.mockReset();
});

describe('HumanDecisionPanel', () => {
  it('renders all four backend decision types as radios', () => {
    render(<HumanDecisionPanel incidentId="inc_x" />);
    for (const dt of ['APPROVE', 'REJECT', 'OVERRIDE', 'REQUEST_MORE_INFO']) {
      expect(screen.getByLabelText(dt)).toBeInTheDocument();
    }
  });

  it('refuses to call the API when REJECT has no rationale', async () => {
    const user = userEvent.setup();
    render(<HumanDecisionPanel incidentId="inc_x" />);

    await user.click(screen.getByLabelText('REJECT'));
    await user.click(screen.getByRole('button', { name: /sign decision/i }));

    expect(mockedPost).not.toHaveBeenCalled();
    expect(
      await screen.findByRole('alert'),
    ).toHaveTextContent(/REJECT decisions require a non-empty rationale/);
  });

  it('on a successful APPROVE submit, calls postHumanDecision and onDecisionSigned', async () => {
    const user = userEvent.setup();
    mockedPost.mockResolvedValueOnce(successPayload);
    const onSigned = vi.fn();

    render(
      <HumanDecisionPanel incidentId="inc_x" onDecisionSigned={onSigned} />,
    );

    await user.click(screen.getByRole('button', { name: /sign decision/i }));

    await waitFor(() =>
      expect(mockedPost).toHaveBeenCalledWith('inc_x', {
        decision_type: 'APPROVE',
      }),
    );
    expect(onSigned).toHaveBeenCalledTimes(1);
    expect(await screen.findByRole('status')).toHaveTextContent(
      /Signed APPROVE/,
    );
  });

  it('renders a backend 409 detail message verbatim', async () => {
    const user = userEvent.setup();
    const { OpsApiError } = await import('@/lib/opsApi');
    mockedPost.mockRejectedValueOnce(
      new OpsApiError(
        'http',
        '/ops/incidents/inc_x/human-decision',
        'REJECT decisions require a non-empty rationale',
        { status: 409, detail: 'REJECT decisions require a non-empty rationale' },
      ),
    );

    render(<HumanDecisionPanel incidentId="inc_x" />);

    await user.click(screen.getByLabelText('REJECT'));
    // Provide a rationale so the client-side guard does not preempt.
    await user.type(screen.getByRole('textbox'), 'because policy says so');
    await user.click(screen.getByRole('button', { name: /sign decision/i }));

    expect(
      await screen.findByRole('alert'),
    ).toHaveTextContent(/409/);
  });
});
