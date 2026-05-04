/**
 * Vitest setup for `frontend_ops`.
 *
 * Loads `@testing-library/jest-dom`'s custom matchers, installs a
 * deterministic in-memory `localStorage` polyfill, and clears it
 * between tests so the demo-user switcher tests do not leak state.
 *
 * Why we polyfill: this project is run on Node 25, which ships a
 * native `localStorage` global behind `--experimental-webstorage`.
 * jsdom 25 detects the global and defers to it; without a backing
 * file it presents as an empty object whose methods throw. Replacing
 * it with a tiny in-memory Storage avoids the runtime check while
 * keeping the API the production code expects.
 */

import '@testing-library/jest-dom/vitest';
import { afterEach } from 'vitest';
import { cleanup } from '@testing-library/react';

class InMemoryStorage implements Storage {
  private store = new Map<string, string>();
  get length(): number {
    return this.store.size;
  }
  clear(): void {
    this.store.clear();
  }
  getItem(key: string): string | null {
    return this.store.has(key) ? (this.store.get(key) ?? null) : null;
  }
  key(index: number): string | null {
    return Array.from(this.store.keys())[index] ?? null;
  }
  removeItem(key: string): void {
    this.store.delete(key);
  }
  setItem(key: string, value: string): void {
    this.store.set(key, String(value));
  }
}

if (typeof window !== 'undefined') {
  Object.defineProperty(window, 'localStorage', {
    value: new InMemoryStorage(),
    configurable: true,
    writable: true,
  });
}

afterEach(() => {
  cleanup();
  if (typeof window !== 'undefined' && typeof window.localStorage?.clear === 'function') {
    window.localStorage.clear();
  }
});
