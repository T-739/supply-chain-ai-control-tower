/**
 * M6.10 — StockoutCandidatePanel tests.
 *
 * The panel reads candidates via `fetchStockoutCandidates`
 * (M6.9 GET — no demo identity) and writes one incident per
 * candidate via `generateStockoutIncident` (M6.7 POST — demo
 * identity attached). Tests mock the two opsApi entry points
 * directly so we exercise the real component without a live
 * backend.
 *
 * Coverage areas (matches the M6.10 prompt §A-E):
 *   A. Fetch candidates — loading then loaded list.
 *   B. Empty state.
 *   C. Generate incident — success + DOM links + no auto
 *      lifecycle calls.
 *   D. Duplicate 409 — operator-readable message; no crash.
 *   E. Boundary / no chatbot — no prompt textarea, no LLM /
 *      oracle-truth keys rendered.
 */

import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';

import {
  M6_10_DEMO_NETWORK_ID,
  STOCKOUT_DUPLICATE_OPERATOR_MESSAGE,
  StockoutCandidatePanel,
} from '@/components/StockoutCandidatePanel';
import {
  OpsApiError,
  executeAction,
  fetchStockoutCandidates,
  generateStockoutIncident,
  postHumanDecision,
  postRunRecommendation,
  recordOutcome,
  transitionIncidentStatus,
} from '@/lib/opsApi';
import type {
  GenerateStockoutIncidentResponse,
  ListStockoutCandidatesResponse,
} from '@/lib/opsSchemas';

vi.mock('@/lib/opsApi', async (importOriginal) => {
  const actual = await importOriginal<typeof import('@/lib/opsApi')>();
  return {
    ...actual,
    fetchStockoutCandidates: vi.fn(),
    generateStockoutIncident: vi.fn(),
    postRunRecommendation: vi.fn(),
    postHumanDecision: vi.fn(),
    executeAction: vi.fn(),
    recordOutcome: vi.fn(),
    transitionIncidentStatus: vi.fn(),
  };
});

const mockedFetch = vi.mocked(fetchStockoutCandidates);
const mockedGenerate = vi.mocked(generateStockoutIncident);
const mockedRun = vi.mocked(postRunRecommendation);
const mockedSign = vi.mocked(postHumanDecision);
const mockedExec = vi.mocked(executeAction);
const mockedRecord = vi.mocked(recordOutcome);
const mockedTransition = vi.mocked(transitionIncidentStatus);

const ONE_CANDIDATE_RESPONSE: ListStockoutCandidatesResponse = {
  network_id: M6_10_DEMO_NETWORK_ID,
  candidates: [
    {
      candidate_id:
        'stockout_candidate_net_demo_stockout_wh_demo_east_SKU_DEMO_LOW',
      network_id: M6_10_DEMO_NETWORK_ID,
      warehouse_id: 'wh_demo_east',
      sku: 'SKU_DEMO_LOW',
      quantity_on_hand: 5,
      reorder_point: 20,
      safety_stock: 10,
      shortage_units: 15,
      severity_hint: 'HIGH',
      reason_code: 'INVENTORY_BELOW_REORDER_POINT',
    },
  ],
  count: 1,
};

const EMPTY_RESPONSE: ListStockoutCandidatesResponse = {
  network_id: M6_10_DEMO_NETWORK_ID,
  candidates: [],
  count: 0,
};

const GEN_OK: GenerateStockoutIncidentResponse = {
  network_id: M6_10_DEMO_NETWORK_ID,
  incident: {
    id: 'inc_m6_10_test_001',
    organization_id: 'org_demo_control_tower',
    network_id: M6_10_DEMO_NETWORK_ID,
    title: 'Stockout risk for SKU_DEMO_LOW at wh_demo_east',
    incident_type: 'stockout',
    severity: 'HIGH',
    status: 'OPEN',
    created_at: '2026-05-04T12:00:00Z',
    updated_at: '2026-05-04T12:00:00Z',
    sla_deadline_at: null,
  },
  event_id: 'evt_m6_10_test_001',
  candidate_id:
    'stockout_candidate_net_demo_stockout_wh_demo_east_SKU_DEMO_LOW',
  audit_log_id: 'aud_m6_10_test_001',
  audit_event_name: 'incident.generated_from_stockout_candidate',
};

