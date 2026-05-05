/**
 * M7.7a — ExportBundlePanel UI tests.
 *
 * Mirrors the existing `CloseIncidentPanel.test.tsx` style:
 * mock the typed API client, render the panel under controlled
 * `currentStatus` values, then assert UI behavior.
 */

import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';

import { ExportBundlePanel } from '@/components/ExportBundlePanel';
import { OpsApiError, exportEvidenceBundle } from '@/lib/opsApi';
import type { ExportBundleResponse } from '@/lib/opsSchemas';

vi.mock('@/lib/opsApi', async (importOriginal) => {
  const actual = await importOriginal<typeof import('@/lib/opsApi')>();
  return {
    ...actual,
    exportEvidenceBundle: vi.fn(),
  };
});

const mockedExport = vi.mocked(exportEvidenceBundle);

beforeEach(() => {
  mockedExport.mockReset();
});

afterEach(() => {
  vi.restoreAllMocks();
  delete process.env.NEXT_PUBLIC_B5_BASE_URL;
});

const successPayload: ExportBundleResponse = {
  evidence_export: {
    id: 'ee_001',
    incident_id: 'inc_x',
    bundle_id: 'ops_export_inc_x_aaaaaaaaaaaa',
    export_status: 'SUCCEEDED',
    bundle_path: '/var/lib/exports/ops_export_inc_x_aaaaaaaaaaaa',
    created_at: '2026-05-04T12:00:00Z',
  },
  audit_event_name: 'evidence.exported',
  audit_log_id: 'aud_export_001',
};

/* ------------------------------------------------------------ *
 * 1. Rendering                                                 *
 * ------------------------------------------------------------ */

describe('ExportBundlePanel — rendering', () => {
  it('renders the no-LLM / not-OracleTruth honesty copy', () => {
    const { container } = render(
      <ExportBundlePanel
        incidentId="inc_x"
        currentStatus="RESOLVED"
      />,
    );
    const text = container.textContent ?? '';
    expect(text).toMatch(/Evidence export/);
    expect(text).toMatch(/evidence\.exported/);
    expect(text).toMatch(/RESOLVED \/ CLOSED/);
    expect(text).toMatch(/No live LLM call/);
    expect(text).toMatch(/not OracleTruth/i);
  });

  it('shows the current status badge', () => {
    render(
      <ExportBundlePanel
        incidentId="inc_x"
        currentStatus="RESOLVED"
      />,
    );
    expect(screen.getByText(/Current status:/i)).toBeInTheDocument();
    // The status value appears at least once in the panel.
    expect(screen.getAllByText('RESOLVED').length).toBeGreaterThanOrEqual(1);
  });

  it('does not render any free-form chat or prompt input', () => {
    render(
      <ExportBundlePanel
        incidentId="inc_x"
        currentStatus="RESOLVED"
      />,
    );
    expect(screen.queryByLabelText(/prompt/i)).toBeNull();
    expect(screen.queryByLabelText(/chat/i)).toBeNull();
    expect(screen.queryByLabelText(/message/i)).toBeNull();
    expect(screen.queryByRole('textbox')).toBeNull();
  });
});

/* ------------------------------------------------------------ *
 * 2. Status gating                                             *
 * ------------------------------------------------------------ */

describe('ExportBundlePanel — status gating', () => {
  for (const status of ['OPEN', 'WAITING_HUMAN', 'ACTION_SUBMITTED'] as const) {
    it(`hides the submit button when status is ${status}`, () => {
      render(
        <ExportBundlePanel
          incidentId="inc_x"
          currentStatus={status}
        />,
      );
      expect(
        screen.queryByRole('button', { name: /export evidence bundle/i }),
      ).toBeNull();
      expect(
        screen.getByText(/available after the incident is RESOLVED or CLOSED/i),
      ).toBeInTheDocument();
    });
  }

  for (const status of ['RESOLVED', 'CLOSED'] as const) {
    it(`renders an enabled "Export evidence bundle" button when status is ${status}`, () => {
      render(
        <ExportBundlePanel
          incidentId="inc_x"
          currentStatus={status}
        />,
      );
      const button = screen.getByRole('button', {
        name: /export evidence bundle/i,
      });
      expect(button).toBeInTheDocument();
      expect(button).toBeEnabled();
    });
  }

  it('does not call exportEvidenceBundle when status is non-exportable', () => {
    render(
      <ExportBundlePanel
        incidentId="inc_x"
        currentStatus="OPEN"
      />,
    );
    expect(mockedExport).not.toHaveBeenCalled();
  });
});

/* ------------------------------------------------------------ *
 * 3. Submit URL / payload                                      *
 * ------------------------------------------------------------ */

