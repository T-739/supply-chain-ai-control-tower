/**
 * Operations API client — read routes (M4.2).
 *
 * Thin fetch helpers for the four read endpoints needed by the
 * Operator Console queue / detail / audit pages. Each helper:
 *
 *   1. Builds the URL under `/ops/...` (browser) or against the
 *      configured base URL (server).
 *   2. Issues `fetch` with JSON Accept header.
 *   3. On HTTP error, parses the FastAPI `{ detail }` envelope and
 *      throws a typed `OpsApiError`.
 *   4. On success, validates the response body with the matching
 *      Zod schema so backend/frontend drift fails loudly with a
 *      clear stack trace instead of producing `undefined`s deep in
 *      the UI.
 *
 * Write routes are out of scope for M4.2 — see M4.4–M4.8.
 *
 * Demo-user identity: this module deliberately does NOT read the
 * `X-Demo-User-Email` header value. The constant is exported from
 * `opsApiConfig` for M4.3 to wire up.
 */

import { z } from 'zod';

import {
  OPS_API_BROWSER_PREFIX,
  getOperationsApiBaseUrl,
} from './opsApiConfig';
import {
  ApiErrorBodySchema,
  AuditTimelineResponseSchema,
  HealthInfoSchema,
  IncidentDetailResponseSchema,
  IncidentListResponseSchema,
  type AuditTimelineResponse,
  type HealthInfo,
  type IncidentDetailResponse,
  type IncidentListQuery,
  type IncidentListResponse,
} from './opsSchemas';

/* ------------------------------------------------------------- *
 * Error type                                                    *
 * ------------------------------------------------------------- */

/**
 * Categorisation for `OpsApiError`. Lets UI code branch without
 * sniffing status codes.
 *
 *   - `network`     — fetch itself rejected (DNS, refused, offline).
 *   - `http`        — non-2xx status from the API.
 *   - `parse`       — 2xx body did not match the Zod schema.
 *   - `decode`      — body was not valid JSON.
 */
export type OpsApiErrorKind = 'network' | 'http' | 'parse' | 'decode';

export class OpsApiError extends Error {
  readonly kind: OpsApiErrorKind;
  readonly status?: number;
  /** FastAPI `detail` string when the server returned one. */
  readonly detail?: string;
  /** The path the helper attempted to call. */
  readonly path: string;

  constructor(
    kind: OpsApiErrorKind,
    path: string,
    message: string,
    options: { status?: number; detail?: string; cause?: unknown } = {},
  ) {
    super(message, options.cause ? { cause: options.cause } : undefined);
    this.name = 'OpsApiError';
    this.kind = kind;
    this.path = path;
    this.status = options.status;
    this.detail = options.detail;
  }
}

/* ------------------------------------------------------------- *
 * URL building                                                  *
 * ------------------------------------------------------------- */

function isBrowser(): boolean {
  return typeof window !== 'undefined';
}

/**
 * Build the absolute or browser-relative URL for an `/ops` path.
 * In the browser we keep the path relative so the Next.js rewrite
 * proxies to the Operations API; on the server we resolve against
 * the configured base URL.
 */
function buildOpsUrl(
  pathSuffix: string,
  query?: Record<string, string | undefined>,
): string {
  const cleanedSuffix = pathSuffix.startsWith('/')
    ? pathSuffix
    : `/${pathSuffix}`;
  const base = isBrowser()
    ? OPS_API_BROWSER_PREFIX
    : `${getOperationsApiBaseUrl()}${OPS_API_BROWSER_PREFIX}`;
  const fullPath = `${base}${cleanedSuffix}`;

  if (!query) {
    return fullPath;
  }
  const params = new URLSearchParams();
  for (const [key, value] of Object.entries(query)) {
    if (value !== undefined && value !== '') {
      params.append(key, value);
    }
  }
  const qs = params.toString();
  return qs ? `${fullPath}?${qs}` : fullPath;
}

/* ------------------------------------------------------------- *
 * Core fetch helper                                             *
 * ------------------------------------------------------------- */

async function fetchAndParse<T>(
  pathForError: string,
  url: string,
  schema: z.ZodType<T>,
  init?: RequestInit,
): Promise<T> {
  let response: Response;
  try {
    response = await fetch(url, {
      ...init,
      headers: {
        Accept: 'application/json',
        ...(init?.headers ?? {}),
      },
    });
  } catch (err) {
    throw new OpsApiError(
      'network',
      pathForError,
      `network failure calling ${pathForError}`,
      { cause: err },
    );
  }

  if (!response.ok) {
    let detail: string | undefined;
    try {
      const body: unknown = await response.json();
      const parsed = ApiErrorBodySchema.safeParse(body);
      if (parsed.success) {
        detail = parsed.data.detail;
      }
    } catch {
      // Body was not JSON or not the expected envelope; leave
      // `detail` undefined and fall back to the status text.
    }
    throw new OpsApiError(
      'http',
      pathForError,
      detail ?? `request to ${pathForError} failed with status ${response.status}`,
      { status: response.status, detail },
    );
  }

  let body: unknown;
  try {
    body = await response.json();
  } catch (err) {
    throw new OpsApiError(
      'decode',
      pathForError,
      `response from ${pathForError} was not valid JSON`,
      { status: response.status, cause: err },
    );
  }

  const parsed = schema.safeParse(body);
  if (!parsed.success) {
    throw new OpsApiError(
      'parse',
      pathForError,
      `response from ${pathForError} did not match expected schema`,
      { status: response.status, cause: parsed.error },
    );
  }
  return parsed.data;
}

/* ------------------------------------------------------------- *
 * Public read-route helpers                                     *
 * ------------------------------------------------------------- */

export function fetchHealth(init?: RequestInit): Promise<HealthInfo> {
  const path = '/health';
  return fetchAndParse(`/ops${path}`, buildOpsUrl(path), HealthInfoSchema, init);
}

export function fetchIncidents(
  query: IncidentListQuery = {},
  init?: RequestInit,
): Promise<IncidentListResponse> {
  const path = '/incidents';
  return fetchAndParse(
    `/ops${path}`,
    buildOpsUrl(path, {
      organization_id: query.organization_id,
      status: query.status,
      severity: query.severity,
      incident_type: query.incident_type,
    }),
    IncidentListResponseSchema,
    init,
  );
}

export function fetchIncidentDetail(
  incidentId: string,
  init?: RequestInit,
): Promise<IncidentDetailResponse> {
  const path = `/incidents/${encodeURIComponent(incidentId)}`;
  return fetchAndParse(
    `/ops${path}`,
    buildOpsUrl(path),
    IncidentDetailResponseSchema,
    init,
  );
}

export function fetchIncidentAudit(
  incidentId: string,
  init?: RequestInit,
): Promise<AuditTimelineResponse> {
  const path = `/incidents/${encodeURIComponent(incidentId)}/audit`;
  return fetchAndParse(
    `/ops${path}`,
    buildOpsUrl(path),
    AuditTimelineResponseSchema,
    init,
  );
}
