import { describe, expect, it, vi, beforeEach } from 'vitest';
import { render, screen } from '@testing-library/react';

import { IncidentQueue } from '@/components/IncidentQueue';
import { fetchIncidents } from '@/lib/opsApi';
import type { IncidentListResponse, IncidentRead } from '@/lib/opsSchemas';

vi.mock('@/lib/opsApi', async (importOriginal) => {
  const actual = await importOriginal<typeof import('@/lib/opsApi')>();
  return {
    ...actual,
    fetchIncidents: vi.fn(),
  };
});

const mockedFetch = vi.mocked(fetchIncidents);

function inc(overrides: Partial<IncidentRead>): IncidentRead {
  return {
    id: 'inc_default',
    organization_id: 'org_demo',
    network_id: null,
    title: 'Default title',
    incident_type: 'stockout',
    severity: 'MEDIUM',
    status: 'OPEN',
    created_at: '2026-05-01T00:00:00Z',
    updated_at: '2026-05-01T00:00:00Z',
    sla_deadline_at: null,
    ...overrides,
  };
}

const loaded: IncidentListResponse = {
  count: 1,
  items: [
    inc({
      id: 'inc_42',
      title: 'SKU-A stockout in EU-WEST',
      severity: 'HIGH',
      status: 'WAITING_HUMAN',
    }),
  ],
};

beforeEach(() => {
  mockedFetch.mockReset();
});

describe('IncidentQueue', () => {
  it('renders the loaded incident title and a real /incidents/{id} link', async () => {
    mockedFetch.mockResolvedValueOnce(loaded);
    render(<IncidentQueue />);

    expect(
      await screen.findByText('SKU-A stockout in EU-WEST'),
    ).toBeInTheDocument();
    const link = screen.getByRole('link', { name: /open/i }) as HTMLAnchorElement;
    expect(link.getAttribute('href')).toBe('/incidents/inc_42');
  });

  it('renders the error state when the API rejects', async () => {
    const { OpsApiError } = await import('@/lib/opsApi');
    mockedFetch.mockRejectedValueOnce(
      new OpsApiError(
        'network',
        '/ops/incidents',
        'network failure calling /ops/incidents',
      ),
    );
    render(<IncidentQueue />);

    const alert = await screen.findByRole('alert');
    expect(alert).toHaveTextContent(/Could not load incidents/i);
    expect(alert).toHaveTextContent(/network/);
  });

  it('renders the empty state when backend returns no rows', async () => {
    mockedFetch.mockResolvedValueOnce({ items: [], count: 0 });
    render(<IncidentQueue />);

    expect(
      await screen.findByText(/No incidents in the Operations DB yet/i),
    ).toBeInTheDocument();
  });
});
