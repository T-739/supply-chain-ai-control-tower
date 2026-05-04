import { describe, expect, it } from 'vitest';

import {
  ACTION_EXECUTION_ATTEMPTED_AUDIT_EVENT_NAME,
  formatPayloadJson,
  reasonCodeLabel,
} from '@/lib/actionExecution';

describe('actionExecution — reasonCodeLabel', () => {
  it('returns a human label for known precondition codes', () => {
    expect(reasonCodeLabel('POLICY_DECISION_REQUIRED')).toMatch(
      /No policy decision/,
    );
    expect(reasonCodeLabel('HUMAN_DECISION_REQUIRED')).toMatch(/HUMAN_REQUIRED/);
    expect(reasonCodeLabel('HUMAN_REJECTED_BLOCKED')).toMatch(/REJECT/);
    expect(reasonCodeLabel('HUMAN_MORE_INFO_BLOCKED')).toMatch(
      /REQUEST_MORE_INFO/,
    );
    expect(reasonCodeLabel('HUMAN_APPROVED_ALLOWED')).toMatch(/APPROVE/);
    expect(reasonCodeLabel('HUMAN_OVERRIDE_ALLOWED')).toMatch(/OVERRIDE/);
    expect(reasonCodeLabel('POLICY_AUTO_EXECUTE_ALLOWED')).toMatch(
      /AUTO_EXECUTE/,
    );
    expect(reasonCodeLabel('ACTION_TYPE_REQUIRED')).toMatch(/action type/);
  });

  it('returns a human label for known simulator codes', () => {
    expect(reasonCodeLabel('STOCKOUT_SIMULATION_EXECUTED')).toMatch(
      /executed/,
    );
    expect(reasonCodeLabel('EXPEDITE_UNAVAILABLE')).toMatch(/EXPEDITE/);
    expect(reasonCodeLabel('TRANSFER_UNAVAILABLE')).toMatch(/TRANSFER/);
    expect(reasonCodeLabel('UNSUPPORTED_INCIDENT_TYPE')).toMatch(
      /stockout/,
    );
    expect(reasonCodeLabel('UNSUPPORTED_ACTION_TYPE')).toMatch(/action_type/);
    expect(reasonCodeLabel('INVALID_STOCKOUT_PAYLOAD')).toMatch(/negative/);
  });

  it('falls through to the raw code for unknown values', () => {
    expect(reasonCodeLabel('NEW_SLICE_REASON_CODE')).toBe(
      'NEW_SLICE_REASON_CODE',
    );
    expect(reasonCodeLabel('')).toBe('');
  });
});

describe('actionExecution — formatPayloadJson', () => {
  it('returns null for null / undefined', () => {
    expect(formatPayloadJson(null)).toBeNull();
    expect(formatPayloadJson(undefined)).toBeNull();
  });

  it('pretty-prints a simple object', () => {
    const out = formatPayloadJson({ a: 1, b: 'two' });
    expect(out).not.toBeNull();
    expect(out).toMatch(/"a": 1/);
    expect(out).toMatch(/"b": "two"/);
    // 2-space indent.
    expect(out).toMatch(/\n  /);
  });

  it('does not mutate the input', () => {
    const original = { a: 1 };
    const before = JSON.stringify(original);
    formatPayloadJson(original);
    expect(JSON.stringify(original)).toBe(before);
  });
});

describe('actionExecution — audit event name constant', () => {
  it('exactly matches the backend M5.4.2 audit event name', () => {
    expect(ACTION_EXECUTION_ATTEMPTED_AUDIT_EVENT_NAME).toBe(
      'action.execution.attempted',
    );
  });
});
