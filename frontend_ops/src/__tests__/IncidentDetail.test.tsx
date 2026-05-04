/**
 * Integration smoke test for `IncidentDetail`.
 *
 * Verifies that the M5.7.2 `ActionExecutionPanel` is mounted inside
 * the loaded incident-detail workspace, alongside the existing
 * `RunRecommendationPanel` and `HumanDecisionPanel`. Read /
 * audit-timeline behaviour is locked by their own test files; this
 * suite only proves the panel composition.
 */

import { describe, expect, it, vi, beforeEach } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';

import { IncidentDetail } from '@/components/IncidentDetail';
import { fetchIncidentAudit, fetchIncidentDetail } from '@/lib/opsApi';
import type {
  AuditTimelineResponse,
  IncidentDetailResponse,
} from '@/lib/opsSchemas';

vi.mock('@/lib/opsApi', async (importOriginal) => {
  const actual = await importOriginal<typeof import('@/lib/opsApi')>();
  return {
    ...actual,
    fetchIncidentDetail: vi.fn(),
    fetchIncidentAudit: vi.fn(),
  };
});

const mockedFetchDetail = vi.mocked(fetchIncidentDetail);
const mockedFetchAudit = vi.mocked(fetchIncidentAudit);

const detail: IncidentDetailResponse = {
  incident: {
    id: 'inc_42',
    organization_id: 'org_demo',
    network_id: null,
    title: 'Stockout SKU-A',
    incident_type: 'stockout',
    severity: 'MEDIUM',
    status: 'WAITING_HUMAN',
    created_at: '2026-05-01T00:00:00Z',
    updated_at: '2026-05-01T00:00:00Z',
    sla_deadline_at: null,
  },
  events: [],
};

const auditEmpty: AuditTimelineResponse = { items: [], count: 0 };

beforeEach(() => {
  mockedFetchDetail.mockReset();
  mockedFetchAudit.mockReset();
  mockedFetchDetail.mockResolvedValue(detail);
  mockedFetchAudit.mockResolvedValue(auditEmpty);
});

describe('IncidentDetail composition (M5.7.2 + M5.7.3)', () => {
  it('renders the M5.7.2 ActionExecutionPanel and M5.7.3 RecordOutcomePanel alongside the existing write panels', async () => {
    render(<IncidentDetail incidentId="inc_42" />);

    // Existing panels still mounted.
    await waitFor(() =>
      expect(
        screen.getByRole('button', { name: /run recommendation/i }),
      ).toBeInTheDocument(),
    );
    expect(
      screen.getByRole('button', { name: /sign decision/i }),
    ).toBeInTheDocument();
    // M5.7.2 — execute-action panel mounted.
    expect(
      screen.getByRole('button', { name: /execute action/i }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole('region', { name: /action execution/i }),
    ).toBeInTheDocument();
    // M5.7.3 — record-outcome panel mounted.
    expect(
      screen.getByRole('button', { name: /record outcome/i }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole('region', { name: /record observed outcome/i }),
    ).toBeInTheDocument();
  });

  it('does not yet render close / resolve controls', async () => {
    render(<IncidentDetail incidentId="inc_42" />);
    await waitFor(() =>
      expect(
        screen.getByRole('button', { name: /execute action/i }),
      ).toBeInTheDocument(),
    );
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
