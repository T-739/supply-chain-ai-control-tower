import { describe, expect, it, vi, beforeEach } from 'vitest';
import { render, screen } from '@testing-library/react';

import { AuditTimeline } from '@/components/AuditTimeline';
import { fetchIncidentAudit } from '@/lib/opsApi';
import type { AuditTimelineResponse } from '@/lib/opsSchemas';

vi.mock('@/lib/opsApi', async (importOriginal) => {
  const actual = await importOriginal<typeof import('@/lib/opsApi')>();
  return {
    ...actual,
    fetchIncidentAudit: vi.fn(),
  };
});

const mockedFetch = vi.mocked(fetchIncidentAudit);

const loadedResponse: AuditTimelineResponse = {
  count: 1,
  items: [
    {
      id: 'aud_test_001',
      incident_id: 'inc_x',
      actor_type: 'USER',
      actor_id: 'user_ops_manager',
      event_name: 'incident.human_decision.signed',
      before_json: null,
      after_json: { decision_type: 'APPROVE' },
      created_at: '2026-05-03T07:30:00Z',
    },
  ],
};

beforeEach(() => {
  mockedFetch.mockReset();
});

describe('AuditTimeline', () => {
  it('renders an audit row using the human label and the actor id', async () => {
    mockedFetch.mockResolvedValueOnce(loadedResponse);
    render(<AuditTimeline incidentId="inc_x" />);

    expect(await screen.findByText('Human decision signed')).toBeInTheDocument();
    expect(screen.getByText(/USER · user_ops_manager/)).toBeInTheDocument();
    expect(screen.getByText('aud_test_001')).toBeInTheDocument();
    expect(screen.getByText(/1 audit row/)).toBeInTheDocument();
  });

  it('shows the empty state when the backend returns no rows', async () => {
    mockedFetch.mockResolvedValueOnce({ items: [], count: 0 });
    render(<AuditTimeline incidentId="inc_x" />);

    expect(
      await screen.findByText(/No audit rows recorded for this incident yet/i),
    ).toBeInTheDocument();
  });

  it('renders the error state when the API rejects', async () => {
    const { OpsApiError } = await import('@/lib/opsApi');
    mockedFetch.mockRejectedValueOnce(
      new OpsApiError(
        'http',
        '/ops/incidents/inc_x/audit',
        'incident inc_x does not exist',
        { status: 404, detail: 'incident inc_x does not exist' },
      ),
    );
    render(<AuditTimeline incidentId="inc_x" />);

    const alert = await screen.findByRole('alert');
    expect(alert).toHaveTextContent(/Could not load the audit timeline/i);
    expect(alert).toHaveTextContent('404');
  });
});