beforeEach(() => {
  mockedFetch.mockReset();
  mockedGenerate.mockReset();
  mockedRun.mockReset();
  mockedSign.mockReset();
  mockedExec.mockReset();
  mockedRecord.mockReset();
  mockedTransition.mockReset();
});

afterEach(() => {
  vi.clearAllMocks();
});

/* =============================================================
 * A. Fetch candidates
 * ============================================================= */

describe('StockoutCandidatePanel — fetch candidates', () => {
  it('renders loading then the candidate row', async () => {
    let resolveFetch: (v: ListStockoutCandidatesResponse) => void = () => {};
    mockedFetch.mockImplementationOnce(
      () =>
        new Promise<ListStockoutCandidatesResponse>((res) => {
          resolveFetch = res;
        }),
    );

    render(<StockoutCandidatePanel />);
    expect(screen.getByRole('status')).toHaveTextContent(
      /loading stockout candidates/i,
    );

    resolveFetch(ONE_CANDIDATE_RESPONSE);

    expect(await screen.findByText('SKU_DEMO_LOW')).toBeInTheDocument();
    expect(screen.getByText('wh_demo_east')).toBeInTheDocument();
    expect(screen.getByText('HIGH')).toBeInTheDocument();
    expect(
      screen.getByText('INVENTORY_BELOW_REORDER_POINT'),
    ).toBeInTheDocument();
  });

  it('calls the M6.9 helper for the seeded demo network exactly once on mount', async () => {
    mockedFetch.mockResolvedValueOnce(ONE_CANDIDATE_RESPONSE);
    render(<StockoutCandidatePanel />);
    await waitFor(() => expect(mockedFetch).toHaveBeenCalledTimes(1));
    expect(mockedFetch).toHaveBeenCalledWith(M6_10_DEMO_NETWORK_ID);
  });

  it('does not pass a `headers` init carrying the demo identity to the read helper', async () => {
    mockedFetch.mockResolvedValueOnce(ONE_CANDIDATE_RESPONSE);
    render(<StockoutCandidatePanel />);
    await waitFor(() => expect(mockedFetch).toHaveBeenCalled());
    // The panel must not pass any `RequestInit` arg to the read
    // helper — the helper itself is the one responsible for
    // *not* attaching `X-Demo-User-Email`. We assert here that
    // the panel uses the bare 1-arg form so future drift cannot
    // sneak in a header.
    const callArgs = mockedFetch.mock.calls[0];
    expect(callArgs).toHaveLength(1);
    expect(callArgs[0]).toBe(M6_10_DEMO_NETWORK_ID);
  });
});

/* =============================================================
 * B. Empty state
 * ============================================================= */

describe('StockoutCandidatePanel — empty state', () => {
  it('renders an explicit operator-readable empty message when count=0', async () => {
    mockedFetch.mockResolvedValueOnce(EMPTY_RESPONSE);
    render(<StockoutCandidatePanel />);
    expect(
      await screen.findByText((content) =>
        content.includes('No stockout candidates'),
      ),
    ).toBeInTheDocument();
    // No table rendered when empty.
    expect(screen.queryByRole('table')).toBeNull();
  });
});

/* =============================================================
 * C. Generate incident
 * ============================================================= */

