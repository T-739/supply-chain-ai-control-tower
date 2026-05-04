import { describe, expect, it } from 'vitest';

import {
  DECISION_TYPES,
  DEFAULT_FORM_STATE,
  decisionRequiresRationale,
  validateForm,
} from '@/lib/humanDecision';

describe('humanDecision — decisionRequiresRationale', () => {
  it('requires a rationale for REJECT and OVERRIDE', () => {
    expect(decisionRequiresRationale('REJECT')).toBe(true);
    expect(decisionRequiresRationale('OVERRIDE')).toBe(true);
  });

  it('does not require a rationale for APPROVE / REQUEST_MORE_INFO', () => {
    expect(decisionRequiresRationale('APPROVE')).toBe(false);
    expect(decisionRequiresRationale('REQUEST_MORE_INFO')).toBe(false);
  });

  it('matches the four-value backend Literal exactly', () => {
    expect([...DECISION_TYPES].sort()).toEqual([
      'APPROVE',
      'OVERRIDE',
      'REJECT',
      'REQUEST_MORE_INFO',
    ]);
  });
});

describe('humanDecision — validateForm', () => {
  it('lets APPROVE submit without a rationale', () => {
    const r = validateForm({ ...DEFAULT_FORM_STATE, decisionType: 'APPROVE' });
    expect(r.ok).toBe(true);
    if (r.ok) {
      expect(r.payload).toEqual({ decision_type: 'APPROVE' });
      // Empty rationale must NOT be sent (backend `extra="forbid"`).
      expect('rationale' in r.payload).toBe(false);
      expect('selected_action_type' in r.payload).toBe(false);
    }
  });

  it('lets REQUEST_MORE_INFO submit without a rationale', () => {
    const r = validateForm({
      ...DEFAULT_FORM_STATE,
      decisionType: 'REQUEST_MORE_INFO',
    });
    expect(r.ok).toBe(true);
  });

  it('rejects REJECT with empty rationale', () => {
    const r = validateForm({
      decisionType: 'REJECT',
      selectedActionType: '',
      rationale: '',
    });
    expect(r.ok).toBe(false);
    if (!r.ok) {
      expect(r.field).toBe('rationale');
      expect(r.message).toMatch(/REJECT/);
    }
  });

  it('rejects OVERRIDE with whitespace-only rationale (mirrors backend strip)', () => {
    const r = validateForm({
      decisionType: 'OVERRIDE',
      selectedActionType: '',
      rationale: '   \t\n  ',
    });
    expect(r.ok).toBe(false);
    if (!r.ok) {
      expect(r.field).toBe('rationale');
      expect(r.message).toMatch(/OVERRIDE/);
    }
  });

  it('accepts REJECT with a real rationale and trims it', () => {
    const r = validateForm({
      decisionType: 'REJECT',
      selectedActionType: '',
      rationale: '  not aligned with policy  ',
    });
    expect(r.ok).toBe(true);
    if (r.ok) {
      expect(r.payload.rationale).toBe('not aligned with policy');
    }
  });

  it('includes selected_action_type only when set', () => {
    const without = validateForm({
      ...DEFAULT_FORM_STATE,
      decisionType: 'APPROVE',
      selectedActionType: '',
    });
    const withAction = validateForm({
      ...DEFAULT_FORM_STATE,
      decisionType: 'APPROVE',
      selectedActionType: 'EXPEDITE',
    });
    expect(without.ok && 'selected_action_type' in without.payload).toBe(false);
    expect(withAction.ok && withAction.payload.selected_action_type).toBe('EXPEDITE');
  });
});
