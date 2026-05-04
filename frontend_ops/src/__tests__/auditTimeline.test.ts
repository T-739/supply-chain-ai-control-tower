import { describe, expect, it } from 'vitest';

import {
  actorDisplay,
  eventLabel,
  formatAuditJson,
} from '@/lib/auditTimeline';

describe('auditTimeline — eventLabel', () => {
  it('labels known M2/M3 event names', () => {
    expect(eventLabel('incident.created')).toBe('Incident created');
    expect(eventLabel('incident.event.appended')).toBe('Event appended');
    expect(eventLabel('incident.status.transitioned')).toBe(
      'Status transitioned',
    );
    expect(eventLabel('incident.human_decision.signed')).toBe(
      'Human decision signed',
    );
    expect(eventLabel('recommendation.run')).toBe('Recommendation run');
  });

  it('falls back to the raw event name for unknown events', () => {
    expect(eventLabel('action_attempt.executed')).toBe('action_attempt.executed');
    expect(eventLabel('totally.made.up')).toBe('totally.made.up');
  });
});

describe('auditTimeline — actorDisplay', () => {
  it('renders actor type alone when no actor id is present', () => {
    expect(actorDisplay('SYSTEM', null)).toBe('SYSTEM');
    expect(actorDisplay('CONNECTOR', undefined)).toBe('CONNECTOR');
    expect(actorDisplay('USER', '')).toBe('USER');
  });

  it('renders type + id when an actor id is present', () => {
    expect(actorDisplay('USER', 'user_ops_manager')).toBe(
      'USER · user_ops_manager',
    );
  });
});

describe('auditTimeline — formatAuditJson', () => {
  it('returns null for null / undefined sides', () => {
    expect(formatAuditJson(null)).toBeNull();
    expect(formatAuditJson(undefined)).toBeNull();
  });

  it('pretty-prints an object with two-space indent', () => {
    const out = formatAuditJson({ a: 1, b: { c: 2 } });
    expect(out).toBe('{\n  "a": 1,\n  "b": {\n    "c": 2\n  }\n}');
  });

  it('returns a stable string for an empty object', () => {
    expect(formatAuditJson({})).toBe('{}');
  });
});