describe('StockoutCandidatePanel — generate incident', () => {
  it('on click, calls generateStockoutIncident with only candidate_id and surfaces the new incident', async () => {
    const user = userEvent.setup();
    mockedFetch.mockResolvedValueOnce(ONE_CANDIDATE_RESPONSE);
    mockedGenerate.mockResolvedValueOnce(GEN_OK);

    render(<StockoutCandidatePanel />);
    const generateBtn = await screen.findByRole('button', {
      name: /generate incident for SKU_DEMO_LOW at wh_demo_east/i,
    });

    await user.click(generateBtn);

    await waitFor(() =>
      expect(mockedGenerate).toHaveBeenCalledWith(
        M6_10_DEMO_NETWORK_ID,
        'stockout_candidate_net_demo_stockout_wh_demo_east_SKU_DEMO_LOW',
      ),
    );
    // Helper signature is exactly (networkId, candidateId) — no
    // extra fields (the request body sent on the wire is built
    // *inside* the helper as `{ candidate_id }` only). We assert
    // the helper was called with exactly two positional args.
    expect(mockedGenerate.mock.calls[0]).toHaveLength(2);

    expect(
      await screen.findByText('inc_m6_10_test_001'),
    ).toBeInTheDocument();
    // The incident appears with status OPEN. Only one OPEN
    // pill renders since the candidate row above does not
    // carry a status field.
    expect(screen.getByText('OPEN')).toBeInTheDocument();
    // "HIGH" appears twice — once as the candidate row's
    // severity_hint and once as the generated incident's
    // severity. Both are real content; getAllByText asserts
    // both render without picking either by accident.
    expect(screen.getAllByText('HIGH').length).toBeGreaterThanOrEqual(2);
    expect(
      screen.getByText('incident.generated_from_stockout_candidate'),
    ).toBeInTheDocument();
  });

  it('renders a link to /incidents/{incidentId} for the generated incident', async () => {
    const user = userEvent.setup();
    mockedFetch.mockResolvedValueOnce(ONE_CANDIDATE_RESPONSE);
    mockedGenerate.mockResolvedValueOnce(GEN_OK);

    render(<StockoutCandidatePanel />);
    const generateBtn = await screen.findByRole('button', {
      name: /generate incident for SKU_DEMO_LOW at wh_demo_east/i,
    });
    await user.click(generateBtn);

    const link = await screen.findByRole('link', {
      name: /open incident inc_m6_10_test_001/i,
    });
    expect(link).toHaveAttribute(
      'href',
      '/incidents/inc_m6_10_test_001',
    );
  });

  it('does not auto-run recommendation, execute action, record outcome, or transition status', async () => {
    const user = userEvent.setup();
    mockedFetch.mockResolvedValueOnce(ONE_CANDIDATE_RESPONSE);
    mockedGenerate.mockResolvedValueOnce(GEN_OK);

    render(<StockoutCandidatePanel />);
    await user.click(
      await screen.findByRole('button', {
        name: /generate incident for SKU_DEMO_LOW at wh_demo_east/i,
      }),
    );
    await screen.findByText('inc_m6_10_test_001');

    expect(mockedRun).not.toHaveBeenCalled();
    expect(mockedSign).not.toHaveBeenCalled();
    expect(mockedExec).not.toHaveBeenCalled();
    expect(mockedRecord).not.toHaveBeenCalled();
    expect(mockedTransition).not.toHaveBeenCalled();
  });
});

/* =============================================================
 * D. Duplicate 409
 * ============================================================= */

describe('StockoutCandidatePanel — duplicate 409', () => {
  it('renders an operator-readable message on STOCKOUT_CANDIDATE_ALREADY_HAS_ACTIVE_INCIDENT', async () => {
    const user = userEvent.setup();
    mockedFetch.mockResolvedValueOnce(ONE_CANDIDATE_RESPONSE);
    mockedGenerate.mockRejectedValueOnce(
      new OpsApiError(
        'http',
        '/ops/networks/net_demo_stockout/stockout-incidents',
        'STOCKOUT_CANDIDATE_ALREADY_HAS_ACTIVE_INCIDENT',
        {
          status: 409,
          detail: 'STOCKOUT_CANDIDATE_ALREADY_HAS_ACTIVE_INCIDENT',
        },
      ),
    );

    render(<StockoutCandidatePanel />);
    await user.click(
      await screen.findByRole('button', {
        name: /generate incident for SKU_DEMO_LOW at wh_demo_east/i,
      }),
    );

    expect(await screen.findByRole('alert')).toHaveTextContent(
      STOCKOUT_DUPLICATE_OPERATOR_MESSAGE,
    );
    // The closed reason code itself must NOT leak into the visible
    // operator-facing copy — operators see the readable message.
    expect(
      screen.queryByText('STOCKOUT_CANDIDATE_ALREADY_HAS_ACTIVE_INCIDENT'),
    ).toBeNull();
  });

  it('does not crash on duplicate 409 — the row is still in the DOM and the button is re-enabled', async () => {
    const user = userEvent.setup();
    mockedFetch.mockResolvedValueOnce(ONE_CANDIDATE_RESPONSE);
    mockedGenerate.mockRejectedValueOnce(
      new OpsApiError(
        'http',
        '/ops/networks/net_demo_stockout/stockout-incidents',
        'STOCKOUT_CANDIDATE_ALREADY_HAS_ACTIVE_INCIDENT',
        {
          status: 409,
          detail: 'STOCKOUT_CANDIDATE_ALREADY_HAS_ACTIVE_INCIDENT',
        },
      ),
    );

    render(<StockoutCandidatePanel />);
    const button = await screen.findByRole('button', {
      name: /generate incident for SKU_DEMO_LOW at wh_demo_east/i,
    });
    await user.click(button);

    await screen.findByRole('alert');
    // Row is still rendered.
    expect(screen.getByText('SKU_DEMO_LOW')).toBeInTheDocument();
    // Button is no longer in the "Generating…" disabled state.
    expect(button).not.toBeDisabled();
  });
});

