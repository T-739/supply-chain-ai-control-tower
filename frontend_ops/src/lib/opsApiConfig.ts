/**
 * Operations API client configuration.
 *
 * Browser code calls relative paths (e.g. `/ops/incidents`) — the
 * Next.js dev/prod server proxies `/ops/:path*` to the Operations
 * API base URL via the rewrite in `next.config.js`. The same-origin
 * proxy keeps the browser CORS-free and means the only place that
 * needs to know the real backend host is the Next config + this
 * module.
 *
 * Server-side callers (Route Handlers, Server Components) bypass
 * the rewrite and need to talk to the Operations API directly. They
 * use `OPERATIONS_API_BASE_URL` (resolved by `getOperationsApiBaseUrl`).
 *
 * M4.2 scope: this module exports the constants only; no fetch
 * helpers, no demo-user wiring. The header name constant is exported
 * for M4.3 to import without redefining the literal.
 */

/**
 * Server-side base URL for the Operations API. Read once at module
 * load. Falls back to the local Compose port (8002) so a developer
 * running `npm run dev` against a local `backend_ops` instance does
 * not need to set anything.
 */
export function getOperationsApiBaseUrl(): string {
  const fromEnv = process.env.OPERATIONS_API_BASE_URL;
  return (fromEnv && fromEnv.length > 0)
    ? fromEnv
    : 'http://localhost:8002';
}

/**
 * Browser-facing prefix. Every client `fetch` should call paths
 * under this prefix; the Next rewrite forwards them to the real
 * Operations API.
 */
export const OPS_API_BROWSER_PREFIX = '/ops';

/**
 * Demo identity header name (ADR-005). M4.3 will populate this
 * header from the user switcher; M4.2 only declares the constant
 * so call sites can reference it without duplicating the string.
 */
export const DEMO_USER_HEADER_NAME = 'X-Demo-User-Email';
