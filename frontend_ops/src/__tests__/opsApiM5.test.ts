/**
 * M5.7.1 — frontend_ops typed API client tests for the M5 backend
 * routes.
 *
 * Schema coverage:
 *   - `ExecuteActionResponseSchema`
 *   - `RecordOutcomeRequestSchema`
 *   - `RecordOutcomeResponseSchema`
 *   - `IncidentStatusTransitionRequestSchema` (M2.6 + M5.6)
 *
 * Client coverage:
 *   - `executeAction(incidentId)`
 *   - `recordOutcome(incidentId, request)`
 *   - `transitionIncidentStatus(incidentId, request)`
 *
 * The tests mock `globalThis.fetch` so we can inspect the URL,
 * method, headers, and body the client actually sent. They do
 * NOT invent backend persistence; the mock simply returns a
 * canned valid response.
 */

import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import {
  executeAction,
  recordOutcome,
  transitionIncidentStatus,
} from '@/lib/opsApi';
import {
  DEFAULT_DEMO_USER_EMAIL,
  DEMO_USER_STORAGE_KEY,
} from '@/lib/demoUsers';
import {
  ExecuteActionResponseSchema,
  IncidentStatusTransitionRequestSchema,
  IncidentStatusTransitionResponseSchema,
  RecordOutcomeRequestSchema,
  RecordOutcomeResponseSchema,
} from '@/lib/opsSchemas';

/* ------------------------------------------------------------------ *
 * Fetch mock helpers                                                 *
 * ------------------------------------------------------------------ */

type CapturedRequest = {
  url: string;
  init: RequestInit;
};

function mockFetchOnce(body: unknown, init: ResponseInit = { status: 201 }) {
  const captured: CapturedRequest[] = [];
  const fetchMock = vi.fn(async (url: unknown, requestInit?: unknown) => {
    captured.push({
      url: String(url),
      init: (requestInit as RequestInit) ?? {},
    });
    return new Response(JSON.stringify(body), {
      status: init.status ?? 201,
      headers: { 'Content-Type': 'application/json' },
    });
  });
  vi.stubGlobal('fetch', fetchMock);
  return { fetchMock, captured };
}

function getHeader(init: RequestInit, name: string): string | null {
  const headers = (init.headers ?? {}) as Record<string, string>;
  for (const [k, v] of Object.entries(headers)) {
    if (k.toLowerCase() === name.toLowerCase()) {
      return v;
    }
  }
  return null;
}

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

/* ------------------------------------------------------------------ *
 * Demo identity helpers                                              *
 * ------------------------------------------------------------------ */

function setStoredDemoUser(email: string | null): void {
  // jsdom provides window.localStorage by default in vitest jsdom env.
  if (email === null) {
    window.localStorage.removeItem(DEMO_USER_STORAGE_KEY);
  } else {
    window.localStorage.setItem(DEMO_USER_STORAGE_KEY, email);
  }
}

beforeEach(() => {
  window.localStorage.clear();
});

/* ------------------------------------------------------------------ *
 * Canned valid response bodies                                       *
 * ------------------------------------------------------------------ */

