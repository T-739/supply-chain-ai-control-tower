import { describe, expect, it, vi, beforeEach } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';

import { RunRecommendationPanel } from '@/components/RunRecommendationPanel';
import { postRunRecommendation } from '@/lib/opsApi';
import type { RunRecommendationResponse } from '@/lib/opsSchemas';

vi.mock('@/lib/opsApi', async (importOriginal) => {
  const actual = await importOriginal<typeof import('@/lib/opsApi')>();
  return {
    ...actual,
    postRunRecommendation: vi.fn(),
  };
});

const mockedPost = vi.mocked(postRunRecommendation);

const successPayload: RunRecommendationResponse = {
  recommendation: {
    id: 'rec_test_001',
    incident_id: 'inc_x',
    governance_truth: {
      risk_level: 'HIGH',
      recommended_action: 'TRANSFER_STOCK',
      recommended_candidate_type: 'RULE_BASED_STOCKOUT_ACTION',
      governance_version: 'stockout_rules_v1',
      evidence_refs: ['evt_001'],
    },
    operations_output_json: { incident_type: 'stockout' },
    cost_output_json: { candidate_costs: [] },
    retrieval_evidence_json: {},
    model_version: 'stockout_rules_v1',
    policy_version: 'stockout_policy_v1',
    created_at: '2026-05-03T07:30:00Z',
    prompt_version_id: 'pver_default_001',
  },
  policy_decision: {
    id: 'pdec_test_001',
    incident_id: 'inc_x',
    recommendation_id: 'rec_test_001',
    route: 'HUMAN_REQUIRED',
    risk_level: 'HIGH',
    reason_code: 'high_risk_requires_human',
    policy_version: 'stockout_policy_v1',
    created_at: '2026-05-03T07:30:00Z',
  },
  audit_event_name: 'recommendation.run',
};

beforeEach(() => {
  mockedPost.mockReset();
});

describe('RunRecommendationPanel', () => {
  it('renders the rules-first / no-action / no-LLM honesty copy', () => {
    const { container } = render(<RunRecommendationPanel incidentId="inc_x" />);
    const text = container.textContent ?? '';
    expect(text).toMatch(/rules-first/i);
    expect(text).toMatch(/No live LLM call/);
    expect(text).toMatch(/not\s+execute any action/i);
    expect(text).toMatch(/not\s+record an observed outcome/i);
  });

  it('on a successful run, renders returned ids and calls onRecommendationRun', async () => {
    const user = userEvent.setup();
    mockedPost.mockResolvedValueOnce(successPayload);
    const onRan = vi.fn();

    render(
      <RunRecommendationPanel
        incidentId="inc_x"
        onRecommendationRun={onRan}
      />,
    );

    await user.click(screen.getByRole('button', { name: /run recommendation/i }));

    await waitFor(() =>
      expect(mockedPost).toHaveBeenCalledWith('inc_x'),
    );
    expect(onRan).toHaveBeenCalledTimes(1);
    // `rec_test_001` appears twice — once as the recommendation id and
    // once as the policy decision's "Linked recommendation".
    const recHits = await screen.findAllByText('rec_test_001');
    expect(recHits.length).toBeGreaterThanOrEqual(2);
    expect(screen.getByText('pdec_test_001')).toBeInTheDocument();
    expect(screen.getByText('HUMAN_REQUIRED')).toBeInTheDocument();
    // audit event name surfaces with its raw value
    expect(screen.getByText('recommendation.run')).toBeInTheDocument();
  });

  it('renders the error banner when the API rejects', async () => {
    const user = userEvent.setup();
    const { OpsApiError } = await import('@/lib/opsApi');
    mockedPost.mockRejectedValueOnce(
      new OpsApiError(
        'http',
        '/ops/incidents/inc_x/run-recommendation',
        'incident is not a stockout incident',
        { status: 409, detail: 'incident is not a stockout incident' },
      ),
    );

    render(<RunRecommendationPanel incidentId="inc_x" />);

    await user.click(screen.getByRole('button', { name: /run recommendation/i }));

    expect(await screen.findByRole('alert')).toHaveTextContent(/409/);
  });
});
