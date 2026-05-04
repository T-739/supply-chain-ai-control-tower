/**
 * Next.js config — Operator Console (frontend_ops).
 *
 * Notes:
 * - This app is the future write-enabled Operator Console. It is
 *   separate from the B5 Evidence Console at `frontend/` and must
 *   only talk to the Operations API at `backend_ops/`.
 * - `OPERATIONS_API_BASE_URL` is the single host the Operator
 *   Console talks to. Default is the local Compose port (8002),
 *   which matches `docker-compose.yml`'s `operations_api` service.
 *   The rewrite below proxies every browser request under `/ops/*`
 *   to that base URL, so the browser never issues a cross-origin
 *   request and no CORS middleware is needed on `backend_ops`.
 * - Server-side callers (Route Handlers, Server Components) must
 *   use the same env var directly via
 *   `getOperationsApiBaseUrl()` in `src/lib/opsApiConfig.ts`.
 * - Default dev port for this app is 3100 to avoid colliding with
 *   the B5 frontend on 3000.
 */
const OPERATIONS_API_BASE_URL =
  process.env.OPERATIONS_API_BASE_URL || 'http://localhost:8002';

/** @type {import('next').NextConfig} */
const nextConfig = {
  reactStrictMode: true,
  async rewrites() {
    return [
      {
        source: '/ops/:path*',
        destination: `${OPERATIONS_API_BASE_URL}/ops/:path*`,
      },
    ];
  },
};

module.exports = nextConfig;
