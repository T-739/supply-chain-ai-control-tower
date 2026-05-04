import { describe, expect, it } from 'vitest';

import {
  DEFAULT_FORM_STATE,
  OUTCOME_OBSERVED_RECORDED_AUDIT_EVENT_NAME,
  SUGGESTED_OUTCOME_STATUS_VALUES,
  reasonCodeLabel,
  validateForm,
} from '@/lib/recordOutcome';

const VALID_FORM = {
  actionAttemptId: 'act_001',
  costActual: '100',
  slaPreserved: 'true' as const,
  delayHours: '4',
  customerImpact: 'transferred_fulfilment',
  outcomeStatus: 'RESOLVED',
};

describe('recordOutcome — validateForm (happy path)', () => {
  it('builds the backend payload from a valid form', () => {
    const r = validateForm(VALID_FORM);
    expect(r.ok).toBe(true);
    if (r.ok) {
      expect(r.payload).toEqual({
        action_attempt_id: 'act_001',
        cost_actual: 100,
        sla_preserved: true,
        delay_hours: 4,
        customer_impact: 'transferred_fulfilment',
        outcome_status: 'RESOLVED',
      });
    }
  });

  it('omits customer_impact when empty / whitespace', () => {
    const r = validateForm({ ...VALID_FORM, customerImpact: '   ' });
    expect(r.ok).toBe(true);
    if (r.ok) {
      expect('customer_impact' in r.payload).toBe(false);
    }
  });

  it('serialises sla_preserved as boolean', () => {
    const a = validateForm({ ...VALID_FORM, slaPreserved: 'true' });
    const b = validateForm({ ...VALID_FORM, slaPreserved: 'false' });
    expect(a.ok && a.payload.sla_preserved).toBe(true);
    expect(b.ok && b.payload.sla_preserved).toBe(false);
  });

  it('serialises cost_actual and delay_hours as numbers', () => {
    const r = validateForm({
      ...VALID_FORM,
      costActual: '12.5',
      delayHours: '0.25',
    });
    expect(r.ok).toBe(true);
    if (r.ok) {
      expect(r.payload.cost_actual).toBe(12.5);
      expect(r.payload.delay_hours).toBe(0.25);
    }
  });

  it('trims action_attempt_id and outcome_status', () => {
    const r = validateForm({
      ...VALID_FORM,
      actionAttemptId: '  act_001 ',
      outcomeStatus: '  RESOLVED  ',
    });
    expect(r.ok).toBe(true);
    if (r.ok) {
      expect(r.payload.action_attempt_id).toBe('act_001');
      expect(r.payload.outcome_status).toBe('RESOLVED');
    }
  });
});

describe('recordOutcome — validateForm (error paths)', () => {
  it('rejects blank action_attempt_id', () => {
    const r = validateForm({ ...VALID_FORM, actionAttemptId: '   ' });
    expect(r.ok).toBe(false);
    if (!r.ok) {
      expect(r.field).toBe('actionAttemptId');
    }
  });

  it('rejects blank cost_actual', () => {
    const r = validateForm({ ...VALID_FORM, costActual: '' });
    expect(r.ok).toBe(false);
    if (!r.ok) expect(r.field).toBe('costActual');
  });

  it('rejects negative cost_actual', () => {
    const r = validateForm({ ...VALID_FORM, costActual: '-1' });
    expect(r.ok).toBe(false);
    if (!r.ok) {
      expect(r.field).toBe('costActual');
      expect(r.message).toMatch(/greater than or equal to 0/i);
    }
  });

  it('rejects non-numeric cost_actual', () => {
    const r = validateForm({ ...VALID_FORM, costActual: 'abc' });
    expect(r.ok).toBe(false);
    if (!r.ok) expect(r.field).toBe('costActual');
  });

  it('rejects blank delay_hours', () => {
    const r = validateForm({ ...VALID_FORM, delayHours: '' });
    expect(r.ok).toBe(false);
    if (!r.ok) expect(r.field).toBe('delayHours');
  });

  it('rejects negative delay_hours', () => {
    const r = validateForm({ ...VALID_FORM, delayHours: '-0.5' });
    expect(r.ok).toBe(false);
    if (!r.ok) expect(r.field).toBe('delayHours');
  });

  it('rejects blank outcome_status', () => {
    const r = validateForm({ ...VALID_FORM, outcomeStatus: '   ' });
    expect(r.ok).toBe(false);
    if (!r.ok) expect(r.field).toBe('outcomeStatus');
  });
});

describe('recordOutcome — reasonCodeLabel', () => {
  it('returns a human label for known reason codes', () => {
    expect(reasonCodeLabel('OUTCOME_INCIDENT_MISMATCH')).toMatch(
      /different incident/i,
    );
    expect(reasonCodeLabel('OUTCOME_ATTEMPT_NOT_TERMINAL')).toMatch(
      /terminal/i,
    );
    expect(reasonCodeLabel('OUTCOME_ALREADY_RECORDED')).toMatch(
      /one outcome per attempt/i,
    );
    expect(reasonCodeLabel('OUTCOME_INVALID_COST')).toMatch(
      /cost_actual/i,
    );
    expect(reasonCodeLabel('OUTCOME_INVALID_DELAY')).toMatch(
      /delay_hours/i,
    );
    expect(reasonCodeLabel('OUTCOME_INVALID_STATUS')).toMatch(
      /outcome_status/i,
    );
  });

  it('falls through to the raw code for unknown values', () => {
    expect(reasonCodeLabel('NEW_FUTURE_REASON')).toBe(
      'NEW_FUTURE_REASON',
    );
  });
});

describe('recordOutcome — vocabulary surface', () => {
  it('exports the suggested outcome_status values', () => {
    expect(SUGGESTED_OUTCOME_STATUS_VALUES).toEqual([
      'RESOLVED',
      'MITIGATED',
      'DEGRADED',
      'NOT_EXECUTED',
    ]);
  });

  it('exports the M5.5.2 audit event name verbatim', () => {
    expect(OUTCOME_OBSERVED_RECORDED_AUDIT_EVENT_NAME).toBe(
      'outcome.observed.recorded',
    );
  });

  it('default form state starts blank with sla_preserved=true', () => {
    expect(DEFAULT_FORM_STATE).toEqual({
      actionAttemptId: '',
      costActual: '',
      slaPreserved: 'true',
      delayHours: '',
      customerImpact: '',
      outcomeStatus: '',
    });
  });
});
