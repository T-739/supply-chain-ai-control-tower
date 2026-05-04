/**
 * Next.js config — Operator Console (frontend_ops).
 *
 * Notes:
 * - This app is the future write-enabled Operator Console. It is
 *   separate from the B5 Evidence Console at `frontend/` and must
 *   only talk to the Operations API at `backend_ops/`.
 * - M4.1 scope is skeleton only: no API client, no rewrites, no
 *   network calls. The proxy / API client is added in M4.2.
 * - Default dev port is 3100 to avoid colliding with the B5
 *   frontend on 3000.
 */

/** @type {import('next').NextConfig} */
const nextConfig = {
  reactStrictMode: true,
};

module.exports = nextConfig;
