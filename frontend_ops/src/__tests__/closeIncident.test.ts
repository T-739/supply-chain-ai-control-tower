import { describe, expect, it } from 'vitest';

import {
  ALREADY_TERMINAL_STATUSES,
  CLOSE_TARGET_STATUS,
  STATUS_TRANSITIONED_AUDIT_EVENT_NAME,
  isAlreadyTerminal,
  reasonCodeLabel,
} from '@/lib/closeIncident';

describe('closeIncident — constants', () => {
  it('targets RESOLVED only (no arbitrary picker)', () => {
    expect(CLOSE_TARGET_STATUS).toBe('RESOLVED');
  });

  it('exports the closed M2.6 audit event name', () => {
    expect(STATUS_TRANSITIONED_AUDIT_EVENT_NAME).toBe(
      'incident.status.transitioned',
    );
  });

  it('treats RESOLVED and CLOSED as already-terminal', () => {
    expect(ALREADY_TERMINAL_STATUSES.has('RESOLVED')).toBe(true);
    expect(ALREADY_TERMINAL_STATUSES.has('CLOSED')).toBe(true);
    expect(ALREADY_TERMINAL_STATUSES.has('OPEN')).toBe(false);
    expect(ALREADY_TERMINAL_STATUSES.has('WAITING_HUMAN')).toBe(false);
    expect(ALREADY_TERMINAL_STATUSES.has('ACTION_SUBMITTED')).toBe(false);
  });
});

describe('closeIncident — isAlreadyTerminal', () => {
  it('returns true for RESOLVED and CLOSED', () => {
    expect(isAlreadyTerminal('RESOLVED')).toBe(true);
    expect(isAlreadyTerminal('CLOSED')).toBe(true);
  });

  it('returns false for non-terminal statuses', () => {
    expect(isAlreadyTerminal('OPEN')).toBe(false);
    expect(isAlreadyTerminal('WAITING_HUMAN')).toBe(false);
    expect(isAlreadyTerminal('ACTION_SUBMITTED')).toBe(false);
  });
});

describe('closeIncident — reasonCodeLabel', () => {
  it('labels CLOSE_INCIDENT_REQUIRES_ACTION_ATTEMPT', () => {
    const label = reasonCodeLabel('CLOSE_INCIDENT_REQUIRES_ACTION_ATTEMPT');
    expect(label).toMatch(/action attempt/i);
    expect(label).toMatch(/execute the action first/i);
  });

  it('labels CLOSE_INCIDENT_REQUIRES_OBSERVED_OUTCOME', () => {
    const label = reasonCodeLabel(
      'CLOSE_INCIDENT_REQUIRES_OBSERVED_OUTCOME',
    );
    expect(label).toMatch(/observed outcome/i);
    expect(label).toMatch(/record the outcome first/i);
  });

  it('falls through to the raw code for unknown values', () => {
    expect(reasonCodeLabel('SOME_OTHER_REASON')).toBe('SOME_OTHER_REASON');
    expect(reasonCodeLabel('')).toBe('');
  });
});