describe('ExportBundlePanel — submit', () => {
  it('calls exportEvidenceBundle(incidentId) with no extra args', async () => {
    mockedExport.mockResolvedValueOnce(successPayload);
    const user = userEvent.setup();
    render(
      <ExportBundlePanel
        incidentId="inc_specific_42"
        currentStatus="RESOLVED"
      />,
    );
    await user.click(
      screen.getByRole('button', { name: /export evidence bundle/i }),
    );
    await waitFor(() => expect(mockedExport).toHaveBeenCalledTimes(1));
    expect(mockedExport.mock.calls[0]).toEqual(['inc_specific_42']);
  });
});

/* ------------------------------------------------------------ *
 * 4. Loading + double-submit prevention                         *
 * ------------------------------------------------------------ */

describe('ExportBundlePanel — loading state', () => {
  it('disables the submit button while the request is in flight and prevents double-submit', async () => {
    let resolveFn: (v: ExportBundleResponse) => void = () => {};
    mockedExport.mockImplementationOnce(
      () =>
        new Promise<ExportBundleResponse>((resolve) => {
          resolveFn = resolve;
        }),
    );
    render(
      <ExportBundlePanel
        incidentId="inc_x"
        currentStatus="RESOLVED"
      />,
    );
    const button = screen.getByRole('button', {
      name: /export evidence bundle/i,
    });
    fireEvent.click(button);

    await waitFor(() => {
      expect(
        screen.getByRole('button', { name: /exporting evidence/i }),
      ).toBeDisabled();
    });
    // Second click while in-flight should not fire another request.
    fireEvent.click(
      screen.getByRole('button', { name: /exporting evidence/i }),
    );
    expect(mockedExport).toHaveBeenCalledTimes(1);

    resolveFn(successPayload);
    await waitFor(() => {
      expect(
        screen.getByText(/Evidence bundle exported/i),
      ).toBeInTheDocument();
    });
    expect(mockedExport).toHaveBeenCalledTimes(1);
  });
});

/* ------------------------------------------------------------ *
 * 5. Successful response renders                               *
 * ------------------------------------------------------------ */

describe('ExportBundlePanel — success', () => {
  it('renders export status, evidence export id, bundle id, audit event, audit log id, and created_at', async () => {
    mockedExport.mockResolvedValueOnce(successPayload);
    const user = userEvent.setup();
    render(
      <ExportBundlePanel
        incidentId="inc_x"
        currentStatus="RESOLVED"
      />,
    );
    await user.click(
      screen.getByRole('button', { name: /export evidence bundle/i }),
    );

    expect(
      await screen.findByText(/Evidence bundle exported/i),
    ).toBeInTheDocument();
    expect(screen.getByText('SUCCEEDED')).toBeInTheDocument();
    expect(screen.getByText('ee_001')).toBeInTheDocument();
    // Bundle id appears in both the success dl AND the B5 callout
    // copy. Use getAllByText so both surfaces count as evidence.
    expect(
      screen.getAllByText('ops_export_inc_x_aaaaaaaaaaaa').length,
    ).toBeGreaterThanOrEqual(1);
    // The constant `evidence.exported` is mentioned in the
    // panel header and in the success dl.
    expect(
      screen.getAllByText('evidence.exported').length,
    ).toBeGreaterThanOrEqual(1);
    expect(screen.getByText('aud_export_001')).toBeInTheDocument();
    expect(screen.getByText('2026-05-04T12:00:00Z')).toBeInTheDocument();
  });

  it('triggers onBundleExported exactly once on success', async () => {
    mockedExport.mockResolvedValueOnce(successPayload);
    const onExported = vi.fn();
    const user = userEvent.setup();
    render(
      <ExportBundlePanel
        incidentId="inc_x"
        currentStatus="RESOLVED"
        onBundleExported={onExported}
      />,
    );
    await user.click(
      screen.getByRole('button', { name: /export evidence bundle/i }),
    );
    await waitFor(() => expect(onExported).toHaveBeenCalledTimes(1));
  });
});

/* ------------------------------------------------------------ *
 * 6. B5 callout                                                *
 * ------------------------------------------------------------ */

