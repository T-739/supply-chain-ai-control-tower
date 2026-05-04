import { describe, expect, it } from 'vitest';

import { policyRouteDescription } from '@/lib/recommendationRun';

describe('recommendationRun — policyRouteDescription', () => {
  it('describes AUTO_EXECUTE without claiming v0.1 actually executes', () => {
    const text = policyRouteDescription('AUTO_EXECUTE');
    expect(text).toMatch(/automatic execution/i);
    // Honesty: the panel must NOT claim actions execute in v0.1.
    expect(text).toMatch(/M5/);
    expect(text).toMatch(/does not execute/i);
  });

  it('describes HUMAN_REQUIRED and points at the human-decision panel', () => {
    const text = policyRouteDescription('HUMAN_REQUIRED');
    expect(text).toMatch(/human/i);
    expect(text).toMatch(/APPROVE/);
    expect(text).toMatch(/REJECT/);
    expect(text).toMatch(/OVERRIDE/);
  });
});