const VALID_EXECUTE_BODY = {
  action_attempt: {
    id: 'act_001',
    incident_id: 'inc_001',
    action_type: 'TRANSFER',
    status: 'EXECUTED',
    request_payload_json: { action_type: 'TRANSFER' },
    response_payload_json: { executed: true },
    created_at: '2026-05-04T12:00:00Z',
    completed_at: '2026-05-04T12:00:00Z',
  },
  audit_event_name: 'action.execution.attempted',
  audit_log_id: 'aud_exec_001',
  precondition: {
    allowed: true,
    reason_code: 'POLICY_AUTO_EXECUTE_ALLOWED',
    policy_route: 'AUTO_EXECUTE',
    policy_decision_id: 'pdec_001',
    human_decision_id: null,
    human_decision_type: null,
    decision_source: 'POLICY_ROUTE',
  },
  simulation: {
    incident_id: 'inc_001',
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

const VALID_OUTCOME_BODY = {
  observed_outcome: {
    id: 'out_001',
    incident_id: 'inc_001',
    action_attempt_id: 'act_001',
    cost_actual: 100,
    sla_preserved: true,
    delay_hours: 4,
    customer_impact: 'transferred_fulfilment',
    outcome_status: 'RESOLVED',
    recorded_at: '2026-05-04T12:00:00Z',
  },
  audit_event_name: 'outcome.observed.recorded',
  audit_log_id: 'aud_out_001',
};

const VALID_TRANSITION_BODY = {
  incident: {
    id: 'inc_001',
    organization_id: 'org_demo',
    network_id: null,
    title: 'Stockout',
    incident_type: 'stockout',
    severity: 'MEDIUM',
    status: 'RESOLVED',
    created_at: '2026-05-01T00:00:00Z',
    updated_at: '2026-05-04T12:01:00Z',
    sla_deadline_at: null,
  },
  audit_log_id: 'aud_tx_001',
};

/* ------------------------------------------------------------------ *
 * 1-5. executeAction                                                 *
 * ------------------------------------------------------------------ */

describe('executeAction (M5.4.2)', () => {
  it('POSTs to /ops/incidents/{id}/execute-action', async () => {
    const { captured } = mockFetchOnce(VALID_EXECUTE_BODY);
    await executeAction('inc_001');
    expect(captured).toHaveLength(1);
    expect(captured[0].url).toBe(
      '/ops/incidents/inc_001/execute-action',
    );
    expect(captured[0].init.method).toBe('POST');
  });

  it('sends X-Demo-User-Email from localStorage at request time', async () => {
    setStoredDemoUser('approver@example.com');
    const { captured } = mockFetchOnce(VALID_EXECUTE_BODY);
    await executeAction('inc_001');
    expect(getHeader(captured[0].init, 'X-Demo-User-Email')).toBe(
      'approver@example.com',
    );
  });

  it('falls back to the default demo user when storage is empty', async () => {
    setStoredDemoUser(null);
    const { captured } = mockFetchOnce(VALID_EXECUTE_BODY);
    await executeAction('inc_001');
    expect(getHeader(captured[0].init, 'X-Demo-User-Email')).toBe(
      DEFAULT_DEMO_USER_EMAIL,
    );
  });

  it('sends no request body and no Content-Type header', async () => {
    const { captured } = mockFetchOnce(VALID_EXECUTE_BODY);
    await executeAction('inc_001');
    expect(captured[0].init.body).toBeUndefined();
    // Per opsApi: when there is no body, Content-Type is omitted.
    expect(getHeader(captured[0].init, 'Content-Type')).toBeNull();
  });

  it('encodes the incident id', async () => {
    const { captured } = mockFetchOnce(VALID_EXECUTE_BODY);
    await executeAction('inc/with spaces');
    expect(captured[0].url).toBe(
      `/ops/incidents/${encodeURIComponent('inc/with spaces')}/execute-action`,
    );
  });

  it('parses a valid backend response', async () => {
    mockFetchOnce(VALID_EXECUTE_BODY);
    const result = await executeAction('inc_001');
    expect(result.action_attempt.id).toBe('act_001');
    expect(result.simulation.simulator_version).toBe(
      'stockout-simulator-v1',
    );
    expect(result.precondition.decision_source).toBe('POLICY_ROUTE');
    expect(result.audit_event_name).toBe('action.execution.attempted');
  });

  it('rejects responses carrying forbidden LLM / oracle keys', () => {
    const polluted = {
      ...VALID_EXECUTE_BODY,
      // `extra="forbid"` on the backend, mirrored with .strict() here.
      // Any of these stray keys must fail parse.
      chain_of_thought: 'thinking…',
    };
    expect(() => ExecuteActionResponseSchema.parse(polluted)).toThrow();

    const polluted2 = {
      ...VALID_EXECUTE_BODY,
      action_attempt: {
        ...VALID_EXECUTE_BODY.action_attempt,
        oracle_truth_id: 'ot_42',
      },
    };
    expect(() => ExecuteActionResponseSchema.parse(polluted2)).toThrow();

    const polluted3 = {
      ...VALID_EXECUTE_BODY,
      simulation: {
        ...VALID_EXECUTE_BODY.simulation,
        prompt: 'leak',
      },
    };
    expect(() => ExecuteActionResponseSchema.parse(polluted3)).toThrow();

    const polluted4 = {
      ...VALID_EXECUTE_BODY,
      action_attempt: {
        ...VALID_EXECUTE_BODY.action_attempt,
        llm_call_log_id: 'lcl_42',
      },
    };
    expect(() => ExecuteActionResponseSchema.parse(polluted4)).toThrow();
  });

  it('parses a FAILED simulator result without raising', () => {
    const failedBody = {
      ...VALID_EXECUTE_BODY,
      action_attempt: {
        ...VALID_EXECUTE_BODY.action_attempt,
        status: 'FAILED' as const,
      },
      simulation: {
        ...VALID_EXECUTE_BODY.simulation,
        status: 'FAILED' as const,
        outcome_candidate_json: null,
        reason_code: 'EXPEDITE_UNAVAILABLE',
      },
    };
    const parsed = ExecuteActionResponseSchema.parse(failedBody);
    expect(parsed.action_attempt.status).toBe('FAILED');
    expect(parsed.simulation.outcome_candidate_json).toBeNull();
  });

  it('throws OpsApiError on 409 carrying the closed reason code', async () => {
    const fetchMock = vi.fn(
      async () =>
        new Response(
          JSON.stringify({ detail: 'POLICY_DECISION_REQUIRED' }),
          {
            status: 409,
            headers: { 'Content-Type': 'application/json' },
          },
        ),
    );
    vi.stubGlobal('fetch', fetchMock);
    await expect(executeAction('inc_001')).rejects.toMatchObject({
      kind: 'http',
      status: 409,
      detail: 'POLICY_DECISION_REQUIRED',
    });
  });
});

/* ------------------------------------------------------------------ *
 * 6-12. recordOutcome                                                *
 * ------------------------------------------------------------------ */

describe('recordOutcome (M5.5.2)', () => {
  const validRequest = {
    action_attempt_id: 'act_001',
    cost_actual: 100,
    sla_preserved: true,
    delay_hours: 4,
    customer_impact: 'transferred_fulfilment',
    outcome_status: 'RESOLVED',
  };

  it('POSTs to /ops/incidents/{id}/record-outcome', async () => {
    const { captured } = mockFetchOnce(VALID_OUTCOME_BODY);
    await recordOutcome('inc_001', validRequest);
    expect(captured[0].url).toBe(
      '/ops/incidents/inc_001/record-outcome',
    );
    expect(captured[0].init.method).toBe('POST');
  });

  it('sends a JSON body matching the backend request shape', async () => {
    const { captured } = mockFetchOnce(VALID_OUTCOME_BODY);
    await recordOutcome('inc_001', validRequest);
    expect(getHeader(captured[0].init, 'Content-Type')).toBe(
      'application/json',
    );
    const body = JSON.parse(captured[0].init.body as string);
    expect(body).toEqual(validRequest);
  });

  it('sends X-Demo-User-Email from localStorage at request time', async () => {
    setStoredDemoUser('approver@example.com');
    const { captured } = mockFetchOnce(VALID_OUTCOME_BODY);
    await recordOutcome('inc_001', validRequest);
    expect(getHeader(captured[0].init, 'X-Demo-User-Email')).toBe(
      'approver@example.com',
    );
  });

  it('parses a valid backend response', async () => {
    mockFetchOnce(VALID_OUTCOME_BODY);
    const result = await recordOutcome('inc_001', validRequest);
    expect(result.observed_outcome.id).toBe('out_001');
    expect(result.audit_event_name).toBe('outcome.observed.recorded');
  });

  it('throws OpsApiError on 409 with the closed reason code', async () => {
    const fetchMock = vi.fn(
      async () =>
        new Response(
          JSON.stringify({ detail: 'OUTCOME_ALREADY_RECORDED' }),
          {
            status: 409,
            headers: { 'Content-Type': 'application/json' },
          },
        ),
    );
    vi.stubGlobal('fetch', fetchMock);
    await expect(
      recordOutcome('inc_001', validRequest),
    ).rejects.toMatchObject({
      kind: 'http',
      status: 409,
      detail: 'OUTCOME_ALREADY_RECORDED',
    });
  });
});

describe('RecordOutcomeRequestSchema validation', () => {
  const base = {
    action_attempt_id: 'act_001',
    cost_actual: 100,
    sla_preserved: true,
    delay_hours: 4,
    outcome_status: 'RESOLVED',
  };

  it('accepts a valid request', () => {
    expect(() => RecordOutcomeRequestSchema.parse(base)).not.toThrow();
  });

  it('rejects negative cost_actual', () => {
    expect(() =>
      RecordOutcomeRequestSchema.parse({ ...base, cost_actual: -1 }),
    ).toThrow();
  });

  it('rejects negative delay_hours', () => {
    expect(() =>
      RecordOutcomeRequestSchema.parse({ ...base, delay_hours: -0.5 }),
    ).toThrow();
  });

  it('rejects empty outcome_status', () => {
    expect(() =>
      RecordOutcomeRequestSchema.parse({ ...base, outcome_status: '' }),
    ).toThrow();
  });

  it('rejects whitespace-only outcome_status', () => {
    expect(() =>
      RecordOutcomeRequestSchema.parse({ ...base, outcome_status: '  \t\n ' }),
    ).toThrow();
  });

  it('rejects sla_preserved that is not a boolean', () => {
    expect(() =>
      RecordOutcomeRequestSchema.parse({
        ...base,
        sla_preserved: 'true',
      }),
    ).toThrow();
  });

  it('rejects stray fields (extra="forbid" mirror)', () => {
    expect(() =>
      RecordOutcomeRequestSchema.parse({
        ...base,
        chain_of_thought: 'thinking…',
      }),
    ).toThrow();
    expect(() =>
      RecordOutcomeRequestSchema.parse({
        ...base,
        oracle_truth_id: 'ot_42',
      }),
    ).toThrow();
    expect(() =>
      RecordOutcomeRequestSchema.parse({ ...base, case_id: 'case_42' }),
    ).toThrow();
    expect(() =>
      RecordOutcomeRequestSchema.parse({
        ...base,
        evaluation_id: 'eval_42',
      }),
    ).toThrow();
  });
});

describe('RecordOutcomeResponseSchema validation', () => {
  it('rejects responses carrying forbidden L1 / LLM keys', () => {
    expect(() =>
      RecordOutcomeResponseSchema.parse({
        ...VALID_OUTCOME_BODY,
        oracle_truth_id: 'ot_42',
      }),
    ).toThrow();

    expect(() =>
      RecordOutcomeResponseSchema.parse({
        ...VALID_OUTCOME_BODY,
        case_id: 'case_42',
      }),
    ).toThrow();

    expect(() =>
      RecordOutcomeResponseSchema.parse({
        ...VALID_OUTCOME_BODY,
        evaluation_id: 'eval_42',
      }),
    ).toThrow();

    expect(() =>
      RecordOutcomeResponseSchema.parse({
        ...VALID_OUTCOME_BODY,
        observed_outcome: {
          ...VALID_OUTCOME_BODY.observed_outcome,
          llm_response: 'leak',
        },
      }),
    ).toThrow();
  });
});

/* ------------------------------------------------------------------ *
 * 13-14. transitionIncidentStatus                                    *
 * ------------------------------------------------------------------ */

describe('transitionIncidentStatus (M2.6 + M5.6 guard)', () => {
  it('POSTs to /ops/incidents/{id}/status-transition', async () => {
    const { captured } = mockFetchOnce(VALID_TRANSITION_BODY, { status: 200 });
    await transitionIncidentStatus('inc_001', {
      target_status: 'RESOLVED',
    });
    expect(captured[0].url).toBe(
      '/ops/incidents/inc_001/status-transition',
    );
    expect(captured[0].init.method).toBe('POST');
  });

  it('sends a JSON body with target_status and optional reason', async () => {
    const { captured } = mockFetchOnce(VALID_TRANSITION_BODY, { status: 200 });
    await transitionIncidentStatus('inc_001', {
      target_status: 'RESOLVED',
      reason: 'outcome recorded',
    });
    expect(getHeader(captured[0].init, 'Content-Type')).toBe(
      'application/json',
    );
    expect(JSON.parse(captured[0].init.body as string)).toEqual({
      target_status: 'RESOLVED',
      reason: 'outcome recorded',
    });
  });

  it('sends X-Demo-User-Email from localStorage at request time', async () => {
    setStoredDemoUser('admin@example.com');
    const { captured } = mockFetchOnce(VALID_TRANSITION_BODY, { status: 200 });
    await transitionIncidentStatus('inc_001', {
      target_status: 'RESOLVED',
    });
    expect(getHeader(captured[0].init, 'X-Demo-User-Email')).toBe(
      'admin@example.com',
    );
  });

  it('parses a valid backend response', async () => {
    mockFetchOnce(VALID_TRANSITION_BODY, { status: 200 });
    const result = await transitionIncidentStatus('inc_001', {
      target_status: 'RESOLVED',
    });
    expect(result.incident.status).toBe('RESOLVED');
    expect(result.audit_log_id).toBe('aud_tx_001');
  });

  it('surfaces M5.6 lifecycle-guard 409 reason codes via OpsApiError', async () => {
    const fetchMock = vi.fn(
      async () =>
        new Response(
          JSON.stringify({
            detail: 'CLOSE_INCIDENT_REQUIRES_OBSERVED_OUTCOME',
          }),
          {
            status: 409,
            headers: { 'Content-Type': 'application/json' },
          },
        ),
    );
    vi.stubGlobal('fetch', fetchMock);
    await expect(
      transitionIncidentStatus('inc_001', { target_status: 'RESOLVED' }),
    ).rejects.toMatchObject({
      kind: 'http',
      status: 409,
      detail: 'CLOSE_INCIDENT_REQUIRES_OBSERVED_OUTCOME',
    });
  });

  it('rejects request bodies with stray fields at the schema layer', () => {
    const bad = {
      target_status: 'RESOLVED',
      reason: 'ok',
      chain_of_thought: 'leak',
    };
    expect(() =>
      IncidentStatusTransitionRequestSchema.parse(bad),
    ).toThrow();
  });

  it('parses a valid status-transition response shape', () => {
    expect(() =>
      IncidentStatusTransitionResponseSchema.parse(VALID_TRANSITION_BODY),
    ).not.toThrow();
  });
});

/* ------------------------------------------------------------------ *
 * Boundary checks                                                    *
 * ------------------------------------------------------------------ */

describe('M5 client boundary checks', () => {
  it('every M5 client targets the /ops prefix only (no /api/, no localhost)', async () => {
    const { captured: c1 } = mockFetchOnce(VALID_EXECUTE_BODY);
    await executeAction('inc_001');
    vi.unstubAllGlobals();

    const { captured: c2 } = mockFetchOnce(VALID_OUTCOME_BODY);
    await recordOutcome('inc_001', {
      action_attempt_id: 'act_001',
      cost_actual: 0,
      sla_preserved: true,
      delay_hours: 0,
      outcome_status: 'RESOLVED',
    });
    vi.unstubAllGlobals();

    const { captured: c3 } = mockFetchOnce(VALID_TRANSITION_BODY, {
      status: 200,
    });
    await transitionIncidentStatus('inc_001', {
      target_status: 'RESOLVED',
    });

    for (const url of [c1[0].url, c2[0].url, c3[0].url]) {
      expect(url.startsWith('/ops/')).toBe(true);
      expect(url.includes('localhost')).toBe(false);
      expect(url.includes('/api/')).toBe(false);
      expect(url.includes('backend:8000')).toBe(false);
    }
  });
});