describe('ExportBundlePanel — B5 callout', () => {
  it('renders a labelled link to the B5 Evidence Console with bundle_id visible', async () => {
    mockedExport.mockResolvedValueOnce(successPayload);
    const user = userEvent.setup();
    render(
      <ExportBundlePanel
        incidentId="inc_x"
        currentStatus="RESOLVED"
      />,
    );
    await user.click(
      screen.getByRole('button', { name: /export evidence bundle/i }),
    );

    const link = await screen.findByRole('link', {
      name: /B5 Evidence Console/i,
    });
    // Default fallback URL comes from getB5ConsoleBaseUrl().
    expect(link).toHaveAttribute('href', 'http://localhost:3000');
    expect(link).toHaveAttribute('target', '_blank');
    expect(link).toHaveAttribute('rel', expect.stringMatching(/noopener/));
    // Bundle id must remain visible near the link so the
    // operator knows which bundle to pick in the catalog.
    expect(
      screen.getAllByText('ops_export_inc_x_aaaaaaaaaaaa').length,
    ).toBeGreaterThanOrEqual(1);
  });

  it('does not render the B5 callout before submit', () => {
    render(
      <ExportBundlePanel
        incidentId="inc_x"
        currentStatus="RESOLVED"
      />,
    );
    expect(
      screen.queryByRole('link', { name: /B5 Evidence Console/i }),
    ).toBeNull();
  });

  it('honors NEXT_PUBLIC_B5_BASE_URL when set', async () => {
    process.env.NEXT_PUBLIC_B5_BASE_URL = 'https://b5.example.com/';
    mockedExport.mockResolvedValueOnce(successPayload);
    const user = userEvent.setup();
    render(
      <ExportBundlePanel
        incidentId="inc_x"
        currentStatus="RESOLVED"
      />,
    );
    await user.click(
      screen.getByRole('button', { name: /export evidence bundle/i }),
    );
    const link = await screen.findByRole('link', {
      name: /B5 Evidence Console/i,
    });
    expect(link).toHaveAttribute('href', 'https://b5.example.com');
  });
});

/* ------------------------------------------------------------ *
 * 7. Error states                                              *
 * ------------------------------------------------------------ */

describe('ExportBundlePanel — error states', () => {
  it('surfaces 409 INCIDENT_STATUS_NOT_EXPORTABLE clearly', async () => {
    mockedExport.mockRejectedValueOnce(
      new OpsApiError(
        'http',
        '/ops/incidents/inc_x/export-bundle',
        'INCIDENT_STATUS_NOT_EXPORTABLE',
        { status: 409, detail: 'INCIDENT_STATUS_NOT_EXPORTABLE' },
      ),
    );
    const user = userEvent.setup();
    render(
      <ExportBundlePanel
        incidentId="inc_x"
        currentStatus="RESOLVED"
      />,
    );
    await user.click(
      screen.getByRole('button', { name: /export evidence bundle/i }),
    );
    const alert = await screen.findByRole('alert');
    expect(alert).toHaveTextContent(/409/);
    expect(alert).toHaveTextContent('INCIDENT_STATUS_NOT_EXPORTABLE');
    expect(alert).toHaveTextContent(/resolve or close the incident first/i);
  });

  it('surfaces other 409 conflict errors with the raw backend detail', async () => {
    mockedExport.mockRejectedValueOnce(
      new OpsApiError(
        'http',
        '/ops/incidents/inc_x/export-bundle',
        'bundle directory already exists',
        { status: 409, detail: 'bundle directory already exists' },
      ),
    );
    const user = userEvent.setup();
    render(
      <ExportBundlePanel
        incidentId="inc_x"
        currentStatus="RESOLVED"
      />,
    );
    await user.click(
      screen.getByRole('button', { name: /export evidence bundle/i }),
    );
    expect(await screen.findByRole('alert')).toHaveTextContent(
      /already exists/i,
    );
  });

  it('surfaces 401 demo identity errors with the backend detail', async () => {
    mockedExport.mockRejectedValueOnce(
      new OpsApiError(
        'http',
        '/ops/incidents/inc_x/export-bundle',
        'unknown demo user',
        { status: 401, detail: 'unknown demo user' },
      ),
    );
    const user = userEvent.setup();
    render(
      <ExportBundlePanel
        incidentId="inc_x"
        currentStatus="RESOLVED"
      />,
    );
    await user.click(
      screen.getByRole('button', { name: /export evidence bundle/i }),
    );
    expect(await screen.findByRole('alert')).toHaveTextContent(
      /401/,
    );
  });

  it('does not call onBundleExported on error', async () => {
    mockedExport.mockRejectedValueOnce(
      new OpsApiError(
        'http',
        '/ops/incidents/inc_x/export-bundle',
        'incident not found',
        { status: 404, detail: 'incident not found' },
      ),
    );
    const onExported = vi.fn();
    const user = userEvent.setup();
    render(
      <ExportBundlePanel
        incidentId="inc_x"
        currentStatus="RESOLVED"
        onBundleExported={onExported}
      />,
    );
    await user.click(
      screen.getByRole('button', { name: /export evidence bundle/i }),
    );
    expect(await screen.findByRole('alert')).toBeInTheDocument();
    expect(onExported).not.toHaveBeenCalled();
  });
});
