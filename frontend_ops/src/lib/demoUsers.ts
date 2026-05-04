/**
 * Seeded demo users for the Operator Console (M4.3).
 *
 * Source of truth: `backend_ops/app/seed/demo_seed.py` (DEMO_USERS).
 * Confirmed against ADR-005 ("Demo Identity Strategy"). The three
 * emails here MUST stay in lockstep with the seed script — adding
 * or renaming a user is a backend seed change, not a frontend one,
 * and must be mirrored here.
 *
 * v0.1 has NO production identity machinery: no password, no OAuth,
 * no SSO, no session cookies. The selected email is sent on every
 * write request as the `X-Demo-User-Email` header (see
 * `opsApiConfig.DEMO_USER_HEADER_NAME`); `backend_ops` resolves it
 * to the matching seeded user and rejects unknown / missing values
 * with 401.
 */

import { DEMO_USER_HEADER_NAME } from './opsApiConfig';

export type DemoUserRole = 'OPS_MANAGER' | 'APPROVER' | 'ADMIN';

export type DemoUser = {
  email: string;
  role: DemoUserRole;
  displayName: string;
  /** One-line description shown in the switcher. */
  description: string;
};

/**
 * The three seeded demo users. Order is intentional — the operator
 * triage role comes first because it is the default identity.
 */
export const DEMO_USERS: readonly DemoUser[] = [
  {
    email: 'ops_manager@example.com',
    role: 'OPS_MANAGER',
    displayName: 'Ops Manager (Demo)',
    description: 'Opens and triages incidents.',
  },
  {
    email: 'approver@example.com',
    role: 'APPROVER',
    displayName: 'Approver (Demo)',
    description: 'Signs APPROVE / REJECT / OVERRIDE.',
  },
  {
    email: 'admin@example.com',
    role: 'ADMIN',
    displayName: 'Admin (Demo)',
    description: 'Manages demo users and configuration.',
  },
] as const;

/** Default identity when nothing is stored or stored value is unknown. */
export const DEFAULT_DEMO_USER_EMAIL: string = DEMO_USERS[0].email;

/** `localStorage` key for the persisted selection. */
export const DEMO_USER_STORAGE_KEY = 'frontend_ops.demoUserEmail';

/** Look up a seeded user by email; `undefined` if not seeded. */
export function findDemoUserByEmail(email: string): DemoUser | undefined {
  return DEMO_USERS.find((u) => u.email === email);
}

/**
 * Resolve a (possibly stale) stored email to a known seeded user,
 * falling back to the default. Pure — does not touch storage.
 */
export function resolveDemoUserEmail(stored: string | null | undefined): string {
  if (stored && findDemoUserByEmail(stored)) {
    return stored;
  }
  return DEFAULT_DEMO_USER_EMAIL;
}

/**
 * Build the demo identity HTTP header. Write helpers should call
 * this rather than hand-building the header literal so the header
 * name stays in one place.
 *
 * NOTE: Read routes (M4.2) do not require identity and should not
 * attach this header. Write routes do — `backend_ops/` returns 401
 * if the header is missing or maps to an unknown / inactive user.
 */
export function buildDemoUserHeader(
  email: string,
): Record<string, string> {
  return { [DEMO_USER_HEADER_NAME]: email };
}

/**
 * Read the currently-selected demo user email at request time.
 *
 * Write helpers (M4.7+) call this from inside the network helper —
 * NOT from React state — so the header reflects the value the user
 * has actually picked, even if the calling component still holds a
 * stale `email` from before the switcher updated.
 *
 * SSR-safe: returns the default when `window` is undefined or
 * `localStorage` is inaccessible (private mode, disabled storage).
 * A stored value that no longer matches a seeded user is treated
 * as stale and replaced with the default — same fallback rule the
 * switcher uses on hydration.
 */
export function getCurrentDemoUserEmail(): string {
  if (typeof window === 'undefined') {
    return DEFAULT_DEMO_USER_EMAIL;
  }
  let stored: string | null = null;
  try {
    stored = window.localStorage.getItem(DEMO_USER_STORAGE_KEY);
  } catch {
    return DEFAULT_DEMO_USER_EMAIL;
  }
  return resolveDemoUserEmail(stored);
}
