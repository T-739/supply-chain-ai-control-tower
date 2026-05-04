'use client';

/**
 * DemoUserSwitcher — M4.3.
 *
 * Lets the local demo operator pick which seeded user the Operator
 * Console acts as. The selection persists in `localStorage` under
 * `DEMO_USER_STORAGE_KEY` and (later, in M4.4+) is sent as the
 * `X-Demo-User-Email` header on every write request.
 *
 * This is a demo affordance — NOT production authentication. There
 * is no password, no session, no server-side identity check beyond
 * the seeded-user lookup in `backend_ops`. The component label
 * makes that explicit so reviewers do not mistake it for real auth.
 *
 * SSR note: `localStorage` only exists in the browser. The first
 * client render shows the in-memory default
 * (`DEFAULT_DEMO_USER_EMAIL`); a `useEffect` then reads any stored
 * value and updates state. We intentionally do NOT block first
 * paint on storage — the default is always a valid seeded user.
 */

import { useCallback, useEffect, useState } from 'react';

import {
  DEFAULT_DEMO_USER_EMAIL,
  DEMO_USERS,
  DEMO_USER_STORAGE_KEY,
  findDemoUserByEmail,
  resolveDemoUserEmail,
} from '@/lib/demoUsers';

export function DemoUserSwitcher() {
  const [email, setEmail] = useState<string>(DEFAULT_DEMO_USER_EMAIL);

  useEffect(() => {
    let stored: string | null = null;
    try {
      stored = window.localStorage.getItem(DEMO_USER_STORAGE_KEY);
    } catch {
      // Private mode / disabled storage — fall through to default.
    }
    const resolved = resolveDemoUserEmail(stored);
    setEmail(resolved);
    if (stored !== resolved) {
      try {
        window.localStorage.setItem(DEMO_USER_STORAGE_KEY, resolved);
      } catch {
        // Ignore — selection still works in-memory for this session.
      }
    }
  }, []);

  const onChange = useCallback(
    (e: React.ChangeEvent<HTMLSelectElement>) => {
      const next = resolveDemoUserEmail(e.target.value);
      setEmail(next);
      try {
        window.localStorage.setItem(DEMO_USER_STORAGE_KEY, next);
      } catch {
        // Ignore — selection still works in-memory for this session.
      }
    },
    [],
  );

  const current = findDemoUserByEmail(email);
  const role = current?.role ?? '—';

  return (
    <div
      className="demo-user-switcher"
      role="group"
      aria-label="Demo identity (not production auth)"
    >
      <div className="demo-user-switcher__heading">
        <span className="demo-user-switcher__label">Demo identity</span>
        <span className="demo-user-switcher__badge" aria-label="Demo only">
          DEMO ONLY
        </span>
      </div>
      <label className="demo-user-switcher__field">
        <span className="demo-user-switcher__field-label">Acting as</span>
        <select
          className="demo-user-switcher__select"
          value={email}
          onChange={onChange}
        >
          {DEMO_USERS.map((u) => (
            <option key={u.email} value={u.email}>
              {u.displayName} — {u.role}
            </option>
          ))}
        </select>
      </label>
      <p className="demo-user-switcher__hint">
        Sent as <code>X-Demo-User-Email</code> on write requests. Role:{' '}
        <strong>{role}</strong>. No password or session — seeded users only.
      </p>
    </div>
  );
}