/* =============================================================
 * E. Boundary — no chatbot, no LLM / oracle-truth fields
 * ============================================================= */

describe('StockoutCandidatePanel — boundary', () => {
  it('has no free-form prompt textarea or chatbot input on the panel', async () => {
    mockedFetch.mockResolvedValueOnce(ONE_CANDIDATE_RESPONSE);
    const { container } = render(<StockoutCandidatePanel />);
    await screen.findByText('SKU_DEMO_LOW');
    expect(container.querySelector('textarea')).toBeNull();
    // No "Ask AI" / "Chat" / "Prompt" primary control either.
    const text = container.textContent ?? '';
    expect(text).not.toMatch(/ask\s*ai/i);
    expect(text).not.toMatch(/\bchat with\b/i);
    expect(text).not.toMatch(/\bprompt:\b/i);
  });

  it('does not surface oracle-truth / case_id / evaluation_id / llm_response / chain_of_thought / prompt keys in the rendered DOM', async () => {
    const user = userEvent.setup();
    mockedFetch.mockResolvedValueOnce(ONE_CANDIDATE_RESPONSE);
    mockedGenerate.mockResolvedValueOnce(GEN_OK);

    const { container } = render(<StockoutCandidatePanel />);
    await user.click(
      await screen.findByRole('button', {
        name: /generate incident for SKU_DEMO_LOW at wh_demo_east/i,
      }),
    );
    await screen.findByText('inc_m6_10_test_001');

    const text = container.textContent ?? '';
    for (const forbidden of [
      'oracle_truth_id',
      'case_id',
      'evaluation_id',
      'llm_response',
      'chain_of_thought',
    ]) {
      expect(text).not.toContain(forbidden);
    }
    // `prompt` as a standalone token must not appear; allowed
    // strings like "promptly" or "prompt_version" are not used by
    // this panel either, so we lock the bare token.
    expect(text).not.toMatch(/\bprompt\b/i);
  });

  it('renders the rules-first / no auto-recommendation honesty copy', async () => {
    mockedFetch.mockResolvedValueOnce(EMPTY_RESPONSE);
    const { container } = render(<StockoutCandidatePanel />);
    await screen.findByText((content) =>
      content.includes('No stockout candidates'),
    );
    const text = container.textContent ?? '';
    expect(text).toMatch(/rules-first/i);
    expect(text).toMatch(/No live LLM call/i);
    expect(text).toMatch(/not\s+auto-run\s+recommendation/i);
  });

  it('read does not require demo identity — copy explicitly says so', async () => {
    mockedFetch.mockResolvedValueOnce(EMPTY_RESPONSE);
    const { container } = render(<StockoutCandidatePanel />);
    await screen.findByText((content) =>
      content.includes('No stockout candidates'),
    );
    const text = container.textContent ?? '';
    expect(text).toMatch(/do\s+not\s+require\s+a\s+demo\s+identity/i);
  });
});
