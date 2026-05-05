# Operator Console (frontend_ops) — minimal local-demo image.
#
# Two-stage: build the Next.js production bundle once, then run
# `next start` in a smaller runtime. Not hardened for production.
# Matches the install/run steps in frontend_ops/README.md.
#
# Mirrors frontend/Dockerfile (B5 Evidence Console) intentionally,
# so a reviewer who knows that image already knows this one. The
# two apps are physically separate per ADR-002:
#   - frontend/        → B5 Evidence Console, port 3000, GET-only,
#                        talks to backend/ on 8001.
#   - frontend_ops/    → Operator Console (this image), port 3100,
#                        write-enabled, talks to backend_ops/ on 8002.
#
# `OPERATIONS_API_BASE_URL` controls the Next.js rewrite that
# proxies browser `/ops/*` requests to the Operations API. In
# production (`next start`) the rewrite destination is read from
# `.next/routes-manifest.json` which is FROZEN at `next build`
# time — a runtime env override does not change it. We therefore
# set the value BEFORE the build stage so the manifest bakes
# `http://operations_api:8002`, the Docker Compose service DNS
# name. The same value is also exposed at runtime in the runtime
# stage so server-side `getOperationsApiBaseUrl()` callers
# (`src/lib/opsApiConfig.ts`) resolve to the same host.
#
# Local non-Docker dev (`npm run dev` / `npm start` against a
# locally-running Operations API on port 8002) is unaffected:
# `next.config.js` falls back to `http://localhost:8002` when the
# env var is unset.

# ---------- build stage ----------
FROM node:20-slim AS build

WORKDIR /app

# Install deps first for cache hits on source-only edits.
COPY frontend_ops/package.json frontend_ops/package-lock.json ./
RUN npm ci --no-audit --no-fund

# Copy the rest of the frontend_ops source.
COPY frontend_ops/ ./

# Bake the Compose service URL into routes-manifest.json so the
# production rewrite proxy targets `http://operations_api:8002`
# (the inter-container DNS), not `http://localhost:8002` (which
# inside the operator_console container is the operator_console
# itself and cannot reach backend_ops).
ENV OPERATIONS_API_BASE_URL=http://operations_api:8002
RUN npm run build

# ---------- runtime stage ----------
FROM node:20-slim AS runtime

ENV NODE_ENV=production \
    NEXT_TELEMETRY_DISABLED=1

WORKDIR /app

# Copy the built app and its production dependencies.
COPY --from=build /app /app

# Compose overrides this; keeping a reasonable default lets the
# image stand alone if someone runs it with `--network host`.
ENV OPERATIONS_API_BASE_URL=http://operations_api:8002

EXPOSE 3100

RUN useradd --create-home --uid 10002 ops && chown -R ops:ops /app
USER ops

# next.config.js rewrites /ops/* to ${OPERATIONS_API_BASE_URL}/ops/*,
# so the browser issues same-origin requests to this Next server
# and the proxy reaches the Operations API.
CMD ["npx", "next", "start", "-H", "0.0.0.0", "-p", "3100"]
