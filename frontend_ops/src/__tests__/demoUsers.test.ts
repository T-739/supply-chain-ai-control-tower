import { describe, expect, it } from 'vitest';

import {
  DEFAULT_DEMO_USER_EMAIL,
  DEMO_USERS,
  DEMO_USER_STORAGE_KEY,
  buildDemoUserHeader,
  findDemoUserByEmail,
  getCurrentDemoUserEmail,
  resolveDemoUserEmail,
} from '@/lib/demoUsers';

describe('demoUsers — seeded set', () => {
  it('lists the three ADR-005 seeded users in OPS_MANAGER-first order', () => {
    expect(DEMO_USERS.map((u) => u.email)).toEqual([
      'ops_manager@example.com',
      'approver@example.com',
      'admin@example.com',
    ]);
    expect(DEMO_USERS.map((u) => u.role)).toEqual([
      'OPS_MANAGER',
      'APPROVER',
      'ADMIN',
    ]);
  });

  it('defaults to ops_manager@example.com', () => {
    expect(DEFAULT_DEMO_USER_EMAIL).toBe('ops_manager@example.com');
  });
});

describe('demoUsers — resolveDemoUserEmail', () => {
  it('returns the stored email when it matches a seeded user', () => {
    expect(resolveDemoUserEmail('approver@example.com')).toBe(
      'approver@example.com',
    );
  });

  it('falls back to the default for an unknown / stale email', () => {
    expect(resolveDemoUserEmail('stranger@example.com')).toBe(
      DEFAULT_DEMO_USER_EMAIL,
    );
  });

  it('falls back to the default for null / undefined / empty', () => {
    expect(resolveDemoUserEmail(null)).toBe(DEFAULT_DEMO_USER_EMAIL);
    expect(resolveDemoUserEmail(undefined)).toBe(DEFAULT_DEMO_USER_EMAIL);
    expect(resolveDemoUserEmail('')).toBe(DEFAULT_DEMO_USER_EMAIL);
  });
});

describe('demoUsers — buildDemoUserHeader', () => {
  it('returns an X-Demo-User-Email header keyed object', () => {
    expect(buildDemoUserHeader('approver@example.com')).toEqual({
      'X-Demo-User-Email': 'approver@example.com',
    });
  });
});

describe('demoUsers — getCurrentDemoUserEmail', () => {
  it('reads localStorage at request time and returns the resolved email', () => {
    window.localStorage.setItem(
      DEMO_USER_STORAGE_KEY,
      'approver@example.com',
    );
    expect(getCurrentDemoUserEmail()).toBe('approver@example.com');
  });

  it('falls back to the default when storage is empty', () => {
    expect(getCurrentDemoUserEmail()).toBe(DEFAULT_DEMO_USER_EMAIL);
  });

  it('falls back to the default when storage holds an unknown email', () => {
    window.localStorage.setItem(DEMO_USER_STORAGE_KEY, 'stranger@example.com');
    expect(getCurrentDemoUserEmail()).toBe(DEFAULT_DEMO_USER_EMAIL);
  });
});

describe('demoUsers — findDemoUserByEmail', () => {
  it('returns the matching user record', () => {
    const u = findDemoUserByEmail('admin@example.com');
    expect(u?.role).toBe('ADMIN');
  });

  it('returns undefined for an unknown email', () => {
    expect(findDemoUserByEmail('nobody@example.com')).toBeUndefined();
  });
});
